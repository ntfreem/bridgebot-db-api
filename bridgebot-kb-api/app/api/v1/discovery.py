"""Discovery, statistics, quality, freshness, export and provenance by source."""
import csv
import io
import json
from pathlib import Path as FsPath

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.responses import Response

from app.api import deps
from app.api.v1.resources import entry_filters
from app.core.errors import InvalidRequest
from app.schemas.common import EntryFilters
from app.security.access import SCOPE_CLASSES
from app.security.auth import Access, Principal, get_access, require
from app.services import catalog, present
from app.services.embedding import VECTOR_SPACE

router = APIRouter(prefix="/v1")
REGISTRY_PATH = FsPath(__file__).resolve().parents[2] / "data" / "API_CAPABILITY_REGISTRY.json"


def _rows(rows):
    return [dict(r) for r in rows]


@router.get("/capabilities", operation_id="getCapabilities", summary="Knowledge capability catalogue", tags=["Discovery"],
            responses=deps.AUTH_ERRORS)
async def capabilities(request: Request, status: str | None = Query(None, description="Filter by api_status"),
                       principal: Principal = Depends(require("kb.read"))):
    """Every capability from the handover registry (66) with database availability, API endpoints, response fields,
    implementation and verification status and limitations. Also lists limits, scopes and search methods."""
    reg = json.loads(REGISTRY_PATH.read_text())
    caps = [c for c in reg["capabilities"] if status is None or c["api_status"] == status]
    return {"data": caps, "summary": reg["summary"], "search_methods": [m["method"] for m in catalog.SEARCH_METHODS],
            "limits": catalog.search_defaults(deps.settings()), "your_scopes": sorted(principal.scopes),
            "your_data_classes": principal.data_classes, "meta": deps.meta(request, registry_generated_at=reg.get("generated_at"))}


@router.get("/search-methods", operation_id="listSearchMethods", summary="Search method discovery", tags=["Discovery"], responses=deps.AUTH_ERRORS)
async def search_methods(request: Request, _: Principal = Depends(require("kb.read"))):
    """Supported retrieval methods, their indexes, scores, defaults and unsupported methods."""
    return {"data": catalog.SEARCH_METHODS, "unsupported": catalog.UNSUPPORTED_METHODS, "defaults": catalog.search_defaults(deps.settings()),
            "score_semantics": {"bm25": "Tantivy BM25, >= 0, unbounded, not comparable across queries",
                                "similarity": "cosine similarity 1 - distance in VS-1 (observed 0.40-0.95)",
                                "rrf": "sum of 1/(60+rank), <= 2/61", "hybrid": "rrf x (1 + 0.1 x priority), <= ~0.0393",
                                "rank": "1-based position", "confidence": "not provided: no score is a calibrated probability"},
            "meta": deps.meta(request)}


@router.get("/vector-spaces", operation_id="listVectorSpaces", summary="Vector space discovery", tags=["Discovery"], responses=deps.COMMON_ERRORS)
async def vector_spaces(request: Request, access: Access = Depends(get_access)):
    """VS-1 description plus the stored vector counts, model names and dimensions measured from the database."""
    rows = _rows(await deps.analytics(request).vector_space(access))
    emb = request.app.state.embedder
    return {"data": [{**VECTOR_SPACE, "stored": rows, "query_embedder_loaded": emb.loaded,
                      "accepts_external_vectors": "only 384-d vectors declared vector_space='VS-1'"}], "meta": deps.meta(request)}


@router.get("/categories", operation_id="listCategories", summary="Categories with counts", tags=["Discovery"], responses=deps.COMMON_ERRORS)
async def categories(request: Request, access: Access = Depends(get_access)):
    """Free-text categories (RES-09). `null` = uncategorised (stored as '')."""
    return {"data": _rows(await deps.analytics(request).categories(access)), "meta": deps.meta(request)}


@router.get("/tags", operation_id="listTags", summary="Tags with counts", tags=["Discovery"], responses=deps.COMMON_ERRORS)
async def tags(request: Request, limit: int = Query(100, ge=1, le=1000), access: Access = Depends(get_access)):
    """Tags with entry counts (RES-10). Tags of entries not visible to the key are not counted or listed."""
    return {"data": _rows(await deps.analytics(request).tags(access, limit)), "meta": deps.meta(request)}


