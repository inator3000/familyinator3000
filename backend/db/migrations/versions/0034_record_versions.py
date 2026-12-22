"""who changed a record's form, and when

Revision ID: 0034_record_versions
Revises: 0033_media_waiting
Create Date: 2026-12-22 17:40:00.000000

A save from a form opened before someone else's save is refused with who saved and when.
Most records know both already (``updated_at``, ``updated_by_id``). A person's and a family's
``updated_at`` also moves with events, relatives and photos, and a place's and a
photo's stay when an import fills them in, so these get ``edited_at`` and ``edited_by_id``, which follow
what their form shows; name-form rules get ``updated_by_id``. Existing rows count as edited when they were last updated, by nobody known.
SQLite cannot add a foreign key or NOT NULL to a table, so there the columns come without.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0034_record_versions"
down_revision: Union[str, Sequence[str], None] = "0033_media_waiting"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

EDITED = ("people", "families", "places", "media")
RULES = ("patronymic_rules", "surname_rules")


def _add_account(table: str, column: str) -> None:
    op.add_column(table, sa.Column(column, sa.Uuid(), nullable=True))
    if op.get_bind().dialect.name != "sqlite":
        op.create_foreign_key(
            f"fk_{table}_{column}", table, "users", [column], ["id"], ondelete="SET NULL"
        )


def _drop_account(table: str, column: str) -> None:
    if op.get_bind().dialect.name != "sqlite":
        op.drop_constraint(f"fk_{table}_{column}", table, type_="foreignkey")
    op.drop_column(table, column)


def upgrade() -> None:
    """Upgrade schema."""
    for name in EDITED:
        op.add_column(name, sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True))
        table = sa.table(name, sa.column("edited_at"), sa.column("updated_at"))
        op.execute(table.update().values(edited_at=table.c.updated_at))
        if op.get_bind().dialect.name != "sqlite":
            op.alter_column(name, "edited_at", nullable=False, server_default=sa.func.now())
        _add_account(name, "edited_by_id")
    for name in RULES:
        _add_account(name, "updated_by_id")


def downgrade() -> None:
    """Downgrade schema."""
    for name in RULES:
        _drop_account(name, "updated_by_id")
    for name in EDITED:
        _drop_account(name, "edited_by_id")
        op.drop_column(name, "edited_at")
