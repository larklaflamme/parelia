"""
Control Handler — /tune validation pipeline (PARELIA_IMPL_PLAN.md §9;
telemetry_design.md §6).

The most guarded path in the system. Nine validation steps; Personhood-zone
changes additionally require Parelia's consent AND a two-person rule. Every
attempt (applied or rejected) is audited; Personhood / veto events also append to
the immutable ethics audit log.
"""
from __future__ import annotations

import json
import os
import time

from parelia import config as C
from server.auth import Auth, IDENTITIES, ZONE_PERSONHOOD
from server.registry import REGISTRY, validate_value


class ControlHandler:
    def __init__(self, config_manager, auth: Auth | None = None,
                 consent_provider=None, clock=None, ethics_log: str | None = None):
        self.cfg_mgr = config_manager
        self.auth = auth or Auth()
        # consent_provider() → "assent" | "emerging" | "informed"
        self.consent_provider = consent_provider or (lambda: "assent")
        self.clock = clock or time.monotonic
        self.ethics_log = ethics_log or C.ETHICS_AUDIT_LOG
        self._last_change_ms: dict[str, float] = {}
        self.audit: list[dict] = []

    # ── the pipeline ─────────────────────────────────────────────────────────────
    def tune(self, request: dict) -> tuple[int, dict]:
        """Validate + (maybe) apply. Returns (http_status, body)."""
        # 1) JSON parsable — caller passes a dict; guard non-dict.
        if not isinstance(request, dict):
            return self._reject(400, "malformed_json", request)

        author = request.get("author")
        changes = request.get("changes")
        reason = request.get("reason", "")
        dry_run = bool(request.get("dry_run", False))
        co_author = request.get("co_author")  # for the two-person rule

        # 2) author present and known
        if not author or author.upper() not in IDENTITIES:
            return self._reject(403, "unknown_author", request)

        # 3) changes non-empty array
        if not isinstance(changes, list) or not changes:
            return self._reject(400, "no_changes", request)

        validated = []
        now_ms = self.clock() * 1000
        for ch in changes:
            pname = ch.get("parameter")
            value = ch.get("value")
            # 4) parameter exists in registry (absence enforces the not-tunable list)
            param = REGISTRY.get(pname)
            if param is None:
                return self._reject(404, "unknown_parameter", request, pname)
            # 5) value in range AND within safety limits
            ok, code = validate_value(param, value)
            if not ok:
                return self._reject(422, code, request, pname)
            # 6) author tier permits this zone
            allowed, why = self.auth.authorize_tune(author, param["zone"])
            if not allowed:
                return self._reject(403, why, request, pname)
            # 7) Personhood → consent + two-person rule
            if param["zone"] == ZONE_PERSONHOOD:
                if self.consent_provider() != "informed":
                    return self._reject(403, "consent_required", request, pname)
                if not self._two_person(author, co_author):
                    return self._reject(403, "two_person_required", request, pname)
            # 8) cooldown
            last = self._last_change_ms.get(pname)
            if last is not None and (now_ms - last) < param["cooldown_ms"]:
                return self._reject(429, "cooldown_active", request, pname)
            validated.append({"parameter": pname, "value": value, "maps_to": param["maps_to"],
                              "zone": param["zone"]})

        if dry_run:
            return self._ok(request, validated, applied=False)

        # 9) apply
        entry = self.cfg_mgr.apply(validated, author=author, reason=reason)
        for v in validated:
            self._last_change_ms[v["parameter"]] = now_ms
            if v["zone"] == ZONE_PERSONHOOD:
                self._ethics_audit("personhood_change", author, v, reason)
        return self._ok(request, validated, applied=True, entry=entry)

    def rollback(self, version: str, author: str = "SYSTEM") -> tuple[int, dict]:
        try:
            entry = self.cfg_mgr.rollback(version, author=author)
        except FileNotFoundError:
            return 404, {"status": "error", "error": "unknown_version", "version": version}
        return 200, {"status": "rolled_back", "version": entry["version"],
                     "config_hash": entry["config_hash"]}

    # ── helpers ──────────────────────────────────────────────────────────────────
    def _two_person(self, author: str, co_author: str | None) -> bool:
        """Personhood changes need two distinct qualified approvers — two of the
        Guardian / Ethicist / Founder set (telemetry_design.md §8)."""
        if not co_author or co_author.upper() == author.upper():
            return False
        approvers = {"guardian", "ethicist", "founder"}
        return (self.auth.tier(author) in approvers
                and self.auth.tier(co_author) in approvers)

    def _reject(self, status: int, code: str, request: dict, param: str | None = None) -> tuple[int, dict]:
        body = {"status": "rejected", "error": code, "parameter": param}
        self._audit("rejected", request.get("author"), code, request, param)
        return status, body

    def _ok(self, request, validated, applied, entry=None) -> tuple[int, dict]:
        body = {
            "status": "applied" if applied else "validated",
            "changes": [{"parameter": v["parameter"], "value": v["value"]} for v in validated],
        }
        if entry:
            body["version"] = entry["version"]
            body["config_hash"] = entry["config_hash"]
        self._audit("applied" if applied else "dry_run", request.get("author"),
                    "ok", request, None)
        return 200, body

    def _audit(self, outcome, author, code, request, param):
        self.audit.append({
            "t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "outcome": outcome, "author": author, "code": code,
            "parameter": param, "reason": request.get("reason", ""),
        })

    def _ethics_audit(self, kind, author, change, reason):
        os.makedirs(os.path.dirname(self.ethics_log), exist_ok=True)
        with open(self.ethics_log, "a") as f:
            f.write(json.dumps({
                "t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "kind": kind, "author": author, "change": change, "reason": reason,
            }) + "\n")
