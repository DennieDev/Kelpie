# SPDX-License-Identifier: AGPL-3.0-or-later
"""The test Swarm as a remote endpoint, reached through an edge agent and its node agents."""

import asyncio
import contextlib
import tempfile
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from swarmer.agent.app import create_app as create_agent_app
from swarmer.agents.pool import AgentPool
from swarmer.edge.agent import EdgeAgent
from swarmer.edge.keys import EdgeKey
from swarmer.server.app import create_app
from tests.conftest import make_settings
from tests.gitrepo import Repo
from tests.integration.test_swarm import (
    AGENT_TOKEN,
    AGENT_URLS,
    DOCKER_HOST,
    PASSWORD,
    Swarmer,
    _cleanup,
    compose,
    on_node,
)
from tests.test_edge import serve, stop, until

pytestmark = [
    pytest.mark.postgres,
    pytest.mark.swarm,
    pytest.mark.skipif(not AGENT_URLS, reason="no agents in the test Swarm"),
]

ENDPOINT = "edge-01"


@dataclass
class Remote:
    swarmer: Swarmer

    async def get(self, path: str, **params: Any) -> Any:
        response = await self.swarmer.client.get(path, params={"endpoint": ENDPOINT, **params})
        assert response.status_code == 200, response.text
        return response.json()


@contextlib.asynccontextmanager
async def edge_agent(key: str, root: Path) -> AsyncIterator[None]:
    settings = make_settings(
        docker_host=DOCKER_HOST,
        agent_urls=AGENT_URLS,
        agent_token=SecretStr(AGENT_TOKEN or ""),
        host_root=root,
    )
    # Unix socket paths are limited to about 100 bytes; pytest's tmp_path can be longer.
    with tempfile.TemporaryDirectory(prefix="swarmer-it-") as tmp:
        socket = Path(tmp) / "agent.sock"
        api, api_task = await serve(create_agent_app(settings), uds=str(socket))
        nodes = AgentPool(settings)
        agent = EdgeAgent(settings, EdgeKey.decode(key), socket, AGENT_TOKEN or "", nodes)
        task = asyncio.create_task(agent.run())
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            await nodes.close()
            await stop(api, api_task)


@pytest.fixture
async def remote(clean_db: str, tmp_path: Path) -> AsyncIterator[Remote]:
    stack = f"it{uuid.uuid4().hex[:8]}"
    settings = make_settings(
        database_url=SecretStr(clean_db),
        initial_admin_password=SecretStr(PASSWORD),
        docker_host=DOCKER_HOST,
        background_jobs=True,
        deploy_timeout=timedelta(seconds=120),
    )
    server, server_task = await serve(create_app(settings), host="127.0.0.1", port=0)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=30) as client:
            response = await client.post(
                "/api/auth/login", json={"username": "admin", "password": PASSWORD}
            )
            assert response.status_code == 204, response.text
            created = await client.post("/api/endpoints", json={"name": ENDPOINT})
            assert created.status_code == 201, created.text
            root = tmp_path / "edge-root"
            root.mkdir()
            async with edge_agent(created.json()["key"], root):

                async def connected() -> bool:
                    listed = (await client.get("/api/endpoints")).json()
                    return any(e["name"] == ENDPOINT and e["connected"] for e in listed)

                await until(connected, 30)
                yield Remote(Swarmer(client, Repo(tmp_path / "origin"), stack))
    finally:
        _cleanup(stack)
        await stop(server, server_task)


async def test_remote_swarm_through_an_edge_agent(remote: Remote) -> None:
    swarmer = remote.swarmer
    nodes = await remote.get("/api/nodes")
    assert sorted(n["hostname"] for n in nodes) == ["manager", "worker1", "worker2"]

    path = f"/srv/{swarmer.stack}"
    on_node("worker1", "mkdir", "-p", path)
    swarmer.write(f"endpoint: {ENDPOINT}\n", "swarmer.yaml")
    swarmer.write(
        compose(
            command="sh -c 'echo hello from a worker; sleep 3600'",
            replicas=2,
            extra=(
                "      placement:\n"
                "        constraints: [node.role == worker]\n"
                f"    volumes:\n      - type: bind\n        source: {path}\n        target: /data\n"
            ),
        )
    )
    await swarmer.add_repository()
    await swarmer.push("Add app")
    d = await swarmer.deployed()
    assert d["status"] == "failed"
    assert d["stage"] == "preflight"
    # Checked by the agents on the workers themselves, not the edge agent's own host.
    assert "worker2" in d["error"]
    assert "worker1" not in d["error"]

    on_node("worker2", "mkdir", "-p", path)
    retry = await swarmer.deploy()
    assert retry["status"] == "succeeded", retry["error"]

    services = await remote.get("/api/services")
    [service] = [s for s in services if s["name"] == f"{swarmer.stack}_app"]
    tasks = await remote.get(f"/api/services/{service['id']}/tasks")
    running = [t for t in tasks if t["state"] == "running"]
    assert {t["node"] for t in running} == {"worker1", "worker2"}

    for t in running:
        lines: list[str] = []
        for _ in range(20):
            lines = (await remote.get(f"/api/tasks/{t['id']}/logs"))["lines"]
            if lines:
                break
            await asyncio.sleep(0.5)
        assert any("hello from a worker" in line for line in lines), (t["node"], lines)

    volumes = await remote.get(f"/api/nodes/{running[0]['node_id']}/volumes")
    assert isinstance(volumes, list)
