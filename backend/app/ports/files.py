"""The file store and the file limits as the application sees them."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from inator_backend_kit.file_storage import StoredObject


class Variant(StrEnum):
    """The stored objects of one file id: the bytes as uploaded, an image's
    list thumbnail and its viewer preview; a portrait's rendered square."""

    ORIGINAL = "orig"
    THUMBNAIL = "thumb"
    PREVIEW = "preview"
    PORTRAIT = "portrait"


@dataclass(frozen=True, slots=True)
class FileLimits:
    """Per-file size, files per upload and media per workspace, built once
    from the deployment settings."""

    max_bytes: int
    media_max: int
    upload_files_max: int


class FileStore(Protocol):
    """Where media files live, addressed only by server-generated ids."""

    def check_free_space(self) -> None:
        """Raise the kit's ``InsufficientStorageError`` below the disk reserve."""

    def write(self, workspace_id: UUID, file_id: UUID, contents: Mapping[Variant, bytes]) -> None:
        """Store each variant atomically; on failure none of them stays behind."""

    def read(self, workspace_id: UUID, file_id: UUID, variant: Variant) -> bytes | None: ...

    def open(self, workspace_id: UUID, file_id: UUID, variant: Variant) -> StoredObject | None:
        """The variant opened for streaming (the caller closes it), or ``None``."""

    def remove(self, workspace_id: UUID, file_id: UUID) -> None:
        """Remove every variant; a missing one is already gone."""


__all__ = ["FileLimits", "FileStore", "Variant"]
