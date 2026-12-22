"""upcoming kind switches

Revision ID: 0022_upcoming_kind_switches
Revises: 0021_archive_switches
Create Date: 2026-11-01 22:30:00.000000

Settings → Upcoming dates (Misaka 11-01, 20820): three more switches, «Birthdays», «Wedding
anniversaries» and «Death anniversaries», on by default. A switch without a row is at its
default, so no row is added and every archive counts what it did; only the CHECK on the
switch's name widens. SQLite cannot alter a CHECK: the table is rebuilt, which is safe here
because nothing references ``archive_switches``, so its DROP cascades nowhere.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0022_upcoming_kind_switches"
down_revision: Union[str, Sequence[str], None] = "0021_archive_switches"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "archive_switches"
CHECK = "ck_archive_switches_switch"
# The switches as this revision knows them (``db.models.ARCHIVE_SWITCHES``).
BEFORE = ("dead_ages", "inexact_dates")
NEW = ("birthdays", "wedding_anniversaries", "death_anniversaries")


def _allow(switches: tuple[str, ...]) -> None:
    condition = "switch IN (" + ", ".join(f"'{name}'" for name in switches) + ")"
    with op.batch_alter_table(TABLE) as batch:
        batch.drop_constraint(CHECK, type_="check")
        batch.create_check_constraint(CHECK, condition)


def upgrade() -> None:
    """Upgrade schema."""
    _allow(BEFORE + NEW)


def downgrade() -> None:
    """Downgrade schema."""
    table = sa.table(TABLE, sa.column("switch", sa.String))
    op.execute(table.delete().where(table.c.switch.in_(NEW)))
    _allow(BEFORE)
