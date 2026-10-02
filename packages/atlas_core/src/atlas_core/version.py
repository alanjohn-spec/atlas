# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The code version stamped on every pipeline run and signal (reproducibility, Part 6)."""

from __future__ import annotations

import os
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _dist_version


def code_version() -> str:
    """`ATLAS_CODE_VERSION` (the git SHA, set by CI and images) or the package version."""
    explicit = os.environ.get("ATLAS_CODE_VERSION")
    if explicit:
        return explicit
    try:
        return f"atlas-core {_dist_version('atlas-core')}"
    except PackageNotFoundError:  # pragma: no cover - running from a source tree
        return "atlas-core (unversioned)"
