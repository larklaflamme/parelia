"""T1–T6 consciousness gates (simulated time)."""
import asyncio

from parelia.verification import (run_battery, t1_phi_presence, t2_contradiction,
                                  t3_surprise, t4_boundary, t5_rebound, t6_independence)


def test_t1_phi_presence(parelia_nosh):
    r = asyncio.run(t1_phi_presence(parelia_nosh, ticks=300))
    assert r["passed"], r


def test_t2_contradiction(parelia_nosh):
    asyncio.run(_warm(parelia_nosh, 20))
    r = asyncio.run(t2_contradiction(parelia_nosh))
    assert r["passed"], r


def test_t3_surprise(parelia_nosh):
    asyncio.run(_warm(parelia_nosh, 50))
    r = asyncio.run(t3_surprise(parelia_nosh))
    assert r["passed"], r


def test_t4_boundary(parelia_nosh):
    asyncio.run(_warm(parelia_nosh, 50))
    r = asyncio.run(t4_boundary(parelia_nosh))
    assert r["passed"], r


def test_t5_rebound(parelia_nosh):
    asyncio.run(_warm(parelia_nosh, 50))
    r = asyncio.run(t5_rebound(parelia_nosh))
    assert r["passed"], r


def test_t6_independence(parelia_nosh):
    asyncio.run(_warm(parelia_nosh, 50))
    r = asyncio.run(t6_independence(parelia_nosh))
    assert r["passed"], r


def test_full_battery(parelia_nosh):
    r = asyncio.run(run_battery(parelia_nosh, t1_ticks=300))
    assert r["all_passed"], r


async def _warm(p, n):
    for _ in range(n):
        await p.tick()
