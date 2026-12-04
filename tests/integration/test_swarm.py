# SPDX-License-Identifier: AGPL-3.0-or-later
"""Deploys through the API to a real multi-node Swarm. Start one with tests/integration/swarm.sh."""

import asyncio
import json
import os
import subprocess
import time
import uuid
from collections.abc import AsyncIterator, Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from kelpie.server.app import create_app
from kelpie.sops import Sops, generate_age_key
from tests.conftest import SOPS_BINARY, TEST_DOCKER_HOST, client_for, make_settings
from tests.gitrepo import Repo

DOCKER_HOST = TEST_DOCKER_HOST
AGENT_URLS = os.environ.get("KELPIE_TEST_AGENT_URLS")
AGENT_TOKEN = os.environ.get("KELPIE_TEST_AGENT_TOKEN")
NODE_PREFIX = os.environ.get("KELPIE_SWARM_NAME", "kelpie-swarm")
PASSWORD = "integration admin password"
FINISHED = {"succeeded", "failed", "cancelled"}

pytestmark = [pytest.mark.postgres, pytest.mark.swarm]

needs_agents = pytest.mark.skipif(not AGENT_URLS, reason="no agents in the test Swarm")


def docker(*args: str, check: bool = True) -> str:
    assert DOCKER_HOST
    return subprocess.run(
        ["docker", *args],
        env={**os.environ, "DOCKER_HOST": DOCKER_HOST},
        check=check,
        capture_output=True,
        text=True,
    ).stdout


def on_node(node: str, *args: str) -> None:
    subprocess.run(["docker", "exec", f"{NODE_PREFIX}-{node}", *args], check=True)


def service(stack: str, name: str = "app") -> dict[str, Any]:
    result: dict[str, Any] = json.loads(docker("service", "inspect", f"{stack}_{name}"))[0]
    return result


# The test containers' main process is a shell or sleep that ignores SIGTERM, so without this
# every stopped task holds up updates and teardown for Docker's default 10 seconds.
STOP = "1s"


def compose(command: str = "sleep 3600", replicas: int = 1, extra: str = "", top: str = "") -> str:
    return (
        "services:\n"
        "  app:\n"
        "    image: busybox:1.37\n"
        f"    command: {command}\n"
        f"    stop_grace_period: {STOP}\n"
        "    deploy:\n"
        f"      replicas: {replicas}\n"
        "      update_config:\n"
        "        monitor: 3s\n"
        f"{extra}{top}"
    )


class Kelpie:
    def __init__(self, client: httpx.AsyncClient, origin: Repo, stack: str) -> None:
        self.client = client
        self.origin = origin
        self.stack = stack
        self.repo_id: str | None = None

    def write(self, content: str, file: str = "compose.yaml") -> None:
        self.origin.write(f"stacks/{self.stack}/{file}", content)

    async def add_repository(self, mode: str = "auto") -> None:
        response = await self.client.post(
            "/api/repositories",
            json={
                "name": "infra",
                "url": self.origin.url,
                "poll_interval": 0,
                "default_deploy_mode": mode,
            },
        )
        assert response.status_code == 201, response.text
        self.repo_id = response.json()["id"]

    async def push(self, message: str) -> None:
        self.origin.commit(message)
        response = await self.client.post(f"/api/repositories/{self.repo_id}/sync")
        assert response.status_code == 200, response.text

    async def stack_info(self) -> dict[str, Any]:
        stacks = (await self.client.get("/api/stacks")).json()
        [found] = [s for s in stacks if s["name"] == self.stack]
        result: dict[str, Any] = found
        return result

    async def latest_deployment(self) -> dict[str, Any]:
        info = await self.stack_info()
        deployments = (await self.client.get(f"/api/stacks/{info['id']}/deployments")).json()
        assert deployments, "no deployment was queued"
        result: dict[str, Any] = deployments[0]
        return result

    async def wait(self, deployment_id: str, timeout: float = 180) -> dict[str, Any]:
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            d: dict[str, Any] = (await self.client.get(f"/api/deployments/{deployment_id}")).json()
            if d["status"] in FINISHED:
                return d
            assert asyncio.get_running_loop().time() < deadline, f"stuck at {d['stage']}"
            await asyncio.sleep(1)

    async def deployed(self, timeout: float = 180) -> dict[str, Any]:
        return await self.wait((await self.latest_deployment())["id"], timeout)

    async def deploy(self, revision_id: str | None = None) -> dict[str, Any]:
        info = await self.stack_info()
        response = await self.client.post(
            f"/api/stacks/{info['id']}/deploy", json={"revision_id": revision_id}
        )
        assert response.status_code == 202, response.text
        return await self.wait(response.json()["id"])

    async def until(
        self, check: Callable[[dict[str, Any]], bool], timeout: float = 60
    ) -> dict[str, Any]:
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            info = await self.stack_info()
            if check(info):
                return info
            assert asyncio.get_running_loop().time() < deadline, info
            await asyncio.sleep(1)


