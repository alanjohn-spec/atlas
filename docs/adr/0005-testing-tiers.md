# ADR-0005: Two test tiers — offline unit tests and PostGIS integration tests

- Status: Accepted, 2026-10-02

## Context
Foundry's rule is "no live LLM, network, or database in tests" so the suite stays
fast and always gets run. ATLAS's most important guarantees are database
behaviours: row-level security, append-only audit logs, atomic publish, vintages,
point-in-time queries, PostGIS radius/containment. Mocking those would test the
mock.

## Decision
- **Unit tier** (`tests/unit`, marker none): pure functions and services with fakes.
  No DB, no network, no LLM. Must run in seconds.
- **Integration tier** (`tests/integration`, marker `integration`): runs against a
  real throwaway PostGIS database. Each test session creates a fresh database,
  runs Alembic to head, and connects as the non-owner `atlas_app` role so RLS is
  actually exercised. Network to third-party sources is never used: adapters are
  tested against recorded fixtures.
- **Gate tier** (`tests/gates`): deterministic coverage gates (every route has a
  permission, every dataset a complete licence, etc.). Runs in the unit tier.
- `make test` runs all three (starting the compose DB if needed); `make test-unit`
  runs only the offline tier. CI runs everything with a PostGIS service container.
- LLM: never live in tests. A deterministic fake provider is the default; real
  providers are behind the seam and need explicit product-owner approval.

## Consequences
Integration tests take longer than pure unit tests; they stay worth running because
they are the only proof of tenant isolation.
