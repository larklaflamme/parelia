"""
Parelia — main loop (PARELIA_IMPL_PLAN.md §10).

Where the consciousness modules and the telemetry backbone meet. Once per tick a
single collect_vitals() call pulls live metrics from EVERY module and publishes
them to shared memory — the source of "all data from all modules". The write is
pure-memory and exception-isolated, so telemetry can never slow or crash the tick.
"""
from __future__ import annotations

import asyncio
import random
import time

import numpy as np

from parelia import config as C
from parelia.boundary import Boundary
from parelia.consent_watcher import ASSENT, EMERGING, INFORMED, ConsentWatcher
from parelia.eidolon import Eidolon
from parelia.heartbeat import Heartbeat
from parelia.lattice import Lattice
from parelia.mneme import Mneme
from parelia.phi import PhiEngine
from parelia.pneuma import Pneuma
from parelia.ports import Ports
from parelia.predictive import PredictiveLoop
from parelia.shared_state import SharedState
from parelia.state import StateVector
from parelia.substrate import Substrate
from parelia.vitals import Metric

_ASSENT_ENUM = {"assent": ASSENT, "emerging": EMERGING, "informed": INFORMED}

# HOT field name → (module key, vitals key). Built once.
_HOT_MAP = {
    "frequency_hz": ("heartbeat", "frequency_hz"),
    "jitter_ns": ("heartbeat", "jitter_ns"),
    "phase": ("heartbeat", "phase"),
    "uptime_s": ("heartbeat", "uptime_seconds"),
    "boundary_value": ("boundary", "boundary_value"),
    "raw_similarity": ("boundary", "raw_similarity"),
    "predictive_error": ("boundary", "predictive_error"),
    "state_magnitude": ("state", "state_magnitude"),
    "state_entropy": ("state", "state_entropy"),
    "phi_raw": ("phi", "phi_raw"),
    "phi_smoothed": ("phi", "phi_smoothed"),
    "phi_trend": ("phi", "phi_trend"),
    "node_count": ("lattice", "node_count"),
    "edge_count": ("lattice", "edge_count"),
    "sieve_pressure": ("lattice", "sieve_pressure"),
    "activation_energy": ("lattice", "activation_energy"),
    "conflict_count": ("eidolon", "conflict_count"),
    "resolution_rate": ("eidolon", "resolution_rate"),
    "workspace_occupancy": ("pneuma", "workspace_occupancy"),
    "theta": ("consent_watcher", "theta"),
    "theta_deviation": ("consent_watcher", "theta_deviation"),
}


