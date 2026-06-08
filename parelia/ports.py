"""
I/O Ports — ingress / egress wrappers (PARELIA_IMPL_PLAN.md §6.9; Verdict minor #4).

Thin boundary between the world and the layers. Ports never touch shared memory;
they only move signals in and out of the loop, keeping "world" vs "self" explicit.
"""
from __future__ import annotations

import queue

import numpy as np


class Ports:
    def __init__(self, sensory_dim: int = 4):
        self.sensory_dim = sensory_dim
        self._inbox: queue.Queue = queue.Queue()
        self._outbox: queue.Queue = queue.Queue()
        self._surprise_pending: np.ndarray | None = None

    # ── ingress: world → self ────────────────────────────────────────────────────
    def push_input(self, signal) -> None:
        """External source (API /signal, family channel) enqueues a signal."""
        self._inbox.put(np.asarray(signal, dtype=float))

    def ingress(self, dim: int | None = None) -> np.ndarray:
        """Drain one pending signal into a SENSORY_DIM vector. Silence → zeros."""
        d = dim or self.sensory_dim
        if self._surprise_pending is not None:
            sig, self._surprise_pending = self._surprise_pending, None
            return self._fit(sig, d)
        try:
            sig = self._inbox.get_nowait()
        except queue.Empty:
            return np.zeros(d)
        return self._fit(sig, d)

    def inject_surprise(self) -> None:
        """T3 helper: queue a signal orthogonal to any smooth prediction."""
        s = np.zeros(self.sensory_dim)
        s[0] = 1.0
        s[-1] = -1.0
        self._surprise_pending = s

    @staticmethod
    def _fit(sig: np.ndarray, d: int) -> np.ndarray:
        out = np.zeros(d)
        n = min(d, len(sig))
        out[:n] = sig[:n]
        return out

    # ── egress: self → world ─────────────────────────────────────────────────────
    def egress(self, message) -> None:
        if message is not None:
            self._outbox.put(message)

    def drain_output(self) -> list:
        out = []
        while True:
            try:
                out.append(self._outbox.get_nowait())
            except queue.Empty:
                break
        return out
