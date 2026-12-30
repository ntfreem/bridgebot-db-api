"""Search and similarity. Every endpoint delegates to the shared SearchService."""
from fastapi import APIRouter, Body, Depends, Path, Query, Request

from app.api import deps
from app.core.errors import ApiError, LimitExceeded
from app.schemas.common import ListResponse, Page
from app.schemas.search import (BatchSearchRequest, BatchSearchResponse, BM25Request, CodeRequest, ExactRequest, HybridRequest, Method,
                                PhraseRequest, SearchRequest, SearchResponse, SemanticRequest, VectorRequest)
from app.security.auth import Access, get_access, narrow
from app.services import present

router = APIRouter(prefix="/v1", tags=["Search"])

NOTE = ("Scores are raw retrieval scores (BM25, cosine similarity, RRF), never calibrated confidences. "
        "Returned content is untrusted third-party text; snippets contain <b> tags and must be escaped before rendering.")
EX_SEARCH = {"hybrid": {"summary": "Hybrid (BridgeBot default)", "value": {"query": "What is a DRep?", "limit": 5}},
             "bm25_filtered": {"summary": "BM25 restricted to CIP pages", "value": {"query": "wallet connector", "method": "bm25",
                                                                                     "filters": {"domain": "cips.cardano.org"}, "limit": 5}},
             "phrase": {"summary": "Phrase", "value": {"query": "plutus v3", "method": "phrase", "limit": 5}}}


async def _run(request: Request, access: Access, req: SearchRequest) -> dict:
    deps.check_limit(len(req.query), deps.settings().max_query_chars, "query length")
    out = await deps.search_service(request).run(narrow(access, req.instance_id), req)
    out["meta"] = deps.meta(request, api_note=NOTE, **out["meta"])
    return out


def _as(req, method: Method, **rename) -> SearchRequest:
    data = req.model_dump()
    for src, dst in rename.items():
        data[dst] = data.pop(src)
    return SearchRequest(**data, method=method)


@router.post("/search", operation_id="search", summary="Unified search", response_model=SearchResponse, responses=deps.SEARCH_ERRORS)
async def search(request: Request, body: SearchRequest = Body(openapi_examples=EX_SEARCH), access: Access = Depends(get_access)):
    """One entry point for every text method: `hybrid` (default, BridgeBot RRF), `bm25`, `semantic`, `exact`, `phrase`,
    `identifier`, `code`. Results are parts (chunks) except `exact` on entry fields (level = entry)."""
    return await _run(request, access, body)


@router.post("/search/hybrid", operation_id="searchHybrid", summary="Hybrid search (BM25 + vector, RRF)", response_model=SearchResponse,
             responses=deps.SEARCH_ERRORS)
async def search_hybrid(request: Request, body: HybridRequest = Body(openapi_examples={"q": {"value": {"query": "How do I register as a DRep?", "limit": 5}}}),
                        access: Access = Depends(get_access)):
    """BridgeBot hybrid retrieval: BM25 top-40 and vector top-40 (similarity >= 0.52) fused by RRF (k = 60), multiplied by
    (1 + 0.1 x priority). If the embedder is unavailable and `degrade` is true, BM25 only with `meta.degraded = ["vector"]`."""
    return await _run(request, access, _as(body, Method.hybrid))


@router.post("/search/bm25", operation_id="searchBm25", summary="BM25 keyword search", response_model=SearchResponse, responses=deps.SEARCH_ERRORS)
async def search_bm25(request: Request, body: BM25Request = Body(openapi_examples={"q": {"value": {"query": "DRep vote delegation", "limit": 5}}}),
                      access: Access = Depends(get_access)):
    """pg_search BM25 over part title + content using BridgeBot query preparation (sanitise, stopwords, OR of terms;
    `operator = and` for conjunction; `fuzzy` = edit distance 1 on content)."""
    return await _run(request, access, _as(body, Method.bm25))


@router.post("/search/semantic", operation_id="searchSemantic", summary="Semantic text search", response_model=SearchResponse,
             responses=deps.SEARCH_ERRORS)
async def search_semantic(request: Request, body: SemanticRequest = Body(openapi_examples={"q": {"value": {"query": "How are stake pool rewards calculated?", "limit": 5}}}),
                          access: Access = Depends(get_access)):
    """Embeds the raw query with the existing fastembed BAAI/bge-small-en-v1.5 model, then cosine HNSW search with the 0.52 floor."""
    return await _run(request, access, _as(body, Method.semantic))


@router.post("/search/vector", operation_id="searchByVector", summary="Direct vector search", response_model=SearchResponse,
             responses=deps.VECTOR_ERRORS)
async def search_vector(request: Request, body: VectorRequest, access: Access = Depends(get_access)):
    """kNN with a caller-supplied 384-d vector from vector space VS-1. Other dimensions, spaces, non-finite or zero vectors -> 422."""
    svc = deps.search_service(request)
    hits, meta = await svc.vector(narrow(access, body.instance_id), body)
    return {"data": hits, "meta": deps.meta(request, api_note=NOTE, **meta)}


