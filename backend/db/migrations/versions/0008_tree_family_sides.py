"""tree family sides

Revision ID: 0008_tree_family_sides
Revises: 0007_tree_settings
Create Date: 2026-10-20 20:50:00.000000

Whether the tree colours each relative by family side (``tree_settings.family_sides``,
on by default). One column with a constant default: existing rows read true and the
table is not rewritten on PostgreSQL.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0008_tree_family_sides"
down_revision: Union[str, Sequence[str], None] = "0007_tree_settings"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "tree_settings",
        sa.Column("family_sides", sa.Boolean(), server_default=sa.true(), nullable=False),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("tree_settings", "family_sides")
