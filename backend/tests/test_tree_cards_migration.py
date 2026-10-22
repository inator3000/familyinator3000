"""``0010_tree_cards`` on an archive with saved tree views, on SQLite and PostgreSQL:
every saved view keeps its fields and reads the card defaults (the patronymic line,
small side portraits, the minimap and generation labels on); the downgrade gives the
0009 table back with the rows in it. On PostgreSQL the sizes and styles stay known."""

from __future__ import annotations

import json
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
BEFORE = "0009_tree_generations"
# This migration itself: a later one must not change what is measured here.
AFTER = "0010_tree_cards"
CARDS = ("card_fields", "avatar_size", "card_style", "minimap", "generation_labels")
DEFAULTS = (["patronymic"], "small", "side", True, True)
KEPT = ("mode", "newer_on_top", "family_sides", "ancestors", "descendants")
LATER = ("relation_language",)  # 0012


def _alembic(connection, action, revision: str) -> None:
    config = Config(str(ALEMBIC_INI))
    config.attributes["connection"] = connection
    action(config, revision)


def _columns(connection) -> set[str]:
    return {column["name"] for column in sa.inspect(connection).get_columns("tree_settings")}


def _sqlite_at_0009(engine) -> None:
    """The SQLite schema as of 0009 (the earlier migrations alter constraints, which
    SQLite cannot): today's tables with ``tree_settings`` as 0009 left it, stamped."""

    tree_settings = Base.metadata.tables["tree_settings"]
    ddl = str(CreateTable(tree_settings).compile(dialect=engine.dialect))
    kept = [
        line for line in ddl.splitlines() if not any(column in line for column in CARDS + LATER)
    ]
    ddl = re.sub(r",(\s*\))\s*$", r"\1", "\n".join(kept).rstrip())
    with engine.begin() as connection:
        Base.metadata.create_all(
            connection, tables=[t for t in Base.metadata.sorted_tables if t is not tree_settings]
        )
        connection.exec_driver_sql(ddl)
        assert not set(CARDS) & _columns(connection)
        _alembic(connection, command.stamp, BEFORE)


@pytest.fixture(params=["sqlite", "postgresql"])
def engine(request, tmp_path):
    if request.param == "sqlite":
        engine = sa.create_engine(f"sqlite:///{tmp_path / 'migrate.db'}")

        # The suite's SQLite connections enforce foreign keys; so does this one.
        @event.listens_for(engine, "connect")
        def _foreign_keys(dbapi_connection, _record):
            dbapi_connection.execute("PRAGMA foreign_keys = ON")

        _sqlite_at_0009(engine)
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
    saved = {uuid4(): ("all", False, False, 3, None), uuid4(): ("blood", True, True, None, 0)}
    sqlite = engine.dialect.name == "sqlite"
    with engine.begin() as connection:
        connection.execute(
            sa.text("INSERT INTO workspaces (id, name, kind) VALUES (:id, 'w', 'shared')"),
            {"id": workspace.hex if sqlite else workspace},
        )
        for user, (mode, newer_on_top, sides, up, down) in saved.items():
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
                    "INSERT INTO tree_settings (workspace_id, user_id, mode, newer_on_top,"
                    " family_sides, ancestors, descendants)"
                    " VALUES (:ws, :user, :mode, :newer, :sides, :up, :down)"
                ),
                {
                    **ids,
                    "mode": mode,
                    "newer": newer_on_top,
                    "sides": sides,
                    "up": up,
                    "down": down,
                },
            )
    return {(user.hex if sqlite else user): view for user, view in saved.items()}


def _value(value):
    if isinstance(value, str) and value.startswith("["):
        return json.loads(value)  # SQLite hands JSON back as text
    return value


def _rows(connection, *columns: str) -> dict:
    listed = ", ".join(("user_id", *KEPT, *columns))
    rows = connection.execute(sa.text(f"SELECT {listed} FROM tree_settings")).all()
    return {
        row[0]: (row[1], bool(row[2]), bool(row[3]), row[4], row[5])
        + tuple(
            bool(value) if column in ("minimap", "generation_labels") else _value(value)
            for column, value in zip(columns, row[6:], strict=True)
        )
        for row in rows
    }


def test_saved_views_read_the_card_defaults_and_the_downgrade_keeps_them(engine):
    saved = _saved_views(engine)
    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
    with engine.begin() as connection:
        assert set(CARDS) <= _columns(connection)
        assert _rows(connection, *CARDS) == {
            user: (*view, *DEFAULTS) for user, view in saved.items()
        }
        first = next(iter(saved))
        connection.execute(
            sa.text(
                "UPDATE tree_settings SET card_fields = :fields, avatar_size = 'large',"
                " card_style = 'top', minimap = false WHERE user_id = :u"
            ),
            {"fields": json.dumps(["age", "city"]), "u": first},
        )

    with engine.begin() as connection:
        _alembic(connection, command.downgrade, BEFORE)
    with engine.begin() as connection:
        assert not set(CARDS) & _columns(connection)
        assert _rows(connection) == saved

    # And up again: the cards start over at the defaults.
    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
    with engine.connect() as connection:
        assert _rows(connection, *CARDS) == {
            user: (*view, *DEFAULTS) for user, view in saved.items()
        }


def test_postgresql_keeps_sizes_and_styles_known(engine):
    if engine.dialect.name != "postgresql":
        pytest.skip("the value CHECKs are PostgreSQL's (SQLite cannot add one in place)")
    saved = _saved_views(engine)
    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
    user = next(iter(saved))
    for column, wrong, right in (("avatar_size", "huge", "medium"), ("card_style", "left", "top")):
        with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
            connection.execute(
                sa.text(f"UPDATE tree_settings SET {column} = :v WHERE user_id = :u"),
                {"v": wrong, "u": user},
            )
        with engine.begin() as connection:
            connection.execute(
                sa.text(f"UPDATE tree_settings SET {column} = :v WHERE user_id = :u"),
                {"v": right, "u": user},
            )
