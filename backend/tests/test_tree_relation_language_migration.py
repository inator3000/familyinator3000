"""``0012_tree_relation_language`` on an archive with saved tree views, on SQLite and
PostgreSQL: every saved view keeps its fields and reads ``en``; the downgrade gives
the 0011 table back with the rows in it. On PostgreSQL the language stays known."""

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
BEFORE = "0011_step_links_derived"
# This migration itself: a later one must not change what is measured here.
AFTER = "0012_tree_relation_language"
COLUMN = "relation_language"
KEPT = ("mode", "avatar_size", "card_style", "minimap")


def _alembic(connection, action, revision: str) -> None:
    config = Config(str(ALEMBIC_INI))
    config.attributes["connection"] = connection
    action(config, revision)


def _columns(connection) -> set[str]:
    return {column["name"] for column in sa.inspect(connection).get_columns("tree_settings")}


def _sqlite_at_0011(engine) -> None:
    """Today's tables with ``tree_settings`` as 0011 left it, stamped."""

    tree_settings = Base.metadata.tables["tree_settings"]
    ddl = str(CreateTable(tree_settings).compile(dialect=engine.dialect))
    kept = [line for line in ddl.splitlines() if COLUMN not in line]
    ddl = re.sub(r",(\s*\))\s*$", r"\1", "\n".join(kept).rstrip())
    with engine.begin() as connection:
        Base.metadata.create_all(
            connection, tables=[t for t in Base.metadata.sorted_tables if t is not tree_settings]
        )
        connection.exec_driver_sql(ddl)
        assert COLUMN not in _columns(connection)
        _alembic(connection, command.stamp, BEFORE)


@pytest.fixture(params=["sqlite", "postgresql"])
def engine(request, tmp_path):
    if request.param == "sqlite":
        engine = sa.create_engine(f"sqlite:///{tmp_path / 'migrate.db'}")

        # The suite's SQLite connections enforce foreign keys; so does this one.
        @event.listens_for(engine, "connect")
        def _foreign_keys(dbapi_connection, _record):
            dbapi_connection.execute("PRAGMA foreign_keys = ON")

        _sqlite_at_0011(engine)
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
    saved = {uuid4(): ("all", "large", "top", False), uuid4(): ("blood", "small", "side", True)}
    sqlite = engine.dialect.name == "sqlite"
    with engine.begin() as connection:
        connection.execute(
            sa.text("INSERT INTO workspaces (id, name, kind) VALUES (:id, 'w', 'shared')"),
            {"id": workspace.hex if sqlite else workspace},
        )
        for user, (mode, avatar, style, minimap) in saved.items():
            ids = {"ws": workspace, "user": user}
            if sqlite:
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
                    "INSERT INTO tree_settings (workspace_id, user_id, mode, avatar_size,"
                    " card_style, minimap) VALUES (:ws, :user, :mode, :avatar, :style, :minimap)"
                ),
                {**ids, "mode": mode, "avatar": avatar, "style": style, "minimap": minimap},
            )
    return {(user.hex if sqlite else user): view for user, view in saved.items()}


def _rows(connection, *columns: str) -> dict:
    listed = ", ".join(("user_id", *KEPT, *columns))
    rows = connection.execute(sa.text(f"SELECT {listed} FROM tree_settings")).all()
    return {row[0]: (row[1], row[2], row[3], bool(row[4]), *row[5:]) for row in rows}


def test_saved_views_read_english_and_the_downgrade_keeps_them(engine):
    saved = _saved_views(engine)
    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
    with engine.begin() as connection:
        assert _rows(connection, COLUMN) == {user: (*view, "en") for user, view in saved.items()}
        connection.execute(
            sa.text(f"UPDATE tree_settings SET {COLUMN} = 'uk' WHERE user_id = :u"),
            {"u": next(iter(saved))},
        )

    with engine.begin() as connection:
        _alembic(connection, command.downgrade, BEFORE)
    with engine.begin() as connection:
        assert COLUMN not in _columns(connection)
        assert _rows(connection) == saved

    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
    with engine.connect() as connection:
        assert _rows(connection, COLUMN) == {user: (*view, "en") for user, view in saved.items()}


def test_postgresql_keeps_the_language_known(engine):
    if engine.dialect.name != "postgresql":
        pytest.skip("the value CHECK is PostgreSQL's (SQLite cannot add one in place)")
    saved = _saved_views(engine)
    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
    user = next(iter(saved))
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
        connection.execute(
            sa.text(f"UPDATE tree_settings SET {COLUMN} = 'ru' WHERE user_id = :u"), {"u": user}
        )
    with engine.begin() as connection:
        connection.execute(
            sa.text(f"UPDATE tree_settings SET {COLUMN} = 'uk' WHERE user_id = :u"), {"u": user}
        )
