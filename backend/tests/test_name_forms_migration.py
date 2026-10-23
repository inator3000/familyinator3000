"""``0013_name_forms`` on SQLite and PostgreSQL: every archive that exists gets the default
rules, the set a new archive started with (``default_rules.json`` without what later
migrations add: ``0016`` Фома → Фомич); the rules are
unique per archive and name; the downgrade drops them and an upgrade brings them back.
The migration chain has one head."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import event, make_url

import db.models  # noqa: F401  # registers every table on Base.metadata
from db.base import Base

ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_INI = ROOT / "alembic.ini"
BEFORE = "0012_tree_relation_language"
AFTER = "0013_name_forms"
TABLES = ("patronymic_rules", "surname_rules")
DEFAULTS = json.loads(
    (ROOT / "app/application/name_forms/default_rules.json").read_text(encoding="utf-8")
)


def _alembic(connection, action, revision: str) -> None:
    config = Config(str(ALEMBIC_INI))
    config.attributes["connection"] = connection
    action(config, revision)


def _tables(connection) -> set[str]:
    return set(sa.inspect(connection).get_table_names())


@pytest.fixture(params=["sqlite", "postgresql"])
def engine(request, tmp_path):
    if request.param == "sqlite":
        engine = sa.create_engine(f"sqlite:///{tmp_path / 'migrate.db'}")

        @event.listens_for(engine, "connect")
        def _foreign_keys(dbapi_connection, _record):
            dbapi_connection.execute("PRAGMA foreign_keys = ON")

        with engine.begin() as connection:
            Base.metadata.create_all(
                connection,
                tables=[t for t in Base.metadata.sorted_tables if t.name not in TABLES],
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


def _workspaces(engine, count: int) -> list[str]:
    sqlite = engine.dialect.name == "sqlite"
    made = [uuid4() for _ in range(count)]
    with engine.begin() as connection:
        for workspace in made:
            connection.execute(
                sa.text("INSERT INTO workspaces (id, name, kind) VALUES (:id, 'w', 'shared')"),
                {"id": workspace.hex if sqlite else workspace},
            )
    return [workspace.hex if sqlite else str(workspace) for workspace in made]


def _rules(connection) -> dict[str, tuple[set, set]]:
    found: dict[str, tuple[set, set]] = {}
    for row in connection.execute(
        sa.text("SELECT workspace_id, kind, name, son, daughter FROM patronymic_rules")
    ):
        found.setdefault(str(row[0]).replace("-", ""), (set(), set()))[0].add(tuple(row[1:]))
    for row in connection.execute(
        sa.text("SELECT workspace_id, masculine, feminine FROM surname_rules")
    ):
        found.setdefault(str(row[0]).replace("-", ""), (set(), set()))[1].add(tuple(row[1:]))
    return found


LATER = {("exact", "Фома", "Фомич", "Фомівна")}  # 0016_name_form_fomych
EXPECTED = (
    {(r["kind"], r["name"], r["son"], r["daughter"]) for r in DEFAULTS["patronymics"]} - LATER,
    {(r["masculine"], r["feminine"]) for r in DEFAULTS["surnames"]},
)


def test_every_archive_gets_the_default_rules_and_the_downgrade_drops_them(engine):
    workspaces = [w.replace("-", "") for w in _workspaces(engine, 2)]
    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
    with engine.connect() as connection:
        assert _rules(connection) == {workspace: EXPECTED for workspace in workspaces}

    # One rule per archive, kind and name.
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO patronymic_rules (id, workspace_id, kind, name, name_key, son,"
                " daughter) SELECT :id, workspace_id, kind, name, name_key, son, daughter"
                " FROM patronymic_rules WHERE name = 'Микола' LIMIT 1"
            ),
            {"id": uuid4().hex if engine.dialect.name == "sqlite" else uuid4()},
        )

    with engine.begin() as connection:
        _alembic(connection, command.downgrade, BEFORE)
    with engine.begin() as connection:
        assert not set(TABLES) & _tables(connection)
        _alembic(connection, command.upgrade, AFTER)
    with engine.connect() as connection:
        assert _rules(connection) == {workspace: EXPECTED for workspace in workspaces}


def test_an_archive_with_no_workspaces_upgrades_empty(engine):
    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
    with engine.connect() as connection:
        assert set(TABLES) <= _tables(connection)
        assert _rules(connection) == {}


def test_the_migrations_have_one_head():
    script = ScriptDirectory.from_config(Config(str(ALEMBIC_INI)))
    assert script.get_heads() == [script.get_current_head()]
    assert len(script.get_heads()) == 1
