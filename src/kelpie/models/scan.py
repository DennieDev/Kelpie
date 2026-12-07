# SPDX-License-Identifier: AGPL-3.0-or-later
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, foreign, mapped_column, relationship

from kelpie.db import Base
from kelpie.models.stack import Stack


class ImageScan(Base):
    """The latest vulnerability scan of one image, shared by every service that runs it."""

    __tablename__ = "image_scans"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # The image as scanned: by digest when the digest is known.
    image: Mapped[str] = mapped_column(String(600), unique=True)
    scanned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    critical: Mapped[int] = mapped_column(default=0)
    high: Mapped[int] = mapped_column(default=0)
    medium: Mapped[int] = mapped_column(default=0)
    low: Mapped[int] = mapped_column(default=0)
    unknown: Mapped[int] = mapped_column(default=0)
    # id, severity, package, installed, fixed, title, url, target
    findings: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)


class ServiceImage(Base):
    """The image a service runs, as last seen."""

    __tablename__ = "service_images"
    __table_args__ = (UniqueConstraint("stack_id", "service"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    stack_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stacks.id", ondelete="CASCADE"))
    service: Mapped[str] = mapped_column(String(255))
    image: Mapped[str] = mapped_column(String(500))
    digest: Mapped[str | None] = mapped_column(String(100))
    # ImageScan.image of the scan that applies.
    scan_image: Mapped[str] = mapped_column(String(600), index=True)
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # IDs of the vulnerabilities already announced, so each is sent once.
    notified: Mapped[list[str]] = mapped_column(JSONB, default=list)

    stack: Mapped[Stack] = relationship()
    scan: Mapped[ImageScan | None] = relationship(
        primaryjoin=lambda: foreign(ServiceImage.scan_image) == ImageScan.image,
        viewonly=True,
        lazy="selectin",
    )
