-- =============================================================================
-- HashMind: Create restricted application database user
-- =============================================================================
-- This script creates a restricted PostgreSQL user for application runtime.
-- The superuser (POSTGRES_USER) is kept for Alembic migrations only.
--
-- Usage (existing server):
--   docker exec -i hashmind-postgres psql -U hashmind -d hashmind < scripts/pg_init_app_user.sql
--
-- For new deployments: mounted to /docker-entrypoint-initdb.d/ automatically.
-- =============================================================================

-- Create app role if not exists (idempotent)
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'hashmind_app') THEN
        CREATE ROLE hashmind_app WITH LOGIN PASSWORD 'CHANGE_ME_IN_PRODUCTION';
    END IF;
END
$$;

-- Grant connect
GRANT CONNECT ON DATABASE hashmind TO hashmind_app;

-- Grant schema usage
GRANT USAGE ON SCHEMA public TO hashmind_app;

-- Grant DML on all existing tables (SELECT, INSERT, UPDATE, DELETE — no DDL)
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO hashmind_app;

-- Grant sequence usage (for SERIAL/BIGSERIAL auto-increment)
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO hashmind_app;

-- Apply to future tables/sequences created by the admin user
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO hashmind_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO hashmind_app;
