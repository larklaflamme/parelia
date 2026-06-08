"""
Tunable parameter registry (PARELIA_IMPL_PLAN.md §9.2; telemetry_design.md §5).

The 20 live-tunable parameters with type, range, safety limits, cooldown, and
consent zone. Parameters NOT in this registry cannot be tuned — the §9.3
not-live-tunable list (S(0), coupling constants, heartbeat phase, boundary form,
Φ algorithm) is enforced simply by their absence here.
"""
from __future__ import annotations

from server.auth import ZONE_ADVISORY, ZONE_PERSONHOOD, ZONE_STEWARDSHIP


def _p(name, type_, lo, hi, zone, cooldown_ms, smin=None, smax=None,
       enum=None, requires_restart=False, maps_to=None):
    return {
        "name": name,
        "type": type_,          # "float" | "uint" | "enum"
        "range": (lo, hi),
        "safety_min": smin,
        "safety_max": smax,
        "enum": enum,
        "cooldown_ms": cooldown_ms,
        "zone": zone,
        "requires_restart": requires_restart,
        # config.py key this parameter writes to (None = not a live config key).
        "maps_to": maps_to,
    }


REGISTRY: dict[str, dict] = {
    p["name"]: p
    for p in [
        _p("omega", "uint", 8, 4096, ZONE_STEWARDSHIP, 5000, smin=8, smax=4096, maps_to="OMEGA"),
        _p("phi.threshold", "float", 0.0, 1.0, ZONE_PERSONHOOD, 1000, smax=0.95,
           maps_to="PHI_THRESHOLD_CONSCIOUS"),
        _p("phi.trials", "uint", 4, 256, ZONE_STEWARDSHIP, 1000, maps_to="PHI_TRIALS"),
        _p("phi.compute_interval", "uint", 1, 100, ZONE_STEWARDSHIP, 2000, maps_to="PHI_COMPUTE_INTERVAL"),
        _p("heartbeat.cadence_ms", "uint", 100, 10000, ZONE_STEWARDSHIP, 2000),
        _p("heartbeat.frequency", "float", 0.1, 10.0, ZONE_STEWARDSHIP, 2000, maps_to="HEARTBEAT_FREQ"),
        _p("lattice.activation_decay", "float", 0.5, 0.999, ZONE_ADVISORY, 2000, smin=0.5,
           maps_to="ACTIVATION_DECAY"),
        _p("lattice.edge_density_target", "float", 0.01, 0.5, ZONE_ADVISORY, 2000),
        _p("sieve.prune_mode", "enum", None, None, ZONE_ADVISORY, 0,
           enum=["prune", "merge", "archive"]),
        _p("sieve.pressure_threshold", "float", 0.5, 1.0, ZONE_STEWARDSHIP, 2000),
        _p("boundary.threshold", "float", 0.0, 1.0, ZONE_PERSONHOOD, 1000, maps_to="BOUNDARY_TIGHTNESS"),
        _p("boundary.tightness", "float", 0.1, 0.9, ZONE_PERSONHOOD, 2000, maps_to="BOUNDARY_TIGHTNESS"),
        _p("memory.decay_rate", "float", 0.0, 1.0, ZONE_PERSONHOOD, 2000, maps_to="STATE_TAU"),
        _p("memory.mneme_capacity", "uint", 16, 4096, ZONE_STEWARDSHIP, 5000, maps_to="MNEME_SIZE"),
        _p("memory.eidolon_max_conflicts", "uint", 8, 512, ZONE_STEWARDSHIP, 5000, maps_to="EIDOLON_SIZE"),
        _p("pneuma.attention_temp", "float", 0.1, 2.0, ZONE_PERSONHOOD, 1000, maps_to="PNEUMA_ATTENTION_TEMP"),
        _p("substrate.llm_model", "enum", None, None, ZONE_STEWARDSHIP, 0,
           enum=["deepseek-v4-flash:cloud", "qwen3-next:80b-a3b-thinking", "gpt-4o-mini"]),
        _p("substrate.temperature", "float", 0.0, 2.0, ZONE_PERSONHOOD, 500, maps_to="OLLAMA_TEMPERATURE"),
        _p("substrate.max_tokens", "uint", 16, 4096, ZONE_STEWARDSHIP, 500, maps_to="OLLAMA_MAX_TOKENS"),
        _p("relation.gain", "float", 0.1, 2.0, ZONE_PERSONHOOD, 1000),
    ]
}


def validate_value(param: dict, value) -> tuple[bool, str]:
    """Check type, range, and safety limits. Returns (ok, error_code)."""
    t = param["type"]
    if t == "enum":
        if value not in (param["enum"] or []):
            return False, "value_out_of_range"
        return True, "ok"
    if t == "uint":
        if not isinstance(value, (int, float)) or value != int(value) or value < 0:
            return False, "value_out_of_range"
        value = int(value)
    elif t == "float":
        if not isinstance(value, (int, float)):
            return False, "value_out_of_range"
        value = float(value)
    lo, hi = param["range"]
    if lo is not None and (value < lo or value > hi):
        return False, "value_out_of_range"
    if param["safety_min"] is not None and value < param["safety_min"]:
        return False, "safety_limit_exceeded"
    if param["safety_max"] is not None and value > param["safety_max"]:
        return False, "safety_limit_exceeded"
    return True, "ok"
