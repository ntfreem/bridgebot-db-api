import time

from fastapi import Request

from app.core.config import API_VERSION, get_settings
from app.core.errors import LimitExceeded, NotFound
from app.repositories.analytics import AnalyticsRepository
from app.repositories.resources import ChunkRepository, EntryRepository
from app.schemas.common import Problem
from app.services.search import SearchService


def entries(request: Request) -> EntryRepository:
    return request.app.state.entries


def chunks(request: Request) -> ChunkRepository:
    return request.app.state.chunks


def analytics(request: Request) -> AnalyticsRepository:
    return request.app.state.analytics


def search_service(request: Request) -> SearchService:
    return request.app.state.search


def meta(request: Request, **extra) -> dict:
    started = getattr(request.state, "started", None)
    took = round((time.perf_counter() - started) * 1000, 1) if started else None
    return {"request_id": getattr(request.state, "request_id", None), "took_ms": took, "api_version": API_VERSION, **extra}


def check_limit(limit: int, maximum: int, name: str = "limit") -> None:
    if limit > maximum:
        raise LimitExceeded(f"{name} must be <= {maximum}.")


def not_found(kind: str, ident: str):
    return NotFound(f"{kind} '{ident}' was not found or is not visible to this API key.")


def settings():
    return get_settings()


def _p(desc: str) -> dict:
    return {"model": Problem, "description": desc, "content": {"application/problem+json": {}}}


AUTH_ERRORS = {401: _p("Missing, invalid, disabled or expired API key"), 403: _p("Scope or workspace not granted"),
               429: _p("Rate limit exceeded (Retry-After header)")}
COMMON_ERRORS = {**AUTH_ERRORS, 400: _p("Invalid filter, sort or cursor"), 413: _p("Limit, body size or batch size exceeded"),
                 422: _p("Request validation failed"), 503: _p("Database or search index unavailable"), 504: _p("Database statement timeout")}
NOT_FOUND = {404: _p("Not found, or not visible to this API key (restricted records are reported as not found)")}
SEARCH_ERRORS = {**COMMON_ERRORS, 503: _p("Database, search index or embedding model unavailable")}
VECTOR_ERRORS = {**SEARCH_ERRORS, 422: _p("Validation failed or incompatible vector (wrong dimensions, vector space, non-finite or zero)")}
