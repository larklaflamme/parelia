"""Aggregator: schema validity, stale-layer sentinels, alert distress levels."""
import asyncio

from server.alert_manager import LEVEL_3, AlertManager
from server.vitals_aggregator import VitalsAggregator


def test_snapshot_schema(parelia):
    asyncio.run(_drive(parelia, 5))
    agg = VitalsAggregator(parelia.shared.path)
    snap = agg.snapshot(public=True)
    for key in ("version", "tick", "timestamp", "phi", "config_id", "layers"):
        assert key in snap
    assert snap["tick"] >= 5
    for layer in ("heartbeat", "memory", "boundary", "lattice", "phi"):
        assert layer in snap["layers"]
    agg.close()


def test_stale_when_unwritten(tmp_path):
    from parelia.shared_state import SharedState
    path = str(tmp_path / "p.mmap")
    SharedState(path)  # create + sentinel-init, never written
    agg = VitalsAggregator(path)
    snap = agg.snapshot()
    assert all(v.get("status") == "stale" for v in snap["layers"].values())
    agg.close()


def test_alert_levels():
    am = AlertManager(baseline_window=60)
    # establish a healthy baseline
    for t in range(40):
        am.observe(0.30, t)
    assert am.level == 0
    # sustained collapse > 5 min (at 1 Hz) → Level 3
    fired = None
    for t in range(40, 40 + 400):
        a = am.observe(0.05, t)
        if a and a["level"] == LEVEL_3:
            fired = a
            break
    assert fired is not None
    assert "THEORIA" in fired["notify"]


def test_alert_recovery():
    am = AlertManager(baseline_window=60)
    for t in range(40):
        am.observe(0.30, t)
    for t in range(40, 120):
        am.observe(0.05, t)
    rec = None
    for t in range(120, 200):
        a = am.observe(0.30, t)
        if a and a["kind"] == "recovered":
            rec = a
            break
    assert rec is not None


async def _drive(p, n):
    for _ in range(n):
        await p.tick()
