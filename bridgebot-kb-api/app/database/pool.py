"""Shared asyncpg access layer: pooled, read-only, time-bounded, parameterised."""
import logging
import ssl as ssl_lib
from contextlib import asynccontextmanager

import asyncpg

from app.core.config import Settings
from app.core.errors import ApiError, DatabaseUnavailable, map_db_error
from app.core.metrics import DB_UP

log = logging.getLogger("kbapi.db")


def _ssl_arg(settings: Settings):
    mode = settings.db_ssl
    if mode == "disable":
        return False
    if mode == "verify-full":
        ctx = ssl_lib.create_default_context(cafile=settings.db_ssl_root_cert)
        return ctx
    return mode  # 'prefer' | 'require' handled by asyncpg


async def _init_connection(conn: asyncpg.Connection) -> None:
    # Planner warnings from pg_search are noise for API reads.
    try:
        await conn.execute("SET paradedb.planner_warnings = off")
    except asyncpg.PostgresError:
        pass


class Database:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.pool: asyncpg.Pool | None = None

    async def connect(self) -> None:
        s = self.settings
        try:
            self.pool = await asyncpg.create_pool(
                dsn=s.database_url.get_secret_value(),
                min_size=s.db_pool_min,
                max_size=s.db_pool_max,
                timeout=s.db_connect_timeout_s,
                command_timeout=s.db_command_timeout_s,
                max_inactive_connection_lifetime=s.db_pool_max_inactive_s,
                ssl=_ssl_arg(s),
                server_settings={"application_name": "bridgebot-kb-api", "default_transaction_read_only": "on"},
                init=_init_connection,
            )
            DB_UP.set(1)
        except Exception as exc:  # the API still starts; readiness reports the failure and pool creation is retried
            DB_UP.set(0)
            self.pool = None
            log.error("database pool creation failed", extra={"error_class": type(exc).__name__})

    async def close(self) -> None:
        if self.pool is not None:
            await self.pool.close()
            self.pool = None

    async def _ensure_pool(self) -> asyncpg.Pool:
        if self.pool is None:
            await self.connect()
        if self.pool is None:
            raise DatabaseUnavailable("The knowledge database is not reachable.")
        return self.pool

    @asynccontextmanager
    async def read(self, hnsw_iterative: bool = False, prefer_hnsw: bool = False):
        """Yield a connection inside a READ ONLY transaction with a local statement timeout."""
        pool = await self._ensure_pool()
        try:
            async with pool.acquire(timeout=self.settings.db_connect_timeout_s) as conn:
                async with conn.transaction(readonly=True):
                    await conn.execute(f"SET LOCAL statement_timeout = {int(self.settings.statement_timeout_ms)}")
                    if hnsw_iterative:
                        await conn.execute("SET LOCAL hnsw.iterative_scan = relaxed_order")
                    if prefer_hnsw:
                        # Access-control predicates make the planner pick an exact sort; keep BridgeBot's HNSW candidate selection.
                        await conn.execute("SET LOCAL enable_sort = off")
                    yield conn
            DB_UP.set(1)
        except ApiError:
            raise
        except (asyncpg.PostgresError, asyncpg.InterfaceError, OSError, TimeoutError) as exc:
            if isinstance(exc, (asyncpg.PostgresConnectionError, asyncpg.InterfaceError, OSError)):
                DB_UP.set(0)
            log.warning("database error", extra={"error_class": type(exc).__name__})
            raise map_db_error(exc) from None

    async def fetch(self, sql: str, *args, hnsw_iterative: bool = False, prefer_hnsw: bool = False):
        async with self.read(hnsw_iterative, prefer_hnsw) as conn:
            return await conn.fetch(sql, *args)

    async def fetchrow(self, sql: str, *args):
        async with self.read() as conn:
            return await conn.fetchrow(sql, *args)

    async def fetchval(self, sql: str, *args):
        async with self.read() as conn:
            return await conn.fetchval(sql, *args)

    async def check(self) -> dict:
        """Readiness probe: connectivity, extensions and search indexes."""
        out = {"database": False, "extensions": {}, "indexes": {}}
        try:
            async with self.read() as conn:
                out["database"] = (await conn.fetchval("SELECT 1")) == 1
                for r in await conn.fetch("SELECT extname, extversion FROM pg_extension WHERE extname IN ('pg_search','vector')"):
                    out["extensions"][r["extname"]] = r["extversion"]
                for r in await conn.fetch(
                    """SELECT c.relname, i.indisvalid AND i.indisready AS ok FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid
                       WHERE c.relname IN ('knowledge_chunks_bm25_idx','knowledge_chunks_embedding_idx')"""
                ):
                    out["indexes"][r["relname"]] = r["ok"]
                out["workspace_keys"] = bool(await conn.fetchval(
                    "SELECT CASE WHEN to_regclass('public.kb_api_keys') IS NULL THEN false "
                    "ELSE has_table_privilege('public.kb_api_keys', 'SELECT') END"))
        except ApiError as exc:
            out["error"] = exc.type
        return out
