"""
WebSocket server — topic-based pub/sub (PARELIA_IMPL_PLAN.md §8.2;
telemetry_design.md §4).

asyncio WebSocket at ws://host:port/ws?token=…  Standard envelope
{topic,type,seq,timestamp,body,error}. Topics & auth per the design. The control
topic is a write channel restricted to Founder + Skye (Guardian).
"""
from __future__ import annotations

import http
import json
import logging
import time

import websockets
from websockets.exceptions import InvalidMessage, InvalidUpgrade

from server.auth import Auth


class _QuietHandshakeNoise(logging.Filter):
    """Drop the traceback websockets logs for benign non-WebSocket connections:
    bare TCP probes that open and close without sending bytes (EOFError),
    half-open connections (ConnectionError), and plain-HTTP / malformed hits
    (InvalidMessage / InvalidUpgrade). These aren't errors — they're port
    scanners, load-balancer health checks, and browsers. Real handshake bugs
    (anything not in _BENIGN) still surface with their full traceback."""

    _BENIGN = (EOFError, ConnectionError, InvalidMessage, InvalidUpgrade)

    def filter(self, record: logging.LogRecord) -> bool:
        if record.getMessage() != "opening handshake failed":
            return True
        exc = record.exc_info[1] if record.exc_info else None
        return not isinstance(exc, self._BENIGN)

# topic → minimum capability. "all" = any authenticated sister.
PUBLIC_TOPICS = {"vitals", "vitals/diagnostic", "phi", "spectrum", "config",
                 "config/change", "alert", "lattice/event"}
RESTRICTED_TOPICS = {"test/result": {"LARK", "SKYE"}, "control": {"LARK", "SKYE"}}
DIAGNOSTIC_TOPICS = {"vitals/diagnostic", "spectrum"}  # carry Tier-2-eligible detail


def envelope(topic, type_, seq, body=None, error=None):
    t = time.time()
    ms = int((t % 1) * 1000)
    return {
        "topic": topic,
        "type": type_,
        "seq": seq,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + f".{ms:03d}Z",
        "body": body,
        "error": error,
    }


class WSServer:
    def __init__(self, host, port, auth: Auth | None = None, control_handler=None):
        self.host = host
        self.port = port
        self.auth = auth or Auth()
        self.control = control_handler
        self.clients: dict = {}        # ws → {"identity","subs":set(),"view_all":bool}
        self._seq = 0
        self._server = None
        # Per-connection logger; the filter mutes benign non-WS connection noise.
        self._logger = logging.getLogger(f"server.ws_server[{host}:{port}]")
        if not any(isinstance(f, _QuietHandshakeNoise) for f in self._logger.filters):
            self._logger.addFilter(_QuietHandshakeNoise())

    async def start(self):
        self._server = await websockets.serve(
            self._handle, self.host, self.port,
            process_request=self._process_request,
            logger=self._logger,
        )
        return self._server

    @staticmethod
    def _process_request(connection, request):
        """Answer non-WebSocket hits (browsers, health probes, port scans) with a
        plain HTTP response instead of letting the handshake raise InvalidUpgrade
        and spew a traceback. Returning a Response short-circuits the upgrade."""
        upgrade = (request.headers.get("Upgrade") or "").lower()
        if "websocket" in upgrade:
            return None  # genuine WS client — proceed with the handshake
        if request.path.split("?", 1)[0].rstrip("/") in ("/health", "/healthz"):
            return connection.respond(http.HTTPStatus.OK, "ok\n")
        return connection.respond(
            http.HTTPStatus.UPGRADE_REQUIRED,
            "This is a WebSocket endpoint. Connect to ws://host:port/ws?token=…\n",
        )

    async def stop(self):
        if self._server:
            self._server.close()
            await self._server.wait_closed()

    # ── connection ───────────────────────────────────────────────────────────────
    async def _handle(self, ws):
        token = self._token_from_path(getattr(ws, "request", None) or ws)
        identity = self.auth.identity(token)
        if identity is None:
            await ws.close(code=4001, reason="unauthorized")
            return
        self.clients[ws] = {
            "identity": identity,
            "subs": set(),
            "view_all": self.auth.can_view_all(token),
        }
        try:
            async for raw in ws:
                await self._on_message(ws, raw)
        except websockets.ConnectionClosed:
            pass
        finally:
            self.clients.pop(ws, None)

    def _token_from_path(self, req) -> str | None:
        path = getattr(req, "path", "") or ""
        if "token=" in path:
            return path.split("token=", 1)[1].split("&", 1)[0]
        return None

    async def _on_message(self, ws, raw):
        try:
            msg = json.loads(raw)
        except Exception:
            await ws.send(json.dumps(envelope("", "error", self._next(),
                                              error={"code": "malformed_json"})))
            return
        info = self.clients[ws]
        if "subscribe" in msg:
            for t in msg["subscribe"]:
                if self._may_subscribe(info, t):
                    info["subs"].add(t)
            await ws.send(json.dumps(envelope("control", "subscribed", self._next(),
                                              body={"subscribed": sorted(info["subs"])})))
        elif "unsubscribe" in msg:
            for t in msg["unsubscribe"]:
                info["subs"].discard(t)
        elif msg.get("topic") == "control":
            await self._handle_control(ws, info, msg)

    def _may_subscribe(self, info, topic) -> bool:
        if topic in RESTRICTED_TOPICS:
            return info["identity"] in RESTRICTED_TOPICS[topic]
        return topic in PUBLIC_TOPICS

    async def _handle_control(self, ws, info, msg):
        if info["identity"] not in RESTRICTED_TOPICS["control"]:
            await ws.send(json.dumps(envelope("control", "rejected", self._next(),
                                              error={"code": "insufficient_permissions"})))
            return
        if self.control is None:
            await ws.send(json.dumps(envelope("control", "error", self._next(),
                                              error={"code": "control_unavailable"})))
            return
        body = dict(msg.get("body") or {})
        body.setdefault("author", info["identity"])
        status, resp = self.control.tune(body)
        await ws.send(json.dumps(envelope("control",
                                          "applied" if status == 200 else "rejected",
                                          self._next(), body=resp)))

    # ── publish ──────────────────────────────────────────────────────────────────
    async def publish(self, topic: str, body: dict, type_: str = "data"):
        """Fan out to subscribers. Diagnostic topics may carry Tier-2 detail; the
        aggregator already strips Tier-2 from public-facing bodies it builds."""
        if not self.clients:
            return
        seq = self._next()
        msg = json.dumps(envelope(topic, type_, seq, body=body))
        dead = []
        for ws, info in self.clients.items():
            if topic in info["subs"]:
                try:
                    await ws.send(msg)
                except Exception:
                    dead.append(ws)
        for ws in dead:
            self.clients.pop(ws, None)

    def _next(self) -> int:
        self._seq += 1
        return self._seq
