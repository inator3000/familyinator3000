"""``0004_places`` on an archive with data: every distinct place text of a
workspace becomes one place, the rows that wrote it link to it, nothing is
lost. PostgreSQL only (production's database; the SQLite tests build the
schema from the models)."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy import make_url

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"


def _migrate(connection, revision: str) -> None:
    config = Config(str(ALEMBIC_INI))
    config.attributes["connection"] = connection
    command.upgrade(config, revision)


def test_place_texts_become_places_and_rows_link_to_them(postgres_database):
    url = make_url(postgres_database).set(drivername="postgresql+psycopg2")
    engine = sa.create_engine(url)
    try:
        with engine.begin() as connection:
            _migrate(connection, "0003_sources")
        mine, theirs = uuid4(), uuid4()
        rows = {
            # (workspace, table, place_text)
            uuid4(): (mine, "events", "Poltava"),
            uuid4(): (mine, "events", " Poltava "),
            uuid4(): (mine, "events", "Lubny"),
            uuid4(): (mine, "events", ""),
            uuid4(): (mine, "events", None),
            uuid4(): (mine, "sources", "Poltava"),
            uuid4(): (mine, "sources", "Kyiv"),
            uuid4(): (theirs, "events", "Poltava"),
        }
        with engine.begin() as connection:
            for workspace in (mine, theirs):
                connection.execute(
                    sa.text(
                        "INSERT INTO workspaces (id, name, kind) VALUES (:id, :name, 'shared')"
                    ),
                    {"id": workspace, "name": f"w-{workspace.hex[:6]}"},
                )
            number = 0
            for row_id, (workspace, table, text) in rows.items():
                if table == "events":
                    connection.execute(
                        sa.text(
                            "INSERT INTO events (id, workspace_id, type, place_text) "
                            "VALUES (:id, :ws, 'residence', :text)"
                        ),
                        {"id": row_id, "ws": workspace, "text": text},
                    )
                else:
                    number += 1
                    connection.execute(
                        sa.text(
                            "INSERT INTO sources (id, workspace_id, number, title, place_text) "
                            "VALUES (:id, :ws, :n, 'A source', :text)"
                        ),
                        {"id": row_id, "ws": workspace, "n": number, "text": text},
                    )
        with engine.begin() as connection:
            _migrate(connection, "head")
        with engine.connect() as connection:
            places = connection.execute(
                sa.text(
                    "SELECT p.workspace_id, p.type, n.name, n.position, n.date_qualifier "
                    "FROM places p JOIN place_names n ON n.place_id = p.id"
                )
            ).all()
            linked = {
                row_id: (text, place_id)
                for table in ("events", "sources")
                for row_id, text, place_id in connection.execute(
                    sa.text(f"SELECT id, place_text, place_id FROM {table}")
                )
            }
            names = dict(
                connection.execute(sa.text("SELECT place_id, name FROM place_names")).all()
            )
            owners = dict(connection.execute(sa.text("SELECT id, workspace_id FROM places")).all())
    finally:
        engine.dispose()

    assert sorted((str(ws), name) for ws, _t, name, _p, _q in places) == sorted(
        [
            (str(mine), "Kyiv"),
            (str(mine), "Lubny"),
            (str(mine), "Poltava"),
            (str(theirs), "Poltava"),
        ]
    )
    assert {(t, p, q) for _ws, t, _n, p, q in places} == {("settlement", 0, None)}
    assert set(linked) == set(rows)
    for row_id, (workspace, _table, text) in rows.items():
        stored_text, place_id = linked[row_id]
        assert stored_text == text  # the record's wording is kept
        if text and text.strip():
            assert names[place_id] == text.strip()
            assert owners[place_id] == workspace
        else:
            assert place_id is None
    # The events and the source that wrote "Poltava" share one place.
    poltava = {
        linked[r][1]
        for r, (ws, _t, text) in rows.items()
        if ws == mine and text and text.strip() == "Poltava"
    }
    assert len(poltava) == 1
