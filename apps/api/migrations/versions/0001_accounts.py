# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Accounts: users, organizations, memberships, invitations, plans, subscriptions,
usage, API keys, audit log, sessions, auth flows, rate limits. RLS on org-scoped tables.

See docs/SCHEMA.md (Accounts) and ADR-0006.
"""

from __future__ import annotations

from alembic import op

revision = "0001"
down_revision = None

ORG_SCOPED = ("invitations", "subscriptions", "usage_events", "api_keys")

UPGRADE = r"""
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'atlas_app') THEN
    RAISE EXCEPTION 'role atlas_app must exist before migrating (see infra/db/00-roles.sql)';
  END IF;
END $$;

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS citext;

-- Transaction-local tenant context, set by the app with set_config(..., true).
CREATE FUNCTION atlas_current_org() RETURNS uuid LANGUAGE sql STABLE AS
  $$ SELECT nullif(current_setting('app.org_id', true), '')::uuid $$;
CREATE FUNCTION atlas_current_user() RETURNS uuid LANGUAGE sql STABLE AS
  $$ SELECT nullif(current_setting('app.user_id', true), '')::uuid $$;

CREATE TABLE users (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  auth_provider  text NOT NULL,
  auth_subject   text NOT NULL,
  email          citext NOT NULL,
  name           text NOT NULL DEFAULT '',
  avatar_url     text,
  is_operator    boolean NOT NULL DEFAULT false,
  created_at     timestamptz NOT NULL DEFAULT now(),
  last_login_at  timestamptz,
  deleted_at     timestamptz,
  UNIQUE (auth_provider, auth_subject)
);
CREATE INDEX users_email_idx ON users (email);

CREATE TABLE plans (
  id            text PRIMARY KEY,
  name          text NOT NULL,
  entitlements  jsonb NOT NULL,
  is_public     boolean NOT NULL DEFAULT true,
  created_at    timestamptz NOT NULL DEFAULT now()
);

-- Plans are data (Part 3). Shape validated by atlas_core.entitlements.PlanEntitlements.
-- null limit = unlimited; history_years null = full history.
INSERT INTO plans (id, name, entitlements) VALUES
 ('free', 'Free', '{"seats": 3, "watchlists": 3, "alert_rules": 0,
   "ai_questions_per_month": 20, "history_years": 2, "exports": false,
   "api_access": false, "mcp_access": false, "licence_tiers": ["A"]}'),
 ('team', 'Team', '{"seats": 15, "watchlists": 50, "alert_rules": 100,
   "ai_questions_per_month": 500, "history_years": null, "exports": true,
   "api_access": true, "mcp_access": true, "licence_tiers": ["A"]}'),
 ('enterprise', 'Enterprise', '{"seats": null, "watchlists": null, "alert_rules": null,
   "ai_questions_per_month": null, "history_years": null, "exports": true,
   "api_access": true, "mcp_access": true, "licence_tiers": ["A", "B"]}');

CREATE TABLE organizations (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name              text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 120),
  primary_domain    citext,
  auto_join_domain  boolean NOT NULL DEFAULT false,
  created_by        uuid REFERENCES users (id) ON DELETE SET NULL,
  created_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE memberships (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id      uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  user_id     uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  role        text NOT NULL CHECK (role IN ('owner', 'admin', 'analyst', 'viewer')),
  created_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, user_id)
);
CREATE INDEX memberships_user_idx ON memberships (user_id);

CREATE TABLE invitations (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id       uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  email        citext NOT NULL,
  role         text NOT NULL CHECK (role IN ('admin', 'analyst', 'viewer')),
  invited_by   uuid REFERENCES users (id) ON DELETE SET NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  expires_at   timestamptz NOT NULL,
  accepted_at  timestamptz,
  accepted_by  uuid REFERENCES users (id) ON DELETE SET NULL,
  revoked_at   timestamptz
);
CREATE UNIQUE INDEX invitations_pending_uq ON invitations (org_id, email)
  WHERE accepted_at IS NULL AND revoked_at IS NULL;
CREATE INDEX invitations_email_idx ON invitations (email);

