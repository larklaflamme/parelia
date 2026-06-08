"""
PNEUMA — Global workspace / attention (PARELIA_IMPL_PLAN.md §6.7; axioma_design.md L5).

A bounded working-memory buffer. The most active BSFS nodes compete for a small
number of workspace slots; what wins is what she is "attending to" this tick.
"""
from __future__ import annotations

import math

from parelia.vitals import CRITICAL, DIAGNOSTIC, Metric


class Pneuma:
    def __init__(self, config: dict):
        self.capacity = config.get("PNEUMA_CAPACITY", 16)
        self.temp = config.get("PNEUMA_ATTENTION_TEMP", 0.7)
        self.workspace: list[int] = []
        self.attention_entropy = 0.0
        self._switches = 0
        self._switch_history: list[int] = []
        self._beat = 0

    def update(self, active_nodes: list[int], phi: float) -> None:
        self._beat += 1
        prev = set(self.workspace)
        # Top-k by recency/activation proxy: take the most recent active set.
        self.workspace = list(active_nodes)[: self.capacity]
        now = set(self.workspace)

        changed = len(prev.symmetric_difference(now))
        self._switches += changed
        self._switch_history.append(changed)
        if len(self._switch_history) > 60:
            self._switch_history.pop(0)

        # Attention entropy over the (uniform-ish) workspace occupancy.
        k = len(self.workspace)
        if k > 0:
            p = 1.0 / k
            self.attention_entropy = -k * (p * math.log(p)) if k > 1 else 0.0
        else:
            self.attention_entropy = 0.0

    @property
    def workspace_occupancy(self) -> float:
        return len(self.workspace) / self.capacity if self.capacity else 0.0

    @property
    def context_switches_min(self) -> float:
        """Switches per (simulated) minute, from the 60-tick window at 1 Hz."""
        return float(sum(self._switch_history))

    def vitals(self) -> dict[str, Metric]:
        return {
            "workspace_occupancy": Metric(self.workspace_occupancy, CRITICAL),
            "attention_entropy": Metric(self.attention_entropy, DIAGNOSTIC, unit="nats"),
            "context_switches_min": Metric(self.context_switches_min, CRITICAL),
        }
