"""``secrets-reset``, the way back when the keyring is lost: Familyinator's words
for its encrypted columns, the refusal that names the command, and what a real
run erases and leaves. The command itself is backend-kit's and tested there.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.script import ScriptDirectory
from inator_backend_kit import resolve_sync_database_url
from inator_backend_kit.ids import uuid7
from inator_backend_kit.secret_storage import (
    SecretStorageError,
    initialize_keyring_file,
    read_keyring,
)

from app import config
from app.secret_storage import KEYRING, KEYRING_ENV, STORAGE_FORMAT
from db.models import Base, NotificationSettings, User
from scripts import entrypoint, secret_storage


def test_every_encrypted_column_is_described() -> None:
    assert secret_storage.SECRETS_RESET.problems(Base.metadata) == []


@pytest.fixture
def keyring_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "data-secrets" / "keyring.json"
    monkeypatch.setenv(KEYRING_ENV, str(path))
    initialize_keyring_file(path, STORAGE_FORMAT)
    KEYRING.reset()
    yield path
    KEYRING.reset()


def test_a_lost_keyring_is_replaced_and_only_the_tokens_go(
    api_database_url: str,
    keyring_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(config, "DATABASE_URL", api_database_url)
    monkeypatch.setattr(entrypoint, "DATABASE_URL", api_database_url)
    runtime = entrypoint.create_migration_runtime(api_database_url, environ={})
    scripts = ScriptDirectory.from_config(runtime.alembic_config())
    engine = sa.create_engine(resolve_sync_database_url(api_database_url))
    user_id = uuid7()
    token = "tk_stored_token"
    try:
        with engine.begin() as connection:
            Base.metadata.create_all(connection)
            connection.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")
            connection.exec_driver_sql("CREATE TABLE alembic_version (version_num VARCHAR(64))")
            connection.execute(
                sa.text("INSERT INTO alembic_version VALUES (:head)"),
                {"head": runtime.head_revision()},
            )
            connection.execute(
                sa.insert(User).values(id=user_id, username="olena", password_hash="x")
            )
            connection.execute(
                sa.insert(NotificationSettings).values(
                    user_id=user_id, ntfy_url="https://ntfy.example.com/family", ntfy_token=token
                )
            )
        keyring_file.unlink()

        with engine.begin() as connection, pytest.raises(SecretStorageError) as refused:
            secret_storage.ensure_database_keyring(connection, scripts)
        assert secret_storage.SECRETS_RESET.command in str(refused.value)

        phrase = secret_storage.SECRETS_RESET.phrase
        assert secret_storage.main(["secrets-reset", "--confirm", phrase]) == 0

        shown = capsys.readouterr().out
        assert "Access tokens for ntfy (notification_settings.ntfy_token): 1 value" in shown
        assert token not in shown
        with engine.begin() as connection:
            row = connection.execute(
                sa.select(NotificationSettings.ntfy_url, NotificationSettings.ntfy_token)
            ).one()
            assert tuple(row) == ("https://ntfy.example.com/family", None)
            assert connection.scalar(sa.select(User.username)) == "olena"
            # The app starts with the new keyring.
            assert secret_storage.ensure_database_keyring(connection, scripts) is False
        read_keyring(keyring_file, STORAGE_FORMAT)
    finally:
        engine.dispose()
