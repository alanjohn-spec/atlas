# ADR-0007: Platform operator role for global data administration

- Status: Accepted, 2026-10-02

## Context
Part 2 lists an Admin area (pipelines, runs, quarantine, source configuration,
licence records, users). Part 3 defines organization roles (owner, admin, analyst,
viewer). But pipelines, licences and observations are **global** — shared by every
customer. An org "admin" at a customer must never be able to re-run a pipeline or
edit a licence record that affects other customers.

## Decision
- A separate, platform-level flag `users.is_operator` marks ATLAS staff.
- It is set from configuration (`ATLAS_OPERATORS`, comma-separated emails) at sign-in,
  never from the API, and every change is audited.
- Admin endpoints (`/admin/*`) require `is_operator`; org roles never grant them.
- The Admin UI entry appears only for operators.

## Consequences
The org role matrix stays customer-facing and simple; operator actions are audited
separately (`audit_log.org_id` null, `action` prefixed `operator.`).
