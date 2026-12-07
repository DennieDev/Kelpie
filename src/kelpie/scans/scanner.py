# SPDX-License-Identifier: AGPL-3.0-or-later
"""Keeps a vulnerability scan of every image that a stack runs."""

import asyncio
import logging
import os
import re
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from kelpie.crypto import Cipher
from kelpie.docker.client import DockerUnavailable, NotSwarmManager
from kelpie.docker.running import running_images
from kelpie.edge.hub import EndpointOffline, Target
from kelpie.locks import try_lock
from kelpie.models import EventType, ImageScan, ServiceImage, Stack
from kelpie.notifications import Event
from kelpie.registries.store import all_logins, docker_config
from kelpie.scans.trivy import SEVERITIES, ScanError, scan

log = logging.getLogger(__name__)

TICK = 300.0
# A failed scan is tried again after this long rather than after the full interval.
RETRY_AFTER = timedelta(hours=1)
MAX_LISTED = 15


class Scanner:
    def __init__(
        self,
        engine: AsyncEngine,
        sessionmaker: async_sessionmaker[AsyncSession],
        cipher: Cipher,
        targets: Callable[[uuid.UUID | None], Target],
        *,
        binary: str,
        cache_dir: Path,
        interval: timedelta,
        notify_severity: str = "critical",
        notify: Callable[[Event], None] | None = None,
    ) -> None:
        self.engine = engine
        self.sessionmaker = sessionmaker
        self.cipher = cipher
        self.targets = targets
        self.binary = binary
        self.cache_dir = cache_dir
        self.interval = interval
        self.notify = notify
        self.notify_levels = (
            set()
            if notify_severity == "none"
            else set(SEVERITIES[: SEVERITIES.index(notify_severity) + 1])
        )
        self.wake = asyncio.Event()
        self._requested: set[uuid.UUID] = set()

    def request(self, stack_id: uuid.UUID) -> None:
        """Scan this stack's images at the next chance, even if their scans are recent."""
        self._requested.add(stack_id)
        self.wake.set()

    async def scan_due(self) -> None:
        async with try_lock(self.engine, "scans") as acquired:
            if not acquired:
                return
            async with self.sessionmaker() as db:
                stacks = list(await db.scalars(select(Stack).where(Stack.removed_at.is_(None))))
            for stack in stacks:
                forced = stack.id in self._requested
                self._requested.discard(stack.id)
                try:
                    await self.scan_stack(stack, force=forced)
                except Exception:
                    log.exception("Scanning images of %s failed", stack.name)
            async with self.sessionmaker() as db:
                used = select(ServiceImage.scan_image)
                await db.execute(delete(ImageScan).where(ImageScan.image.not_in(used)))
                await db.commit()

    async def scan_stack(self, stack: Stack, *, force: bool = False) -> None:
        try:
            reader = self.targets(stack.endpoint_id).reader
        except EndpointOffline:
            return
        if reader is None:
            return
        try:
            images = await running_images(reader, stack)
        except (DockerUnavailable, NotSwarmManager):
            return
        now = datetime.now(UTC)
        async with self.sessionmaker() as db:
            rows = {
                r.service: r
                for r in await db.scalars(
                    select(ServiceImage).where(ServiceImage.stack_id == stack.id)
                )
            }
            for service, row in rows.items():
                if service not in images:
                    await db.delete(row)
            for service, running in images.items():
                row = rows.get(service) or ServiceImage(
                    stack_id=stack.id, service=service, notified=[]
                )
                row.image, row.digest, row.scan_image = (
                    running.image,
                    running.digest,
                    running.pinned,
                )
                row.seen_at = now
                db.add(row)
            await db.commit()

            for image in sorted({r.pinned for r in images.values()}):
                existing = await db.scalar(select(ImageScan).where(ImageScan.image == image))
                if not force and existing is not None and not self._due(existing, now):
                    continue
                await self._scan(db, image, existing)
            await self._announce(db, stack)

    def _due(self, existing: ImageScan, now: datetime) -> bool:
        age = now - existing.scanned_at
        return age >= (RETRY_AFTER if existing.error else self.interval)

    async def _scan(self, db: AsyncSession, image: str, existing: ImageScan | None) -> None:
        logins = await all_logins(db, self.cipher)
        # TRIVY_* settings, such as a mirror for the vulnerability database, pass through.
        env = {k: v for k, v in os.environ.items() if k.startswith("TRIVY_")}
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        row = existing or ImageScan(image=image, findings=[])
        try:
            with docker_config(logins) as config:
                report = await scan(self.binary, image, self.cache_dir, {**env, **config})
        except ScanError as exc:
            log.warning("Scanning %s failed: %s", image, exc)
            row.error = str(exc)[:4000]
        else:
            row.error = None
            row.findings = report.findings
            for name, count in report.counts().items():
                setattr(row, name, count)
        row.scanned_at = datetime.now(UTC)
        db.add(row)
        # Bump the services that run it so the UI hears about the new scan.
        await db.flush()
        for service in await db.scalars(
            select(ServiceImage).where(ServiceImage.scan_image == image)
        ):
            service.seen_at = row.scanned_at
        await db.commit()

    async def _announce(self, db: AsyncSession, stack: Stack) -> None:
        rows = list(
            await db.scalars(
                select(ServiceImage)
                .where(ServiceImage.stack_id == stack.id)
                .order_by(ServiceImage.service)
            )
        )
        scans = {
            s.image: s
            for s in await db.scalars(
                select(ImageScan).where(ImageScan.image.in_([r.scan_image for r in rows]))
            )
        }
        # One entry per vulnerability, however many packages and services it turns up in.
        new: dict[str, dict[str, Any]] = {}
        per_service: list[tuple[str, str]] = []
        for row in rows:
            found = scans.get(row.scan_image)
            if found is None or found.error:
                continue
            severe = [f for f in found.findings if f["severity"] in self.notify_levels]
            ids = sorted({f["id"] for f in severe})
            fresh = [f for f in severe if f["id"] not in set(row.notified)]
            if ids != row.notified:
                row.notified = ids
            if not fresh:
                continue
            per_service.append((row.service, str(len({f["id"] for f in fresh}))))
            for f in fresh:
                entry = new.setdefault(
                    f["id"],
                    {
                        "id": f["id"],
                        "severity": f["severity"],
                        "packages": {},
                        "fixed": set(),
                        "services": set(),
                        "binaries": set(),
                    },
                )
                entry["packages"][f["package"]] = f["installed"]
                # Language packages name the file they were found in; OS packages name the image.
                target = str(f.get("target") or "")
                if target and " " not in target and "@" not in target:
                    entry["binaries"].add(target.rsplit("/", 1)[-1])
                if f.get("fixed"):
                    entry["fixed"].add(f["fixed"])
                entry["services"].add(row.service)
        await db.commit()
        if not new or self.notify is None:
            return
        order = {s: i for i, s in enumerate(SEVERITIES)}
        entries = sorted(new.values(), key=lambda e: (order[e["severity"]], e["id"]))
        lines = [_line(e) for e in entries]
        count = len(lines)
        noun = "vulnerability" if count == 1 else "vulnerabilities"
        severities = {e["severity"] for e in entries}
        if len(severities) == 1:
            noun = f"{severities.pop()} {noun}"
        shown = lines[:MAX_LISTED] + (
            [f"... and {count - MAX_LISTED} more"] if count > MAX_LISTED else []
        )
        self.notify(
            Event(
                EventType.CVE_FOUND,
                f"{count} new {noun} in {stack.name}",
                "\n".join(f"• {line}" for line in shown),
                stack_id=stack.id,
                stack_name=stack.name,
                link=f"/stacks/{stack.id}?tab=vulnerabilities",
                data={
                    "services": dict(per_service),
                    "vulnerabilities": [
                        {
                            "id": e["id"],
                            "severity": e["severity"],
                            "packages": e["packages"],
                            "fixed": sorted(e["fixed"]),
                            "services": sorted(e["services"]),
                        }
                        for e in entries
                    ],
                },
            )
        )