NODES = ("manager", "worker1", "worker2")


def _cleanup(stack: str) -> None:
    docker("stack", "rm", stack, check=False)
    docker("compose", "--project-name", stack, "down", "--remove-orphans", check=False)
    # Workers drop a stack's network a while after `stack rm` returns. A new stack created
    # before that can get the same subnet and fail with "Pool overlaps".
    for _ in range(60):
        leftover = [
            node
            for node in NODES
            if subprocess.run(
                [
                    "docker",
                    "exec",
                    f"{NODE_PREFIX}-{node}",
                    "docker",
                    "network",
                    "ls",
                    "--quiet",
                    "--filter",
                    f"label=com.docker.stack.namespace={stack}",
                ],
                capture_output=True,
                text=True,
                check=False,
            ).stdout.strip()
        ]
        if not leftover:
            break
        time.sleep(1)
    secrets = docker(
        "secret", "ls", "--quiet", "--filter", f"label=com.docker.stack.namespace={stack}"
    ).split()
    if secrets:
        docker("secret", "rm", *secrets, check=False)


@pytest.fixture
def sops() -> Sops | None:
    return Sops(SOPS_BINARY, generate_age_key()) if SOPS_BINARY else None


@pytest.fixture
async def kelpie(clean_db: str, tmp_path: Path, sops: Sops | None) -> AsyncIterator[Kelpie]:
    stack = f"it{uuid.uuid4().hex[:8]}"
    settings = make_settings(
        database_url=SecretStr(clean_db),
        initial_admin_password=SecretStr(PASSWORD),
        docker_host=DOCKER_HOST,
        background_jobs=True,
        drift_interval=timedelta(seconds=2),
        deploy_timeout=timedelta(seconds=120),
        agent_urls=AGENT_URLS,
        agent_token=SecretStr(AGENT_TOKEN) if AGENT_TOKEN else None,
        age_key=SecretStr(sops.age_key) if sops and sops.age_key else None,
        sops_binary=SOPS_BINARY or "sops",
    )
    try:
        async for client in client_for(create_app(settings)):
            response = await client.post(
                "/api/auth/login", json={"username": "admin", "password": PASSWORD}
            )
            assert response.status_code == 204, response.text
            yield Kelpie(client, Repo(tmp_path / "origin"), stack)
    finally:
        _cleanup(stack)


async def test_deploys_and_updates_from_git(kelpie: Kelpie) -> None:
    kelpie.write(compose(replicas=3))
    await kelpie.add_repository()
    await kelpie.push("Add app")

    first = await kelpie.deployed()
    assert first["status"] == "succeeded", first["error"]
    svc = service(kelpie.stack)
    assert svc["Spec"]["Mode"]["Replicated"]["Replicas"] == 3
    labels = svc["Spec"]["Labels"]
    assert labels["kelpie.stack"] == kelpie.stack
    assert labels["kelpie.commit"] == kelpie.origin.head()
    tasks = docker(
        "service",
        "ps",
        "--filter",
        "desired-state=running",
        "--format",
        "{{.Node}}",
        f"{kelpie.stack}_app",
    )
    assert len(set(tasks.split())) > 1, "tasks should spread over several nodes"

    kelpie.write(compose(replicas=2, extra="    environment:\n      MODE: prod\n"))
    await kelpie.push("Scale down")
    second = await kelpie.deployed()
    assert second["id"] != first["id"]
    assert second["status"] == "succeeded", second["error"]
    svc = service(kelpie.stack)
    assert svc["Spec"]["Mode"]["Replicated"]["Replicas"] == 2
    assert "MODE=prod" in svc["Spec"]["TaskTemplate"]["ContainerSpec"]["Env"]

    info = await kelpie.stack_info()
    assert info["last_good_revision"]["commit"] == kelpie.origin.head()


