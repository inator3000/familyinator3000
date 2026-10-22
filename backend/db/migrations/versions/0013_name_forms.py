"""name forms

Revision ID: 0013_name_forms
Revises: 0012_tree_relation_language
Create Date: 2026-10-22 18:00:00.000000

The workspace's name-form rules, which the add form and the research suggestions read:
``patronymic_rules`` (a child's patronymic from the father's given name: an exact name,
or an ending that the son's and the daughter's endings replace) and ``surname_rules``
(a masculine surname ending and its feminine one). Every existing workspace gets the
Ukrainian default set below; a workspace made later gets
``app/application/name_forms/default_rules.json``, which starts as the same set. The
rules are data the members edit in Settings → Name forms.
"""

from __future__ import annotations

import unicodedata
import uuid
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0013_name_forms"
down_revision: Union[str, Sequence[str], None] = "0012_tree_relation_language"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (kind, father's name or ending, son's form, daughter's form)
PATRONYMICS = (
    ("ending", "", "ович", "івна"),
    ("ending", "о", "ович", "івна"),
    ("ending", "а", "ович", "івна"),
    ("ending", "ій", "ійович", "іївна"),
    ("ending", "ь", "ьович", "івна"),
    ("ending", "ей", "еевич", "еевна"),
    ("exact", "Микола", "Миколайович", "Миколаївна"),
    ("exact", "Григорій", "Григорович", "Григорівна"),
    ("exact", "Яків", "Якович", "Яківна"),
    ("exact", "Федір", "Федорович", "Федорівна"),
    ("exact", "Антін", "Антонович", "Антонівна"),
    ("exact", "Сидір", "Сидорович", "Сидорівна"),
    ("exact", "Прокіп", "Прокопович", "Прокопівна"),
    ("exact", "Нечипір", "Нечипорович", "Нечипорівна"),
    ("exact", "Ілля", "Ілліч", "Іллівна"),
    ("exact", "Лука", "Лукич", "Луківна"),
    ("exact", "Кузьма", "Кузьмич", "Кузьмівна"),
    ("exact", "Хома", "Хомич", "Хомівна"),
    ("exact", "Сава", "Савович", "Савівна"),
    ("exact", "Лев", "Львович", "Львівна"),
    ("exact", "Мойсей", "Мойсейович", "Мойсеївна"),
    ("exact", "Николай", "Николаевич", "Николаевна"),
    ("exact", "Илья", "Ильич", "Ильинична"),
    ("exact", "Яков", "Яковлевич", "Яковлевна"),
)
# (masculine ending, feminine ending)
SURNAMES = (
    ("ський", "ська"),
    ("цький", "цька"),
    ("зький", "зька"),
    ("ий", "а"),
    ("ій", "я"),
    ("ов", "ова"),
    ("ев", "ева"),
    ("єв", "єва"),
    ("ин", "ина"),
    ("ін", "іна"),
    ("їн", "їна"),
    ("ский", "ская"),
    ("цкий", "цкая"),
)


def _new_id() -> uuid.UUID:
    make = getattr(uuid, "uuid7", None)
    return make() if make is not None else uuid.uuid4()


def _key(text: str) -> str:
    return unicodedata.normalize("NFC", text.strip()).casefold()


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    ]


def upgrade() -> None:
    """Upgrade schema."""
    patronymic_rules = op.create_table(
        "patronymic_rules",
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("name_key", sa.String(length=60), nullable=False),
        sa.Column("son", sa.String(length=60), nullable=False),
        sa.Column("daughter", sa.String(length=60), nullable=False),
        *_timestamps(),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("kind IN ('exact', 'ending')", name="ck_patronymic_rules_kind"),
        sa.CheckConstraint("kind = 'ending' OR name <> ''", name="ck_patronymic_rules_exact_name"),
        sa.CheckConstraint("son <> '' AND daughter <> ''", name="ck_patronymic_rules_forms"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "kind", "name_key", name="uq_patronymic_rules_name"),
    )
    op.create_index(
        op.f("ix_patronymic_rules_workspace_id"), "patronymic_rules", ["workspace_id"], unique=False
    )
    surname_rules = op.create_table(
        "surname_rules",
        sa.Column("masculine", sa.String(length=60), nullable=False),
        sa.Column("masculine_key", sa.String(length=60), nullable=False),
        sa.Column("feminine", sa.String(length=60), nullable=False),
        *_timestamps(),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("masculine <> '' AND feminine <> ''", name="ck_surname_rules_forms"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "masculine_key", name="uq_surname_rules_masculine"),
    )
    op.create_index(
        op.f("ix_surname_rules_workspace_id"), "surname_rules", ["workspace_id"], unique=False
    )

    # SQLite hands the ids back as text.
    workspaces = [
        row[0] if isinstance(row[0], uuid.UUID) else uuid.UUID(str(row[0]))
        for row in op.get_bind().execute(sa.text("SELECT id FROM workspaces"))
    ]
    if not workspaces:
        return
    op.bulk_insert(
        patronymic_rules,
        [
            {
                "id": _new_id(),
                "workspace_id": workspace_id,
                "kind": kind,
                "name": name,
                "name_key": _key(name),
                "son": son,
                "daughter": daughter,
            }
            for workspace_id in workspaces
            for kind, name, son, daughter in PATRONYMICS
        ],
    )
    op.bulk_insert(
        surname_rules,
        [
            {
                "id": _new_id(),
                "workspace_id": workspace_id,
                "masculine": masculine,
                "masculine_key": _key(masculine),
                "feminine": feminine,
            }
            for workspace_id in workspaces
            for masculine, feminine in SURNAMES
        ],
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_surname_rules_workspace_id"), table_name="surname_rules")
    op.drop_table("surname_rules")
    op.drop_index(op.f("ix_patronymic_rules_workspace_id"), table_name="patronymic_rules")
    op.drop_table("patronymic_rules")
