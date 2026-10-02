# ADR-0008: Global data is written only by the atlas_worker role

- Status: Accepted, 2026-10-02

## Context
Global data (entities, licences, metrics, and later series and observations) is
shared by every customer. Foundry's rule is that user paths are read-only. If the
API's database role could write global data, a bug in any endpoint could change
what every customer sees.

## Decision
- A separate login role, `atlas_worker`, owns no tables but has
  INSERT/UPDATE/DELETE on global tables. Pipelines, seeders and the job worker
  connect as this role (`ATLAS_WORKER_DATABASE_URL`).
- The API role `atlas_app` has SELECT only on global data. An integration test
  proves an UPDATE from `atlas_app` is refused.
- The closure-table trigger runs as SECURITY DEFINER with a pinned search_path,
  so the worker never needs direct write access to `entity_hierarchy`.
- "Refresh now" in the admin UI will enqueue a job (a row the API may insert),
  and the worker carries it out. The API never writes observations itself.

## Consequences
One more credential to manage. In exchange, a compromised or buggy API process
cannot corrupt shared data.
