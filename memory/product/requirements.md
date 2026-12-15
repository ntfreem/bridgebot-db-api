# Requirements: cardano-kb-api

## Core Value
A standalone, secure, independently deployable FastAPI REST/OpenAPI 3.1 API that exposes the existing Cardano knowledge ParadeDB database and its existing retrieval capabilities (BM25, vector, semantic, hybrid). This is a backend/API-only deliverable: no consumer UI beyond Swagger UI and ReDoc.

## Reference package (already unpacked in the pod)
- Handover unpacked at: /app/handover/kb-handover/ (main content in /app/handover/kb-handover/cardano-kb-api-development-handover/, tools in /app/handover/kb-handover/tools/)
- Development fixture: /app/handover/kb-handover/cardano-kb-api-development-handover/test_fixture/test_fixture.sql (+ verify_fixture.sh, fixture_checks.sql, FIXTURE_RESTORE_REPORT.md)
- Reference retrieval implementation: .../tools/reference_search.py; search config in .../search/; benchmarks/parity fixtures in .../benchmarks/; security in .../security/
- Keep the fixture and confidential handover contents OUT of the git repository (reference via authorised local path).

## Full user specification (verbatim)
The user's complete specification follows verbatim. It is authoritative.

# Cardano KB API — Standalone API Development

## 1. Objective
Act as a senior API architect, Python engineer, PostgreSQL and ParadeDB specialist, DevOps engineer and software quality assurance engineer.
Design, implement, test, document and prepare for local deployment a standalone application named: `cardano-kb-api`
The objective is to provide comprehensive, secure, reliable and efficient API access to the existing Cardano knowledge database and its existing retrieval capabilities.
Follow the same architectural and engineering principles as the Gridscan API and MIEA API.
The application must be maintained as an independent GitHub repository and independently deployable service.
Its responsibility is database access, search and knowledge retrieval.
Keep the implementation focused, modular, lightweight and maintainable.

## 2. Development reference package
Use the supplied `kb-handover.zip` package as the primary technical reference.
Inspect the complete package before implementation, including: Database schema. Database relationships. Knowledge capability registry. Database extensions. Existing retrieval implementation. Existing API specifications. Embedding architecture. Vector representations. BM25 configuration. Hybrid search configuration. Verified SQL queries. Representative knowledge data. Development database fixture. Retrieval baseline. Proposed API operations. Security requirements. Deployment requirements. Engineering reports.
Verify the supplied information against the actual schema, reference implementation and development fixture.
Do not assume that every documented capability is implemented or populated.
Do not invent database structures, metadata, relationships or retrieval capabilities.

## 3. Application architecture
Existing Knowledge Base Application → Existing ParadeDB Database → Cardano KB API → REST / OpenAPI
The existing knowledge base application and database remain unchanged.
The API provides a standardised interface to existing knowledge and retrieval functionality.
Use shared database repositories and retrieval services across all applicable endpoints.
The API must connect to the existing ParadeDB database without requiring another production database.

## 4. Technology stack
Python; FastAPI; Pydantic v2; asyncpg; Existing PostgreSQL / ParadeDB; Existing pg_search / BM25; Existing pgvector; Existing compatible embedding model; Existing hybrid retrieval implementation; REST; OpenAPI 3.1; JSON; Scoped API keys; Docker / Docker Compose; pytest; Swagger UI and ReDoc; Structured logs and metrics.
Pin appropriate dependency versions. Reuse existing database extensions, search indexes and retrieval algorithms. Introduce additional dependencies only where necessary for reliable API operation.

## 5. Database verification
Before implementing database-dependent endpoints:
1. Inspect the exported database schema. 2. Restore the supplied development database fixture. 3. Verify PostgreSQL and ParadeDB compatibility. 4. Verify required database extensions. 5. Verify relevant tables, columns and relationships. 6. Verify BM25 and vector indexes. 7. Verify stored embedding dimensions. 8. Execute the supplied verified SQL queries. 9. Verify document reconstruction. 10. Verify existing retrieval behaviour.
The handover reports that the development fixture has not yet been restored into a running database. Complete this verification before claiming database integration is successful. Document any fixture restoration problems and corrections. Use an isolated development database for testing. Do not modify production data or schemas.

