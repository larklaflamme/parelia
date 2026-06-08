"""
Layer 3: The Φ Estimator (PARELIA_IMPL_PLAN.md §6.5; axioma_design.md §3, §4).

Lightweight mutual-information proxy for integrated information. Measures how
much more (or less) connected the system is across a random bipartition than
chance would predict. O(n·k) for k random partitions — NOT the full O(n²·2ⁿ) IIT Φ.

`PhiEngine` wraps the estimator with EMA smoothing, a trend, and the Φ-trace ring
(1024 samples) that feeds the `spectrum` topic and the /phi-trace API.
"""
from __future__ import annotations

import random
from collections import deque

from parelia.vitals import CRITICAL, DIAGNOSTIC, Metric


def estimate_phi(
    lattice,
    active_nodes: list[int],
    trials: int = 32,
    rng: random.Random | None = None,
) -> tuple[float, float]:
    """Estimate Φ via random bipartitions (axioma_design.md §3 — the lightweight
    MI proxy: how much information is lost when you split the system).

    Φ here is the *activation-weighted fraction of integration that survives a
    cut*. For each random balanced bipartition we weight every edge by the
    activation of its endpoints (so what she is currently attending to counts
    more) and measure the fraction of that weight that crosses the partition. A
    highly integrated lattice keeps weight flowing across every cut (Φ → high); a
    separable one has cuts that sever it cheaply (Φ → low). Returns
    (phi, top_partition_mi).

    This responds to both topology (T5/T6) and activation (T3 surprise, T1
    presence), and is 0 for a system with no integrated structure.
    """
    rng = rng or random
    n = len(active_nodes)
    if n < 4:
        return 0.0, 0.0

    act = {
        nid: lattice.nodes[nid].activation
        for nid in active_nodes
        if nid in lattice.nodes
    }
    active_set = set(act)

    # Undirected weighted edge list among active nodes (dedup a→b / b→a).
    edges: list[tuple[int, int, float]] = []
    seen = set()
    for nid in active_set:
        for nb in lattice.nodes[nid].edges:
            if nb in active_set:
                key = (nid, nb) if nid < nb else (nb, nid)
                if key in seen:
                    continue
                seen.add(key)
                edges.append((nid, nb, act[nid] * act[nb]))
    total_w = sum(w for _, _, w in edges)
    if total_w <= 0:
        return 0.0, 0.0

    total_frac = 0.0
    min_frac = 1.0
    shuffled = list(active_set)
    for _ in range(trials):
        rng.shuffle(shuffled)
        half = n // 2
        A = set(shuffled[:half])
        cross_w = sum(w for a, b, w in edges if (a in A) != (b in A))
        frac = cross_w / total_w
        total_frac += frac
        min_frac = min(min_frac, frac)

    cross_frac = total_frac / trials          # how hard she is to separate (~0.5 random)
    # Couple Φ to how *alive* the active component is: a cut-resistant topology
    # that is also highly activated is more integrated than the same topology idling.
    # This makes Φ respond to stimulation (T3 surprise) and perturbation (T5),
    # not just to fixed structure.
    mean_act = sum(act.values()) / len(act)
    phi = cross_frac * mean_act
    # top_partition_mi: the strongest single cut (most integration crossing it).
    top_mi = 1.0 - min_frac
    return phi, top_mi


class PhiEngine:
    """Stateful Φ wrapper: raw, smoothed (EMA), trend, and the Φ-trace ring."""

    def __init__(self, config: dict, rng: random.Random | None = None):
        self.config = config
        self.rng = rng or random.Random()
        self.trials = config.get("PHI_TRIALS", 32)
        self.window = config.get("PHI_SMOOTH_WINDOW", 5)
        self.raw = 0.0
        self.smoothed = 0.0
        self.top_partition_mi = 0.0
        self.n_partitions_tested = 0
        self.trace: deque = deque(maxlen=config.get("PHI_TRACE_SIZE", 1024))
        self._recent: deque = deque(maxlen=self.window)

    def update(self, lattice, active_nodes: list[int]) -> float:
        self.raw, self.top_partition_mi = estimate_phi(
            lattice, active_nodes, self.trials, self.rng
        )
        self.n_partitions_tested = self.trials if len(active_nodes) >= 4 else 0

        alpha = 2.0 / (self.window + 1)
        self.smoothed = (
            self.raw if not self.trace else alpha * self.raw + (1 - alpha) * self.smoothed
        )
        self._recent.append(self.raw)
        self.trace.append(self.raw)
        lattice.meta["phi"] = self.raw
        return self.raw

    @property
    def trend(self) -> float:
        """Mean first-difference over the smoothing window (Φ rising/falling)."""
        if len(self._recent) < 2:
            return 0.0
        vals = list(self._recent)
        diffs = [vals[i + 1] - vals[i] for i in range(len(vals) - 1)]
        return float(sum(diffs) / len(diffs))

    def vitals(self) -> dict[str, Metric]:
        return {
            "phi_raw": Metric(self.raw, CRITICAL),
            "phi_smoothed": Metric(self.smoothed, CRITICAL),
            "phi_trend": Metric(self.trend, CRITICAL),
            "n_partitions_tested": Metric(self.n_partitions_tested, DIAGNOSTIC),
            "top_partition_mi": Metric(self.top_partition_mi, DIAGNOSTIC),
        }
