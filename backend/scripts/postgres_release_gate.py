"""Exercise Familyinator migrations against disposable PostgreSQL databases."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import psycopg2
import sqlalchemy as sa
from inator_backend_kit import PostgresReleaseHarness, PostgresTemporaryDatabasePolicy
from sqlalchemy.engine import URL

from scripts.entrypoint import _assert_head_schema

BACKEND_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_ROOT / "alembic.ini"
HEAD_REVISION = "0021_archive_switches"
RELEASE_GATE_PASSWORD = "release-gate"
RELEASE_GATE_HOSTS = frozenset({"postgres", "localhost", "127.0.0.1", "::1"})
DATABASE_POLICY = PostgresTemporaryDatabasePolicy(
    namespace="family",
    purposes=frozenset({"fresh", "rollback"}),
)
_LOCAL_RELEASE_DATABASE_URL = "postgresql://postgres:release-gate@localhost/postgres"
REQUIRED_TABLES = frozenset(
    {
        "users",
        "invite_codes",
        "workspaces",
        "workspace_memberships",
        "api_tokens",
        "browser_sessions",
        "people",
        "person_names",
        "families",
        "family_children",
        "events",
        "event_participants",
        "home_people",
        "repositories",
        "sources",
        "source_counters",
        "citations",
        "places",
        "place_names",
        "place_parents",
        "media",
        "media_links",
        "portraits",
        "gedcom_imports",
        "gedcom_records",
        "missing_media",
        "tree_settings",
        "patronymic_rules",
        "surname_rules",
        "merged_records",
        "duplicate_dismissals",
        "suggestion_dismissals",
        "suggestion_groups_off",
        "archive_switches",
    }
)


def _default_release_database_url() -> str:
    configured = os.environ.get("DATABASE_URL")
    if configured is not None:
        try:
            if sa.engine.make_url(configured).get_backend_name() == "postgresql":
                return configured
        except TypeError, ValueError, sa.exc.ArgumentError:
            pass
    return _LOCAL_RELEASE_DATABASE_URL


def _release_harness(database_url: str | None = None) -> PostgresReleaseHarness:
    return PostgresReleaseHarness(
        backend_root=BACKEND_ROOT,
        alembic_ini=ALEMBIC_INI,
        database_url=(_default_release_database_url() if database_url is None else database_url),
        database_policy=DATABASE_POLICY,
        admin_username="postgres",
        admin_password=RELEASE_GATE_PASSWORD,
        allowed_hosts=RELEASE_GATE_HOSTS,
        connection_factory=psycopg2.connect,
    )


# Built on first use, not at import: importing this module (the safety tests
# do) must work whatever DATABASE_URL the test run selects.
HARNESS: PostgresReleaseHarness | None = None


def _harness() -> PostgresReleaseHarness:
    global HARNESS
    if HARNESS is None:
        HARNESS = _release_harness()
    return HARNESS


def _validated_admin_url(database_url: str | None = None) -> URL:
    return (
        _release_harness(database_url) if database_url is not None else _harness()
    ).validated_admin_url()


def _assert_temporary_database(database: str) -> None:
    DATABASE_POLICY.validate(database)


def _sync_url(database: str) -> URL:
    return _harness().database_url_for(database, drivername="postgresql+psycopg2")


def _dsn(database: str) -> str:
    if database == "postgres":
        return _harness().admin_dsn()
    return _harness().dsn(database)


def _head_revision() -> str:
    head = _harness().head_revision()
    if head != HEAD_REVISION:
        raise RuntimeError(
            f"Release fixtures target {HEAD_REVISION}, but Alembic head is {head}; "
            "update the release gate with the migration"
        )
    return head


def _database_url(database: str) -> str:
    return _harness().database_url_for(database).render_as_string(hide_password=False)


def _run_alembic_check(database: str) -> None:
    _harness().check_migrations(database)


def _run_migration_entrypoint(database: str, *, expect_failure: bool = False) -> str:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.entrypoint",
            "--migrate-only",
        ],
        cwd=BACKEND_ROOT,
        env={
            **os.environ,
            "DATABASE_URL": _database_url(database),
            "AUTO_MIGRATE": "0",
            "MIGRATION_CONNECT_ATTEMPTS": "1",
        },
        capture_output=expect_failure,
        text=True,
        check=False,
    )
    output = f"{result.stdout or ''}\n{result.stderr or ''}"
    if expect_failure:
        if result.returncode == 0:
            raise RuntimeError("Conflicting PostgreSQL migration fixture unexpectedly succeeded")
        lowered_output = output.lower()
        if 'relation "api_tokens" already exists' not in lowered_output:
            raise RuntimeError(f"Migration failed for an unexpected reason:\n{output[-4000:]}")
    elif result.returncode != 0:
        raise subprocess.CalledProcessError(result.returncode, result.args)
    return output


def _verify_parallel_migrations(database: str) -> None:
    """Prove concurrent startup jobs serialize on the advisory lock."""

    command = [
        sys.executable,
        "-m",
        "scripts.entrypoint",
        "--migrate-only",
    ]
    env = {
        **os.environ,
        "DATABASE_URL": _database_url(database),
        "AUTO_MIGRATE": "0",
        "MIGRATION_CONNECT_ATTEMPTS": "1",
    }
    processes = [
        subprocess.Popen(
            command,
            cwd=BACKEND_ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        for _ in range(2)
    ]
    failures: list[str] = []
    try:
        for process in processes:
            output, _ = process.communicate(timeout=180)
            if process.returncode != 0:
                failures.append(output[-4000:])
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
                process.wait()
    if failures:
        raise RuntimeError(f"Parallel migration jobs failed: {failures!r}")


def _schema_signature(database: str) -> tuple[tuple[object, ...], ...]:
    with psycopg2.connect(_dsn(database)) as connection, connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT 'column', table_name, column_name, data_type,
                   udt_name, is_nullable, COALESCE(column_default, ''), ''
            FROM information_schema.columns
            WHERE table_schema = current_schema()
            UNION ALL
            SELECT 'constraint', c.relname, con.conname, con.contype::text,
                   pg_get_constraintdef(con.oid), '', '', ''
            FROM pg_constraint con
            JOIN pg_class c ON c.oid = con.conrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = current_schema()
            UNION ALL
            SELECT 'index', tablename, indexname, indexdef, '', '', '', ''
            FROM pg_indexes
            WHERE schemaname = current_schema()
            ORDER BY 1, 2, 3
            """
        )
        return tuple(cursor.fetchall())


