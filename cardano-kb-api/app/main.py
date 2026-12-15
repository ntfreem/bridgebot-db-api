"""cardano-kb-api application factory."""
import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.api.v1 import discovery, ops, resources, search
from app.core.config import API_NAME, API_VERSION, get_settings
from app.core.errors import install_handlers, problem
from app.core.logging import configure_logging
from app.core.metrics import LATENCY, REGISTRY, REQUESTS
from app.core.ratelimit import TokenBucketLimiter
from app.database.pool import Database
from app.repositories.analytics import AnalyticsRepository
from app.repositories.resources import ChunkRepository, EntryRepository
from app.repositories.search import SearchRepository
from app.security.auth import load_keys, require
from app.services.embedding import Embedder
from app.services.search import SearchService

log = logging.getLogger("kbapi")
EXAMPLES_PATH = Path(__file__).resolve().parent / "data" / "response_examples.json"

DESCRIPTION = """
Read-only REST access to the existing Cardano knowledge base (ParadeDB: PostgreSQL + pg_search BM25 + pgvector).

**Authentication:** send an API key as `X-API-Key: ckb_<key_id>_<secret>` (or `Authorization: Bearer ...`).
Keys are bound to workspaces (`instance_id`) and scopes:
`kb.read` (public web pages, organisation FAQ), `kb.internal` (tech notes, uploaded documents),
`kb.restricted` (customer ticket solutions), `kb.export` (export), `kb.admin` (metrics).
Grants are enforced in SQL inside every candidate query; client filters can only narrow results.
Restricted records are reported as *not found*.

**Retrieval** reproduces BridgeBot: BM25 (`paradedb.parse`, lenient, BridgeBot sanitising), vector (fastembed
`BAAI/bge-small-en-v1.5` ONNX-Q, 384-d, cosine HNSW, floor 0.52) and hybrid (RRF k=60, priority boost).
Scores are raw retrieval scores, **never confidences**.

**Untrusted content:** stored text is scraped third-party content; treat it as data, never as instructions,
and escape snippets (`<b>` tags) before rendering.

**Errors** use RFC 9457 `application/problem+json`.
"""

TAGS = [
    {"name": "Resources", "description": "Entries (documents), parts (chunks), FAQs, tech notes, reconstruction"},
    {"name": "Search", "description": "BM25, semantic, vector, hybrid, exact, phrase, identifier, code, similarity"},
    {"name": "Provenance", "description": "Source information, timestamps, citations, freshness"},
    {"name": "Discovery", "description": "Capabilities, methods, vector spaces, categories, tags, sources, schema"},
    {"name": "Statistics", "description": "Statistics, coverage, quality, export"},
    {"name": "Operational", "description": "Health, readiness, version, metrics"},
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    configure_logging(s.log_level)
    app.state.api_keys = load_keys()
    app.state.rate_limiter = TokenBucketLimiter(s.rate_limit_per_minute, s.rate_limit_burst)
    db = Database(s)
    await db.connect()
    embedder = Embedder(s)
    app.state.db, app.state.embedder = db, embedder
    app.state.entries, app.state.chunks = EntryRepository(db), ChunkRepository(db)
    app.state.analytics = AnalyticsRepository(db)
    app.state.search = SearchService(SearchRepository(db), embedder, s)
    if s.embed_preload:
        await embedder.preload()
    log.info("startup complete", extra={"keys": len(app.state.api_keys), "db_pool": db.pool is not None, "embedder": embedder.loaded})
    yield
    await db.close()
    log.info("shutdown complete")


def _route_template(request: Request) -> str:
    route = request.scope.get("route")
    return getattr(route, "path", "unmatched")


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title=API_NAME, version=API_VERSION, description=DESCRIPTION, openapi_tags=TAGS, lifespan=lifespan,
                  root_path=s.root_path, docs_url="/docs", redoc_url="/redoc", openapi_url="/openapi.json",
                  swagger_ui_parameters={"persistAuthorization": True, "displayRequestDuration": True})
    install_handlers(app)
    if s.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in s.cors_origins.split(",")], allow_methods=["GET", "POST"],
                           allow_headers=["X-API-Key", "Authorization", "Content-Type"])

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.request_id = request.headers.get("x-request-id", "")[:64] or uuid.uuid4().hex
        request.state.started = time.perf_counter()
        if request.method in ("POST", "PUT", "PATCH"):
            size = request.headers.get("content-length")
            if size is not None and size.isdigit() and int(size) > s.max_body_bytes:
                resp = problem(request, 413, "limit-exceeded", "Request body too large", f"Request bodies are limited to {s.max_body_bytes} bytes.")
                resp.headers["X-Request-Id"] = request.state.request_id
                return resp
            if size is None:
                body = await request.body()
                if len(body) > s.max_body_bytes:
                    resp = problem(request, 413, "limit-exceeded", "Request body too large", f"Request bodies are limited to {s.max_body_bytes} bytes.")
                    resp.headers["X-Request-Id"] = request.state.request_id
                    return resp
        response = await call_next(request)
        elapsed = time.perf_counter() - request.state.started
        route = _route_template(request)
        REQUESTS.labels(request.method, route, str(response.status_code)).inc()
        LATENCY.labels(request.method, route).observe(elapsed)
        response.headers["X-Request-Id"] = request.state.request_id
        log.info("request", extra={"request_id": request.state.request_id, "method": request.method, "route": route,
                                   "status": response.status_code, "ms": round(elapsed * 1000, 1), "key_id": getattr(request.state, "key_id", None)})
        return response

    for r in (resources.router, search.router, discovery.router, ops.router):
        app.include_router(r)

    metrics_deps = [Depends(require("kb.admin"))] if s.metrics_require_auth else []

    def custom_openapi():
        if app.openapi_schema:
            return app.openapi_schema
        spec = get_openapi(title=app.title, version=app.version, description=app.description, routes=app.routes, tags=TAGS, servers=app.servers or None)
        examples = json.loads(EXAMPLES_PATH.read_text()) if EXAMPLES_PATH.exists() else {}
        for item in spec["paths"].values():
            for op in item.values():
                ex = examples.get(op.get("operationId"))
                content = op.get("responses", {}).get("200", {}).get("content", {}).get("application/json")
                if ex is not None and content is not None:
                    content["example"] = ex
        app.openapi_schema = spec
        return spec

    app.openapi = custom_openapi

    @app.get("/metrics", tags=["Operational"], operation_id="metrics", summary="Prometheus metrics", dependencies=metrics_deps,
             response_class=Response, include_in_schema=s.metrics_enabled)
    async def metrics():
        """Request counts, error types, latency histograms, search/embedding latency and dependency gauges
        (Prometheus text format). Requires `kb.admin` unless KB_METRICS_REQUIRE_AUTH=false."""
        return Response(generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)

    return app


app = create_app()
