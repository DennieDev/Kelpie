# SPDX-License-Identifier: AGPL-3.0-or-later
"""add disk alerts

Revision ID: 5d1f0c7a9e42
Revises: c95e10ebbdd5
Create Date: 2026-12-02 10:12:40.118204
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5d1f0c7a9e42"
down_revision: str | Sequence[str] | None = "c95e10ebbdd5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "disk_alerts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("host", sa.String(length=200), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("percent", sa.Float(), nullable=False),
        sa.Column(
            "raised_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_disk_alerts")),
        sa.UniqueConstraint("host", "path", name=op.f("uq_disk_alerts_host_path")),
    )


def downgrade() -> None:
    op.drop_table("disk_alerts")
