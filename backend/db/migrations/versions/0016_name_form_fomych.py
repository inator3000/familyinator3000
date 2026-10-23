"""name form Фома → Фомич

Revision ID: 0016_name_form_fomych
Revises: 0015_duplicate_dismissals
Create Date: 2026-10-23 16:00:00.000000

The seed gave Хома → Хомич but left Фома (the same name) to the ``а`` ending rule,
Фомович (Misaka 19176: «лише Фома→Фомович → Фомич»; audit B-P3-3). Every archive whose
rules still give the seeded answer, with no rule of its own for Фома and the ``а`` ending
rule as seeded, gets the exact rule Фома → Фомич / Фомівна; the daughter's form is the
one it had, like Хомівна. An archive that changed either keeps what it chose. A new
archive gets the rule from ``app/application/name_forms/default_rules.json``. The
downgrade removes the rule where it still says what this migration wrote.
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


def _new_id() -> uuid.UUID:
    make = getattr(uuid, "uuid7", None)
    return make() if make is not None else uuid.uuid4()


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
    # SQLite hands the ids back as text.
    op.bulk_insert(
        rules,
        [
            {
                "id": _new_id(),
                "workspace_id": row[0] if isinstance(row[0], uuid.UUID) else uuid.UUID(str(row[0])),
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
    op.get_bind().execute(
        sa.text(
            "DELETE FROM patronymic_rules WHERE kind = 'exact' AND name_key = :key"
            " AND name = :name AND son = :son AND daughter = :daughter"
        ),
        {"key": NAME_KEY, "name": NAME, "son": SON, "daughter": DAUGHTER},
    )
