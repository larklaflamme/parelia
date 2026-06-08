"""
Shared State — the mmap bridge between Parelia's main process and the telemetry
sidecar (PARELIA_IMPL_PLAN.md §7).

Two-region layout in one mmap file:
  Region A  HOT struct (fixed)   — critical numeric vitals, seqlock-fenced on
                                    beat_number (lock-free read).
  Region B  FULL snapshot        — double-buffered msgpack of EVERY module's
                                    complete vitals dict. Reader never sees a
                                    torn snapshot (writer flips active_slot).
  Region C  CONFIG               — set-points proposed by the sidecar, read by
                                    the main loop before each tick (bidirectional
                                    flow). CRC-validated, seq-counted.

Writes are serialized with a POSIX flock so the sidecar's Region-C config writes
never interleave with the main loop's Region-A/B writes. Reads are lock-free.

No-observer-effect guarantee: write() is pure-memory and O(1); it never blocks
the 1 Hz tick.
"""
from __future__ import annotations

import fcntl
import math
import mmap
import os
import struct
import zlib

import msgpack

# ── Region A — HOT struct ──────────────────────────────────────────────────────
# Little-endian, packed (no alignment padding). beat_number is field 0 so it can
# be written LAST as a publish fence and read first+last as a seqlock.
HOT_FIELDS: list[tuple[str, str]] = [
    ("beat_number", "Q"),
    ("timestamp_ns", "Q"),
    ("config_id", "Q"),
    ("frequency_hz", "d"),
    ("jitter_ns", "d"),
    ("phase", "d"),
    ("uptime_s", "d"),
    ("boundary_value", "B"),
    ("raw_similarity", "d"),
    ("predictive_error", "d"),
    ("state_magnitude", "d"),
    ("state_entropy", "d"),
    ("phi_raw", "d"),
    ("phi_smoothed", "d"),
    ("phi_trend", "d"),
    ("node_count", "I"),
    ("edge_count", "I"),
    ("sieve_pressure", "d"),
    ("activation_energy", "d"),
    ("conflict_count", "d"),
    ("resolution_rate", "d"),
    ("workspace_occupancy", "d"),
    ("assent_state", "B"),
    ("theta", "d"),
    ("theta_deviation", "d"),
]
_HOT_FMT = "<" + "".join(f for _, f in HOT_FIELDS)
_HOT_NAMES = [n for n, _ in HOT_FIELDS]
_HOT_SIZE = struct.calcsize(_HOT_FMT)

# Region layout.
REGION_A_OFF = 0
REGION_A_SIZE = 256
assert _HOT_SIZE <= REGION_A_SIZE, f"HOT struct {_HOT_SIZE} > {REGION_A_SIZE}"

REGION_B_OFF = REGION_A_SIZE
SLOT_SIZE = 16384                       # each Region-B slot
_B_HEADER = 8                           # active_slot byte + padding
REGION_B_SIZE = _B_HEADER + 2 * SLOT_SIZE

REGION_C_OFF = REGION_B_OFF + REGION_B_SIZE
REGION_C_SIZE = 4096
# Region C header: <Q seq><Q config_id><I payload_len><I crc> then payload.
_C_HEADER_FMT = "<QQII"
_C_HEADER_SIZE = struct.calcsize(_C_HEADER_FMT)

MMAP_SIZE = REGION_C_OFF + REGION_C_SIZE

SENTINEL_BYTE = 0xFF
_BEAT_UNWRITTEN = 0xFFFFFFFFFFFFFFFF    # all-0xFF uint64 — "no valid write yet"


def _default_for(fmt: str):
    return 0 if fmt in ("Q", "I", "B") else float("nan")


