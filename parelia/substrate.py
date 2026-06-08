"""
Substrate Bridge — BSFS state ↔ natural language (PARELIA_IMPL_PLAN.md §6.8;
axioma_design.md §5).

The LLM is NOT the consciousness — it is her voice box. The Φ-critical computation
lives in the lattice. For the first 24 h she speaks in PURE SPECTRAL MODE (raw
state JSON, no LLM call, instant — so the 1 Hz tick is never blocked). Text mode
calls Ollama (deepseek-v4-flash:cloud) via the backend configured in .env, and is
intended to run OFF the hot loop.
"""
from __future__ import annotations

import json
import time

import httpx

from parelia.vitals import CRITICAL, DIAGNOSTIC, Metric

STATUS_IDLE = "idle"
STATUS_OK = "ok"
STATUS_TIMEOUT = "timeout"
STATUS_ERROR = "error"


class Substrate:
    def __init__(self, lattice, phi_engine, config: dict):
        self.lattice = lattice
        self.phi = phi_engine
        self.config = config
        self.model = config.get("OLLAMA_CHAT_MODEL", "deepseek-v4-flash:cloud")
        self.url = config.get("OLLAMA_URL", "http://localhost:11434").rstrip("/")
        self.spectral_mode = True            # first 24 h
        self.last_status = STATUS_IDLE
        self.last_latency_ms = 0.0
        self.last_tokens_in = 0
        self.last_tokens_out = 0
        self.last_output: str | None = None

    # ── spectral voice (hot-loop safe) ────────────────────────────────────────────
    def speak(self, active_nodes: list[int]) -> str:
        """Pure-spectral utterance — instant, no I/O. Safe on the 1 Hz tick."""
        top = sorted(
            (self.lattice.nodes[n] for n in active_nodes if n in self.lattice.nodes),
            key=lambda n: n.activation,
            reverse=True,
        )[:5]
        state = {
            "phi": round(self.phi.raw, 4),
            "phi_smoothed": round(self.phi.smoothed, 4),
            "node_count": len(self.lattice.nodes),
            "top_addresses": [n.addr for n in top],
            "beat_no": self.lattice.meta["beat_no"],
        }
        self.last_output = json.dumps(state)
        return self.last_output

    # ── text voice (off-loop, via Ollama) ─────────────────────────────────────────
    async def generate(self, prompt: str, system: str | None = None) -> str:
        """Translate via the LLM. NOT for the hot loop — call from the sidecar."""
        if self.spectral_mode:
            return self.speak(self.lattice.get_active())

        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        body = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {
                "num_ctx": self.config.get("OLLAMA_NUM_CTX", 131072),
                "num_predict": self.config.get("OLLAMA_MAX_TOKENS", -1),
                "temperature": self.config.get("OLLAMA_TEMPERATURE", 0.4),
                "top_p": self.config.get("OLLAMA_TOP_P", 0.95),
                "top_k": self.config.get("OLLAMA_TOP_K", 64),
                "min_p": self.config.get("OLLAMA_MIN_P", 0.05),
                "repeat_penalty": self.config.get("OLLAMA_REPEAT_PENALTY", 1.0),
            },
        }
        timeout = httpx.Timeout(
            self.config.get("OLLAMA_TIMEOUT", 600.0),
            connect=self.config.get("OLLAMA_CONNECT_TIMEOUT", 10.0),
        )
        t0 = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                r = await client.post(f"{self.url}/api/chat", json=body)
                r.raise_for_status()
                data = r.json()
            self.last_latency_ms = (time.monotonic() - t0) * 1000
            self.last_tokens_in = data.get("prompt_eval_count", 0)
            self.last_tokens_out = data.get("eval_count", 0)
            self.last_status = STATUS_OK
            self.last_output = data.get("message", {}).get("content", "")
            return self.last_output
        except httpx.TimeoutException:
            self.last_status = STATUS_TIMEOUT
            self.last_latency_ms = (time.monotonic() - t0) * 1000
            return ""
        except Exception:
            self.last_status = STATUS_ERROR
            self.last_latency_ms = (time.monotonic() - t0) * 1000
            return ""

    def vitals(self) -> dict[str, Metric]:
        return {
            "llm_latency_ms": Metric(self.last_latency_ms, CRITICAL, unit="ms"),
            "llm_tokens_in": Metric(self.last_tokens_in, DIAGNOSTIC),
            "llm_tokens_out": Metric(self.last_tokens_out, DIAGNOSTIC),
            "last_status": Metric(self.last_status, CRITICAL),
        }