@router.get("/sources", operation_id="listSources", summary="Source domains with counts", tags=["Discovery"], responses=deps.COMMON_ERRORS)
async def sources(request: Request, access: Access = Depends(get_access)):
    """Source domains (host of the stored url) by type/kind with counts and ingestion dates (RES-11).
    There is no separate source table: a source is the url domain of entries."""
    return {"data": _rows(await deps.analytics(request).sources(access)), "meta": deps.meta(request)}


@router.get("/sources/{source_id}", operation_id="getSource", summary="One source domain", tags=["Provenance"],
            responses={**deps.COMMON_ERRORS, **deps.NOT_FOUND})
async def source(request: Request, source_id: str = Path(description="Source domain, e.g. cips.cardano.org", examples=["cips.cardano.org"]),
                 limit: int = Query(50, ge=1, le=100), access: Access = Depends(get_access)):
    """Provenance summary of a source domain: kinds, counts, ingestion/update range and its entries."""
    repo = deps.analytics(request)
    summary = _rows(await repo.sources(access, domain=source_id))
    if not summary:
        raise deps.not_found("Source", source_id)
    groups = {"identifiers", "metadata", "provenance"}
    entries = [present.entry(r, groups) for r in await repo.source_entries(access, source_id, limit)]
    return {"data": {"domain": source_id.lower(), "by_kind": summary, "entries": entries}, "meta": deps.meta(request)}


@router.get("/schema", operation_id="getLogicalSchema", summary="Logical schema", tags=["Discovery"], responses=deps.AUTH_ERRORS)
async def schema(request: Request, _: Principal = Depends(require("kb.read"))):
    """Logical (not physical) schema of entries and parts, their relationships, and data that does not exist."""
    return {"data": catalog.LOGICAL_SCHEMA, "data_classes": {k: list(v) for k, v in SCOPE_CLASSES.items()}, "meta": deps.meta(request)}


@router.get("/stats", operation_id="getStats", summary="Knowledge statistics", tags=["Statistics"], responses=deps.COMMON_ERRORS)
async def stats(request: Request, f: EntryFilters = Depends(entry_filters), access: Access = Depends(get_access)):
    """Totals and counts by kind / data class (ANL-01). Only records visible to the key are counted."""
    totals, by_kind = await deps.analytics(request).stats(access, f)
    return {"data": {"totals": dict(totals), "by_kind": _rows(by_kind)}, "meta": deps.meta(request)}


@router.get("/coverage", operation_id="getCoverage", summary="Knowledge coverage", tags=["Statistics"], responses=deps.COMMON_ERRORS)
async def coverage(request: Request, f: EntryFilters = Depends(entry_filters), access: Access = Depends(get_access)):
    """Entries, parts and embedded parts by category (ANL-02) and metadata field coverage."""
    by_category, fields = await deps.analytics(request).coverage(access, f)
    return {"data": {"by_category": _rows(by_category), "field_coverage": dict(fields)}, "meta": deps.meta(request)}


@router.get("/quality", operation_id="getQuality", summary="Measurable knowledge quality", tags=["Statistics"], responses=deps.COMMON_ERRORS)
async def quality(request: Request, near_duplicate_limit: int = Query(20, ge=1, le=100), access: Access = Depends(get_access)):
    """Missing embeddings (ANL-03), incomplete part groups (ANL-04), stale fingerprints (ANL-05), exact duplicates (ANL-06/07)
    and near-duplicates by first-part similarity > 0.97 (ANL-10). No relevance-quality measurement exists (KB-064)."""
    q = await deps.analytics(request).quality(access, near_duplicate_limit)
    return {"data": {"embeddings": dict(q["embeddings"]), "incomplete_groups": _rows(q["incomplete"]), "stale_entries": q["stale_entries"],
                     "entries_without_parts": q["entries_without_parts"], "duplicates": _rows(q["duplicates"]),
                     "duplicate_canonical_urls": _rows(q["duplicate_canonical_urls"]), "near_duplicates": _rows(q["near_duplicates"]),
                     "not_measured": ["retrieval relevance (no validated judgments)", "source authority"]}, "meta": deps.meta(request)}


