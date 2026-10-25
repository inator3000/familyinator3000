"""archive switches

Revision ID: 0021_archive_switches
Revises: 0020_single_line_values
Create Date: 2026-10-25 15:40:00.000000

Settings → Upcoming dates (Misaka 10-22, 19816): two switches an owner or editor sets for
the whole archive, «Ages of the dead» (on by default) and «Approximate and month-only
dates» (off by default). A row in ``archive_switches`` is a switch set by hand; a switch
without one is at its default, kept in code, so every archive starts as before. A new
table; nothing existing changes.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0021_archive_switches"
down_revision: Union[str, Sequence[str], None] = "0020_single_line_values"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# The switches as this revision knows them (``db.models.ARCHIVE_SWITCHES``).
SWITCHES = ("dead_ages", "inexact_dates")


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "archive_switches",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("switch", sa.String(length=32), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "switch IN (" + ", ".join(f"'{name}'" for name in SWITCHES) + ")",
            name="ck_archive_switches_switch",
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("workspace_id", "switch"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("archive_switches")
