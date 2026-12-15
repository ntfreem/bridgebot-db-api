# Capability coverage report

Generated 2026-12-15T07:23:21+00:00 from the handover registry (66 capabilities; the handover states 66 — verified: 66).

## Summary

| API status | Count |
|---|---|
| Implemented and verified | 48 |
| Unsupported | 6 |
| Partially supported | 9 |
| Unavailable | 3 |

Exposed through the API (verified, unverified or partial): **57** / 66.

Status meanings: *Implemented and verified* = exposed and covered by an automated test or verification script on the restored fixture; *Partially supported* = exposed with documented limitations; *Unsupported* = the database has no structure for it; *Unavailable* = the data exists outside the knowledge database or is never stored.

## Capabilities

| Id | Capability | Handover status | API status | Endpoints | Fixture rows | Evidence | Limitations |
|---|---|---|---|---|---|---|---|
| KB-001 | Entry (document) storage | Implemented and verified | Implemented and verified | GET /v1/entries/{entry_id}; GET /v1/entries | 207 | tests/test_resources.py::test_get_entry_and_field_selection | list capped at 2,000 |
| KB-002 | URL-based knowledge | Implemented and verified | Implemented and verified | GET /v1/entries?type=url | 168 | tests/test_resources.py::test_entry_filters | structure flattened |
| KB-003 | FAQ storage | Implemented and verified | Implemented and verified | GET /v1/faqs; GET /v1/entries?kind=faq |  | tests/test_resources.py::test_faqs_tech_notes_cips | type overloaded; ticket solutions excluded from kind=faq |
| KB-004 | Technical notes | Implemented and verified | Implemented and verified | GET /v1/technical-notes | 2 | tests/test_resources.py::test_faqs_tech_notes_cips | internal content; requires kb.internal; fixture has 2 synthetic notes |
| KB-005 | Zendesk ticket solutions (derived kind) | Implemented and verified | Implemented and verified | GET /v1/entries?kind=ticket_solution |  | tests/test_security.py::test_restricted_records_hidden_by_direct_access | customer data; requires kb.restricted; fixture has 3 synthetic records only |
| KB-006 | Uploaded documents | Implemented but unpopulated | Implemented and verified | GET /v1/entries?type=document | 1 | tests/test_security.py::test_restricted_records_hidden_by_direct_access | no production data; production has 0 rows; fixture has 1 synthetic row; classified uploaded_document (kb.internal) |
| KB-007 | Manual knowledge entries | Implemented and verified | Implemented and verified | GET /v1/entries?type=faq&type=tech_note |  | tests/test_resources.py::test_entry_filters |  |
| KB-008 | Knowledge collections / workspaces | Implemented and verified | Implemented and verified | all endpoints (?instance_id=) |  | tests/test_security.py::test_workspace_isolation | tenant key only; no collection table; workspaces are bound to API keys; no workspace listing endpoint (admin listing not exposed) |
| KB-009 | Categories | Implemented and verified | Implemented and verified | GET /v1/categories; filter category |  | tests/test_discovery_ops.py::test_discovery | free text, inconsistent; '' returned as null |
| KB-010 | Tags | Implemented and verified | Implemented and verified | GET /v1/tags; filter tag | 7 | tests/test_security.py::test_restricted_not_in_counts_or_metadata | used for Zendesk provenance only; no GIN index on tags |
| KB-011 | Source priority | Implemented and verified | Implemented and verified | filters min_priority/max_priority; hybrid boost |  | tests/test_resources.py::test_entry_filters | not authority |
| KB-012 | Active / inactive records | Implemented but unpopulated | Implemented and verified | filter is_active; search excludes inactive | 1 | tests/test_security.py::test_inactive_never_in_search | no inactive production data (synthetic in fixture); production has 0 inactive; fixture has 1 synthetic inactive entry |
| KB-013 | Document versions / history | Not implemented | Unsupported | - |  | schema: no version table | overwritten in place; Document versions are not stored; GET /v1/entries/{id}/versions not built |
| KB-014 | Content hashes | Implemented and verified | Implemented and verified | GET /v1/entries/{id}/provenance; GET /v1/quality |  | tests/test_resources.py::test_provenance | part-level only, includes title+instance |
| KB-015 | Document updates | Implemented and verified | Implemented and verified | filters updated_since/until; GET /v1/freshness |  | tests/test_discovery_ops.py::test_statistics | no history; ISO text column |
| KB-016 | Import idempotency key | Implemented and verified | Implemented and verified | filter import_key; provenance | 168 | tests/test_resources.py::test_provenance |  |
| KB-017 | Original document format (HTML/PDF) | Not implemented | Unsupported | - |  | schema: only extracted text stored | only extracted text kept; Original HTML/PDF not stored |
| KB-018 | Extracted text | Implemented and verified | Implemented and verified | GET /v1/entries/{id} |  | tests/test_resources.py::test_get_entry_and_field_selection |  |
| KB-019 | Markdown / headings / tables | Partially implemented | Partially supported | content returned verbatim |  | - | flattened by scraper; preserved only when imported as text; Markdown structure is not parsed or exposed as structure |
| KB-020 | Code blocks | Partially implemented | Partially supported | POST /v1/search/code | 388 | tests/test_search.py::test_exact_phrase_identifier_code | code may be split across parts; heuristic: ``` fences / --flags |
| KB-021 | Document chunks (parts) | Implemented and verified | Implemented and verified | GET /v1/chunks/{id}; GET /v1/chunks; POST /v1/chunks/batch | 2715 | tests/test_resources.py::test_chunks | no offsets |
| KB-022 | Chunk ordering | Implemented and verified | Implemented and verified | GET /v1/entries/{id}/parts |  | tests/test_resources.py::test_parts_and_reconstruction |  |
| KB-023 | Chunk overlap | Implemented and verified | Implemented and verified | GET /v1/entries/{id}/reconstruct (overlap merge) |  | tests/test_resources.py::test_reconstruct_every_fixture_entry | overlap not stored as offsets; overlap size is not stored; implied by the merge |
| KB-024 | Document reconstruction | Implemented and verified | Implemented and verified | GET /v1/entries/{id}/reconstruct |  | tests/test_resources.py::test_reconstruct_every_fixture_entry |  |
| KB-025 | Source anchors / passage offsets | Not implemented | Unsupported | - |  | schema: no offsets | no anchors or offsets; No passage offsets or anchors; GET /v1/passages/{id} not built |
| KB-026 | Parent-child hierarchy | Partially implemented | Partially supported | GET /v1/entries/{id}/parts |  | tests/test_resources.py::test_parts_and_reconstruction | no section tree; entry -> parts only; no section hierarchy |
| KB-027 | Exact matching (substring) | Implemented and verified | Implemented and verified | POST /v1/search/exact |  | tests/test_search.py::test_exact_phrase_identifier_code | seq scan; fine at this size; sequential scan |
| KB-028 | Exact identifier search | Partially implemented | Partially supported | POST /v1/search (method=identifier) |  | tests/test_search.py::test_exact_phrase_identifier_code | hyphenated ids split; camelCase lowercased; token based; multi-token identifiers become phrases |
| KB-029 | Exact phrase search | Implemented but not independently verified | Implemented and verified | POST /v1/search/phrase |  | tests/test_search.py::test_exact_phrase_identifier_code | token phrase, punctuation ignored |
| KB-030 | Keyword BM25 search | Implemented and verified | Implemented and verified | POST /v1/search/bm25 |  | reports/RETRIEVAL_VERIFICATION_RESULTS.json (62/62 = reference) | no stemming; OR semantics |
| KB-031 | Full-text search (Postgres tsvector) | Partially implemented | Unsupported | use POST /v1/search/bm25 |  | schema: no tsvector | no tsvector index; No Postgres tsvector full-text; BM25 is the full-text engine |
| KB-032 | Semantic / vector search | Implemented and verified | Implemented and verified | POST /v1/search/semantic | 2715 | reports/RETRIEVAL_VERIFICATION_RESULTS.json (62/62 = reference) | floor 0.52 not discriminative |
| KB-033 | Direct compatible-vector search | Implemented but not independently verified | Implemented and verified | POST /v1/search/vector |  | tests/test_search.py::test_vector_search_and_validation | no API; VS-1 384-d only |
| KB-034 | Hybrid search (RRF) | Implemented and verified | Implemented and verified | POST /v1/search/hybrid; POST /v1/search |  | reports/RETRIEVAL_VERIFICATION_RESULTS.json (62/62 = reference) | no tie-break, no entry dedupe |
| KB-035 | Group-restricted hybrid search | Implemented and verified | Implemented and verified | filters.group on every search |  | tests/test_search.py::test_search_filters_inside_candidates | link boost x1.5 (Zendesk drafts) not exposed |
| KB-036 | Technical code search | Partially implemented | Partially supported | POST /v1/search/code |  | tests/test_search.py::test_exact_phrase_identifier_code | no code-aware tokenizer; heuristic text matching, not code parsing |
| KB-037 | CIP search | Partially implemented | Partially supported | GET /v1/cips/{number} | 49 | tests/test_resources.py::test_faqs_tech_notes_cips | CIP-30 != CIP-0030 tokens; title/url naming convention; no CIP column |
| KB-038 | Fuzzy search | Implemented but not independently verified | Implemented and verified | POST /v1/search/bm25 (fuzzy=true) |  | tests/test_search.py::test_bm25_options | edit distance 1 on content |
| KB-039 | Highlight snippets | Implemented but not independently verified | Implemented and verified | POST /v1/search/bm25 (snippet=true) |  | tests/test_search.py::test_bm25_options | contains <b> tags; escape |
| KB-040 | Similar passage search | Implemented but not independently verified | Implemented and verified | GET /v1/chunks/{id}/similar |  | tests/test_search.py::test_similar_and_related | active entries only (API addition) |
| KB-041 | Related / similar document search | Implemented but not independently verified | Implemented and verified | GET /v1/entries/{id}/related |  | tests/test_search.py::test_similar_and_related | first part only; based on the first part only |
| KB-042 | Reranking (cross-encoder) | Not implemented | Unsupported | - |  | no reranker in codebase | No cross-encoder reranker |
| KB-043 | Metadata filtering | Implemented but not independently verified | Implemented and verified | shared filters on lists, search, stats, export |  | tests/test_resources.py::test_entry_filters |  |
| KB-044 | Date filtering | Partially implemented | Implemented and verified | created_since/until, updated_since/until |  | tests/test_resources.py::test_entry_filters | text dates; dates are ISO text cast to timestamptz; no index |
| KB-045 | Batch retrieval | Implemented but not independently verified | Implemented and verified | POST /v1/entries/batch; POST /v1/chunks/batch; POST /v1/search/batch |  | tests/test_resources.py::test_batch_entries_partial | max 100 ids / 10 searches |
| KB-046 | Pagination & sorting | Implemented but not independently verified | Implemented and verified | cursor + sort/order on lists; keyset cursor on export |  | tests/test_resources.py::test_entries_full_scan_is_complete_and_deterministic | list cursor is offset-based (max 10,000) |
| KB-047 | Field selection | Implemented but not independently verified | Implemented and verified | fields= on every resource and search |  | tests/test_resources.py::test_get_entry_and_field_selection |  |
| KB-048 | Aggregation | Implemented and verified | Implemented and verified | GET /v1/stats; GET /v1/coverage |  | tests/test_discovery_ops.py::test_statistics |  |
| KB-049 | Source URLs | Implemented and verified | Implemented and verified | provenance on entries, parts and hits |  | tests/test_resources.py::test_provenance | ticket URLs are internal |
| KB-050 | Source domains | Implemented and verified | Implemented and verified | GET /v1/sources; GET /v1/sources/{domain} |  | tests/test_resources.py::test_provenance | derived; domain derived from url |
| KB-051 | Ingestion / update dates | Implemented and verified | Implemented and verified | provenance; GET /v1/freshness |  | tests/test_discovery_ops.py::test_statistics | text type |
| KB-052 | Publication dates | Not implemented | Unavailable | - |  | schema | not captured; Publication dates are not stored (listed in provenance.unavailable) |
| KB-053 | Verification dates / source authority | Not implemented | Unavailable | - |  | schema | priority is not authority; No verification date or source authority field |
| KB-054 | Passage-level provenance | Partially implemented | Partially supported | GET /v1/chunks/{id}/provenance |  | tests/test_resources.py::test_provenance | no offsets/anchors; inherited from entry; no offsets |
| KB-055 | Citation metadata | Partially implemented | Partially supported | provenance.citation |  | tests/test_resources.py::test_provenance | title, url, domain, part, ingestion date only |
| KB-056 | Ticket linkage (entry <-> Zendesk ticket) | Implemented and verified | Unavailable | - |  | data lives in MongoDB (zendesk_kb_links), outside ParadeDB | outside ParadeDB; Not in the knowledge database; not exposed |
| KB-057 | Knowledge statistics | Implemented and verified | Implemented and verified | GET /v1/stats |  | tests/test_discovery_ops.py::test_statistics |  |
| KB-058 | Category / tag / source coverage | Implemented and verified | Implemented and verified | GET /v1/coverage; GET /v1/categories; GET /v1/tags; GET /v1/sources |  | tests/test_discovery_ops.py::test_statistics |  |
| KB-059 | Missing embeddings | Implemented and verified | Implemented and verified | GET /v1/quality |  | tests/test_discovery_ops.py::test_statistics |  |
| KB-060 | Duplicate detection (exact) | Implemented and verified | Implemented and verified | GET /v1/quality |  | tests/test_discovery_ops.py::test_statistics |  |
| KB-061 | Near-duplicate detection | Implemented but not independently verified | Implemented and verified | GET /v1/quality |  | tests/test_discovery_ops.py::test_statistics | threshold arbitrary; first part only, similarity > 0.97 |
| KB-062 | Incomplete groups / stale parts | Implemented and verified | Implemented and verified | GET /v1/quality; GET /v1/entries/{id}/reconstruct |  | tests/test_discovery_ops.py::test_statistics |  |
| KB-063 | Retrieval statistics / logging | Partially implemented | Partially supported | GET /metrics (API-level) |  | tests/test_security.py::test_scope_requirements | no per-query store; API request/latency metrics only; BridgeBot retrieval logs not accessible |
| KB-064 | Retrieval quality measurement | Not implemented | Unsupported | - |  | no validated relevance judgments | none existed; proposed set in benchmarks/; Retrieval quality measurement does not exist; judgments unvalidated |
| KB-065 | Health / status | Implemented and verified | Implemented and verified | GET /v1/health; GET /v1/ready; GET /v1/version |  | tests/test_discovery_ops.py::test_ops |  |
| KB-066 | Export (version-1 file) | Implemented and verified | Implemented and verified | GET /v1/export?format=bridgebot_v1|jsonl|csv |  | tests/test_discovery_ops.py::test_export_formats_and_pagination | includes customer entries; requires kb.export |
