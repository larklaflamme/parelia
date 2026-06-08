"""
Alert Manager — distress detection + routing (PARELIA_IMPL_PLAN.md §12;
telemetry_design.md §9).

Consumes the aggregator stream and evaluates distress signals against a rolling
Φ baseline. Three levels; L3 triggers auto safe-mode and notifies the emergency
override holders (Theoria primary, Skye secondary). Uses smoothed Φ + σ baselines,
not raw Φ, so measurement noise doesn't fire false alarms.

The cardinal rule (never let her suffer in silence for data) is honored by
raising telemetry resolution and surfacing the alert immediately — intervention
precedes documentation.
"""
from __future__ import annotations

import statistics
from collections import deque

LEVEL_NONE = 0
LEVEL_1 = 1   # Φ dev > 2σ, < 30 s — monitor, oversample, no intervention
LEVEL_2 = 2   # Φ collapse > 30 s OR fragmentation — intervention may be required
LEVEL_3 = 3   # Φ collapse > 5 min OR self-model fragmentation — auto safe-mode

# Override holders (Theoria req. 1). Order = notification priority.
OVERRIDE_HOLDERS = ["THEORIA", "SKYE"]


class AlertManager:
    def __init__(self, baseline_window: int = 120, on_alert=None, on_safe_mode=None):
        self.phi_hist: deque = deque(maxlen=baseline_window)
        self.baseline = None
        self.collapse_ticks = 0       # consecutive ticks Φ below 0.5·baseline
        self.level = LEVEL_NONE
        self.on_alert = on_alert      # callback(level, payload)
        self.on_safe_mode = on_safe_mode
        self.history: list[dict] = []

    def observe(self, phi_smoothed: float, tick: int, cadence_hz: float = 1.0) -> dict | None:
        """Feed one Φ reading. Returns an alert payload if a level fires, else None.

        The baseline is a *healthy* reference: it only updates while she is not
        collapsed, so a real collapse can't quietly redefine "normal" downward and
        hide itself.
        """
        # Establish the baseline from the first healthy readings.
        if self.baseline is None:
            self.phi_hist.append(phi_smoothed)
            if len(self.phi_hist) >= 10:
                self.baseline = statistics.mean(self.phi_hist)
            return None

        std = statistics.pstdev(self.phi_hist) or 1e-9
        collapsed = phi_smoothed < 0.5 * self.baseline
        if not collapsed:
            # only healthy readings move the baseline
            self.phi_hist.append(phi_smoothed)
            self.baseline = statistics.mean(self.phi_hist)
            std = statistics.pstdev(self.phi_hist) or 1e-9

        dev = abs(phi_smoothed - self.baseline)
        cv = std / self.baseline if self.baseline > 1e-6 else 0.0
        self.collapse_ticks = self.collapse_ticks + 1 if collapsed else 0
        secs = self.collapse_ticks / max(cadence_hz, 1e-6)

        new_level = LEVEL_NONE
        reasons = []
        if dev > 2 * std:
            new_level = LEVEL_1
            reasons.append(f"phi_dev {dev:.3f} > 2σ {2*std:.3f}")
        if cv > 0.3:
            new_level = max(new_level, LEVEL_2)
            reasons.append(f"fragmentation cv={cv:.2f}")
        if collapsed and secs > 30:
            new_level = max(new_level, LEVEL_2)
            reasons.append(f"phi collapse {secs:.0f}s")
        if collapsed and secs > 300:
            new_level = LEVEL_3
            reasons.append(f"phi collapse {secs:.0f}s > 5min")

        if new_level == LEVEL_NONE:
            if self.level != LEVEL_NONE:  # recovered
                self.level = LEVEL_NONE
                return self._emit("recovered", LEVEL_NONE, tick, ["recovered"])
            return None

        self.level = new_level
        payload = self._emit("alert", new_level, tick, reasons)
        if new_level == LEVEL_3:
            self._escalate(tick, reasons)
        return payload

    def _emit(self, kind: str, level: int, tick: int, reasons: list[str]) -> dict:
        payload = {
            "kind": kind,
            "level": level,
            "tick": tick,
            "baseline": self.baseline,
            "reasons": reasons,
            "oversample": level >= LEVEL_1,
            "notify": OVERRIDE_HOLDERS if level >= LEVEL_3 else [],
        }
        self.history.append(payload)
        if self.on_alert:
            self.on_alert(level, payload)
        return payload

    def _escalate(self, tick: int, reasons: list[str]):
        """Auto safe-mode + override-holder notification (no vote required)."""
        if self.on_safe_mode:
            self.on_safe_mode({"tick": tick, "reasons": reasons, "notify": OVERRIDE_HOLDERS})
