# SPDX-License-Identifier: AGPL-3.0-or-later
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from swarmer.metrics import INTERVAL, HostMetrics, Metrics
from swarmer.server.deps import ViewerAccess, current_user

router = APIRouter(prefix="/api", tags=["metrics"], dependencies=[Depends(current_user)])


class MetricsOut(BaseModel):
    interval: float
    disk_alert_percent: float
    hosts: list[HostMetrics]


@router.get("/metrics")
async def get_metrics(request: Request, _: ViewerAccess) -> MetricsOut:
    """CPU, memory, and filesystem usage of every node and edge endpoint, with the last hour."""
    metrics: Metrics | None = getattr(request.app.state, "metrics", None)
    settings = request.app.state.settings
    return MetricsOut(
        interval=INTERVAL,
        disk_alert_percent=settings.disk_alert_percent,
        hosts=metrics.snapshot() if metrics is not None else [],
    )
