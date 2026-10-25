"""``0018_suggestion_groups_off`` on SQLite and PostgreSQL: an archive from before it gets
every group on (no rows), a group can then be turned off once per archive and only by a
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

BEFORE = "0017_suggestion_dismissals"
AFTER = "0018_suggestion_groups_off"
TABLE = "suggestion_groups_off"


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


def _off(connection, workspace, group: str) -> None:
    connection.execute(
        sa.text(f"INSERT INTO {TABLE} (workspace_id, suggestion_group) VALUES (:ws, :group)"),
        {"ws": workspace, "group": group},
    )


def test_every_group_starts_on_and_a_group_turns_off_once_per_archive(engine):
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
        _off(connection, workspace, "photo")
    # Twice, or a group nobody knows: refused.
    for group in ("photo", "hobbies"):
        with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
            _off(connection, workspace, group)
    # Not an archive: refused.
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
        _off(connection, uuid4().hex if sqlite else uuid4(), "sex")
    # The archive goes, its switches with it.
    with engine.begin() as connection:
        connection.execute(sa.text("DELETE FROM workspaces WHERE id = :id"), {"id": workspace})
        assert connection.execute(sa.text(f"SELECT count(*) FROM {TABLE}")).scalar_one() == 0

    with engine.begin() as connection:
        _alembic(connection, command.downgrade, BEFORE)
    with engine.connect() as connection:
        assert TABLE not in _tables(connection)
