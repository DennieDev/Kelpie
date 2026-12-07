# SPDX-License-Identifier: AGPL-3.0-or-later
"""CPU, memory, and disk usage of every node: collected from the agents, kept for an hour.

The history lives in memory only: it is for seeing what a node is doing now, not for trends.
"""

import asyncio
import logging
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

from pydantic import BaseModel, ValidationError
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kelpie.agent.system import FilesystemUsage, SystemStats
from kelpie.agents.pool import AgentError, Agents, AgentUnavailable
from kelpie.edge.hub import EdgeHub, Tunnel
from kelpie.models import DiskAlert, EventType
from kelpie.notifications import Event, Notifier

log = logging.getLogger(__name__)

INTERVAL = 30.0
HISTORY = 120
# A disk that hovers around the threshold would otherwise alert on every check.
RECOVERY_MARGIN = 5.0


class Point(BaseModel):
    at: float
    cpu: float
    memory: float
    disk: float | None


class HostMetrics(BaseModel):
    key: str
    name: str
    node_id: str | None = None
    endpoint_id: uuid.UUID | None = None
    endpoint: str | None = None
    stats: SystemStats | None = None
    # When `stats` was read; older than a couple of intervals means the agent stopped answering.
    at: float | None = None
    error: str | None = None
    history: list[Point] = []


@dataclass
class _Host:
    key: str
    name: str
    node_id: str | None = None
    endpoint_id: uuid.UUID | None = None
    endpoint: str | None = None
    stats: SystemStats | None = None
    at: float | None = None
    error: str | None = None
    history: deque[Point] = field(default_factory=lambda: deque(maxlen=HISTORY))

    def view(self) -> HostMetrics:
        return HostMetrics(
            key=self.key,
            name=self.name,
            node_id=self.node_id,
            endpoint_id=self.endpoint_id,
            endpoint=self.endpoint,
            stats=self.stats,
            at=self.at,
            error=self.error,
            history=list(self.history),
        )


def _percent(part: int, whole: int) -> float:
    return round(100 * part / whole, 1) if whole else 0.0


def _point(stats: SystemStats, at: float) -> Point:
    return Point(
        at=at,
        cpu=stats.cpu_percent,
        memory=_percent(stats.memory.used, stats.memory.total),
        disk=max((fs.percent for fs in stats.filesystems), default=None),
    )


def _size(value: int) -> str:
    size = float(value)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{value} B"


def _label(host: _Host) -> str:
    if host.endpoint is None or host.name == host.endpoint:
        return host.name
    return f"{host.name} ({host.endpoint})"


