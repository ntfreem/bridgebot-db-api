# Database fixture restoration report

**Status: RESTORED and VERIFIED** (isolated development database, 2026-12-15). Production was not touched.

## Environment
| Item | Value | Note |
|---|---|---|
| Host | Debian 12 (bookworm), aarch64 container | Docker was **not available** in the build pod |
| PostgreSQL | 18.7 (PGDG `postgresql-18` 18.7-1.pgdg12+5) | production: 18.7 |
| pg_search | 0.27.0 (`postgresql-18-pg-search_0.27.0-1PARADEDB-bookworm_arm64.deb`, official ParadeDB release) | production: 0.27.0 |
| pgvector | 0.8.7 (PGDG `postgresql-18-pgvector` 0.8.7-2) | production: 0.8.6. PGDG also offered 1.0.0; the closest 0.8.x build was chosen |
| Database / port | `kbfixture` on 127.0.0.1:55433 (same as the handover compose file) | `shared_preload_libraries = 'pg_search'` |
| API role | `cardano_kb_api` created with `sql/read_only_role.sql` (database = kbfixture) | the API and all tests connect with this role |

Because Docker was unavailable, the ParadeDB image `paradedb/paradedb:0.27.0-pg18` named in the handover was **not** used. Equivalent
native packages (same PostgreSQL and pg_search versions) were installed instead. `docker-compose.test.yml` still targets the image.

## Problems found and corrections
| # | Problem | Correction |
|---|---|---|
| F1 | `test_fixture.sql` runs `CREATE EXTENSION pg_search` before `CREATE EXTENSION vector`. pg_search 0.27.0 fails: `ERROR: required extension "vector" is not installed` (first attempt, rc=3, nothing created) | Create `vector` first (`scripts/restore_fixture.sh` does this), then run the unmodified fixture. The fixture's `IF NOT EXISTS` makes it a no-op |
| F2 | pg_search 0.27.0 warns `key_field is deprecated as of 0.26.0 and is a no-op` | Informational. The production options (`text_fields='{"title": {}, "content": {}}'`) were **accepted** — the fallback branch was not needed (`NOTICE: FIXTURE: knowledge_chunks_bm25_idx created with production options`) |
| F3 | pg_search emits planner warnings ("Aggregate Scan not used", "Top K scan not used") on most queries | The API sets `paradedb.planner_warnings = off` per connection. No functional effect |

The handover fixture files were not modified (sha256 of `test_fixture.sql` unchanged).

## Verification results (`fixture_checks.sql`, log: `reports/logs/checks_output.log`)
| Check | Expected (handover) | Result |
|---|---|---|
| Entries / active / parts / embedded | 207 / 206 / 2,715 / 2,715 | **207 / 206 / 2,715 / 2,715** |
| Orphan parts / entries without parts / incomplete groups | 0 / 0 / 0 | **0 / 0 / 0** |
| Stale fingerprints | 0 | **0** |
| Indexes | 2 BM25, 1 HNSW, btree | `knowledge_bm25_idx`, `knowledge_chunks_bm25_idx` (bm25), `knowledge_chunks_embedding_idx` (hnsw), 7 btree |
| BM25 tokenizer | unicode_words, lowercased | `unicode_words_removeemojis:false` on id/title/content |
| BM25 "DRep" | DRep pages first | `DReps & Vote Delegation` parts 6, 9, 4 first |
| Phrase "plutus v3" | 5 (production) | **5** |
| Vector self-query | similarity 1.0 first | `Mint an NFT` part 1, **1.0000** |
| Inactive entries returned by search | 0 | **0** |
| Parts not verbatim slices | 0 of 2,715 | **0 of 2,715** |
| Stored embedding dimensions | 384 | **384** (`vector_dims`, 2,715 vectors, single model `BAAI/bge-small-en-v1.5`) |

## Verified SQL query catalogue (`scripts/run_verified_queries.py`, results: `reports/VERIFIED_QUERY_RESULTS.json`)
**42 / 42 queries executed successfully on the fixture**, read-only, as the `cardano_kb_api` role, with the catalogue's example parameters
(workspace id replaced by the fixture id). Row counts equal production for 37/42; the 5 differences are explained by the excluded
production data: RES-08 tech notes (2 vs 4), RES-10 tags (7 vs 62), STR-02 tag filter (2 vs 5), ANL-01 kinds (5 vs 4: fixture adds a
synthetic `document`), ANL-09 types (4 vs 3, same reason). Slowest: ANL-05 76 ms, ANL-10 40 ms.

## Handover parity script (`test_fixture/parity_check.py`, unmodified)
| Method | mean overlap@10 vs production | exact-order cases |
|---|---|---|
| BM25 | 0.954 | 22 / 62 |
| Vector | 0.977 | 54 / 62 |
| Hybrid | 0.950 | 26 / 62 |
(`reports/logs/parity_results_handover_script.json`.) BM25 differences come from whole-index statistics (the fixture holds 207 of 264
entries); vector differences from HNSW approximation over a different graph.

## Read-only role verification
- SELECT, `paradedb.parse/score/phrase/term/match/snippet` and HNSW search work with only `USAGE ON SCHEMA paradedb` (open item 8 of the
  handover self-assessment: **resolved** — no extra pg_search privileges are needed on 0.27.0).
- `CREATE TABLE`, `DELETE` fail (`cannot execute ... in a read-only transaction`; no write grants).

## Reproduce
```bash
export KB_FIXTURE_DIR=/authorised/path/cardano-kb-api-development-handover/test_fixture
docker compose -f docker-compose.test.yml up -d kb-fixture-db && ./scripts/restore_fixture.sh docker      # with Docker
FIXTURE_ADMIN_URL=postgresql://postgres:<pw>@127.0.0.1:55433/kbfixture ./scripts/restore_fixture.sh native  # native server
```
`scripts/restore_fixture.sh native` was executed end-to-end into a scratch database (`kbfixture_restoretest`, dropped afterwards):
restore, checks and counts succeeded. The `docker` mode was **not executed** (no Docker).

**Rebuilt from scratch (round 2, native route primary).** A pod restart removed every system package and the fixture database. The
documented native route then rebuilt everything: `sudo FIXTURE_ADMIN_PASSWORD=*** ./scripts/native/fixture_db.sh` (rc=0, 29 s — same
versions: PostgreSQL 18.7, pg_search 0.27.0, pgvector 0.8.7) followed by `./scripts/restore_fixture.sh native` (rc=0, 1.4 s). All checks
above were reproduced (207 / 206 / 2,715 / 2,715, 0 orphans, 0 stale), the BM25 index was again created with the production options,
and the 49 tests passed against it (`reports/logs/native_route_verification.txt`, `reports/logs/checks_output.log`).
