#!/usr/bin/env python3
"""Render reports/ENDPOINT_VERIFICATION_REPORT.md from ENDPOINT_VERIFICATION_RESULTS.json and the JUnit test report."""
import json
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = {
    "/v1/entries": "test_list_entries_default_fields_and_pagination, test_entries_full_scan_is_complete_and_deterministic, test_cursor_bound_to_filters, test_entry_filters, test_sorting_validation",
    "/v1/entries/{id}": "test_get_entry_and_field_selection, test_missing_entry, test_restricted_records_hidden_by_direct_access",
    "/v1/entries/batch": "test_batch_entries_partial", "/v1/entries/{id}/parts": "test_parts_and_reconstruction",
    "/v1/entries/{id}/reconstruct": "test_parts_and_reconstruction, test_reconstruct_every_fixture_entry", "/v1/chunks": "test_chunks",
    "/v1/chunks/{id}": "test_chunks", "/v1/chunks/batch": "test_chunks", "/v1/faqs": "test_faqs_tech_notes_cips",
    "/v1/technical-notes": "test_faqs_tech_notes_cips", "/v1/search": "test_hybrid_default, test_search_validation, test_method_endpoints_agree_with_unified",
    "/v1/search/exact": "test_exact_phrase_identifier_code", "/v1/search/phrase": "test_exact_phrase_identifier_code",
    "/v1/search/bm25": "test_bm25_options, test_empty_results, test_deterministic_profile", "/v1/search/semantic": "test_semantic_and_floor",
    "/v1/search/vector": "test_vector_search_and_validation, test_vector_filtered", "/v1/search/hybrid": "test_search_filters_inside_candidates, test_embedding_failure_degrades_or_errors, test_parity_with_production_expectations",
    "/v1/search/code": "test_exact_phrase_identifier_code", "/v1/search/batch": "test_batch_search", "/v1/chunks/{id}/similar": "test_similar_and_related",
    "/v1/entries/{id}/related": "test_similar_and_related", "/v1/cips/{number}": "test_faqs_tech_notes_cips", "/v1/entries/{id}/provenance": "test_provenance",
    "/v1/chunks/{id}/provenance": "test_provenance", "/v1/sources/{id}": "test_provenance", "/v1/freshness": "test_statistics",
    "/v1/capabilities": "test_discovery", "/v1/categories": "test_discovery", "/v1/tags": "test_restricted_not_in_counts_or_metadata",
    "/v1/sources": "test_discovery", "/v1/vector-spaces": "test_discovery", "/v1/search-methods": "test_discovery", "/v1/schema": "test_discovery",
    "/v1/stats": "test_statistics, test_restricted_not_in_counts_or_metadata, test_rate_limit", "/v1/coverage": "test_statistics",
    "/v1/quality": "test_statistics, test_real_statement_timeout", "/v1/export": "test_export_formats_and_pagination, test_restricted_not_in_export",
    "/v1/health": "test_public_operational_routes, test_request_id_and_body_limit", "/v1/ready": "test_ops", "/v1/version": "test_ops",
    "/openapi.json": "test_ops", "/docs": "test_public_operational_routes", "/redoc": "test_public_operational_routes", "/metrics": "test_scope_requirements",
}


def norm(path: str) -> str:
    p = path.replace("e4ac9b6a-f804-4023-a907-8adc88294fb1:1", "{id}").replace("e4ac9b6a-f804-4023-a907-8adc88294fb1", "{id}")
    return p.replace("/cips/30", "/cips/{number}").replace("/sources/cips.cardano.org", "/sources/{id}")


res = json.loads((ROOT / "reports" / "ENDPOINT_VERIFICATION_RESULTS.json").read_text())
suite = ET.parse(ROOT / "reports" / "logs" / "pytest_junit.xml").getroot()
s = suite if suite.tag == "testsuite" else suite.find("testsuite")
total, failures, errors, skipped = (int(s.get(k, 0)) for k in ("tests", "failures", "errors", "skipped"))
lines = ["# Endpoint verification report", "",
         f"- Automated tests (pytest, restored fixture, read-only role): **{total - failures - errors - skipped} passed, {failures} failed, {errors} errors, {skipped} skipped** "
         f"(`reports/logs/pytest_junit.xml`, {s.get('time')} s).",
         f"- Live HTTP sweep through the public preview ingress (`scripts/verify_endpoints.py`, base `{res['summary']['base_url']}`): "
         f"**{res['summary']['status_200']}/{res['summary']['routes_called']} routes returned 200**; "
         f"{res['summary']['protected_routes_rejecting_anonymous']} protected routes returned 401 without a key; public routes: {', '.join(res['summary']['public_routes'])}.",
         "- Cross-cutting tests: authentication on every protected route (`test_every_endpoint_requires_a_key`), scopes, restricted-knowledge isolation, "
         "workspace isolation, validation (422/400/413), missing resources (404), database errors (503), statement timeouts (504, mocked and real), "
         "embedding failure (degrade / 503), rate limiting (429 + Retry-After), request size limit (413), OpenAPI contract (unique operationIds, descriptions).",
         "- Typed response schemas (`response_model`) are enforced by FastAPI on all resource, search, batch and provenance routes; discovery, statistics and operational routes return documented JSON objects whose fields are asserted in the tests.", "",
         "| Method | Route | HTTP (full key) | No key | kb.read key | ms | Items | Tests |", "|---|---|---|---|---|---|---|---|"]
for r in res["results"]:
    key = norm(r["path"])
    lines.append(f"| {r['method']} | `{key}` | {r['status']} | {r['status_without_key']} | {r.get('status_read_scope', '')} | {r['ms']} | {r.get('items', '')} | {TESTS.get(key, '')} |")
lines += ["", "`kb.read key` = 403 for `/v1/export` (needs `kb.export`) and `/metrics` (needs `kb.admin`), as designed. "
          "`/v1/technical-notes` returns 2 items for the full key and 0 for `kb.read` (tech notes need `kb.internal`)."]
(ROOT / "reports" / "ENDPOINT_VERIFICATION_REPORT.md").write_text("\n".join(lines) + "\n")
print("written")
