from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.api import deps
from app.core.config import API_NAME, API_VERSION

router = APIRouter(prefix="/v1", tags=["Operational"])


@router.get("/health", operation_id="health", summary="Liveness")
async def health():
    """Process liveness only; no dependency checks and no authentication."""
    return {"status": "ok", "service": API_NAME, "version": API_VERSION}


@router.get("/ready", operation_id="readiness", summary="Readiness", responses={503: {"description": "Not ready"}})
async def ready(request: Request):
    """Ready when the database answers, pg_search and vector are installed, the BM25 and HNSW indexes are valid and the
    embedding model is loaded (or loadable). Reports component status without revealing connection details."""
    db = await request.app.state.db.check()
    emb = request.app.state.embedder
    checks = {
        "database": db["database"],
        "pg_search": "pg_search" in db["extensions"],
        "pgvector": "vector" in db["extensions"],
        "bm25_index": db["indexes"].get("knowledge_chunks_bm25_idx", False),
        "hnsw_index": db["indexes"].get("knowledge_chunks_embedding_idx", False),
        "embedder_loaded": emb.loaded,
    }
    ok = all(v for k, v in checks.items() if k != "embedder_loaded")
    notes = [] if emb.loaded else ["Embedder not loaded: semantic/vector-from-text unavailable; hybrid degrades to BM25."]
    if not db.get("workspace_keys", False):
        notes.append("Workspace keys (kb_api_keys) not readable: only keys from the key file work.")
    body = {"status": "ready" if ok and emb.loaded else ("degraded" if ok else "not_ready"), "checks": checks, "notes": notes}
    return JSONResponse(body, status_code=200 if ok else 503)


@router.get("/version", operation_id="version", summary="Version information")
async def version(request: Request):
    """API, database, extension and embedding model versions."""
    s = deps.settings()
    out = {"service": API_NAME, "api_version": API_VERSION, "openapi": request.app.openapi_version,
           "embedding": {"model": s.embed_model, "runtime": "fastembed 0.9.1", "vector_space": "VS-1", "dimensions": 384}}
    try:
        v = await deps.analytics(request).versions()
        out["database"] = {"postgres": v["postgres"].split(" on ")[0], "pg_search": v["pg_search"], "pgvector": v["pgvector"]}
    except Exception:
        out["database"] = None
    return out
