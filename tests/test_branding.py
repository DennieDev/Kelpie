# SPDX-License-Identifier: AGPL-3.0-or-later
from collections.abc import AsyncIterator

import httpx
import pytest
from pydantic import SecretStr

from kelpie.server.app import create_app
from tests.conftest import client_for, make_settings
from tests.fakes import FakeReader

pytestmark = pytest.mark.postgres

PASSWORD = "branding-admin-password"
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8"><rect width="8"/></svg>'
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32


@pytest.fixture
async def clients(clean_db: str) -> AsyncIterator[tuple[httpx.AsyncClient, httpx.AsyncClient]]:
    settings = make_settings(
        database_url=SecretStr(clean_db), initial_admin_password=SecretStr(PASSWORD)
    )
    app = create_app(settings, reader=FakeReader())
    async for admin in client_for(app):
        response = await admin.post(
            "/api/auth/login", json={"username": "admin", "password": PASSWORD}
        )
        assert response.status_code == 204
        async for anonymous in client_for(app):
            yield admin, anonymous


async def test_defaults_to_kelpie(clients: tuple[httpx.AsyncClient, httpx.AsyncClient]) -> None:
    _, anonymous = clients
    response = await anonymous.get("/api/branding")
    assert response.json() == {"title": None, "logo_url": None}
    assert (await anonymous.get("/api/branding/logo")).status_code == 404


async def test_title_and_logo(clients: tuple[httpx.AsyncClient, httpx.AsyncClient]) -> None:
    admin, anonymous = clients
    assert (await admin.put("/api/branding", json={"title": "  Acme Ops "})).json()[
        "title"
    ] == "Acme Ops"

    uploaded = await admin.put(
        "/api/branding/logo", content=SVG, headers={"Content-Type": "image/svg+xml"}
    )
    assert uploaded.status_code == 200, uploaded.text
    logo_url = uploaded.json()["logo_url"]
    assert logo_url.startswith("/api/branding/logo?v=")

    public = (await anonymous.get("/api/branding")).json()
    assert public == {"title": "Acme Ops", "logo_url": logo_url}
    logo = await anonymous.get(logo_url)
    assert logo.content == SVG
    assert logo.headers["content-type"] == "image/svg+xml"
    assert logo.headers["content-security-policy"].startswith("sandbox;")

    assert (await admin.put("/api/branding", json={"title": ""})).json()["title"] is None
    removed = await admin.delete("/api/branding/logo")
    assert removed.json() == {"title": None, "logo_url": None}

    audit = (await admin.get("/api/audit")).json()
    assert {"branding.update", "branding.logo"} <= {e["action"] for e in audit}


@pytest.mark.parametrize(
    ("content", "content_type", "code"),
    [
        (PNG, "image/gif", 415),
        (SVG, "image/png", 422),
        (b"not an svg", "image/svg+xml", 422),
        (PNG + b"\0" * 256 * 1024, "image/png", 413),
    ],
)
async def test_rejects_bad_logos(
    clients: tuple[httpx.AsyncClient, httpx.AsyncClient],
    content: bytes,
    content_type: str,
    code: int,
) -> None:
    admin, _ = clients
    response = await admin.put(
        "/api/branding/logo", content=content, headers={"Content-Type": content_type}
    )
    assert response.status_code == code


async def test_only_admins_change_it(clients: tuple[httpx.AsyncClient, httpx.AsyncClient]) -> None:
    _, anonymous = clients
    assert (await anonymous.put("/api/branding", json={"title": "x"})).status_code == 401
    assert (await anonymous.delete("/api/branding/logo")).status_code == 401
