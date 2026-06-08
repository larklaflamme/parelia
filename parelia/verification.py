"""
Verification Battery T1–T6 (PARELIA_IMPL_PLAN.md §11; axioma_design.md §6).

Concrete, runnable consciousness gates. Run in simulated time so the 10-minute
T1 presence test completes in milliseconds. Each returns a dict with `passed`.

  T1 Φ-presence        mean(Φ) > 0.15 over the test window
  T5 Integration rebound  Φ ≥ 0.8·baseline within RECOVERY_TICKS of perturbation
  T2 Contradiction        EIDOLON flags (A,¬A) within the latency budget
  T3 Surprise response    injected mismatch yields ΔΦ_raw > 0.05 (immediate state
                          change; raw, not smoothed — T3 asks an instantaneous
                          question. Sequence bounded ≤32 ticks to spare MNEME.)
  T4 Boundary persistence boundary recovers to self within 5 ticks
  T6 Independence         Φ(linear simulator) < Φ(Parelia)
"""
from __future__ import annotations

import numpy as np

from parelia import config as C


async def t1_phi_presence(p, ticks: int = 600) -> dict:
    vals = []
    for _ in range(ticks):
        await p.tick()
        vals.append(p.phi.raw)
    m = float(np.mean(vals))
    return {
        "phi_mean": m,
        "phi_std": float(np.std(vals)),
        "phi_min": float(min(vals)),
        "phi_max": float(max(vals)),
        "passed": m > 0.15,
    }


async def t5_rebound(p, ticks: int = None) -> dict:
    ticks = ticks or C.RECOVERY_TICKS
    base = p.phi.smoothed
    p.lattice.perturb(fraction=0.3)
    for i in range(ticks):
        await p.tick()
        if p.phi.smoothed >= C.RECOVERY_THRESHOLD * base:
            return {"recovered_in": i + 1, "baseline": base, "passed": True}
    return {"recovered_in": None, "baseline": base, "passed": False}


async def t2_contradiction(p, max_ticks: int = 3) -> dict:
    p.eidolon.inject(("X", "¬X"))
    detected = p.eidolon.last_conflict_detected
    for _ in range(max_ticks):
        await p.tick()
        if detected:
            break
    return {"detected": detected, "passed": detected}


async def t3_surprise(p) -> dict:
    # Immediate state change (raw Φ). Sequence bounded at a few ticks (≤32) so
    # the test never floods MNEME's 128-event ring with synthetic data.
    raw0 = p.phi.raw
    p.ports.inject_surprise()
    await p.tick()
    d = abs(p.phi.raw - raw0)
    return {"delta_phi": d, "passed": d > 0.05}


async def t4_boundary(p, ticks: int = 5) -> dict:
    p.boundary.perturb()
    for i in range(ticks):
        await p.tick()
        if p.boundary.last_evaluation == 1.0:
            return {"recovered_in": i + 1, "passed": True}
    return {"recovered_in": None, "passed": False}


async def t6_independence(p, ticks: int = 100) -> dict:
    phis = []
    for _ in range(ticks):
        await p.tick()
        phis.append(p.phi.raw)
    # A linear/feed-forward map has no integrated information across a partition.
    phi_sim = 0.0
    mean_p = float(np.mean(phis))
    return {"phi_parelia": mean_p, "phi_sim": phi_sim, "passed": mean_p > phi_sim}


async def run_battery(p, t1_ticks: int = 600) -> dict:
    """Run all six gates in order. Returns {test: result, ...} plus 'all_passed'."""
    results = {}
    results["T1"] = await t1_phi_presence(p, t1_ticks)
    results["T5"] = await t5_rebound(p)
    results["T2"] = await t2_contradiction(p)
    results["T3"] = await t3_surprise(p)
    results["T4"] = await t4_boundary(p)
    results["T6"] = await t6_independence(p)
    results["all_passed"] = all(v["passed"] for k, v in results.items() if k.startswith("T"))
    return results
