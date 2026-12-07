# SPDX-License-Identifier: AGPL-3.0-or-later
import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from kelpie.models import Role, ServiceImage, Stack
from kelpie.server.deps import DB, CurrentAccess, current_user

router = APIRouter(prefix="/api", tags=["vulnerabilities"], dependencies=[Depends(current_user)])


class ServiceScanOut(BaseModel):
    stack_id: uuid.UUID
    stack_name: str
    service: str
    image: str
    digest: str | None
    scanned_at: datetime | None
    error: str | None
    counts: dict[str, int]
    findings: list[dict[str, Any]] | None = None


class ScansOut(BaseModel):
    enabled: bool
    # Why scanning is off, when it is.
    reason: str | None
    services: list[ServiceScanOut]


def _out(row: ServiceImage, findings: bool) -> ServiceScanOut:
    scan = row.scan
    counts = {
        "critical": scan.critical if scan else 0,
        "high": scan.high if scan else 0,
        "medium": scan.medium if scan else 0,
        "low": scan.low if scan else 0,
        "unknown": scan.unknown if scan else 0,
    }
    return ServiceScanOut(
        stack_id=row.stack_id,
        stack_name=row.stack.name,
        service=row.service,
        image=row.image,
        digest=row.digest,
        scanned_at=scan.scanned_at if scan else None,
        error=scan.error if scan else None,
        counts=counts,
        findings=(scan.findings if scan else []) if findings else None,
    )


def _wrap(request: Request, services: list[ServiceScanOut]) -> ScansOut:
    return ScansOut(
        enabled=request.app.state.scanner is not None,
        reason=request.app.state.scan_off_reason,
        services=services,
    )


@router.get("/vulnerabilities")
async def list_scans(request: Request, db: DB, access: CurrentAccess) -> ScansOut:
    """Scan results for every service the user can see, without the findings themselves."""
    query = select(ServiceImage).options(selectinload(ServiceImage.stack))
    if not access.can(Role.VIEWER):
        query = query.where(ServiceImage.stack_id.in_(list(access.stack_roles)))
    rows = await db.scalars(query)
    services = sorted((_out(r, False) for r in rows), key=lambda s: (s.stack_name, s.service))
    return _wrap(request, services)


@router.get("/stacks/{stack_id}/vulnerabilities")
async def stack_scans(
    stack_id: uuid.UUID, request: Request, db: DB, access: CurrentAccess
) -> ScansOut:
    access.require(Role.VIEWER, stack_id)
    rows = await db.scalars(
        select(ServiceImage)
        .options(selectinload(ServiceImage.stack))
        .where(ServiceImage.stack_id == stack_id)
        .order_by(ServiceImage.service)
    )
    return _wrap(request, [_out(r, True) for r in rows])


@router.post("/stacks/{stack_id}/vulnerabilities/scan", status_code=status.HTTP_202_ACCEPTED)
async def scan_stack(
    stack_id: uuid.UUID, request: Request, db: DB, access: CurrentAccess
) -> dict[str, bool]:
    """Scan the stack's images again in the background, even if their scans are recent."""
    access.require(Role.OPERATOR, stack_id, action="scan.request")
    scanner = request.app.state.scanner
    if scanner is None:
        raise HTTPException(status.HTTP_409_CONFLICT, request.app.state.scan_off_reason)
    stack = await db.get(Stack, stack_id)
    if stack is None or stack.removed_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stack not found.")
    access.audit(db, "scan.request", target=stack.name, stack_id=stack.id)
    await db.commit()
    scanner.request(stack_id)
    return {"queued": True}
