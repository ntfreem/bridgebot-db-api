-- Least-privilege, read-only role for cardano-kb-api.
-- Review, replace <placeholders>, then run as a superuser ON THE KNOWLEDGE DATABASE. Production changes need approval;
-- this script was executed and verified only on the isolated development fixture (database kbfixture).
CREATE ROLE cardano_kb_api LOGIN PASSWORD '<strong-random-password>' CONNECTION LIMIT 20;
ALTER ROLE cardano_kb_api SET default_transaction_read_only = on;
ALTER ROLE cardano_kb_api SET statement_timeout = '5s';
ALTER ROLE cardano_kb_api SET idle_in_transaction_session_timeout = '10s';
REVOKE ALL ON DATABASE <database> FROM cardano_kb_api;
GRANT CONNECT ON DATABASE <database> TO cardano_kb_api;
GRANT USAGE ON SCHEMA public TO cardano_kb_api;
-- pg_search 0.27.0: USAGE on schema paradedb is sufficient for parse/score/phrase/term/match/snippet (verified on the fixture).
GRANT USAGE ON SCHEMA paradedb TO cardano_kb_api;
GRANT SELECT ON public.knowledge_sources_index, public.knowledge_chunks TO cardano_kb_api;
-- Deliberately NOT granted: public.ticket_agent_runs, cron.*, any write privilege, CREATE on any schema.
-- Verify afterwards (expect: SELECT works, writes fail with "read-only transaction" / "permission denied"):
--   SELECT has_table_privilege('cardano_kb_api','public.ticket_agent_runs','SELECT');  -- false (if the table exists)