## 6. Database connectivity
Shared database access layer: Asynchronous connections. Connection pooling. Configurable connection limits. Connection timeouts. Query timeouts. Connection health checks. Connection recovery. Parameterised SQL queries. Read-only database access. Consistent database error handling. Graceful application shutdown.
Use a dedicated least-privilege database role for production access. Provide an appropriate read-only role configuration script and instructions. Do not execute production permission changes without approval.

## 7. API protocols and retrieval interfaces
One standalone REST API with OpenAPI 3.1 documentation. Logical interfaces where supported by the existing database:
- Resource retrieval: Individual knowledge entry retrieval. Document retrieval. Document part retrieval. Chunk retrieval. FAQ retrieval. Technical note retrieval. Document reconstruction.
- Structured retrieval: Exact matching. Identifier matching. Metadata filtering. Relational retrieval. Date-range filtering. Batch retrieval. Sorting. Pagination. Field selection. Aggregation.
- Search retrieval: Exact search. Phrase search. BM25 search. Semantic text search. Direct vector search. Hybrid search. Technical code search. Similar passage retrieval. Related document retrieval.
- Evidence retrieval: Source information. Source provenance. Document metadata. Chunk metadata. Available timestamps. Citation-related metadata.
- Discovery and statistics: Knowledge capability discovery. Search method discovery. Vector space discovery. Category discovery. Tag discovery. Source discovery. Logical schema discovery. Knowledge statistics. Knowledge coverage. Existing measurable knowledge quality information.
- Operational access: Health. Readiness. Version. Metrics. API documentation.
These are logical API capabilities within one application. Use shared implementations rather than creating separate retrieval engines for individual endpoints.

## 8. Proposed endpoint catalogue (40 versioned + 4 standard routes, subject to actual database support)
A. Resource retrieval: GET /v1/entries; GET /v1/entries/{id}; POST /v1/entries/batch; GET /v1/entries/{id}/parts; GET /v1/entries/{id}/reconstruct; GET /v1/chunks; GET /v1/chunks/{id}; POST /v1/chunks/batch; GET /v1/faqs; GET /v1/technical-notes
B. Search and similarity: POST /v1/search; POST /v1/search/exact; POST /v1/search/phrase; POST /v1/search/bm25; POST /v1/search/semantic; POST /v1/search/vector; POST /v1/search/hybrid; POST /v1/search/code; POST /v1/search/batch; GET /v1/chunks/{id}/similar; GET /v1/entries/{id}/related; GET /v1/cips/{number}
C. Provenance and evidence: GET /v1/entries/{id}/provenance; GET /v1/chunks/{id}/provenance; GET /v1/sources/{id}; GET /v1/freshness
D. Capability and metadata discovery: GET /v1/capabilities; GET /v1/categories; GET /v1/tags; GET /v1/sources; GET /v1/vector-spaces; GET /v1/search-methods; GET /v1/schema
E. Statistics and export: GET /v1/stats; GET /v1/coverage; GET /v1/quality; GET /v1/export
F. Operational: GET /v1/health; GET /v1/ready; GET /v1/version
G. Standard routes: GET /openapi.json; GET /docs; GET /redoc; GET /metrics
The final endpoint catalogue must reflect actual database capabilities. Where a proposed endpoint is unsupported, document the reason and identify an appropriate existing retrieval alternative. Do not create new database structures or fabricate functionality to achieve the proposed endpoint count.

