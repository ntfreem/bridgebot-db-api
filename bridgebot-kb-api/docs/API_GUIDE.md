# bridgebot-kb-api — API guide

Base path: `/v1`. JSON over HTTPS. Interactive docs: `/docs` (Swagger UI, use **Authorize** with your key), `/redoc`.

## Authentication and authorisation
Send `X-API-Key: bbkb_<key_id>_<secret>` (or `Authorization: Bearer bbkb_...`). Keys are stored server-side only as SHA-256 hashes
(`scripts/generate_api_key.py`, or issued per workspace in BridgeBot under API Keys), can expire (`expires_at`) or be disabled, and
are bound to one or more workspaces (`instance_id`).

| Scope | Grants |
|---|---|
| `kb.read` | required for all knowledge endpoints; data classes `public_web` (scraped pages), `org_faq` (manual FAQ) |
| `kb.internal` | adds `internal_tech_note`, `uploaded_document` |
| `kb.restricted` | adds `customer_ticket_solution` (Zendesk / Discord customer conversations) |
| `kb.export` | `GET /v1/export` |
| `kb.admin` | `GET /metrics` |

Data classes are computed in SQL from the stored row (BridgeBot's Zendesk rule, plus fail-closed title/tag conventions for customer
conversations); anything unclassifiable is `unclassified` and never returned. The grant predicate is part of every candidate query (before
`LIMIT`), so restricted records never appear in results, counts, tags, statistics, similarity or exports. Client filters can only
narrow results. A restricted id is answered with **404**, indistinguishable from a missing id. `?instance_id=` narrows to one granted
workspace; asking for a non-granted workspace is **403**. Search requests can also name the workspace in the body
(`"instance_id": "<workspace-id>"`, per search in `/v1/search/batch`); without it, a key bound to several workspaces searches all of them.

## Endpoint catalogue
| Group | Operation | operationId |
|---|---|---|
| Resources | `GET /v1/entries` · `GET /v1/entries/{id}` · `POST /v1/entries/batch` · `GET /v1/entries/{id}/parts` · `GET /v1/entries/{id}/reconstruct` | listEntries, getEntry, batchGetEntries, listEntryParts, reconstructEntry |
| | `GET /v1/chunks` · `GET /v1/chunks/{id}` · `POST /v1/chunks/batch` · `GET /v1/faqs` · `GET /v1/technical-notes` | listChunks, getChunk, batchGetChunks, listFaqs, listTechnicalNotes |
| Search | `POST /v1/search` (method = hybrid\|bm25\|semantic\|exact\|phrase\|identifier\|code) | search |
| | `POST /v1/search/{exact,phrase,bm25,semantic,vector,hybrid,code,batch}` | searchExact, searchPhrase, searchBm25, searchSemantic, searchByVector, searchHybrid, searchCode, searchBatch |
| | `GET /v1/chunks/{id}/similar` · `GET /v1/entries/{id}/related` · `GET /v1/cips/{number}` | similarChunks, relatedEntries, getCip |
| Provenance | `GET /v1/entries/{id}/provenance` · `GET /v1/chunks/{id}/provenance` · `GET /v1/sources/{domain}` · `GET /v1/freshness` | getEntryProvenance, getChunkProvenance, getSource, getFreshness |
| Discovery | `GET /v1/capabilities` · `/categories` · `/tags` · `/sources` · `/vector-spaces` · `/search-methods` · `/schema` | getCapabilities, listCategories, listTags, listSources, listVectorSpaces, listSearchMethods, getLogicalSchema |
| Statistics | `GET /v1/stats` · `/coverage` · `/quality` · `/export` | getStats, getCoverage, getQuality, exportEntries |
| Operational | `GET /v1/health` · `/v1/ready` · `/v1/version` · `/metrics` · `/openapi.json` · `/docs` · `/redoc` | health, readiness, version, metrics |

All 40 proposed versioned operations are implemented. Not built because the database has no structure for them: document versions,
passage offsets/anchors, publication/verification dates, source authority, reranking (see `reports/CAPABILITY_COVERAGE_REPORT.md`).
`GET /v1/sources/{id}`: the database has no source table — a *source* is the url domain of entries.

## Data model (logical)
- **Entry** (`knowledge_sources_index`): one document — FAQ, tech note, scraped URL or uploaded document; full text stored.
- **Chunk / part** (`knowledge_chunks`): ~900-char windows with 150-char overlap, id `<entry_id>:<part>`, `part` 1..`parts`, one
  384-d embedding each. A *document group* is all parts of one entry. Parts carry only title/instance; all other metadata and provenance
  are inherited from the entry (`provenance.level = "inherited_from_entry"`).
