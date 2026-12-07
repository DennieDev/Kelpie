# SPDX-License-Identifier: AGPL-3.0-or-later
import copy
import json
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import select

from kelpie.models import ImageScan, Repository, ServiceImage, Stack, StackType
from kelpie.scans.scanner import Scanner
from kelpie.scans.trivy import parse
from kelpie.server.app import create_app
from tests.conftest import client_for, make_settings
from tests.fakes import SERVICE_WEB, FakeReader

PASSWORD = "correct horse battery"
WEB = "nginx:1.29@sha256:abc"
HOOK = "https://hooks.example.com/kelpie"

FAKE_TRIVY = """#!{python}
import json, sys
from pathlib import Path
here = Path({here!r})
image = sys.argv[-1]
with open(here / "calls", "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
reports = json.loads((here / "reports.json").read_text())
if image not in reports:
    print("FATAL unable to find the image " + image, file=sys.stderr)
    sys.exit(1)
out = sys.argv[sys.argv.index("--output") + 1]
Path(out).write_text(json.dumps(reports[image]))
"""


def vuln(
    id: str, severity: str, package: str = "openssl", fixed: str | None = "3.0.2"
) -> dict[str, Any]:
    return {
        "VulnerabilityID": id,
        "PkgName": package,
        "InstalledVersion": "3.0.1",
        "FixedVersion": fixed,
        "Severity": severity,
        "Title": f"{id} title",
        "PrimaryURL": f"https://avd.aquasec.com/nvd/{id.lower()}",
    }


def report(*vulns: dict[str, Any]) -> dict[str, Any]:
    return {"Results": [{"Target": "nginx (debian 13)", "Vulnerabilities": list(vulns)}]}


def test_parse_dedupes_and_sorts() -> None:
    parsed = parse(
        json.dumps(
            {
                "Results": [
                    {
                        "Target": "os",
                        "Vulnerabilities": [vuln("CVE-2", "LOW"), vuln("CVE-1", "CRITICAL")],
                    },
                    {
                        "Target": "app",
                        "Vulnerabilities": [vuln("CVE-1", "CRITICAL"), vuln("CVE-3", "weird")],
                    },
                    {"Target": "empty", "Vulnerabilities": None},
                ]
            }
        )
    )
    assert [(f["id"], f["severity"]) for f in parsed.findings] == [
        ("CVE-1", "critical"),
        ("CVE-2", "low"),
        ("CVE-3", "unknown"),
    ]
    assert parsed.counts() == {"critical": 1, "high": 0, "medium": 0, "low": 1, "unknown": 1}
    assert parsed.findings[0]["fixed"] == "3.0.2"
    assert parsed.findings[0]["url"] == "https://avd.aquasec.com/nvd/cve-1"


class FakeTrivy:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.binary = folder / "trivy"
        self.binary.write_text(FAKE_TRIVY.format(python=sys.executable, here=str(folder)))
        self.binary.chmod(0o755)
        self.reports: dict[str, Any] = {}
        self.save()

    def save(self) -> None:
        (self.folder / "reports.json").write_text(json.dumps(self.reports))

    def set(self, image: str, value: dict[str, Any]) -> None:
        self.reports[image] = value
        self.save()

    def calls(self) -> list[list[str]]:
        path = self.folder / "calls"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


@dataclass
class Env:
    app: FastAPI
    api: httpx.AsyncClient
    reader: FakeReader
    trivy: FakeTrivy
    stack_id: str
    received: list[httpx.Request]

    @property
    def scanner(self) -> Scanner:
        scanner: Scanner = self.app.state.scanner
        return scanner

    async def scan(self) -> None:
        await self.scanner.scan_due()
        await self.app.state.notifier.drain()

    def notices(self) -> list[dict[str, Any]]:
        return [json.loads(r.content) for r in self.received]


@pytest.fixture
async def env(clean_db: str, tmp_path: Path) -> AsyncIterator[Env]:
    received: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        received.append(request)
        return httpx.Response(200)

    trivy = FakeTrivy(tmp_path)
    reader = FakeReader()
    settings = make_settings(
        database_url=SecretStr(clean_db),
        initial_admin_password=SecretStr(PASSWORD),
        trivy_binary=str(trivy.binary),
    )
    app = create_app(settings, reader=reader, http_transport=httpx.MockTransport(handle))
    async for api in client_for(app):
        await api.post("/api/auth/login", json={"username": "admin", "password": PASSWORD})
        await api.post(
            "/api/notification-channels",
            json={"name": "ops", "kind": "webhook", "url": HOOK, "subscriptions": [{"event": "*"}]},
        )
        async with app.state.sessionmaker() as db:
            repo = Repository(name="infra", url="file:///x", webhook_secret="x")
            db.add(repo)
            await db.flush()
            stack = Stack(
                repository_id=repo.id, path="stacks/shop", name="shop", type=StackType.SWARM
            )
            db.add(stack)
            await db.commit()
        yield Env(app, api, reader, trivy, str(stack.id), received)


