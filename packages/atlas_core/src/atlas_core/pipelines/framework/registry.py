# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Dataset registry: YAML configs -> `datasets` rows, and adapter construction.

Adding a dataset is a YAML file (and an adapter if the source kind is new). This module
never names an adapter; it imports whatever `module:Class` the config says.
"""

from __future__ import annotations

import hashlib
import importlib
import json
from collections.abc import Mapping

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.pipelines.framework.contracts import Adapter
from atlas_core.pipelines.framework.dataset_config import DatasetConfig

ADAPTER_PACKAGE = "atlas_core.pipelines.adapters."


def build_adapter(config: DatasetConfig, secrets: Mapping[str, str]) -> Adapter:
    module_path, _, class_name = config.adapter.partition(":")
    if not module_path.startswith(ADAPTER_PACKAGE):
        raise ValueError(f"adapters must live under {ADAPTER_PACKAGE}: {config.adapter}")
    cls = getattr(importlib.import_module(module_path), class_name)
    adapter: Adapter = cls(config, secrets)
    return adapter


def config_sha(config: DatasetConfig) -> str:
    return hashlib.sha256(config.model_dump_json().encode()).hexdigest()


async def sync_dataset(db: AsyncSession, config: DatasetConfig) -> None:
    await db.execute(
        text(
            """
            INSERT INTO datasets (id, name, source_id, licence_id, cadence, frequency, country,
                                  is_demo, schedule, freshness, config_sha256)
            VALUES (:id, :name, :source, :licence, :cadence, :frequency, :country, :is_demo,
                    :schedule, CAST(:freshness AS jsonb), :sha)
            ON CONFLICT (id) DO UPDATE SET
              name = EXCLUDED.name, source_id = EXCLUDED.source_id,
              licence_id = EXCLUDED.licence_id, cadence = EXCLUDED.cadence,
              frequency = EXCLUDED.frequency, country = EXCLUDED.country,
              is_demo = EXCLUDED.is_demo, schedule = EXCLUDED.schedule,
              freshness = EXCLUDED.freshness, config_sha256 = EXCLUDED.config_sha256,
              updated_at = now()
            """
        ),
        {
            "id": config.id,
            "name": config.name,
            "source": config.source,
            "licence": config.licence,
            "cadence": config.cadence,
            "frequency": config.frequency,
            "country": config.country,
            "is_demo": config.is_demo,
            "schedule": config.schedule,
            "freshness": json.dumps(config.freshness.model_dump()),
            "sha": config_sha(config),
        },
    )
