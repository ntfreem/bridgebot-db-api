"""Shared search service used by every search endpoint.

Reuses BridgeBot's retrieval (tools/reference_search.py @ discord-pro 63280b00): query sanitising, stopwords,
paradedb.parse(lenient) BM25 over title+content, fastembed query vectors with cosine HNSW search, similarity
floor 0.52 applied after LIMIT, Reciprocal Rank Fusion (k=60) with priority boost x(1 + 0.1*priority).
"""
import re
import time

from app.core.config import Settings
from app.core.errors import EmbeddingUnavailable, InvalidRequest
from app.core.metrics import SEARCHES
from app.repositories.search import SearchRepository
from app.schemas.search import ExactField, Method, Profile, SearchRequest
from app.security.auth import Access
from app.services import present
from app.services.embedding import Embedder, validate_vector

# BridgeBot _KB_STOPWORDS (157 words), verbatim.
STOPWORDS = frozenset("""
a about above after again against all am an and any are as at be because been before being
below between both but by can cannot could did do does doing down during each few for from
further had has have having he her here hers him his how i if in into is it its itself just
let me more most my no nor not now of off on once only or other our out over own same she
should so some such than that the their them then there these they this those through to
too under until up very was we were what when where which while who whom why will with would
you your yours hi hello hey please thanks thank tell know want need get got make way thing
things anything something someone good bad best really also any much many lot im ive dont
cant wont isnt arent doesnt didnt whats hows
""".split())


def sanitize(raw: str) -> str:
    return re.sub(r'[+\-!(){}\[\]^"~*?:\\/]', " ", raw).strip()


def bm25_query(raw: str) -> str:
    safe = sanitize(raw)
    return " ".join(w for w in re.findall(r"[A-Za-z0-9]+", safe) if len(w) > 1 and w.lower() not in STOPWORDS)


def phrase_text(raw: str) -> str:
    """Text for a quoted Tantivy phrase: quotes/backslashes removed; tokenised by the index tokenizer."""
    return re.sub(r'["\\]', " ", raw).strip()


def fuse(b: list[dict], v: list[dict], k: int, deterministic: bool) -> list[dict]:
    fused: dict[str, dict] = {}
    for name, ranking in (("bm25", b), ("vector", v)):
        for rank, r in enumerate(ranking, 1):
            e = fused.setdefault(r["chunk_id"], {**r, "rrf": 0.0})
            e["rrf"] += 1.0 / (k + rank)
            e[f"{name}_rank"] = rank
            if "similarity" in r:
                e["similarity"], e["distance"] = r["similarity"], r["distance"]
            if "bm25_score" in r:
                e["bm25_score"] = r["bm25_score"]
                if r.get("snippet"):
                    e["snippet"] = r["snippet"]
    for e in fused.values():
        e["hybrid"] = e["rrf"] * (1.0 + (e.get("priority") or 0) * 0.1)
    if deterministic:
        return sorted(fused.values(), key=lambda r: (-r["hybrid"], r["chunk_id"]))
    return sorted(fused.values(), key=lambda r: r["hybrid"], reverse=True)


