"""suggestion dismissals

Revision ID: 0017_suggestion_dismissals
Revises: 0016_name_form_fomych
Create Date: 2026-10-24 13:30:00.000000

Research's "Set sex", "Add patronymic" and "Add surname" can be true of a record and still
not apply: a member answers "Not needed" ("Keep unknown" for the sex) and the person's
suggestion of that kind is kept in ``suggestion_dismissals`` and never shown again, on the
person page, the tree's badge or the counters. A new table; nothing existing changes.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0017_suggestion_dismissals"
down_revision: Union[str, Sequence[str], None] = "0016_name_form_fomych"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "suggestion_dismissals",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("person_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('sex', 'patronymic', 'surname')", name="ck_suggestion_dismissals_kind"
        ),
        sa.ForeignKeyConstraint(
            ["person_id", "workspace_id"],
            ["people.id", "people.workspace_id"],
            name="fk_suggestion_dismissals_person_workspace",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("workspace_id", "person_id", "kind"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("suggestion_dismissals")
