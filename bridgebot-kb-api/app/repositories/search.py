"""Candidate retrieval SQL for every search method (verified queries SRCH-01..13, STR-08).
Access control and metadata filters are applied INSIDE each candidate query, before LIMIT."""
from app.database.pool import Database
from app.repositories.resources import chunk_cols, entry_cols
from app.repositories.sqlbuild import Params, access_sql, filters_sql
from app.schemas.common import EntryFilters
from app.security.auth import Access

FROM_CHUNKS = "FROM knowledge_chunks c JOIN knowledge_sources_index s ON s.id = c.source_id"


class SearchRepository:
    def __init__(self, db: Database):
        self.db = db

    def _where(self, p: Params, access: Access, f: EntryFilters | None, active_only: bool = True) -> str:
        return access_sql(p, access, "c") + (" AND s.is_active = true" if active_only else "") + filters_sql(p, f)

    async def bm25(self, access, f, query_sql: str, query_arg, limit: int, snippet: bool, deterministic: bool, extra: str = ""):
        """query_sql is a pg_search predicate template with {q} for the bound parameter."""
        p = Params()
        where = self._where(p, access, f)
        pred = query_sql.format(q=p.add(query_arg))
        snip = ", paradedb.snippet(c.content) AS snippet" if snippet else ""
        tie = ", c.id" if deterministic else ""
        sql = (f"SELECT {chunk_cols(True)}, paradedb.score(c.id) AS bm25_score{snip} {FROM_CHUNKS} "
               f"WHERE {where} AND {pred}{extra} ORDER BY paradedb.score(c.id) DESC{tie} LIMIT {p.add(limit)}")
        return await self.db.fetch(sql, *p.args)

    async def vector(self, access, f, vector_literal: str, limit: int, deterministic: bool, exclude_entry: str | None = None):
        p = Params()
        where = self._where(p, access, f) + " AND c.embedding IS NOT NULL"
        v = p.add(vector_literal)
        if exclude_entry:
            where += f" AND c.source_id <> {p.add(exclude_entry)}"
        tie = ", c.id" if deterministic else ""
        sql = (f"SELECT {chunk_cols(True)}, 1 - (c.embedding <=> {v}::vector) AS similarity, (c.embedding <=> {v}::vector) AS distance "
               f"{FROM_CHUNKS} WHERE {where} ORDER BY c.embedding <=> {v}::vector{tie} LIMIT {p.add(limit)}")
        return await self.db.fetch(sql, *p.args, hnsw_iterative=True, prefer_hnsw=True)

    async def exact_content(self, access, f, literal: str, case_insensitive: bool, limit: int):
        """SRCH-05: deterministic substring scan (no index)."""
        p = Params()
        where = self._where(p, access, f)
        lit = p.add(literal)
        cond = f"strpos(lower(c.content), lower({lit})) > 0" if case_insensitive else f"strpos(c.content, {lit}) > 0"
        sql = f"SELECT {chunk_cols(True)} {FROM_CHUNKS} WHERE {where} AND {cond} ORDER BY c.source_id, c.part LIMIT {p.add(limit)}"
        return await self.db.fetch(sql, *p.args)

    async def exact_chunk_id(self, access, f, chunk_id: str, limit: int):
        p = Params()
        where = self._where(p, access, f) + f" AND c.id = {p.add(chunk_id)}"
        return await self.db.fetch(f"SELECT {chunk_cols(True)} {FROM_CHUNKS} WHERE {where} LIMIT {p.add(limit)}", *p.args)

    async def exact_entry_field(self, access, f, column: str, value: str, mode: str, limit: int):
        """Entry-level exact field matching (RES-01, RES-02, RES-03)."""
        p = Params()
        v = p.add(value)
        cond = {"equals": f"s.{column} = {v}", "substring": f"strpos(s.{column}, {v}) > 0",
                "substring_ci": f"strpos(lower(s.{column}), lower({v})) > 0"}[mode]
        where = access_sql(p, access) + " AND s.is_active = true" + filters_sql(p, f) + f" AND {cond}"
        sql = f"SELECT {entry_cols(True, False)} FROM knowledge_sources_index s WHERE {where} ORDER BY s.title, s.id LIMIT {p.add(limit)}"
        return await self.db.fetch(sql, *p.args)

    async def similar_to_chunk(self, access, chunk_id: str, limit: int, min_similarity: float | None):
        """SRCH-11 with server-side grants and active filter on the neighbours."""
        p = Params()
        acc = access_sql(p, access, "c")
        anchor = p.add(chunk_id)
        sql = f"""SELECT {chunk_cols(True)}, 1 - (c.embedding <=> a.embedding) AS similarity, (c.embedding <=> a.embedding) AS distance
            FROM knowledge_chunks a JOIN knowledge_sources_index sa ON sa.id = a.source_id
            JOIN LATERAL (SELECT c.*, s.id AS s_id FROM knowledge_chunks c JOIN knowledge_sources_index s ON s.id = c.source_id
                          WHERE {acc} AND s.is_active = true AND c.source_id <> a.source_id AND c.embedding IS NOT NULL
                          ORDER BY c.embedding <=> a.embedding LIMIT {p.add(limit)}) c ON true
            JOIN knowledge_sources_index s ON s.id = c.source_id
            WHERE a.id = {anchor} AND a.embedding IS NOT NULL
            ORDER BY c.embedding <=> a.embedding"""
        rows = await self.db.fetch(sql, *p.args, hnsw_iterative=True, prefer_hnsw=True)
        return [r for r in rows if min_similarity is None or r["similarity"] >= min_similarity]

    async def related_entries(self, access, entry_id: str, limit: int, candidates: int):
        """SRCH-12: entries nearest to the entry's first part (best part similarity per entry)."""
        p = Params()
        acc = access_sql(p, access, "b")
        src = p.add(entry_id)
        sql = f"""WITH a AS (SELECT embedding, source_id FROM knowledge_chunks WHERE source_id = {src} AND part = 1 AND embedding IS NOT NULL)
            SELECT b.source_id, max(1 - (b.embedding <=> a.embedding)) AS best_similarity, min(b.embedding <=> a.embedding) AS best_distance,
                   count(*) AS matching_parts
            FROM a JOIN LATERAL (SELECT b.source_id, b.embedding FROM knowledge_chunks b JOIN knowledge_sources_index s ON s.id = b.source_id
                                 WHERE {acc} AND s.is_active = true AND b.source_id <> a.source_id AND b.embedding IS NOT NULL
                                 ORDER BY b.embedding <=> a.embedding LIMIT {p.add(candidates)}) b ON true
            GROUP BY b.source_id ORDER BY best_similarity DESC, b.source_id LIMIT {p.add(limit)}"""
        return await self.db.fetch(sql, *p.args, hnsw_iterative=True, prefer_hnsw=True)
