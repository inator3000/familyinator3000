"""``0016_name_form_fomych`` on SQLite and PostgreSQL (Misaka 19176, B-P3-3): an archive
whose rules still give the seeded Фомович gets Фома → Фомич / Фомівна; one with its own
Фома rule or its own ``а`` ending keeps what it chose; the downgrade takes back only what
the migration wrote. A new archive gets the rule from the defaults."""

from __future__ import annotations

from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy import event, make_url

import db.models  # noqa: F401  # registers every table on Base.metadata
from db.base import Base
from tests.family_support import member
from tests.test_name_forms_migration import _alembic, _rules

BEFORE = "0015_duplicate_dismissals"
AFTER = "0016_name_form_fomych"
FOMYCH = ("exact", "Фома", "Фомич", "Фомівна")


@pytest.fixture(params=["sqlite", "postgresql"])
def engine(request, tmp_path):
    if request.param == "sqlite":
        engine = sa.create_engine(f"sqlite:///{tmp_path / 'migrate.db'}")

        @event.listens_for(engine, "connect")
        def _foreign_keys(dbapi_connection, _record):
            dbapi_connection.execute("PRAGMA foreign_keys = ON")

        with engine.begin() as connection:
            Base.metadata.create_all(connection)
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


def _rule(connection, sqlite: bool, workspace, kind: str, name: str, son: str, daughter: str):
    connection.execute(
        sa.text(
            "INSERT INTO patronymic_rules (id, workspace_id, kind, name, name_key, son, daughter)"
            " VALUES (:id, :ws, :kind, :name, :key, :son, :daughter)"
        ),
        {
            "id": uuid4().hex if sqlite else uuid4(),
            "ws": workspace.hex if sqlite else workspace,
            "kind": kind,
            "name": name,
            "key": name.casefold(),
            "son": son,
            "daughter": daughter,
        },
    )


def test_the_seeded_archives_get_fomych_and_the_rest_keep_their_choice(engine):
    sqlite = engine.dialect.name == "sqlite"
    made = [uuid4() for _ in range(5)]
    with engine.begin() as connection:
        for workspace in made:
            connection.execute(
                sa.text("INSERT INTO workspaces (id, name, kind) VALUES (:id, 'w', 'shared')"),
                {"id": workspace.hex if sqlite else workspace},
            )
        # As 0013 seeded them (the rules that decide Фома), then each member's own edits.
        _rule(connection, sqlite, made[0], "ending", "а", "ович", "івна")
        _rule(connection, sqlite, made[1], "ending", "а", "ович", "івна")
        _rule(connection, sqlite, made[1], "exact", "Фома", "Фомович", "Фомівна")
        _rule(connection, sqlite, made[2], "ending", "а", "ович", "овна")
        # A member who made the very rule before 0016 (Rei r1 on #87): theirs to keep.
        _rule(connection, sqlite, made[3], "ending", "а", "ович", "івна")
        _rule(connection, sqlite, made[3], "exact", "Фома", "Фомич", "Фомівна")
        _rule(connection, sqlite, made[4], "ending", "а", "ович", "івна")
    seeded, own_foma, own_ending, own_fomych, untouched = (w.hex for w in made)
    with engine.connect() as connection:
        before = _rules(connection)

    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
    with engine.connect() as connection:
        after = _rules(connection)
    assert after[seeded][0] == before[seeded][0] | {FOMYCH}
    assert after[own_foma] == before[own_foma]
    assert after[own_ending] == before[own_ending]
    assert after[own_fomych] == before[own_fomych]
    assert after[untouched][0] == before[untouched][0] | {FOMYCH}

    # A member then changes the written rule back (Rei r2 on #87): theirs to keep.
    edited = made[0].hex if sqlite else made[0]
    with engine.begin() as connection:
        connection.execute(
            sa.text(
                "UPDATE patronymic_rules SET son = 'Фомович' WHERE workspace_id = :ws"
                " AND kind = 'exact' AND name_key = 'фома'"
            ),
            {"ws": edited},
        )
    with engine.begin() as connection:
        _alembic(connection, command.downgrade, BEFORE)
    with engine.connect() as connection:
        rules = _rules(connection)
    assert rules[seeded][0] == before[seeded][0] | {("exact", "Фома", "Фомович", "Фомівна")}
    assert {key: value for key, value in rules.items() if key != seeded} == {
        key: value for key, value in before.items() if key != seeded
    }


@pytest.mark.asyncio
async def test_a_new_archive_names_fomas_son_fomych(api_database):
    alice = await member(api_database, "alice")
    for name, son, daughter in (("Фома", "Фомич", "Фомівна"), ("Хома", "Хомич", "Хомівна")):
        found = (await alice.ok("GET", "/api/name-forms/try", name=name))["patronymic"]
        assert (found["son"], found["daughter"]) == (son, daughter)
