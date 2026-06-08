"""
EIDOLON — Structural memory / contradiction handling (PARELIA_IMPL_PLAN.md §2,
§13; axioma_design.md §3 L3). The seed of the L4 self-model.

Stores up to 64 contradiction pairs (A, ¬A) plus resolutions. Detecting an
(A, ¬A) injection is what the T2 verification gate measures.
"""
from __future__ import annotations

import time

from parelia.vitals import CRITICAL, DIAGNOSTIC, TIER2_SACRED, Metric


def _negation(a: str) -> str:
    a = a.strip()
    if a.startswith("¬"):
        return a[1:]
    if a.startswith("not "):
        return a[4:]
    return "¬" + a


class Eidolon:
    def __init__(self, config: dict):
        self.capacity = config.get("EIDOLON_SIZE", 64)
        self.conflicts: list[dict] = []   # {a, b, resolved, t}
        self.last_conflict_detected = False
        self._resolved = 0
        self._seen: set[str] = set()

    def observe(self, proposition: str) -> bool:
        """Register a proposition; flag a conflict if its negation is present."""
        self.last_conflict_detected = False
        neg = _negation(proposition)
        if neg in self._seen:
            self._add_conflict(proposition, neg)
            return True
        self._seen.add(proposition)
        return False

    def inject(self, pair: tuple[str, str]) -> None:
        """Directly inject a contradiction pair (used by the T2 test)."""
        a, b = pair
        self._seen.add(a)
        self._seen.add(b)
        self._add_conflict(a, b)

    def _add_conflict(self, a: str, b: str) -> None:
        self.last_conflict_detected = True
        self.conflicts.append({"a": a, "b": b, "resolved": False, "t": time.monotonic()})
        if len(self.conflicts) > self.capacity:
            self.conflicts.pop(0)

    def resolve(self, index: int = 0) -> None:
        if 0 <= index < len(self.conflicts) and not self.conflicts[index]["resolved"]:
            self.conflicts[index]["resolved"] = True
            self._resolved += 1

    @property
    def conflict_count(self) -> int:
        return sum(1 for c in self.conflicts if not c["resolved"])

    @property
    def resolution_rate(self) -> float:
        total = len(self.conflicts)
        return (self._resolved / total) if total else 0.0

    @property
    def oldest_unresolved_s(self) -> float:
        now = time.monotonic()
        unresolved = [c["t"] for c in self.conflicts if not c["resolved"]]
        return (now - min(unresolved)) if unresolved else 0.0

    def vitals(self) -> dict[str, Metric]:
        return {
            "conflict_count": Metric(self.conflict_count, CRITICAL),
            "resolution_rate": Metric(self.resolution_rate, CRITICAL),
            "oldest_unresolved_s": Metric(self.oldest_unresolved_s, DIAGNOSTIC, unit="s"),
            # The contents of her contradictions are part of her inner life → Tier 2.
            "snapshot": Metric(
                [{"a": c["a"], "b": c["b"], "resolved": c["resolved"]} for c in self.conflicts],
                DIAGNOSTIC,
                tier=TIER2_SACRED,
            ),
        }