CREATE TABLE subscriptions (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id        uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  plan_id       text NOT NULL REFERENCES plans (id),
  status        text NOT NULL CHECK (status IN ('active', 'trialing', 'past_due', 'canceled')),
  provider      text NOT NULL DEFAULT 'none',
  provider_ref  text,
  started_at    timestamptz NOT NULL DEFAULT now(),
  ended_at      timestamptz
);
CREATE UNIQUE INDEX subscriptions_one_live_uq ON subscriptions (org_id)
  WHERE status IN ('active', 'trialing', 'past_due');

CREATE TABLE api_keys (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id        uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  name          text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 80),
  prefix        text NOT NULL,
  key_hash      bytea NOT NULL UNIQUE,
  scopes        text[] NOT NULL,
  created_by    uuid REFERENCES users (id) ON DELETE SET NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  last_used_at  timestamptz,
  revoked_at    timestamptz
);
CREATE INDEX api_keys_org_idx ON api_keys (org_id);

CREATE TABLE usage_events (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org_id       uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  user_id      uuid,
  api_key_id   uuid,
  kind         text NOT NULL
               CHECK (kind IN ('ai_question', 'alert_delivery', 'export', 'api_call', 'mcp_call')),
  quantity     integer NOT NULL DEFAULT 1 CHECK (quantity > 0),
  occurred_at  timestamptz NOT NULL DEFAULT now(),
  metadata     jsonb NOT NULL DEFAULT '{}'
);
CREATE INDEX usage_events_org_kind_time_idx ON usage_events (org_id, kind, occurred_at);

