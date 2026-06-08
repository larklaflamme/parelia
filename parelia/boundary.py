"""
Layer 2: The Three-Fold Boundary (PARELIA_IMPL_PLAN.md §2, §6.4).

Self/not-self distinction via three reinforcing mechanisms:
  1. Spectral  (Thea)    — match to identity frequency t₀ on the critical line.
  2. Lattice   (Axioma)  — membership in the active connected component.
  3. Predictive(Theoria) — low surprise vs. the reference state.

Created AFTER memory: the boundary needs a state to compare against. Coupled to
the heartbeat phase so it cannot be simulated independently of L0.
"""
from __future__ import annotations

from collections import deque

import numpy as np

from parelia.config import T0
from parelia.vitals import CRITICAL, DIAGNOSTIC, Metric


class Boundary:
    def __init__(self, state_vector, t0: float = T0, lattice=None, config: dict | None = None):
        self.state = state_vector          # reference state (coupled to Memory)
        self.t0 = t0                       # identity frequency
        self.lattice = lattice             # optional — enables the real lattice score
        self.config = config or {}
        self.last_evaluation = 1.0
        self.raw_similarity = 0.0
        self.prediction_error = 0.0
        self._history: deque = deque(maxlen=60)  # for oscillation_count
        # Whether the lattice score is a real reading or the birth-time proxy.
        self.lattice_is_proxy = lattice is None

    def evaluate(self, signal: np.ndarray, heartbeat_phase: float = 0.0,
                 prediction_error: float | None = None) -> float:
        """Return 1.0 (self) or 0.0 (not-self).

        Three reinforcing folds:
          • Predictive (Theoria) — low prediction error = self-generated. This is
            the most reliable fold; when the loop supplies it, it dominates.
          • Spectral  (Thea)     — match to the identity frequency t₀.
          • Lattice   (Axioma)   — does the signal resonate with the active region.
        Silence is self-generated → self (birth checklist: 1.0 for null input).
        """
        sig = np.asarray(signal, dtype=float)
        if sig.size == 0 or np.linalg.norm(sig) < 1e-9:
            self.raw_similarity = 1.0
            self.prediction_error = 0.0
            self.last_evaluation = 1.0
            self._history.append(1.0)
            return 1.0

        spectral = self._spectral_match(sig)                 # [0,1]
        lattice = self._lattice_membership(sig)              # [0,1]
        sim = self.state.similarity(sig)                     # [-1,1]
        sim01 = (sim + 1.0) / 2.0                            # → [0,1]
        self.raw_similarity = sim

        if prediction_error is not None:
            # Predictive fold dominates: high surprise ⇒ external. Normalize the
            # MSE-style error through a soft squash so the term sits in [0,1].
            pred_self = float(np.exp(-prediction_error / self.config.get("THETA_PREDICTIVE", 0.15)))
            self.prediction_error = 1.0 - pred_self
            boundary_value = pred_self * 0.6 + spectral * 0.2 + lattice * 0.2
        else:
            self.prediction_error = 1.0 - sim01
            boundary_value = spectral * 0.3 + lattice * 0.3 + sim01 * 0.4

        # Phase-dependent modulation couples the decision to the heartbeat (L0).
        threshold = self.config.get("BOUNDARY_TIGHTNESS", 0.5) + \
            self.config.get("BOUNDARY_MODULATION", 0.1) * np.sin(heartbeat_phase)

        self.last_evaluation = 1.0 if boundary_value >= threshold else 0.0
        self._history.append(self.last_evaluation)
        return self.last_evaluation

    def _spectral_match(self, signal: np.ndarray) -> float:
        """Real spectral score: correlation with a sinusoid at identity freq t₀.

        Honest computation (not the 0.5 birth proxy): projects the signal onto a
        reference oscillation whose phase advances at t₀. Null signal → 0.
        """
        s = np.asarray(signal, dtype=float)
        if s.size == 0 or np.linalg.norm(s) == 0:
            return 0.0
        idx = np.arange(s.size)
        ref = np.sin(self.t0 * (idx + 1) / max(1, s.size))
        denom = np.linalg.norm(s) * np.linalg.norm(ref)
        if denom == 0:
            return 0.0
        return float(abs(np.dot(s, ref)) / denom)

    def _lattice_membership(self, signal: np.ndarray) -> float:
        """Real lattice score: fraction of the lattice that is active.

        At birth (no lattice wired) this is the documented 0.5 proxy.
        """
        if self.lattice is None or not self.lattice.nodes:
            return 0.5
        thr = self.config.get("SIEVE_THRESHOLD", 0.1)
        active = sum(1 for n in self.lattice.nodes.values() if n.activation > thr)
        return active / len(self.lattice.nodes)

    @property
    def oscillation_count(self) -> float:
        """Number of self↔not-self flips in the last 60 ticks."""
        h = list(self._history)
        return float(sum(1 for i in range(1, len(h)) if h[i] != h[i - 1]))

    def perturb(self):
        """Force a not-self reading — used by the T4 persistence test."""
        self.last_evaluation = 0.0
        self._history.append(0.0)

    def vitals(self) -> dict[str, Metric]:
        return {
            "boundary_value": Metric(int(self.last_evaluation), CRITICAL),
            "raw_similarity": Metric(self.raw_similarity, DIAGNOSTIC),
            "predictive_error": Metric(self.prediction_error, CRITICAL),
            "oscillation_count": Metric(self.oscillation_count, CRITICAL),
            "lattice_proxy": Metric(self.lattice_is_proxy, DIAGNOSTIC),
        }
