"""tree cards, minimap and generation labels

Revision ID: 0010_tree_cards
Revises: 0009_tree_generations
Create Date: 2026-10-21 13:40:00.000000

The tree round's settings on ``tree_settings``: the cards' extra lines
(``card_fields``, a JSON list, ``["patronymic"]`` by default), the portrait size
(``avatar_size``, ``small``) and the card layout (``card_style``, ``side``), and the
``minimap`` and ``generation_labels`` switches (both on). Every column has a constant
server default, so existing rows read the defaults and PostgreSQL does not rewrite the
table. The value CHECKs go on PostgreSQL only: SQLite cannot add a constraint to an
existing table without rebuilding it, and a rebuild's DROP cascades through the
foreign keys.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0010_tree_cards"
down_revision: Union[str, Sequence[str], None] = "0009_tree_generations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUMNS = ("card_fields", "avatar_size", "card_style", "minimap", "generation_labels")
CHECKS = {
    "avatar_size": "avatar_size IN ('small', 'medium', 'large')",
    "card_style": "card_style IN ('side', 'top')",
}


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "tree_settings",
        sa.Column(
            "card_fields",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            server_default='["patronymic"]',
            nullable=False,
        ),
    )
    op.add_column(
        "tree_settings",
        sa.Column("avatar_size", sa.String(length=8), server_default="small", nullable=False),
    )
    op.add_column(
        "tree_settings",
        sa.Column("card_style", sa.String(length=8), server_default="side", nullable=False),
    )
    for column in ("minimap", "generation_labels"):
        op.add_column(
            "tree_settings",
            sa.Column(column, sa.Boolean(), server_default=sa.true(), nullable=False),
        )
    if op.get_bind().dialect.name != "sqlite":
        for column, condition in CHECKS.items():
            op.create_check_constraint(f"ck_tree_settings_{column}", "tree_settings", condition)


def downgrade() -> None:
    """Downgrade schema."""
    if op.get_bind().dialect.name != "sqlite":
        for column in CHECKS:
            op.drop_constraint(f"ck_tree_settings_{column}", "tree_settings", type_="check")
    for column in reversed(COLUMNS):
        op.drop_column("tree_settings", column)
