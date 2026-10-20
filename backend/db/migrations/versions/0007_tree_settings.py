"""tree settings

Revision ID: 0007_tree_settings
Revises: 0006_imports
Create Date: 2026-10-20 15:40:00.000000

A member's tree view per archive (``tree_settings``): which relatives the tree
shows and whether newer generations are drawn on top. One new table; no
existing table changes; a member without a row gets the defaults (``direct``,
newer generations on top).
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0007_tree_settings"
down_revision: Union[str, Sequence[str], None] = "0006_imports"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "tree_settings",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("mode", sa.String(length=16), server_default="direct", nullable=False),
        sa.Column("newer_on_top", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.CheckConstraint(
            "mode IN ('direct', 'direct_siblings', 'blood', 'all')", name="ck_tree_settings_mode"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "user_id"],
            ["workspace_memberships.workspace_id", "workspace_memberships.user_id"],
            name="fk_tree_settings_workspace_membership",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("workspace_id", "user_id"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("tree_settings")
