# ADR-0001: Hosting target — Google Cloud Run + Cloud SQL (PostgreSQL + PostGIS)

- Status: Accepted, 2026-10-02
- Deciders: product owner, lead engineer

## Context
We need a containerized home for three deployables (web, api, worker), managed
PostgreSQL 16 with PostGIS, S3-compatible object storage, and local/staging/
production environments. Sign-in is Google OIDC. The team is one person; ops time
is the scarcest resource.

## Decision
- **Cloud Run** for `web`, `api` (scale-to-zero allowed in staging, min-instances 1
  in production) and `worker` (min-instances 1, CPU always allocated, no ingress).
- **Cloud SQL for PostgreSQL 16** with the PostGIS extension, private IP, automated
  backups + point-in-time recovery; a restore drill is part of Slice 9.
- **Cloud Storage** for raw artifacts and exports, accessed through the S3-compatible
  interface (HMAC keys) so code stays identical to local MinIO.
- **Secret Manager** for secrets, mounted as env vars.
- Region: `asia-south1` (Mumbai) for production — the owner is India-based and the
  US data is not latency-sensitive; revisit if US customers dominate.

## Consequences
- Everything is plain containers + Postgres + S3 API, so moving to Fly, Render, AWS
  (ECS + RDS) is a config change, not a rewrite.
- Cloud Run request timeouts (max 60 min) don't affect us: long pipeline runs live
  in the worker, not request handlers.
- Cloud SQL owner vs app role: the migration user owns tables; `atlas_app` is a
  separate login (ADR-0006). Cloud SQL supports this.
