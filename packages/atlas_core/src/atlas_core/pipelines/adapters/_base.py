# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Shared plumbing for HTTP adapters: an `httpx` client wrapped in `SourceHttp`, built
once per adapter and injectable by tests."""

from __future__ import annotations

from collections.abc import Mapping

import httpx

from atlas_core.pipelines.framework.dataset_config import DatasetConfig
from atlas_core.pipelines.framework.http import SourceHttp

USER_AGENT = "ATLAS data pipeline (contact: alan.john@flowtogen.com)"


class HttpAdapter:
    def __init__(
        self,
        config: DatasetConfig,
        secrets: Mapping[str, str],
        http: SourceHttp | None = None,
    ) -> None:
        self.config = config
        self.secrets = secrets
        self.http = http or SourceHttp(
            client=httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, http2=False)
        )