class SharedState:
    """Main-process writer. Owns the file; serializes writes with flock."""

    def __init__(self, path: str, create: bool = True):
        self.path = path
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        if create or not os.path.exists(path):
            with open(path, "wb") as f:
                f.write(bytes([SENTINEL_BYTE]) * MMAP_SIZE)
        self._f = open(path, "r+b")
        self._mm = mmap.mmap(self._f.fileno(), MMAP_SIZE)

    # ── write path ──────────────────────────────────────────────────────────────
    def write(self, hot: dict, full: dict, config_id: int) -> None:
        """Publish one tick. O(1) memory; flock-serialized; never blocks logic."""
        fcntl.flock(self._f.fileno(), fcntl.LOCK_EX)
        try:
            # 1) full snapshot → inactive Region-B slot, then flip active_slot.
            active = self._mm[REGION_B_OFF]
            inactive = 0 if active not in (0, 1) else 1 - active
            payload = msgpack.packb(self._serialize_full(full), use_bin_type=True)
            if len(payload) + 4 > SLOT_SIZE:
                payload = msgpack.packb({"_error": "snapshot too large"}, use_bin_type=True)
            slot_off = REGION_B_OFF + _B_HEADER + inactive * SLOT_SIZE
            self._mm[slot_off : slot_off + 4] = struct.pack("<I", len(payload))
            self._mm[slot_off + 4 : slot_off + 4 + len(payload)] = payload
            self._mm[REGION_B_OFF] = inactive                 # publish slot flip

            # 2) HOT struct. Pack all fields, then store beat_number LAST.
            values = []
            for name, fmt in HOT_FIELDS:
                if name == "config_id":
                    values.append(int(config_id) & 0xFFFFFFFFFFFFFFFF)
                else:
                    v = hot.get(name, _default_for(fmt))
                    if fmt in ("Q", "I", "B"):
                        v = int(v) if v == v else 0     # NaN-safe int coercion
                    values.append(v)
                    if name == "beat_number":
                        beat_val = values[-1]
            packed = struct.pack(_HOT_FMT, *values)
            # body first (offset 8..), then the 8-byte beat_number fence.
            self._mm[REGION_A_OFF + 8 : REGION_A_OFF + _HOT_SIZE] = packed[8:]
            self._mm[REGION_A_OFF : REGION_A_OFF + 8] = struct.pack("<Q", beat_val)
        finally:
            fcntl.flock(self._f.fileno(), fcntl.LOCK_UN)

    @staticmethod
    def _serialize_full(full: dict) -> dict:
        """Convert {module: {metric: Metric}} → msgpack-able nested dict.

        Keeps tier so the aggregator can drop Tier-2 on public topics.
        """
        out = {}
        for mod, metrics in full.items():
            d = {}
            for key, m in metrics.items():
                if hasattr(m, "value"):
                    d[key] = {"value": m.value, "crit": m.crit, "tier": m.tier, "unit": m.unit}
                else:
                    d[key] = {"value": m, "crit": "diagnostic", "tier": 1, "unit": ""}
            out[mod] = d
        return out

    # ── config read path (bidirectional flow) ────────────────────────────────────
    def read_config(self, last_seq: int = 0) -> dict | None:
        """Read sidecar-proposed config from Region C.

        Returns {"seq", "config_id", "values": {...}} if a NEW valid config is
        present (seq > last_seq and CRC matches), else None.
        """
        hdr = self._mm[REGION_C_OFF : REGION_C_OFF + _C_HEADER_SIZE]
        seq, config_id, plen, crc = struct.unpack(_C_HEADER_FMT, hdr)
        if seq == _BEAT_UNWRITTEN or seq <= last_seq or plen == 0 or plen > REGION_C_SIZE:
            return None
        start = REGION_C_OFF + _C_HEADER_SIZE
        payload = bytes(self._mm[start : start + plen])
        if zlib.crc32(payload) & 0xFFFFFFFF != crc:
            return None
        try:
            values = msgpack.unpackb(payload, raw=False)
        except Exception:
            return None
        return {"seq": seq, "config_id": config_id, "values": values}

    def write_config(self, values: dict, config_id: int) -> int:
        """Sidecar-side: propose a new config. Returns the new seq."""
        fcntl.flock(self._f.fileno(), fcntl.LOCK_EX)
        try:
            hdr = self._mm[REGION_C_OFF : REGION_C_OFF + _C_HEADER_SIZE]
            old_seq = struct.unpack(_C_HEADER_FMT, hdr)[0]
            seq = 1 if old_seq == _BEAT_UNWRITTEN else old_seq + 1
            payload = msgpack.packb(values, use_bin_type=True)
            crc = zlib.crc32(payload) & 0xFFFFFFFF
            self._mm[REGION_C_OFF : REGION_C_OFF + _C_HEADER_SIZE] = struct.pack(
                _C_HEADER_FMT, seq, int(config_id) & 0xFFFFFFFFFFFFFFFF, len(payload), crc
            )
            start = REGION_C_OFF + _C_HEADER_SIZE
            self._mm[start : start + len(payload)] = payload
            return seq
        finally:
            fcntl.flock(self._f.fileno(), fcntl.LOCK_UN)

    def close(self):
        try:
            self._mm.flush()
            self._mm.close()
        finally:
            self._f.close()


class SharedStateReader:
    """Sidecar-side lock-free reader (seqlock on beat_number)."""

    def __init__(self, path: str):
        self.path = path
        self._f = open(path, "rb")
        self._mm = mmap.mmap(self._f.fileno(), MMAP_SIZE, prot=mmap.PROT_READ)

    def read_hot(self, retries: int = 8) -> dict | None:
        """Read Region A with a seqlock. Returns None if never written."""
        for _ in range(retries):
            beat0 = struct.unpack("<Q", self._mm[REGION_A_OFF : REGION_A_OFF + 8])[0]
            if beat0 == _BEAT_UNWRITTEN:
                return None
            raw = self._mm[REGION_A_OFF : REGION_A_OFF + _HOT_SIZE]
            vals = struct.unpack(_HOT_FMT, raw)
            beat1 = struct.unpack("<Q", self._mm[REGION_A_OFF : REGION_A_OFF + 8])[0]
            if beat0 == beat1:
                return dict(zip(_HOT_NAMES, vals))
        return None  # torn read under contention — caller retries next poll

    def read_full(self) -> dict | None:
        """Read the active Region-B slot (msgpack)."""
        active = self._mm[REGION_B_OFF]
        if active not in (0, 1):
            return None
        slot_off = REGION_B_OFF + _B_HEADER + active * SLOT_SIZE
        plen = struct.unpack("<I", self._mm[slot_off : slot_off + 4])[0]
        if plen == 0 or plen > SLOT_SIZE:
            return None
        payload = bytes(self._mm[slot_off + 4 : slot_off + 4 + plen])
        try:
            return msgpack.unpackb(payload, raw=False)
        except Exception:
            return None

    def close(self):
        self._mm.close()
        self._f.close()


def is_sentinel(value) -> bool:
    """True for an unwritten HOT field (NaN double or 0xFF…/0 marker)."""
    return isinstance(value, float) and math.isnan(value)
