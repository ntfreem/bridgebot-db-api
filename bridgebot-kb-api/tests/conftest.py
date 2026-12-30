"""Integration tests against a real knowledge database (KB_TEST_DATABASE_URL), read-only.

Expected values are not hard-coded: at session start a *snapshot* of the test workspace is read straight from the database with
independent SQL (see `_snapshot`), and every test compares API responses against it. That keeps the suite valid as the live
knowledge base grows or changes between runs. If BridgeBot writes to the knowledge base *during* a run, count assertions can
fail spuriously: re-run.

Environment:
  KB_TEST_DATABASE_URL   DSN of the knowledge DB (use the read-only bridgebot_kb_api role)        [required]
  KB_TEST_INSTANCE_ID    workspace to test; optional when the database holds exactly one workspace
  KB_TEST_DB_SSL         asyncpg ssl mode for the API under test (default: disable)
"""
import asyncio
import hashlib
import json
import os
import secrets
import tempfile
import uuid
from dataclasses import dataclass, field

import asyncpg
import pytest
import pytest_asyncio

DSN = os.environ.get("KB_TEST_DATABASE_URL")
if not DSN:
    pytest.exit("KB_TEST_DATABASE_URL must point at the knowledge database (read-only role)", returncode=2)

# Expected access policy, restated independently of app/security/access.py (ACCESS_CONTROL_MATRIX):
# Zendesk ticket URLs / zendesk-ticket-* tags are ticket solutions; those plus [DSC]/"Conversation with" titles and any
# zendesk tag are customer data (kb.restricted). Other rows are classified by stored type; unknown types are never granted.
_SNAPSHOT_SQL = r"""
SELECT s.id, s.type, s.title, s.url, s.canonical_url, s.is_active, s.priority, COALESCE(s.category, '') AS category,
       COALESCE(s.tags, '{}') AS tags, NULLIF(s.created_at, '') AS created_at, char_length(s.content) AS chars,
       substring(s.url FROM '^[a-z]+://([^/]+)') AS domain, md5(s.content) AS content_md5,
       (COALESCE(s.url, '') ~ '^https://[A-Za-z0-9-]+\.zendesk\.com/agent/tickets/[0-9]+$'
        OR EXISTS (SELECT 1 FROM unnest(COALESCE(s.tags, '{}')) t WHERE t LIKE 'zendesk-ticket-%')) AS is_ticket,
       (s.title LIKE '[DSC]%' OR s.title ILIKE 'Conversation with %'
        OR EXISTS (SELECT 1 FROM unnest(COALESCE(s.tags, '{}')) t WHERE t = 'zendesk' OR t LIKE 'zendesk-%')) AS customer_hint,
       (SELECT count(*) FROM knowledge_chunks c WHERE c.source_id = s.id) AS n_parts,
       (SELECT count(*) FROM knowledge_chunks c WHERE c.source_id = s.id AND c.embedding IS NOT NULL) AS n_embedded,
       (SELECT count(*) FROM knowledge_chunks c WHERE c.source_id = s.id AND c.source_fingerprint IS DISTINCT FROM
            encode(sha256(convert_to('1' || chr(31) || s.instance_id || chr(31) || s.title || chr(31) || s.content, 'UTF8')), 'hex')) AS n_stale
FROM knowledge_sources_index s WHERE s.instance_id = $1
"""
TYPE_CLASS = {"url": "public_web", "faq": "org_faq", "tech_note": "internal_tech_note", "document": "uploaded_document"}
SCOPE_CLASSES = {"read": {"public_web", "org_faq"},
                 "internal": {"public_web", "org_faq", "internal_tech_note", "uploaded_document"},
                 "full": {"public_web", "org_faq", "internal_tech_note", "uploaded_document", "customer_ticket_solution"}}


@dataclass
class Snapshot:
    inst: str
    entries: list[dict]
    substring_hits: dict[str, set] = field(default_factory=dict)  # substring -> entry ids whose parts contain it

    def visible(self, level: str) -> list[dict]:
        return [e for e in self.entries if e["data_class"] in SCOPE_CLASSES[level]]

    def ids(self, level: str) -> set:
        return {e["id"] for e in self.visible(level)}

    def hidden_from(self, level: str) -> set:
        return {e["id"] for e in self.entries} - self.ids(level)

    def of_class(self, *classes) -> list[dict]:
        return [e for e in self.entries if e["data_class"] in classes]

    def first(self, *classes, prefer_parts: bool = True):
        rows = sorted(self.of_class(*classes), key=lambda e: (-(e["n_parts"] > 0) if prefer_parts else 0, e["id"]))
        return rows[0] if rows else None


def _classify(r: dict) -> dict:
    r = dict(r)
    r["tags"] = list(r["tags"])
    r["data_class"] = "customer_ticket_solution" if (r["is_ticket"] or r["customer_hint"]) else TYPE_CLASS.get(r["type"], "unclassified")
    r["kind"] = "ticket_solution" if r["is_ticket"] else r["type"]
    return r


