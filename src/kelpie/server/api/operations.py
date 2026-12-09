# SPDX-License-Identifier: AGPL-3.0-or-later
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from kelpie.auth.access import Access
from kelpie.docker.client import ClusterReader
from kelpie.docker.views import STACK_LABEL, Obj
from kelpie.edge.hub import EndpointOffline, Target
from kelpie.locks import try_lock
from kelpie.models import Outcome, Role, Stack, StackType
from kelpie.monitor import record_drift
from kelpie.process import CommandTimeout, Result
from kelpie.server.api.adopt import own_service
from kelpie.server.deps import (
    DB,
    CurrentAccess,
    Reader,
    TargetDep,
    current_user,
    require_service_role,
    service_stack,
)

router = APIRouter(prefix="/api", tags=["operations"], dependencies=[Depends(current_user)])

COMPOSE_PROJECT_LABEL = "com.docker.compose.project"
MAX_REPLICAS = 1000


async def _finish(
    db: DB,
    access: Access,
    action: str,
    target: str,
    stack_id: uuid.UUID | None,
    results: list[Result],
    details: dict[str, Any] | None = None,
) -> None:
    failed = [r for r in results if not r.ok]
    access.audit(
        db,
        action,
        outcome=Outcome.FAILED if failed else Outcome.SUCCESS,
        target=target,
        stack_id=stack_id,
        details=details,
    )
    await db.commit()
    if failed:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, failed[0].summary())


@router.post("/services/{service_id}/restart", status_code=status.HTTP_204_NO_CONTENT)
async def restart_service(
    service_id: str, target: TargetDep, reader: Reader, db: DB, access: CurrentAccess
) -> None:
    """Replace the service's tasks with fresh ones, keeping its spec."""
    raw = await reader.service(service_id)
    await require_service_role(db, access, Role.OPERATOR, raw, action="service.restart")
    name = raw["Spec"]["Name"]
    stack = await _stack_of(db, target, raw)
    try:
        result = await target.cli.restart_service(name)
    except CommandTimeout as exc:
        raise HTTPException(status.HTTP_504_GATEWAY_TIMEOUT, str(exc)) from exc
    await _finish(db, access, "service.restart", name, stack.id if stack else None, [result])


async def _stack_of(db: DB, target: Target, raw: Obj) -> Stack | None:
    """The managed stack a service belongs to, if any."""
    name = service_stack(raw)
    if not name:
        return None
    return await db.scalar(
        select(Stack).where(Stack.name == name, Stack.endpoint_id == target.endpoint_id)
    )


@asynccontextmanager
async def _deploy_lock(request: Request, stack: Stack | None) -> AsyncIterator[None]:
    if stack is None:
        yield
        return
    async with try_lock(request.app.state.engine, f"deploy:{stack.id}") as acquired:
        if not acquired:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "A deployment of this stack is running. Try again later."
            )
        yield


async def _refresh_drift(request: Request, stack: Stack | None, reader: ClusterReader) -> None:
    """Show the change as drift right away instead of at the next periodic check."""
    if stack is None or stack.deployed_spec is None or stack.removed_at is not None:
        return
    services = await reader.services(label=f"{STACK_LABEL}={stack.name}")
    record_drift(stack, services, request.app.state.notifier.emit)


class Scale(BaseModel):
    replicas: int = Field(ge=0, le=MAX_REPLICAS)


@router.post("/services/{service_id}/scale", status_code=status.HTTP_204_NO_CONTENT)
async def scale_service(
    service_id: str,
    body: Scale,
    request: Request,
    target: TargetDep,
    reader: Reader,
    db: DB,
    access: CurrentAccess,
) -> None:
    """Set a replicated service's replica count until the next deploy of its stack."""
    raw = await reader.service(service_id)
    await require_service_role(db, access, Role.OPERATOR, raw, action="service.scale")
    if "Replicated" not in raw["Spec"].get("Mode", {}):
        raise HTTPException(status.HTTP_409_CONFLICT, "Only replicated services can be scaled.")
    name = raw["Spec"]["Name"]
    stack = await _stack_of(db, target, raw)
    async with _deploy_lock(request, stack):
        try:
            result = await target.cli.scale_service(name, body.replicas)
        except CommandTimeout as exc:
            raise HTTPException(status.HTTP_504_GATEWAY_TIMEOUT, str(exc)) from exc
        if result.ok:
            await _refresh_drift(request, stack, reader)
    await _finish(
        db,
        access,
        "service.scale",
        name,
        stack.id if stack else None,
        [result],
        {"replicas": body.replicas},
    )


@router.delete("/services/{service_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_service(
    service_id: str,
    request: Request,
    target: TargetDep,
    reader: Reader,
    db: DB,
    access: CurrentAccess,
) -> None:
    """Remove one service. A stack Kelpie deploys gets it back on its next deploy."""
    raw = await reader.service(service_id)
    await require_service_role(db, access, Role.OPERATOR, raw, action="service.remove")
    name = raw["Spec"]["Name"]
    if target.endpoint_id is None:
        own = await own_service(reader)
        if own is not None and own[0] == service_stack(raw):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"{name} is part of {own[0]}, the stack Kelpie runs in, and can't be removed here.",
            )
    stack = await _stack_of(db, target, raw)
    async with _deploy_lock(request, stack):
        try:
            result = await target.cli.remove_service(name)
        except CommandTimeout as exc:
            raise HTTPException(status.HTTP_504_GATEWAY_TIMEOUT, str(exc)) from exc
        if result.ok:
            await _refresh_drift(request, stack, reader)
    await _finish(db, access, "service.remove", name, stack.id if stack else None, [result])


@router.post("/stacks/{stack_id}/restart", status_code=status.HTTP_204_NO_CONTENT)
async def restart_stack(
    stack_id: uuid.UUID, request: Request, db: DB, access: CurrentAccess
) -> None:
    """Restart every service of a Swarm stack, or every container of a Compose project."""
    access.require(Role.OPERATOR, stack_id, action="stack.restart")
    stack = await db.get(Stack, stack_id)
    if stack is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stack not found.")
    try:
        target: Target = request.app.state.targets(stack.endpoint_id)
    except EndpointOffline as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    reader, cli = target.reader, target.cli
    if reader is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "No Docker connection configured.")
    async with try_lock(request.app.state.engine, f"deploy:{stack.id}") as acquired:
        if not acquired:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "A deployment of this stack is running. Try again later."
            )
        try:
            if stack.type == StackType.SWARM:
                services = await reader.services(label=f"{STACK_LABEL}={stack.name}")
                names = sorted(s["Spec"]["Name"] for s in services)
                results = [await cli.restart_service(n) for n in names]
            else:
                containers = await reader.containers(f"{COMPOSE_PROJECT_LABEL}={stack.name}")
                ids = [c["Id"] for c in containers]
                results = [await cli.restart_containers(ids)] if ids else []
        except CommandTimeout as exc:
            raise HTTPException(status.HTTP_504_GATEWAY_TIMEOUT, str(exc)) from exc
    if not results:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Nothing of {stack.name} is running.")
    await _finish(db, access, "stack.restart", stack.name, stack.id, results)
