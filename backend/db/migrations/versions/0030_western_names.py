"""names: Goes by, and the Patronymics switch

Revision ID: 0030_western_names
Revises: 0029_encrypted_ntfy_tokens
Create Date: 2026-12-05 02:40:00.000000

Western names (Misaka 12-05, topic 2080). A name's «Goes by» (Gramps' call name, GEDCOM
``_RUFNAME``) is one word or a run of words of its given names that short forms use: a new
nullable ``person_names.call_name``, NULL for every name there is, so nothing reads
differently. Settings → Names gets the archive switch «Patronymics», on by default: a switch
without a row is at its default, so no row is added and only the CHECK on the switch's name
widens. SQLite cannot alter a CHECK: the table is rebuilt as in 0022, which is safe because
nothing references ``archive_switches``.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0030_western_names"
down_revision: Union[str, Sequence[str], None] = "0029_encrypted_ntfy_tokens"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "archive_switches"
CHECK = "ck_archive_switches_switch"
# The switches as this revision knows them (``db.models.ARCHIVE_SWITCHES``).
BEFORE = (
    "dead_ages",
    "inexact_dates",
    "birthdays",
    "wedding_anniversaries",
    "death_anniversaries",
)
NEW = ("patronymics",)


def _allow(switches: tuple[str, ...]) -> None:
    condition = "switch IN (" + ", ".join(f"'{name}'" for name in switches) + ")"
    with op.batch_alter_table(TABLE) as batch:
        batch.drop_constraint(CHECK, type_="check")
        batch.create_check_constraint(CHECK, condition)


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("person_names", sa.Column("call_name", sa.String(length=200), nullable=True))
    _allow(BEFORE + NEW)


def downgrade() -> None:
    """Downgrade schema."""
    table = sa.table(TABLE, sa.column("switch", sa.String))
    op.execute(table.delete().where(table.c.switch.in_(NEW)))
    _allow(BEFORE)
    with op.batch_alter_table("person_names") as batch:
        batch.drop_column("call_name")
