"""Entry (knowledge_sources_index) and part (knowledge_chunks) queries. Read-only, parameterised."""
from __future__ import annotations

from app.database.pool import Database
from app.repositories.sqlbuild import DOMAIN_SQL, FINGERPRINT_SQL, Params, access_sql, filters_sql, order_sql
from app.schemas.common import EntryFilters
from app.security.access import DATA_CLASS_SQL, KIND_SQL
from app.security.auth import Access

ENTRY_BASE = f"""s.id, s.instance_id, s.type, s.title, s.tags, s.priority, s.is_active, s.url, s.canonical_url, s.filename,
    s.created_at, s.updated_at, s.category, s.import_key, {KIND_SQL} AS kind, {DATA_CLASS_SQL} AS data_class,
    {DOMAIN_SQL} AS domain, length(s.content) AS content_chars,
    (SELECT max(c2.parts) FROM knowledge_chunks c2 WHERE c2.source_id = s.id) AS parts"""
ENTRY_PROV = f""", (SELECT max(c3.source_fingerprint) FROM knowledge_chunks c3 WHERE c3.source_id = s.id) AS content_fingerprint,
    (SELECT bool_and(c4.source_fingerprint = {FINGERPRINT_SQL}) FROM knowledge_chunks c4 WHERE c4.source_id = s.id) AS fingerprint_current"""

CHUNK_BASE = f"""c.id AS chunk_id, c.source_id, c.instance_id, c.part, c.parts, c.title, length(c.content) AS content_chars,
    c.embed_model, c.embedding IS NOT NULL AS has_embedding, c.source_fingerprint,
    s.type, s.tags, s.priority, s.is_active, s.url, s.canonical_url, s.filename, s.created_at, s.updated_at, s.category,
    s.import_key, {KIND_SQL} AS kind, {DATA_CLASS_SQL} AS data_class, {DOMAIN_SQL} AS domain"""


def entry_cols(content: bool, provenance: bool) -> str:
    return ENTRY_BASE + (", s.content" if content else "") + (ENTRY_PROV if provenance else "")


def chunk_cols(content: bool, embedding: bool = False, fingerprint_check: bool = False) -> str:
    cols = CHUNK_BASE + (", c.content" if content else "") + (", c.embedding::text AS embedding" if embedding else "")
    if fingerprint_check:
        cols += f", c.source_fingerprint = {FINGERPRINT_SQL} AS fingerprint_current"
    return cols


