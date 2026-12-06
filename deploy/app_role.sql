-- Creates the restricted login the desktop app uses, AFTER `init-db` has created the tables.
-- (`setup-live` does all of this for you; this file is for doing it by hand.)
-- Run as the database owner:
--   psql "postgresql://ecl_owner@<host>/ecl_inventory" -v app_password="'<strong password>'" -f app_role.sql
--
-- The app login can read and write business data, but it cannot change the schema,
-- and the audit trail and stock ledger are append-only (no UPDATE / DELETE).

DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ecl_app') THEN
    CREATE ROLE ecl_app LOGIN;
  END IF;
END $$;
ALTER ROLE ecl_app PASSWORD :app_password;

DO $$
BEGIN
  EXECUTE format('GRANT CONNECT ON DATABASE %I TO ecl_app', current_database());
END $$;
GRANT USAGE ON SCHEMA public TO ecl_app;
REVOKE CREATE ON SCHEMA public FROM ecl_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO ecl_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO ecl_app;

-- Regulatory records are append-only for the application.
REVOKE UPDATE, DELETE, TRUNCATE ON audit_log, stock_movements FROM ecl_app;