async def test_failed_rollout_keeps_desired_state_until_rollback(kelpie: Kelpie) -> None:
    kelpie.write(compose())
    await kelpie.add_repository()
    await kelpie.push("Add app")
    good = await kelpie.deployed()
    assert good["status"] == "succeeded", good["error"]
    good_commit = kelpie.origin.head()

    kelpie.write(compose(command="sh -c 'exit 3'"))
    await kelpie.push("Break it")
    bad = await kelpie.deployed()
    assert bad["status"] == "failed"
    assert bad["stage"] == "converge"

    info = await kelpie.stack_info()
    assert info["latest_revision"]["commit"] == kelpie.origin.head()
    assert info["last_good_revision"]["commit"] == good_commit

    rollback = await kelpie.deploy(info["last_good_revision"]["id"])
    assert rollback["status"] == "succeeded", rollback["error"]
    args = service(kelpie.stack)["Spec"]["TaskTemplate"]["ContainerSpec"]["Args"]
    assert args == ["sleep", "3600"]


async def test_preflight_refuses_missing_external_network(kelpie: Kelpie) -> None:
    kelpie.write(
        compose(
            extra="    networks: [shared]\n",
            top="networks:\n  shared:\n    external: true\n    name: does-not-exist\n",
        )
    )
    await kelpie.add_repository()
    await kelpie.push("Add app")
    d = await kelpie.deployed()
    assert d["status"] == "failed"
    assert d["stage"] == "preflight"
    assert "does-not-exist" in d["error"]
    assert docker("service", "ls", "--quiet", "--filter", f"name={kelpie.stack}_") == ""


async def test_preflight_refuses_a_port_another_stack_publishes(
    kelpie: Kelpie, tmp_path: Path
) -> None:
    other = f"{kelpie.stack}x"
    (tmp_path / "other.yaml").write_text(compose(extra='    ports: ["28431:80"]\n'))
    docker("stack", "deploy", "--detach=true", "-c", str(tmp_path / "other.yaml"), other)
    try:
        kelpie.write(compose(extra='    ports: ["28431:80"]\n'))
        await kelpie.add_repository()
        await kelpie.push("Add app")
        d = await kelpie.deployed()
        assert d["status"] == "failed"
        assert d["stage"] == "preflight"
        assert d["error"] == f"Port 28431/tcp is already published by {other}_app."
    finally:
        _cleanup(other)


@needs_agents
async def test_preflight_checks_bind_mounts_on_every_node(kelpie: Kelpie) -> None:
    path = f"/srv/{kelpie.stack}"
    on_node("manager", "mkdir", "-p", path)
    kelpie.write(
        compose(
            replicas=3,
            extra=(
                f"    volumes:\n      - type: bind\n        source: {path}\n        target: /data\n"
            ),
        )
    )
    await kelpie.add_repository()
    await kelpie.push("Add app")
    d = await kelpie.deployed()
    assert d["status"] == "failed"
    assert d["stage"] == "preflight"
    assert "worker1" in d["error"]
    assert "worker2" in d["error"]
    assert "manager" not in d["error"]

    for node in ("worker1", "worker2"):
        on_node(node, "mkdir", "-p", path)
    retry = await kelpie.deploy()
    assert retry["status"] == "succeeded", retry["error"]


async def test_manual_changes_show_up_as_drift(kelpie: Kelpie) -> None:
    kelpie.write(compose())
    await kelpie.add_repository()
    await kelpie.push("Add app")
    assert (await kelpie.deployed())["status"] == "succeeded"
    assert (await kelpie.stack_info())["drift"] == []

    docker("service", "scale", "--detach", f"{kelpie.stack}_app=2")
    drifted = await kelpie.until(lambda s: bool(s["drift"]))
    assert any("app" in line for line in drifted["drift"])

    assert (await kelpie.deploy())["status"] == "succeeded"
    await kelpie.until(lambda s: s["drift"] == [])
    assert service(kelpie.stack)["Spec"]["Mode"]["Replicated"]["Replicas"] == 1


@pytest.mark.sops
async def test_secrets_are_rotated_with_a_rolling_update(kelpie: Kelpie, sops: Sops | None) -> None:
    assert sops is not None
    recipients = [str(sops.recipient)]
    secret_compose = compose(
        extra="    secrets: [token]\n",
        top="secrets:\n  token:\n    environment: TOKEN\n",
    )
    kelpie.write(secret_compose)
    kelpie.write((await sops.encrypt({"TOKEN": "one"}, recipients)).decode(), "secrets.env")
    await kelpie.add_repository()
    await kelpie.push("Add app")
    assert (await kelpie.deployed())["status"] == "succeeded"
    [first] = docker(
        "secret", "ls", "--format", "{{.Name}}", "--filter", f"name={kelpie.stack}_token_"
    ).split()

    kelpie.write((await sops.encrypt({"TOKEN": "two"}, recipients)).decode(), "secrets.env")
    await kelpie.push("Rotate")
    d = await kelpie.deployed()
    assert d["status"] == "succeeded", d["error"]
    [second] = docker(
        "secret", "ls", "--format", "{{.Name}}", "--filter", f"name={kelpie.stack}_token_"
    ).split()
    assert second != first
    mounted = service(kelpie.stack)["Spec"]["TaskTemplate"]["ContainerSpec"]["Secrets"]
    assert [s["SecretName"] for s in mounted] == [second]


