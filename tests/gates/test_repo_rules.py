# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Repository rules that are cheap to check and expensive to forget."""

from __future__ import annotations

import ast
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HEADER_LINES = (
    "© 2026 Alan John. All rights reserved.",
    "ATLAS — proprietary and confidential.",
    "Unauthorized copying or distribution of this file is prohibited.",
)
SOURCE_SUFFIXES = {".py", ".ts", ".tsx", ".sql", ".mjs", ".css"}
FRAMEWORK_MODULES = {"fastapi", "starlette", "uvicorn"}


def tracked_files() -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],  # noqa: S607 - git from PATH, fixed argv
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return [ROOT / line for line in out.splitlines() if (ROOT / line).is_file()]


def test_every_source_file_carries_the_header() -> None:
    missing = []
    for path in tracked_files():
        if path.suffix not in SOURCE_SUFFIXES or path.name.endswith(".d.ts"):
            continue
        head = path.read_text(encoding="utf-8").splitlines()[:4]
        if not all(any(line in h for h in head) for line in HEADER_LINES):
            missing.append(str(path.relative_to(ROOT)))
    assert not missing, "files without the copyright header:\n" + "\n".join(missing)


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


def test_atlas_core_has_no_web_framework_imports() -> None:
    core = ROOT / "packages/atlas_core/src/atlas_core"
    offenders = {
        str(p.relative_to(ROOT)): sorted(_imports(p) & FRAMEWORK_MODULES)
        for p in core.rglob("*.py")
        if _imports(p) & FRAMEWORK_MODULES
    }
    assert not offenders, offenders


def test_product_code_never_imports_experiments() -> None:
    product = [
        *(ROOT / "packages/atlas_core/src").rglob("*.py"),
        *(ROOT / "apps/api/src").rglob("*.py"),
    ]
    offenders = [str(p.relative_to(ROOT)) for p in product if "experiments" in _imports(p)]
    assert not offenders, offenders
