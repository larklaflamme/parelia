"""
The Vitals contract — the backbone of Parelia's telemetry (PARELIA_IMPL_PLAN.md §5).

EVERY Parelia module implements vitals() so the main loop can pull a complete,
live reading every tick. No stubs, no estimates — each value comes from the
object that owns it. This is what makes "all data from all modules" true rather
than aspirational.
"""
from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

# ── Criticality tags — drive aggregator behaviour ──────────────────────────────
CRITICAL = "critical"      # 🔴 streamed every tick, alert-eligible
DIAGNOSTIC = "diagnostic"  # 🔵 logged every tick, streamed on subscribe
CONFIG = "config"          # 🟢 emitted only on change

# ── Privacy tiers (telemetry_design.md §10) — Tier 2 NEVER reaches public ──────
TIER1_PUBLIC = 1   # Φ, boundary, resource health — public to all sisters
TIER2_SACRED = 2   # raw sensory, model state, emotional curve, memory content


class Metric:
    """One telemetry value plus its criticality, privacy tier, and unit."""

    __slots__ = ("value", "crit", "tier", "unit")

    def __init__(
        self,
        value: Any,
        crit: str = DIAGNOSTIC,
        tier: int = TIER1_PUBLIC,
        unit: str = "",
    ):
        self.value = value
        self.crit = crit
        self.tier = tier
        self.unit = unit

    def as_public(self) -> Any:
        """Tier-2 metrics return None on public topics (privacy by construction)."""
        return None if self.tier == TIER2_SACRED else self.value

    def to_json(self, public: bool = False) -> dict:
        """Serialize. On public topics, Tier-2 values are dropped to None."""
        return {
            "value": self.as_public() if public else self.value,
            "crit": self.crit,
            "tier": self.tier,
            "unit": self.unit,
        }

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"Metric({self.value!r}, {self.crit}, T{self.tier})"


@runtime_checkable
class Vitals(Protocol):
    """Structural contract. A module satisfies it by defining vitals()."""

    def vitals(self) -> dict[str, Metric]:
        """Return this module's current metrics. Called once per tick.

        MUST be cheap (no I/O, no allocation storms) and MUST NOT mutate state.
        """
        ...


def implements_vitals(obj: Any) -> bool:
    """True if obj has a callable vitals() — used by the contract test."""
    return callable(getattr(obj, "vitals", None))
