"""Static descriptions of search methods and the logical schema (verified against the fixture)."""
from app.core.config import Settings

SEARCH_METHODS = [
    {"method": "hybrid", "endpoint": "POST /v1/search/hybrid", "default": True, "level": "chunk", "index": "knowledge_chunks_bm25_idx + knowledge_chunks_embedding_idx",
     "algorithm": "RRF(k=60) of BM25 top-N and vector top-N (similarity >= floor), score x (1 + 0.1 x priority)",
     "scores": ["hybrid", "rrf", "bm25", "bm25_rank", "similarity", "distance", "vector_rank"], "verified_query": "SRCH-10",
     "fallback": "BM25 only when the embedder is unavailable (meta.degraded)"},
    {"method": "bm25", "endpoint": "POST /v1/search/bm25", "level": "chunk", "index": "knowledge_chunks_bm25_idx",
     "algorithm": "paradedb.parse(query, lenient) after BridgeBot sanitising + 157 stopwords; OR (default) or AND; optional fuzzy (distance 1)",
     "scores": ["bm25", "bm25_rank"], "verified_query": "SRCH-01, SRCH-02, SRCH-07, SRCH-08"},
    {"method": "semantic", "endpoint": "POST /v1/search/semantic", "level": "chunk", "index": "knowledge_chunks_embedding_idx (HNSW cosine)",
     "algorithm": "fastembed query embedding (VS-1) then cosine kNN; similarity floor applied after LIMIT", "scores": ["similarity", "distance", "vector_rank"],
     "verified_query": "SRCH-09"},
    {"method": "vector", "endpoint": "POST /v1/search/vector", "level": "chunk", "index": "knowledge_chunks_embedding_idx",
     "algorithm": "cosine kNN with a caller-supplied VS-1 vector (384 floats)", "scores": ["similarity", "distance", "vector_rank"], "verified_query": "SRCH-09"},
    {"method": "exact", "endpoint": "POST /v1/search/exact", "level": "chunk (content) / entry (fields)", "index": "none (sequential scan) / pkey",
     "algorithm": "strpos substring (case-sensitive or lower-cased) or field equality; ordered by entry, part", "scores": [], "verified_query": "SRCH-05, RES-01..03"},
    {"method": "phrase", "endpoint": "POST /v1/search/phrase", "level": "chunk", "index": "knowledge_chunks_bm25_idx (positions)",
     "algorithm": "Tantivy phrase query field:\"tokens\"~slop with the index tokenizer", "scores": ["bm25", "bm25_rank"], "verified_query": "SRCH-03"},
    {"method": "identifier", "endpoint": "POST /v1/search (method=identifier)", "level": "chunk", "index": "knowledge_chunks_bm25_idx",
     "algorithm": "single token: paradedb.term(content, lower(id)); multi-token: phrase over title OR content", "scores": ["bm25", "bm25_rank"],
     "verified_query": "SRCH-04"},
    {"method": "code", "endpoint": "POST /v1/search/code", "level": "chunk", "index": "knowledge_chunks_bm25_idx + regex filter",
     "algorithm": "BM25 restricted to parts containing ``` or --flags (heuristic)", "scores": ["bm25", "bm25_rank"], "verified_query": "SRCH-13"},
    {"method": "similar", "endpoint": "GET /v1/chunks/{chunk_id}/similar", "level": "chunk", "index": "knowledge_chunks_embedding_idx",
     "algorithm": "kNN from the stored part embedding, other entries only", "scores": ["similarity", "distance", "vector_rank"], "verified_query": "SRCH-11"},
    {"method": "related", "endpoint": "GET /v1/entries/{entry_id}/related", "level": "entry", "index": "knowledge_chunks_embedding_idx",
     "algorithm": "best part similarity per entry to the entry's first part", "scores": ["best_similarity", "best_distance"], "verified_query": "SRCH-12"},
]

UNSUPPORTED_METHODS = [
    {"method": "rerank", "reason": "No cross-encoder reranker exists (KB-042)."},
    {"method": "tsvector_fulltext", "reason": "No Postgres tsvector columns; BM25 (pg_search) is the full-text engine (KB-031)."},
]


def search_defaults(s: Settings) -> dict:
    return {"candidates": s.search_candidates, "min_similarity": s.min_similarity, "rrf_k": s.rrf_k, "priority_boost": "1 + 0.1 x priority",
            "context_parts": s.context_parts, "context_chars": s.context_chars, "default_limit": 12, "max_limit": s.max_search_limit,
            "max_candidates": s.max_candidates, "max_query_chars": s.max_query_chars, "profile": "bridgebot"}


LOGICAL_SCHEMA = {
    "entities": {
        "entry": {"table": "knowledge_sources_index", "key": "entry_id (id, UUID text)", "fields": {
            "entry_id": "text", "instance_id": "text (workspace / tenant key)", "type": "faq | tech_note | url | document (no CHECK constraint)",
            "kind": "derived: ticket_solution when a faq/url row matches BridgeBot's Zendesk rule, else type",
            "data_class": "derived server-side: public_web | org_faq | internal_tech_note | uploaded_document | customer_ticket_solution | unclassified",
            "title": "text", "content": "full extracted text", "tags": "text[]", "priority": "int (0 normal, 1 medium, 2 high)",
            "is_active": "bool", "category": "text ('' = uncategorised -> null)", "url": "text|null", "canonical_url": "text|null",
            "filename": "text|null (uploaded documents)", "import_key": "text|null (export-file group_id)",
            "created_at": "ISO-8601 text (ingestion time)", "updated_at": "ISO-8601 text|null"}},
        "chunk": {"table": "knowledge_chunks", "key": "chunk_id ('<entry_id>:<part>')", "fields": {
            "chunk_id": "text", "entry_id": "source_id -> entry (FK, ON DELETE CASCADE)", "part": "int, 1-based", "parts": "int, total parts",
            "title": "denormalised entry title", "content": "~900-char window, 150-char overlap, verbatim slice of entry text",
            "source_fingerprint": "sha256(chunker_version 0x1F instance_id 0x1F title 0x1F content)",
            "embedding": "vector(384) VS-1, L2-normalised, of 'title\\n\\npart'", "embed_model": "BAAI/bge-small-en-v1.5 | null"}},
    },
    "relationships": [
        {"from": "chunk.entry_id", "to": "entry.entry_id", "cardinality": "N:1", "enforced": "foreign key"},
        {"from": "chunk.instance_id", "to": "entry.instance_id", "cardinality": "denormalised copy", "enforced": "application"},
        {"from": "entry.tags / category", "to": "-", "cardinality": "attributes (no tag or category tables)", "enforced": "-"},
        {"from": "source (domain)", "to": "entry.url host", "cardinality": "derived", "enforced": "-"},
        {"from": "group", "to": "entry", "cardinality": "a document group = all parts of one entry", "enforced": "part/parts columns"},
    ],
    "not_available": ["document versions/history", "passage character offsets / anchors", "publication dates", "verification dates",
                      "source authority", "original document format", "separate source/category/tag tables"],
}