class Metrics:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        notifier: Notifier,
        agents: Callable[[], Agents | None],
        edge: EdgeHub | None = None,
        disk_alert_percent: float = 90.0,
    ) -> None:
        self.sessionmaker = sessionmaker
        self.notifier = notifier
        self.agents = agents
        self.edge = edge
        self.threshold = disk_alert_percent
        self.hosts: dict[str, _Host] = {}

    def snapshot(self) -> list[HostMetrics]:
        return [h.view() for h in sorted(self.hosts.values(), key=lambda h: h.name)]

    async def _read(self, agents: Agents, node_id: str) -> SystemStats | str:
        try:
            data: Any = await agents.get(node_id, "/stats")
        except AgentError as exc:
            if exc.status == 404:
                return "The agent is older than the server and doesn't report usage yet."
            return exc.detail
        except AgentUnavailable as exc:
            return str(exc)
        try:
            return SystemStats.model_validate(data)
        except ValidationError:
            return "The agent sent usage figures in an unknown format."

    async def _endpoint_hosts(self, tunnel: Tunnel) -> list[tuple[_Host, Agents, str]]:
        """The edge agent's host, and the other nodes of its Swarm that run an agent."""
        found: list[tuple[_Host, Agents, str]] = []
        for agent in await tunnel.agents.list():
            own = agent.node_id is None or agent.node_id == tunnel.agents.node_id
            if not own and (agent.error or agent.node_id is None):
                continue
            key = f"endpoint:{tunnel.endpoint_id}"
            name = tunnel.name
            if not own:
                key = f"{key}:{agent.node_id}"
                name = agent.hostname or str(agent.node_id)
            host = self.hosts.setdefault(key, _Host(key, name))
            host.name = name
            host.node_id = agent.node_id
            host.endpoint_id = tunnel.endpoint_id
            host.endpoint = tunnel.name
            found.append((host, tunnel.agents, agent.node_id or ""))
        return found

    async def collect(self) -> None:
        found: list[tuple[_Host, Agents, str]] = []
        agents = self.agents()
        if agents is not None and agents.enabled:
            for agent in await agents.list():
                if agent.node_id is None:
                    continue
                host = self.hosts.setdefault(
                    agent.node_id, _Host(agent.node_id, agent.hostname or agent.node_id)
                )
                host.node_id = agent.node_id
                host.name = agent.hostname or host.name
                found.append((host, agents, agent.node_id))
        if self.edge is not None:
            for tunnel in list(self.edge.tunnels.values()):
                if tunnel.target is None:
                    continue
                found.extend(await self._endpoint_hosts(tunnel))

        results = await asyncio.gather(*(self._read(a, node_id) for _, a, node_id in found))
        now = time.time()
        fresh: list[_Host] = []
        for (host, _, _), result in zip(found, results, strict=True):
            if isinstance(result, str):
                host.error = result
                continue
            host.stats, host.at, host.error = result, now, None
            host.history.append(_point(result, now))
            fresh.append(host)

        seen = {host.key for host, _, _ in found}
        for key, host in list(self.hosts.items()):
            if key in seen:
                continue
            # Gone from the cluster, or its agent stopped answering: keep the last figures for
            # as long as the history reaches back, then forget the host.
            if host.at is None or now - host.at > HISTORY * INTERVAL:
                del self.hosts[key]
            else:
                host.error = "The agent didn't answer."

        if self.threshold > 0 and fresh:
            await self.check_disks(fresh)

    async def check_disks(self, hosts: list[_Host]) -> None:
        async with self.sessionmaker() as db:
            keys = [h.key for h in hosts]
            alerts = await db.scalars(select(DiskAlert).where(DiskAlert.host.in_(keys)))
            raised = {(a.host, a.path) for a in alerts}
            for host in hosts:
                if host.stats is None:
                    continue
                paths = set()
                for fs in host.stats.filesystems:
                    paths.add(fs.path)
                    alerted = (host.key, fs.path) in raised
                    if not alerted and fs.percent >= self.threshold:
                        await self._raise(db, host, fs)
                    elif alerted and fs.percent < self.threshold - RECOVERY_MARGIN:
                        await self._clear(db, host, fs)
                # An unmounted filesystem can't recover; drop its alert quietly.
                gone = [p for h, p in raised if h == host.key and p not in paths]
                if gone:
                    await db.execute(
                        delete(DiskAlert).where(
                            DiskAlert.host == host.key, DiskAlert.path.in_(gone)
                        )
                    )
            await db.commit()

    def _event(self, kind: EventType, title: str, host: _Host, fs: FilesystemUsage) -> Event:
        if host.node_id is None:
            link = "/endpoints"
        elif host.endpoint is None:
            link = f"/nodes/{host.node_id}"
        else:
            link = f"/nodes/{host.node_id}?{urlencode({'endpoint': host.endpoint})}"
        return Event(
            kind,
            title,
            f"{fs.path}: {_size(fs.used)} of {_size(fs.total)} used, {_size(fs.free)} free",
            link=link,
            data={
                "host": host.name,
                "node_id": host.node_id,
                "endpoint_id": str(host.endpoint_id) if host.endpoint_id else None,
                "endpoint": host.endpoint,
                "path": fs.path,
                "percent": fs.percent,
                "total": fs.total,
                "used": fs.used,
                "free": fs.free,
            },
            fields=[
                ("Host", _label(host)),
                ("Used", f"{fs.percent:.0f}%"),
                ("Free", _size(fs.free)),
            ],
        )

    async def _raise(self, db: AsyncSession, host: _Host, fs: FilesystemUsage) -> None:
        # Two servers overlap for a moment during an upgrade; only the one whose row lands
        # sends the alert.
        inserted = await db.scalar(
            insert(DiskAlert)
            .values(id=uuid.uuid4(), host=host.key, path=fs.path, percent=fs.percent)
            .on_conflict_do_nothing(index_elements=["host", "path"])
            .returning(DiskAlert.id)
        )
        if inserted is not None:
            title = f"{fs.path} on {_label(host)} is {fs.percent:.0f}% full"
            self.notifier.emit(self._event(EventType.DISK_FULL, title, host, fs))

    async def _clear(self, db: AsyncSession, host: _Host, fs: FilesystemUsage) -> None:
        deleted = await db.scalar(
            delete(DiskAlert)
            .where(DiskAlert.host == host.key, DiskAlert.path == fs.path)
            .returning(DiskAlert.id)
        )
        if deleted is not None:
            title = f"{fs.path} on {_label(host)} is down to {fs.percent:.0f}%"
            self.notifier.emit(self._event(EventType.DISK_RECOVERED, title, host, fs))
