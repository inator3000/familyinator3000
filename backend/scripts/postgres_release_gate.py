"""Exercise Familyinator migrations against disposable PostgreSQL databases.

The scenarios run on backend-kit's release-gate runner
(``inator_backend_kit.postgres_release_gate``), which drives the entrypoint,
checks where each database stands and drops the databases afterwards:

- ``fresh``: two migration entrypoints started together on an empty database
  both succeed (they serialise on the migration lock); the head schema is the
  one the application checks at every startup; migrating again changes
  nothing; ``alembic check`` finds no drift between the models and the schema.
- ``rollback`` (the transactional rollback fixture): a conflicting
  ``api_tokens`` table makes the initial migration fail at its last table.
  Every table it created before that must roll back with it, which the runner
  checks by comparing the revision and the whole schema before and after.
  With the conflict gone, a retry reaches the head with the fresh schema.

Then the suite's PostgreSQL leg runs.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path

import psycopg2
import sqlalchemy as sa
from inator_backend_kit import (
    AssertRevision,
    CheckMigrations,
    ConcurrentEntrypoints,
    ExpectEntrypointFailure,
    PostgresReleaseGate,
    ReleaseScenario,
    RunEntrypoint,
    SameSchemaAs,
    SchemaSignature,
    Step,
    describe_schema_difference,
    release_gate_harness,
)

from app.secret_storage import KEYRING_ENV
from scripts.entrypoint import _assert_head_schema

BACKEND_ROOT = Path(__file__).resolve().parents[1]
# The entrypoint as a deploy job runs it: migrate, then stop.
MIGRATE_ONLY = ("--migrate-only",)
MIGRATION_ENVIRONMENT = {"AUTO_MIGRATE": "0", "MIGRATION_CONNECT_ATTEMPTS": "1"}
# The initial migration creates api_tokens last of all its tables.
CONFLICT = 'relation "api_tokens" already exists'


def _execute(gate: PostgresReleaseGate, statement: str) -> Callable[[str], None]:
    def execute(database: str) -> None:
        connection = psycopg2.connect(gate.harness.dsn(database))
        try:
            # psycopg2's `with connection` commits; it does not close.
            with connection, connection.cursor() as cursor:
                cursor.execute(statement)
        finally:
            connection.close()

    return execute


def _verify_head_schema(gate: PostgresReleaseGate) -> Callable[[str], None]:
    def verify(database: str) -> None:
        url = gate.harness.database_url_for(database, drivername="postgresql+psycopg2")
        engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
        try:
            with engine.connect() as connection:
                _assert_head_schema(connection, gate.revisions().head)
        finally:
            engine.dispose()

    return verify


class _SchemaUnchanged:
    """Record the schema; after the steps in between it must be the same."""

    def __init__(self, gate: PostgresReleaseGate) -> None:
        self._gate = gate
        self._recorded: dict[str, SchemaSignature] = {}

    def record(self, database: str) -> None:
        self._recorded[database] = self._gate.schema_signature(database)

    def compare(self, database: str) -> None:
        recorded, current = self._recorded[database], self._gate.schema_signature(database)
        if current != recorded:
            difference = describe_schema_difference(
                recorded, current, "the first migration", "the repeated one"
            )
            raise RuntimeError(
                "Repeated fresh migration changed the head schema:\n"
                + (difference or "the same rows in another order")
            )


def _scenarios(
    gate: PostgresReleaseGate, environment: Mapping[str, str]
) -> tuple[ReleaseScenario, ...]:
    head_schema = Step("head schema matches the runtime metadata", _verify_head_schema(gate))
    repeated = _SchemaUnchanged(gate)
    return (
        ReleaseScenario(
            "fresh",
            (
                ConcurrentEntrypoints(arguments=MIGRATE_ONLY, environment=environment),
                AssertRevision("head"),
                head_schema,
                Step("record the head schema", repeated.record),
                RunEntrypoint(MIGRATE_ONLY, environment=environment),
                Step("a repeated migration changed nothing", repeated.compare),
                CheckMigrations(),
            ),
        ),
        ReleaseScenario(
            "rollback",
            (
                Step(
                    "take the api_tokens table name",
                    _execute(gate, "CREATE TABLE api_tokens (id text PRIMARY KEY)"),
                ),
                ExpectEntrypointFailure(
                    reason=CONFLICT,
                    arguments=MIGRATE_ONLY,
                    environment=environment,
                ),
                Step("drop the conflicting table", _execute(gate, "DROP TABLE api_tokens")),
                RunEntrypoint(MIGRATE_ONLY, environment=environment),
                AssertRevision("head"),
                head_schema,
                SameSchemaAs("fresh"),
            ),
        ),
    )


def _run_postgres_test_leg(server_url: str) -> None:
    """The suite's PostgreSQL leg: each test that takes the ``session``
    fixture runs once more, on a database the kit creates and drops for it.
    No two tests share a database, so the leg keeps the suite's xdist
    workers."""

    test_url = sa.make_url(server_url).set(drivername="postgresql+asyncpg")
    environment = {name: value for name, value in os.environ.items() if name != "DATABASE_URL"}
    environment["INATOR_TEST_POSTGRES_URL"] = test_url.render_as_string(hide_password=False)
    environment["INATOR_TEST_POSTGRES_REQUIRED"] = "1"
    subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-k", "postgresql"],
        cwd=BACKEND_ROOT,
        env=environment,
        check=True,
    )


def release_gate(environ: Mapping[str, str]) -> PostgresReleaseGate:
    """The gate on the ``DATABASE_URL`` server; the kit's harness refuses any
    server, credentials or database name that is not a disposable release one."""

    harness = release_gate_harness(
        backend_root=BACKEND_ROOT,
        namespace="family",
        purposes=("fresh", "rollback"),
        connection_factory=psycopg2.connect,
        environ=environ,
    )
    return PostgresReleaseGate(harness)


def main(environ: Mapping[str, str] | None = None) -> None:
    source = os.environ if environ is None else environ
    gate = release_gate(source)
    # The migrations provision the keyring as a deploy's do: one file for
    # every database of the gate, in a directory of its own.
    keyring = Path(tempfile.mkdtemp(prefix="family-release-keyring-")) / "keyring.json"
    environment = {**MIGRATION_ENVIRONMENT, KEYRING_ENV: str(keyring)}
    report = gate.run(_scenarios(gate, environment))
    _run_postgres_test_leg(source["DATABASE_URL"])
    print(
        "PostgreSQL release gate passed: concurrent, idempotent, retried and rolled-back "
        f"migrations reached {report.head}; the test suite's PostgreSQL leg passed"
    )


if __name__ == "__main__":
    main()
