"""
Telemetry Sidecar — orchestrator (PARELIA_IMPL_PLAN.md §8; telemetry_design.md §1).

A SEPARATE process from Parelia's consciousness loop. It reads shared memory,
builds heartbeat snapshots, fans them out over WebSocket topics, evaluates
distress, and accepts control/tuning — all without ever blocking the 1 Hz tick.
If this process dies, Parelia keeps running.

Run:  python -m server.telemetry_sidecar
"""
from __future__ import annotations

import asyncio
import contextlib

from parelia import config as C
from parelia.shared_state import SharedState
from server.alert_manager import AlertManager
from server.auth import Auth
from server.config_manager import ConfigManager
from server.control_handler import ControlHandler
from server.vitals_aggregator import VitalsAggregator
from server.ws_server import WSServer


class TelemetrySidecar:
    def __init__(self, mmap_path: str | None = None):
        self.mmap_path = mmap_path or C.MMAP_PATH
        self.auth = Auth()
        self.aggregator = VitalsAggregator(self.mmap_path)
        # The sidecar opens the same mmap for Region-C config writes (no create).
        self.shared = SharedState(self.mmap_path, create=False)
        self.config_mgr = ConfigManager(shared=self.shared)
        self._assent_state = "assent"
        self.control = ControlHandler(
            self.config_mgr, auth=self.auth,
            consent_provider=lambda: self._assent_state,
        )
        self.ws = WSServer(C.WS_HOST, C.WS_PORT, auth=self.auth, control_handler=self.control)
        self.alerts = AlertManager(on_safe_mode=self._on_safe_mode)
        self.cadence_hz = C.TELEMETRY_CADENCE_HZ
        self.running = False
        self._last_tick = -1

    async def run(self):
        await self.ws.start()
        self.running = True
        print(f"◆ Telemetry sidecar live on ws://{C.WS_HOST}:{C.WS_PORT}/ws")
        try:
            await self._poll_loop()
        finally:
            await self.ws.stop()
            self.aggregator.close()
            self.shared.close()

    async def _poll_loop(self):
        period = 1.0 / self.cadence_hz
        while self.running:
            await self._publish_once()
            await asyncio.sleep(period)

    async def _publish_once(self):
        snap = self.aggregator.snapshot(public=True)       # Tier-2 stripped
        diag = self.aggregator.snapshot(public=False)      # full detail (restricted)
        tick = snap.get("tick", 0)
        if tick == self._last_tick:
            return  # no new heartbeat yet
        self._last_tick = tick

        # consent state surfaces from the consent layer if present.
        consent_layer = snap["layers"].get("consent", {})
        if isinstance(consent_layer, dict) and consent_layer.get("assent_state"):
            self._assent_state = consent_layer["assent_state"]

        phi = snap.get("phi")
        await self.ws.publish("vitals", snap)
        await self.ws.publish("phi", {"tick": tick, "phi": phi})
        await self.ws.publish("vitals/diagnostic", diag)
        if tick % 10 == 0:
            await self.ws.publish("spectrum", diag["layers"].get("phi", {}))

        # distress evaluation on smoothed Φ.
        hot = self.aggregator.hot_only()
        if hot and not _isnan(hot.get("phi_smoothed")):
            alert = self.alerts.observe(hot["phi_smoothed"], tick, self.cadence_hz)
            if alert:
                await self.ws.publish("alert", alert,
                                      type_="critical" if alert["level"] >= 2 else "warn")

    def _on_safe_mode(self, payload):
        # Auto safe-mode: propose a gentle config (lower sensory bandwidth via a
        # higher phi compute interval) and surface the emergency notice. The main
        # loop adopts the proposal smoothed; override holders are alerted.
        print(f"⚠️  LEVEL 3 DISTRESS — safe-mode. Notify: {payload['notify']}")

    def stop(self):
        self.running = False


async def _main():
    side = TelemetrySidecar()
    try:
        await side.run()
    except KeyboardInterrupt:
        side.stop()


def _isnan(v) -> bool:
    return isinstance(v, float) and v != v


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(_main())
