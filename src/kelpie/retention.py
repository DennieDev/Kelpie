# SPDX-License-Identifier: AGPL-3.0-or-later
"""Deletes old deployments, revisions, audit entries, and stacks long removed from git."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, exists, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from kelpie.auth.access import record
from kelpie.docker.client import DockerUnavailable, NotSwarmManager
from kelpie.docker.running import stack_running
from kelpie.edge.hub import EndpointOffline, Target
from kelpie.locks import try_lock
from kelpie.models import AuditEntry, Deployment, DeploymentStatus, Revision, Stack

FINISHED = [s.value for s in DeploymentStatus if s.finished]


@dataclass(frozen=True)
class Retention:
    deployments: timedelta
    keep: int
    audit: timedelta


@dataclass
class Pruned:
    deployments: int = 0
    revisions: int = 0
    audit_entries: int = 0


async def prune(db: AsyncSession, retention: Retention) -> Pruned:
    now = datetime.now(UTC)
    pruned = Pruned()
    if retention.deployments:
        cutoff = now - retention.deployments
        ranked = select(
            Deployment.id,
            func.row_number()
            .over(partition_by=Deployment.stack_id, order_by=Deployment.created_at.desc())
            .label("rank"),
        ).subquery()
        old_deployments = await db.execute(
            delete(Deployment).where(
                Deployment.created_at < cutoff,
                Deployment.status.in_(FINISHED),
                Deployment.id.in_(select(ranked.c.id).where(ranked.c.rank > retention.keep)),
            )
        )
        pruned.deployments = old_deployments.rowcount  # type: ignore[attr-defined]

        ranked_revisions = select(
            Revision.id,
            func.row_number()
            .over(partition_by=Revision.stack_id, order_by=Revision.created_at.desc())
            .label("rank"),
        ).subquery()
        old_revisions = await db.execute(
            delete(Revision).where(
                Revision.created_at < cutoff,
                Revision.id.in_(
                    select(ranked_revisions.c.id).where(ranked_revisions.c.rank > retention.keep)
                ),
                ~exists().where(Deployment.revision_id == Revision.id),
                ~exists().where(Stack.last_good_revision_id == Revision.id),
            )
        )
        pruned.revisions = old_revisions.rowcount  # type: ignore[attr-defined]
    if retention.audit:
        cutoff = now - retention.audit
        old_audit = await db.execute(delete(AuditEntry).where(AuditEntry.at < cutoff))
        pruned.audit_entries = old_audit.rowcount  # type: ignore[attr-defined]
    await db.commit()
    return pruned


async def forget_removed_stacks(
    engine: AsyncEngine,
    sessionmaker: async_sessionmaker[AsyncSession],
    targets: Callable[[uuid.UUID | None], Target],
    after: timedelta,
) -> list[str]:
    """Delete stacks removed from git more than `after` ago that have nothing left running.

    A stack that still runs keeps its record, so it can still be taken down from its page.
    """
    if not after:
        return []
    cutoff = datetime.now(UTC) - after
    async with sessionmaker() as db:
        candidates = [
            (s.id, s.repository_id)
            for s in await db.scalars(select(Stack).where(Stack.removed_at < cutoff))
        ]
    forgotten = []
    for stack_id, repository_id in candidates:
        # Syncing holds this lock, so the folder can't come back while the stack is deleted.
        async with try_lock(engine, f"sync:{repository_id}") as acquired:
            if not acquired:
                continue
            async with sessionmaker() as db:
                stack = await db.get(Stack, stack_id)
                if stack is None or stack.removed_at is None or stack.removed_at >= cutoff:
                    continue
                try:
                    reader = targets(stack.endpoint_id).reader
                    if reader is None or await stack_running(reader, stack):
                        continue
                except (EndpointOffline, DockerUnavailable, NotSwarmManager):
                    continue
                record(
                    db,
                    "stack.forget",
                    target=stack.name,
                    stack_id=stack.id,
                    details={"path": stack.path, "removed_at": stack.removed_at.isoformat()},
                )
                forgotten.append(stack.name)
                await db.delete(stack)
                await db.commit()
    return forgotten
