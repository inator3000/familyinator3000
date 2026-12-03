"""Run the Familyinator API or one-shot database release operations."""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from functools import cache
from pathlib import Path

import sqlalchemy as sa
from alembic.script import ScriptDirectory
from inator_backend_kit import (
    AlembicMigrationRuntime,
    MetadataSchemaContract,
    MigrationOperation,
    MigrationPreflightContext,
    MigrationRuntimeConfig,
    app_starter,
    run_migration_entrypoint,
)
from inator_backend_kit.push import ensure_vapid_key_file

from app.config import DATABASE_URL
from app.secret_storage import get_keyring
from scripts.secret_storage import ensure_database_keyring

BACKEND_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_ROOT / "alembic.ini"


@cache
def _head_schema_contract() -> MetadataSchemaContract:
    import db.models  # noqa: F401  # register every runtime table
    from db.base import Base

    return MetadataSchemaContract.build(Base.metadata)


def _assert_head_schema(connection: sa.Connection, expected_head: str) -> None:
    """Validate that the migrated database matches the Familyinator runtime metadata."""

    _head_schema_contract()(connection, expected_head)


def _validate_preflight(
    connection: sa.Connection,
    context: MigrationPreflightContext,
) -> None:
    # The first migration is the whole schema, so a database is either empty
    # or stamped; anything else is not this application's and stays untouched.
    if context.is_empty:
        return
    if context.is_unstamped:
        raise RuntimeError("Non-empty database is missing the Alembic revision table")


class FamilyinatorMigrationRuntime(AlembicMigrationRuntime):
    """Provision the keyring only under the database's migration lock."""

    def _acquire_migration_lock(self, connection: sa.Connection) -> None:
        super()._acquire_migration_lock(connection)
        if ensure_database_keyring(connection, ScriptDirectory.from_config(self.alembic_config())):
            # Once per installation: the deploy log says when, so the volume gets backed up.
            print(
                "Created the encryption keyring (DATA_ENCRYPTION_KEYRING_FILE); "
                "back up the data-secrets volume apart from the database",
                flush=True,
            )

    def _make_transaction_read_only(self, connection: sa.Connection) -> None:
        super()._make_transaction_read_only(connection)
        # The database stays read-only; only the keyring's volume may change.
        # Read the revision after taking the lock an upgrade holds.
        self._acquire_migration_lock(connection)


def create_migration_runtime(
    database_url: str | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> AlembicMigrationRuntime:
    """Build the shared runtime with Familyinator-owned schema validators."""

    return FamilyinatorMigrationRuntime(
        MigrationRuntimeConfig.from_env(
            app_namespace="familyinator3000",
            database_url=database_url or DATABASE_URL,
            alembic_ini_path=ALEMBIC_INI,
            environ=environ,
        ),
        head_schema_validator=_assert_head_schema,
        preflight_validator=_validate_preflight,
    )


# The kit's uvicorn wrapper bounds the graceful shutdown, so a stop always
# reaches the lifespan's pool disposal inside Docker's stop timeout.
_serve_api = app_starter("app.main:app")


def start_application(host: str, port: int) -> None:
    # A missing or unreadable keyring stops the start, not the first request
    # that stores or reads an ntfy token.
    get_keyring()
    # The Web Push key (WEB_PUSH_VAPID_KEY_FILE, on the data-secrets volume):
    # made once, kept for good; a path it cannot write stops the start.
    ensure_vapid_key_file()
    _serve_api(host, port)


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> MigrationOperation:
    source = os.environ if environ is None else environ
    return run_migration_entrypoint(
        create_migration_runtime(environ=source),
        start_application=start_application,
        argv=argv,
        environ=source,
        description=__doc__ or "",
    )


if __name__ == "__main__":
    main()
