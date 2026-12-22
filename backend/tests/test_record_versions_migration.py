"""``0034_record_versions`` on SQLite and PostgreSQL: people, families, places and
photos from before it count as edited when they were last updated, by nobody known; it can be taken back."""

from __future__ import annotations

from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy import make_url

import db.models  # noqa: F401  # registers every table on Base.metadata
from db.base import Base
from tests.test_name_forms_migration import _alembic

BEFORE = "0033_media_waiting"
AFTER = "0034_record_versions"
ADDED = {
    "people": ("edited_at", "edited_by_id"),
    "families": ("edited_at", "edited_by_id"),
    "places": ("edited_at", "edited_by_id"),
    "media": ("edited_at", "edited_by_id"),
    "patronymic_rules": ("updated_by_id",),
    "surname_rules": ("updated_by_id",),
}

EDITED = ("people", "families", "places", "media")
# What a photo cannot be without.
PHOTO = {
    "kind": "photo",
    "title": "t",
    "file_name": "a.jpg",
    "content_type": "image/jpeg",
    "size_bytes": 1,
}


@pytest.fixture(params=["sqlite", "postgresql"])
def engine(request, tmp_path):
    if request.param == "sqlite":
        engine = sa.create_engine(f"sqlite:///{tmp_path / 'migrate.db'}")
        # The schema before: every table as now, without the columns.
        with engine.begin() as connection:
            metadata = sa.MetaData()
            for table in Base.metadata.sorted_tables:
                table.to_metadata(metadata)
            for name, columns in ADDED.items():
                table = metadata.tables[name]
                for column in columns:
                    for key in list(table.columns[column].foreign_keys):
                        table.constraints.discard(key.constraint)
                    table._columns.remove(table.columns[column])
            metadata.create_all(connection)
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


def _columns(connection, table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(connection).get_columns(table)}


def test_records_from_before_count_as_edited_when_last_updated(engine):
    sqlite = engine.dialect.name == "sqlite"
    workspace, *rows = (uuid4().hex if sqlite else uuid4() for _ in range(5))
    with engine.begin() as connection:
        connection.execute(
            sa.text("INSERT INTO workspaces (id, name, kind) VALUES (:id, 'w', 'shared')"),
            {"id": workspace},
        )
        for table, row in zip(EDITED, rows, strict=True):
            more = PHOTO | {"sha256": "0" * 64} if table == "media" else {}
            connection.execute(
                sa.text(
                    f"INSERT INTO {table} ({', '.join(['id', 'workspace_id', *more])}, updated_at)"
                    f" VALUES (:id, :w{''.join(f', :{key}' for key in more)}, '2026-03-04 05:06:07')"
                ),
                {"id": row, "w": workspace, **more},
            )
    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
        for table in EDITED:
            same, by = connection.execute(
                sa.text(f"SELECT edited_at = updated_at, edited_by_id FROM {table}")
            ).one()
            assert (bool(same), by) == (True, None)
    with engine.begin() as connection:
        _alembic(connection, command.downgrade, BEFORE)
        for table, columns in ADDED.items():
            assert not set(columns) & _columns(connection, table)
        assert connection.scalar(sa.text("SELECT count(*) FROM people")) == 1
