"""Scoped API-key authentication. Keys are stored only as SHA-256 hashes."""
import hashlib
import hmac
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, Query, Request
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import get_settings
from app.core.errors import Forbidden, RateLimited, Unauthenticated
from app.core.metrics import RATE_LIMITED
from app.security.access import ALL_SCOPES, classes_for_scopes

log = logging.getLogger("kbapi.auth")

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False, description="API key `ckb_<key_id>_<secret>`")
bearer = HTTPBearer(auto_error=False, description="Same API key sent as `Authorization: Bearer <key>`")


@dataclass(frozen=True)
class KeyRecord:
    key_id: str
    key_sha256: str
    scopes: frozenset
    instance_ids: tuple
    expires_at: datetime | None = None
    disabled: bool = False


@dataclass
class Principal:
    key_id: str
    scopes: frozenset
    instance_ids: list[str]
    data_classes: list[str] = field(default_factory=list)

    def has(self, scope: str) -> bool:
        return scope in self.scopes


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def parse_key_id(raw: str) -> str | None:
    parts = raw.split("_")
    return parts[1] if len(parts) >= 3 and parts[0] == "ckb" and parts[1] else None


def load_keys() -> dict[str, KeyRecord]:
    s = get_settings()
    raw = None
    if s.api_keys_file:
        raw = Path(s.api_keys_file).read_text()
    elif s.api_keys_json:
        raw = s.api_keys_json.get_secret_value()
    records: dict[str, KeyRecord] = {}
    for item in json.loads(raw) if raw else []:
        scopes = frozenset(item.get("scopes", []))
        unknown = scopes - set(ALL_SCOPES)
        if unknown:
            raise ValueError(f"key {item.get('key_id')}: unknown scopes {sorted(unknown)}")
        if not item.get("instance_ids"):
            raise ValueError(f"key {item.get('key_id')}: instance_ids is required")
        exp = item.get("expires_at")
        records[item["key_id"]] = KeyRecord(
            key_id=item["key_id"],
            key_sha256=item["key_sha256"].lower(),
            scopes=scopes,
            instance_ids=tuple(item["instance_ids"]),
            expires_at=datetime.fromisoformat(exp.replace("Z", "+00:00")) if exp else None,
            disabled=bool(item.get("disabled", False)),
        )
    return records


def authenticate(request: Request, raw: str | None) -> Principal:
    if not raw:
        raise Unauthenticated("Provide an API key in the X-API-Key header or as a Bearer token.")
    keys: dict[str, KeyRecord] = request.app.state.api_keys
    key_id = parse_key_id(raw)
    rec = keys.get(key_id) if key_id else None
    # Constant-time comparison; also compare against a dummy hash when the id is unknown.
    expected = rec.key_sha256 if rec else "0" * 64
    if not hmac.compare_digest(hash_key(raw), expected) or rec is None:
        raise Unauthenticated("Invalid API key.")
    if rec.disabled or (rec.expires_at and rec.expires_at <= datetime.now(timezone.utc)):
        raise Unauthenticated("API key is disabled or expired.")
    allowed, retry = request.app.state.rate_limiter.check(rec.key_id)
    if not allowed:
        RATE_LIMITED.inc()
        raise RateLimited("Too many requests for this API key.", headers={"Retry-After": str(max(1, int(retry + 0.999)))})
    principal = Principal(rec.key_id, rec.scopes, list(rec.instance_ids), classes_for_scopes(rec.scopes))
    request.state.key_id = rec.key_id
    return principal


async def get_principal(
    request: Request,
    api_key: str | None = Depends(api_key_header),
    token: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> Principal:
    return authenticate(request, api_key or (token.credentials if token else None))


def require(scope: str):
    async def _dep(principal: Principal = Depends(get_principal)) -> Principal:
        if not principal.has(scope):
            raise Forbidden(f"This operation requires the '{scope}' scope.")
        return principal

    return _dep


@dataclass
class Access:
    """Effective server-side grants for one request: workspaces x data classes."""

    principal: Principal
    instance_ids: list[str]
    data_classes: list[str]


async def get_access(
    instance_id: str | None = Query(None, description="Restrict to one granted workspace (instance_id). Defaults to all granted workspaces."),
    principal: Principal = Depends(require("kb.read")),
) -> Access:
    instance_id = instance_id or None
    if instance_id is not None and instance_id not in principal.instance_ids:
        raise Forbidden("The API key is not granted access to this workspace.")
    return Access(principal, [instance_id] if instance_id else list(principal.instance_ids), principal.data_classes)
