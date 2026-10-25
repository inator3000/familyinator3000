"""suggestion groups off

Revision ID: 0018_suggestion_groups_off
Revises: 0017_suggestion_dismissals
Create Date: 2026-10-25 14:30:00.000000

Settings → Research suggestions: an owner or editor turns a group of research suggestions
off for the whole archive (Misaka 19471), one switch per group of the tree legend's chips.
A row in ``suggestion_groups_off`` is a group turned off; a group without one is on, so
every archive starts with all of them on. A new table; nothing existing changes.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0018_suggestion_groups_off"
down_revision: Union[str, Sequence[str], None] = "0017_suggestion_dismissals"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# The groups as this revision knows them (``db.models.SUGGESTION_GROUPS``).
GROUPS = (
    "parents",
    "birth",
    "death",
    "sources",
    "conflicts",
    "duplicates",
    "photo",
    "names",
    "sex",
)


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "suggestion_groups_off",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("suggestion_group", sa.String(length=16), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "suggestion_group IN (" + ", ".join(f"'{group}'" for group in GROUPS) + ")",
            name="ck_suggestion_groups_off_group",
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("workspace_id", "suggestion_group"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("suggestion_groups_off")
