"""Discovery, statistics, quality, freshness and export queries (RES-09..11, ANL-01..10). All scoped by grants."""
from app.database.pool import Database
from app.repositories.resources import entry_cols
from app.repositories.sqlbuild import DOMAIN_SQL, FINGERPRINT_SQL, Params, access_sql, filters_sql
from app.schemas.common import EntryFilters
from app.security.access import DATA_CLASS_SQL, KIND_SQL
from app.security.auth import Access


class AnalyticsRepository:
    def __init__(self, db: Database):
        self.db = db

    def _w(self, access: Access, f: EntryFilters | None = None):
        p = Params()
        return p, access_sql(p, access) + filters_sql(p, f)

    async def categories(self, access, f=None):
        p, w = self._w(access, f)
        return await self.db.fetch(
            f"SELECT NULLIF(s.category,'') AS category, count(*) AS entries, count(*) FILTER (WHERE s.is_active) AS active "
            f"FROM knowledge_sources_index s WHERE {w} GROUP BY 1 ORDER BY 2 DESC, 1 NULLS LAST", *p.args)

    async def tags(self, access, limit: int, f=None):
        p, w = self._w(access, f)
        return await self.db.fetch(
            f"SELECT t AS tag, count(*) AS entries FROM knowledge_sources_index s, unnest(s.tags) AS t WHERE {w} "
            f"GROUP BY t ORDER BY entries DESC, t LIMIT {p.add(limit)}", *p.args)

    async def sources(self, access, f=None, domain: str | None = None):
        p, w = self._w(access, f)
        if domain:
            w += f" AND {DOMAIN_SQL} = {p.add(domain.lower())}"
        return await self.db.fetch(
            f"SELECT {DOMAIN_SQL} AS domain, s.type, {KIND_SQL} AS kind, count(*) AS entries, count(*) FILTER (WHERE s.is_active) AS active, "
            f"min(s.created_at) AS oldest_ingested, max(s.created_at) AS newest_ingested, max(s.updated_at) AS last_updated "
            f"FROM knowledge_sources_index s WHERE {w} AND s.url IS NOT NULL AND s.url <> '' GROUP BY 1, 2, 3 ORDER BY 4 DESC, 1", *p.args)

    async def source_entries(self, access, domain: str, limit: int):
        p, w = self._w(access)
        w += f" AND {DOMAIN_SQL} = {p.add(domain.lower())}"
        return await self.db.fetch(
            f"SELECT {entry_cols(False, False)} FROM knowledge_sources_index s WHERE {w} ORDER BY s.title, s.id LIMIT {p.add(limit)}", *p.args)

    async def stats(self, access, f=None):
        p, w = self._w(access, f)
        by_kind = await self.db.fetch(
            f"SELECT {KIND_SQL} AS kind, {DATA_CLASS_SQL} AS data_class, count(*) AS entries, count(*) FILTER (WHERE s.is_active) AS active, "
            f"sum(length(s.content)) AS chars FROM knowledge_sources_index s WHERE {w} GROUP BY 1, 2 ORDER BY 3 DESC, 1", *p.args)
        totals = await self.db.fetchrow(
            f"""SELECT count(*) AS entries, count(*) FILTER (WHERE s.is_active) AS active_entries, COALESCE(sum(length(s.content)),0) AS chars,
                   (SELECT count(*) FROM knowledge_chunks c WHERE c.source_id IN (SELECT s.id FROM knowledge_sources_index s WHERE {w})) AS parts,
                   (SELECT count(*) FROM knowledge_chunks c WHERE c.embedding IS NOT NULL AND c.source_id IN (SELECT s.id FROM knowledge_sources_index s WHERE {w})) AS embedded_parts,
                   count(DISTINCT s.instance_id) AS workspaces, count(DISTINCT NULLIF(s.category,'')) AS categories,
                   count(DISTINCT {DOMAIN_SQL}) AS domains
                FROM knowledge_sources_index s WHERE {w}""", *p.args)
        return totals, by_kind

    async def coverage(self, access, f=None):
        p, w = self._w(access, f)
        by_category = await self.db.fetch(
            f"SELECT NULLIF(s.category,'') AS category, count(DISTINCT s.id) AS entries, count(c.id) AS parts, "
            f"count(c.id) FILTER (WHERE c.embedding IS NOT NULL) AS embedded_parts "
            f"FROM knowledge_sources_index s LEFT JOIN knowledge_chunks c ON c.source_id = s.id WHERE {w} GROUP BY 1 ORDER BY 2 DESC, 1 NULLS LAST", *p.args)
        fields = await self.db.fetchrow(
            f"""SELECT count(*) AS entries, count(*) FILTER (WHERE s.url IS NOT NULL AND s.url <> '') AS with_url,
                   count(*) FILTER (WHERE s.category <> '') AS with_category, count(*) FILTER (WHERE cardinality(s.tags) > 0) AS with_tags,
                   count(*) FILTER (WHERE s.updated_at IS NOT NULL) AS with_updated_at, count(*) FILTER (WHERE s.created_at IS NOT NULL) AS with_created_at,
                   count(*) FILTER (WHERE s.import_key IS NOT NULL) AS with_import_key, count(*) FILTER (WHERE s.filename IS NOT NULL) AS with_filename,
                   count(*) FILTER (WHERE EXISTS (SELECT 1 FROM knowledge_chunks c WHERE c.source_id = s.id)) AS with_parts
                FROM knowledge_sources_index s WHERE {w}""", *p.args)
        return by_category, fields

    async def quality(self, access, near_dup_limit: int):
        p, w = self._w(access)
        sub = f"SELECT s.id FROM knowledge_sources_index s WHERE {w}"
        embeddings = await self.db.fetchrow(
            f"SELECT count(*) FILTER (WHERE embedding IS NULL) AS missing, count(*) FILTER (WHERE embed_model IS DISTINCT FROM 'BAAI/bge-small-en-v1.5') AS other_model, "
            f"count(*) AS total FROM knowledge_chunks c WHERE c.source_id IN ({sub})", *p.args)
        incomplete = await self.db.fetch(
            f"SELECT source_id, max(parts) AS parts, count(*) AS present FROM knowledge_chunks c WHERE c.source_id IN ({sub}) GROUP BY source_id "
            f"HAVING count(*) <> max(parts) OR min(part) <> 1 OR max(part) <> max(parts) OR count(DISTINCT parts) <> 1 ORDER BY source_id", *p.args)
        stale = await self.db.fetchval(
            f"SELECT count(DISTINCT c.source_id) FROM knowledge_chunks c JOIN knowledge_sources_index s ON s.id = c.source_id "
            f"WHERE {w} AND c.source_fingerprint IS DISTINCT FROM {FINGERPRINT_SQL}", *p.args)
        without_parts = await self.db.fetchval(
            f"SELECT count(*) FROM knowledge_sources_index s WHERE {w} AND NOT EXISTS (SELECT 1 FROM knowledge_chunks c WHERE c.source_id = s.id)", *p.args)
        dup = await self.db.fetch(
            f"SELECT 'entries' AS level, count(*) AS duplicate_groups FROM (SELECT md5(s.content) FROM knowledge_sources_index s WHERE {w} GROUP BY 1 HAVING count(*) > 1) a "
            f"UNION ALL SELECT 'parts', count(*) FROM (SELECT md5(c.content) FROM knowledge_chunks c WHERE c.source_id IN ({sub}) GROUP BY 1 HAVING count(*) > 1) b", *p.args)
        dup_urls = await self.db.fetch(
            f"SELECT s.canonical_url, count(*) AS n, array_agg(s.id ORDER BY s.id) AS entry_ids, array_agg(NULLIF(s.category,'') ORDER BY s.id) AS categories "
            f"FROM knowledge_sources_index s WHERE {w} AND s.canonical_url IS NOT NULL GROUP BY 1 HAVING count(*) > 1 ORDER BY 1", *p.args)
        p2 = Params()
        acc_a = access_sql(p2, access, "a").replace("s.", "sa.")
        p2b = Params()
        p2b.args = list(p2.args)
        acc_b = access_sql(p2b, access, "b")
        near = await self.db.fetch(
            f"""SELECT a.source_id, a.title, n.source_id AS near_source_id, n.title AS near_title, n.similarity
                FROM knowledge_chunks a JOIN knowledge_sources_index sa ON sa.id = a.source_id
                JOIN LATERAL (SELECT b.source_id, b.title, 1 - (b.embedding <=> a.embedding) AS similarity
                              FROM knowledge_chunks b JOIN knowledge_sources_index s ON s.id = b.source_id
                              WHERE {acc_b} AND b.source_id <> a.source_id ORDER BY b.embedding <=> a.embedding LIMIT 1) n ON true
                WHERE {acc_a} AND a.part = 1 AND n.similarity > 0.97 ORDER BY n.similarity DESC, a.source_id LIMIT {p2b.add(near_dup_limit)}""",
            *p2b.args, hnsw_iterative=True, prefer_hnsw=True)
        return {"embeddings": embeddings, "incomplete": incomplete, "stale_entries": stale, "entries_without_parts": without_parts,
                "duplicates": dup, "duplicate_canonical_urls": dup_urls, "near_duplicates": near}

    async def freshness(self, access, by: str):
        p, w = self._w(access)
        key = {"type": "s.type", "kind": KIND_SQL, "category": "NULLIF(s.category,'')", "domain": DOMAIN_SQL}[by]
        return await self.db.fetch(
            f"SELECT {key} AS key, count(*) AS entries, min(s.created_at) AS oldest_ingested, max(s.created_at) AS newest_ingested, "
            f"max(s.updated_at) AS last_updated, count(*) FILTER (WHERE s.updated_at IS NULL) AS never_updated "
            f"FROM knowledge_sources_index s WHERE {w} GROUP BY 1 ORDER BY 2 DESC, 1 NULLS LAST", *p.args)

    async def export_page(self, access, f, after: tuple[str, str] | None, limit: int):
        """STR-05 keyset pagination on (created_at, id)."""
        p, w = self._w(access, f)
        if after:
            w += f" AND (COALESCE(s.created_at,''), s.id) > ({p.add(after[0])}, {p.add(after[1])})"
        return await self.db.fetch(
            f"SELECT {entry_cols(True, True)} FROM knowledge_sources_index s WHERE {w} ORDER BY COALESCE(s.created_at,''), s.id LIMIT {p.add(limit + 1)}", *p.args)

    async def versions(self):
        return await self.db.fetchrow(
            "SELECT version() AS postgres, (SELECT extversion FROM pg_extension WHERE extname='pg_search') AS pg_search, "
            "(SELECT extversion FROM pg_extension WHERE extname='vector') AS pgvector")

    async def vector_space(self, access):
        p, w = self._w(access)
        return await self.db.fetch(
            f"SELECT c.embed_model, vector_dims(c.embedding) AS dims, count(*) AS vectors FROM knowledge_chunks c JOIN knowledge_sources_index s ON s.id = c.source_id "
            f"WHERE {w} AND c.embedding IS NOT NULL GROUP BY 1, 2 ORDER BY 3 DESC", *p.args)
