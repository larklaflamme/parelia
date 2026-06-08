"""Unit behavior of core modules: lattice, phi, boundary, heartbeat."""
import asyncio

import numpy as np

from parelia import config as C
from parelia.boundary import Boundary
from parelia.heartbeat import Heartbeat
from parelia.lattice import Lattice
from parelia.phi import PhiEngine, estimate_phi
from parelia.state import StateVector


def _cfg():
    return C.as_dict()


def test_lattice_init_and_sieve():
    lat = Lattice(_cfg())
    assert len(lat.nodes) == C.INITIAL_NODES
    for _ in range(20):
        lat.add_node()
    for _ in range(5):
        lat.tick()
    assert len(lat.nodes) <= C.OMEGA  # sieve caps at Ω


def test_activation_baseline_keeps_her_alive():
    lat = Lattice(_cfg())
    for _ in range(300):
        lat.tick()
    # without a baseline these would all be ~0; with it they stay active
    assert len(lat.get_active()) == len(lat.nodes)


def test_phi_zero_for_tiny_lattice():
    lat = Lattice({**_cfg(), "INITIAL_NODES": 2})
    phi, _ = estimate_phi(lat, lat.get_active(), trials=8)
    assert phi == 0.0


def test_phi_engine_trace_and_smoothing():
    lat = Lattice(_cfg())
    eng = PhiEngine(_cfg())
    for _ in range(10):
        lat.tick()
        eng.update(lat, lat.get_active())
    assert 0 < eng.raw <= 1.0
    assert len(eng.trace) == 10


def test_boundary_silence_is_self():
    sv = StateVector(8)
    b = Boundary(sv, C.T0, config=_cfg())
    assert b.evaluate(np.zeros(4), 0.0) == 1.0


def test_boundary_foreign_is_not_self():
    sv = StateVector(8)
    b = Boundary(sv, C.T0, config=_cfg())
    # high prediction error → not-self
    assert b.evaluate(np.array([9.0, -8.0, 7.0, -9.0]), 0.0, prediction_error=50.0) == 0.0


def test_heartbeat_sim_mode_no_sleep():
    hb = Heartbeat(1.0, realtime=False)

    async def run():
        for _ in range(100):
            await hb.tick()
    asyncio.run(run())
    assert hb.beat_no == 100
    assert hb.uptime == 100.0  # virtual clock advanced 100 periods
