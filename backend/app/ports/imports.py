"""Uploaded GEDCOM files and the import limits as the application sees them."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class ImportLimits:
    """The largest upload, the largest GEDCOM text in it, how many ZIP
    entries it may hold, and how many lines and records its GEDCOM may have."""

    max_bytes: int
    max_gedcom_bytes: int
    max_entries: int
    max_lines: int
    max_records: int


class ArchiveWriter(Protocol):
    """One upload being received: chunks go to a temporary file, ``commit``
    puts it under its real name, ``abort`` removes what was written."""

    def write(self, chunk: bytes) -> None: ...

    def commit(self) -> None: ...

    def abort(self) -> None: ...


class ImportArchives(Protocol):
    """Where uploaded files wait for their import, by server-generated ids only."""

    def check_room(self, incoming_bytes: int) -> None:
        """Raise the kit's ``InsufficientStorageError`` unless ``incoming_bytes``
        more still leave the file store's reserve free."""

    def writer(self, workspace_id: UUID, import_id: UUID) -> ArchiveWriter: ...

    def path(self, workspace_id: UUID, import_id: UUID) -> Path: ...

    def remove(self, workspace_id: UUID, import_id: UUID) -> None:
        """Remove the upload; a missing one is already gone."""

    def sweep(self, keep: set[tuple[UUID, UUID]], older_than_seconds: float) -> int:
        """Remove uploads of no import in ``keep`` (workspace, import) and
        left-over received parts older than ``older_than_seconds``."""


__all__ = ["ArchiveWriter", "ImportArchives", "ImportLimits"]
