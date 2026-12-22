"""``0032_merged_places`` on SQLite and PostgreSQL: an archive from before it keeps its
merged people, a merged place can then be recorded, and the downgrade drops only those."""

from __future__ import annotations

from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy import make_url

import db.models  # noqa: F401  # registers every table on Base.metadata
from db.base import Base
from tests.test_name_forms_migration import _alembic

BEFORE = "0031_close_family_account"
AFTER = "0032_merged_places"
TABLE = "merged_records"


@pytest.fixture(params=["sqlite", "postgresql"])
def engine(request, tmp_path):
    if request.param == "sqlite":
        engine = sa.create_engine(f"sqlite:///{tmp_path / 'migrate.db'}")
        # The schema at 0031: every table as now, and this one with its old CHECK.
        with engine.begin() as connection:
            Base.metadata.create_all(
                connection, tables=[t for t in Base.metadata.sorted_tables if t.name != TABLE]
            )
            connection.execute(
                sa.text(
                    f"""
                    CREATE TABLE {TABLE} (
                        workspace_id CHAR(32) NOT NULL,
                        kind VARCHAR(8) NOT NULL,
                        from_id CHAR(32) NOT NULL,
                        to_id CHAR(32) NOT NULL,
                        imports JSON DEFAULT '[]' NOT NULL,
                        created_at DATETIME DEFAULT (CURRENT_TIMESTAMP) NOT NULL,
                        CONSTRAINT pk_merged_records PRIMARY KEY (workspace_id, kind, from_id),
                        CONSTRAINT ck_merged_records_kind CHECK (kind IN ('person', 'family')),
                        FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE
                    )
                    """
                )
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


def _merged(connection, workspace, kind: str) -> None:
    sqlite = connection.dialect.name == "sqlite"
    old, new = (uuid4().hex if sqlite else uuid4() for _ in range(2))
    connection.execute(
        sa.text(
            f"INSERT INTO {TABLE} (workspace_id, kind, from_id, to_id) VALUES (:w, :k, :a, :b)"
        ),
        {"w": workspace, "k": kind, "a": old, "b": new},
    )


def _kinds(connection) -> list[str]:
    return sorted(connection.execute(sa.text(f"SELECT kind FROM {TABLE}")).scalars())


def test_a_merged_place_can_be_recorded_and_merged_people_stay(engine):
    workspace = uuid4().hex if engine.dialect.name == "sqlite" else uuid4()
    with engine.begin() as connection:
        connection.execute(
            sa.text("INSERT INTO workspaces (id, name, kind) VALUES (:id, 'w', 'shared')"),
            {"id": workspace},
        )
        _merged(connection, workspace, "person")
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
        _merged(connection, workspace, "place")

    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
        _merged(connection, workspace, "place")
        assert _kinds(connection) == ["person", "place"]
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
        _merged(connection, workspace, "event")

    with engine.begin() as connection:
        _alembic(connection, command.downgrade, BEFORE)
        assert _kinds(connection) == ["person"]