## 9. Existing search implementation
Reuse the existing retrieval algorithms documented in the handover. Preserve the existing: BM25 implementation. Search tokenisation. Query preprocessing. Embedding model. Vector distance metric. Candidate selection. Similarity thresholds. Hybrid fusion algorithm. Source priority weighting. Ranking behaviour.
Verify the exact retrieval configuration against the supplied reference implementation. Implement a shared search service used by all search endpoints. Expose supported retrieval parameters through validated API request schemas. Maintain existing retrieval behaviour as the default. Document any unavoidable differences.

## 10. Semantic and vector search
Reuse the existing compatible embedding representation. Handover reportedly identifies: BAAI/bge-small-en-v1.5; FastEmbed ONNX-Q variant; FastEmbed 0.9.1; 384-dimensional embeddings; Cosine distance; HNSW vector indexing. Verify these details before implementation.
Support: Text-based semantic queries. Direct compatible-vector queries. Similarity searches using existing stored embeddings. Metadata-filtered vector searches.
For text-based semantic retrieval, use the existing compatible query embedding implementation. Load the required embedding model efficiently and reuse it across requests. Validate vector dimensions, numeric values and embedding compatibility. Reject incompatible vectors. Do not replace the existing embedding model or regenerate stored document embeddings. If a required embedding dependency is unavailable, return an appropriate API error.

## 11. Hybrid search
Expose the existing hybrid retrieval implementation. Verify: BM25 candidate limits. Vector candidate limits. Similarity thresholds. Reciprocal Rank Fusion configuration. Source priority weighting. Result limits. Preserve the existing defaults.
Return actual available component scores: BM25 score. Vector distance or similarity. Hybrid score. Search rank. Document the meaning of each score. Do not represent retrieval scores as calibrated confidence probabilities. Do not introduce a replacement ranking algorithm.

## 12. Exact, phrase and technical retrieval
Deterministic exact and phrase retrieval using actual available fields and search functionality. Support retrieval by: Knowledge identifier. Document title. Source URL. CIP identifier. Technical identifier. Exact text. Technical phrase. Code fragment.
Use existing database functionality and simple deterministic queries. Clearly document the difference between exact field matching, substring matching and token-based phrase matching. Where technical code retrieval is based on text matching or heuristics, document that limitation.

## 13. Resource relationships and document reconstruction
Preserve existing database identifiers and relationships. Expose the actual relationship between: Entries. Documents. Groups. Parts. Chunks. Sources. Categories. Tags. Embeddings.
Implement document reconstruction using existing stored content and ordering information. Identify incomplete document groups. Do not silently represent incomplete documents as complete documents. Where chunk-level provenance is inherited from a parent document, clearly identify that relationship. Do not fabricate missing passage offsets, document versions or source metadata.

## 14. Shared API functionality
Filtering on actual available fields: Category. Tags. Knowledge type. Source. Source domain. Priority. Active status. Date ranges. Document identifier. Group identifier.
Pagination and sorting: Bounded result limits. Consistent pagination. Validated sorting fields. Deterministic ordering.
Field selection: supported combinations of Identifiers. Metadata. Content. Provenance. Search scores.
Batch retrieval: bounded retrieval of multiple entries, chunks or search requests; clear handling of missing records and partial results.
All parameters must be validated. Use shared implementations rather than duplicating filtering, pagination or response construction.

## 15. API response contracts
Consistent typed request and response schemas. Return actual available info: Entry identifier. Chunk identifier. Group identifier. Document title. Content. Source URL. Source type. Source domain. Category. Tags. Priority. Active status. Available timestamps. Search method. Search rank. Search scores. Provenance.
Use null values or documented availability indicators for missing information. Do not fabricate metadata.
Consistent error responses for: Invalid requests. Invalid authentication. Insufficient permissions. Missing resources. Unsupported retrieval methods. Invalid filters. Incompatible vectors. Database failures. Embedding failures. Query timeouts. Rate limits.

