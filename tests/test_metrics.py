# SPDX-License-Identifier: AGPL-3.0-or-later
import json
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, cast

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import select

from kelpie.agents.pool import AgentError
from kelpie.metrics import HISTORY, Metrics
from kelpie.models import DiskAlert
from kelpie.notifications import Notifier
from kelpie.server.app import create_app
from tests.conftest import client_for, make_settings
from tests.fakes import FakeAgents

pytestmark = pytest.mark.postgres

PASSWORD = "correct horse battery"
HOOK = "https://hooks.example.com/kelpie"
GIB = 1024**3


def stats(*disks: tuple[str, float], cpu: float = 12.5) -> dict[str, Any]:
    return {
        "cpus": 4,
        "cpu_percent": cpu,
        "load": [0.5, 0.4, 0.3],
        "memory": {
            "total": 8 * GIB,
            "used": 2 * GIB,
            "available": 6 * GIB,
            "swap_total": 0,
            "swap_used": 0,
        },
        "uptime": 1000.0,
        "filesystems": [
            {
                "path": path,
                "type": "ext4",
                "total": 100 * GIB,
                "used": int(percent * GIB),
                "free": int((100 - percent) * GIB),
                "percent": percent,
                "docker": path == "/",
            }
            for path, percent in disks
        ],
    }


class FlakyAgents(FakeAgents):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.failure: AgentError | None = None

    async def get(self, node_id: str, path: str, params: dict[str, Any] | None = None) -> Any:
        if self.failure is not None:
            raise self.failure
        return await super().get(node_id, path, params)


@dataclass
class Env:
    app: FastAPI
    api: httpx.AsyncClient
    agents: FlakyAgents
    received: list[httpx.Request]

    def metrics(self, threshold: float = 90) -> Metrics:
        notifier: Notifier = self.app.state.notifier
        return Metrics(
            self.app.state.sessionmaker,
            notifier,
            agents=lambda: self.agents,
            disk_alert_percent=threshold,
        )

    async def titles(self) -> list[str]:
        await self.app.state.notifier.drain()
        return [json.loads(r.content)["title"] for r in self.received]


@pytest.fixture
async def env(clean_db: str) -> AsyncIterator[Env]:
    received: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        received.append(request)
        return httpx.Response(200)

    agents = FlakyAgents({"n1": set()})
    settings = make_settings(
        database_url=SecretStr(clean_db),
        initial_admin_password=SecretStr(PASSWORD),
    )
    app = create_app(settings, agents=agents, http_transport=httpx.MockTransport(handle))
    async for api in client_for(app):
        await api.post("/api/auth/login", json={"username": "admin", "password": PASSWORD})
        response = await api.post(
            "/api/notification-channels",
            json={
                "name": "ops",
                "kind": "webhook",
                "url": HOOK,
                "subscriptions": [{"event": "disk.full"}, {"event": "disk.recovered"}],
            },
        )
        assert response.status_code == 201, response.text
        yield Env(app, api, agents, received)


async def test_collects_usage_and_history(env: Env) -> None:
    metrics = env.metrics()
    env.agents.responses["/stats"] = stats(("/", 40.0), ("/data", 70.0))
    await metrics.collect()
    env.agents.responses["/stats"] = stats(("/", 41.0), ("/data", 70.0), cpu=80.0)
    await metrics.collect()
    [host] = metrics.snapshot()
    assert host.key == "n1"
    assert host.name == "host-n1"
    assert host.stats is not None
    assert host.stats.cpu_percent == 80.0
    assert [(p.cpu, p.memory, p.disk) for p in host.history] == [
        (12.5, 25.0, 70.0),
        (80.0, 25.0, 70.0),
    ]
    for _ in range(HISTORY + 5):
        await metrics.collect()
    assert len(metrics.snapshot()[0].history) == HISTORY


async def test_old_agents_and_outages(env: Env) -> None:
    metrics = env.metrics()
    env.agents.responses["/stats"] = stats(("/", 40.0))
    await metrics.collect()
    env.agents.failure = AgentError(404, "Not Found")
    await metrics.collect()
    [host] = metrics.snapshot()
    assert host.stats is not None, "the last figures stay"
    assert host.error is not None
    assert "older than the server" in host.error
    env.agents.failure = None
    env.agents.unreachable.add("n1")
    await metrics.collect()
    assert metrics.snapshot()[0].error == "No agent is reachable on node n1."


