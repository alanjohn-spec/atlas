# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Gate: every route declares exactly one access marker, and every route is in the matrix
that the integration suite runs every role against (Part 3: test every role against every
endpoint group). Adding a route without both fails the build."""

from __future__ import annotations

from typing import Any

from fastapi.routing import APIRoute, iter_route_contexts
from pydantic import SecretStr

from atlas_api.main import create_app
from atlas_core.accounts.policy import Permission
from atlas_core.config import Settings
from tests.route_matrix import CASES


def _app_routes() -> list[tuple[str, set[str], APIRoute]]:
    """(full path, methods, route). Routers are nested lazily, so walk their contexts."""
    settings = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://u:p@localhost:1/none",
        dev_login=True,
        session_secret=SecretStr("x" * 40),
    )
    app = create_app(settings)
    routes = [
        (str(ctx.path), set(ctx.methods or ()), ctx.original_route)
        for ctx in iter_route_contexts(app.routes)
        if isinstance(ctx.original_route, APIRoute)
    ]
    assert len(routes) >= len(CASES) - 1, "route discovery found too few routes to be trusted"
    return routes


def _markers(dependant: Any) -> list[str]:
    found: list[str] = []
    for dep in dependant.dependencies:
        marker = getattr(dep.call, "atlas_access", None)
        if marker is not None:
            found.append(str(marker))
        found.extend(_markers(dep))
    return found


def test_every_route_declares_one_access_marker() -> None:
    problems = []
    for path, methods, route in _app_routes():
        markers = set(_markers(route.dependant))
        if len(markers) != 1:
            problems.append(f"{sorted(methods)} {path}: {sorted(markers) or 'none'}")
    assert not problems, "routes without exactly one access marker:\n" + "\n".join(problems)


def test_every_route_is_in_the_permission_matrix_with_the_same_access() -> None:
    declared = {
        (method, path): next(iter(set(_markers(route.dependant))))
        for path, methods, route in _app_routes()
        for method in methods
    }
    matrix = {
        (c.method, c.route): (c.access.value if isinstance(c.access, Permission) else c.access)
        for c in CASES
    }
    assert declared == matrix
