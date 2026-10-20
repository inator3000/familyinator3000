"""tree generation limits

Revision ID: 0009_tree_generations
Revises: 0008_tree_family_sides
Create Date: 2026-10-20 23:00:00.000000

How many generations of ancestors and descendants the tree shows
(``tree_settings.ancestors`` / ``descendants``, 0 to 8; null, the default, is all of
them). Two nullable columns: existing rows read all generations and the table is not
rewritten on PostgreSQL. The range CHECKs go on PostgreSQL only: SQLite cannot add a
constraint to an existing table without rebuilding it, and a rebuild's DROP cascades
through the foreign keys.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0009_tree_generations"
down_revision: Union[str, Sequence[str], None] = "0008_tree_family_sides"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

LIMITS = ("ancestors", "descendants")


def upgrade() -> None:
    """Upgrade schema."""
    for column in LIMITS:
        op.add_column("tree_settings", sa.Column(column, sa.Integer(), nullable=True))
    if op.get_bind().dialect.name != "sqlite":
        for column in LIMITS:
            op.create_check_constraint(
                f"ck_tree_settings_{column}",
                "tree_settings",
                f"{column} IS NULL OR {column} BETWEEN 0 AND 8",
            )


def downgrade() -> None:
    """Downgrade schema."""
    if op.get_bind().dialect.name != "sqlite":
        for column in LIMITS:
            op.drop_constraint(f"ck_tree_settings_{column}", "tree_settings", type_="check")
    for column in reversed(LIMITS):
        op.drop_column("tree_settings", column)
