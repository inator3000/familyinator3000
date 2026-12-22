"""media: photos waiting for a choice

Revision ID: 0033_media_waiting
Revises: 0032_merged_places
Create Date: 2026-12-22 17:10:00.000000

A photo whose name fits missing files with different paths is stored without links until a
member says whose it is: ``media.waiting_name`` holds the name it is matched by. NULL for
every photo there is, so no row changes.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0033_media_waiting"
down_revision: Union[str, Sequence[str], None] = "0032_merged_places"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEX = "ix_media_workspace_waiting"


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("media", sa.Column("waiting_name", sa.String(length=255), nullable=True))
    waiting = sa.text("waiting_name IS NOT NULL")
    op.create_index(
        INDEX,
        "media",
        ["workspace_id", "waiting_name"],
        postgresql_where=waiting,
        sqlite_where=waiting,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(INDEX, table_name="media")
    op.drop_column("media", "waiting_name")