class SearchService:
    def __init__(self, repo: SearchRepository, embedder: Embedder, settings: Settings):
        self.repo, self.embedder, self.settings = repo, embedder, settings

    def _meta(self, method: str, req, **extra) -> dict:
        return {"search_method": method, "profile": req.profile.value, **extra}

    async def _bm25(self, access, req, q, candidates, operator="or", fuzzy=False, snippet=False):
        det = req.profile == Profile.deterministic
        if fuzzy:
            pred = "c.id @@@ paradedb.match('content', {q}, distance => 1)"
        elif operator == "and":
            pred = "c.id @@@ paradedb.parse({q}, lenient => true, conjunction_mode => true)"
        else:
            pred = "c.id @@@ paradedb.parse({q}, lenient => true)"
        rows = await self.repo.bm25(access, req.filters, pred, q, candidates, snippet, det)
        return [{**dict(r), "bm25_rank": i} for i, r in enumerate(rows, 1)]

    async def _vector(self, access, req, literal, candidates, floor):
        rows = await self.repo.vector(access, req.filters, literal, candidates, req.profile == Profile.deterministic)
        out = [dict(r) for r in rows if r["similarity"] >= floor]
        for i, r in enumerate(out, 1):
            r["vector_rank"] = i
        return out

    def _hits(self, rows, method, req, level="chunk"):
        groups = present.parse_fields(req.fields, present.HIT_GROUPS, present.HIT_GROUPS)
        return [present.hit(r, i, method, groups, level) for i, r in enumerate(rows[: req.limit], 1)]

    async def run(self, access: Access, req: SearchRequest) -> dict:
        t0 = time.perf_counter()
        handler = {
            Method.hybrid: self.hybrid, Method.bm25: self.bm25, Method.semantic: self.semantic, Method.exact: self.exact,
            Method.phrase: self.phrase, Method.identifier: self.identifier, Method.code: self.code,
        }[req.method]
        hits, meta = await handler(access, req)
        SEARCHES.labels(method=req.method.value).observe(time.perf_counter() - t0)
        meta.setdefault("timings_ms", {})["total"] = round((time.perf_counter() - t0) * 1000, 1)
        return {"data": hits, "meta": meta}

    async def bm25(self, access, req):
        q = bm25_query(req.query) if not req.fuzzy else " ".join(re.findall(r"[A-Za-z0-9]+", req.query))
        notes = []
        if not q:
            notes.append("The query has no searchable terms after BridgeBot sanitising and stopword removal.")
            return [], self._meta("bm25", req, bm25_query=q, notes=notes)
        cand = max(req.candidates, req.limit)
        rows = await self._bm25(access, req, q, cand, req.operator, req.fuzzy, req.snippet)
        return self._hits(rows, "bm25", req), self._meta("bm25", req, bm25_query=q, notes=notes)

    async def _embed(self, text):
        t = time.perf_counter()
        lit = await self.embedder.embed(text)
        return lit, round((time.perf_counter() - t) * 1000, 1)

    async def semantic(self, access, req):
        lit, ms = await self._embed(req.query)
        rows = await self._vector(access, req, lit, max(req.candidates, req.limit), req.min_similarity)
        return self._hits(rows, "semantic", req), self._meta("semantic", req, vector_space="VS-1", timings_ms={"embed": ms})

    async def vector(self, access, req):
        lit = validate_vector(req.vector, req.vector_space)
        rows = await self._vector(access, req, lit, max(req.candidates, req.limit), req.min_similarity)
        return self._hits(rows, "vector", req), self._meta("vector", req, vector_space="VS-1")

    async def hybrid(self, access, req):
        q = bm25_query(req.query)
        timings, degraded, notes = {}, [], []
        t = time.perf_counter()
        b = await self._bm25(access, req, q, req.candidates, snippet=req.snippet) if q else []
        timings["bm25"] = round((time.perf_counter() - t) * 1000, 1)
        v = []
        try:
            lit, timings["embed"] = await self._embed(req.query)
            t = time.perf_counter()
            v = await self._vector(access, req, lit, req.candidates, req.min_similarity)
            timings["vector"] = round((time.perf_counter() - t) * 1000, 1)
        except EmbeddingUnavailable:
            if not req.degrade:
                raise
            degraded.append("vector")
            notes.append("Embedder unavailable: hybrid degraded to BM25 only (BridgeBot fallback).")
        rows = fuse(b, v, self.settings.rrf_k, req.profile == Profile.deterministic)
        return self._hits(rows, "hybrid", req), self._meta("hybrid", req, bm25_query=q, vector_space="VS-1", degraded=degraded,
                                                           timings_ms=timings, notes=notes)

    async def exact(self, access, req):
        mode, field = req.exact_match.value, req.exact_field
        if field == ExactField.content:
            if mode == "equals":
                raise InvalidRequest("match='equals' is not supported on content; use substring or substring_ci.")
            rows = await self.repo.exact_content(access, req.filters, req.query, mode == "substring_ci", req.limit)
            return self._hits([dict(r) for r in rows], "exact", req), self._meta("exact", req, match=mode, field=field.value)
        if field == ExactField.chunk_id:
            rows = await self.repo.exact_chunk_id(access, req.filters, req.query, req.limit)
            return self._hits([dict(r) for r in rows], "exact", req), self._meta("exact", req, match="equals", field=field.value)
        column = {"title": "title", "url": "url", "canonical_url": "canonical_url", "entry_id": "id", "import_key": "import_key"}[field.value]
        rows = await self.repo.exact_entry_field(access, req.filters, column, req.query, mode, req.limit)
        return self._hits([dict(r) for r in rows], "exact", req, level="entry"), self._meta("exact", req, match=mode, field=field.value)

    async def phrase(self, access, req, field=None, slop=None):
        text = phrase_text(req.query)
        if not text:
            raise InvalidRequest("Phrase is empty after removing quotes.")
        field = field or req.phrase_field
        slop = req.slop if slop is None else slop
        tantivy = f'{field}:"{text}"' + (f"~{slop}" if slop else "")
        rows = await self._bm25_raw(access, req, tantivy, getattr(req, "snippet", False))
        return self._hits(rows, "phrase", req), self._meta("phrase", req, bm25_query=tantivy)

    async def _bm25_raw(self, access, req, tantivy, snippet):
        rows = await self.repo.bm25(access, req.filters, "c.id @@@ paradedb.parse({q}, lenient => true)", tantivy, req.limit, snippet,
                                    req.profile == Profile.deterministic)
        return [{**dict(r), "bm25_rank": i} for i, r in enumerate(rows, 1)]

    async def identifier(self, access, req):
        ident = req.query.strip()
        if re.fullmatch(r"[A-Za-z0-9]+", ident):
            rows = await self.repo.bm25(access, req.filters, "c.id @@@ paradedb.term('content', {q})", ident.lower(), req.limit, False,
                                        req.profile == Profile.deterministic)
            rows = [{**dict(r), "bm25_rank": i} for i, r in enumerate(rows, 1)]
            return self._hits(rows, "identifier", req), self._meta("identifier", req, bm25_query=f"term(content, {ident.lower()})")
        text = phrase_text(ident)
        tantivy = f'title:"{text}" OR content:"{text}"'
        rows = await self._bm25_raw(access, req, tantivy, False)
        return self._hits(rows, "identifier", req), self._meta("identifier", req, bm25_query=tantivy,
                                                               notes=["Multi-token identifier searched as a token phrase over title and content."])

    async def code(self, access, req):
        q = bm25_query(req.query)
        if not q:
            return [], self._meta("code", req, bm25_query=q, notes=["No searchable terms after sanitising."])
        rows = await self.repo.bm25(access, req.filters, "c.id @@@ paradedb.parse({q}, lenient => true)", q, req.limit,
                                    getattr(req, "snippet", False), req.profile == Profile.deterministic,
                                    extra=" AND (c.content ~ '```' OR c.content ~ '--[a-z]')")
        rows = [{**dict(r), "bm25_rank": i} for i, r in enumerate(rows, 1)]
        return self._hits(rows, "code", req), self._meta("code", req, bm25_query=q,
                                                         notes=["Heuristic: BM25 restricted to parts containing ``` fences or CLI flags (--x)."])
