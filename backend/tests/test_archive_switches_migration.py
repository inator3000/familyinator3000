"""``0021_archive_switches`` on SQLite and PostgreSQL: an archive from before it keeps every
switch at its default (no rows), a switch can then be set once per archive and only by a
known name, the row goes with its archive, and the downgrade takes the table away."""

from __future__ import annotations

from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy import event, make_url

import db.models  # noqa: F401  # registers every table on Base.metadata
from db.base import Base
from tests.test_name_forms_migration import _alembic, _tables

BEFORE = "0020_single_line_values"
AFTER = "0021_archive_switches"
TABLE = "archive_switches"


@pytest.fixture(params=["sqlite", "postgresql"])
def engine(request, tmp_path):
    if request.param == "sqlite":
        engine = sa.create_engine(f"sqlite:///{tmp_path / 'migrate.db'}")

        # The suite's SQLite connections enforce foreign keys; so does this one.
        @event.listens_for(engine, "connect")
        def _foreign_keys(dbapi_connection, _record):
            dbapi_connection.execute("PRAGMA foreign_keys = ON")

        with engine.begin() as connection:
            Base.metadata.create_all(
                connection, tables=[t for t in Base.metadata.sorted_tables if t.name != TABLE]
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


def test_every_switch_starts_at_its_default_and_is_set_once_per_archive(engine):
    sqlite = engine.dialect.name == "sqlite"
    workspace = uuid4().hex if sqlite else uuid4()
    with engine.begin() as connection:
        assert TABLE not in _tables(connection)
        connection.execute(
            sa.text("INSERT INTO workspaces (id, name, kind) VALUES (:id, 'w', 'shared')"),
            {"id": workspace},
        )

    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
    with engine.connect() as connection:
        assert connection.execute(sa.text(f"SELECT count(*) FROM {TABLE}")).scalar_one() == 0

    with engine.begin() as connection:
        _set(connection, workspace, "dead_ages")
    # Twice, or a switch nobody knows: refused.
    for switch in ("dead_ages", "hobbies"):
        with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
            _set(connection, workspace, switch)
    # Not an archive: refused.
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
        _set(connection, uuid4().hex if sqlite else uuid4(), "inexact_dates", True)
    # The archive goes, its switches with it.
    with engine.begin() as connection:
        connection.execute(sa.text("DELETE FROM workspaces WHERE id = :id"), {"id": workspace})
        assert connection.execute(sa.text(f"SELECT count(*) FROM {TABLE}")).scalar_one() == 0

    with engine.begin() as connection:
        _alembic(connection, command.downgrade, BEFORE)
    with engine.connect() as connection:
        assert TABLE not in _tables(connection)
