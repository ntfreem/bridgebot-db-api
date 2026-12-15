"""Shared, parameterised SQL fragments: access control, metadata filters, pagination."""
import base64
import json

from app.core.errors import InvalidRequest
from app.schemas.common import EntryFilters, Group
from app.security.access import DATA_CLASS_SQL, KIND_SQL, TICKET_SQL
from app.security.auth import Access

DOMAIN_SQL = "substring(s.url FROM '^[a-z]+://([^/]+)')"

GROUP_SQL = {
    Group.knowledge: f"s.type IN ('faq','tech_note') AND NOT {TICKET_SQL}",
    Group.ticket_solutions: TICKET_SQL,
    Group.urls: f"s.type = 'url' AND NOT {TICKET_SQL}",
    Group.documents: "s.type = 'document'",
}

FINGERPRINT_SQL = "encode(sha256(convert_to('1' || chr(31) || s.instance_id || chr(31) || s.title || chr(31) || s.content, 'UTF8')), 'hex')"


class Params:
    def __init__(self):
        self.args: list = []

    def add(self, value) -> str:
        self.args.append(value)
        return f"${len(self.args)}"


def access_sql(p: Params, access: Access, chunk_alias: str | None = None) -> str:
    """Workspace + data-class grants. Applied inside every candidate query (before LIMIT)."""
    inst = p.add(access.instance_ids)
    sql = f"s.instance_id = ANY({inst}::text[]) AND {DATA_CLASS_SQL} = ANY({p.add(access.data_classes)}::text[])"
    if chunk_alias:
        sql = f"{chunk_alias}.instance_id = ANY({inst}::text[]) AND " + sql
    return sql


def _ts(col: str) -> str:
    return f"NULLIF(s.{col}, '')::timestamptz"


def filters_sql(p: Params, f: EntryFilters | None) -> str:
    if f is None:
        return ""
    clauses: list[str] = []
    if f.types:
        clauses.append(f"s.type = ANY({p.add(f.types)}::text[])")
    if f.kinds:
        clauses.append(f"{KIND_SQL} = ANY({p.add(f.kinds)}::text[])")
    if f.data_classes:
        clauses.append(f"{DATA_CLASS_SQL} = ANY({p.add(f.data_classes)}::text[])")
    if f.categories:
        clauses.append(f"s.category = ANY({p.add(f.categories)}::text[])")
    if f.tags:
        clauses.append(f"COALESCE(s.tags, '{{}}'::text[]) && {p.add(f.tags)}::text[]")
    if f.domain:
        clauses.append(f"{DOMAIN_SQL} = {p.add(f.domain.lower())}")
    if f.min_priority is not None:
        clauses.append(f"s.priority >= {p.add(f.min_priority)}")
    if f.max_priority is not None:
        clauses.append(f"s.priority <= {p.add(f.max_priority)}")
    if f.is_active is not None:
        clauses.append(f"s.is_active = {p.add(f.is_active)}")
    for col, op, val in (("created_at", ">=", f.created_since), ("created_at", "<", f.created_until),
                         ("updated_at", ">=", f.updated_since), ("updated_at", "<", f.updated_until)):
        if val is not None:
            clauses.append(f"{_ts(col)} {op} {p.add(val)}::timestamptz")
    if f.entry_ids:
        clauses.append(f"s.id = ANY({p.add(f.entry_ids)}::text[])")
    if f.group:
        clauses.append(f"({GROUP_SQL[f.group]})")
    if f.title_contains:
        clauses.append(f"strpos(lower(s.title), lower({p.add(f.title_contains)})) > 0")
    if f.url:
        clauses.append(f"s.url = {p.add(f.url)}")
    if f.canonical_url:
        clauses.append(f"s.canonical_url = {p.add(f.canonical_url)}")
    if f.import_key:
        clauses.append(f"s.import_key = {p.add(f.import_key)}")
    return "".join(f" AND {c}" for c in clauses)


SORT_FIELDS = {"created_at": "s.created_at", "updated_at": "s.updated_at", "title": "s.title", "priority": "s.priority", "id": "s.id"}


def order_sql(sort: str, order: str) -> str:
    if sort not in SORT_FIELDS:
        raise InvalidRequest(f"Unsupported sort field '{sort}'. Allowed: {', '.join(SORT_FIELDS)}")
    direction = "ASC" if order == "asc" else "DESC"
    tie = "" if sort == "id" else f", s.id {direction}"
    return f"ORDER BY {SORT_FIELDS[sort]} {direction} NULLS LAST{tie}"


def encode_cursor(offset: int, signature: str) -> str:
    return base64.urlsafe_b64encode(json.dumps({"o": offset, "s": signature}).encode()).decode().rstrip("=")


def decode_cursor(cursor: str | None, signature: str, max_offset: int) -> int:
    if not cursor:
        return 0
    try:
        data = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        offset = int(data["o"])
    except Exception:
        raise InvalidRequest("Malformed cursor.") from None
    if data.get("s") != signature:
        raise InvalidRequest("Cursor does not match the current filters or sort order.")
    if offset < 0 or offset > max_offset:
        raise InvalidRequest(f"Cursor offset exceeds the maximum of {max_offset}; narrow the filters.")
    return offset