def _verify_head_schema(database: str, expected_head: str) -> None:
    engine = sa.create_engine(_sync_url(database), poolclass=sa.pool.NullPool)
    try:
        with engine.connect() as connection:
            _assert_head_schema(connection, expected_head)
    finally:
        engine.dispose()

    with psycopg2.connect(_dsn(database)) as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema()"
        )
        missing = REQUIRED_TABLES - {row[0] for row in cursor.fetchall()}
        if missing:
            raise RuntimeError(f"Head schema is missing tables: {sorted(missing)!r}")


def _verify_transactional_failure(database: str) -> None:
    """A migration that fails part-way leaves nothing behind, and a retry works.

    The conflicting ``api_tokens`` table makes the initial migration fail at
    its last table: every table it created before that must roll back with it.
    """

    with psycopg2.connect(_dsn(database)) as connection, connection.cursor() as cursor:
        cursor.execute("CREATE TABLE api_tokens (id text PRIMARY KEY)")

    _run_migration_entrypoint(database, expect_failure=True)

    with psycopg2.connect(_dsn(database)) as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = current_schema() ORDER BY table_name"
        )
        tables = [row[0] for row in cursor.fetchall()]
        if tables != ["api_tokens"]:
            raise RuntimeError(f"Failed migration did not roll back its tables: {tables!r}")
        cursor.execute("DROP TABLE api_tokens")

    _run_migration_entrypoint(database)
    _verify_head_schema(database, HEAD_REVISION)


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


def main() -> None:
    global HARNESS
    configured_database_url = os.environ.get("DATABASE_URL")
    if not configured_database_url:
        raise RuntimeError("DATABASE_URL is required for the PostgreSQL release gate")
    HARNESS = _release_harness(configured_database_url)
    expected_head = _head_revision()
    with _harness().temporary_databases(("fresh", "rollback")) as databases:
        _verify_parallel_migrations(databases["fresh"])
        _verify_head_schema(databases["fresh"], expected_head)
        fresh_signature = _schema_signature(databases["fresh"])
        _run_migration_entrypoint(databases["fresh"])
        if _schema_signature(databases["fresh"]) != fresh_signature:
            raise RuntimeError("Repeated fresh migration changed the head schema")
        _run_alembic_check(databases["fresh"])

        _verify_transactional_failure(databases["rollback"])
        if _schema_signature(databases["rollback"]) != fresh_signature:
            raise RuntimeError("Retried and fresh schemas differ")

    _run_postgres_test_leg(configured_database_url)
    print(
        "PostgreSQL release gate passed: fresh, idempotence, retry and rollback "
        f"fixtures reached {expected_head}; the test suite's PostgreSQL leg passed"
    )


if __name__ == "__main__":
    main()