## 16. Knowledge capability coverage
Inspect the complete knowledge capability registry. Package reportedly identifies 66 capabilities; verify the actual count. Ensure every discovered capability is accounted for. For each: Capability identifier. Capability name. Actual database availability. Relevant database objects. Supported retrieval methods. Associated API endpoints. Associated response fields. Implementation status. Verification status. Known limitations.
Statuses such as: Implemented and verified. Implemented but unverified. Partially supported. Unpopulated. Unsupported. Unavailable.
Expose the supported capability catalogue through the capability discovery endpoint. Do not require one endpoint per database column or capability.
Generate: API_CAPABILITY_REGISTRY.json, API_CAPABILITY_COVERAGE.csv, CAPABILITY_COVERAGE_REPORT.md

## 17. Authentication and authorisation
Secure API key authentication. Scoped access to permitted knowledge collections and database instances. Inspect the access restrictions documented in the handover. Enforce server-side across every applicable endpoint: Direct resource retrieval. Search. Similarity retrieval. Batch retrieval. Metadata discovery. Statistics. Coverage. Export.
Do not trust client-supplied filters as authorisation evidence. Prevent restricted knowledge from appearing in unauthorised search results, metadata, counts or exports. Apply access restrictions during candidate retrieval wherever required. If reliable knowledge classification cannot be established, deny access to the affected records or collections. Use a dedicated read-only database account. Protect credentials and sensitive configuration.

## 18. Operational reliability
Configurable rate limiting. Request size limits. Search result limits. Batch size limits. Export limits. Database query timeouts. Bounded embedding concurrency. Structured application logging. Request identifiers. Consistent error handling. Health checks. Readiness checks. Graceful shutdown. Basic operational metrics.
Avoid logging API keys, complete knowledge documents or restricted search content. Expose basic request, error, latency and dependency metrics. Keep operational functionality lightweight.

## 19. OpenAPI documentation
Comprehensive OpenAPI 3.1. Every endpoint: Stable operationId. Clear operation name. Purpose. Request schema. Response schema. Parameter descriptions. Authentication requirements. Supported filters. Pagination requirements. Error responses. Representative request examples. Representative response examples. Known limitations. Provide Swagger UI and ReDoc, suitable for independent developers and automated consumers; Swagger UI should provide sufficient interactive testing.

## 20. Repository structure (suggested, adapt where necessary)
cardano-kb-api/ app/{main.py, api/, core/, database/, repositories/, schemas/, services/, security/}, tests/, scripts/, docs/, reports/, Dockerfile, docker-compose.yml, docker-compose.test.yml, pyproject.toml, .env.example, .gitignore, .dockerignore, README.md
Maintain separation between: API routing. Database connectivity. Database queries. Request and response schemas. Existing retrieval algorithms. Embedding dependencies. Authentication. Configuration. Avoid unnecessary abstraction layers and duplicated functionality.

## 21. Configuration and deployment
Environment-based config for: API host and port. Database connection. Database SSL settings. Pool. Query timeouts. API authentication. Knowledge access scopes. Embedding model configuration. Retrieval defaults. Request limits. Logging. Metrics.
Provide: Dockerfile. Docker Compose configuration. Development testing configuration. .env.example. Read-only database role setup instructions. Local deployment instructions.
Production API must connect to the existing ParadeDB database. Use placeholders for credentials. Do not commit production credentials, private knowledge fixtures or confidential handover contents to GitHub. Keep the development fixture separately accessible through an authorised local path. Independently deployable without changes to the existing knowledge application.

## 22. API testing and verification
Test every implemented endpoint: Successful retrieval. Request validation. Response schema validation. Authentication. Authorisation. Restricted knowledge isolation. Metadata filtering. Pagination. Sorting. Batch retrieval. Missing resources. Empty search results. Invalid search parameters. Incompatible vectors. Database errors. Embedding errors. Query timeouts. Rate limits.
Execute database integration tests against the restored development fixture. Mocked tests may supplement but must not replace actual database verification. Execute the supplied verified SQL query catalogue. Account for every supplied query and its corresponding API functionality.

