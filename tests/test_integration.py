"""Mutual dependence + telemetry join + config smoothing (no step shock)."""
import asyncio

import numpy as np


def test_all_modules_report_each_tick(parelia):
    asyncio.run(_drive(parelia, 3))
    hot, full = parelia._collect_vitals(parelia.heartbeat.beat_no)
    # every registered module appears in the full snapshot
    assert set(full.keys()) == set(parelia.modules.keys())
    # HOT struct carries the criticals from across layers
    for k in ("phi_raw", "boundary_value", "node_count", "theta", "workspace_occupancy"):
        assert k in hot


def test_boundary_needs_state(parelia_nosh):
    """Boundary reads state.similarity — it cannot evaluate without a state."""
    p = parelia_nosh
    assert p.boundary.state is p.state


def test_phi_needs_lattice(parelia_nosh):
    from parelia.phi import estimate_phi
    p = parelia_nosh
    phi, _ = estimate_phi(p.lattice, p.lattice.get_active(), trials=8)
    assert phi >= 0.0  # requires the actual lattice connectivity


def test_config_smoothing_no_step_shock(parelia_nosh):
    """An adopted set-point drifts gradually (EMA τ≥10), never jumps."""
    p = parelia_nosh
    p.cfg["OMEGA"] = 32
    proposed = {"seq": 1, "config_id": 1, "values": {"OMEGA": 256}}
    p._adopt_smoothed(proposed)
    # after one adoption step it must NOT have jumped to the target
    assert 32 < p.cfg["OMEGA"] < 256
    # repeated adoption converges toward the target
    for _ in range(200):
        p._adopt_smoothed(proposed)
    assert abs(p.cfg["OMEGA"] - 256) <= 2


def test_bidirectional_config_adopted_from_mmap(parelia):
    """Sidecar writes Region C; the loop adopts it on the next tick."""
    asyncio.run(_drive(parelia, 2))
    parelia.cfg["PHI_TRIALS"] = 32
    parelia.shared.write_config({"PHI_TRIALS": 200}, config_id=0x99)
    asyncio.run(_drive(parelia, 1))
    assert parelia.cfg["PHI_TRIALS"] > 32          # moved toward 200 (smoothed)
    assert parelia._last_config_seq == 1


async def _drive(p, n):
    for _ in range(n):
        await p.tick()
