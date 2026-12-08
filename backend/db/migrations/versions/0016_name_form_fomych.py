"""name form Фома → Фомич

Revision ID: 0016_name_form_fomych
Revises: 0015_duplicate_dismissals
Create Date: 2026-10-23 16:00:00.000000

The seed gave Хома → Хомич but left Фома (the same name) to the ``а`` ending rule,
Фомович (Misaka 19176: «лише Фома→Фомович → Фомич»; audit B-P3-3). Every archive whose
rules still give the seeded answer, with no rule of its own for Фома and the ``а`` ending
rule as seeded, gets the exact rule Фома → Фомич / Фомівна; the daughter's form is the
one it had, like Хомівна. An archive that changed either keeps what it chose. A new
archive gets the rule from ``app/application/name_forms/default_rules.json``. The rows
this migration writes have ids made from their archive's id (``_row_id``), so the
downgrade removes those, and only while they still say Фомич / Фомівна: never a
member's own Фома rule, nor the written one once a member changed it.
"""

from __future__ import annotations

import uuid
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0016_name_form_fomych"
down_revision: Union[str, Sequence[str], None] = "0015_duplicate_dismissals"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NAME, NAME_KEY, SON, DAUGHTER = "Фома", "фома", "Фомич", "Фомівна"


def _uuid(value) -> uuid.UUID:
    # SQLite hands the ids back as text.
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def _row_id(workspace_id: uuid.UUID) -> uuid.UUID:
    return uuid.uuid5(workspace_id, revision)


def upgrade() -> None:
    """Upgrade schema."""
    bind = op.get_bind()
    seeded = bind.execute(
        sa.text(
            "SELECT workspace_id FROM patronymic_rules"
            " WHERE kind = 'ending' AND name_key = 'а' AND son = 'ович' AND daughter = 'івна'"
            " AND workspace_id NOT IN (SELECT workspace_id FROM patronymic_rules"
            " WHERE kind = 'exact' AND name_key = :key)"
        ),
        {"key": NAME_KEY},
    ).all()
    if not seeded:
        return
    rules = sa.table(
        "patronymic_rules",
        sa.column("id", sa.Uuid()),
        sa.column("workspace_id", sa.Uuid()),
        sa.column("kind", sa.String()),
        sa.column("name", sa.String()),
        sa.column("name_key", sa.String()),
        sa.column("son", sa.String()),
        sa.column("daughter", sa.String()),
    )
    op.bulk_insert(
        rules,
        [
            {
                "id": _row_id(_uuid(row[0])),
                "workspace_id": _uuid(row[0]),
                "kind": "exact",
                "name": NAME,
                "name_key": NAME_KEY,
                "son": SON,
                "daughter": DAUGHTER,
            }
            for row in seeded
        ],
    )


def downgrade() -> None:
    """Downgrade schema."""
    bind = op.get_bind()
    sqlite = bind.dialect.name == "sqlite"
    rows = bind.execute(
        sa.text(
            "SELECT id, workspace_id FROM patronymic_rules WHERE kind = 'exact'"
            " AND name_key = :key AND son = :son AND daughter = :daughter"
        ),
        {"key": NAME_KEY, "son": SON, "daughter": DAUGHTER},
    ).all()
    for rule_id, workspace_id in rows:
        if _uuid(rule_id) == _row_id(_uuid(workspace_id)):
            bind.execute(
                sa.text("DELETE FROM patronymic_rules WHERE id = :id"),
                {"id": rule_id.hex if sqlite and isinstance(rule_id, uuid.UUID) else rule_id},
            )
