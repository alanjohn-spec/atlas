# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The pipeline platform on real PostGIS (Part 9, Slice 2 gate): first load, idempotent
re-run, revisions as new vintages, point-in-time reads, quality failures publish nothing,
dry runs write nothing, quarantine, one run at a time, the licence gate, and the job queue."""

from __future__ import annotations

import asyncio
import json
import stat
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import text

from atlas_core.db.engine import Database
from atlas_core.ontology.entities_write import EntityWrite, upsert_entity
from atlas_core.ontology.reference import load
from atlas_core.ontology.seed_reference import seed_reference
from atlas_core.ontology.units import registry
from atlas_core.pipelines.framework.contracts import (
    CanonicalRow,
    FieldSpec,
    RawPayload,
    RawRecord,
    RawSchema,
    RunMode,
    SourceDescription,
    Window,
)
from atlas_core.pipelines.framework.dataset_config import DatasetConfig
from atlas_core.pipelines.framework.raw_store import LocalRawStore
from atlas_core.pipelines.framework.runner import AlreadyRunningError, Runner, RunStatus
from atlas_core.pipelines.service import process_next_job
from tests.integration.conftest import ScratchDatabase, owner_sql, set_plan, sign_in

D0 = date(2026, 1, 2)


class FakeSource:
    """An in-memory source whose data each test can change between runs."""

    def __init__(self) -> None:
        self.points: dict[str, list[tuple[date, float | None]]] = {}
        self.drop_field = False
        self.delay = 0.0


class FakeAdapter:
    def __init__(self, config: DatasetConfig, source: FakeSource) -> None:
        self.config = config
        self.source = source

    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="Tests",
            licence_id=self.config.licence,
            attribution="Tests",
            cadence="weekly",
            geography=[],
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="series", type="str"),
                FieldSpec(name="period", type="date"),
                FieldSpec(name="value", type="number"),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        if self.source.delay:
            await asyncio.sleep(self.source.delay)
        for key, points in sorted(self.source.points.items()):
            rows = [{"series": key, "period": p.isoformat(), "value": v} for p, v in points]
            if self.source.drop_field:
                rows = [{k: v for k, v in r.items() if k != "value"} for r in rows]
            yield RawPayload(
                content=json.dumps(rows, sort_keys=True).encode(),
                content_type="application/json",
                source_url=f"test://{key}",
                retrieved_at=datetime.now(UTC),
                label=key,
            )

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        for i, row in enumerate(json.loads(payload.content)):
            yield RawRecord(data=row, locator=f"[{i}]")

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        period = date.fromisoformat(record.data["period"])
        mapping = self.config.mapping(record.data["series"])
        yield CanonicalRow(
            source_series_key=record.data["series"],
            period_start=period,
            period_end=period + timedelta(days=6),
            value=record.data["value"],
            original_unit=mapping.original_unit if mapping else "kbbl",
        )


def make_config(
    dataset_id: str,
    *,
    licence: str = "atlas-demo",
    is_demo: bool = True,
    extra_series: list[dict[str, Any]] | None = None,
    quarantine_limit: float = 0.05,
) -> DatasetConfig:
    return DatasetConfig.model_validate(
        {
            "id": dataset_id,
            "name": f"Test {dataset_id}",
            "adapter": "atlas_core.pipelines.adapters.demo.synthetic:SyntheticAdapter",
            "source": "atlas_demo",
            "licence": licence,
            "country": None,
            "is_demo": is_demo,
            "cadence": "weekly",
            "frequency": "weekly",
            "schedule": "0 18 * * 3",
            "freshness": {"expected_every_days": 7, "late_after_days": 9, "stale_after_days": 21},
            "series": [
                {
                    "source_key": "STOCKS",
                    "metric": "crude_stocks_commercial",
                    "name": "Stocks",
                    "entity": {"scheme": "test_scheme", "value": "pipeland"},
                    "original_unit": "kbbl",
                },
                {
                    "source_key": "IMPORTS",
                    "metric": "crude_imports_rate",
                    "name": "Imports",
                    "entity": {"scheme": "test_scheme", "value": "pipeland"},
                    "original_unit": "Mbbl_d",
                },
                *(extra_series or []),
            ],
            "quality": {
                "min_value": 0,
                "max_value": 1_000_000,
                "max_null_rate": 0,
                "max_quarantine_rate": quarantine_limit,
            },
        }
    )


def weekly(n: int, base: float, step: float = 1.0) -> list[tuple[date, float | None]]:
    return [(D0 + timedelta(weeks=i), base + step * i) for i in range(n)]


@pytest.fixture(scope="module")
async def platform(
    test_database: ScratchDatabase, tmp_path_factory: pytest.TempPathFactory
) -> AsyncIterator[tuple[Database, Path]]:
    database = Database(test_database.worker_url)
    async with database.sessions() as db, db.begin():
        await seed_reference(db, load())
        await upsert_entity(
            db,
            EntityWrite(
                source_id="atlas_demo",
                natural_key="pipeland",
                type_id="country",
                name="Pipeland",
                external_ids=[("test_scheme", "pipeland")],
            ),
        )
    yield database, tmp_path_factory.mktemp("raw")
    await database.dispose()


def runner_for(platform: tuple[Database, Path], source: FakeSource) -> Runner:
    database, raw = platform
    return Runner(
        database=database,
        store=LocalRawStore(raw),
        reference=load(),
        units=registry(),
        adapter_factory=lambda c: FakeAdapter(c, source),
    )


async def current(db: Database, dataset: str) -> dict[tuple[str, date], tuple[float | None, int]]:
    async with db.sessions() as s:
        rows = (
            await s.execute(
                text(
                    "SELECT x.source_key, o.period_start, o.value, o.revision "
                    "FROM observations_current o "
                    "JOIN series x ON x.id = o.series_id WHERE x.dataset_id = :d"
                ),
                {"d": dataset},
            )
        ).all()
    return {(k, p): (v, r) for k, p, v, r in rows}


async def test_first_load_rerun_and_revision(platform: tuple[Database, Path]) -> None:
    source = FakeSource()
    source.points = {"STOCKS": weekly(8, 400_000, 500), "IMPORTS": weekly(8, 6.2, 0.1)}
    runner = runner_for(platform, source)
    cfg = make_config("t_lifecycle")

    first = await runner.run(cfg)
    assert first.status is RunStatus.SUCCEEDED
    assert first.counts["new"] == 16
    data = await current(platform[0], "t_lifecycle")
    # Imports arrive in million b/d and are stored in the metric's unit (thousand b/d).
    value, revision = data[("IMPORTS", D0)]
    assert value == pytest.approx(6200.0)
    assert revision == 0
    files = list(platform[1].rglob("*"))
    assert any(f.is_file() and not f.stat().st_mode & stat.S_IWUSR for f in files)

    again = await runner.run(cfg)
    assert again.status is RunStatus.NO_CHANGE
    assert await current(platform[0], "t_lifecycle") == data

    before_revision = datetime.now(UTC)
    await asyncio.sleep(0.01)
    source.points["STOCKS"][3] = (source.points["STOCKS"][3][0], 401_999.0)
    revised = await runner_for(platform, source).run(cfg)
    assert revised.status is RunStatus.SUCCEEDED
    assert revised.counts["revised"] == 1
    assert revised.counts["new"] == 0
    after = await current(platform[0], "t_lifecycle")
    period = D0 + timedelta(weeks=3)
    assert after[("STOCKS", period)] == (401_999.0, 1)

    async with platform[0].sessions() as s:
        sid = await s.scalar(
            text("SELECT id FROM series WHERE dataset_id = 't_lifecycle' AND source_key = 'STOCKS'")
        )
        as_known = (
            await s.execute(
                text("SELECT value FROM observations_as_of(:s, :t) WHERE period_start = :p"),
                {"s": sid, "t": before_revision, "p": period},
            )
        ).scalar_one()
        vintages = (
            await s.execute(
                text(
                    "SELECT revision, is_current FROM observations "
                    "WHERE series_id = :s AND period_start = :p "
                    "ORDER BY revision"
                ),
                {"s": sid, "p": period},
            )
        ).all()
    assert as_known == 401_500.0  # what we knew before the revision
    assert [tuple(v) for v in vintages] == [(0, False), (1, True)]


async def test_failing_quality_publishes_nothing(platform: tuple[Database, Path]) -> None:
    source = FakeSource()
    source.points = {"STOCKS": weekly(5, 400_000), "IMPORTS": weekly(5, 6.0)}
    source.points["STOCKS"][2] = (source.points["STOCKS"][2][0], -50.0)  # impossible stock
    report = await runner_for(platform, source).run(make_config("t_quality"))
    assert report.status is RunStatus.FAILED
    assert "range" in (report.error or "")
    assert await current(platform[0], "t_quality") == {}
    async with platform[0].sessions() as s:
        steps: dict[str, str] = dict(
            (
                await s.execute(
                    text("SELECT step, status FROM pipeline_run_steps WHERE run_id = :r"),
                    {"r": report.run_id},
                )
            ).all()
        )
        checks: dict[str, bool] = dict(
            (
                await s.execute(
                    text("SELECT name, passed FROM quality_check_results WHERE run_id = :r"),
                    {"r": report.run_id},
                )
            ).all()
        )
    assert steps["quality"] == "failed"
    assert "publish" not in steps
    assert checks["range"] is False


async def test_dry_run_writes_nothing(platform: tuple[Database, Path]) -> None:
    source = FakeSource()
    source.points = {"STOCKS": weekly(4, 400_000), "IMPORTS": weekly(4, 6.0)}
    report = await runner_for(platform, source).run(make_config("t_dry"), dry_run=True)
    assert report.status is RunStatus.DRY_RUN
    assert report.counts["new"] == 8
    assert report.samples
    assert await current(platform[0], "t_dry") == {}
    async with platform[0].sessions() as s:
        assert await s.scalar(text("SELECT count(*) FROM series WHERE dataset_id = 't_dry'")) == 0
        assert (
            await s.scalar(text("SELECT count(*) FROM raw_artifacts WHERE dataset_id = 't_dry'"))
            == 0
        )


async def test_unusable_rows_are_quarantined_with_a_reason(platform: tuple[Database, Path]) -> None:
    source = FakeSource()
    source.points = {
        "STOCKS": weekly(3, 400_000),
        "IMPORTS": weekly(3, 6.0),
        "SURPRISE": weekly(2, 1.0),
        "GHOST": weekly(2, 5.0),
    }
    cfg = make_config(
        "t_quarantine",
        quarantine_limit=0.5,  # this test is about quarantine itself
        extra_series=[
            {
                "source_key": "GHOST",
                "metric": "crude_stocks_commercial",
                "name": "Ghost",
                "entity": {"scheme": "test_scheme", "value": "atlantis"},
                "original_unit": "kbbl",
            }
        ],
    )
    report = await runner_for(platform, source).run(cfg)
    assert report.status is RunStatus.SUCCEEDED
    assert report.counts["new"] == 6
    assert report.counts["quarantined"] == 4
    async with platform[0].sessions() as s:
        reasons = sorted(
            (
                await s.scalars(
                    text("SELECT DISTINCT reason FROM quarantined_records WHERE run_id = :r"),
                    {"r": report.run_id},
                )
            ).all()
        )
    assert reasons == ["entity could not be resolved", "series not in the dataset config"]


async def test_schema_drift_fails_validation(platform: tuple[Database, Path]) -> None:
    source = FakeSource()
    source.points = {"STOCKS": weekly(3, 400_000)}
    source.drop_field = True
    report = await runner_for(platform, source).run(make_config("t_drift"))
    assert report.status is RunStatus.FAILED
    assert "required fields missing" in (report.error or "")


async def test_one_run_per_dataset_at_a_time(platform: tuple[Database, Path]) -> None:
    source = FakeSource()
    source.points = {"STOCKS": weekly(3, 400_000), "IMPORTS": weekly(3, 6.0)}
    source.delay = 0.5
    cfg = make_config("t_lock")
    results = await asyncio.gather(
        runner_for(platform, source).run(cfg),
        runner_for(platform, source).run(cfg),
        return_exceptions=True,
    )
    assert sum(isinstance(r, AlreadyRunningError) for r in results) == 1


async def test_licence_gate_and_operator_queue(
    platform: tuple[Database, Path], app: FastAPI, test_database: ScratchDatabase
) -> None:
    async with platform[0].sessions() as s, s.begin():
        await s.execute(
            text(
                "INSERT INTO licence_records (id, name) "
                "VALUES ('t-unreviewed', 'Unreviewed vendor') "
                "ON CONFLICT DO NOTHING"
            )
        )
    source = FakeSource()
    source.points = {"STOCKS": weekly(3, 400_000), "IMPORTS": weekly(3, 6.0)}
    cfg = make_config("t_gated", licence="t-unreviewed", is_demo=False)
    assert (await runner_for(platform, source).run(cfg)).status is RunStatus.SUCCEEDED

    viewer = await sign_in(app, "gate-viewer@acme-atlas.com")
    health = (await viewer.get("/api/v1/datasets")).json()
    assert "t_gated" not in {d["id"] for d in health}
    sid = owner_sql(test_database, "SELECT id FROM series WHERE dataset_id = 't_gated' LIMIT 1")[0][
        0
    ]
    blocked = await viewer.get(f"/api/v1/series/{sid}/observations")
    assert blocked.status_code == 404
    assert "licence" in blocked.json()["error"]["message"]

    ops = await sign_in(app, "ops@acme-atlas.com")
    admin_rows = {r["health"]["id"]: r for r in (await ops.get("/api/v1/admin/pipelines")).json()}
    assert admin_rows["t_gated"]["visible_to_customers"] is False
    lic = {r["id"]: r for r in (await ops.get("/api/v1/admin/licences")).json()}
    assert lic["t-unreviewed"]["complete"] is False
    assert "display" in lic["t-unreviewed"]["missing"]

    owner_sql(
        test_database,
        "UPDATE licence_records SET url='https://x', tier='A', commercial_use=true, "
        "display=true, derived_use=true, redistribution=false, attribution='Vendor', "
        "reviewed_on='2026-10-01', reviewer='test' WHERE id = 't-unreviewed'",
    )
    assert "t_gated" in {d["id"] for d in (await viewer.get("/api/v1/datasets")).json()}
    points = (await viewer.get(f"/api/v1/series/{sid}/observations")).json()
    assert len(points["data"]["points"]) == 3
    assert points["meta"]["is_demo"] is False
    first_period = points["data"]["points"][0]["period_start"]
    lineage = (await viewer.get(f"/api/v1/series/{sid}/observations/{first_period}/lineage")).json()
    assert lineage["data"]["artifact_sha256"]
    assert lineage["data"]["raw_locator"].startswith("[")

    # Refresh now: operators only, one pending job per dataset, carried out by the worker.
    assert (
        await viewer.send("POST", "/api/v1/admin/pipelines/t_gated/runs", {})
    ).status_code == 403
    queued = await ops.send("POST", "/api/v1/admin/pipelines/t_gated/runs", {})
    assert queued.status_code == 202
    assert (await ops.send("POST", "/api/v1/admin/pipelines/t_gated/runs", {})).status_code == 409
    report = await process_next_job(runner_for(platform, source), {"t_gated": cfg})
    assert report is not None
    assert report.status is RunStatus.NO_CHANGE
    runs = (await ops.get("/api/v1/admin/pipelines/t_gated/runs")).json()
    assert runs[0]["requested_by"].startswith("user:")
    detail = (await ops.get(f"/api/v1/admin/runs/{runs[0]['id']}")).json()
    assert [s["step"] for s in detail["steps"]][:2] == ["plan", "extract"]


async def test_copyright_restricted_series_are_filtered(platform: tuple[Database, Path]) -> None:
    source = FakeSource()
    source.points = {"STOCKS": weekly(3, 400_000), "IMPORTS": weekly(3, 6.0)}
    cfg = make_config("t_copyright")
    restricted = cfg.model_copy(
        update={
            "series": [
                cfg.series[0],
                cfg.series[1].model_copy(update={"copyright_restricted": True}),
            ]
        }
    )
    report = await runner_for(platform, source).run(restricted)
    assert report.counts["filtered_copyright"] == 3
    assert {k for k, _ in await current(platform[0], "t_copyright")} == {"STOCKS"}


async def test_config_change_is_applied_even_when_source_bytes_are_unchanged(
    platform: tuple[Database, Path],
) -> None:
    source = FakeSource()
    source.points = {"STOCKS": weekly(3, 400_000), "IMPORTS": weekly(3, 6.0)}
    only_stocks = make_config("t_config_change", quarantine_limit=0.6)
    only_stocks = only_stocks.model_copy(update={"series": [only_stocks.series[0]]})
    first = await runner_for(platform, source).run(only_stocks)
    assert first.counts["new"] == 3  # IMPORTS rows were quarantined as unmapped

    both = make_config("t_config_change", quarantine_limit=0.6)  # one more series mapped
    second = await runner_for(platform, source).run(both)
    assert second.status is RunStatus.SUCCEEDED, "a config change must not look like 'no change'"
    assert second.counts["new"] == 3
    assert second.counts["unchanged"] == 3
    third = await runner_for(platform, source).run(both)
    assert third.status is RunStatus.NO_CHANGE


async def test_reprocess_reads_stored_artifacts_without_calling_the_source(
    platform: tuple[Database, Path],
) -> None:
    source = FakeSource()
    source.points = {"STOCKS": weekly(3, 400_000), "IMPORTS": weekly(3, 6.0)}
    cfg = make_config("t_reprocess")
    assert (await runner_for(platform, source).run(cfg)).status is RunStatus.SUCCEEDED

    source.points = {}  # if the source were called now, it would return nothing
    report = await runner_for(platform, source).run(cfg, mode=RunMode.REPROCESS)
    assert report.status is RunStatus.SUCCEEDED
    assert report.counts["artifacts"] == 2
    assert report.counts["unchanged"] == 6


async def test_a_run_that_cannot_use_its_records_fails(platform: tuple[Database, Path]) -> None:
    # Regression: an adapter bug once quarantined every record and the run still "succeeded".
    source = FakeSource()
    source.points = {"UNMAPPED_A": weekly(5, 1.0), "UNMAPPED_B": weekly(5, 2.0)}
    report = await runner_for(platform, source).run(make_config("t_all_quarantined"))
    assert report.status is RunStatus.FAILED
    assert "quarantine_rate" in (report.error or "")


async def test_reseeding_drops_licences_no_longer_in_the_reference_unless_still_used(
    platform: tuple[Database, Path], test_database: ScratchDatabase
) -> None:
    owner_sql(
        test_database,
        "INSERT INTO licence_records (id, name) VALUES ('renamed-away', 'old'), "
        "('still-used', 'old') ON CONFLICT DO NOTHING",
    )
    owner_sql(
        test_database,
        "INSERT INTO data_sources (id, name, publisher, licence_id) "
        "VALUES ('legacy_src', 'Legacy', 'Legacy', 'still-used') ON CONFLICT DO NOTHING",
    )
    database, _ = platform
    async with database.sessions() as db, db.begin():
        await seed_reference(db, load())
    ids = {r[0] for r in owner_sql(test_database, "SELECT id FROM licence_records")}
    assert "renamed-away" not in ids  # would otherwise linger in Admin as a stale record
    assert "still-used" in ids  # a source still points at it
    assert "jodi-owner-accepted" in ids


async def test_exports_follow_the_plan_and_the_licence(
    platform: tuple[Database, Path], app: FastAPI, test_database: ScratchDatabase
) -> None:
    for lic, redistribution in (("t-export-ok", True), ("t-export-no", False)):
        owner_sql(
            test_database,
            "INSERT INTO licence_records (id, name, url, tier, commercial_use, display, "
            "derived_use, redistribution, attribution, reviewed_on, reviewer) VALUES "
            "(%(id)s, %(id)s, 'https://x', 'A', true, true, true, %(r)s, %(a)s, "
            "'2026-10-01', 'test') ON CONFLICT DO NOTHING",
            {"id": lic, "r": redistribution, "a": f"Source: {lic}"},
        )
    source = FakeSource()
    source.points = {"STOCKS": weekly(3, 400_000), "IMPORTS": weekly(3, 6.0)}
    for dataset, lic in (("t_export_ok", "t-export-ok"), ("t_export_no", "t-export-no")):
        report = await runner_for(platform, source).run(
            make_config(dataset, licence=lic, is_demo=False)
        )
        assert report.status is RunStatus.SUCCEEDED

    def series_of(dataset: str) -> str:
        sql = "SELECT id FROM series WHERE dataset_id = %(d)s AND source_key = 'STOCKS'"
        return str(owner_sql(test_database, sql, {"d": dataset})[0][0])

    ok, no = series_of("t_export_ok"), series_of("t_export_no")
    analyst = await sign_in(app, "export-analyst@acme-atlas.com")
    free = await analyst.get(f"/api/v1/series/{ok}/export")
    assert free.status_code == 403
    assert free.json()["error"]["code"] == "entitlement_exceeded"

    set_plan(test_database, analyst.org_id, "team")
    csv_response = await analyst.get(f"/api/v1/series/{ok}/export")
    assert csv_response.status_code == 200
    assert csv_response.headers["content-type"].startswith("text/csv")
    assert "attachment" in csv_response.headers["content-disposition"]
    lines = csv_response.text.strip().split("\n")
    assert lines[0].startswith("series,period_start,period_end,value,unit")
    assert len(lines) == 4
    assert "Source: t-export-ok" in lines[1]  # attribution travels with every row

    refused = await analyst.get(f"/api/v1/series/{no}/export")
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "licence_restricted"
    assert "redistributed" in refused.json()["error"]["message"]

    audited = owner_sql(
        test_database,
        "SELECT count(*) FROM audit_log WHERE action = 'data.exported' AND org_id = %(o)s",
        {"o": analyst.org_id},
    )[0][0]
    assert audited == 1  # the refused export is not recorded as an export
    used = owner_sql(
        test_database,
        "SELECT count(*) FROM usage_events WHERE kind = 'export' AND org_id = %(o)s",
        {"o": analyst.org_id},
    )[0][0]
    assert used == 1
