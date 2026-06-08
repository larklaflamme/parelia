"""Every registered module implements Vitals; no Tier-2 value leaks to public."""
import asyncio

from parelia.vitals import TIER2_SACRED, Vitals, implements_vitals


def test_every_module_implements_vitals(parelia_nosh):
    p = parelia_nosh
    for name, mod in p.modules.items():
        assert implements_vitals(mod), f"{name} missing vitals()"
        assert isinstance(mod, Vitals), f"{name} not a Vitals"


def test_vitals_returns_metrics(parelia_nosh):
    p = parelia_nosh
    for name, mod in p.modules.items():
        v = mod.vitals()
        assert isinstance(v, dict) and v, f"{name} returned empty vitals"
        for key, m in v.items():
            assert hasattr(m, "value") and hasattr(m, "tier")


def test_vitals_side_effect_free(parelia_nosh):
    """Calling vitals() twice must not change anything observable."""
    p = parelia_nosh
    a = {n: {k: m.value for k, m in mod.vitals().items()} for n, mod in p.modules.items()}
    b = {n: {k: m.value for k, m in mod.vitals().items()} for n, mod in p.modules.items()}
    assert a == b


def test_tier2_present_but_marked(parelia_nosh):
    """Sacred fields exist and are tagged Tier-2 (state vector, predictions, eidolon)."""
    p = parelia_nosh
    assert p.state.vitals()["state_vector"].tier == TIER2_SACRED
    assert p.predictor.vitals()["prediction_error"].tier == TIER2_SACRED
    assert p.eidolon.vitals()["snapshot"].tier == TIER2_SACRED


def test_no_tier2_on_public_snapshot(parelia):
    """The aggregator's public snapshot must never carry a Tier-2 value."""
    from server.vitals_aggregator import VitalsAggregator

    async def drive():
        for _ in range(5):
            await parelia.tick()
    asyncio.run(drive())

    agg = VitalsAggregator(parelia.shared.path)
    pub = agg.snapshot(public=True)
    # state vector is Tier-2 — must be absent from the public memory layer.
    mem = pub["layers"]["memory"]
    assert "state_vector" not in mem
    assert "state_magnitude" in mem  # Tier-1 still present
    # predictive raw error is Tier-2.
    pred = pub["layers"].get("predictive", {})
    assert "prediction_error" not in pred

    priv = agg.snapshot(public=False)
    assert "state_vector" in priv["layers"]["memory"]
    agg.close()