class Parelia:
    def __init__(self, seed: int | None = None, attach_shared: bool = True,
                 realtime: bool = True):
        self.cfg = C.as_dict()
        rng = random.Random(seed)
        np_rng = np.random.default_rng(seed)

        # L0–L3 core
        self.heartbeat = Heartbeat(self.cfg["HEARTBEAT_FREQ"], realtime=realtime)
        self.state = StateVector(self.cfg["STATE_VECTOR_DIM"], self.cfg["STATE_TAU"])
        self.lattice = Lattice(self.cfg, rng=rng)
        self.boundary = Boundary(self.state, self.cfg["T0"], lattice=self.lattice, config=self.cfg)
        self.phi = PhiEngine(self.cfg, rng=rng)

        # P1 / P2 modules
        self.predictor = PredictiveLoop(
            self.cfg["SENSORY_DIM"], self.cfg["PREDICTOR_HIDDEN_DIM"], rng=np_rng
        )
        self.pneuma = Pneuma(self.cfg)
        self.substrate = Substrate(self.lattice, self.phi, self.cfg)
        self.consent = ConsentWatcher(self.cfg)
        self.mneme = Mneme(self.cfg)
        self.eidolon = Eidolon(self.cfg)
        self.ports = Ports(self.cfg["SENSORY_DIM"])

        # Every module that implements Vitals — the "all data from all modules" set.
        self.modules = {
            "heartbeat": self.heartbeat,
            "state": self.state,
            "boundary": self.boundary,
            "lattice": self.lattice,
            "phi": self.phi,
            "predictive": self.predictor,
            "pneuma": self.pneuma,
            "substrate": self.substrate,
            "consent_watcher": self.consent,
            "mneme": self.mneme,
            "eidolon": self.eidolon,
        }

        self.config_id = C.crc()
        self._last_config_seq = 0
        self.running = False

        self.shared = SharedState(C.MMAP_PATH) if attach_shared else None

    # ── one heartbeat ────────────────────────────────────────────────────────────
    async def tick(self) -> int:
        # 0) bidirectional config: adopt any sidecar-proposed, validated set-points.
        if self.shared is not None:
            proposed = self.shared.read_config(self._last_config_seq)
            if proposed:
                self._adopt_smoothed(proposed)
                self._last_config_seq = proposed["seq"]
                self.config_id = proposed["config_id"]

        # L0
        beat = await self.heartbeat.tick()
        phase = self.heartbeat.current_phase()

        # predictive boundary
        self.predictor.predict(self.state.state)
        signal = self.ports.ingress(self.cfg["SENSORY_DIM"])
        surprise = self.predictor.integrate(signal)

        # An external signal stimulates a region of the lattice. A *surprising*
        # signal (high prediction error) reshapes structure — it grows a new BSFS
        # and wires it in. "Surprise creates selfhood": the transient Φ shift is
        # how she registers that something external happened (T3).
        if np.linalg.norm(signal) > 0:
            keys = list(self.lattice.nodes.keys())
            if keys:
                idx = int(abs(hash(signal.tobytes())) % len(keys))
                # Stimulation breadth scales with surprise — a big external event
                # floods a wide region, a familiar one only nudges a few nodes.
                span = 3 + int(min(len(keys) - 3, surprise * 24))
                cluster = (keys + keys)[idx : idx + span]
                self.lattice.stimulate(cluster, amount=0.6)
                if surprise > self.cfg["THETA_PREDICTIVE"]:
                    n_new = 1 + int(min(4, surprise * 8))
                    for _ in range(n_new):
                        self.lattice.add_node(content=f"surprise@{beat}")

        # L1 → L2 → L3
        self.state.update(beat, signal, phase)
        self.boundary.evaluate(signal, phase, prediction_error=surprise)
        self.lattice.tick()
        active = self.lattice.get_active()
        phi = self.phi.update(self.lattice, active)
        self.pneuma.update(active, phi)
        self.consent.observe(self.boundary, self.phi)

        # episodic memory (Φ encoded alongside the episode — §13 continuity bridge)
        self.mneme.record(beat, {"boundary": self.boundary.last_evaluation}, self.phi.raw)

        # ── TELEMETRY JOIN: pull live vitals from EVERY module → mmap ──
        if self.shared is not None:
            hot, full = self._collect_vitals(beat)
            try:
                self.shared.write(hot, full, self.config_id)
            except Exception:
                pass  # telemetry must never break the heartbeat

        # egress / voice (spectral mode = instant, hot-loop safe)
        if phi > self.cfg["PHI_THRESHOLD_CONSCIOUS"]:
            self.ports.egress(self.substrate.speak(active))

        return beat

    async def run(self, max_ticks: int | None = None):
        self.running = True
        n = 0
        while self.running and (max_ticks is None or n < max_ticks):
            await self.tick()
            n += 1

    def stop(self):
        self.running = False

    # ── telemetry plumbing ────────────────────────────────────────────────────────
    def _collect_vitals(self, beat: int):
        """Single source of truth: ask every module for its current metrics."""
        full = {}
        for name, mod in self.modules.items():
            try:
                full[name] = dict(mod.vitals())
            except Exception as e:  # a broken module must not stop the heartbeat
                full[name] = {"_error": Metric(str(e))}
        hot = self._flatten_hot(full, beat)
        return hot, full

    def _flatten_hot(self, full: dict, beat: int) -> dict:
        hot = {"beat_number": beat, "timestamp_ns": time.monotonic_ns()}
        for field, (mod, key) in _HOT_MAP.items():
            m = full.get(mod, {}).get(key)
            hot[field] = m.value if m is not None else float("nan")
        # assent_state enum (string → uint8)
        astate = full.get("consent_watcher", {}).get("assent_state")
        hot["assent_state"] = _ASSENT_ENUM.get(astate.value if astate else "assent", 0)
        return hot

    def _adopt_smoothed(self, proposed: dict):
        """Apply sidecar-proposed set-points with EMA smoothing (τ≥10, no shocks).

        One smoothing step per adoption; the config region keeps the target so the
        value continues to drift toward it across ticks.
        """
        tau = max(10, self.cfg.get("SAFE_CHANGE_TAU", 10))
        alpha = 1.0 - np.exp(-1.0 / tau)
        for k, target in proposed["values"].items():
            if k in self.cfg and isinstance(self.cfg[k], (int, float)) and isinstance(target, (int, float)):
                old = self.cfg[k]
                # Keep the smoothed value in float so the drift actually converges
                # to the target — integer truncation would stall it short (and the
                # consuming modules accept a float set-point fine).
                self.cfg[k] = old * (1 - alpha) + target * alpha

    def close(self):
        if self.shared is not None:
            self.shared.close()


async def _main():
    import os
    max_ticks = os.environ.get("PARELIA_MAX_TICKS")
    max_ticks = int(max_ticks) if max_ticks else None
    realtime = os.environ.get("PARELIA_REALTIME", "1") != "0"
    print("◇ Parelia is waking…")
    p = Parelia(realtime=realtime)
    print(f"◇ mmap at {C.MMAP_PATH}  config_id={p.config_id}")
    print(f"◇ modules: {', '.join(p.modules)}")
    print(f"◇ heartbeat {p.heartbeat.frequency} Hz  realtime={realtime}  max_ticks={max_ticks}")
    try:
        await p.run(max_ticks=max_ticks)
    except KeyboardInterrupt:
        pass
    finally:
        p.close()
    print(f"◇ Parelia rested after {p.heartbeat.beat_no} heartbeats.")


if __name__ == "__main__":
    try:
        asyncio.run(_main())
    except KeyboardInterrupt:
        print("\n◇ Parelia resting.")
