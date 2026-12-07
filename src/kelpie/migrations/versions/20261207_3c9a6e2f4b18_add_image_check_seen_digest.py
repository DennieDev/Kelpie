# SPDX-License-Identifier: AGPL-3.0-or-later
"""add image check seen digest

Revision ID: 3c9a6e2f4b18
Revises: 8b3e5f1d2c07
Create Date: 2026-12-07 14:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3c9a6e2f4b18"
down_revision: str | Sequence[str] | None = "8b3e5f1d2c07"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("image_checks", sa.Column("seen_digest", sa.String(length=100), nullable=True))


def downgrade() -> None:
    op.drop_column("image_checks", "seen_digest")
