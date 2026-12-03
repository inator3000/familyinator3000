"""Close family: each member's own list of people in an archive

Revision ID: 0027_close_people
Revises: 0026_instance_admin
Create Date: 2026-12-03 15:00:00.000000

``close_people`` is new and starts empty; no existing row changes. A row goes with
the member's membership and with the person (both cascade).
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0027_close_people"
down_revision: Union[str, Sequence[str], None] = "0026_instance_admin"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "close_people",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("person_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["person_id", "workspace_id"],
            ["people.id", "people.workspace_id"],
            name="fk_close_people_person_workspace",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "user_id"],
            ["workspace_memberships.workspace_id", "workspace_memberships.user_id"],
            name="fk_close_people_workspace_membership",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("workspace_id", "user_id", "person_id"),
    )
    op.create_index(
        "ix_close_people_workspace_person",
        "close_people",
        ["workspace_id", "person_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_close_people_workspace_person", table_name="close_people")
    op.drop_table("close_people")
