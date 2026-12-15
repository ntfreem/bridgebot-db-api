"""RFC 9457 problem+json errors shared by every endpoint."""
import logging

import asyncpg
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.metrics import ERRORS

log = logging.getLogger("kbapi.errors")


class ApiError(Exception):
    status = 500
    type = "internal"
    title = "Internal error"

    def __init__(self, detail: str = "", headers: dict | None = None, extra: dict | None = None):
        super().__init__(detail)
        self.detail = detail or self.title
        self.headers = headers or {}
        self.extra = extra or {}


class InvalidRequest(ApiError):
    status, type, title = 400, "invalid-request", "Invalid request"


class Unauthenticated(ApiError):
    status, type, title = 401, "unauthenticated", "Authentication required"


class Forbidden(ApiError):
    status, type, title = 403, "forbidden", "Insufficient permissions"


class NotFound(ApiError):
    status, type, title = 404, "not-found", "Resource not found"


class LimitExceeded(ApiError):
    status, type, title = 413, "limit-exceeded", "Limit exceeded"


class IncompatibleVector(ApiError):
    status, type, title = 422, "incompatible-vector", "Incompatible vector"


class Unsupported(ApiError):
    status, type, title = 501, "unsupported", "Unsupported operation"


class RateLimited(ApiError):
    status, type, title = 429, "rate-limited", "Rate limit exceeded"


class EmbeddingUnavailable(ApiError):
    status, type, title = 503, "embedding-unavailable", "Embedding model unavailable"


class SearchUnavailable(ApiError):
    status, type, title = 503, "search-unavailable", "Search index unavailable"


class DatabaseUnavailable(ApiError):
    status, type, title = 503, "database-unavailable", "Database unavailable"


class QueryTimeout(ApiError):
    status, type, title = 504, "timeout", "Query timeout"


def problem(request: Request, status: int, type_: str, title: str, detail, headers=None, extra=None):
    ERRORS.labels(type=type_).inc()
    body = {
        "type": f"/errors/{type_}",
        "title": title,
        "status": status,
        "detail": detail,
        "instance": request.url.path,
        "request_id": getattr(request.state, "request_id", None),
    }
    if extra:
        body.update(extra)
    return JSONResponse(body, status_code=status, headers=headers, media_type="application/problem+json")


def map_db_error(exc: Exception) -> ApiError:
    """Translate database exceptions into API errors without leaking SQL or connection details."""
    if isinstance(exc, asyncpg.QueryCanceledError):
        return QueryTimeout("The database query exceeded the configured statement timeout.")
    if isinstance(exc, (TimeoutError,)):
        return QueryTimeout("The database did not respond in time.")
    if isinstance(exc, asyncpg.UndefinedObjectError) or isinstance(exc, asyncpg.UndefinedFunctionError):
        return SearchUnavailable("A required search index or function is unavailable.")
    if isinstance(exc, asyncpg.CharacterNotInRepertoireError):
        return InvalidRequest("Input contains characters that cannot be processed (e.g. NUL).")
    if isinstance(exc, asyncpg.InvalidDatetimeFormatError) or isinstance(exc, asyncpg.DataError):
        return InvalidRequest("A filter value could not be applied to the stored data.")
    if isinstance(exc, (asyncpg.PostgresConnectionError, asyncpg.InterfaceError, OSError, ConnectionError)):
        return DatabaseUnavailable("The knowledge database is not reachable.")
    return DatabaseUnavailable("The knowledge database returned an error.")


def install_handlers(app):
    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError):
        return problem(request, exc.status, exc.type, exc.title, exc.detail, exc.headers, exc.extra)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        errors = [{"loc": list(e.get("loc", [])), "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()]
        return problem(request, 422, "validation-error", "Request validation failed", "One or more parameters are invalid.", extra={"errors": errors})

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        type_ = {404: "not-found", 405: "method-not-allowed", 413: "limit-exceeded"}.get(exc.status_code, "http-error")
        return problem(request, exc.status_code, type_, str(exc.detail), str(exc.detail))

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        if isinstance(exc, (asyncpg.PostgresError, asyncpg.InterfaceError, OSError, TimeoutError)):
            err = map_db_error(exc)
            log.warning("database error", extra={"error_class": type(exc).__name__})
            return problem(request, err.status, err.type, err.title, err.detail)
        log.exception("unhandled error")
        return problem(request, 500, "internal", "Internal error", "An unexpected error occurred.")
