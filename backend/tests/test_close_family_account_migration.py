"""``0031_close_family_account`` on SQLite and PostgreSQL: Remind ahead moves from each archive
(``close_family_settings``) to the account (``close_family_preferences``). An account keeps the
largest it chose in any archive, so none of its reminders comes later; one that chose none
stays Off; the downgrade gives each of its archives that value again."""

from __future__ import annotations

from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy import event, make_url

import db.models  # noqa: F401  # registers every table on Base.metadata
from db.base import Base
from tests.test_name_forms_migration import _alembic, _tables

BEFORE = "0030_western_names"
AFTER = "0031_close_family_account"
ACCOUNT = "close_family_preferences"
ARCHIVE = "close_family_settings"

# The per-archive table as 0028 made it (the head's models no longer have it).
ARCHIVE_DDL = f"""
CREATE TABLE {ARCHIVE} (
    workspace_id CHAR(32) NOT NULL REFERENCES workspaces (id) ON DELETE CASCADE,
    user_id CHAR(32) NOT NULL,
    remind_ahead INTEGER DEFAULT '0' NOT NULL,
    CONSTRAINT ck_close_family_settings_remind_ahead CHECK (remind_ahead IN (0, 1, 3, 7)),
    PRIMARY KEY (workspace_id, user_id),
    CONSTRAINT fk_close_family_settings_workspace_membership FOREIGN KEY (workspace_id, user_id)
        REFERENCES workspace_memberships (workspace_id, user_id) ON DELETE CASCADE
)
"""


@pytest.fixture(params=["sqlite", "postgresql"])
def engine(request, tmp_path):
    if request.param == "sqlite":
        engine = sa.create_engine(f"sqlite:///{tmp_path / 'migrate.db'}")

        @event.listens_for(engine, "connect")
        def _foreign_keys(dbapi_connection, _record):
            dbapi_connection.execute("PRAGMA foreign_keys = ON")

        with engine.begin() as connection:
            Base.metadata.create_all(
                connection, tables=[t for t in Base.metadata.sorted_tables if t.name != ACCOUNT]
            )
            connection.exec_driver_sql(ARCHIVE_DDL)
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


def _account(connection, engine, username: str, archives: list) -> object:
    """An account that is a member of each archive in ``archives``."""

    user = _id(engine)
    connection.execute(
        sa.text(
            "INSERT INTO users (id, username, password_hash, locale, is_admin)"
            " VALUES (:id, :username, '!', 'en-US', false)"
        ),
        {"id": user, "username": username},
    )
    for workspace in archives:
        connection.execute(
            sa.text(
                "INSERT INTO workspace_memberships (workspace_id, user_id, role)"
                " VALUES (:workspace, :user, 'viewer')"
            ),
            {"workspace": workspace, "user": user},
        )
    return user


def _archive(connection, engine) -> object:
    workspace = _id(engine)
    connection.execute(
        sa.text("INSERT INTO workspaces (id, name, kind) VALUES (:id, 'w', 'shared')"),
        {"id": workspace},
    )
    return workspace


def _ahead(connection, workspace, user, days: int) -> None:
    connection.execute(
        sa.text(
            f"INSERT INTO {ARCHIVE} (workspace_id, user_id, remind_ahead)"
            " VALUES (:workspace, :user, :days)"
        ),
        {"workspace": workspace, "user": user, "days": days},
    )


def _key(engine, value) -> str:
    return value if engine.dialect.name == "sqlite" else value.hex


def test_each_account_keeps_its_earliest_reminder_and_the_downgrade_fans_it_out(engine):
    with engine.begin() as connection:
        first, second, third = (_archive(connection, engine) for _ in range(3))
        olena = _account(connection, engine, "olena", [first, second])
        petro = _account(connection, engine, "petro", [first, second, third])
        hanna = _account(connection, engine, "hanna", [first])
        _ahead(connection, first, olena, 0)
        _ahead(connection, second, olena, 1)
        _ahead(connection, first, petro, 3)
        _ahead(connection, third, petro, 7)
        # hanna never chose: no row anywhere.

    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
    with engine.connect() as connection:
        assert ARCHIVE not in _tables(connection)
        rows = connection.execute(sa.text(f"SELECT user_id, remind_ahead FROM {ACCOUNT}"))
        accounts = {_key(engine, user): days for user, days in rows}
    assert accounts == {_key(engine, olena): 1, _key(engine, petro): 7}
    assert _key(engine, hanna) not in accounts

    # One value per account, only the four Remind ahead choices.
    for user, days in ((hanna, 2), (olena, 3)):
        with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
            connection.execute(
                sa.text(f"INSERT INTO {ACCOUNT} (user_id, remind_ahead) VALUES (:u, :d)"),
                {"u": user, "d": days},
            )
    # The row goes with its account.
    with engine.begin() as connection:
        connection.execute(
            sa.text("DELETE FROM workspace_memberships WHERE user_id = :u"), {"u": olena}
        )
        connection.execute(sa.text("DELETE FROM users WHERE id = :u"), {"u": olena})
    with engine.connect() as connection:
        assert connection.execute(sa.text(f"SELECT count(*) FROM {ACCOUNT}")).scalar_one() == 1

    with engine.begin() as connection:
        _alembic(connection, command.downgrade, BEFORE)
    with engine.connect() as connection:
        assert ACCOUNT not in _tables(connection)
        rows = connection.execute(
            sa.text(f"SELECT workspace_id, user_id, remind_ahead FROM {ARCHIVE}")
        )
        archives = {(_key(engine, ws), _key(engine, user)): days for ws, user, days in rows}
    assert archives == {
        (_key(engine, first), _key(engine, petro)): 7,
        (_key(engine, second), _key(engine, petro)): 7,
        (_key(engine, third), _key(engine, petro)): 7,
    }
