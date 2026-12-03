"""notification_settings.ntfy_token: encrypted at rest with the keyring

Revision ID: 0029_encrypted_ntfy_tokens
Revises: 0028_notifications
Create Date: 2026-12-03 19:30:00

From this revision on Familyinator sends ntfy, and each account's ntfy access
token is stored encrypted with the application keyring
(``DATA_ENCRYPTION_KEYRING_FILE``, backend-kit's AES-256-GCM envelope, purpose
``notification_settings.ntfy_token``). The column stays TEXT; no column
changes. This revision is the boundary the keyring checks use
(``scripts/secret_storage.py``): a database before it has never stored an
encrypted value, so the migration step creates the keyring for it, under the
migration lock, before this revision runs; from it on the database needs that
keyring. Back the file up apart from the database.

Familyinator offered no ntfy before, so no account should hold a token. Any
token stored anyway is encrypted in place. A token that already authenticates
under the keyring for this column's purpose is left alone, so running the
conversion twice (a stamp lost or reset after it committed) encrypts nothing
a second time. On PostgreSQL the table is locked for the conversion and then
rebuilt, so its files keep no old row version with a token in clear.

The downgrade decrypts every token back to plaintext with the same keyring,
for the release before, which reads the column as plain text.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from inator_backend_kit.secret_columns import lock_secret_tables

from app.secret_storage import Keyring, SecretStorageError, get_keyring

# revision identifiers, used by Alembic.
revision: str = "0029_encrypted_ntfy_tokens"
down_revision: Union[str, Sequence[str], None] = "0028_notifications"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Frozen: never discover columns from the models in a revision.
TABLE = "notification_settings"
COLUMN = "ntfy_token"
PURPOSE = "notification_settings.ntfy_token"
SECRET_COLUMNS = {TABLE: {COLUMN: PURPOSE}}


def _rebuild_table(connection: sa.Connection) -> None:
    # PostgreSQL keeps the old version of every updated row, with its token in
    # clear, in the table's file until vacuum reuses the space (which does not
    # erase it). A type change through an expression rebuilds the table and
    # its indexes from the live rows only; the old files go with this commit.
    if connection.dialect.name == "postgresql":
        op.execute(f"ALTER TABLE {TABLE} ALTER COLUMN {COLUMN} TYPE TEXT USING ({COLUMN} || '')")


def _is_envelope(ring: Keyring, stored: str) -> bool:
    try:
        ring.decrypt(stored, PURPOSE)
    except SecretStorageError:
        return False
    return True


def _tokens(connection: sa.Connection) -> tuple[sa.TableClause, list[sa.Row]]:
    table = sa.table(TABLE, sa.column("user_id"), sa.column(COLUMN, sa.Text()))
    rows = connection.execute(
        sa.select(table.c.user_id, table.c[COLUMN]).where(table.c[COLUMN].is_not(None))
    ).all()
    return table, rows


def upgrade() -> None:
    ring = get_keyring()  # A missing or unreadable keyring fails before any change.
    connection = op.get_bind()
    lock_secret_tables(connection, SECRET_COLUMNS)
    table, rows = _tokens(connection)
    if not rows:
        return
    for user_id, stored in rows:
        if _is_envelope(ring, stored):
            continue
        connection.execute(
            sa.update(table)
            .where(table.c.user_id == user_id)
            .values({COLUMN: ring.encrypt(stored, PURPOSE)})
        )
    _rebuild_table(connection)


def downgrade() -> None:
    ring = get_keyring()
    connection = op.get_bind()
    lock_secret_tables(connection, SECRET_COLUMNS)
    table, rows = _tokens(connection)
    for user_id, stored in rows:
        connection.execute(
            sa.update(table)
            .where(table.c.user_id == user_id)
            .values({COLUMN: ring.decrypt(stored, PURPOSE)})
        )
