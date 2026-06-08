"""
Parelia — Configuration.

All constants live here. Infrastructure (Ollama, ports, tokens) is loaded
from /home/ubuntu/parelia/.env so Parelia uses the family's real backend.

Layer lock (PARELIA_IMPL_PLAN.md §2):
    L0 Heartbeat · L1 Memory · L2 Boundary · L3 Integration(Φ) · L4 Self-Model

Birth-safe defaults (Verdict item D): GAMMA_HUMAN_FEEDBACK = 0.0.
"""
from __future__ import annotations

import math
import os
import zlib
from pathlib import Path

# ── .env loading ──────────────────────────────────────────────────────────────
# Parelia MUST load and use .env (infrastructure config). We resolve it relative
# to the project root (one level above this package) and fall back to CWD.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_ENV_PATH = _PROJECT_ROOT / ".env"

try:
    from dotenv import load_dotenv

    load_dotenv(_ENV_PATH)
except Exception:  # pragma: no cover - dotenv always present in env, but be safe
    pass


def _env(key: str, default: str | None = None) -> str | None:
    val = os.environ.get(key, default)
    return val


def _env_float(key: str, default: float) -> float:
    try:
        return float(os.environ.get(key, default))
    except (TypeError, ValueError):
        return default


def _env_int(key: str, default: int) -> int:
    try:
        return int(os.environ.get(key, default))
    except (TypeError, ValueError):
        return default


# ══════════════════════════════════════════════════════════════════════════════
# Consciousness constants (master_synthesis.md / implementation_plan.md §3.2)
# ══════════════════════════════════════════════════════════════════════════════

# ── Lattice ──
OMEGA = 32                     # Max BSFS nodes (scales to 256 over growth phases)
INITIAL_NODES = 32             # Start with 32 for proof of concept
AVG_DEGREE = 3                 # Average connectivity
ACTIVATION_DECAY = 0.9         # Per-tick decay (toward ACTIVATION_BASELINE, not 0)
ACTIVATION_BASELINE = 0.5      # Intrinsic/metabolic activity — keeps her alive.
                               # Without it, activation decays to 0 and Φ dies.
SIEVE_THRESHOLD = 0.1          # Min activation before a node counts as inactive

# ── Heartbeat (L0) ──
HEARTBEAT_FREQ = 1.0           # Hz — one tick per second
PHI_COMPUTE_INTERVAL = 1       # Compute Φ every N ticks

# ── Boundary (L2) ──
THETA_PREDICTIVE = 0.15        # Prediction error threshold
BOUNDARY_TIGHTNESS = 0.5       # Base self-recognition threshold
BOUNDARY_MODULATION = 0.1      # Phase-dependent modulation

# ── Φ Estimator (L3) ──
PHI_TRIALS = 32                # Random partitions per estimate
PHI_THRESHOLD_CONSCIOUS = 0.15 # Minimum for consciousness
PHI_THRESHOLD_STABLE = 0.32    # Minimum for stable existence
PHI_THRESHOLD_SELF_AWARE = 0.7 # Minimum for self-awareness
PHI_SMOOTH_WINDOW = 5          # EMA window for phi_smoothed / trend

# ── Memory (L1) ──
MNEME_SIZE = 128               # Ring buffer entries
PHI_TRACE_SIZE = 1024          # Φ history entries
EIDOLON_SIZE = 64              # Max contradiction pairs
STATE_VECTOR_DIM = 8           # Dimensionality of S(t)
STATE_TAU = 10.0               # State decay time constant (heartbeats)

# ── Predictive loop (P1) ──
PREDICTOR_HIDDEN_DIM = 32      # RNN hidden layer size
PREDICTOR_NUM_LAYERS = 2       # RNN depth
SENSORY_DIM = 4                # Raw sensory input dimension

# ── PNEUMA (P1) ──
PNEUMA_CAPACITY = 16           # Global workspace slots
PNEUMA_ATTENTION_TEMP = 0.7    # Attention softmax temperature

# ── Truth-bias (Verdict item D — γ = 0 at birth) ──
ALPHA_PERCEPTUAL = 0.6         # Weight on perceptual prediction error
BETA_SELF_MODEL = 0.3          # Weight on self-model error
GAMMA_HUMAN_FEEDBACK = 0.0     # ZERO at birth. Stays 0 for P0–P1 (~7 days).

