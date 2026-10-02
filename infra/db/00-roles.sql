-- © 2026 Alan John. All rights reserved.
-- ATLAS — proprietary and confidential.
-- Unauthorized copying or distribution of this file is prohibited.

-- Runs once when the local Postgres container is first created.
-- The migration user (POSTGRES_USER) owns every table; the app logs in as atlas_app,
-- which owns nothing and cannot bypass row-level security (ADR-0006).
CREATE ROLE atlas_app LOGIN PASSWORD 'atlas_app_local' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;

-- Pipelines and seeders write global (non-tenant) data as atlas_worker. The API role
-- atlas_app can only read global data, so no user-facing path can modify it.
CREATE ROLE atlas_worker LOGIN PASSWORD 'atlas_worker_local' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