-- No foreign key on org_id: the audit trail must outlive a deleted organization.
CREATE TABLE audit_log (
  id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org_id            uuid,
  actor_user_id     uuid,
  actor_api_key_id  uuid,
  action            text NOT NULL,
  target_type       text,
  target_id         text,
  metadata          jsonb NOT NULL DEFAULT '{}',
  ip                inet,
  user_agent        text,
  occurred_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audit_log_org_idx ON audit_log (org_id, id DESC);

CREATE FUNCTION atlas_audit_log_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'audit_log is append-only';
END $$;
CREATE TRIGGER audit_log_no_update BEFORE UPDATE OR DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION atlas_audit_log_append_only();
CREATE TRIGGER audit_log_no_truncate BEFORE TRUNCATE ON audit_log
  FOR EACH STATEMENT EXECUTE FUNCTION atlas_audit_log_append_only();

CREATE TABLE sessions (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  token_hash    bytea NOT NULL UNIQUE,
  user_id       uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  org_id        uuid REFERENCES organizations (id) ON DELETE SET NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  expires_at    timestamptz NOT NULL,
  last_seen_at  timestamptz NOT NULL DEFAULT now(),
  revoked_at    timestamptz,
  ip            inet,
  user_agent    text
);
CREATE INDEX sessions_user_idx ON sessions (user_id);

CREATE TABLE auth_flows (
  state_hash      bytea PRIMARY KEY,
  provider        text NOT NULL,
  code_verifier   text NOT NULL,
  nonce           text NOT NULL,
  redirect_after  text NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  expires_at      timestamptz NOT NULL
);

CREATE TABLE rate_limit_counters (
  key           text NOT NULL,
  window_start  timestamptz NOT NULL,
  count         integer NOT NULL,
  PRIMARY KEY (key, window_start)
);

-- ---------------------------------------------------------------- row-level security
-- ENABLED (not FORCED): atlas_app is never the owner, so policies always apply to it,
-- while the SECURITY DEFINER lookups below (owned by the migration role) can do their
-- narrow pre-tenant reads.
ALTER TABLE organizations ENABLE ROW LEVEL SECURITY;
CREATE POLICY organizations_read ON organizations FOR SELECT USING (
  id = atlas_current_org()
  OR EXISTS (SELECT 1 FROM memberships m
             WHERE m.org_id = organizations.id AND m.user_id = atlas_current_user()));
CREATE POLICY organizations_write ON organizations FOR INSERT WITH CHECK (id = atlas_current_org());
CREATE POLICY organizations_update ON organizations FOR UPDATE
  USING (id = atlas_current_org()) WITH CHECK (id = atlas_current_org());
CREATE POLICY organizations_delete ON organizations FOR DELETE USING (id = atlas_current_org());

ALTER TABLE memberships ENABLE ROW LEVEL SECURITY;
CREATE POLICY memberships_read ON memberships FOR SELECT
  USING (org_id = atlas_current_org() OR user_id = atlas_current_user());
CREATE POLICY memberships_insert ON memberships FOR INSERT WITH CHECK (org_id = atlas_current_org());
CREATE POLICY memberships_update ON memberships FOR UPDATE
  USING (org_id = atlas_current_org()) WITH CHECK (org_id = atlas_current_org());
CREATE POLICY memberships_delete ON memberships FOR DELETE USING (org_id = atlas_current_org());

ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY;
CREATE POLICY audit_log_read ON audit_log FOR SELECT USING (org_id = atlas_current_org());
CREATE POLICY audit_log_insert ON audit_log FOR INSERT
  WITH CHECK (org_id IS NULL OR org_id = atlas_current_org());

-- ------------------------------------------------- pre-tenant lookups (SECURITY DEFINER)
CREATE FUNCTION atlas_resolve_api_key(p_hash bytea)
RETURNS TABLE (id uuid, org_id uuid, scopes text[])
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  UPDATE api_keys k SET last_used_at = now()
   WHERE k.key_hash = p_hash AND k.revoked_at IS NULL
  RETURNING k.id, k.org_id, k.scopes
$$;

CREATE FUNCTION atlas_invitations_for_email(p_email citext)
RETURNS TABLE (id uuid, org_id uuid, role text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT i.id, i.org_id, i.role FROM invitations i
   WHERE i.email = p_email AND i.accepted_at IS NULL AND i.revoked_at IS NULL
     AND i.expires_at > now()
   ORDER BY i.created_at
$$;

CREATE FUNCTION atlas_auto_join_org(p_domain citext)
RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT o.id FROM organizations o
   WHERE o.primary_domain = p_domain AND o.auto_join_domain
   ORDER BY o.created_at LIMIT 1
$$;

REVOKE ALL ON FUNCTION atlas_resolve_api_key(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION atlas_invitations_for_email(citext) FROM PUBLIC;
REVOKE ALL ON FUNCTION atlas_auto_join_org(citext) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION atlas_resolve_api_key(bytea) TO atlas_app;
GRANT EXECUTE ON FUNCTION atlas_invitations_for_email(citext) TO atlas_app;
GRANT EXECUTE ON FUNCTION atlas_auto_join_org(citext) TO atlas_app;

-- ------------------------------------------------------------------------- grants
GRANT USAGE ON SCHEMA public TO atlas_app;
GRANT SELECT ON alembic_version TO atlas_app;
GRANT SELECT ON plans TO atlas_app;
GRANT SELECT, INSERT, UPDATE ON users TO atlas_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON organizations, memberships, invitations, api_keys,
  sessions, auth_flows, rate_limit_counters TO atlas_app;
GRANT SELECT, INSERT, UPDATE ON subscriptions TO atlas_app;
-- Append-only: no UPDATE or DELETE.
GRANT SELECT, INSERT ON usage_events, audit_log TO atlas_app;
"""

DOWNGRADE = r"""
DROP TABLE IF EXISTS rate_limit_counters, auth_flows, sessions, audit_log, usage_events,
  api_keys, subscriptions, invitations, memberships, organizations, plans, users CASCADE;
DROP FUNCTION IF EXISTS atlas_resolve_api_key(bytea), atlas_invitations_for_email(citext),
  atlas_auto_join_org(citext), atlas_audit_log_append_only(), atlas_current_org(),
  atlas_current_user();
"""


def upgrade() -> None:
    op.execute(UPGRADE)
    for table in ORG_SCOPED:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_tenant ON {table} FOR ALL "
            "USING (org_id = atlas_current_org()) WITH CHECK (org_id = atlas_current_org())"
        )


def downgrade() -> None:
    op.execute(DOWNGRADE)
