"""workspace management: workspace pictures and workspace invite links

Revision ID: 0025_workspace_management
Revises: 0024_user_preferences
Create Date: 2026-11-28 11:30:00.000000

Two new tables, nothing written, no row moves between workspaces (every
account keeps its workspace as it is):

- ``workspace_avatars`` (backend-kit ``workspace_avatars``): at most one
  picture per workspace (``workspace_id`` is the primary key), deleted with it.
- ``workspace_invites`` (backend-kit ``workspace_management``): links that
  bring an existing account into a workspace as an editor or a viewer, good
  once. Only the code's SHA-256 is kept; deleted with the workspace, and the
  accounts that made or used one become NULL when they are deleted.

The downgrade drops both: pictures and pending invite links are gone, members
and workspaces stay.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0025_workspace_management"
down_revision: Union[str, Sequence[str], None] = "0024_user_preferences"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "workspace_avatars",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("image", sa.LargeBinary(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(image) BETWEEN 1 AND 262144", name="ck_workspace_avatars_image_size"
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("workspace_id"),
    )
    op.create_table(
        "workspace_invites",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("note", sa.String(length=128), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("used_by_user_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint("role IN ('editor', 'viewer')", name="ck_workspace_invites_role"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["used_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code_hash"),
    )
    op.create_index(
        "ix_workspace_invites_workspace_id", "workspace_invites", ["workspace_id"], unique=False
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_workspace_invites_workspace_id", table_name="workspace_invites")
    op.drop_table("workspace_invites")
    op.drop_table("workspace_avatars")