async def _snapshot() -> Snapshot:
    conn = await asyncpg.connect(DSN, timeout=10)
    try:
        async with conn.transaction(readonly=True):
            inst = os.environ.get("KB_TEST_INSTANCE_ID")
            if not inst:
                found = [r[0] for r in await conn.fetch("SELECT DISTINCT instance_id FROM knowledge_sources_index")]
                if len(found) != 1:
                    pytest.exit(f"KB_TEST_INSTANCE_ID is required: the database holds {len(found)} workspaces", returncode=2)
                inst = found[0]
            entries = [_classify(dict(r)) for r in await conn.fetch(_SNAPSHOT_SQL, inst)]
            if not entries:
                pytest.exit(f"workspace {inst} has no entries", returncode=2)
            snap = Snapshot(inst, entries)
            for sub in ("cardano-cli", "govActionDeposit"):
                rows = await conn.fetch("SELECT DISTINCT source_id FROM knowledge_chunks WHERE instance_id = $1 AND strpos(content, $2) > 0", inst, sub)
                snap.substring_hits[sub] = {r[0] for r in rows}
            return snap
    finally:
        await conn.close()


SNAP = asyncio.run(_snapshot())
FIX = SNAP.inst
OTHER = str(uuid.UUID(int=uuid.UUID(FIX).int ^ 1)) if len(FIX) == 36 else FIX + "-other"


def _pick_sample() -> dict:
    """A public, active, fully embedded URL entry with >=3 parts and no duplicate (so vector self-match is unique). Prefers a CIP."""
    dup_md5 = {e["content_md5"] for e in SNAP.entries if sum(x["content_md5"] == e["content_md5"] for x in SNAP.entries) > 1}
    dup_urls = {e["canonical_url"] for e in SNAP.entries if e["canonical_url"] and sum(x["canonical_url"] == e["canonical_url"] for x in SNAP.entries) > 1}
    ok = [e for e in SNAP.of_class("public_web") if e["is_active"] and e["canonical_url"] and e["domain"] and e["n_parts"] >= 3
          and e["n_embedded"] == e["n_parts"] and e["n_stale"] == 0 and e["content_md5"] not in dup_md5 and e["canonical_url"] not in dup_urls]
    if not ok:
        pytest.exit("no suitable public sample entry in the workspace (need an active URL entry with >=3 embedded parts)", returncode=2)
    cips = [e for e in ok if e["title"].upper().startswith("CIP-")]
    return sorted(cips or ok, key=lambda e: (e["title"], e["id"]))[0]


SAMPLE = _pick_sample()
TICKET = SNAP.first("customer_ticket_solution")
NOTE = SNAP.first("internal_tech_note")
DOC = SNAP.first("uploaded_document")
INACTIVE = next((e for e in sorted(SNAP.entries, key=lambda e: e["id"]) if not e["is_active"]), None)

KEYS = {
    "read": (["kb.read"], [FIX]),
    "internal": (["kb.read", "kb.internal"], [FIX]),
    "full": (["kb.read", "kb.internal", "kb.restricted", "kb.export", "kb.admin"], [FIX]),
    "exportonly": (["kb.read", "kb.export"], [FIX]),
    "noread": (["kb.export"], [FIX]),
    "other": (["kb.read", "kb.internal", "kb.restricted"], [OTHER]),
    "both": (["kb.read", "kb.internal"], [FIX, OTHER]),
    "expired": (["kb.read"], [FIX]),
}
RAW = {name: f"bbkb_t{name}_{secrets.token_urlsafe(24)}" for name in KEYS}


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
    os.environ.update({"KB_DATABASE_URL": DSN, "KB_API_KEYS_FILE": path, "KB_DB_SSL": os.environ.get("KB_TEST_DB_SSL", "disable"),
                       "KB_RATE_LIMIT_PER_MINUTE": "100000", "KB_RATE_LIMIT_BURST": "100000", "KB_LOG_LEVEL": "WARNING"})
    os.environ.setdefault("KB_EMBED_CACHE", os.environ.get("KB_TEST_EMBED_CACHE", ".cache/fastembed"))


_setup_env()

from app.main import app  # noqa: E402
import httpx  # noqa: E402


@pytest_asyncio.fixture(scope="session")
async def client():
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test", timeout=60) as c:
            yield c


def h(name: str) -> dict:
    return {"X-API-Key": RAW[name]}


async def collect(client, path: str, key: str, params: dict | None = None, limit: int = 100) -> list[dict]:
    """GET a cursor-paginated list endpoint to the end."""
    out, cursor = [], None
    while True:
        p = {**(params or {}), "limit": limit} | ({"cursor": cursor} if cursor else {})
        r = await client.get(path, params=p, headers=h(key))
        assert r.status_code == 200, (path, r.status_code, r.text[:300])
        body = r.json()
        out += body["data"]
        cursor = (body.get("page") or {}).get("next_cursor")
        if not cursor:
            return out


@pytest.fixture
def keys():
    return RAW
