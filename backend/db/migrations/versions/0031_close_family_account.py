"""close family: one Remind ahead per account

Revision ID: 0031_close_family_account
Revises: 0030_western_names
Create Date: 2026-12-07 23:50:00.000000

Remind ahead for the whole account (Misaka 12-07, topic 2080). Until now a member chose it in
each archive (``close_family_settings``, no row = Off), while everything else in Settings →
Notifications is the account's. ``close_family_preferences`` keeps one value per account, for
every archive it is in. Each account takes the largest Remind ahead it chose in any archive,
so no reminder it had comes later or goes; an account that chose none has no row (Off).
The downgrade gives every archive the account is in its account's value again.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0031_close_family_account"
down_revision: Union[str, Sequence[str], None] = "0030_western_names"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ACCOUNT = "close_family_preferences"
ARCHIVE = "close_family_settings"
DAYS = "remind_ahead IN (0, 1, 3, 7)"


def upgrade() -> None:
    op.create_table(
        ACCOUNT,
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("remind_ahead", sa.Integer(), server_default="0", nullable=False),
        sa.CheckConstraint(DAYS, name="ck_close_family_preferences_remind_ahead"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.execute(
        f"INSERT INTO {ACCOUNT} (user_id, remind_ahead)"
        f" SELECT user_id, MAX(remind_ahead) FROM {ARCHIVE} GROUP BY user_id"
    )
    op.drop_table(ARCHIVE)


def downgrade() -> None:
    op.create_table(
        ARCHIVE,
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("remind_ahead", sa.Integer(), server_default="0", nullable=False),
        sa.CheckConstraint(DAYS, name="ck_close_family_settings_remind_ahead"),
        sa.ForeignKeyConstraint(
            ["workspace_id", "user_id"],
            ["workspace_memberships.workspace_id", "workspace_memberships.user_id"],
            name="fk_close_family_settings_workspace_membership",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("workspace_id", "user_id"),
    )
    op.execute(
        f"INSERT INTO {ARCHIVE} (workspace_id, user_id, remind_ahead)"
        f" SELECT m.workspace_id, m.user_id, a.remind_ahead"
        f" FROM workspace_memberships m JOIN {ACCOUNT} a ON a.user_id = m.user_id"
    )
    op.drop_table(ACCOUNT)
