"""Integration tests run against the restored development fixture (KB_TEST_DATABASE_URL), never production."""
import hashlib
import json
import os
import secrets
import tempfile

import pytest
import pytest_asyncio

FIX = "11111111-2222-4333-8444-555555555555"
OTHER = "99999999-0000-4000-8000-000000000000"

KEYS = {
    "read": (["kb.read"], [FIX]),
    "internal": (["kb.read", "kb.internal"], [FIX]),
    "full": (["kb.read", "kb.internal", "kb.restricted", "kb.export", "kb.admin"], [FIX]),
    "exportonly": (["kb.read", "kb.export"], [FIX]),
    "noread": (["kb.export"], [FIX]),
    "other": (["kb.read", "kb.internal", "kb.restricted"], [OTHER]),
    "expired": (["kb.read"], [FIX]),
}
RAW = {name: f"ckb_t{name}_{secrets.token_urlsafe(24)}" for name in KEYS}


def _setup_env():
    records = []
    for name, (scopes, inst) in KEYS.items():
        rec = {"key_id": f"t{name}", "key_sha256": hashlib.sha256(RAW[name].encode()).hexdigest(), "scopes": scopes, "instance_ids": inst}
        if name == "expired":
            rec["expires_at"] = "2020-01-01T00:00:00Z"
        records.append(rec)
    fd, path = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w") as fh:
        json.dump(records, fh)
    dsn = os.environ.get("KB_TEST_DATABASE_URL")
    if not dsn:
        pytest.exit("KB_TEST_DATABASE_URL must point at the restored development fixture", returncode=2)
    os.environ.update({"KB_DATABASE_URL": dsn, "KB_API_KEYS_FILE": path, "KB_DB_SSL": os.environ.get("KB_TEST_DB_SSL", "disable"),
                       "KB_RATE_LIMIT_PER_MINUTE": "100000", "KB_RATE_LIMIT_BURST": "100000", "KB_LOG_LEVEL": "WARNING"})
    os.environ.setdefault("KB_EMBED_CACHE", os.environ.get("KB_TEST_EMBED_CACHE", ".cache/fastembed"))


_setup_env()

from app.main import app  # noqa: E402
import httpx  # noqa: E402


@pytest_asyncio.fixture(scope="session")
async def client():
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c


def h(name: str) -> dict:
    return {"X-API-Key": RAW[name]}


@pytest.fixture
def keys():
    return RAW