def _line(entry: dict[str, Any]) -> str:
    """`CVE-1: curl, libcurl 7.80.0, fixed in 7.81.0 (api, web)`"""
    packages: dict[str, str] = entry["packages"]
    names = {name: "Go stdlib" if name == "stdlib" else name for name in packages}
    versions = set(packages.values())
    if len(versions) == 1:
        what = f"{', '.join(sorted(names.values()))} {next(iter(versions))}"
    else:
        what = ", ".join(f"{names[n]} {v}" for n, v in sorted(packages.items()))
    if entry["binaries"]:
        what += f" in {', '.join(sorted(entry['binaries']))}"
    fixed = _fix_for(next(iter(versions)), entry["fixed"]) if len(versions) == 1 else None
    if fixed:
        what += f", fixed in {fixed}"
    elif entry["fixed"]:
        what += f", fixed in {', '.join(sorted(entry['fixed']))}"
    else:
        what += ", no fix yet"
    return f"{entry['id']}: {what} ({', '.join(sorted(entry['services']))})"


def _fix_for(installed: str, fixed: set[str]) -> str | None:
    """The fixed version on the installed version's branch: Trivy lists one per branch."""
    candidates = [v.strip() for text in fixed for v in text.split(",") if v.strip()]
    if not candidates:
        return None
    numbers = re.findall(r"\d+", installed)

    def shared(version: str) -> int:
        n = 0
        for a, b in zip(numbers, re.findall(r"\d+", version), strict=False):
            if a != b:
                break
            n += 1
        return n

    best = max(candidates, key=shared)
    return best if len(candidates) == 1 or shared(best) > 0 else ", ".join(candidates)
