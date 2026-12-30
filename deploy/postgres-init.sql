-- Runs once, when the finance-db volume is first initialized (docker-entrypoint-initdb.d, via psql).
-- Roles: finance_api owns the ledger schema and is the only writer; finance_web may only read.
-- Passwords come from Docker secrets; nothing secret is in the environment or this file.
\set ON_ERROR_STOP on
-- /run/finance-secrets is filled by finance-db's entrypoint (compose.yml).
\set api_password `cat /run/finance-secrets/finance_db_api_password`
\set web_password `cat /run/finance-secrets/finance_db_web_password`
-- An unreadable file gives an empty password, which Postgres accepts with only a notice.
SELECT length(:'api_password') < 16 OR length(:'web_password') < 16 AS bad_password \gset
\if :bad_password
DO $$ BEGIN RAISE EXCEPTION 'The database password files are missing, unreadable or too short'; END $$;
\endif
CREATE ROLE finance_api LOGIN PASSWORD :'api_password';
CREATE ROLE finance_web LOGIN PASSWORD :'web_password';
CREATE DATABASE finance OWNER finance_api;
REVOKE ALL ON DATABASE finance FROM PUBLIC;
GRANT CONNECT ON DATABASE finance TO finance_api, finance_web;
\connect finance
ALTER SCHEMA public OWNER TO finance_api;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO finance_web;
ALTER DEFAULT PRIVILEGES FOR ROLE finance_api IN SCHEMA public GRANT SELECT ON TABLES TO finance_web;
ALTER ROLE finance_web SET default_transaction_read_only = on;
