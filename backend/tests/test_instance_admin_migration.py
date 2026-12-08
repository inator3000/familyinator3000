"""``0026_instance_admin`` on SQLite and PostgreSQL, from what an install at
``0025_workspace_management`` holds.

An install with accounts and no admin: its oldest account becomes the admin,
every account may still create invites (``invites.creators = "all"``), an
invite handed out before the upgrade is kept only as its hash and hint and
still redeems as typed, and no account, workspace or membership is lost. An
install that already has an admin keeps its roles. An empty install keeps the
kit's defaults (no setting, no admin). The downgrade keeps every account and
the hashed invites; upgrading again keeps those hashes as they are.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from inator_backend_kit import hash_invite_code
from sqlalchemy import event, make_url

import db.models  # noqa: F401  # registers every table on Base.metadata
from db.base import Base
from tests.test_name_forms_migration import _alembic

BEFORE = "0025_workspace_management"
AFTER = "0026_instance_admin"
NEW_TABLES = ("kit_settings", "user_avatars", "oidc_identities")
NEW_COLUMNS = {
    "users": ("disabled_at", "password_reset_hash", "password_reset_expires_at"),
    "invite_codes": ("code_hint",),
}
OLD_CODE = "WI-AB12-CD34-EF56"


def _schema_at_0025() -> sa.MetaData:
    """Today's tables as they were at 0025: without the three new tables and
    without the new columns (and the constraints on them)."""

    metadata = sa.MetaData()
    for table in Base.metadata.sorted_tables:
        if table.name in NEW_TABLES:
            continue
        copy = table.to_metadata(metadata)
        for name in NEW_COLUMNS.get(table.name, ()):
            column = copy.c[name]
            for constraint in list(copy.constraints):
                if name in getattr(constraint, "columns", {}):
                    copy.constraints.discard(constraint)
            copy._columns.remove(column)
    return metadata


@pytest.fixture(params=["sqlite", "postgresql"])
def engine(request, tmp_path):
    if request.param == "sqlite":
        engine = sa.create_engine(f"sqlite:///{tmp_path / 'migrate.db'}")

        # The suite's SQLite connections enforce foreign keys; so does this
        # one: a rebuilt ``users`` would cascade into the archive.
        @event.listens_for(engine, "connect")
        def _foreign_keys(dbapi_connection, _record):
            dbapi_connection.execute("PRAGMA foreign_keys = ON")

        with engine.begin() as connection:
            _schema_at_0025().create_all(connection)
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


def _id(engine):
    return uuid4().hex if engine.dialect.name == "sqlite" else uuid4()


def _account(connection, engine, username: str, created_at: datetime, *, admin: bool = False):
    """An account with its personal workspace, as 0025 has them."""

    user, workspace = _id(engine), _id(engine)
    connection.execute(
        sa.text(
            "INSERT INTO users (id, username, password_hash, locale, is_admin, created_at)"
            " VALUES (:id, :username, '!', 'en-US', :admin, :created_at)"
        ),
        {"id": user, "username": username, "admin": admin, "created_at": created_at},
    )
    connection.execute(
        sa.text(
            "INSERT INTO workspaces (id, name, kind, personal_owner_user_id)"
            " VALUES (:id, 'Personal', 'personal', :user)"
        ),
        {"id": workspace, "user": user},
    )
    connection.execute(
        sa.text(
            "INSERT INTO workspace_memberships (workspace_id, user_id, role)"
            " VALUES (:workspace, :user, 'owner')"
        ),
        {"workspace": workspace, "user": user},
    )
    return user


def _rows(connection, sql: str) -> list[tuple]:
    return [tuple(row) for row in connection.execute(sa.text(sql))]


def _admins(connection) -> list[str]:
    return [name for (name,) in _rows(connection, "SELECT username FROM users WHERE is_admin")]


def _creators(connection):
    return _rows(connection, "SELECT key, value FROM kit_settings")


def test_an_install_without_an_admin_gets_its_oldest_account_as_admin_and_keeps_inviting(engine):
    start = datetime(2025, 1, 1, tzinfo=UTC)
    with engine.begin() as connection:
        _account(connection, engine, "newer", start + timedelta(days=30))
        _account(connection, engine, "jordan", start)
        _account(connection, engine, "newest", start + timedelta(days=60))
        connection.execute(
            sa.text("INSERT INTO invite_codes (id, code) VALUES (:id, :code)"),
            {"id": _id(engine), "code": OLD_CODE},
        )

    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)

    with engine.connect() as connection:
        assert _admins(connection) == ["jordan"]
        # JSON "all": SQLite answers the stored text, PostgreSQL the value.
        assert _creators(connection) in (
            [("invites.creators", "all")],
            [("invites.creators", '"all"')],
        )
        ((code, hint),) = _rows(connection, "SELECT code, code_hint FROM invite_codes")
        assert code == hash_invite_code(OLD_CODE, "FAMILY") and code != OLD_CODE
        assert hint == OLD_CODE[-4:]
        # Every account, workspace and membership is still there.
        assert _rows(connection, "SELECT count(*) FROM users") == [(3,)]
        assert _rows(connection, "SELECT count(*) FROM workspaces") == [(3,)]
        assert _rows(connection, "SELECT count(*) FROM workspace_memberships") == [(3,)]
        assert _rows(
            connection,
            "SELECT count(*) FROM users WHERE disabled_at IS NOT NULL"
            " OR password_reset_hash IS NOT NULL",
        ) == [(0,)]


def test_an_install_with_an_admin_keeps_its_roles(engine):
    start = datetime(2025, 1, 1, tzinfo=UTC)
    with engine.begin() as connection:
        _account(connection, engine, "first", start)
        _account(connection, engine, "the-admin", start + timedelta(days=1), admin=True)

    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)

    with engine.connect() as connection:
        assert _admins(connection) == ["the-admin"]
        assert len(_creators(connection)) == 1


def test_an_empty_install_keeps_the_kits_defaults(engine):
    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)

    with engine.connect() as connection:
        assert _creators(connection) == []
        assert _admins(connection) == []
        tables = set(sa.inspect(connection).get_table_names())
        assert set(NEW_TABLES) <= tables


def test_the_downgrade_keeps_the_accounts_and_an_upgrade_again_keeps_the_hashes(engine):
    with engine.begin() as connection:
        _account(connection, engine, "jordan", datetime(2025, 1, 1, tzinfo=UTC))
        connection.execute(
            sa.text("INSERT INTO invite_codes (id, code) VALUES (:id, :code)"),
            {"id": _id(engine), "code": OLD_CODE},
        )
        _alembic(connection, command.upgrade, AFTER)
        _alembic(connection, command.downgrade, BEFORE)

    with engine.connect() as connection:
        tables = set(sa.inspect(connection).get_table_names())
        assert not set(NEW_TABLES) & tables
        columns = {c["name"] for c in sa.inspect(connection).get_columns("users")}
        assert not set(NEW_COLUMNS["users"]) & columns
        assert _rows(connection, "SELECT username, is_admin FROM users") in (
            [("jordan", True)],
            [("jordan", 1)],
        )
        assert _rows(connection, "SELECT count(*) FROM workspace_memberships") == [(1,)]

    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
    with engine.connect() as connection:
        ((code, hint),) = _rows(connection, "SELECT code, code_hint FROM invite_codes")
        assert (code, hint) == (hash_invite_code(OLD_CODE, "FAMILY"), "----")
