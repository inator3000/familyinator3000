"""``0023_browser_session_device`` and ``0024_user_preferences`` on SQLite and
PostgreSQL: a session signed in before them stays signed in and can then hold
its browser, address and sign-in method; an account can then keep its date and
time preferences, checked and gone with the account; the downgrade takes both
away and keeps every session signed in."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy import event, make_url

import db.models  # noqa: F401  # registers every table on Base.metadata
from db.base import Base
from tests.test_name_forms_migration import _alembic

BEFORE = "0022_upcoming_kind_switches"
AFTER = "0024_user_preferences"
DEVICE = ("user_agent", "ip_address", "auth_method", "auth_provider")


@pytest.fixture(params=["sqlite", "postgresql"])
def engine(request, tmp_path):
    if request.param == "sqlite":
        engine = sa.create_engine(f"sqlite:///{tmp_path / 'migrate.db'}")

        @event.listens_for(engine, "connect")
        def _foreign_keys(dbapi_connection, _record):
            dbapi_connection.execute("PRAGMA foreign_keys = ON")

        # The schema at 0022: every table as now but user_preferences, and the
        # sessions without the four columns.
        with engine.begin() as connection:
            Base.metadata.create_all(
                connection,
                tables=[t for t in Base.metadata.sorted_tables if t.name != "user_preferences"],
            )
            for column in DEVICE:
                connection.execute(sa.text(f"ALTER TABLE browser_sessions DROP COLUMN {column}"))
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


def _signed_in(connection) -> int:
    return connection.execute(
        sa.text("SELECT count(*) FROM browser_sessions WHERE revoked_at IS NULL")
    ).scalar_one()


def test_sessions_learn_their_device_and_accounts_keep_preferences(engine):
    user, old, new = _id(engine), _id(engine), _id(engine)
    expires = datetime.now(UTC) + timedelta(days=30)
    session = (
        "INSERT INTO browser_sessions (id, user_id, current_jti_hash, expires_at)"
        " VALUES (:id, :user, :jti, :expires)"
    )
    with engine.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO users (id, username, password_hash, locale, is_admin)"
                " VALUES (:id, 'alice', '!', 'en-US', false)"
            ),
            {"id": user},
        )
        connection.execute(
            sa.text(session), {"id": old, "user": user, "jti": "a" * 64, "expires": expires}
        )

    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)

    with engine.begin() as connection:
        before = connection.execute(
            sa.text(
                "SELECT user_agent, ip_address, auth_method, auth_provider, revoked_at"
                " FROM browser_sessions WHERE id = :id"
            ),
            {"id": old},
        ).one()
        assert tuple(before) == (None, None, None, None, None)
        connection.execute(
            sa.text(session), {"id": new, "user": user, "jti": "b" * 64, "expires": expires}
        )
        connection.execute(
            sa.text(
                "UPDATE browser_sessions SET user_agent = :agent, ip_address = :ip,"
                " auth_method = 'password' WHERE id = :id"
            ),
            {"id": new, "agent": "Mozilla/5.0 " + "x" * 500, "ip": "2001:db8::1"},
        )
        connection.execute(
            sa.text(
                "INSERT INTO user_preferences (user_id, time_zone) VALUES (:id, 'Europe/Kyiv')"
            ),
            {"id": user},
        )
        row = connection.execute(
            sa.text("SELECT date_format, clock, week_start, time_zone FROM user_preferences")
        ).one()
        assert tuple(row) == ("auto", "auto", "auto", "Europe/Kyiv")
    # A choice outside the kit's is refused.
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
        connection.execute(sa.text("UPDATE user_preferences SET clock = '36h'"))

    with engine.begin() as connection:
        _alembic(connection, command.downgrade, BEFORE)
    with engine.connect() as connection:
        assert _signed_in(connection) == 2
        columns = {c["name"] for c in sa.inspect(connection).get_columns("browser_sessions")}
        assert columns.isdisjoint(DEVICE)
        assert "user_preferences" not in sa.inspect(connection).get_table_names()

    # Upgraded again, the preferences go with their account.
    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
        connection.execute(
            sa.text("INSERT INTO user_preferences (user_id) VALUES (:id)"), {"id": user}
        )
    with engine.begin() as connection:
        connection.execute(sa.text("DELETE FROM browser_sessions"))
        connection.execute(sa.text("DELETE FROM users WHERE id = :id"), {"id": user})
    with engine.connect() as connection:
        assert (
            connection.execute(sa.text("SELECT count(*) FROM user_preferences")).scalar_one() == 0
        )
