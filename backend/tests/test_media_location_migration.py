"""``0019_media_location`` on an archive with stored files, on SQLite and PostgreSQL:
every row stays; its photos wait for the backfill (``gps_read`` false) while a PDF or a
text has nothing to read; the downgrade gives the 0018 table back with the rows in it.
On PostgreSQL a half or impossible location is refused."""

from __future__ import annotations

import re
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy import event, make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateTable

import db.models  # noqa: F401  # registers every table on Base.metadata
from db.base import Base

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"
BEFORE = "0018_suggestion_groups_off"
# This migration itself: a later one must not change what is measured here.
AFTER = "0019_media_location"
NEW = ("latitude", "longitude", "gps_read")
FILES = {"photo": "image/jpeg", "scan": "application/pdf", "document": "text/plain; charset=utf-8"}


def _alembic(connection, action, revision: str) -> None:
    config = Config(str(ALEMBIC_INI))
    config.attributes["connection"] = connection
    action(config, revision)


def _columns(connection) -> set[str]:
    return {column["name"] for column in sa.inspect(connection).get_columns("media")}


def _sqlite_at_0018(engine) -> None:
    """Today's tables with ``media`` as 0018 left it, stamped."""

    media = Base.metadata.tables["media"]
    ddl = str(CreateTable(media).compile(dialect=engine.dialect))
    kept = [line for line in ddl.splitlines() if not any(name in line for name in NEW)]
    ddl = re.sub(r",(\s*\))\s*$", r"\1", "\n".join(kept).rstrip())
    with engine.begin() as connection:
        Base.metadata.create_all(
            connection, tables=[t for t in Base.metadata.sorted_tables if t is not media]
        )
        connection.exec_driver_sql(ddl)
        assert not _columns(connection) & set(NEW)
        _alembic(connection, command.stamp, BEFORE)


@pytest.fixture(params=["sqlite", "postgresql"])
def engine(request, tmp_path):
    if request.param == "sqlite":
        engine = sa.create_engine(f"sqlite:///{tmp_path / 'migrate.db'}")

        # The suite's SQLite connections enforce foreign keys; so does this one.
        @event.listens_for(engine, "connect")
        def _foreign_keys(dbapi_connection, _record):
            dbapi_connection.execute("PRAGMA foreign_keys = ON")

        _sqlite_at_0018(engine)
    else:
        url = make_url(request.getfixturevalue("postgres_database"))
        engine = sa.create_engine(url.set(drivername="postgresql+psycopg2"))
        with engine.begin() as connection:
            _alembic(connection, command.upgrade, BEFORE)
    try:
        yield engine
    finally:
        engine.dispose()


def _stored_files(engine) -> dict:
    workspace = uuid4()
    rows = {uuid4(): kind for kind in FILES}
    sqlite = engine.dialect.name == "sqlite"
    with engine.begin() as connection:
        connection.execute(
            sa.text("INSERT INTO workspaces (id, name, kind) VALUES (:id, 'w', 'shared')"),
            {"id": workspace.hex if sqlite else workspace},
        )
        for media_id, kind in rows.items():
            connection.execute(
                sa.text(
                    "INSERT INTO media (id, workspace_id, kind, title, file_name, content_type,"
                    " size_bytes, sha256) VALUES (:id, :ws, :kind, :kind, :kind, :type, 1, 'x')"
                ),
                {
                    "id": media_id.hex if sqlite else media_id,
                    "ws": workspace.hex if sqlite else workspace,
                    "kind": kind,
                    "type": FILES[kind],
                },
            )
    return {(media_id.hex if sqlite else media_id): kind for media_id, kind in rows.items()}


def _read_state(connection) -> dict:
    found = connection.execute(sa.text("SELECT id, kind, gps_read, latitude FROM media")).all()
    return {row.kind: (bool(row.gps_read), row.latitude) for row in found}


def test_old_photos_wait_for_the_backfill_and_the_downgrade_keeps_rows(engine):
    stored = _stored_files(engine)
    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
        assert set(NEW) <= _columns(connection)
        assert _read_state(connection) == {
            "photo": (False, None),
            "scan": (True, None),
            "document": (True, None),
        }
    with engine.begin() as connection:
        _alembic(connection, command.downgrade, BEFORE)
        assert not _columns(connection) & set(NEW)
        kinds = connection.execute(sa.text("SELECT kind FROM media")).scalars().all()
        assert sorted(kinds) == sorted(stored.values())


@pytest.mark.parametrize(
    "values",
    [
        "latitude = 50.4",  # a latitude without its longitude
        "latitude = 91, longitude = 30",
        "latitude = 50, longitude = -181",
    ],
)
def test_postgresql_refuses_a_half_or_impossible_location(engine, values):
    if engine.dialect.name == "sqlite":
        pytest.skip("the CHECKs are PostgreSQL's (SQLite cannot add one in place)")
    _stored_files(engine)
    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(sa.text(f"UPDATE media SET {values} WHERE kind = 'photo'"))
