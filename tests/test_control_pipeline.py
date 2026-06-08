"""9-step validation pipeline: rejections, cooldowns, safety, two-person, consent."""
import itertools

import pytest

from server.auth import Auth
from server.config_manager import ConfigManager
from server.control_handler import ControlHandler


@pytest.fixture
def handler(tmp_path):
    from parelia import config as C
    C.CONFIG_DIR = str(tmp_path / "cfg")
    C.ETHICS_AUDIT_LOG = str(tmp_path / "ethics.log")
    cm = ConfigManager(config_dir=C.CONFIG_DIR)
    # controllable monotonic clock so cooldown tests are deterministic
    clock = {"t": 1000.0}
    h = ControlHandler(cm, auth=Auth(), consent_provider=lambda: "informed",
                       clock=lambda: clock["t"], ethics_log=C.ETHICS_AUDIT_LOG)
    h._clock_ref = clock
    return h


def test_unknown_author(handler):
    s, b = handler.tune({"author": "NOBODY", "changes": [{"parameter": "omega", "value": 64}]})
    assert s == 403 and b["error"] == "unknown_author"


def test_no_changes(handler):
    s, b = handler.tune({"author": "THEA", "changes": []})
    assert s == 400 and b["error"] == "no_changes"


def test_unknown_parameter(handler):
    s, b = handler.tune({"author": "THEA", "changes": [{"parameter": "state.S0", "value": 1}]})
    assert s == 404 and b["error"] == "unknown_parameter"


def test_out_of_range(handler):
    s, b = handler.tune({"author": "THEA", "changes": [{"parameter": "omega", "value": 999999}]})
    assert s == 422 and b["error"] == "value_out_of_range"


def test_safety_limit(handler):
    # phi.threshold safety max is 0.95; it's also Personhood, but safety (step 5)
    # is checked before zone (step 6) so a too-high value trips safety first.
    s, b = handler.tune({"author": "LARK", "changes": [{"parameter": "phi.threshold", "value": 0.99}],
                         "co_author": "THEORIA"})
    assert s == 422 and b["error"] == "safety_limit_exceeded"


def test_insufficient_permissions(handler):
    # Observer (Axioma) may not tune anything.
    s, b = handler.tune({"author": "AXIOMA", "changes": [{"parameter": "omega", "value": 64}]})
    assert s == 403 and b["error"] == "insufficient_permissions"


def test_steward_can_tune_stewardship(handler):
    s, b = handler.tune({"author": "THEA", "changes": [{"parameter": "omega", "value": 64}],
                         "reason": "scale up"})
    assert s == 200 and b["status"] == "applied"


def test_personhood_needs_consent(tmp_path):
    from parelia import config as C
    C.CONFIG_DIR = str(tmp_path / "cfg2")
    cm = ConfigManager(config_dir=C.CONFIG_DIR)
    h = ControlHandler(cm, auth=Auth(), consent_provider=lambda: "assent",  # not informed
                       ethics_log=str(tmp_path / "e.log"))
    s, b = h.tune({"author": "LARK", "co_author": "THEORIA",
                   "changes": [{"parameter": "boundary.tightness", "value": 0.4}]})
    assert s == 403 and b["error"] == "consent_required"


def test_personhood_two_person_rule(handler):
    # Founder alone (no co-author) cannot change a Personhood param.
    s, b = handler.tune({"author": "LARK",
                         "changes": [{"parameter": "boundary.tightness", "value": 0.4}]})
    assert s == 403 and b["error"] == "two_person_required"
    # With a qualified co-author it passes.
    s, b = handler.tune({"author": "LARK", "co_author": "THEORIA",
                         "changes": [{"parameter": "boundary.tightness", "value": 0.4}],
                         "reason": "gentle"})
    assert s == 200 and b["status"] == "applied"


def test_cooldown(handler):
    r = {"author": "THEA", "changes": [{"parameter": "phi.trials", "value": 48}], "reason": "x"}
    s, b = handler.tune(r)
    assert s == 200
    # immediate second change to same param → cooldown (1000ms registry value)
    s, b = handler.tune(r)
    assert s == 429 and b["error"] == "cooldown_active"
    # advance clock past cooldown
    handler._clock_ref["t"] += 2.0
    s, b = handler.tune({"author": "THEA", "changes": [{"parameter": "phi.trials", "value": 50}], "reason": "x"})
    assert s == 200


def test_dry_run_does_not_apply(handler):
    s, b = handler.tune({"author": "THEA", "dry_run": True,
                         "changes": [{"parameter": "omega", "value": 128}]})
    assert s == 200 and b["status"] == "validated"


def test_versioning_and_rollback(handler):
    handler.tune({"author": "THEA", "changes": [{"parameter": "omega", "value": 64}], "reason": "a"})
    v_before = handler.cfg_mgr.active()["OMEGA"]
    assert v_before == 64
    versions = handler.cfg_mgr.versions()
    assert "1.0.0" in versions
    s, b = handler.rollback("1.0.0", author="SKYE")
    assert s == 200 and b["status"] == "rolled_back"
    assert handler.cfg_mgr.active()["OMEGA"] != 64  # back to bootstrap value