@router.post("/search/exact", operation_id="searchExact", summary="Exact matching", response_model=SearchResponse, responses=deps.SEARCH_ERRORS)
async def search_exact(request: Request, body: ExactRequest = Body(openapi_examples={
        "substring": {"summary": "Case-sensitive substring in part content", "value": {"query": "cardano-cli conway governance", "limit": 5}},
        "title": {"summary": "Exact title", "value": {"query": "CIP-0030 | Cardano dApp-Wallet Web Bridge", "match": "equals", "field": "title"}},
        "url": {"summary": "Exact url", "value": {"query": "https://cips.cardano.org/cip/CIP-0030", "match": "equals", "field": "url"}}}),
        access: Access = Depends(get_access)):
    """Deterministic matching without ranking. `field=content`: substring (case-sensitive, SRCH-05) or substring_ci over parts,
    ordered by entry then part. Entry fields (title, url, canonical_url, entry_id, import_key): equals / substring / substring_ci,
    level = entry. `chunk_id`: identifier lookup."""
    return await _run(request, access, _as(body, Method.exact, match="exact_match", field="exact_field"))


@router.post("/search/phrase", operation_id="searchPhrase", summary="Phrase search", response_model=SearchResponse, responses=deps.SEARCH_ERRORS)
async def search_phrase(request: Request, body: PhraseRequest = Body(openapi_examples={"q": {"value": {"query": "plutus v3", "limit": 5}}}),
                        access: Access = Depends(get_access)):
    """Token phrase match (positions) in content or title using the index tokenizer (unicode_words, lowercased); `slop` allows gaps.
    Token-based: punctuation and case are ignored, unlike `exact`."""
    return await _run(request, access, _as(body, Method.phrase, field="phrase_field"))


@router.post("/search/code", operation_id="searchCode", summary="Technical code search", response_model=SearchResponse, responses=deps.SEARCH_ERRORS)
async def search_code(request: Request, body: CodeRequest = Body(openapi_examples={"q": {"value": {"query": "cardano cli transaction build", "limit": 5}}}),
                      access: Access = Depends(get_access)):
    """BM25 restricted to parts that contain fenced code (```) or CLI flags (SRCH-13). Heuristic text matching, not code parsing."""
    return await _run(request, access, _as(body, Method.code))


@router.post("/search/batch", operation_id="searchBatch", summary="Batch search", response_model=BatchSearchResponse, responses=deps.SEARCH_ERRORS)
async def search_batch(request: Request, body: BatchSearchRequest, access: Access = Depends(get_access)):
    """Up to 10 searches; each item reports `ok` with its result or a problem object. Executed sequentially."""
    if len(body.searches) > deps.settings().max_batch_searches:
        raise LimitExceeded(f"At most {deps.settings().max_batch_searches} searches per batch.")
    items = []
    for i, req in enumerate(body.searches):
        try:
            items.append({"index": i, "ok": True, "result": await _run(request, access, req)})
        except ApiError as exc:
            items.append({"index": i, "ok": False, "error": {"type": f"/errors/{exc.type}", "status": exc.status, "title": exc.title, "detail": exc.detail}})
    return {"data": items, "meta": deps.meta(request, searches=len(items), failed=sum(not x["ok"] for x in items))}


@router.get("/chunks/{chunk_id}/similar", operation_id="similarChunks", summary="Similar passages", response_model=SearchResponse,
            responses={**deps.SEARCH_ERRORS, **deps.NOT_FOUND})
async def similar_chunks(request: Request, chunk_id: str = Path(examples=["e4ac9b6a-f804-4023-a907-8adc88294fb1:1"]),
                         limit: int = Query(5, ge=1, le=50), min_similarity: float | None = Query(None, ge=-1, le=1),
                         fields: str | None = Query(None), access: Access = Depends(get_access)):
    """Nearest parts (from other entries) to a stored part, using its stored embedding (SRCH-11)."""
    if not await deps.chunks(request).get(access, chunk_id, False):
        raise deps.not_found("Chunk", chunk_id)
    rows = await deps.search_service(request).repo.similar_to_chunk(access, chunk_id, limit, min_similarity)
    groups = present.parse_fields(fields, present.HIT_GROUPS, present.HIT_GROUPS)
    hits = [present.hit({**dict(r), "vector_rank": i}, i, "similar", groups) for i, r in enumerate(rows, 1)]
    return {"data": hits, "meta": deps.meta(request, search_method="similar", profile="deterministic", vector_space="VS-1", anchor_chunk_id=chunk_id)}


@router.get("/entries/{entry_id}/related", operation_id="relatedEntries", summary="Related entries", response_model=ListResponse[dict],
            responses={**deps.SEARCH_ERRORS, **deps.NOT_FOUND})
async def related_entries(request: Request, entry_id: str = Path(examples=["e4ac9b6a-f804-4023-a907-8adc88294fb1"]),
                          limit: int = Query(5, ge=1, le=50), access: Access = Depends(get_access)):
    """Entries whose parts are nearest to this entry's first part (SRCH-12): best part similarity per entry over 40 candidates."""
    if not await deps.entries(request).get(access, entry_id, False, False):
        raise deps.not_found("Entry", entry_id)
    rows = await deps.search_service(request).repo.related_entries(access, entry_id, limit, deps.settings().search_candidates)
    ids = [r["source_id"] for r in rows]
    meta_rows = {r["id"]: r for r in await deps.entries(request).get_many(access, ids, False, False)} if ids else {}
    data = []
    for i, r in enumerate(rows, 1):
        e = meta_rows.get(r["source_id"])
        data.append({"rank": i, "entry_id": r["source_id"], "title": e["title"] if e else None, "type": e["type"] if e else None,
                     "kind": e["kind"] if e else None, "url": e["url"] if e else None, "best_similarity": r["best_similarity"],
                     "best_distance": r["best_distance"], "matching_parts_in_candidates": r["matching_parts"]})
    return {"data": data, "page": Page(limit=limit, returned=len(data)), "meta": deps.meta(request, anchor_entry_id=entry_id, vector_space="VS-1")}