class EntryRepository:
    def __init__(self, db: Database):
        self.db = db

    async def list(self, access: Access, f: EntryFilters | None, sort: str, order: str, limit: int, offset: int,
                   content: bool, provenance: bool):
        p = Params()
        where = access_sql(p, access) + filters_sql(p, f)
        sql = (f"SELECT {entry_cols(content, provenance)} FROM knowledge_sources_index s WHERE {where} "
               f"{order_sql(sort, order)} LIMIT {p.add(limit + 1)} OFFSET {p.add(offset)}")
        return await self.db.fetch(sql, *p.args)

    async def get_many(self, access: Access, ids: list[str], content: bool, provenance: bool):
        p = Params()
        where = access_sql(p, access) + f" AND s.id = ANY({p.add(ids)}::text[])"
        return await self.db.fetch(f"SELECT {entry_cols(content, provenance)} FROM knowledge_sources_index s WHERE {where}", *p.args)

    async def get(self, access: Access, entry_id: str, content: bool = True, provenance: bool = True):
        rows = await self.get_many(access, [entry_id], content, provenance)
        return rows[0] if rows else None

    async def parts(self, access: Access, entry_id: str, content: bool):
        p = Params()
        where = access_sql(p, access, "c") + f" AND c.source_id = {p.add(entry_id)}"
        sql = (f"SELECT {chunk_cols(content)} FROM knowledge_chunks c JOIN knowledge_sources_index s ON s.id = c.source_id "
               f"WHERE {where} ORDER BY c.part, c.id")
        return await self.db.fetch(sql, *p.args)

    async def reconstruct(self, access: Access, entry_id: str):
        """RES-06 extended with contiguity and fingerprint checks."""
        p = Params()
        where = access_sql(p, access) + f" AND s.id = {p.add(entry_id)}"
        sql = f"""SELECT s.id, s.title, s.content, s.instance_id,
                (SELECT count(*) FROM knowledge_chunks c WHERE c.source_id = s.id) AS present,
                (SELECT max(c.parts) FROM knowledge_chunks c WHERE c.source_id = s.id) AS expected,
                (SELECT count(DISTINCT c.parts) FROM knowledge_chunks c WHERE c.source_id = s.id) AS distinct_parts_values,
                (SELECT array_agg(c.part ORDER BY c.part) FROM knowledge_chunks c WHERE c.source_id = s.id) AS part_numbers,
                (SELECT bool_and(strpos(s.content, c.content) > 0) FROM knowledge_chunks c WHERE c.source_id = s.id) AS all_slices,
                (SELECT bool_and(c.source_fingerprint = {FINGERPRINT_SQL}) FROM knowledge_chunks c WHERE c.source_id = s.id) AS fingerprint_current,
                (SELECT array_agg(c.content ORDER BY c.part) FROM knowledge_chunks c WHERE c.source_id = s.id) AS part_texts
            FROM knowledge_sources_index s WHERE {where}"""
        return await self.db.fetchrow(sql, *p.args)

    async def cip(self, access: Access, number: int):
        """CIP entries by title convention 'CIP-0030 | ...' or url ending in /CIP-0030 (RES-02 / RES-03 pattern)."""
        p = Params()
        code = f"CIP-{number:04d}"
        c1, c2 = p.add(code + "%"), p.add(f"%/{code}")
        where = access_sql(p, access) + f" AND (s.title ILIKE {c1} OR s.url ILIKE {c2} OR s.canonical_url ILIKE {c2})"
        return await self.db.fetch(f"SELECT {entry_cols(True, True)} FROM knowledge_sources_index s WHERE {where} ORDER BY s.priority DESC, s.id", *p.args)


class ChunkRepository:
    def __init__(self, db: Database):
        self.db = db

    async def list(self, access: Access, f: EntryFilters | None, limit: int, offset: int, content: bool, sort: str, order: str):
        p = Params()
        where = access_sql(p, access, "c") + filters_sql(p, f)
        direction = "ASC" if order == "asc" else "DESC"
        order_by = {"id": f"c.id {direction}", "entry": f"c.source_id {direction}, c.part {direction}",
                    "created_at": f"s.created_at {direction} NULLS LAST, c.source_id {direction}, c.part {direction}"}[sort]
        sql = (f"SELECT {chunk_cols(content)} FROM knowledge_chunks c JOIN knowledge_sources_index s ON s.id = c.source_id "
               f"WHERE {where} ORDER BY {order_by}, c.id LIMIT {p.add(limit + 1)} OFFSET {p.add(offset)}")
        return await self.db.fetch(sql, *p.args)

    async def get_many(self, access: Access, ids: list[str], content: bool, embedding: bool = False, fingerprint_check: bool = False):
        p = Params()
        where = access_sql(p, access, "c") + f" AND c.id = ANY({p.add(ids)}::text[])"
        sql = (f"SELECT {chunk_cols(content, embedding, fingerprint_check)} FROM knowledge_chunks c "
               f"JOIN knowledge_sources_index s ON s.id = c.source_id WHERE {where}")
        return await self.db.fetch(sql, *p.args)

    async def get(self, access: Access, chunk_id: str, content=True, embedding=False, fingerprint_check=False):
        rows = await self.get_many(access, [chunk_id], content, embedding, fingerprint_check)
        return rows[0] if rows else None