## 23. Retrieval verification
Verify the API reproduces existing retrieval behaviour using the supplied baseline. Compare: BM25 results. Semantic results. Vector results. Hybrid results. Returned identifiers. Search ordering. Search scores. Metadata filters. Document reconstruction.
Verify embedding compatibility using actual model configuration and representative query embeddings. Record basic retrieval latency and API response times. Document any differences. Reuse supplied benchmark and parity fixtures where practical. Report benchmark limitations and unverified relevance judgments. Do not introduce new retrieval algorithms solely to improve benchmark scores.

## 24. GitHub repository
Prepare as independent Git repository `cardano-kb-api` including: source, dependency config, Docker config, automated tests, OpenAPI spec, API docs, config examples, deployment instructions, verification reports. Appropriate .gitignore.
Exclude: Credentials. API keys. Private DB connection details. Confidential knowledge data. Restricted DB exports. Unauthorised third-party content. Local model caches. Temporary dev files.
If GitHub publishing is unavailable, prepare the complete Git-ready repository and document the remaining steps. (User will push via Emergent's "Save to GitHub".)

## 25. Mandatory implementation report: IMPLEMENTATION_REPORT.md
Sections: Application (architecture, repo structure, stack, implemented functionality, reused functionality, dependencies). API coverage (proposed/implemented/verified endpoint counts, catalogue, unsupported endpoints, reasons, OpenAPI status). Database coverage (compatibility, schemas/tables, discovered/exposed/unsupported capabilities, verified SQL query count, fixture restoration status). Retrieval verification (BM25, vector, semantic, embedding compatibility, hybrid, parity, reconstruction, measured latency). Security (authn, authz, isolation, read-only DB, rate limiting, secrets, security test results). Deployment (Docker build status, local deployment status, config reqs, DB connection reqs, embedding deps, health/readiness). Engineering assessment (implemented, verified, incomplete, unverifiable, limitations, discovered problems, decisions without explicit guidance, remaining blockers).
Report actual measured results. Do not claim successful deployment, verification or testing without supporting evidence.

## 26. Mandatory deliverables
1. Complete standalone repository. 2. Source code. 3. OpenAPI 3.1 spec. 4. Swagger UI and ReDoc. 5. Docker deployment config. 6. Local deployment instructions. 7. Env config example. 8. Automated API and integration tests. 9. API_CAPABILITY_REGISTRY.json. 10. API_CAPABILITY_COVERAGE.csv. 11. CAPABILITY_COVERAGE_REPORT.md. 12. Endpoint verification report. 13. Database fixture restoration report. 14. Retrieval verification report. 15. IMPLEMENTATION_REPORT.md.

## 27. Acceptance criteria
Independent application; connects to existing ParadeDB; fixture restored and verified; all supported capabilities accessible via documented operations; BM25, vector, semantic, hybrid retrieval work correctly; resource retrieval and reconstruction work; metadata filtering and batch retrieval work; provenance accurate; authn/authz verified; restricted knowledge protected; every endpoint tested; OpenAPI accurate; Docker reproducible; independently deployable; all capabilities accounted for; limitations and blockers documented.

## Decisions made with user / defaults
- Build environment note: if Docker is not available in the pod, install ParadeDB/Postgres + pg_search + pgvector natively for the isolated dev DB, still provide Dockerfile/compose, and report honestly that the Docker build could not be executed here if so.
- Place the repository at /app/cardano-kb-api/. Existing /app/frontend is not part of scope; Swagger/ReDoc are the UI. Exposing the API via the preview URL (/api prefix routing) for browsing docs is fine.

## Round 2 — Docker optional (user request, verbatim)
"I dont want docker to be the only route for building we can make it optional later"
- Make a native (non-Docker) build/install/run path the primary, documented route (README, docs, scripts, IMPLEMENTATION_REPORT deployment section). Docker files remain as an optional route.
- Verify the native route end to end here and report actual results.