@router.get("/freshness", operation_id="getFreshness", summary="Knowledge freshness", tags=["Provenance"], responses=deps.COMMON_ERRORS)
async def freshness(request: Request, by: str = Query("type", pattern="^(type|kind|category|domain)$"), access: Access = Depends(get_access)):
    """Ingestion (created_at) and update (updated_at) ranges per group (ANL-09). Publication and verification dates do not exist."""
    return {"data": _rows(await deps.analytics(request).freshness(access, by)),
            "unavailable": ["publication_date", "verification_date"], "meta": deps.meta(request, grouped_by=by)}


def _v1_rows(e) -> list[dict]:
    """BridgeBot version-1 export rows: 8,000-char exact slices labelled '(part i/n)'."""
    text = e["content"] or ""
    slices = [text[i:i + 8000] for i in range(0, len(text), 8000)] or [""]
    n = len(slices)
    out = []
    for i, part in enumerate(slices, 1):
        row = {"id": f"{e['id']}:{i}" if n > 1 else e["id"], "type": e["type"], "title": f"{e['title']} (part {i}/{n})" if n > 1 else e["title"],
               "content": part, "url": e["url"], "priority": e["priority"], "group_id": e["import_key"] or e["id"], "total_parts": n,
               "is_active": e["is_active"], "created_at": e["created_at"], "category": e["category"]}
        if e["tags"]:
            row["tags"] = list(e["tags"])
        if e["filename"]:
            row["filename"] = e["filename"]
        out.append(row)
    return out


@router.get("/export", operation_id="exportEntries", summary="Controlled export", tags=["Statistics"],
            responses={**deps.COMMON_ERRORS, 200: {"content": {"application/json": {}, "application/x-ndjson": {}, "text/csv": {}}}})
async def export(request: Request, f: EntryFilters = Depends(entry_filters),
                 format: str = Query("jsonl", pattern="^(jsonl|csv|bridgebot_v1)$"), limit: int = Query(100, ge=1),
                 cursor: str | None = Query(None, description="Opaque keyset cursor from the X-Next-Cursor header"),
                 access: Access = Depends(get_access), _: Principal = Depends(require("kb.export"))):
    """Scope-filtered, keyset-paginated export (requires `kb.export`; restricted classes additionally need their scopes).
    Formats: jsonl (entries with provenance), csv (metadata, no content), bridgebot_v1 (JSON array, version-1 file rows).
    Next page: `X-Next-Cursor` response header."""
    deps.check_limit(limit, deps.settings().max_export_entries)
    after = None
    if cursor:
        try:
            after = tuple(json.loads(present_b64(cursor)))
        except Exception:
            raise InvalidRequest("Malformed cursor.") from None
        if len(after) != 2 or not all(isinstance(x, str) for x in after):
            raise InvalidRequest("Malformed cursor.")
    rows = await deps.analytics(request).export_page(access, f, after, limit)
    more = len(rows) > limit
    rows = rows[:limit]
    headers = {"X-Request-Id": request.state.request_id, "X-Returned": str(len(rows))}
    if more:
        last = rows[-1]
        headers["X-Next-Cursor"] = to_b64(json.dumps([last["created_at"] or "", last["id"]]))
    groups = {"identifiers", "metadata", "content", "provenance"}
    if format == "jsonl":
        body = "\n".join(present.entry(r, groups).model_dump_json() for r in rows) + ("\n" if rows else "")
        return Response(body, media_type="application/x-ndjson", headers=headers)
    if format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["entry_id", "instance_id", "type", "kind", "data_class", "title", "category", "tags", "priority", "is_active", "url",
                    "canonical_url", "domain", "created_at", "updated_at", "import_key", "parts", "content_chars"])
        for r in rows:
            w.writerow([r["id"], r["instance_id"], r["type"], r["kind"], r["data_class"], r["title"], r["category"], "|".join(r["tags"] or []),
                        r["priority"], r["is_active"], r["url"], r["canonical_url"], r["domain"], r["created_at"], r["updated_at"], r["import_key"],
                        r["parts"], r["content_chars"]])
        return Response(buf.getvalue(), media_type="text/csv", headers=headers)
    body = json.dumps([row for r in rows for row in _v1_rows(r)], ensure_ascii=False)
    return Response(body, media_type="application/json", headers=headers)


def to_b64(s: str) -> str:
    import base64
    return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")


def present_b64(s: str) -> str:
    import base64
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4)).decode()
