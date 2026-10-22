"""``0009_tree_generations`` on an archive with saved tree views, on SQLite and
PostgreSQL: every saved view keeps its fields and reads all generations; the downgrade
gives the 0008 table back with the rows in it. On PostgreSQL the limits stay 0 to 8."""

from __future__ import annotations

import re
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy import event, make_url
from sqlalchemy.schema import CreateTable

import db.models  # noqa: F401  # registers every table on Base.metadata
from db.base import Base

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"
BEFORE = "0008_tree_family_sides"
# This migration itself: a later one must not change what is measured here.
AFTER = "0009_tree_generations"
LIMITS = ("ancestors", "descendants")
# Columns later migrations add: the 0008 schema has none of them either.
LATER = (
    "card_fields",
    "avatar_size",
    "card_style",
    "minimap",
    "generation_labels",
    "relation_language",
)


def _alembic(connection, action, revision: str) -> None:
    config = Config(str(ALEMBIC_INI))
    config.attributes["connection"] = connection
    action(config, revision)


def _columns(connection) -> set[str]:
    return {column["name"] for column in sa.inspect(connection).get_columns("tree_settings")}


def _sqlite_at_0008(engine) -> None:
    """The SQLite schema as of 0008 (the earlier migrations alter constraints, which
    SQLite cannot): today's tables with ``tree_settings`` as 0008 left it, stamped."""

    tree_settings = Base.metadata.tables["tree_settings"]
    ddl = str(CreateTable(tree_settings).compile(dialect=engine.dialect))
    kept = [
        line for line in ddl.splitlines() if not any(column in line for column in LIMITS + LATER)
    ]
    ddl = re.sub(r",(\s*\))\s*$", r"\1", "\n".join(kept).rstrip())
    with engine.begin() as connection:
        Base.metadata.create_all(
            connection, tables=[t for t in Base.metadata.sorted_tables if t is not tree_settings]
        )
        connection.exec_driver_sql(ddl)
        assert not set(LIMITS) & _columns(connection)
        _alembic(connection, command.stamp, BEFORE)


@pytest.fixture(params=["sqlite", "postgresql"])
def engine(request, tmp_path):
    if request.param == "sqlite":
        engine = sa.create_engine(f"sqlite:///{tmp_path / 'migrate.db'}")

        # The suite's SQLite connections enforce foreign keys; so does this one.
        @event.listens_for(engine, "connect")
        def _foreign_keys(dbapi_connection, _record):
            dbapi_connection.execute("PRAGMA foreign_keys = ON")

        _sqlite_at_0008(engine)
    else:
        url = make_url(request.getfixturevalue("postgres_database"))
        engine = sa.create_engine(url.set(drivername="postgresql+psycopg2"))
        with engine.begin() as connection:
            _alembic(connection, command.upgrade, BEFORE)
    try:
        yield engine
    finally:
        engine.dispose()


def _saved_views(engine) -> dict:
    workspace = uuid4()
    saved = {uuid4(): ("all", False, False), uuid4(): ("blood", True, True)}
    with engine.begin() as connection:
        connection.execute(
            sa.text("INSERT INTO workspaces (id, name, kind) VALUES (:id, 'w', 'shared')"),
            {"id": workspace.hex if engine.dialect.name == "sqlite" else workspace},
        )
        for user, (mode, newer_on_top, sides) in saved.items():
            ids = {"ws": workspace, "user": user}
            if engine.dialect.name == "sqlite":
                ids = {key: value.hex for key, value in ids.items()}
            connection.execute(
                sa.text(
                    "INSERT INTO users (id, username, password_hash, locale, is_admin,"
                    " created_at) VALUES (:user, :name, 'x', 'en-US', false, CURRENT_TIMESTAMP)"
                ),
                {**ids, "name": f"u-{user.hex[:8]}"},
            )
            connection.execute(
                sa.text(
                    "INSERT INTO workspace_memberships (workspace_id, user_id, role)"
                    " VALUES (:ws, :user, 'viewer')"
                ),
                ids,
            )
            connection.execute(
                sa.text(
                    "INSERT INTO tree_settings (workspace_id, user_id, mode, newer_on_top,"
                    " family_sides) VALUES (:ws, :user, :mode, :newer, :sides)"
                ),
                {**ids, "mode": mode, "newer": newer_on_top, "sides": sides},
            )
    return {
        (user.hex if engine.dialect.name == "sqlite" else user): view
        for user, view in saved.items()
    }


def _rows(connection, *columns: str) -> dict:
    listed = ", ".join(("user_id", "mode", "newer_on_top", "family_sides", *columns))
    rows = connection.execute(sa.text(f"SELECT {listed} FROM tree_settings")).all()
    return {row[0]: (row[1], bool(row[2]), bool(row[3]), *row[4:]) for row in rows}


def test_saved_views_read_all_generations_and_the_downgrade_keeps_them(engine):
    saved = _saved_views(engine)
    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
    with engine.begin() as connection:
        assert set(LIMITS) <= _columns(connection)
        assert _rows(connection, *LIMITS) == {
            user: (*view, None, None) for user, view in saved.items()
        }
        first = next(iter(saved))
        connection.execute(
            sa.text("UPDATE tree_settings SET ancestors = 8, descendants = 0 WHERE user_id = :u"),
            {"u": first},
        )

    with engine.begin() as connection:
        _alembic(connection, command.downgrade, BEFORE)
    with engine.begin() as connection:
        assert not set(LIMITS) & _columns(connection)
        assert _rows(connection) == saved

    # And up again: the limits start over at all generations.
    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
    with engine.connect() as connection:
        assert _rows(connection, *LIMITS) == {
            user: (*view, None, None) for user, view in saved.items()
        }


def test_postgresql_keeps_the_limits_between_0_and_8(engine):
    if engine.dialect.name != "postgresql":
        pytest.skip("the range CHECK is PostgreSQL's (SQLite cannot add one in place)")
    saved = _saved_views(engine)
    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
    user = next(iter(saved))
    for column in LIMITS:
        for value in (-1, 9):
            with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
                connection.execute(
                    sa.text(f"UPDATE tree_settings SET {column} = :v WHERE user_id = :u"),
                    {"v": value, "u": user},
                )
        with engine.begin() as connection:
            connection.execute(
                sa.text(f"UPDATE tree_settings SET {column} = 8 WHERE user_id = :u"), {"u": user}
            )
