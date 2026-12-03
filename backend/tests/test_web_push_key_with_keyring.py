"""The keyring that ntfy brings sits on the ``data-secrets`` volume beside the
installation's Web Push key, and leaves that key alone: a start with both
settings, as Compose names them, signs with the key file the browsers
subscribed against, unchanged, and makes no other key file.

A new key would make every subscribed device subscribe again.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from inator_backend_kit.push import ensure_vapid_key_file, vapid_config_for_installation
from inator_backend_kit.secret_storage import initialize_keyring_file

from app.secret_storage import KEYRING, STORAGE_FORMAT
from scripts import entrypoint

KEY_ENV = "WEB_PUSH_VAPID_KEY_FILE"
KEYRING_ENV = "DATA_ENCRYPTION_KEYRING_FILE"


@pytest.fixture
def data_secrets(tmp_path, monkeypatch) -> Path:
    """The volume as the release before left it: the Web Push key only."""

    directory = tmp_path / "data-secrets"
    directory.mkdir(mode=0o700)
    for name in (KEY_ENV, KEYRING_ENV, "WEB_PUSH_VAPID_PRIVATE_KEY"):
        monkeypatch.delenv(name, raising=False)
    ensure_vapid_key_file({KEY_ENV: str(directory / "web-push-vapid.key")})
    KEYRING.reset()
    yield directory
    KEYRING.reset()


@pytest.mark.parametrize(
    "settings",
    [
        # Compose's: both named.
        {KEY_ENV: "web-push-vapid.key", KEYRING_ENV: "keyring.json"},
        # The keyring only: the key is still found beside it.
        {KEYRING_ENV: "keyring.json"},
    ],
    ids=["compose", "keyring-only"],
)
def test_a_start_with_the_keyring_signs_with_the_existing_push_key(
    data_secrets: Path, monkeypatch, settings: dict[str, str]
) -> None:
    key = data_secrets / "web-push-vapid.key"
    before = key.read_bytes()
    signing_key = vapid_config_for_installation({KEY_ENV: str(key)}).private_key
    for name, file in settings.items():
        monkeypatch.setenv(name, str(data_secrets / file))
    initialize_keyring_file(data_secrets / "keyring.json", STORAGE_FORMAT)
    monkeypatch.setattr(entrypoint, "_serve_api", lambda host, port: None)

    entrypoint.start_application("127.0.0.1", 0)

    assert key.read_bytes() == before
    keyring_files = {"keyring.json", "keyring.json.lock"}
    assert {p.name for p in data_secrets.iterdir()} - keyring_files == {"web-push-vapid.key"}
    assert vapid_config_for_installation().private_key == signing_key
