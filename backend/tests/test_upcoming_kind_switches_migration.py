"""``0022_upcoming_kind_switches`` on SQLite and PostgreSQL: an archive from before it keeps
its switches and counts every kind, the new switches can then be set, and the downgrade
takes only them away."""

from __future__ import annotations

from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy import event, make_url

import db.models  # noqa: F401  # registers every table on Base.metadata
from db.base import Base
from tests.test_name_forms_migration import _alembic

BEFORE = "0021_archive_switches"
AFTER = "0022_upcoming_kind_switches"
TABLE = "archive_switches"
OLD_CHECK = "switch IN ('dead_ages', 'inexact_dates')"


@pytest.fixture(params=["sqlite", "postgresql"])
def engine(request, tmp_path):
    if request.param == "sqlite":
        engine = sa.create_engine(f"sqlite:///{tmp_path / 'migrate.db'}")

        # The suite's SQLite connections enforce foreign keys; so does this one.
        @event.listens_for(engine, "connect")
        def _foreign_keys(dbapi_connection, _record):
            dbapi_connection.execute("PRAGMA foreign_keys = ON")

        # The schema at 0021: every table as now, and this one with its old CHECK.
        with engine.begin() as connection:
            Base.metadata.create_all(
                connection, tables=[t for t in Base.metadata.sorted_tables if t.name != TABLE]
            )
            connection.execute(
                sa.text(
                    f"""
                    CREATE TABLE {TABLE} (
                        workspace_id CHAR(32) NOT NULL,
                        switch VARCHAR(32) NOT NULL,
                        enabled BOOLEAN NOT NULL,
                        updated_at DATETIME DEFAULT (CURRENT_TIMESTAMP) NOT NULL,
                        CONSTRAINT pk_archive_switches PRIMARY KEY (workspace_id, switch),
                        CONSTRAINT ck_archive_switches_switch CHECK ({OLD_CHECK}),
                        FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE
                    )
                    """
                )
            )
            _alembic(connection, command.stamp, BEFORE)
    else:
        url = make_url(request.getfixturevalue("postgres_database"))
        engine = sa.create_engine(url.set(drivername="postgresql+psycopg2"))
        with engine.begin() as connection:
            _alembic(connection, command.upgrade, BEFORE)
    try:
        yield engine
    finally:
        engine.dispose()


def _set(connection, workspace, switch: str, on: bool = False) -> None:
    connection.execute(
        sa.text(f"INSERT INTO {TABLE} (workspace_id, switch, enabled) VALUES (:ws, :switch, :on)"),
        {"ws": workspace, "switch": switch, "on": on},
    )


def _rows(connection) -> set[tuple[str, bool]]:
    return {
        (switch, bool(on))
        for switch, on in connection.execute(sa.text(f"SELECT switch, enabled FROM {TABLE}"))
    }


def test_the_new_switches_can_be_set_and_the_old_ones_stay(engine):
    sqlite = engine.dialect.name == "sqlite"
    workspace = uuid4().hex if sqlite else uuid4()
    with engine.begin() as connection:
        connection.execute(
            sa.text("INSERT INTO workspaces (id, name, kind) VALUES (:id, 'w', 'shared')"),
            {"id": workspace},
        )
        _set(connection, workspace, "inexact_dates", True)
    # Before it, the new names are refused.
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
        _set(connection, workspace, "birthdays")

    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
    # No row is added: every kind stays at its default, on.
    with engine.connect() as connection:
        assert _rows(connection) == {("inexact_dates", True)}

    with engine.begin() as connection:
        # The switch of the migration before it stays allowed, with the three new ones.
        for switch in ("dead_ages", "birthdays", "wedding_anniversaries", "death_anniversaries"):
            _set(connection, workspace, switch)
    # Twice, a switch nobody knows, not an archive: refused, as before.
    for switch in ("birthdays", "hobbies"):
        with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
            _set(connection, workspace, switch)
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
        _set(connection, uuid4().hex if sqlite else uuid4(), "dead_ages")

    with engine.begin() as connection:
        _alembic(connection, command.downgrade, BEFORE)
    # Only the new switches go; the old CHECK is back.
    with engine.connect() as connection:
        assert _rows(connection) == {("inexact_dates", True), ("dead_ages", False)}
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
        _set(connection, workspace, "birthdays")

    # The rows still go with their archive after the rebuild.
    with engine.begin() as connection:
        connection.execute(sa.text("DELETE FROM workspaces WHERE id = :id"), {"id": workspace})
    with engine.connect() as connection:
        assert _rows(connection) == set()
