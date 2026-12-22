"""``0033_media_waiting`` on SQLite and PostgreSQL: the photos of an archive from before it
stay as they are and wait for nothing; the downgrade keeps a photo that waits."""

from __future__ import annotations

from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy import make_url

import db.models  # noqa: F401  # registers every table on Base.metadata
from db.base import Base
from tests.test_name_forms_migration import _alembic

BEFORE, AFTER = "0032_merged_places", "0033_media_waiting"


@pytest.fixture(params=["sqlite", "postgresql"])
def engine(request, tmp_path):
    if request.param == "sqlite":
        engine = sa.create_engine(f"sqlite:///{tmp_path / 'migrate.db'}")
    else:
        url = make_url(request.getfixturevalue("postgres_database"))
        engine = sa.create_engine(url.set(drivername="postgresql+psycopg2"))
    try:
        yield engine
    finally:
        engine.dispose()


def test_photos_stay_and_wait_for_nothing(engine):
    media, workspaces = (Base.metadata.tables[name] for name in ("media", "workspaces"))
    workspace, photo = uuid4(), uuid4()
    with engine.begin() as connection:
        Base.metadata.create_all(connection)
        _alembic(connection, command.stamp, AFTER)
        connection.execute(
            workspaces.insert().values(id=workspace, name="Kravets", kind="shared", slug="kravets")
            if "slug" in workspaces.c
            else workspaces.insert().values(id=workspace, name="Kravets", kind="shared")
        )
        connection.execute(
            media.insert().values(
                id=photo,
                workspace_id=workspace,
                kind="photo",
                title="Olena",
                file_name="photo.jpg",
                content_type="image/jpeg",
                size_bytes=1,
                sha256="0" * 64,
                waiting_name="photo.jpg",
            )
        )

        _alembic(connection, command.downgrade, BEFORE)

        columns = {column["name"] for column in sa.inspect(connection).get_columns("media")}
        assert "waiting_name" not in columns
        assert connection.scalar(sa.text("SELECT title FROM media")) == "Olena"

        _alembic(connection, command.upgrade, AFTER)

        assert connection.execute(sa.select(media.c.title, media.c.waiting_name)).all() == [
            ("Olena", None)
        ]