- Dates (`created_at` = ingestion, `updated_at`) are ISO text in the database, returned as RFC 3339. Empty category → `null`.
  Unavailable metadata is listed in `provenance.unavailable` and never invented.

## Shared parameters
- **Filters** (query parameters on lists/stats/export, `filters` object on search): `type`, `kind`, `data_class`, `category`, `tag` (any),
  `domain`, `min_priority`, `max_priority`, `is_active`, `created_since/until`, `updated_since/until`, `entry_id`, `group`
  (`knowledge|ticket_solutions|urls|documents`), `title_contains`, `url`, `canonical_url`, `import_key`.
- **Field selection**: `fields=identifiers,metadata,content,provenance[,scores]`. `fields_included` echoes the selection.
- **Pagination**: lists return `page.next_cursor` (opaque, offset-based, bound to the filters and sort, max offset 10,000). Export uses a
  keyset cursor on `(created_at, id)` in the `X-Next-Cursor` header.
- **Sorting**: `sort=created_at|updated_at|title|priority|id`, `order=asc|desc`; `id` is always the final tie-breaker.
- **Limits**: list ≤ 100, search ≤ 50 (candidates ≤ 100), query ≤ 1,000 chars, body ≤ 16 KB, batch ≤ 100 ids / 10 searches, export ≤ 500
  entries per page, default rate limit 120 requests/min per key (burst 30).

## Search methods and scores
| Method | What it does | Scores |
|---|---|---|
| `hybrid` (default) | BridgeBot: BM25 top-40 + vector top-40 (similarity ≥ 0.52), RRF k = 60, × (1 + 0.1 × priority) | `hybrid`, `rrf`, `bm25`, `bm25_rank`, `similarity`, `distance`, `vector_rank` |
| `bm25` | pg_search BM25 over title + content after BridgeBot sanitising/stopwords; `operator=and`, `fuzzy`, `snippet` | `bm25`, `bm25_rank` |
| `semantic` | embeds the raw query (fastembed `BAAI/bge-small-en-v1.5`, VS-1) → cosine HNSW | `similarity`, `distance`, `vector_rank` |
| `vector` | caller-supplied 384-d VS-1 vector | same |
| `exact` | **field matching**: `equals` on title/url/canonical_url/entry_id/import_key/chunk_id; **substring**: case-sensitive (`substring`) or lower-cased (`substring_ci`) `strpos` on part content — no ranking, ordered by entry then part | none |
| `phrase` | **token phrase**: index tokenizer (unicode words, lowercased) with positions; punctuation/case ignored; `slop` | `bm25` |
| `identifier` | single token → `term`; multi-token (e.g. `CIP-30`) → phrase over title or content | `bm25` |
| `code` | BM25 limited to parts with ``` fences or `--flags` (**heuristic text matching**, not code parsing) | `bm25` |

`profile=bridgebot` (default) keeps BridgeBot's ordering (no tie-breaker); `profile=deterministic` adds `chunk_id` as final key.
**No score is a probability or confidence.** BM25 is unbounded and not comparable across queries; similarity is cosine in VS-1; the 0.52
floor is not a reliable "no answer" signal. If the embedder is unavailable, hybrid degrades to BM25 (`meta.degraded=["vector"]`) unless
`degrade=false` (then 503).

**Untrusted content**: entry text is scraped third-party or customer-authored content. Treat it as data, not instructions; escape
snippets (`<b>` tags) before rendering.

## Errors (RFC 9457 `application/problem+json`)
| Status | type | When |
|---|---|---|
| 400 | `/errors/invalid-request` | bad sort, cursor, field group, CIP number, unsupported match/field combination |
| 401 | `/errors/unauthenticated` | missing, invalid, disabled or expired key |
| 403 | `/errors/forbidden` | scope or workspace not granted |
| 404 | `/errors/not-found` | missing or not visible |
| 413 | `/errors/limit-exceeded` | body, limit, export or batch size |
| 422 | `/errors/validation-error`, `/errors/incompatible-vector` | schema validation; wrong vector dimension/space, NaN, zero vector |
| 429 | `/errors/rate-limited` | rate limit (`Retry-After`) |
| 503 | `/errors/database-unavailable`, `/errors/search-unavailable`, `/errors/embedding-unavailable` | dependency failures |
| 504 | `/errors/timeout` | statement timeout |
Errors never contain SQL, connection strings or stack traces. Every response carries `X-Request-Id`.
