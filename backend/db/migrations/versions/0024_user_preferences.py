"""user preferences: how each account wants dates and times written

Revision ID: 0024_user_preferences
Revises: 0023_browser_session_device
Create Date: 2026-11-27 22:00:00.000000

One new table, nothing written (backend-kit ``preferences``):

- ``user_preferences``: at most one row per account (``user_id`` is the
  primary key, deleted with the account), none until its first change; an
  account without one is on Auto everywhere. ``date_format``
  (auto/named/dotted/iso), ``clock`` (auto/24h/12h) and ``week_start``
  (auto/mon/sun/sat) are checked choices; ``time_zone`` is an IANA name or
  NULL (the browser's); ``detected_time_zone`` and ``detected_locale`` are
  what the browser last reported, for the server's Auto.

The downgrade drops the table: every account is back on Auto, and the UI kit
falls back to each browser's own choice.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0024_user_preferences"
down_revision: Union[str, Sequence[str], None] = "0023_browser_session_device"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "user_preferences",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("date_format", sa.String(length=8), server_default="auto", nullable=False),
        sa.Column("clock", sa.String(length=4), server_default="auto", nullable=False),
        sa.Column("week_start", sa.String(length=4), server_default="auto", nullable=False),
        sa.Column("time_zone", sa.String(length=64), nullable=True),
        sa.Column("detected_time_zone", sa.String(length=64), nullable=True),
        sa.Column("detected_locale", sa.String(length=35), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "date_format IN ('auto', 'named', 'dotted', 'iso')",
            name="ck_user_preferences_date_format",
        ),
        sa.CheckConstraint("clock IN ('auto', '24h', '12h')", name="ck_user_preferences_clock"),
        sa.CheckConstraint(
            "week_start IN ('auto', 'mon', 'sun', 'sat')", name="ck_user_preferences_week_start"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("user_preferences")
