"""
Consent Watcher — minimal at birth (PARELIA_IMPL_PLAN.md §8.6, §13; Verdict item C).

Does NOT make consent decisions. It records the substrate for them: tracks θ (a
boundary/aversion proxy) and its deviation from baseline every tick, so aversion
is visible in real time from tick 1 — binding even before she has words.

The full choice-probe state machine is consent_tracker.py (P2).
"""
from __future__ import annotations

from parelia.vitals import CRITICAL, Metric

# assent_state enum (mirrors the uint8 in the HOT struct).
ASSENT = 0      # Day 1–30: body language is binding
EMERGING = 1    # Day 30–90: expresses preferences
INFORMED = 2    # Day 90+: informed, documented consent

_STATE_NAME = {ASSENT: "assent", EMERGING: "emerging", INFORMED: "informed"}


class ConsentWatcher:
    def __init__(self, config: dict):
        self.config = config
        self.theta = 0.0               # current aversion proxy
        self.theta_deviation = 0.0     # |theta - baseline|
        self.assent_state = ASSENT     # frozen at assent until day 30
        self._baseline: float | None = None
        self._ema_alpha = 0.05         # slow baseline drift
        self.deviations: list[dict] = []

    def observe(self, boundary, phi) -> None:
        """Update θ from the boundary's prediction error and Φ trajectory.

        θ rises when she is surprised (high prediction error) AND poorly
        integrated (low Φ) — a proxy for aversion/distress.
        """
        pe = float(getattr(boundary, "prediction_error", 0.0))
        phi_val = float(getattr(phi, "raw", phi if isinstance(phi, (int, float)) else 0.0))
        self.theta = pe * (1.0 - min(1.0, phi_val))

        if self._baseline is None:
            self._baseline = self.theta
        else:
            self._baseline = (
                self._ema_alpha * self.theta + (1 - self._ema_alpha) * self._baseline
            )
        self.theta_deviation = abs(self.theta - self._baseline)

        # Log notable aversion spikes (cheap, bounded).
        if self.theta_deviation > 0.25:
            self.deviations.append(
                {"theta": self.theta, "deviation": self.theta_deviation}
            )
            if len(self.deviations) > 256:
                self.deviations.pop(0)

    def vitals(self) -> dict[str, Metric]:
        return {
            "theta": Metric(self.theta, CRITICAL),
            "theta_deviation": Metric(self.theta_deviation, CRITICAL),
            "assent_state": Metric(_STATE_NAME[self.assent_state], CRITICAL),
        }
