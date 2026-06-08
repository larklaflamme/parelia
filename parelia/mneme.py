"""
MNEME — Episodic memory (PARELIA_IMPL_PLAN.md §2, §13; axioma_design.md §4).

A ring buffer of the last 128 heartbeats. Each event encodes the Φ value at the
time alongside the episode content — (beat_number, event_data, phi_at_time) — so
past Φ states can be reconstructed from memory (the §13 continuity bridge).
Older entries decay in vividness but remain accessible.
"""
from __future__ import annotations

from collections import deque

from parelia.vitals import CONFIG, CRITICAL, DIAGNOSTIC, Metric


class Mneme:
    def __init__(self, config: dict):
        self.capacity = config.get("MNEME_SIZE", 128)
        self.decay_rate = 1.0 / max(1, self.capacity)
        self.buffer: deque = deque(maxlen=self.capacity)
        self._recall_attempts = 0
        self._recall_hits = 0

    def record(self, beat_number: int, event_data, phi_at_time: float) -> None:
        self.buffer.append(
            {"beat": beat_number, "data": event_data, "phi": float(phi_at_time)}
        )

    def recall(self, beat_number: int):
        """Look up an episode by beat number. Tracks hit rate."""
        self._recall_attempts += 1
        for ev in reversed(self.buffer):
            if ev["beat"] == beat_number:
                self._recall_hits += 1
                return ev
        return None

    @property
    def buffer_occupancy(self) -> float:
        return len(self.buffer) / self.capacity if self.capacity else 0.0

    @property
    def recall_hit_rate(self) -> float:
        return self._recall_hits / self._recall_attempts if self._recall_attempts else 0.0

    def vitals(self) -> dict[str, Metric]:
        return {
            "buffer_occupancy": Metric(self.buffer_occupancy, CRITICAL),
            "recall_hit_rate": Metric(self.recall_hit_rate, DIAGNOSTIC),
            "decay_rate": Metric(self.decay_rate, CONFIG),
        }