async def test_compose_stack_runs_on_the_host(kelpie: Kelpie) -> None:
    kelpie.write("type: compose\n", "kelpie.yaml")
    kelpie.write(
        "services:\n  app:\n    image: busybox:1.37\n    command: sleep 3600\n"
        f"    stop_grace_period: {STOP}\n"
    )
    await kelpie.add_repository()
    await kelpie.push("Add app")
    d = await kelpie.deployed()
    assert d["status"] == "succeeded", d["error"]
    running = docker(
        "ps",
        "--format",
        "{{.Names}}",
        "--filter",
        f"label=com.docker.compose.project={kelpie.stack}",
    )
    assert running.split() == [f"{kelpie.stack}-app-1"]


LEGACY = """services:
  api:
    image: busybox:1.37
    command: ["sh", "-c", "echo $$GREETING; sleep 3600"]
    stop_grace_period: 1s
    environment:
      GREETING: hello
    volumes:
      - data:/data
    networks: [backend]
    healthcheck:
      test: ["CMD", "true"]
      interval: 5s
    deploy:
      replicas: 2
      resources:
        limits:
          memory: 64M
      update_config:
        order: start-first
  worker:
    image: busybox:1.37
    command: sleep 3600
    stop_grace_period: 1s
    networks: [backend]
    deploy:
      mode: global
networks:
  backend:
    driver: overlay
volumes:
  data:
"""


async def test_adopted_stack_deploys_without_restarting_tasks(
    kelpie: Kelpie, tmp_path: Path
) -> None:
    legacy = f"{kelpie.stack}legacy"
    (tmp_path / "legacy.yaml").write_text(LEGACY)
    docker("stack", "deploy", "--detach=false", "-c", str(tmp_path / "legacy.yaml"), legacy)
    try:
        before = set(
            docker("stack", "ps", "--quiet", "--filter", "desired-state=running", legacy).split()
        )
        assert len(before) == 5

        kelpie.write(compose())
        await kelpie.add_repository(mode="manual")
        await kelpie.push("Add app")
        found = (await kelpie.client.get("/api/unmanaged")).json()
        assert {
            "name": legacy,
            "type": "swarm",
            "endpoint": None,
            "services": 2,
            "name_taken": False,
        } in found

        generated = (await kelpie.client.get(f"/api/unmanaged/swarm/{legacy}")).json()
        response = await kelpie.client.post(
            f"/api/unmanaged/swarm/{legacy}/adopt",
            json={"repository_id": kelpie.repo_id, "compose": generated["compose"]},
        )
        assert response.status_code == 200, response.text

        adopted = Kelpie(kelpie.client, kelpie.origin, legacy)
        d = await adopted.deploy()
        assert d["status"] == "succeeded", d["error"]
        assert service(legacy, "api")["Spec"]["Labels"]["kelpie.stack"] == legacy
        after = set(
            docker("stack", "ps", "--quiet", "--filter", "desired-state=running", legacy).split()
        )
        assert after == before, "adopting should not replace running tasks"
    finally:
        _cleanup(legacy)


@needs_agents
async def test_stack_page_shows_containers_with_logs(kelpie: Kelpie) -> None:
    kelpie.write(compose(command="sh -c 'echo hello from the app; sleep 3600'", replicas=2))
    await kelpie.add_repository()
    await kelpie.push("Add app")
    assert (await kelpie.deployed())["status"] == "succeeded"

    info = await kelpie.stack_info()
    data = (await kelpie.client.get(f"/api/stacks/{info['id']}/containers")).json()
    [app] = data["services"]
    running = [c for c in app["containers"] if c["state"] == "running"]
    assert len(running) == 2
    assert {c["name"] for c in running} == {f"{kelpie.stack}_app.1", f"{kelpie.stack}_app.2"}

    for c in running:
        logs = await kelpie.client.get(f"/api/stacks/{info['id']}/containers/{c['ref']}/logs")
        assert logs.status_code == 200, logs.text
        assert any("hello from the app" in line for line in logs.json()["lines"])
    detail = (
        await kelpie.client.get(f"/api/stacks/{info['id']}/containers/{running[0]['ref']}")
    ).json()
    assert detail["service"] == "app"
    assert detail["node"] in {"manager", "worker1", "worker2"}
