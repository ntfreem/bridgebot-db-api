#!/usr/bin/env python3
"""Build API_CAPABILITY_REGISTRY.json (served by GET /v1/capabilities), API_CAPABILITY_COVERAGE.csv and
CAPABILITY_COVERAGE_REPORT.md from the handover capability registry plus the API mapping below.
Fixture availability is measured live from the restored fixture.

Usage: KB_DATABASE_URL=... KB_HANDOVER_DIR=... python scripts/build_capability_registry.py
"""
import asyncio
import csv
import json
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import asyncpg

ROOT = Path(__file__).resolve().parents[1]
V, U, P, UNPOP, UNS, UNAV = ("Implemented and verified", "Implemented but unverified", "Partially supported", "Unpopulated", "Unsupported", "Unavailable")
T = "tests/"

# id: (api_status, endpoints, response_fields, verification_evidence, api_limitations)
MAP = {
    "KB-001": (V, "GET /v1/entries/{entry_id}; GET /v1/entries", "entry_id,title,type,kind,content", T + "test_resources.py::test_get_entry_and_field_selection", ""),
    "KB-002": (V, "GET /v1/entries?type=url", "provenance.url,canonical_url,domain", T + "test_resources.py::test_entry_filters", ""),
    "KB-003": (V, "GET /v1/faqs; GET /v1/entries?kind=faq", "kind", T + "test_resources.py::test_faqs_tech_notes_cips", "ticket solutions excluded from kind=faq"),
    "KB-004": (V, "GET /v1/technical-notes", "kind=tech_note", T + "test_resources.py::test_faqs_tech_notes_cips", "requires kb.internal; fixture has 2 synthetic notes"),
    "KB-005": (V, "GET /v1/entries?kind=ticket_solution", "kind,data_class", T + "test_security.py::test_restricted_records_hidden_by_direct_access",
               "requires kb.restricted; fixture has 3 synthetic records only"),
    "KB-006": (V, "GET /v1/entries?type=document", "provenance.filename", T + "test_security.py::test_restricted_records_hidden_by_direct_access",
               "production has 0 rows; fixture has 1 synthetic row; classified uploaded_document (kb.internal)"),
    "KB-007": (V, "GET /v1/entries?type=faq&type=tech_note", "type,kind", T + "test_resources.py::test_entry_filters", ""),
    "KB-008": (V, "all endpoints (?instance_id=)", "instance_id", T + "test_security.py::test_workspace_isolation",
               "workspaces are bound to API keys; no workspace listing endpoint (admin listing not exposed)"),
    "KB-009": (V, "GET /v1/categories; filter category", "metadata.category", T + "test_discovery_ops.py::test_discovery", "'' returned as null"),
    "KB-010": (V, "GET /v1/tags; filter tag", "metadata.tags", T + "test_security.py::test_restricted_not_in_counts_or_metadata", "no GIN index on tags"),
    "KB-011": (V, "filters min_priority/max_priority; hybrid boost", "metadata.priority,scores.hybrid", T + "test_resources.py::test_entry_filters", ""),
    "KB-012": (V, "filter is_active; search excludes inactive", "metadata.is_active", T + "test_security.py::test_inactive_never_in_search",
               "production has 0 inactive; fixture has 1 synthetic inactive entry"),
    "KB-013": (UNS, "-", "-", "schema: no version table", "Document versions are not stored; GET /v1/entries/{id}/versions not built"),
    "KB-014": (V, "GET /v1/entries/{id}/provenance; GET /v1/quality", "provenance.content_fingerprint,fingerprint_current", T + "test_resources.py::test_provenance", ""),
    "KB-015": (V, "filters updated_since/until; GET /v1/freshness", "provenance.updated_at", T + "test_discovery_ops.py::test_statistics", "ISO text column"),
    "KB-016": (V, "filter import_key; provenance", "provenance.import_key", T + "test_resources.py::test_provenance", ""),
    "KB-017": (UNS, "-", "-", "schema: only extracted text stored", "Original HTML/PDF not stored"),
    "KB-018": (V, "GET /v1/entries/{id}", "content", T + "test_resources.py::test_get_entry_and_field_selection", ""),
    "KB-019": (P, "content returned verbatim", "content", "-", "Markdown structure is not parsed or exposed as structure"),
    "KB-020": (P, "POST /v1/search/code", "content", T + "test_search.py::test_exact_phrase_identifier_code", "heuristic: ``` fences / --flags"),
    "KB-021": (V, "GET /v1/chunks/{id}; GET /v1/chunks; POST /v1/chunks/batch", "chunk_id,part,parts,content", T + "test_resources.py::test_chunks", ""),
    "KB-022": (V, "GET /v1/entries/{id}/parts", "part,parts", T + "test_resources.py::test_parts_and_reconstruction", ""),
    "KB-023": (V, "GET /v1/entries/{id}/reconstruct (overlap merge)", "reconstructed_from_parts_matches", T + "test_resources.py::test_reconstruct_every_fixture_entry",
               "overlap size is not stored; implied by the merge"),
    "KB-024": (V, "GET /v1/entries/{id}/reconstruct", "complete,missing_parts,issues", T + "test_resources.py::test_reconstruct_every_fixture_entry", ""),
    "KB-025": (UNS, "-", "-", "schema: no offsets", "No passage offsets or anchors; GET /v1/passages/{id} not built"),
    "KB-026": (P, "GET /v1/entries/{id}/parts", "entry_id,part", T + "test_resources.py::test_parts_and_reconstruction", "entry -> parts only; no section hierarchy"),
    "KB-027": (V, "POST /v1/search/exact", "content", T + "test_search.py::test_exact_phrase_identifier_code", "sequential scan"),
    "KB-028": (P, "POST /v1/search (method=identifier)", "scores.bm25", T + "test_search.py::test_exact_phrase_identifier_code",
               "token based; multi-token identifiers become phrases"),
    "KB-029": (V, "POST /v1/search/phrase", "scores.bm25", T + "test_search.py::test_exact_phrase_identifier_code", "token phrase, punctuation ignored"),
    "KB-030": (V, "POST /v1/search/bm25", "scores.bm25,bm25_rank", "reports/RETRIEVAL_VERIFICATION_RESULTS.json (62/62 = reference)", ""),
    "KB-031": (UNS, "use POST /v1/search/bm25", "-", "schema: no tsvector", "No Postgres tsvector full-text; BM25 is the full-text engine"),
    "KB-032": (V, "POST /v1/search/semantic", "scores.similarity,distance", "reports/RETRIEVAL_VERIFICATION_RESULTS.json (62/62 = reference)", ""),
    "KB-033": (V, "POST /v1/search/vector", "scores.similarity", T + "test_search.py::test_vector_search_and_validation", "VS-1 384-d only"),
    "KB-034": (V, "POST /v1/search/hybrid; POST /v1/search", "scores.hybrid,rrf,bm25,similarity,ranks", "reports/RETRIEVAL_VERIFICATION_RESULTS.json (62/62 = reference)", ""),
    "KB-035": (V, "filters.group on every search", "type,kind", T + "test_search.py::test_search_filters_inside_candidates", "link boost x1.5 (Zendesk drafts) not exposed"),
    "KB-036": (P, "POST /v1/search/code", "content", T + "test_search.py::test_exact_phrase_identifier_code", "heuristic text matching, not code parsing"),
    "KB-037": (P, "GET /v1/cips/{number}", "title,url", T + "test_resources.py::test_faqs_tech_notes_cips", "title/url naming convention; no CIP column"),
    "KB-038": (V, "POST /v1/search/bm25 (fuzzy=true)", "scores.bm25", T + "test_search.py::test_bm25_options", "edit distance 1 on content"),
    "KB-039": (V, "POST /v1/search/bm25 (snippet=true)", "snippet", T + "test_search.py::test_bm25_options", "contains <b> tags; escape"),
    "KB-040": (V, "GET /v1/chunks/{id}/similar", "scores.similarity", T + "test_search.py::test_similar_and_related", "active entries only (API addition)"),
    "KB-041": (V, "GET /v1/entries/{id}/related", "best_similarity", T + "test_search.py::test_similar_and_related", "based on the first part only"),
    "KB-042": (UNS, "-", "-", "no reranker in codebase", "No cross-encoder reranker"),
    "KB-043": (V, "shared filters on lists, search, stats, export", "-", T + "test_resources.py::test_entry_filters", ""),
    "KB-044": (V, "created_since/until, updated_since/until", "provenance.ingested_at,updated_at", T + "test_resources.py::test_entry_filters",
               "dates are ISO text cast to timestamptz; no index"),
    "KB-045": (V, "POST /v1/entries/batch; POST /v1/chunks/batch; POST /v1/search/batch", "missing", T + "test_resources.py::test_batch_entries_partial", "max 100 ids / 10 searches"),
    "KB-046": (V, "cursor + sort/order on lists; keyset cursor on export", "page.next_cursor", T + "test_resources.py::test_entries_full_scan_is_complete_and_deterministic",
               "list cursor is offset-based (max 10,000)"),
    "KB-047": (V, "fields= on every resource and search", "fields_included", T + "test_resources.py::test_get_entry_and_field_selection", ""),
    "KB-048": (V, "GET /v1/stats; GET /v1/coverage", "totals,by_kind", T + "test_discovery_ops.py::test_statistics", ""),
    "KB-049": (V, "provenance on entries, parts and hits", "provenance.url", T + "test_resources.py::test_provenance", ""),
    "KB-050": (V, "GET /v1/sources; GET /v1/sources/{domain}", "domain", T + "test_resources.py::test_provenance", "domain derived from url"),
    "KB-051": (V, "provenance; GET /v1/freshness", "ingested_at,updated_at", T + "test_discovery_ops.py::test_statistics", ""),
    "KB-052": (UNAV, "-", "-", "schema", "Publication dates are not stored (listed in provenance.unavailable)"),
    "KB-053": (UNAV, "-", "-", "schema", "No verification date or source authority field"),
    "KB-054": (P, "GET /v1/chunks/{id}/provenance", "provenance.level=inherited_from_entry", T + "test_resources.py::test_provenance",
               "inherited from entry; no offsets"),
    "KB-055": (P, "provenance.citation", "citation", T + "test_resources.py::test_provenance", "title, url, domain, part, ingestion date only"),
    "KB-056": (UNAV, "-", "-", "data lives in MongoDB (zendesk_kb_links), outside ParadeDB", "Not in the knowledge database; not exposed"),
    "KB-057": (V, "GET /v1/stats", "totals", T + "test_discovery_ops.py::test_statistics", ""),
    "KB-058": (V, "GET /v1/coverage; GET /v1/categories; GET /v1/tags; GET /v1/sources", "by_category,field_coverage", T + "test_discovery_ops.py::test_statistics", ""),
    "KB-059": (V, "GET /v1/quality", "embeddings.missing", T + "test_discovery_ops.py::test_statistics", ""),
    "KB-060": (V, "GET /v1/quality", "duplicates,duplicate_canonical_urls", T + "test_discovery_ops.py::test_statistics", ""),
    "KB-061": (V, "GET /v1/quality", "near_duplicates", T + "test_discovery_ops.py::test_statistics", "first part only, similarity > 0.97"),
    "KB-062": (V, "GET /v1/quality; GET /v1/entries/{id}/reconstruct", "incomplete_groups,stale_entries", T + "test_discovery_ops.py::test_statistics", ""),
    "KB-063": (P, "GET /metrics (API-level)", "kb_api_* metrics", T + "test_security.py::test_scope_requirements",
               "API request/latency metrics only; BridgeBot retrieval logs not accessible"),
    "KB-064": (UNS, "-", "-", "no validated relevance judgments", "Retrieval quality measurement does not exist; judgments unvalidated"),
    "KB-065": (V, "GET /v1/health; GET /v1/ready; GET /v1/version", "status,checks", T + "test_discovery_ops.py::test_ops", ""),
    "KB-066": (V, "GET /v1/export?format=bridgebot_v1|jsonl|csv", "-", T + "test_discovery_ops.py::test_export_formats_and_pagination", "requires kb.export"),
}

