# Pipeline architecture

This implements Part 5. It is built in Slice 2 and proven generic in Slice 3.

## Shape

```
dataset config (YAML, validated)  ─┐
adapter (Python Protocol)          ├─► Runner ─► Plan ─► Extract ─► Validate ─► Normalize
                                   │                     │ (raw artifact,
licence record (DB, required)     ─┘                     │  content-hashed;
                                                         │  same hash ⇒ "no change", stop)
        ─► Resolve ─► Quality checks ─► Stage ─► Diff ─► Publish (one transaction)
        ─► Derive (affected series only) ─► Record (run metrics, freshness, lineage)
```

The **Runner** is the only code that knows the stage order. It lives in
`atlas_core/pipelines/framework/` and never imports an adapter by name. Adapters
are discovered through the `adapter:` key in the dataset config
(`module:Class`). Adding a dataset means adding one adapter (or reusing one) and
one YAML file.

## Adapter contract

```python
class Adapter(Protocol):
    def describe(
        self,
    ) -> SourceDescription: ...  # metadata, licence ref, attribution, cadence, geography
    def schema(self) -> RawSchema: ...  # expected fields, for drift detection
    def extract(self, window: Window) -> Iterator[RawPayload]: ...
    def to_canonical(self, raw: RawRecord) -> Iterator[CanonicalRow]: ...
```

`CanonicalRow` is a Pydantic model: source_series_key, source_entity_key,
period_start, period_end, value, original_unit, and optional geometry and
attributes. Everything source-specific stays in the adapter or its config.

Adapters come in three kinds, as base classes adapters inherit from:

- **API:** httpx with pagination, per-source rate limiting, key from the
  environment, retries with exponential backoff and jitter, and a circuit breaker.
- **File:** CSV, XLSX, and PDF tables where an official file exists. Files are
  downloaded and kept as the raw artifact.
- **Feed.**

## Dataset config (one YAML per dataset)

```yaml
id: eia_weekly_petroleum_stocks
adapter: atlas_core.pipelines.adapters.energy.eia:EiaSeriesAdapter
source: eia
licence: eia_public_domain          # must match a complete licence_record or the publish gate blocks
country: US                         # country is a field, never a folder
cadence: weekly
freshness: { expected_every_days: 7, late_after_days: 9, stale_after_days: 21 }
schedule: "0 18 * * WED"
entity_mapping: { by: external_id, scheme: eia_duoarea }
series:
  - source_key: "PET.WCESTUS1.W"
    metric: crude_stocks_commercial
    entity: { external_id: "NUS" }
    unit: { original: kbbl, canonical: bbl }
quality:
  range: { min: 0 }
  max_null_rate: 0.0
  spike_sigma: 8
  row_count_drop_pct: 50
```

## Storage and identity

- **Raw artifacts** are stored in S3/MinIO under `raw/{dataset}/{sha256}`. The
  `raw_artifacts` table holds the hash, size, source URL, retrieval time and run.
  They are immutable.
- **Observations** follow a vintage model: a change to a published value inserts
  `revision + 1` and flips `is_current`. Nothing is overwritten.
  `observations_current` is the latest vintage, and point-in-time reads filter on
  `known_at <= :as_of`.
- **Staging** is per run: `observations_staging` is an unlogged table keyed by
  run_id. The diff classifies each row as new, revised, unchanged or rejected.
  Publish is one transaction that inserts new rows and revisions, and refreshes
  the rollups.
- **Lineage:** each observation records `pipeline_run_id` and `raw_record_id`, a
  pointer into the raw artifact (artifact hash plus record locator).

## Operations

- CLI: `atlas pipeline run <id> [--dry-run]`,
  `atlas pipeline backfill <id> --from --to`, `atlas pipeline reprocess <run_id>`.
- Admin API: `POST /admin/pipelines/{id}/runs` enqueues on the Postgres queue
  ([ADR-0002](adr/0002-orchestration.md)).
- A Postgres advisory lock keyed on the dataset ensures one concurrent run per
  dataset.
- Each run writes `pipeline_runs` and one `pipeline_run_steps` row per stage, with
  counts, duration and errors. Logs are structured JSON with `run_id` and
  `dataset_id`.
- Freshness status (Fresh, Late, Stale, Failed) is computed from the config's
  thresholds and the last successful publish.

## Gate for Slice 3

PPAC, JODI, World Bank and Treasury must land with **zero diff** under
`atlas_core/pipelines/framework/` and in the canonical schema migrations. The
Slice 3 report includes `git diff --stat` for those paths as proof.

## As built (Slice 2, 2026-10-02)

| Piece | Where |
|---|---|
| Adapter contract | `atlas_core/pipelines/framework/contracts.py`. Adds `parse(payload) -> RawRecord` between extract and canonical, so each record keeps a locator into its artifact. |
| Dataset config | `atlas_core/pipelines/configs/*.yaml`, validated by `dataset_config.py`, and cross-checked against reference data by a gate test |
| Runner | `framework/runner.py`: 9 stages, advisory lock, a step row per stage, quarantine with reasons, atomic publish of vintages |
| "No change" | Every payload's SHA-256 was already part of a **succeeded** run that used the **same dataset config** (`pipeline_runs.config_sha256`, migration 0004). A failed run's bytes are always retried, and a config change (a new series, a mapping fix) is applied even when the source bytes are identical. |
| Reprocess | `atlas pipeline reprocess <id>` re-reads the stored artifacts of the last successful fetch and runs validate through publish, without calling the source |
| Incremental window | From the latest stored period minus a lookback (14 days daily, 8 weeks weekly, 6 months monthly) to catch revisions |
| Raw store | `LocalRawStore` (content-addressed, files made read-only) behind the `RawStore` interface. A GCS store plugs in at deployment. |
| Queue and schedule | `pipeline_jobs` and `atlas worker` (ADR-0002 amendment) |
| Licence gate | `datasets_visible` view: a dataset's own licence record must be complete and allow display, or the dataset is labelled demo |
| Point in time | `observations_as_of(series, timestamp)` |
| Lineage | `GET /series/{id}/observations/{period}/lineage`: value and original value and unit, run, code version, artifact SHA-256, source URL, locator, all revisions |
| Derive | Recorded as "skipped" until signals exist (Slice 5) |

CLI: `atlas pipeline list | run <id> [--dry-run] | backfill <id> --from D [--to D]`, and
`atlas worker`.
