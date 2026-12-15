"""Resource retrieval: entries, parts (chunks), FAQs, tech notes, CIPs, reconstruction, provenance."""
from datetime import datetime

from fastapi import APIRouter, Depends, Path, Query, Request
from pydantic import ValidationError

from app.api import deps
from app.core.errors import InvalidRequest
from app.repositories.sqlbuild import decode_cursor, encode_cursor
from app.schemas.common import BatchResponse, EntryFilters, Group, ItemResponse, ListResponse, Page
from app.schemas.resources import BatchIds, Chunk, Entry, Provenance, Reconstruction
from app.security.auth import Access, get_access
from app.services import present

router = APIRouter(prefix="/v1", tags=["Resources"])

ENTRY_EXAMPLE_ID = "e4ac9b6a-f804-4023-a907-8adc88294fb1"
CHUNK_EXAMPLE_ID = "e4ac9b6a-f804-4023-a907-8adc88294fb1:1"


def entry_filters(
    type: list[str] | None = Query(None, description="Stored type (repeatable): faq | tech_note | url | document"),
    kind: list[str] | None = Query(None, description="Derived kind (repeatable): faq | tech_note | url | document | ticket_solution"),
    data_class: list[str] | None = Query(None, description="Narrow to data classes (intersected with grants)"),
    category: list[str] | None = Query(None, description="Exact category (repeatable)"),
    tag: list[str] | None = Query(None, description="Entries having ANY of these tags (repeatable)"),
    domain: str | None = Query(None, description="Source domain, e.g. cips.cardano.org"),
    min_priority: int | None = Query(None, ge=0, le=10),
    max_priority: int | None = Query(None, ge=0, le=10),
    is_active: bool | None = Query(None, description="Active status; omitted = both"),
    created_since: datetime | None = Query(None, description="RFC 3339; compares the ISO text column cast to timestamptz"),
    created_until: datetime | None = Query(None),
    updated_since: datetime | None = Query(None),
    updated_until: datetime | None = Query(None),
    entry_id: list[str] | None = Query(None, description="Restrict to entry ids (repeatable, max 100)"),
    group: Group | None = Query(None, description="BridgeBot search group"),
    title_contains: str | None = Query(None, max_length=300),
    url: str | None = Query(None, max_length=2000),
    canonical_url: str | None = Query(None, max_length=2000),
    import_key: str | None = Query(None, max_length=300),
) -> EntryFilters:
    if entry_id and len(entry_id) > 100:
        raise InvalidRequest("At most 100 entry_id values.")
    try:
        return _filters(type, kind, data_class, category, tag, domain, min_priority, max_priority, is_active, created_since, created_until,
                        updated_since, updated_until, entry_id, group, title_contains, url, canonical_url, import_key)
    except ValidationError as exc:
        raise InvalidRequest("; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())) from None


def _filters(type, kind, data_class, category, tag, domain, min_priority, max_priority, is_active, created_since, created_until,
             updated_since, updated_until, entry_id, group, title_contains, url, canonical_url, import_key) -> EntryFilters:
    return EntryFilters(types=type, kinds=kind, data_classes=data_class, categories=category, tags=tag, domain=domain,
                        min_priority=min_priority, max_priority=max_priority, is_active=is_active, created_since=created_since,
                        created_until=created_until, updated_since=updated_since, updated_until=updated_until, entry_ids=entry_id,
                        group=group, title_contains=title_contains, url=url, canonical_url=canonical_url, import_key=import_key)


FIELDS_Q = Query(None, description="Comma-separated field groups: identifiers,metadata,content,provenance")


async def _list_entries(request, access, f: EntryFilters, fields, sort, order, limit, cursor):
    s = deps.settings()
    deps.check_limit(limit, s.max_list_limit)
    groups = present.parse_fields(fields, default=("identifiers", "metadata", "provenance"))
    sig = f"entries|{sort}|{order}|{f.model_dump_json()}|{access.instance_ids}"
    offset = present_offset(cursor, sig)
    rows = await deps.entries(request).list(access, f, sort, order, limit, offset, "content" in groups, "provenance" in groups)
    more = len(rows) > limit
    data = [present.entry(r, groups) for r in rows[:limit]]
    nxt = deps_cursor(offset + limit, sig) if more and offset + limit <= s.max_offset else None
    return {"data": data, "page": Page(limit=limit, returned=len(data), next_cursor=nxt), "meta": deps.meta(request)}


def present_offset(cursor, sig):
    return decode_cursor(cursor, sig, deps.settings().max_offset)


def deps_cursor(offset, sig):
    return encode_cursor(offset, sig)


SORT_Q = Query("created_at", pattern="^(created_at|updated_at|title|priority|id)$", description="created_at | updated_at | title | priority | id (id is always the final tie-breaker)")
ORDER_Q = Query("desc", pattern="^(asc|desc)$")


@router.get("/entries", operation_id="listEntries", summary="List knowledge entries", response_model=ListResponse[Entry],
            responses=deps.COMMON_ERRORS)
async def list_entries(request: Request, f: EntryFilters = Depends(entry_filters), fields: str | None = FIELDS_Q,
                       sort: str = SORT_Q, order: str = ORDER_Q, limit: int = Query(20, ge=1, description="1..100"),
                       cursor: str | None = Query(None), access: Access = Depends(get_access)):
    """Entries (documents) visible to the API key, with metadata filters, deterministic sorting and cursor pagination.
    Default field groups: identifiers, metadata, provenance (add `content` for full text). Cursor is offset-based (max 10,000)."""
    return await _list_entries(request, access, f, fields, sort, order, limit, cursor)


@router.get("/faqs", operation_id="listFaqs", summary="List FAQ entries", response_model=ListResponse[Entry], responses=deps.COMMON_ERRORS)
async def list_faqs(request: Request, fields: str | None = FIELDS_Q, sort: str = Query("priority", pattern="^(created_at|updated_at|title|priority|id)$"), order: str = ORDER_Q,
                    limit: int = Query(50, ge=1), cursor: str | None = None, is_active: bool | None = None,
                    category: list[str] | None = Query(None), access: Access = Depends(get_access)):
    """Manual FAQ entries (kind = faq), excluding ticket solutions (RES-07)."""
    f = EntryFilters(kinds=["faq"], is_active=is_active, categories=category)
    return await _list_entries(request, access, f, fields, sort, order, limit, cursor)


@router.get("/technical-notes", operation_id="listTechnicalNotes", summary="List technical notes", response_model=ListResponse[Entry],
            responses=deps.COMMON_ERRORS)
async def list_tech_notes(request: Request, fields: str | None = FIELDS_Q, sort: str = Query("title", pattern="^(created_at|updated_at|title|priority|id)$"), order: str = Query("asc", pattern="^(asc|desc)$"),
                          limit: int = Query(50, ge=1), cursor: str | None = None, is_active: bool | None = None,
                          access: Access = Depends(get_access)):
    """Technical notes (type = tech_note, RES-08). Requires the `kb.internal` scope to return rows; otherwise the list is empty."""
    f = EntryFilters(types=["tech_note"], is_active=is_active)
    return await _list_entries(request, access, f, fields, sort, order, limit, cursor)


@router.post("/entries/batch", operation_id="batchGetEntries", summary="Batch get entries", response_model=BatchResponse[Entry],
             responses=deps.COMMON_ERRORS)
async def batch_entries(request: Request, body: BatchIds, access: Access = Depends(get_access)):
    """Up to 100 entries by id (STR-06). Ids that do not exist or are not visible are listed in `missing`; order follows the request."""
    groups = present.parse_fields(body.fields)
    rows = await deps.entries(request).get_many(access, list(dict.fromkeys(body.ids)), "content" in groups, "provenance" in groups)
    by_id = {r["id"]: r for r in rows}
    data = [present.entry(by_id[i], groups) for i in dict.fromkeys(body.ids) if i in by_id]
    return {"data": data, "missing": [i for i in dict.fromkeys(body.ids) if i not in by_id], "meta": deps.meta(request)}


@router.get("/entries/{entry_id}", operation_id="getEntry", summary="Get one entry", response_model=ItemResponse[Entry],
            responses={**deps.COMMON_ERRORS, **deps.NOT_FOUND})
async def get_entry(request: Request, entry_id: str = Path(examples=[ENTRY_EXAMPLE_ID]), fields: str | None = FIELDS_Q,
                    access: Access = Depends(get_access)):
    """One entry with full text, metadata and provenance (RES-01, ANL-08)."""
    groups = present.parse_fields(fields)
    r = await deps.entries(request).get(access, entry_id, "content" in groups, "provenance" in groups)
    if not r:
        raise deps.not_found("Entry", entry_id)
    return {"data": present.entry(r, groups), "meta": deps.meta(request)}


@router.get("/entries/{entry_id}/parts", operation_id="listEntryParts", summary="Ordered parts of an entry", response_model=ListResponse[Chunk],
            responses={**deps.COMMON_ERRORS, **deps.NOT_FOUND})
async def entry_parts(request: Request, entry_id: str = Path(examples=[ENTRY_EXAMPLE_ID]),
                      fields: str | None = Query(None, description="Default: identifiers,metadata,content"), access: Access = Depends(get_access)):
    """All parts (document group) in `part` order (RES-04). Parts inherit provenance from their entry."""
    groups = present.parse_fields(fields, default=("identifiers", "metadata", "content"))
    if not await deps.entries(request).get(access, entry_id, False, False):
        raise deps.not_found("Entry", entry_id)
    rows = await deps.entries(request).parts(access, entry_id, "content" in groups)
    data = [present.chunk(r, groups) for r in rows]
    return {"data": data, "page": Page(limit=len(data), returned=len(data)), "meta": deps.meta(request)}


def merge_parts(parts: list[str]) -> str:
    """Overlap merge (longest suffix/prefix match between consecutive parts), as verified in the handover."""
    out = ""
    for part in parts:
        k = min(len(out), len(part))
        while k > 0 and not out.endswith(part[:k]):
            k -= 1
        out += part[k:]
    return out


@router.get("/entries/{entry_id}/reconstruct", operation_id="reconstructEntry", summary="Reconstruct a document",
            response_model=ItemResponse[Reconstruction], responses={**deps.COMMON_ERRORS, **deps.NOT_FOUND})
async def reconstruct(request: Request, entry_id: str = Path(examples=[ENTRY_EXAMPLE_ID]),
                      include_content: bool = Query(True), access: Access = Depends(get_access)):
    """Full document text plus verification (RES-06): parts contiguous 1..parts, every part a verbatim slice of the stored
    text, fingerprints current, and an independent rebuild from parts. Incomplete groups are reported with `complete=false`."""
    r = await deps.entries(request).reconstruct(access, entry_id)
    if not r:
        raise deps.not_found("Entry", entry_id)
    nums = list(r["part_numbers"] or [])
    expected = r["expected"]
    missing = [n for n in range(1, (expected or 0) + 1) if n not in set(nums)]
    issues = []
    if not nums:
        issues.append("entry has no stored parts")
    if missing:
        issues.append(f"missing parts: {missing[:20]}")
    if r["distinct_parts_values"] and r["distinct_parts_values"] > 1:
        issues.append("parts disagree on the total part count")
    if len(nums) != len(set(nums)):
        issues.append("duplicate part numbers")
    if r["all_slices"] is False:
        issues.append("at least one part is not a verbatim slice of the entry text")
    if r["fingerprint_current"] is False:
        issues.append("part fingerprints do not match the current entry text (entry edited; parts not yet rebuilt)")
    rebuilt = merge_parts(list(r["part_texts"] or [])) if nums else None
    matches = rebuilt == r["content"].strip() if rebuilt is not None else None
    complete = (bool(nums) and not missing and r["all_slices"] is True and r["distinct_parts_values"] == 1
                and len(nums) == len(set(nums)) == expected)
    data = Reconstruction(
        entry_id=r["id"], title=r["title"], complete=complete, parts_expected=expected, parts_present=r["present"], missing_parts=missing,
        all_parts_are_verbatim_slices=bool(r["all_slices"]), fingerprint_current=r["fingerprint_current"], method="stored_entry_text",
        content=r["content"] if include_content else None, content_chars=len(r["content"]),
        reconstructed_from_parts_chars=len(rebuilt) if rebuilt is not None else None, reconstructed_from_parts_matches=matches, issues=issues)
    return {"data": data, "meta": deps.meta(request)}


@router.get("/entries/{entry_id}/provenance", operation_id="getEntryProvenance", summary="Entry provenance", tags=["Provenance"],
            response_model=ItemResponse[Provenance], responses={**deps.COMMON_ERRORS, **deps.NOT_FOUND})
async def entry_provenance(request: Request, entry_id: str = Path(examples=[ENTRY_EXAMPLE_ID]), access: Access = Depends(get_access)):
    """url, canonical url, domain, filename, import key, ingestion/update dates and fingerprint state (ANL-08)."""
    r = await deps.entries(request).get(access, entry_id, False, True)
    if not r:
        raise deps.not_found("Entry", entry_id)
    return {"data": present.provenance(r), "meta": deps.meta(request, entry_id=entry_id, kind=r["kind"], data_class=r["data_class"])}


@router.get("/chunks", operation_id="listChunks", summary="List parts (chunks)", response_model=ListResponse[Chunk], responses=deps.COMMON_ERRORS)
async def list_chunks(request: Request, f: EntryFilters = Depends(entry_filters),
                      fields: str | None = Query(None, description="Default: identifiers,metadata"),
                      sort: str = Query("entry", pattern="^(entry|id|created_at)$"), order: str = Query("asc", pattern="^(asc|desc)$"),
                      limit: int = Query(20, ge=1), cursor: str | None = None, access: Access = Depends(get_access)):
    """Parts filtered by their parent entry's metadata (filters apply to the entry)."""
    s = deps.settings()
    deps.check_limit(limit, s.max_list_limit)
    groups = present.parse_fields(fields, default=("identifiers", "metadata"))
    sig = f"chunks|{sort}|{order}|{f.model_dump_json()}|{access.instance_ids}"
    offset = present_offset(cursor, sig)
    rows = await deps.chunks(request).list(access, f, limit, offset, "content" in groups, sort, order)
    more = len(rows) > limit
    data = [present.chunk(r, groups) for r in rows[:limit]]
    nxt = deps_cursor(offset + limit, sig) if more and offset + limit <= s.max_offset else None
    return {"data": data, "page": Page(limit=limit, returned=len(data), next_cursor=nxt), "meta": deps.meta(request)}


@router.post("/chunks/batch", operation_id="batchGetChunks", summary="Batch get parts", response_model=BatchResponse[Chunk],
             responses=deps.COMMON_ERRORS)
async def batch_chunks(request: Request, body: BatchIds, access: Access = Depends(get_access)):
    """Up to 100 parts by chunk id; missing or invisible ids are listed in `missing`."""
    groups = present.parse_fields(body.fields)
    ids = list(dict.fromkeys(body.ids))
    rows = await deps.chunks(request).get_many(access, ids, "content" in groups)
    by_id = {r["chunk_id"]: r for r in rows}
    return {"data": [present.chunk(by_id[i], groups) for i in ids if i in by_id], "missing": [i for i in ids if i not in by_id],
            "meta": deps.meta(request)}


@router.get("/chunks/{chunk_id}", operation_id="getChunk", summary="Get one part", response_model=ItemResponse[Chunk],
            responses={**deps.COMMON_ERRORS, **deps.NOT_FOUND})
async def get_chunk(request: Request, chunk_id: str = Path(examples=[CHUNK_EXAMPLE_ID]), fields: str | None = FIELDS_Q,
                    include_embedding: bool = Query(False, description="Include the stored 384-d VS-1 vector"),
                    access: Access = Depends(get_access)):
    """One part with entry metadata and inherited provenance (RES-05)."""
    groups = present.parse_fields(fields)
    r = await deps.chunks(request).get(access, chunk_id, "content" in groups, include_embedding)
    if not r:
        raise deps.not_found("Chunk", chunk_id)
    return {"data": present.chunk(r, groups, include_embedding), "meta": deps.meta(request)}


@router.get("/chunks/{chunk_id}/provenance", operation_id="getChunkProvenance", summary="Part provenance", tags=["Provenance"],
            response_model=ItemResponse[Provenance], responses={**deps.COMMON_ERRORS, **deps.NOT_FOUND})
async def chunk_provenance(request: Request, chunk_id: str = Path(examples=[CHUNK_EXAMPLE_ID]), access: Access = Depends(get_access)):
    """Part-level provenance. Everything except the part position and fingerprint is inherited from the parent entry
    (`level = inherited_from_entry`). No character offsets or anchors exist."""
    r = await deps.chunks(request).get(access, chunk_id, False, False, fingerprint_check=True)
    if not r:
        raise deps.not_found("Chunk", chunk_id)
    return {"data": present.provenance(r, inherited=True),
            "meta": deps.meta(request, chunk_id=chunk_id, entry_id=r["source_id"], part=r["part"], parts=r["parts"])}


@router.get("/cips/{number}", operation_id="getCip", summary="Get a CIP by number", tags=["Search"], response_model=ListResponse[Entry],
            responses={**deps.COMMON_ERRORS, **deps.NOT_FOUND})
async def get_cip(request: Request, number: str = Path(description="CIP number: 30, 0030 or CIP-30", examples=["30"]),
                  fields: str | None = FIELDS_Q, access: Access = Depends(get_access)):
    """CIP entries by number, normalised to `CIP-0030`, matched by the stored title convention (`CIP-0030 | ...`) or url suffix.
    Limitation: relies on naming conventions; there is no CIP number column."""
    raw = number.upper().removeprefix("CIP-").removeprefix("CIP")
    if not raw.isdigit():
        raise InvalidRequest("CIP number must be numeric, e.g. 30, 0030 or CIP-30.")
    if len(raw) > 5:
        raise InvalidRequest("CIP number is out of range (at most 5 digits).")
    groups = present.parse_fields(fields)
    rows = await deps.entries(request).cip(access, int(raw))
    if not rows:
        raise deps.not_found("CIP", f"CIP-{int(raw):04d}")
    data = [present.entry(r, groups) for r in rows]
    return {"data": data, "page": Page(limit=len(data), returned=len(data)), "meta": deps.meta(request, cip=f"CIP-{int(raw):04d}")}
