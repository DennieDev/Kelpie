# SPDX-License-Identifier: AGPL-3.0-or-later
"""Server side of edge tunnels: one per connected endpoint, each with local sockets.

The docker CLI and aiodocker talk to `<dir>/docker.sock` as if it were the remote host's Docker
socket; `<dir>/agent.sock` reaches the agent's own API. Every connection to either socket becomes
a stream through the tunnel.
"""

import asyncio
import contextlib
import logging
import os
import shutil
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

import aiodocker
import httpx
from websockets.asyncio.client import ClientConnection, unix_connect

from swarmer.agents.pool import (
    CACHE_SECONDS,
    LIMITS,
    NODE_ID,
    TIMEOUT,
    Agent,
    AgentError,
    Agents,
    AgentUnavailable,
)
from swarmer.deploy.cli import DockerCli, SubprocessDockerCli
from swarmer.docker.client import (
    AiodockerReader,
    ClusterReader,
    DockerUnavailable,
    NotSwarmManager,
)
from swarmer.edge.mux import NODE_TARGET, Mux, Receive, Send, pipe

log = logging.getLogger(__name__)


@dataclass
class Target:
    """Where a stack's Docker commands and agent calls go."""

    name: str
    cli: DockerCli
    reader: ClusterReader | None
    agents: Agents | None
    endpoint_id: uuid.UUID | None = None


class EndpointOffline(Exception):
    pass


class TunnelAgents:
    """The agents at the far end of a tunnel.

    The edge agent answers for its own node, and for any node of a host that isn't in a Swarm.
    Calls for other nodes of a Swarm are relayed to the agents running there, if there are any.
    """

    def __init__(
        self, socket: Path, token: str, node_socket: Callable[[str], Awaitable[Path]]
    ) -> None:
        self.socket = socket
        self.token = token
        self.node_socket = node_socket
        self.node_id: str | None = None
        self.hostname: str | None = None
        self.version: str | None = None
        self.reader: ClusterReader | None = None
        self._clients: dict[Path, httpx.AsyncClient] = {}
        self._cache: list[Agent] = []
        self._cached_at = 0.0
        self._lock = asyncio.Lock()

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}

    @property
    def enabled(self) -> bool:
        return True

    def _own(self, node_id: str) -> bool:
        return self.node_id is None or node_id == self.node_id

    async def _socket(self, node_id: str) -> Path:
        if self._own(node_id):
            return self.socket
        if not NODE_ID.match(node_id):
            raise AgentUnavailable(f"No agent is reachable on node {node_id}.")
        return await self.node_socket(node_id)

    def _client(self, socket: Path) -> httpx.AsyncClient:
        if (client := self._clients.get(socket)) is None:
            client = self._clients[socket] = httpx.AsyncClient(
                base_url="http://agent",
                transport=httpx.AsyncHTTPTransport(uds=str(socket), limits=LIMITS),
                timeout=TIMEOUT,
                headers=self._headers(),
            )
        return client

    async def _probe(self, node: Mapping[str, Any]) -> Agent:
        node_id = str(node["ID"])
        hostname = node.get("Description", {}).get("Hostname") or None
        url = f"edge:{node_id}"
        try:
            data = await self.get(node_id, "/info")
        except (AgentUnavailable, AgentError) as exc:
            return Agent(url, node_id, hostname, None, error=str(exc))
        return Agent(url, data.get("node_id") or node_id, data.get("hostname"), data.get("version"))

    async def list(self, refresh: bool = False) -> list[Agent]:
        own = Agent("edge", self.node_id, self.hostname, self.version)
        if self.node_id is None or self.reader is None:
            return [own]
        async with self._lock:
            if refresh or time.monotonic() - self._cached_at > CACHE_SECONDS:
                try:
                    nodes = await self.reader.nodes()
                except (DockerUnavailable, NotSwarmManager):
                    nodes = []
                others = [
                    n
                    for n in nodes
                    if n.get("ID")
                    and n["ID"] != self.node_id
                    and n.get("Status", {}).get("State") == "ready"
                ]
                found = await asyncio.gather(*(self._probe(n) for n in others))
                self._cache = [own, *sorted(found, key=lambda a: a.hostname or "")]
                self._cached_at = time.monotonic()
            return self._cache

    async def _request(self, method: str, node_id: str, path: str, **kwargs: Any) -> Any:
        socket = await self._socket(node_id)
        try:
            response = await self._client(socket).request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            if self._own(node_id):
                raise AgentUnavailable(
                    f"Agent on {self.hostname or 'the endpoint'}: {exc}"
                ) from exc
            log.warning("%s %s on node %s through the tunnel: %r", method, path, node_id, exc)
            raise AgentUnavailable(
                f"No agent answers on node {node_id} ({type(exc).__name__}: {exc}). "
                "Run agents on every node of the endpoint."
            ) from exc
        if response.is_error:
            try:
                detail = response.json().get("detail", response.text)
            except ValueError:
                detail = response.text
            raise AgentError(response.status_code, str(detail))
        return response.json()

    async def get(self, node_id: str, path: str, params: dict[str, Any] | None = None) -> Any:
        return await self._request("GET", node_id, path, params=params)

    async def post(self, node_id: str, path: str, body: Any) -> Any:
        return await self._request("POST", node_id, path, json=body)

    @asynccontextmanager
    async def websocket(self, node_id: str, path: str) -> AsyncIterator[ClientConnection]:
        async with unix_connect(
            str(await self._socket(node_id)),
            f"ws://agent{path}",
            additional_headers=self._headers(),
            open_timeout=TIMEOUT,
            max_size=2**22,
        ) as ws:
            yield ws

    async def close(self) -> None:
        for client in self._clients.values():
            await client.aclose()
        self._clients.clear()


