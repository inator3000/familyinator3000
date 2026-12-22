"""``0020_single_line_values`` on SQLite and PostgreSQL (#90): a
one-line value saved before backend-kit 1.1.0 that still holds Enter, Tab or a control
character is made one line the way the GEDCOM import does it, so saving its form no longer
answers 422; clean values and multi-line fields stay as they were, a second run changes
nothing, and the log names columns and counts, never a value."""

from __future__ import annotations

import logging

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy import event, make_url
from sqlalchemy.orm import Session

from app.domain.names import search_key
from db.base import Base
from db.models import (
    Citation,
    Event,
    Media,
    Person,
    PersonName,
    Place,
    PlaceName,
    Repository,
    Source,
    Workspace,
)
from tests.test_name_forms_migration import _alembic

BEFORE = "0019_media_location"
AFTER = "0020_single_line_values"
# What today's models map and this schema did not have yet (0030, 0033, 0034).
TODAYS_COLUMNS = (
    ("person_names", "call_name", "VARCHAR(200)"),
    ("people", "edited_at", "TIMESTAMP WITH TIME ZONE"),
    ("people", "edited_by_id", "UUID"),
    ("media", "waiting_name", "VARCHAR(255)"),
    ("places", "edited_at", "TIMESTAMP WITH TIME ZONE"),
    ("places", "edited_by_id", "UUID"),
    ("media", "edited_at", "TIMESTAMP WITH TIME ZONE"),
    ("media", "edited_by_id", "UUID"),
)


def _add_todays_columns(connection) -> None:
    for table, column, kind in TODAYS_COLUMNS:
        connection.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")


def _upgrade(engine) -> None:
    """Upgrade to AFTER on the schema it knew; today's models read the result after it."""

    with engine.begin() as connection:
        postgresql = connection.dialect.name == "postgresql"
        if postgresql:
            for table, column, _kind in TODAYS_COLUMNS:
                connection.exec_driver_sql(f"ALTER TABLE {table} DROP COLUMN {column}")
        _alembic(connection, command.upgrade, AFTER)
        if postgresql:
            _add_todays_columns(connection)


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
            # Today's models write and read the archive.
            _add_todays_columns(connection)
    try:
        yield engine
    finally:
        engine.dispose()


def _archive(engine) -> dict[str, object]:
    """One fictional archive with dirty one-line values, clean ones and multi-line notes."""

    with Session(engine) as session:
        workspace = Workspace(name="Архів", kind="shared")
        session.add(workspace)
        session.flush()
        ws = workspace.id
        person = Person(workspace_id=ws)
        session.add(person)
        session.flush()
        dirty = PersonName(
            workspace_id=ws, person_id=person.id, position=0,
            given="Іван\nПетро", surname="Коваль\t", patronymic="Степанович",
            nickname="\x01", prefix="о.", note="Перший рядок\nДругий рядок",
            search_key="old key",
        )  # fmt: skip
        clean = PersonName(
            workspace_id=ws, person_id=person.id, position=1,
            given=" Іван", surname="Коваленко", search_key="kept as written",
        )  # fmt: skip
        place = Place(workspace_id=ws)
        session.add_all([dirty, clean, place])
        session.flush()
        place_name = PlaceName(
            workspace_id=ws, place_id=place.id, position=0, name="Полтава\r\n", lang="uk\n"
        )
        repository = Repository(
            workspace_id=ws,
            name="Державний архів\nПолтавської області",
            short_name="ДАПО\x7f",
            url="https://archive.example/\n",
        )
        session.add_all([place_name, repository])
        session.flush()
        source = Source(
            workspace_id=ws, number=1, title="Метрична книга\nПреображенської церкви",
            author="Консисторія\x0b", call_number="ф. 1011,\tоп. 1", place_text="Великі Сорочинці",
            url="https://example.org/a\nb", note="Нотатка\nз рядками", repository_id=repository.id,
        )  # fmt: skip
        event_row = Event(
            workspace_id=ws, type="custom", custom_type="Хрещення ", place_text="Полтава\x1b",
            description="Опис\nу два рядки",
        )  # fmt: skip
        media = Media(
            workspace_id=ws, kind="photo", title="\x07", file_name="a.jpg",
            content_type="image/jpeg", size_bytes=1, sha256="0" * 64,
        )  # fmt: skip
        # A custom event's type is required by a CHECK; blank stays "".
        blank_type = Event(workspace_id=ws, type="custom", custom_type="\x01\r\n")
        session.add_all([source, event_row, blank_type, media])
        session.flush()
        citation = Citation(
            workspace_id=ws, source_id=source.id, event_id=event_row.id, page="арк. 45\x0c"
        )
        session.add(citation)
        session.commit()
        return {
            "dirty": dirty.id, "clean": clean.id, "place_name": place_name.id,
            "repository": repository.id, "source": source.id, "event": event_row.id,
            "blank_type": blank_type.id,
            "media": media.id, "citation": citation.id,
        }  # fmt: skip