async def test_disk_alert_is_sent_once_and_recovers(env: Env) -> None:
    metrics = env.metrics()
    for percent in (85.0, 91.0, 95.0, 87.0, 84.0, 92.0):
        env.agents.responses["/stats"] = stats(("/", 50.0), ("/data", percent))
        await metrics.collect()
        # Deliveries run concurrently; wait for each so they arrive in order.
        await env.app.state.notifier.drain()
    assert await env.titles() == [
        "/data on host-n1 is 91% full",
        "/data on host-n1 is down to 84%",
        "/data on host-n1 is 92% full",
    ]
    body = json.loads(env.received[0].content)
    assert body["event"] == "disk.full"
    assert body["stack"] is None
    assert body["data"]["path"] == "/data"
    assert body["data"]["node_id"] == "n1"
    assert body["text"] == "/data: 91.0 GiB of 100.0 GiB used, 9.0 GiB free"


async def test_disk_alerts_survive_a_restart(env: Env) -> None:
    env.agents.responses["/stats"] = stats(("/data", 95.0))
    await env.metrics().collect()
    # A second server, as during an upgrade, doesn't announce it again.
    await env.metrics().collect()
    assert await env.titles() == ["/data on host-n1 is 95% full"]


async def test_unmounted_filesystems_drop_their_alert(env: Env) -> None:
    metrics = env.metrics()
    env.agents.responses["/stats"] = stats(("/", 50.0), ("/mnt/usb", 99.0))
    await metrics.collect()
    env.agents.responses["/stats"] = stats(("/", 50.0))
    await metrics.collect()
    async with env.app.state.sessionmaker() as db:
        assert (await db.scalars(select(DiskAlert))).all() == []
    assert await env.titles() == ["/mnt/usb on host-n1 is 99% full"]


async def test_threshold_zero_turns_alerts_off(env: Env) -> None:
    env.agents.responses["/stats"] = stats(("/", 99.0))
    await env.metrics(threshold=0).collect()
    assert await env.titles() == []


async def test_metrics_api(env: Env) -> None:
    env.agents.responses["/stats"] = stats(("/", 40.0))
    await env.app.state.metrics.collect()
    data = (await env.api.get("/api/metrics")).json()
    assert data["interval"] == 30
    assert data["disk_alert_percent"] == 90
    [host] = data["hosts"]
    assert host["node_id"] == "n1"
    assert host["stats"]["filesystems"][0]["percent"] == 40.0
    assert len(host["history"]) == 1


class EndpointAgents(FlakyAgents):
    node_id = "m1"


async def test_collects_every_node_of_a_remote_swarm(env: Env) -> None:
    endpoint_id = uuid.uuid4()
    remote = EndpointAgents({"m1": set(), "w1": set(), "w2": set()})
    # w2 runs no agent.
    remote.unreachable.add("w2")
    remote.responses["/stats"] = stats(("/", 40.0))
    tunnel = SimpleNamespace(
        endpoint_id=endpoint_id, name="edge-01", agents=remote, target=object()
    )
    metrics = Metrics(
        env.app.state.sessionmaker,
        env.app.state.notifier,
        agents=lambda: None,
        edge=cast(Any, SimpleNamespace(tunnels={endpoint_id: tunnel})),
    )
    await metrics.collect()
    hosts = {h.key: h for h in metrics.snapshot()}
    own, worker = hosts[f"endpoint:{endpoint_id}"], hosts[f"endpoint:{endpoint_id}:w1"]
    assert len(hosts) == 2
    assert (own.name, own.node_id, own.endpoint) == ("edge-01", "m1", "edge-01")
    assert (worker.name, worker.node_id, worker.endpoint) == ("host-w1", "w1", "edge-01")

    remote.responses["/stats"] = stats(("/", 95.0))
    await metrics.collect()
    assert sorted(await env.titles()) == [
        "/ on edge-01 is 95% full",
        "/ on host-w1 (edge-01) is 95% full",
    ]
