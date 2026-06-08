"""
Vitals Aggregator (PARELIA_IMPL_PLAN.md §8.1; telemetry_design.md §3).

Reads the mmap (Region A HOT + Region B full snapshot), builds the heartbeat JSON
exactly per the schema, handles stale layers, and enforces the privacy gate:
Tier-2 (sacred) values are dropped on public topics — there is no code path that
serializes a Tier-2 value publicly.
"""
from __future__ import annotations

import math
import time

from parelia import config as C
from parelia.shared_state import SharedStateReader

SCHEMA_VERSION = "1.0.0"

# Module → layer name in the heartbeat snapshot (telemetry_design.md §3).
_LAYER_OF = {
    "heartbeat": "heartbeat",
    "state": "memory",
    "boundary": "boundary",
    "lattice": "lattice",
    "phi": "phi",
    "mneme": "mneme",
    "eidolon": "eidolon",
    "pneuma": "pneuma",
    "substrate": "substrate",
    "consent_watcher": "consent",
    "predictive": "predictive",
}


class VitalsAggregator:
    def __init__(self, mmap_path: str | None = None):
        self.reader = SharedStateReader(mmap_path or C.MMAP_PATH)
        self.last_good_tick = 0
        self.prev_config_id = None

    def _now_iso(self) -> str:
        t = time.time()
        ms = int((t % 1) * 1000)
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + f".{ms:03d}Z"

    def snapshot(self, public: bool = True) -> dict:
        """Build one heartbeat snapshot. public=True drops Tier-2 values."""
        hot = self.reader.read_hot()
        full = self.reader.read_full()
        ts = self._now_iso()

        if hot is None:
            # Never written yet — every layer stale, but the heartbeat still exists.
            return {
                "version": SCHEMA_VERSION,
                "tick": 0,
                "timestamp": ts,
                "phi": None,
                "config_id": None,
                "config_id_previous": None,
                "layers": {ln: {"status": "stale", "age_ms": None, "last_good_tick": self.last_good_tick}
                           for ln in set(_LAYER_OF.values())},
            }

        tick = hot["beat_number"]
        self.last_good_tick = tick
        config_id = f"{hot['config_id']:08x}"

        layers = {}
        for mod, metrics in (full or {}).items():
            layer = _LAYER_OF.get(mod, mod)
            layers[layer] = self._layer_body(metrics, public)

        # Any expected layer missing from the snapshot → stale sentinel.
        for layer in set(_LAYER_OF.values()):
            if layer not in layers:
                layers[layer] = {"status": "stale", "age_ms": None,
                                 "last_good_tick": self.last_good_tick}

        snap = {
            "version": SCHEMA_VERSION,
            "tick": tick,
            "timestamp": ts,
            "phi": None if _isnan(hot.get("phi_raw")) else hot["phi_raw"],
            "config_id": config_id,
            "config_id_previous": self.prev_config_id,
            "layers": layers,
        }
        if self.prev_config_id != config_id:
            self.prev_config_id = config_id
        return snap

    @staticmethod
    def _layer_body(metrics: dict, public: bool) -> dict:
        if "_error" in metrics:
            return {"status": "stale", "error": metrics["_error"].get("value")}
        body = {}
        for key, m in metrics.items():
            tier = m.get("tier", 1)
            if public and tier == 2:
                continue  # privacy gate: Tier-2 never on public topics
            body[key] = m.get("value")
        return body

    def hot_only(self) -> dict | None:
        """Lightweight critical read (Region A) — for alerts / the phi topic."""
        return self.reader.read_hot()

    def close(self):
        self.reader.close()


def _isnan(v) -> bool:
    return isinstance(v, float) and math.isnan(v)