def _state(engine, ids) -> dict[str, tuple]:
    with Session(engine) as session:
        dirty = session.get(PersonName, ids["dirty"])
        clean = session.get(PersonName, ids["clean"])
        place_name = session.get(PlaceName, ids["place_name"])
        repository = session.get(Repository, ids["repository"])
        source = session.get(Source, ids["source"])
        event_row = session.get(Event, ids["event"])
        blank_type = session.get(Event, ids["blank_type"])
        media = session.get(Media, ids["media"])
        citation = session.get(Citation, ids["citation"])
        name_fields = ("given", "patronymic", "surname", "prefix", "nickname", "note", "search_key")
        return {
            "dirty": tuple(getattr(dirty, f) for f in name_fields),
            "clean": tuple(getattr(clean, f) for f in name_fields),
            "place_name": (place_name.name, place_name.lang),
            "repository": (repository.name, repository.short_name, repository.url),
            "source": (source.title, source.author, source.call_number, source.place_text, source.url, source.note),
            "event": (event_row.custom_type, event_row.place_text, event_row.description),
            "blank_type": (blank_type.type, blank_type.custom_type),
            "media": (media.title,),
            "citation": (citation.page,),
        }  # fmt: skip


def test_old_values_become_one_line_and_nothing_else_changes(engine, caplog, monkeypatch):
    ids = _archive(engine)
    before = _state(engine, ids)

    # alembic.ini's logging would replace the handler that catches the log here.
    monkeypatch.setattr("logging.config.fileConfig", lambda *_args, **_kwargs: None)
    caplog.set_level(logging.INFO, logger="alembic.runtime.migration")
    _upgrade(engine)
    after = _state(engine, ids)

    parts = ("Іван Петро", "Степанович", "Коваль")
    assert after["dirty"] == (
        "Іван Петро", "Степанович", "Коваль", "о.", None, "Перший рядок\nДругий рядок",
        search_key((parts[0], parts[1], parts[2], None)),
    )  # fmt: skip
    assert after["clean"] == before["clean"]  # not written: its key stays as it was
    assert after["place_name"] == ("Полтава", "uk")
    assert after["repository"] == (
        "Державний архів Полтавської області", "ДАПО", "https://archive.example/",
    )  # fmt: skip
    assert after["source"] == (
        "Метрична книга Преображенської церкви", "Консисторія", "ф. 1011, оп. 1",
        "Великі Сорочинці", "https://example.org/a b", "Нотатка\nз рядками",
    )  # fmt: skip
    assert after["event"] == ("Хрещення", "Полтава", "Опис\nу два рядки")
    assert after["blank_type"] == ("custom", "")  # required: left empty, never NULL
    assert after["media"] == ("",)  # required: left empty for the member to name
    assert after["citation"] == ("арк. 45",)

    logged = [r.getMessage() for r in caplog.records if r.name == "alembic.runtime.migration"]
    assert "person_names.given: 1 value(s) made one line" in logged
    assert "sources.title: 1 value(s) made one line" in logged
    assert not any("Іван" in line or "Полтава" in line for line in logged)

    # The downgrade changes nothing; a second upgrade finds nothing to do.
    caplog.clear()
    with engine.begin() as connection:
        _alembic(connection, command.downgrade, BEFORE)
    assert _state(engine, ids) == after
    _upgrade(engine)
    assert _state(engine, ids) == after
    assert not [r for r in caplog.records if "made one line" in r.getMessage()]


def test_an_archive_without_old_values_is_left_alone(engine):
    with Session(engine) as session:
        workspace = Workspace(name="Чистий", kind="shared")
        session.add(workspace)
        session.flush()
        person = Person(workspace_id=workspace.id)
        session.add(person)
        session.flush()
        session.add(
            PersonName(
                workspace_id=workspace.id, person_id=person.id, position=0,
                given="Олена", surname="Шевчук", search_key="written by hand",
            )
        )  # fmt: skip
        session.commit()
        name_id = session.scalars(sa.select(PersonName.id)).one()
    _upgrade(engine)
    with Session(engine) as session:
        name = session.get(PersonName, name_id)
        assert (name.given, name.surname, name.search_key) == ("Олена", "Шевчук", "written by hand")
