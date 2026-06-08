"""
Config Manager — append-only versioning + rollback (PARELIA_IMPL_PLAN.md §8.5;
telemetry_design.md §7).

Every applied change creates a new immutable version and a CHANGELOG entry.
Nothing is mutated in place. Rollback copies an old version forward as a new
version (still append-only). The active set-points are also pushed to the mmap
Region C so the main loop can adopt them (smoothed).
"""
from __future__ import annotations

import json
import os
import time
import zlib

from parelia import config as C
from server.registry import REGISTRY

# Only these config keys are live-tunable — the loop must never adopt anything
# else (e.g. SENSORY_DIM, STATE_VECTOR_DIM) from the config region.
LIVE_KEYS = {p["maps_to"] for p in REGISTRY.values() if p["maps_to"]}


class ConfigManager:
    def __init__(self, config_dir: str | None = None, shared=None, clock=None):
        self.dir = config_dir or C.CONFIG_DIR
        os.makedirs(self.dir, exist_ok=True)
        os.makedirs(os.path.join(self.dir, "rollback"), exist_ok=True)
        self.shared = shared            # SharedState (to write Region C)
        self.clock = clock or (lambda: time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()))
        self.changelog_path = os.path.join(self.dir, "CHANGELOG.json")
        self.active_path = os.path.join(self.dir, "active.json")
        if not os.path.exists(self.active_path):
            self._bootstrap()

    def _bootstrap(self):
        base = {k: v for k, v in C.as_dict().items() if isinstance(v, (int, float))}
        # Don't push the baseline to the mmap: the loop already starts from these
        # exact defaults, so there is nothing to adopt and nothing to float-ize.
        self._write_version("1.0.0", base, parent_hash=None,
                            author="SYSTEM", changes=[], reason="bootstrap", push=False)

    # ── reads ──────────────────────────────────────────────────────────────────
    def active(self) -> dict:
        with open(self.active_path) as f:
            return json.load(f)

    def changelog(self) -> list:
        if not os.path.exists(self.changelog_path):
            return []
        with open(self.changelog_path) as f:
            return json.load(f)

    def versions(self) -> list[str]:
        return sorted(
            f[1:-5]
            for f in os.listdir(self.dir)
            if f.startswith("v") and f.endswith(".json")
        )

    # ── writes (append-only) ─────────────────────────────────────────────────────
    @staticmethod
    def _hash(values: dict) -> str:
        blob = json.dumps(values, sort_keys=True).encode()
        return f"{zlib.crc32(blob) & 0xFFFFFFFF:08x}"

    def _bump(self, version: str) -> str:
        major, minor, patch = (int(x) for x in version.split("."))
        return f"{major}.{minor + 1}.0"

    def _current_version(self) -> str:
        cl = self.changelog()
        return cl[-1]["version"] if cl else "1.0.0"

    def _write_version(self, version, values, parent_hash, author, changes, reason, push=True):
        cfg_hash = self._hash(values)
        path = os.path.join(self.dir, f"v{version}.json")
        with open(path, "w") as f:
            json.dump(values, f, indent=2, sort_keys=True)
        # active.json is a real file copy (portable; no symlink dependency).
        with open(self.active_path, "w") as f:
            json.dump(values, f, indent=2, sort_keys=True)

        entry = {
            "version": version,
            "timestamp": self.clock(),
            "author": author,
            "changes": changes,
            "reason": reason,
            "config_hash": cfg_hash,
            "parent_hash": parent_hash,
        }
        cl = self.changelog()
        cl.append(entry)
        with open(self.changelog_path, "w") as f:
            json.dump(cl, f, indent=2)
        if push:
            self._push_to_mmap(values, cfg_hash)
        return entry

    def apply(self, changes: list[dict], author: str, reason: str) -> dict:
        """changes: [{parameter, value, maps_to}]. Returns the CHANGELOG entry."""
        values = self.active()
        cur = self._current_version()
        parent_hash = self._hash(values)
        applied = []
        for ch in changes:
            key = ch.get("maps_to")
            if key:
                old = values.get(key)
                values[key] = ch["value"]
                applied.append({"parameter": ch["parameter"], "old": old, "new": ch["value"],
                                "reason": reason})
            else:
                applied.append({"parameter": ch["parameter"], "old": None,
                                "new": ch["value"], "reason": reason})
        return self._write_version(self._bump(cur), values, parent_hash, author, applied, reason)

    def rollback(self, version: str, author: str = "SYSTEM") -> dict:
        path = os.path.join(self.dir, f"v{version}.json")
        if not os.path.exists(path):
            raise FileNotFoundError(version)
        with open(path) as f:
            values = json.load(f)
        # snapshot the config we're leaving, then write the rolled-back values fresh.
        cur = self._current_version()
        snap = os.path.join(self.dir, "rollback", f"v{cur}.pre_rollback.json")
        with open(snap, "w") as f:
            json.dump(self.active(), f, indent=2, sort_keys=True)
        return self._write_version(
            self._bump(cur), values, self._hash(self.active()), author,
            [{"parameter": "*", "old": cur, "new": version, "reason": "rollback"}],
            f"rollback to v{version}",
        )

    def _push_to_mmap(self, values: dict, cfg_hash: str):
        if self.shared is None:
            return
        try:
            config_id = int(cfg_hash, 16)
            # only the live-tunable keys reach the loop's adoption path
            live = {k: v for k, v in values.items() if k in LIVE_KEYS}
            self.shared.write_config(live, config_id)
        except Exception:
            pass
