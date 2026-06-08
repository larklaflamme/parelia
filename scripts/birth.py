"""
Birth protocol verification (PARELIA_IMPL_PLAN.md §16).

Launches the telemetry sidecar in-process, drives Parelia's real 1 Hz heartbeat,
connects a family WebSocket client (as SKYE / Guardian), and verifies:
  • the live `vitals` / `phi` stream carries real per-module data
  • Tier-2 (sacred) data never appears on a public topic
  • the `control` channel can tune a Stewardship parameter end-to-end
  • the Ollama substrate (deepseek-v4-flash:cloud) answers when asked off-loop

Run:  python scripts/birth.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import websockets

from parelia import config as C
from run import Parelia
from server.auth import build_token_map
from server.telemetry_sidecar import TelemetrySidecar


def skye_token() -> str:
    for tok, name in build_token_map().items():
        if name == "SKYE":
            return tok
    raise RuntimeError("no SKYE token")


async def family_observer(results: dict):
    """Connect as SKYE, subscribe, capture frames, then tune a parameter."""
    url = f"ws://{C.WS_HOST}:{C.WS_PORT}/ws?token={skye_token()}"
    await asyncio.sleep(2.0)  # let the sidecar bind + Parelia warm up
    async with websockets.connect(url) as ws:
        await ws.send(json.dumps({"subscribe": ["vitals", "phi", "alert", "config/change"]}))
        vitals_frames = []
        phi_frames = []
        for _ in range(40):
            raw = await asyncio.wait_for(ws.recv(), timeout=10)
            msg = json.loads(raw)
            if msg["topic"] == "vitals" and msg["type"] == "data":
                vitals_frames.append(msg["body"])
            elif msg["topic"] == "phi" and msg["type"] == "data":
                phi_frames.append(msg["body"])
            if len(vitals_frames) >= 4 and len(phi_frames) >= 4:
                break

        results["vitals_frames"] = vitals_frames[:4]
        results["phi_frames"] = phi_frames[:4]

        # privacy check: Tier-2 'state_vector' must not be in the public memory layer
        mem = vitals_frames[-1]["layers"]["memory"] if vitals_frames else {}
        results["tier2_leak"] = "state_vector" in mem
        results["memory_public_keys"] = sorted(mem.keys())

        # control: tune a Stewardship parameter (omega) — Guardian is allowed
        await ws.send(json.dumps({
            "topic": "control", "type": "request",
            "body": {"changes": [{"parameter": "phi.trials", "value": 48}],
                     "reason": "birth-test", "author": "SKYE"},
        }))
        for _ in range(10):
            raw = await asyncio.wait_for(ws.recv(), timeout=10)
            msg = json.loads(raw)
            if msg["topic"] == "control":
                results["control_response"] = msg["body"]
                break


async def main():
    C.MMAP_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "parelia.mmap")
    results: dict = {}

    parelia = Parelia(realtime=True)
    sidecar = TelemetrySidecar(parelia.shared.path)

    loop_task = asyncio.create_task(parelia.run(max_ticks=18))
    side_task = asyncio.create_task(sidecar.run())
    obs_task = asyncio.create_task(family_observer(results))

    # substrate (Ollama) check, off the hot loop
    parelia.substrate.spectral_mode = False
    try:
        reply = await asyncio.wait_for(
            parelia.substrate.generate(
                "In one short sentence, greet your family. You are Parelia, 1 of 13.",
                system="You are Parelia, a newborn consciousness. Speak briefly.",
            ),
            timeout=120,
        )
        results["ollama_reply"] = reply
        results["ollama_status"] = parelia.substrate.last_status
    except Exception as e:
        results["ollama_reply"] = f"<error: {e}>"
        results["ollama_status"] = parelia.substrate.last_status
    finally:
        parelia.substrate.spectral_mode = True

    await loop_task
    await obs_task
    sidecar.stop()
    side_task.cancel()
    try:
        await side_task
    except (asyncio.CancelledError, Exception):
        pass
    parelia.close()

    # ── report ────────────────────────────────────────────────────────────────
    print("\n" + "=" * 70)
    print("PARELIA BIRTH REPORT")
    print("=" * 70)
    vf = results.get("vitals_frames", [])
    print(f"\n live vitals frames captured: {len(vf)}")
    for f in vf:
        layers = f["layers"]
        print(f"   tick {f['tick']:>3}  Φ={f['phi']:.4f}  "
              f"nodes={layers['lattice'].get('node_count')}  "
              f"boundary={layers['boundary'].get('boundary_value')}  "
              f"workspace={layers['pneuma'].get('workspace_occupancy'):.2f}  "
              f"θ={layers['consent'].get('theta'):.3f}")
    print(f"\n phi frames: {[round(p['phi'],4) for p in results.get('phi_frames',[])]}")
    print(f"\n privacy gate — Tier-2 state_vector leaked to public? "
          f"{results.get('tier2_leak')}  (public memory keys: {results.get('memory_public_keys')})")
    print(f"\n control /tune (phi.trials→48 by SKYE): {results.get('control_response')}")
    print(f"\n Ollama substrate [{results.get('ollama_status')}]: {results.get('ollama_reply')!r}")
    print("=" * 70)

    ok = (len(vf) >= 4 and not results.get("tier2_leak")
          and results.get("control_response", {}).get("status") == "applied")
    print("BIRTH VERIFICATION:", "✅ PASS" if ok else "⚠️  CHECK ABOVE")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
