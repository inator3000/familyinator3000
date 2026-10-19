from __future__ import annotations

from types import SimpleNamespace

import sqlalchemy as sa
from inator_backend_kit.testing import sqlite_test_sync_engine

from scripts import entrypoint


class _FakeMigrationRuntime:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def wait_for_database(self, *, on_retry=None) -> None:
        self.calls.append("wait")

    def upgrade(self) -> str:
        self.calls.append("upgrade")
        return "0001_initial_schema"

    def preflight(self) -> object:
        self.calls.append("preflight")
        return SimpleNamespace(
            summary=lambda: "Migration preflight: (empty) -> 0001_initial_schema"
        )


def test_migration_lock_keeps_its_namespace() -> None:
    # The namespace names the database-scoped migration lock: a release that
    # changed it could migrate concurrently with one still holding the old lock.
    runtime = entrypoint.create_migration_runtime(
        "sqlite+pysqlite:///:memory:",
        environ={},
    )

    assert runtime.config.app_namespace == "familyinator3000"


def test_head_schema_accepts_runtime_metadata_contract(tmp_path) -> None:
    import db.models  # noqa: F401
    from db.base import Base

    # A copy: once a PostgreSQL create_all ran in this process (the suite on
    # a PostgreSQL DATABASE_URL), SQLAlchemy creates use_alter foreign keys
    # of the shared metadata only by ALTER, which SQLite cannot do.
    head_schema = sa.MetaData()
    for table in Base.metadata.tables.values():
        table.to_metadata(head_schema)
    engine = sqlite_test_sync_engine(tmp_path / "family.db")
    try:
        head_schema.create_all(engine)
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE alembic_version (version_num VARCHAR(64) NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO alembic_version (version_num) VALUES ('expected-head')"
            )
            entrypoint._assert_head_schema(connection, "expected-head")
    finally:
        engine.dispose()


def test_migrate_only_exits_before_starting_api(monkeypatch) -> None:
    calls: list[str] = []
    runtime = _FakeMigrationRuntime()
    monkeypatch.setattr(
        entrypoint,
        "create_migration_runtime",
        lambda **_kwargs: runtime,
    )
    monkeypatch.setattr(
        entrypoint,
        "start_application",
        lambda *_args: calls.append("serve"),
    )

    operation = entrypoint.main(["--migrate-only"], environ={})

    assert operation.value == "migrate-only"
    assert runtime.calls == ["wait", "upgrade"]
    assert calls == []


def test_preflight_waits_and_exits_before_starting_api(monkeypatch) -> None:
    calls: list[str] = []
    runtime = _FakeMigrationRuntime()
    monkeypatch.setattr(
        entrypoint,
        "create_migration_runtime",
        lambda **_kwargs: runtime,
    )
    monkeypatch.setattr(
        entrypoint,
        "start_application",
        lambda *_args: calls.append("serve"),
    )

    operation = entrypoint.main(["--migration-preflight"], environ={})

    assert operation.value == "migration-preflight"
    assert runtime.calls == ["wait", "preflight"]
    assert calls == []


def test_self_hosted_startup_migrates_before_starting_api(monkeypatch) -> None:
    calls: list[str] = []
    runtime = _FakeMigrationRuntime()
    monkeypatch.setattr(
        entrypoint,
        "create_migration_runtime",
        lambda **_kwargs: runtime,
    )
    monkeypatch.setattr(
        entrypoint,
        "start_application",
        lambda host, port: calls.append(f"serve:{host}:{port}"),
    )

    operation = entrypoint.main([], environ={})

    assert operation.value == "start-application"
    assert runtime.calls == ["wait", "upgrade"]
    assert calls == ["serve:0.0.0.0:8000"]


def test_managed_startup_skips_migration(monkeypatch) -> None:
    calls: list[str] = []
    runtime = _FakeMigrationRuntime()
    monkeypatch.setattr(
        entrypoint,
        "create_migration_runtime",
        lambda **_kwargs: runtime,
    )
    monkeypatch.setattr(
        entrypoint,
        "start_application",
        lambda host, port: calls.append(f"serve:{host}:{port}"),
    )

    operation = entrypoint.main([], environ={"AUTO_MIGRATE": "0"})

    assert operation.value == "start-application"
    assert runtime.calls == []
    assert calls == ["serve:0.0.0.0:8000"]