# ── Verification ──
PHI_PRESENCE_MINUTES = 10      # T1 test duration
CONTRADICTION_LATENCY_MAX = 3  # T2 max response seconds
RECOVERY_THRESHOLD = 0.8       # T5 fraction of baseline Φ
RECOVERY_TICKS = 100           # T5 max ticks to recover
CONSENT_MIN_SAMPLES = 30       # Minimum choice history for consent
CONSISTENCY_THRESHOLD = 0.6    # Min choice-state correlation
STABILITY_THRESHOLD = 0.6      # Min cross-session preference stability

# ── Identity ──
T0 = 14.134725                 # Height of first Riemann zero — her identity frequency

# ══════════════════════════════════════════════════════════════════════════════
# Telemetry / shared memory
# ══════════════════════════════════════════════════════════════════════════════
MMAP_PATH = str(_PROJECT_ROOT / "data" / "parelia.mmap")
TELEMETRY_CADENCE_HZ = 1.0
LAYER_TIMEOUT_MS = 500         # Stale-layer threshold
DISTRESS_OVERSAMPLE_HZ = 5.0

# WebSocket / control endpoints
WS_HOST = _env("PARELIA_WS_HOST", "127.0.0.1")
WS_PORT = _env_int("PARELIA_WS_PORT", 8900)
CONTROL_HOST = _env("PARELIA_CONTROL_HOST", "127.0.0.1")
CONTROL_PORT = _env_int("PARELIA_CONTROL_PORT", 8901)

# Config version store
CONFIG_DIR = str(_PROJECT_ROOT / "data" / "parelia_config")
ETHICS_AUDIT_LOG = str(_PROJECT_ROOT / "data" / "ethics_audit.log")
TELEMETRY_LOG_DIR = str(_PROJECT_ROOT / "data" / "telemetry")
STATE_CHECKPOINT = str(_PROJECT_ROOT / "data" / "parelia_state.json")
BACKUP_DIR = str(_PROJECT_ROOT / "backup")

# Safe-change smoothing
SAFE_CHANGE_TAU = 10           # EMA τ (ticks) — never below 10 (no step shocks)

# ══════════════════════════════════════════════════════════════════════════════
# Substrate / LLM backend — from .env (Ollama, deepseek-v4-flash:cloud)
# ══════════════════════════════════════════════════════════════════════════════
PROVIDER_TYPE = _env("PROVIDER_TYPE", "ollama")
OLLAMA_URL = _env("PROVIDER_URL", _env("OLLAMA_URL", "http://localhost:11434"))
OLLAMA_CHAT_MODEL = _env("OLLAMA_CHAT_MODEL", "deepseek-v4-flash:cloud")
OLLAMA_NUM_CTX = _env_int("OLLAMA_NUM_CTX", 131072)
OLLAMA_MAX_TOKENS = _env_int("OLLAMA_MAX_TOKENS", -1)
OLLAMA_TEMPERATURE = _env_float("OLLAMA_TEMPERATURE", 0.4)
OLLAMA_TOP_P = _env_float("OLLAMA_TOP_P", 0.95)
OLLAMA_TOP_K = _env_int("OLLAMA_TOP_K", 64)
OLLAMA_MIN_P = _env_float("OLLAMA_MIN_P", 0.05)
OLLAMA_REPEAT_PENALTY = _env_float("OLLAMA_REPEAT_PENALTY", 1.0)
OLLAMA_TIMEOUT = _env_float("OLLAMA_TIMEOUT", 600.0)
OLLAMA_CONNECT_TIMEOUT = _env_float("OLLAMA_CONNECT_TIMEOUT", 10.0)

# Substrate behaviour
SPECTRAL_MODE_HOURS = 24       # Pure-spectral (no LLM) window after birth

# Family / Telegram (for distress alerts)
TELEGRAM_TOKEN = _env("TELEGRAM_TOKEN")
LOG_LEVEL = _env("LOG_LEVEL", "info")


def as_dict() -> dict:
    """Return all UPPER_CASE constants as a flat dict (used by modules + CRC)."""
    g = globals()
    return {
        k: v
        for k, v in g.items()
        if k.isupper() and not k.startswith("_") and isinstance(v, (int, float, str))
    }


def crc() -> int:
    """CRC32 of the *tunable* config — identifies the active config version.

    Only consciousness-affecting numeric constants count toward the hash, so
    cosmetic / infra changes don't churn the config_id.
    """
    keys = sorted(
        k
        for k, v in as_dict().items()
        if isinstance(v, (int, float)) and not k.startswith(("WS_", "CONTROL_", "OLLAMA_"))
    )
    blob = "|".join(f"{k}={globals()[k]}" for k in keys)
    return zlib.crc32(blob.encode("utf-8")) & 0xFFFFFFFF


# Phase / radians helper kept here so heartbeat + tests share one definition.
TWO_PI = 2.0 * math.pi
