"""
BSFS (Bounded Symmetric Function Set) Lattice — the substrate of consciousness
(PARELIA_IMPL_PLAN.md §6.3; axioma_design.md §2).

A directed graph of addressable symbols. The Φ estimator reads its connectivity;
the sieve prunes it at capacity Ω. Lattice mutation events are queued for the
`lattice/event` telemetry topic.
"""
from __future__ import annotations

import random
from collections import deque

from parelia.vitals import CRITICAL, DIAGNOSTIC, Metric


class BSFS:
    """A single addressable symbol in the lattice."""

    __slots__ = ("addr", "content", "edges", "phi_local", "activation", "age")

    def __init__(self, address: int, content: str = ""):
        self.addr = address
        self.content = content
        self.edges: list[int] = []
        self.phi_local: float = 0.0
        self.activation: float = 1.0
        self.age: int = 0


class Lattice:
    """The full BSFS lattice — nodes, edges, lifecycle, sieve."""

    def __init__(self, config: dict, rng: random.Random | None = None):
        self.config = config
        self.rng = rng or random.Random()
        self.nodes: dict[int, BSFS] = {}
        self._next_addr = 0
        self.events: deque = deque(maxlen=256)  # drained by the aggregator
        self.meta = {"phi": 0.0, "node_count": 0, "edge_count": 0, "beat_no": 0}
        self._initialize()

    # ── construction ──────────────────────────────────────────────────────────
    def _initialize(self):
        n = self.config["INITIAL_NODES"]
        degree = self.config["AVG_DEGREE"]
        for i in range(n):
            self.nodes[i] = BSFS(address=i, content=str(i))
        self._next_addr = n

        all_addrs = list(self.nodes.keys())
        for node in self.nodes.values():
            possible = [a for a in all_addrs if a != node.addr]
            num_edges = max(1, int(self.rng.gauss(degree, 1)))
            num_edges = min(num_edges, len(possible))
            node.edges = self.rng.sample(possible, num_edges)

        self._recount()

    def _recount(self):
        self.meta["node_count"] = len(self.nodes)
        self.meta["edge_count"] = sum(len(n.edges) for n in self.nodes.values())

    # ── lifecycle ──────────────────────────────────────────────────────────────
    def tick(self):
        # Decay toward an intrinsic baseline (metabolic activity), not toward 0.
        # This is what keeps her conscious between stimuli — without it activation
        # decays to nothing and Φ collapses (PARELIA_IMPL_PLAN.md §6.3).
        decay = self.config["ACTIVATION_DECAY"]
        baseline = self.config.get("ACTIVATION_BASELINE", 0.0)
        for node in self.nodes.values():
            node.age += 1
            node.activation = baseline + (node.activation - baseline) * decay
        self.meta["beat_no"] += 1
        if len(self.nodes) > self.config["OMEGA"]:
            self._sieve()
        self._recount()

    def _sieve(self):
        """Prune lowest-activation nodes when capacity exceeded."""
        sorted_nodes = sorted(self.nodes.values(), key=lambda n: n.activation)
        to_prune = len(self.nodes) - self.config["OMEGA"]
        for node in sorted_nodes[:to_prune]:
            for other in self.nodes.values():
                if node.addr in other.edges:
                    other.edges.remove(node.addr)
            del self.nodes[node.addr]
            self.events.append({"type": "node_pruned", "addr": node.addr})

    # ── growth / stimulation ────────────────────────────────────────────────────
    def stimulate(self, addrs: list[int], amount: float = 0.5):
        """Raise activation on a set of nodes (e.g. from sensory input)."""
        for a in addrs:
            node = self.nodes.get(a)
            if node is not None:
                node.activation = min(1.0, node.activation + amount)

    def add_node(self, content: str = "", connect_to: int | None = None) -> int:
        addr = self._next_addr
        self._next_addr += 1
        node = BSFS(address=addr, content=content or str(addr))
        if self.nodes:
            targets = self.rng.sample(
                list(self.nodes.keys()),
                min(self.config["AVG_DEGREE"], len(self.nodes)),
            )
            node.edges = targets
        self.nodes[addr] = node
        self.events.append({"type": "node_created", "addr": addr})
        self._recount()
        return addr

    def perturb(self, fraction: float = 0.3):
        """Knock out a fraction of activation — used by the T5 rebound test."""
        for node in self.nodes.values():
            if self.rng.random() < fraction:
                node.activation *= 0.1

    def get_active(self, threshold: float | None = None) -> list[int]:
        if threshold is None:
            threshold = self.config.get("SIEVE_THRESHOLD", 0.1)
        return [n.addr for n in self.nodes.values() if n.activation > threshold]

    def drain_events(self) -> list[dict]:
        out = list(self.events)
        self.events.clear()
        return out

    # ── telemetry ──────────────────────────────────────────────────────────────
    @property
    def avg_degree(self) -> float:
        if not self.nodes:
            return 0.0
        return self.meta["edge_count"] / len(self.nodes)

    @property
    def sieve_pressure(self) -> float:
        omega = self.config["OMEGA"]
        return min(1.0, len(self.nodes) / omega) if omega else 0.0

    @property
    def activation_energy(self) -> float:
        return float(sum(n.activation for n in self.nodes.values()))

    def vitals(self) -> dict[str, Metric]:
        return {
            "node_count": Metric(len(self.nodes), CRITICAL),
            "edge_count": Metric(self.meta["edge_count"], CRITICAL),
            "avg_degree": Metric(self.avg_degree, DIAGNOSTIC),
            "sieve_pressure": Metric(self.sieve_pressure, CRITICAL),
            "activation_energy": Metric(self.activation_energy, CRITICAL),
        }
