# SPDX-License-Identifier: AGPL-3.0-or-later
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from kelpie.server.app import create_app
from tests.conftest import client_for, make_settings


@pytest.fixture
async def spa_client(tmp_path: Path) -> AsyncIterator[httpx.AsyncClient]:
    (tmp_path / "index.html").write_text("<html>kelpie</html>")
    (tmp_path / "app.js").write_text("console.log(1)")
    (tmp_path / "_app" / "immutable").mkdir(parents=True)
    (tmp_path / "_app" / "immutable" / "start.abc123.js").write_text("start()")
    async for client in client_for(create_app(make_settings(static_dir=tmp_path))):
        yield client


async def test_serves_files(spa_client: httpx.AsyncClient) -> None:
    response = await spa_client.get("/app.js")
    assert response.status_code == 200
    assert response.text == "console.log(1)"


async def test_client_routes_fall_back_to_index(spa_client: httpx.AsyncClient) -> None:
    response = await spa_client.get("/stacks/traefik")
    assert response.status_code == 200
    assert "kelpie" in response.text


async def test_unknown_api_routes_stay_404(spa_client: httpx.AsyncClient) -> None:
    response = await spa_client.get("/api/does-not-exist")
    assert response.status_code == 404


async def test_api_still_routed(spa_client: httpx.AsyncClient) -> None:
    response = await spa_client.get("/api/healthz")
    assert response.status_code == 200


async def test_hashed_files_are_cached_for_good(spa_client: httpx.AsyncClient) -> None:
    response = await spa_client.get("/_app/immutable/start.abc123.js")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=31536000, immutable"


async def test_pages_are_revalidated(spa_client: httpx.AsyncClient) -> None:
    for path in ("/", "/stacks/traefik", "/app.js"):
        response = await spa_client.get(path)
        assert response.headers["cache-control"] == "no-cache", path


async def test_missing_build_files_are_404_and_not_cached(spa_client: httpx.AsyncClient) -> None:
    response = await spa_client.get("/_app/immutable/nodes/27.gone.js")
    assert response.status_code == 404
    assert response.headers["cache-control"] == "no-store"
