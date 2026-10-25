"""one-line values saved before backend-kit 1.1.0

Revision ID: 0020_single_line_values
Revises: 0019_media_location
Create Date: 2026-10-25 14:30:00.000000

Since backend-kit 1.1.0 (#90) a name, a place, a title, a page, a URL or a custom event
type is one line: Enter, Tab or a control character in it answers 422. A value saved
before could still hold one, so the field looked clean and saving it answered 422
(Misaka 19771: «90 - окей»). Every such column is run once through ``_one_line``, a
copy of ``app.domain.text.one_line`` as the GEDCOM import joins lines with it today
(line breaks and tabs → one space, other control characters go; a copy, so that this
revision does what it did whatever that function becomes), then trimmed. An optional
value left blank becomes NULL; a required one (a place name, a title, a repository
name, a custom event's type) is left empty for a member to fill. A value that is
already one line is not written, so a second run changes nothing. A changed name gets
its search key again from ``app.domain.names.search_key``, imported when the upgrade
runs: the key is a cache the running app reads, so it must be the app's own (a change
to that module must keep this import working). Only counts per column are logged,
never a value. The downgrade changes nothing: the old values are gone.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0020_single_line_values"
down_revision: Union[str, Sequence[str], None] = "0019_media_location"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

LOGGER = logging.getLogger("alembic.runtime.migration")

# The one-line fields of the API (``single_line=True``), by table; the required ones
# are NOT NULL. Notes, the biography, descriptions, the address and citation text
# keep their lines.
COLUMNS: dict[str, tuple[str, ...]] = {
    "person_names": ("given", "patronymic", "surname", "prefix", "suffix", "nickname"),
    "place_names": ("name", "lang"),
    "events": ("custom_type", "place_text"),
    "sources": ("title", "author", "call_number", "place_text", "url"),
    "citations": ("page",),
    "repositories": ("name", "short_name", "url"),
    "media": ("title",),
}
REQUIRED = {
    ("place_names", "name"),
    ("sources", "title"),
    ("repositories", "name"),
    ("media", "title"),
    ("events", "custom_type"),  # ck_events_custom_type: set exactly on a custom event
}
NAME_KEY = ("given", "patronymic", "surname", "nickname")  # what ``search_key`` reads


# ``app.domain.text`` as of this revision.
_BREAK_RUN = re.compile(r"\s*[\t\n\v\f\r\x85\u2028\u2029]\s*")


def _one_line(text: str) -> str:
    joined = _BREAK_RUN.sub(" ", text)
    return "".join(char for char in joined if unicodedata.category(char) != "Cc")


def _clean(table: str, column: str, value: str | None) -> str | None:
    if value is None or _one_line(value) == value:
        return value
    single = _one_line(value).strip()
    return single if single or (table, column) in REQUIRED else None


def upgrade() -> None:
    """Upgrade schema."""
    from app.domain.names import search_key

    bind = op.get_bind()
    for table, columns in COLUMNS.items():
        keyed = table == "person_names"
        read = (*columns, *(c for c in NAME_KEY if c not in columns)) if keyed else columns
        rows = bind.execute(sa.text(f"SELECT id, {', '.join(read)} FROM {table}")).all()
        changed = dict.fromkeys(columns, 0)
        for row in rows:
            values = dict(zip(read, row[1:], strict=True))
            update = {}
            for column in columns:
                single = _clean(table, column, values[column])
                if single != values[column]:
                    update[column] = values[column] = single
                    changed[column] += 1
            if not update:
                continue
            if keyed:
                update["search_key"] = search_key(values[c] for c in NAME_KEY)
            assignments = ", ".join(f"{column} = :{column}" for column in update)
            bind.execute(
                sa.text(f"UPDATE {table} SET {assignments} WHERE id = :row_id"),
                {**update, "row_id": row[0]},
            )
        for column, count in changed.items():
            if count:
                LOGGER.info("%s.%s: %d value(s) made one line", table, column, count)


def downgrade() -> None:
    """Downgrade schema: nothing (the values before cannot come back, nor need to)."""
