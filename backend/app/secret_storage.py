"""File-backed authenticated encryption for the secrets Familyinator stores.

Today that is each account's ntfy access token
(``notification_settings.ntfy_token``). The envelope, the keyring file and
their checks are backend-kit's (``inator_backend_kit.secret_storage``):
AES-256-GCM with a fresh nonce for every write; the prefix, key id and column
purpose are authenticated. The keyring is a private file,
``DATA_ENCRYPTION_KEYRING_FILE`` (``/app/data-secrets/keyring.json`` in
Compose), created by the migration step under its database lock
(``scripts/secret_storage.py``). This module is the one place that names the
envelope prefix: changing it makes every stored secret unreadable.
"""

from __future__ import annotations

from pathlib import Path

from inator_backend_kit.secret_columns import EncryptedText as _KitEncryptedText
from inator_backend_kit.secret_storage import (
    KEYRING_FILE_ENV,
    Keyring,
    KeyringFile,
    SecretStorageError,
    SecretStorageFormat,
    keyring_path_from_env,
)

__all__ = [
    "ENVELOPE_PREFIX",
    "KEYRING",
    "KEYRING_ENV",
    "STORAGE_FORMAT",
    "EncryptedText",
    "Keyring",
    "SecretStorageError",
    "get_keyring",
    "keyring_path",
]

KEYRING_ENV = KEYRING_FILE_ENV
ENVELOPE_PREFIX = "familyinator:enc:v1:"
STORAGE_FORMAT = SecretStorageFormat(ENVELOPE_PREFIX)


def keyring_path() -> Path:
    """``DATA_ENCRYPTION_KEYRING_FILE``, a path only; a blank value is refused."""

    return keyring_path_from_env()


# Processes pin the keyring; restart every writer after changing its active key.
# ``KEYRING.reset()`` forgets it for offline commands and isolated tests.
KEYRING = KeyringFile(keyring_path, STORAGE_FORMAT)


def get_keyring() -> Keyring:
    return KEYRING.load()


class EncryptedText(_KitEncryptedText):
    """A model column encrypted for ``purpose`` with the process keyring."""

    cache_ok = True

    def __init__(self, purpose: str) -> None:
        super().__init__(purpose, keyring=get_keyring)
