"""merged records

Revision ID: 0014_merged_records
Revises: 0013_name_forms
Create Date: 2026-10-23 00:30:00.000000

People merged into another person, and the families that became one with it:
``merged_records`` keeps each merged id with the survivor it now reads as, so an old
``/person/<id>`` link opens the survivor, and the GEDCOM imports the merged record came
from, so undoing an import keeps a survivor only for what is still in the archive. A new
table; nothing existing changes.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0014_merged_records"
down_revision: Union[str, Sequence[str], None] = "0013_name_forms"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "merged_records",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("from_id", sa.Uuid(), nullable=False),
        sa.Column("to_id", sa.Uuid(), nullable=False),
        sa.Column(
            "imports",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            server_default="[]",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("kind IN ('person', 'family')", name="ck_merged_records_kind"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("workspace_id", "kind", "from_id"),
    )
    op.create_index(
        "ix_merged_records_workspace_to",
        "merged_records",
        ["workspace_id", "kind", "to_id"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_merged_records_workspace_to", table_name="merged_records")
    op.drop_table("merged_records")
