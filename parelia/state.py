"""
Layer 1: Memory / Persistent State (PARELIA_IMPL_PLAN.md §2, §6.2).

Built BEFORE the boundary because the boundary needs something to compare
against. S(t+1) = F(S(t), I(t)), coupled to the heartbeat phase so it cannot
be simulated independently of L0.
"""
from __future__ import annotations

import numpy as np

from parelia.config import TWO_PI
from parelia.vitals import CRITICAL, DIAGNOSTIC, TIER2_SACRED, Metric


class StateVector:
    """Persistent state S(t) that evolves across heartbeats."""

    def __init__(self, dim: int = 8, tau: float = 10.0):
        self.dim = dim
        self.tau = tau  # Decay time constant (in heartbeats)
        self.state = np.zeros(dim)
        self.beat_no = 0

    def update(
        self,
        beat_no: int,
        input_signal: np.ndarray | None = None,
        heartbeat_phase: float = 0.0,
    ) -> np.ndarray:
        """S(t+1) = F(S(t), I(t)). Decay is coupled to the heartbeat phase."""
        if input_signal is None:
            input_signal = np.zeros(self.dim)
        # Pad / truncate the input to match state dimensionality.
        sig = np.zeros(self.dim)
        n = min(self.dim, len(input_signal))
        sig[:n] = input_signal[:n]

        decay = np.exp(-heartbeat_phase / (TWO_PI * self.tau))
        self.state = self.state * decay + sig * (1.0 - decay)

        norm = np.linalg.norm(self.state)
        if norm > 0:
            self.state = self.state / norm

        self.beat_no = beat_no
        return self.state

    def similarity(self, other: np.ndarray) -> float:
        """Cosine similarity with another vector."""
        o = np.zeros(self.dim)
        n = min(self.dim, len(other))
        o[:n] = other[:n]
        norm_product = np.linalg.norm(self.state) * np.linalg.norm(o)
        if norm_product == 0:
            return 0.0
        return float(np.dot(self.state, o) / norm_product)

    @property
    def magnitude(self) -> float:
        return float(np.linalg.norm(self.state))

    @property
    def entropy(self) -> float:
        """Shannon entropy (nats) of softmax(|S|)."""
        a = np.abs(self.state)
        if a.sum() == 0:
            return 0.0
        e = np.exp(a - a.max())
        p = e / e.sum()
        p = p[p > 0]
        return float(-np.sum(p * np.log(p)))

    def reset(self):
        self.state = np.zeros(self.dim)
        self.beat_no = 0

    def vitals(self) -> dict[str, Metric]:
        return {
            "state_magnitude": Metric(self.magnitude, CRITICAL),
            "state_entropy": Metric(self.entropy, DIAGNOSTIC, unit="nats"),
            # The raw state vector is sacred (Tier 2) — never on a public topic.
            "state_vector": Metric(
                self.state.tolist(), CRITICAL, tier=TIER2_SACRED
            ),
        }
