# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Where raw artifacts live: immutable and content-addressed (Part 5, stage 2).

`RawStore` is the seam; `LocalRawStore` serves development and tests. A cloud store
(GCS through its S3 interface) implements the same two methods at deployment.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Protocol


class RawStore(Protocol):
    def put(self, dataset_id: str, content: bytes) -> tuple[str, str]:
        """Store bytes once; return (sha256, storage_key). Same bytes -> same key."""
        ...

    def get(self, storage_key: str) -> bytes: ...


class LocalRawStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def put(self, dataset_id: str, content: bytes) -> tuple[str, str]:
        sha = hashlib.sha256(content).hexdigest()
        key = f"raw/{dataset_id}/{sha[:2]}/{sha}"
        path = self.root / key
        if path.exists():
            if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
                raise RuntimeError(f"raw artifact {key} was modified on disk")
            return sha, key
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        tmp.write_bytes(content)
        tmp.rename(path)
        path.chmod(0o444)  # immutable from here on
        return sha, key

    def get(self, storage_key: str) -> bytes:
        return (self.root / storage_key).read_bytes()