class Tunnel:
    def __init__(
        self,
        endpoint_id: uuid.UUID,
        name: str,
        directory: Path,
        send: Send,
        agent_token: str,
        command_timeout: float,
    ) -> None:
        self.endpoint_id = endpoint_id
        self.name = name
        self.directory = directory
        self.mux = Mux(send)
        self.docker_socket = directory / "docker.sock"
        self.agent_socket = directory / "agent.sock"
        self._servers: list[asyncio.Server] = []
        self._node_sockets: dict[str, Path] = {}
        self._node_lock = asyncio.Lock()
        self._runner: asyncio.Task[None] | None = None
        self._docker: aiodocker.Docker | None = None
        self.agents = TunnelAgents(self.agent_socket, agent_token, self.node_socket)
        self.command_timeout = command_timeout
        self.target: Target | None = None

    @property
    def docker_host(self) -> str:
        return f"unix://{self.docker_socket}"

    async def _listen(self, target: str, path: Path) -> None:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(path)
        server = await asyncio.start_unix_server(partial(self._serve, target), path=path)
        os.chmod(path, 0o600)
        self._servers.append(server)

    async def start(self, receive: Receive) -> Target:
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        await self._listen("docker", self.docker_socket)
        await self._listen("agent", self.agent_socket)
        self._runner = asyncio.create_task(self.mux.run(receive), name=f"edge-{self.name}")
        self._docker = aiodocker.Docker(url=self.docker_host)
        reader = AiodockerReader(self._docker)
        self.agents.reader = reader
        self.target = Target(
            self.name,
            SubprocessDockerCli(self.docker_host, self.command_timeout),
            reader,
            self.agents,
            self.endpoint_id,
        )
        return self.target

    async def node_socket(self, node_id: str) -> Path:
        """A local socket whose connections reach the agent on another node of the Swarm."""
        async with self._node_lock:
            if (path := self._node_sockets.get(node_id)) is None:
                path = self.directory / f"n-{node_id}.sock"
                await self._listen(NODE_TARGET + node_id, path)
                self._node_sockets[node_id] = path
            return path

    async def _serve(
        self, target: str, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            stream = await self.mux.open(target)
        except ConnectionError:
            writer.close()
            return
        await pipe(stream, reader, writer)

    async def wait(self) -> None:
        if self._runner is not None:
            with contextlib.suppress(asyncio.CancelledError):
                await self._runner

    async def close(self) -> None:
        if self._runner is not None:
            self._runner.cancel()
        self.mux.close()
        for server in self._servers:
            server.close()
        if self._docker is not None:
            await self._docker.close()
        await self.agents.close()
        shutil.rmtree(self.directory, ignore_errors=True)


class EdgeHub:
    def __init__(self, socket_root: Path, command_timeout: float) -> None:
        self.socket_root = socket_root
        self.command_timeout = command_timeout
        self.tunnels: dict[uuid.UUID, Tunnel] = {}

    def get(self, endpoint_id: uuid.UUID) -> Tunnel | None:
        return self.tunnels.get(endpoint_id)

    def by_name(self, name: str) -> Tunnel | None:
        return next((t for t in self.tunnels.values() if t.name == name), None)

    async def open(
        self, endpoint_id: uuid.UUID, name: str, send: Send, receive: Receive, agent_token: str
    ) -> Tunnel:
        """Start a tunnel for a freshly connected agent, replacing an older connection."""
        if (old := self.tunnels.pop(endpoint_id, None)) is not None:
            await old.close()
        # Short paths: unix socket paths are limited to about 100 bytes.
        directory = self.socket_root / endpoint_id.hex[:12]
        tunnel = Tunnel(endpoint_id, name, directory, send, agent_token, self.command_timeout)
        await tunnel.start(receive)
        self.tunnels[endpoint_id] = tunnel
        return tunnel

    async def release(self, tunnel: Tunnel) -> None:
        if self.tunnels.get(tunnel.endpoint_id) is tunnel:
            del self.tunnels[tunnel.endpoint_id]
        await tunnel.close()

    async def disconnect(self, endpoint_id: uuid.UUID) -> None:
        if (tunnel := self.tunnels.pop(endpoint_id, None)) is not None:
            await tunnel.close()

    async def close(self) -> None:
        for tunnel in list(self.tunnels.values()):
            await tunnel.close()
        self.tunnels.clear()
        shutil.rmtree(self.socket_root, ignore_errors=True)


class Targets:
    """Resolves an endpoint ID to its target; None is the Swarm or host Swarmer runs on."""

    def __init__(self, local: Callable[[], Target], hub: EdgeHub) -> None:
        self.local = local
        self.hub = hub

    def __call__(self, endpoint_id: uuid.UUID | None) -> Target:
        if endpoint_id is None:
            return self.local()
        tunnel = self.hub.get(endpoint_id)
        if tunnel is None or tunnel.target is None:
            raise EndpointOffline("The agent on this stack's endpoint is not connected.")
        return tunnel.target
