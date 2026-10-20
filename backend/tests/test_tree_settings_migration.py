"""``0008_tree_family_sides`` on an archive with saved tree views: every member's saved
view keeps its mode and orientation and gets the family-side colours on. PostgreSQL only
(production's database; the SQLite tests build the schema from the models)."""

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


def test_saved_tree_views_keep_their_fields_and_get_family_sides(postgres_database):
    url = make_url(postgres_database).set(drivername="postgresql+psycopg2")
    engine = sa.create_engine(url)
    try:
        with engine.begin() as connection:
            _migrate(connection, "0007_tree_settings")
        workspace = uuid4()
        saved = {uuid4(): ("all", False), uuid4(): ("direct", True)}
        with engine.begin() as connection:
            connection.execute(
                sa.text("INSERT INTO workspaces (id, name, kind) VALUES (:id, 'w', 'shared')"),
                {"id": workspace},
            )
            for user, (mode, newer_on_top) in saved.items():
                connection.execute(
                    sa.text(
                        "INSERT INTO users (id, username, password_hash, locale, is_admin,"
                        " created_at) VALUES (:id, :name, 'x', 'en-US', false, now())"
                    ),
                    {"id": user, "name": f"u-{user.hex[:8]}"},
                )
                connection.execute(
                    sa.text(
                        "INSERT INTO workspace_memberships (workspace_id, user_id, role)"
                        " VALUES (:ws, :user, 'viewer')"
                    ),
                    {"ws": workspace, "user": user},
                )
                connection.execute(
                    sa.text(
                        "INSERT INTO tree_settings (workspace_id, user_id, mode, newer_on_top)"
                        " VALUES (:ws, :user, :mode, :newer)"
                    ),
                    {"ws": workspace, "user": user, "mode": mode, "newer": newer_on_top},
                )
        with engine.begin() as connection:
            _migrate(connection, "head")
        with engine.connect() as connection:
            rows = connection.execute(
                sa.text("SELECT user_id, mode, newer_on_top, family_sides FROM tree_settings")
            ).all()
        assert {row[0]: tuple(row[1:]) for row in rows} == {
            user: (mode, newer_on_top, True) for user, (mode, newer_on_top) in saved.items()
        }
    finally:
        engine.dispose()
