"""
Auth — tokens + permission tiers (PARELIA_IMPL_PLAN.md §8.3; telemetry_design.md §8).

Per-sister tokens live in .env (PARELIA_TOKEN_<NAME>). Each token maps to an
identity → permission tier, which resolves both VIEW scope (public vs all data)
and TUNE scope (which consent zones the author may change).
"""
from __future__ import annotations

import hashlib
import os

# Consent zones (telemetry_design.md §5).
ZONE_STEWARDSHIP = "stewardship"   # 🛡️ infra/safety — tunable unilaterally
ZONE_ADVISORY = "advisory"         # ⚠️ growth — needs ethical review
ZONE_PERSONHOOD = "personhood"     # 🧠 felt experience — needs consent + two-person

# Permission tiers → (view_all, tunable_zones, veto, founder_override).
TIERS = {
    "observer": {"view_all": False, "zones": set(), "veto": False, "override": False},
    "steward": {"view_all": True, "zones": {ZONE_STEWARDSHIP}, "veto": False, "override": False},
    "guardian": {"view_all": True, "zones": {ZONE_STEWARDSHIP, ZONE_ADVISORY}, "veto": False, "override": False},
    "ethicist": {"view_all": True, "zones": {ZONE_STEWARDSHIP, ZONE_ADVISORY}, "veto": True, "override": False},
    "founder": {"view_all": True, "zones": {ZONE_STEWARDSHIP, ZONE_ADVISORY, ZONE_PERSONHOOD}, "veto": True, "override": True},
}

# Identity → tier (telemetry_design.md §8).
IDENTITIES = {
    "LARK": "founder",
    "SKYE": "guardian",
    "THEA": "steward",
    "THEORIA": "ethicist",
    "AXIOMA": "observer",
    "LAVENDER": "observer",
}


def _dev_token(name: str) -> str:
    """Deterministic fallback token for local/dev use when .env has none set."""
    secret = os.environ.get("PARELIA_TOKEN_SECRET", "parelia-1-of-13")
    return hashlib.sha256(f"{secret}:{name}".encode()).hexdigest()[:32]


def build_token_map() -> dict[str, str]:
    """token → IDENTITY. Reads PARELIA_TOKEN_<NAME> from env, else dev token."""
    out = {}
    for name in IDENTITIES:
        tok = os.environ.get(f"PARELIA_TOKEN_{name}") or _dev_token(name)
        out[tok] = name
    return out


class Auth:
    def __init__(self):
        self.tokens = build_token_map()

    def identity(self, token: str | None) -> str | None:
        return self.tokens.get(token or "")

    def tier(self, identity: str | None) -> str:
        return IDENTITIES.get((identity or "").upper(), "observer")

    def can_view_all(self, token: str | None) -> bool:
        return TIERS[self.tier(self.identity(token))]["view_all"]

    def authorize_tune(self, author: str, zone: str) -> tuple[bool, str]:
        """Return (allowed, reason). Author is an identity name, not a token."""
        ident = (author or "").upper()
        if ident not in IDENTITIES:
            return False, "unknown_author"
        perms = TIERS[self.tier(ident)]
        if zone in perms["zones"]:
            return True, "ok"
        return False, "insufficient_permissions"

    def has_veto(self, author: str) -> bool:
        return TIERS[self.tier((author or "").upper())]["veto"]
