# Endpoint verification report

- Automated tests (pytest, restored fixture, read-only role): **49 passed, 0 failed, 0 errors, 0 skipped** (`reports/logs/pytest_junit.xml`, 6.535 s).
- Live HTTP sweep through the public preview ingress (`scripts/verify_endpoints.py`, base `https://cardano-knowledge--36qzkkhw.preview.emergentagent.com/api`): **44/44 routes returned 200**; 38 protected routes returned 401 without a key; public routes: /v1/health, /v1/ready, /v1/version, /openapi.json, /docs, /redoc.
- Cross-cutting tests: authentication on every protected route (`test_every_endpoint_requires_a_key`), scopes, restricted-knowledge isolation, workspace isolation, validation (422/400/413), missing resources (404), database errors (503), statement timeouts (504, mocked and real), embedding failure (degrade / 503), rate limiting (429 + Retry-After), request size limit (413), OpenAPI contract (unique operationIds, descriptions).
- Typed response schemas (`response_model`) are enforced by FastAPI on all resource, search, batch and provenance routes; discovery, statistics and operational routes return documented JSON objects whose fields are asserted in the tests.

| Method | Route | HTTP (full key) | No key | kb.read key | ms | Items | Tests |
|---|---|---|---|---|---|---|---|
| GET | `/v1/entries` | 200 | 401 | 200 | 50.9 | 5 | test_list_entries_default_fields_and_pagination, test_entries_full_scan_is_complete_and_deterministic, test_cursor_bound_to_filters, test_entry_filters, test_sorting_validation |
| GET | `/v1/entries/{id}` | 200 | 401 | 200 | 45.7 |  | test_get_entry_and_field_selection, test_missing_entry, test_restricted_records_hidden_by_direct_access |
| POST | `/v1/entries/batch` | 200 | 401 | 200 | 44.0 | 1 | test_batch_entries_partial |
| GET | `/v1/entries/{id}/parts` | 200 | 401 | 200 | 43.8 | 45 | test_parts_and_reconstruction |
| GET | `/v1/entries/{id}/reconstruct` | 200 | 401 | 200 | 55.4 |  | test_parts_and_reconstruction, test_reconstruct_every_fixture_entry |
| GET | `/v1/chunks` | 200 | 401 | 200 | 45.2 | 5 | test_chunks |
| GET | `/v1/chunks/{id}` | 200 | 401 | 200 | 47.5 |  | test_chunks |
| POST | `/v1/chunks/batch` | 200 | 401 | 200 | 40.3 | 1 | test_chunks |
| GET | `/v1/faqs` | 200 | 401 | 200 | 82.9 | 33 | test_faqs_tech_notes_cips |
| GET | `/v1/technical-notes` | 200 | 401 | 200 | 40.6 | 2 | test_faqs_tech_notes_cips |
| POST | `/v1/search` | 200 | 401 | 200 | 84.4 | 12 | test_hybrid_default, test_search_validation, test_method_endpoints_agree_with_unified |
| POST | `/v1/search/exact` | 200 | 401 | 200 | 48.2 | 3 | test_exact_phrase_identifier_code |
| POST | `/v1/search/phrase` | 200 | 401 | 200 | 43.2 | 5 | test_exact_phrase_identifier_code |
| POST | `/v1/search/bm25` | 200 | 401 | 200 | 49.3 | 12 | test_bm25_options, test_empty_results, test_deterministic_profile |
| POST | `/v1/search/semantic` | 200 | 401 | 200 | 46.0 | 12 | test_semantic_and_floor |
| POST | `/v1/search/vector` | 200 | 401 | 200 | 44.1 | 5 | test_vector_search_and_validation, test_vector_filtered |
| POST | `/v1/search/hybrid` | 200 | 401 | 200 | 59.6 | 12 | test_search_filters_inside_candidates, test_embedding_failure_degrades_or_errors, test_parity_with_production_expectations |
| POST | `/v1/search/code` | 200 | 401 | 200 | 66.2 | 12 | test_exact_phrase_identifier_code |
| POST | `/v1/search/batch` | 200 | 401 | 200 | 41.4 | 2 | test_batch_search |
| GET | `/v1/chunks/{id}/similar` | 200 | 401 | 200 | 44.6 | 5 | test_similar_and_related |
| GET | `/v1/entries/{id}/related` | 200 | 401 | 200 | 49.0 | 5 | test_similar_and_related |
| GET | `/v1/cips/{number}` | 200 | 401 | 200 | 41.8 | 1 | test_faqs_tech_notes_cips |
| GET | `/v1/entries/{id}/provenance` | 200 | 401 | 200 | 40.5 |  | test_provenance |
| GET | `/v1/chunks/{id}/provenance` | 200 | 401 | 200 | 40.8 |  | test_provenance |
| GET | `/v1/sources/{id}` | 200 | 401 | 200 | 76.0 |  | test_provenance |
| GET | `/v1/freshness` | 200 | 401 | 200 | 43.4 | 4 | test_statistics |
| GET | `/v1/capabilities` | 200 | 401 | 200 | 38.6 | 66 | test_discovery |
| GET | `/v1/categories` | 200 | 401 | 200 | 40.4 | 8 | test_discovery |
| GET | `/v1/tags` | 200 | 401 | 200 | 39.4 | 7 | test_restricted_not_in_counts_or_metadata |
| GET | `/v1/sources` | 200 | 401 | 200 | 48.0 | 6 | test_discovery |
| GET | `/v1/vector-spaces` | 200 | 401 | 200 | 45.4 | 1 | test_discovery |
| GET | `/v1/search-methods` | 200 | 401 | 200 | 36.3 | 10 | test_discovery |
| GET | `/v1/schema` | 200 | 401 | 200 | 36.4 |  | test_discovery |
| GET | `/v1/stats` | 200 | 401 | 200 | 55.0 |  | test_statistics, test_restricted_not_in_counts_or_metadata, test_rate_limit |
| GET | `/v1/coverage` | 200 | 401 | 200 | 45.4 |  | test_statistics |
| GET | `/v1/quality` | 200 | 401 | 200 | 181.7 |  | test_statistics, test_real_statement_timeout |
| GET | `/v1/export` | 200 | 401 | 403 | 53.3 |  | test_export_formats_and_pagination, test_restricted_not_in_export |
| GET | `/v1/health` | 200 | 200 | 200 | 37.7 |  | test_public_operational_routes, test_request_id_and_body_limit |
| GET | `/v1/ready` | 200 | 200 | 200 | 37.8 |  | test_ops |
| GET | `/v1/version` | 200 | 200 | 200 | 38.8 |  | test_ops |
| GET | `/openapi.json` | 200 | 200 | 200 | 140.1 |  | test_ops |
| GET | `/docs` | 200 | 200 | 200 | 38.1 |  | test_public_operational_routes |
| GET | `/redoc` | 200 | 200 | 200 | 38.0 |  | test_public_operational_routes |
| GET | `/metrics` | 200 | 401 | 403 | 463.8 |  | test_scope_requirements |

`kb.read key` = 403 for `/v1/export` (needs `kb.export`) and `/metrics` (needs `kb.admin`), as designed. `/v1/technical-notes` returns 2 items for the full key and 0 for `kb.read` (tech notes need `kb.internal`).