FIXTURE_SQL = {
    "KB-001": "SELECT count(*) FROM knowledge_sources_index", "KB-002": "SELECT count(*) FROM knowledge_sources_index WHERE type='url'",
    "KB-004": "SELECT count(*) FROM knowledge_sources_index WHERE type='tech_note'", "KB-006": "SELECT count(*) FROM knowledge_sources_index WHERE type='document'",
    "KB-012": "SELECT count(*) FROM knowledge_sources_index WHERE NOT is_active", "KB-021": "SELECT count(*) FROM knowledge_chunks",
    "KB-032": "SELECT count(*) FROM knowledge_chunks WHERE embedding IS NOT NULL", "KB-010": "SELECT count(DISTINCT t) FROM knowledge_sources_index, unnest(tags) t",
    "KB-016": "SELECT count(*) FROM knowledge_sources_index WHERE import_key IS NOT NULL",
    "KB-020": "SELECT count(*) FROM knowledge_chunks WHERE content ~ '```'",
    "KB-037": "SELECT count(*) FROM knowledge_sources_index WHERE title ILIKE 'CIP-%'",
}


async def main():
    hand = Path(os.environ["KB_HANDOVER_DIR"])
    src = json.loads((hand / "capabilities" / "KNOWLEDGE_FEATURE_REGISTRY.json").read_text())["capabilities"]
    conn = await asyncpg.connect(os.environ["KB_DATABASE_URL"])
    counts = {k: await conn.fetchval(sql) for k, sql in FIXTURE_SQL.items()}
    await conn.close()
    missing = [c["capability_id"] for c in src if c["capability_id"] not in MAP]
    assert not missing, missing
    caps = []
    for c in src:
        st, eps, fields, ev, lim = MAP[c["capability_id"]]
        caps.append({
            "capability_id": c["capability_id"], "name": c["name"], "group": c["group"],
            "handover_status": c["implementation_status"], "production_data_availability": c["actual_data_availability"],
            "fixture_data_availability": counts.get(c["capability_id"]),
            "database_objects": ", ".join(x for x in (c.get("database_table"), c.get("database_columns"), c.get("available_indexes")) if x and x != "-"),
            "retrieval_methods": c.get("algorithm") if c.get("algorithm") not in (None, "-") else None,
            "api_endpoints": eps, "response_fields": fields, "api_status": st,
            "verification_status": "verified on fixture" if st == V or (st == P and ev.startswith(("tests/", "reports/"))) else ("n/a" if st in (UNS, UNAV) else "unverified"),
            "verification_evidence": ev, "known_limitations": "; ".join(x for x in (c.get("known_limitations"), lim) if x and x != "-"),
        })
    summary = {"capabilities": len(caps), "by_api_status": dict(Counter(c["api_status"] for c in caps)),
               "by_handover_status": dict(Counter(c["handover_status"] for c in caps)),
               "exposed_through_api": sum(c["api_status"] in (V, U, P) for c in caps)}
    reg = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source": "handover capabilities/KNOWLEDGE_FEATURE_REGISTRY.json",
           "summary": summary, "capabilities": caps}
    out = json.dumps(reg, indent=1)
    (ROOT / "app" / "data" / "API_CAPABILITY_REGISTRY.json").write_text(out)
    (ROOT / "reports" / "API_CAPABILITY_REGISTRY.json").write_text(out)
    with open(ROOT / "reports" / "API_CAPABILITY_COVERAGE.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(caps[0].keys()))
        w.writeheader()
        w.writerows(caps)
    lines = ["# Capability coverage report", "", f"Generated {reg['generated_at']} from the handover registry ({len(caps)} capabilities; the handover states 66 — verified: {len(caps)}).", "",
             "## Summary", "", "| API status | Count |", "|---|---|"] + [f"| {k} | {v} |" for k, v in summary["by_api_status"].items()] + [
             "", f"Exposed through the API (verified, unverified or partial): **{summary['exposed_through_api']}** / {len(caps)}.", "",
             "Status meanings: *Implemented and verified* = exposed and covered by an automated test or verification script on the restored fixture; "
             "*Partially supported* = exposed with documented limitations; *Unsupported* = the database has no structure for it; "
             "*Unavailable* = the data exists outside the knowledge database or is never stored.", "",
             "## Capabilities", "", "| Id | Capability | Handover status | API status | Endpoints | Fixture rows | Evidence | Limitations |", "|---|---|---|---|---|---|---|---|"]
    for c in caps:
        lines.append(f"| {c['capability_id']} | {c['name']} | {c['handover_status']} | {c['api_status']} | {c['api_endpoints']} | "
                     f"{'' if c['fixture_data_availability'] is None else c['fixture_data_availability']} | {c['verification_evidence']} | {c['known_limitations']} |")
    (ROOT / "reports" / "CAPABILITY_COVERAGE_REPORT.md").write_text("\n".join(lines) + "\n")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