@pytest.mark.postgres
async def test_scans_running_images_and_announces_new_criticals(env: Env) -> None:
    env.trivy.set(
        WEB,
        report(vuln("CVE-1", "CRITICAL"), vuln("CVE-2", "HIGH"), vuln("CVE-3", "LOW", fixed=None)),
    )
    await env.scan()

    [call] = env.trivy.calls()
    assert call[-1] == WEB
    assert call[call.index("--image-src") + 1] == "remote"

    body = (await env.api.get(f"/api/stacks/{env.stack_id}/vulnerabilities")).json()
    assert body["enabled"] is True
    [web] = body["services"]
    assert web["service"] == "web"
    assert web["image"] == "nginx:1.29"
    assert web["digest"] == "sha256:abc"
    assert web["counts"] == {"critical": 1, "high": 1, "medium": 0, "low": 1, "unknown": 0}
    assert [f["id"] for f in web["findings"]] == ["CVE-1", "CVE-2", "CVE-3"]

    listed = (await env.api.get("/api/vulnerabilities")).json()["services"]
    assert listed[0]["findings"] is None
    assert listed[0]["counts"]["critical"] == 1

    [notice] = env.notices()
    assert notice["event"] == "cve.found"
    assert notice["title"] == "1 new critical vulnerability in shop"
    assert notice["text"] == "• CVE-1: openssl 3.0.1, fixed in 3.0.2 (web)"
    assert notice["data"]["services"] == {"web": "1"}

    # Recent scans are reused, and known vulnerabilities aren't announced again.
    await env.scan()
    assert len(env.trivy.calls()) == 1
    assert len(env.notices()) == 1


@pytest.mark.postgres
async def test_rescan_on_request_announces_only_new(env: Env) -> None:
    env.trivy.set(WEB, report(vuln("CVE-1", "CRITICAL")))
    await env.scan()
    env.trivy.set(WEB, report(vuln("CVE-1", "CRITICAL"), vuln("CVE-9", "CRITICAL", package="zlib")))

    response = await env.api.post(f"/api/stacks/{env.stack_id}/vulnerabilities/scan")
    assert response.status_code == 202
    await env.scan()

    assert len(env.trivy.calls()) == 2
    titles = [n["title"] for n in env.notices()]
    assert titles == ["1 new critical vulnerability in shop"] * 2
    assert env.notices()[1]["text"].startswith("• CVE-9: zlib")


@pytest.mark.postgres
async def test_failed_scan_keeps_error_and_gone_services_are_dropped(env: Env) -> None:
    await env.scan()
    [web] = (await env.api.get(f"/api/stacks/{env.stack_id}/vulnerabilities")).json()["services"]
    assert "unable to find the image" in web["error"]
    assert env.notices() == []

    env.reader.service_list = []
    await env.scan()
    async with env.app.state.sessionmaker() as db:
        assert (await db.scalars(select(ServiceImage))).all() == []
        assert (await db.scalars(select(ImageScan))).all() == []


@pytest.mark.postgres
async def test_scanning_off_without_trivy(clean_db: str) -> None:
    settings = make_settings(
        database_url=SecretStr(clean_db),
        initial_admin_password=SecretStr(PASSWORD),
        trivy_binary="/nonexistent/trivy",
    )
    app = create_app(settings, reader=FakeReader())
    async for api in client_for(app):
        await api.post("/api/auth/login", json={"username": "admin", "password": PASSWORD})
        body = (await api.get("/api/vulnerabilities")).json()
        assert body == {
            "enabled": False,
            "reason": "/nonexistent/trivy is not installed.",
            "services": [],
        }


@pytest.mark.postgres
async def test_announcement_lists_each_vulnerability_once(env: Env) -> None:
    api = copy.deepcopy(SERVICE_WEB)
    api["ID"], api["Spec"]["Name"] = "svc-api", "shop_api"
    env.reader.service_list = [SERVICE_WEB, api]
    env.trivy.set(
        WEB,
        report(
            vuln("CVE-7", "CRITICAL", package="curl"),
            vuln("CVE-7", "CRITICAL", package="libcurl"),
            vuln("CVE-8", "HIGH"),
        ),
    )
    await env.scan()

    assert len(env.trivy.calls()) == 1
    [notice] = env.notices()
    assert notice["title"] == "1 new critical vulnerability in shop"
    assert notice["text"] == "• CVE-7: curl, libcurl 3.0.1, fixed in 3.0.2 (api, web)"
    assert notice["data"]["services"] == {"api": "1", "web": "1"}
    assert notice["data"]["vulnerabilities"][0]["packages"] == {"curl": "3.0.1", "libcurl": "3.0.1"}


@pytest.mark.postgres
async def test_announcement_names_the_binary_and_the_matching_fix(env: Env) -> None:
    go = vuln("CVE-5", "CRITICAL", package="stdlib", fixed="1.24.13, 1.25.7, 1.26.0-rc.3")
    go["InstalledVersion"] = "v1.24.6"
    scanned = report(vuln("CVE-6", "HIGH", fixed=None))
    scanned["Results"].append({"Target": "usr/local/bin/gosu", "Vulnerabilities": [go]})
    env.trivy.set(WEB, scanned)
    env.scanner.notify_levels = {"critical", "high"}
    await env.scan()

    [notice] = env.notices()
    assert notice["title"] == "2 new vulnerabilities in shop"
    assert notice["text"] == (
        "• CVE-5: Go stdlib v1.24.6 in gosu, fixed in 1.24.13 (web)\n"
        "• CVE-6: openssl 3.0.1, no fix yet (web)"
    )
