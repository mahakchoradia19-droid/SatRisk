from __future__ import annotations

import hashlib
import json
import secrets
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config.settings import get_settings

PLANS: dict[str, dict[str, Any]] = {
    "starter": {"monthly_call_quota": 10_000, "rate_per_minute": 60, "max_portfolio_assets": 500},
    "professional": {"monthly_call_quota": 100_000, "rate_per_minute": 300, "max_portfolio_assets": 5_000},
    "enterprise": {"monthly_call_quota": None, "rate_per_minute": 1_200, "max_portfolio_assets": 50_000},
}


class TenantError(ValueError):
    """Raised for invalid tenant operations (unknown plan, duplicate org, etc.)."""


class TenantRegistry:
    """Organizations and their API keys, persisted as a JSON file.

    Keys are stored as SHA-256 hashes; the plaintext key is returned exactly once
    at creation time. The bootstrap admin key is the legacy API_KEY env var.
    """

    def __init__(self, data_dir: str | None = None):
        self._lock = threading.RLock()
        self._dir = Path(data_dir or get_settings().data_dir)
        self._path = self._dir / "tenants.json"
        self._orgs: dict[str, dict[str, Any]] = {}
        self._key_index: dict[str, str] = {}
        self._load()

    def create_org(self, name: str, plan: str = "starter") -> dict[str, Any]:
        if plan not in PLANS:
            raise TenantError(f"Unknown plan '{plan}'. Choose one of: {', '.join(PLANS)}.")
        with self._lock:
            if any(org["name"].lower() == name.strip().lower() for org in self._orgs.values()):
                raise TenantError(f"An organization named '{name}' already exists.")
            org_id = uuid.uuid4().hex[:12]
            api_key, key_hash = self._new_key()
            org = {
                "org_id": org_id,
                "name": name.strip(),
                "plan": plan,
                "key_hashes": [key_hash],
                "created_at": datetime.now(UTC).isoformat(),
                "active": True,
            }
            self._orgs[org_id] = org
            self._key_index[key_hash] = org_id
            self._persist()
        return {**self._public(org), "api_key": api_key}

    def rotate_key(self, org_id: str) -> dict[str, Any]:
        with self._lock:
            org = self._orgs.get(org_id)
            if not org:
                raise TenantError("Organization not found.")
            for old_hash in org["key_hashes"]:
                self._key_index.pop(old_hash, None)
            api_key, key_hash = self._new_key()
            org["key_hashes"] = [key_hash]
            self._key_index[key_hash] = org_id
            self._persist()
        return {**self._public(org), "api_key": api_key}

    def set_plan(self, org_id: str, plan: str) -> dict[str, Any]:
        if plan not in PLANS:
            raise TenantError(f"Unknown plan '{plan}'. Choose one of: {', '.join(PLANS)}.")
        with self._lock:
            org = self._orgs.get(org_id)
            if not org:
                raise TenantError("Organization not found.")
            org["plan"] = plan
            self._persist()
            return self._public(org)

    def deactivate(self, org_id: str) -> dict[str, Any]:
        with self._lock:
            org = self._orgs.get(org_id)
            if not org:
                raise TenantError("Organization not found.")
            org["active"] = False
            self._persist()
            return self._public(org)

    def resolve_key(self, api_key: str | None) -> dict[str, Any] | None:
        """Map a raw API key to its organization; None when the key is unknown."""
        if not api_key:
            return None
        key_hash = _hash_key(api_key)
        with self._lock:
            org_id = self._key_index.get(key_hash)
            org = self._orgs.get(org_id) if org_id else None
            if org and org.get("active"):
                return self._public(org)
        return None

    def get(self, org_id: str) -> dict[str, Any] | None:
        with self._lock:
            org = self._orgs.get(org_id)
            return self._public(org) if org else None

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [self._public(org) for org in self._orgs.values()]

    def has_orgs(self) -> bool:
        with self._lock:
            return bool(self._orgs)

    def plan_limits(self, org: dict[str, Any]) -> dict[str, Any]:
        return PLANS.get(org.get("plan", "starter"), PLANS["starter"])

    def _public(self, org: dict[str, Any]) -> dict[str, Any]:
        plan = org.get("plan", "starter")
        return {
            "org_id": org["org_id"],
            "name": org["name"],
            "plan": plan,
            "limits": PLANS.get(plan, PLANS["starter"]),
            "created_at": org["created_at"],
            "active": org.get("active", True),
        }

    @staticmethod
    def _new_key() -> tuple[str, str]:
        api_key = f"grk_{secrets.token_urlsafe(32)}"
        return api_key, _hash_key(api_key)

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return
        self._orgs = {org["org_id"]: org for org in data.get("orgs", [])}
        self._key_index = {
            key_hash: org_id for org_id, org in self._orgs.items() for key_hash in org.get("key_hashes", [])
        }

    def _persist(self) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps({"orgs": list(self._orgs.values())}, indent=2), encoding="utf-8")


def _hash_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


tenant_registry = TenantRegistry()
