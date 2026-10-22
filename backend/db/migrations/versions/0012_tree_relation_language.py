"""tree relation language

Revision ID: 0012_tree_relation_language
Revises: 0011_step_links_derived
Create Date: 2026-10-22 15:40:00.000000

The language of the tree's relation names (``relation_language`` on
``tree_settings``: ``en`` or ``uk``, ``en`` by default). The constant server default
lets existing rows read ``en`` without a table rewrite on PostgreSQL. The value CHECK
goes on PostgreSQL only: SQLite cannot add a constraint to an existing table without
rebuilding it, and a rebuild's DROP cascades through the foreign keys; the app
validates the value there.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0012_tree_relation_language"
down_revision: Union[str, Sequence[str], None] = "0011_step_links_derived"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CHECK = "ck_tree_settings_relation_language"


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "tree_settings",
        sa.Column("relation_language", sa.String(length=2), server_default="en", nullable=False),
    )
    if op.get_bind().dialect.name != "sqlite":
        op.create_check_constraint(CHECK, "tree_settings", "relation_language IN ('en', 'uk')")


def downgrade() -> None:
    """Downgrade schema."""
    if op.get_bind().dialect.name != "sqlite":
        op.drop_constraint(CHECK, "tree_settings", type_="check")
    op.drop_column("tree_settings", "relation_language")
