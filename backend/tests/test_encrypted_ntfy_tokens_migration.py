"""``0029_encrypted_ntfy_tokens`` and the keyring a deploy needs from then on,
on SQLite and PostgreSQL, from what an install at ``0028_notifications`` holds.

Familyinator offered no ntfy before 0029, so no account should hold a token;
one stored anyway is encrypted in place, readable as the same token, and the
downgrade gives it back in clear. A second run encrypts nothing twice.

The deploy's steps create the keyring for a database before 0029, once; from
0029 on the database needs that keyring: a lost or unreadable one stops the
migration steps and the start instead of being replaced.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from inator_backend_kit.secret_storage import read_keyring
from sqlalchemy import event, make_url

import db.models  # noqa: F401  # registers every table on Base.metadata
from app.secret_storage import ENVELOPE_PREFIX, STORAGE_FORMAT, get_keyring
from db.base import Base
from tests.test_name_forms_migration import _alembic

BEFORE = "0028_notifications"
AFTER = "0029_encrypted_ntfy_tokens"
PURPOSE = "notification_settings.ntfy_token"
BACKEND = Path(__file__).resolve().parents[1]
# The API's start; one that got past every check would serve, on a port of its own.
START = ("--host", "127.0.0.1", "--port", "0")


def _database(request, tmp_path):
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
    return engine


@pytest.fixture(params=["sqlite", "postgresql"])
def engine(request, tmp_path):
    """A database at ``BEFORE``. Its schema is the head's: 0029 changes no column."""

    engine = _database(request, tmp_path)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture(params=["postgresql"])
def migrated_engine(request, tmp_path):
    """``engine`` where the entrypoint migrates to the head: the head schema
    check compares a migrated database, which SQLite's is not here."""

    engine = _database(request, tmp_path)
    try:
        yield engine
    finally:
        engine.dispose()


def _id(engine):
    return uuid4().hex if engine.dialect.name == "sqlite" else uuid4()


def _settings(connection, engine, username: str, token: str | None):
    user = _id(engine)
    connection.execute(
        sa.text(
            "INSERT INTO users (id, username, password_hash, locale, is_admin)"
            " VALUES (:id, :username, '!', 'en-US', false)"
        ),
        {"id": user, "username": username},
    )
    connection.execute(
        sa.text(
            "INSERT INTO notification_settings (user_id, ntfy_url, ntfy_token, updated_at)"
            " VALUES (:id, 'https://ntfy.sh/family', :token, CURRENT_TIMESTAMP)"
        ),
        {"id": user, "token": token},
    )
    return user


def _tokens(connection) -> dict:
    rows = connection.execute(sa.text("SELECT user_id, ntfy_token FROM notification_settings"))
    return {str(user): token for user, token in rows}


def test_a_token_stored_in_clear_is_encrypted_in_place_and_the_downgrade_decrypts_it(engine):
    with engine.begin() as connection:
        with_token = str(_settings(connection, engine, "alice", "tk_alice_0123456789"))
        without_token = str(_settings(connection, engine, "bob", None))
        # Text that only looks like an envelope is still a token in clear.
        tricky = str(_settings(connection, engine, "carol", f"{ENVELOPE_PREFIX}not-really"))
        plaintext = _tokens(connection)

    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
        stored = _tokens(connection)

    keyring = get_keyring()
    assert stored[without_token] is None
    for user in (with_token, tricky):
        assert stored[user].startswith(ENVELOPE_PREFIX)
        assert stored[user] != plaintext[user]
        assert keyring.decrypt(stored[user], PURPOSE) == plaintext[user]

    # A stamp reset after the conversion committed runs it again over
    # envelopes, which it must not encrypt a second time.
    with engine.begin() as connection:
        _alembic(connection, command.stamp, BEFORE)
        _alembic(connection, command.upgrade, AFTER)
        assert _tokens(connection) == stored

    with engine.begin() as connection:
        _alembic(connection, command.downgrade, BEFORE)
        assert _tokens(connection) == plaintext


def _entrypoint(engine, keyring: Path | None, *flags: str) -> subprocess.CompletedProcess:
    url = engine.url.set(
        drivername="sqlite+aiosqlite" if engine.dialect.name == "sqlite" else "postgresql+asyncpg"
    )
    environment = {
        **os.environ,
        "DATABASE_URL": url.render_as_string(hide_password=False),
        "AUTO_MIGRATE": "0",
        "MIGRATION_CONNECT_ATTEMPTS": "1",
        # As Compose names it: the push key is not what these tests are about.
        "WEB_PUSH_VAPID_KEY_FILE": str(Path(tempfile.mkdtemp()) / "web-push-vapid.key"),
    }
    environment.pop("DATA_ENCRYPTION_KEYRING_FILE")
    if keyring is not None:
        environment["DATA_ENCRYPTION_KEYRING_FILE"] = str(keyring)
    try:
        return subprocess.run(
            [sys.executable, "-m", "scripts.entrypoint", *flags],
            cwd=BACKEND,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
    except subprocess.TimeoutExpired:
        pytest.fail(f"scripts.entrypoint {' '.join(flags)} started instead of refusing")


def _secrets_dir(tmp_path: Path, name: str) -> Path:
    directory = tmp_path / name
    directory.mkdir(mode=0o700)
    return directory


def test_a_deploy_creates_the_keyring_once_and_then_needs_it(migrated_engine, tmp_path):
    engine = migrated_engine
    with engine.begin() as connection:
        user = str(_settings(connection, engine, "alice", "tk_alice"))
    keyring = _secrets_dir(tmp_path, "data-secrets") / "keyring.json"

    # The deploy's order: read-only preflight, then the migration.
    preflight = _entrypoint(engine, keyring, "--migration-preflight")
    assert preflight.returncode == 0, preflight.stderr[-2000:]
    assert keyring.is_file()
    assert "Created the encryption keyring" in preflight.stdout
    created = keyring.read_bytes()
    migrated = _entrypoint(engine, keyring, "--migrate-only")
    assert migrated.returncode == 0, migrated.stderr[-2000:]
    assert keyring.read_bytes() == created
    assert "Created the encryption keyring" not in migrated.stdout

    with engine.begin() as connection:
        stored = _tokens(connection)[user]
    assert read_keyring(keyring, STORAGE_FORMAT).decrypt(stored, PURPOSE) == "tk_alice"

    # Lost keyring: every step refuses instead of making a new key.
    lost = _secrets_dir(tmp_path, "elsewhere") / "keyring.json"
    for flags in (("--migration-preflight",), ("--migrate-only",)):
        refused = _entrypoint(engine, lost, *flags)
        assert refused.returncode != 0, flags
        assert "restore the original keyring" in refused.stderr, flags
        assert not lost.exists()
        assert "tk_alice" not in refused.stderr + refused.stdout
    refused = _entrypoint(engine, lost, *START)
    assert refused.returncode != 0
    assert not lost.exists()


def test_an_unreadable_keyring_stops_the_steps_and_is_left_as_it_is(engine, tmp_path):
    keyring = _secrets_dir(tmp_path, "data-secrets") / "keyring.json"
    keyring.write_text("not a keyring")
    keyring.chmod(0o600)

    for flags in (("--migration-preflight",), ("--migrate-only",), START):
        refused = _entrypoint(engine, keyring, *flags)
        assert refused.returncode != 0, flags
        assert keyring.read_text() == "not a keyring"


def test_a_start_without_the_keyring_setting_refuses(engine, tmp_path):
    refused = _entrypoint(engine, None, *START)

    assert refused.returncode != 0
    assert "Encryption keyring is missing" in refused.stderr
