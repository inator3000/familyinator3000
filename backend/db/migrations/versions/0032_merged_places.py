"""merged records: places

Revision ID: 0032_merged_places
Revises: 0031_close_family_account
Create Date: 2026-12-22 14:30:00.000000

A place merged into another keeps its old links: ``merged_records`` takes the kind
``place`` beside ``person`` and ``family``, so only the CHECK on the kind widens; no row
changes. SQLite cannot alter a CHECK: the table is rebuilt as in 0030, which is safe because
nothing references ``merged_records``.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0032_merged_places"
down_revision: Union[str, Sequence[str], None] = "0031_close_family_account"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "merged_records"
CHECK = "ck_merged_records_kind"


def _allow(condition: str) -> None:
    with op.batch_alter_table(TABLE) as batch:
        batch.drop_constraint(CHECK, type_="check")
        batch.create_check_constraint(CHECK, condition)


def upgrade() -> None:
    """Upgrade schema."""
    _allow("kind IN ('person', 'family', 'place')")


def downgrade() -> None:
    """Downgrade schema."""
    table = sa.table(TABLE, sa.column("kind", sa.String))
    op.execute(table.delete().where(table.c.kind == "place"))
    _allow("kind IN ('person', 'family')")
