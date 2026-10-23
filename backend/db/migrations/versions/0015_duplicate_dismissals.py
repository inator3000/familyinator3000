"""duplicate dismissals

Revision ID: 0015_duplicate_dismissals
Revises: 0014_merged_records
Create Date: 2026-10-23 01:30:00.000000

Research's "Possible duplicate" suggestions can be answered "Not a duplicate": the pair
of people (lower id first) is kept in ``duplicate_dismissals`` and never suggested
again. A new table; nothing existing changes.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0015_duplicate_dismissals"
down_revision: Union[str, Sequence[str], None] = "0014_merged_records"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "duplicate_dismissals",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("person1_id", sa.Uuid(), nullable=False),
        sa.Column("person2_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("person1_id < person2_id", name="ck_duplicate_dismissals_order"),
        sa.ForeignKeyConstraint(
            ["person1_id", "workspace_id"],
            ["people.id", "people.workspace_id"],
            name="fk_duplicate_dismissals_person1_workspace",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["person2_id", "workspace_id"],
            ["people.id", "people.workspace_id"],
            name="fk_duplicate_dismissals_person2_workspace",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("workspace_id", "person1_id", "person2_id"),
    )
    op.create_index(
        "ix_duplicate_dismissals_workspace_person2",
        "duplicate_dismissals",
        ["workspace_id", "person2_id"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_duplicate_dismissals_workspace_person2", table_name="duplicate_dismissals")
    op.drop_table("duplicate_dismissals")
