"""Provision and rotate the keyring of Familyinator's encrypted columns.

``python -m scripts.secret_storage add-key --offline | reencrypt --offline |
verify | secrets-reset`` are backend-kit's (``run_secret_storage_command``) with
Familyinator's envelope format and columns. Arguments are actions and flags
only; nothing prints a key, a value or the database URL. ``secrets-reset`` is
the way back when the keyring is lost: it erases the encrypted values after a
typed confirmation (docs/install/backup-and-restore.md).

`ensure_database_keyring` runs inside the migration and preflight steps,
under the application's migration lock: it creates a missing keyring only for
a database that has never stored an encrypted value, and checks an existing
one against the stored values once the database has them.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from inator_backend_kit.secret_columns import (
    SecretColumns,
    encrypted_columns,
    run_secret_storage_command,
    verify_keyring_sample,
)
from inator_backend_kit.secret_columns import (
    ensure_database_keyring as _ensure_database_keyring,
)
from inator_backend_kit.secrets_reset import SecretsReset, SecretWords

from app.secret_storage import STORAGE_FORMAT, Keyring, keyring_path

if TYPE_CHECKING:
    from alembic.script import ScriptDirectory
    from inator_backend_kit import MigrationRuntimeConfig
    from sqlalchemy import Connection

# The first revision that stores an encrypted value (it encrypts any ntfy
# token stored before it). A database at or after it needs the keyring that
# wrote it, even if every token has since been removed: never guess key loss
# from row counts.
ENCRYPTION_REVISION = "0029_encrypted_ntfy_tokens"


def _migration_config() -> MigrationRuntimeConfig:
    from scripts.entrypoint import create_migration_runtime

    return create_migration_runtime().config


# What ``secrets-reset`` says before it erases anything. A new encrypted
# column needs its words here (tests/test_secrets_reset.py).
SECRETS_RESET = SecretsReset(
    app="Familyinator",
    command=(
        "docker compose run --rm app "
        "/app/backend/.venv/bin/python -m scripts.secret_storage secrets-reset"
    ),
    words={
        "notification_settings.ntfy_token": SecretWords(
            what="Access tokens for ntfy",
            enter_again="each person who uses one, in Settings → Notifications",
        ),
    },
    untouched=(
        "people, families, events, places, sources and photos; accounts, passwords, invites "
        "and API tokens; every other setting."
    ),
    encryption_revision=ENCRYPTION_REVISION,
    migration_config=_migration_config,
)


def secret_columns() -> SecretColumns:
    """``{table: {column: purpose}}`` of every encrypted column of the models."""

    import db.models  # noqa: F401  # register every table
    from db.base import Base

    return encrypted_columns(Base.metadata)


def verify_secret_storage(connection: Connection, keyring: Keyring) -> int:
    """Authenticate a sample of the stored values: the keyring is this database's."""

    return verify_keyring_sample(connection, keyring, secret_columns())


def ensure_database_keyring(
    connection: Connection,
    scripts: ScriptDirectory,
    path: Path | None = None,
) -> bool:
    """Check the keyring against the database, or create it for one without secrets.

    The caller holds the migration advisory lock on ``connection`` until its
    transaction ends, and calls this after taking it. The database is only
    read. Returns True when a keyring was created.
    """

    return _ensure_database_keyring(
        connection,
        scripts,
        keyring_path() if path is None else path,
        STORAGE_FORMAT,
        encryption_revision=ENCRYPTION_REVISION,
        verify=verify_secret_storage,
        version_table=os.environ.get("ALEMBIC_VERSION_TABLE", "alembic_version"),
        reset_command=SECRETS_RESET.command,
    )


def _database_url() -> str:
    from app.config import DATABASE_URL

    return DATABASE_URL


def main(argv: list[str] | None = None) -> int:
    return run_secret_storage_command(
        argv,
        keyring_path=keyring_path,
        storage_format=STORAGE_FORMAT,
        database_url=_database_url,
        columns=secret_columns,
        description=__doc__,
        secrets_reset=SECRETS_RESET,
    )


if __name__ == "__main__":
    sys.exit(main())
