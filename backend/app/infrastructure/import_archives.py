"""Uploaded GEDCOM files on disk, next to the media files.

An upload lives at ``<file store>/.imports/<workspace id>/<import id>.upload``:
both ids come from the server, the client's file name is display metadata
only. It is received into a ``.part`` name and renamed once complete, so an
interrupted upload never leaves a file under a real name. It shares the file
store's filesystem and so its free-space reserve: an upload is refused up
front when its declared length would eat into the reserve, and checked again
while it streams.
"""

from __future__ import annotations

import contextlib
import logging
import os
import secrets
import shutil
import time
from functools import lru_cache
from pathlib import Path
from uuid import UUID

from inator_backend_kit import DiskSpaceGuard
from inator_backend_kit.disk_space import INSUFFICIENT_STORAGE, INSUFFICIENT_STORAGE_MESSAGE
from inator_backend_kit.errors import InsufficientStorageError

from app import config
from app.infrastructure.file_store import get_file_store

LOGGER = logging.getLogger(__name__)

_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
# How much may arrive between two free-space checks while an upload streams.
_CHECK_EVERY_BYTES = 32 * 1024 * 1024


class _DiskArchiveWriter:
    def __init__(self, path: Path, guard: DiskSpaceGuard) -> None:
        self._path = path
        self._guard = guard
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._temporary = path.parent / f".{path.name}.{secrets.token_hex(8)}.part"
        fd = os.open(self._temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW, 0o600)
        self._handle = os.fdopen(fd, "wb")
        self._unchecked = 0

    def write(self, chunk: bytes) -> None:
        self._unchecked += len(chunk)
        if self._unchecked >= _CHECK_EVERY_BYTES:
            self._guard.check()
            self._unchecked = 0
        self._handle.write(chunk)

    def commit(self) -> None:
        self._handle.flush()
        os.fsync(self._handle.fileno())
        self._handle.close()
        os.replace(self._temporary, self._path)

    def abort(self) -> None:
        with contextlib.suppress(OSError):
            self._handle.close()
        with contextlib.suppress(OSError):
            self._temporary.unlink()


class DiskImportArchives:
    """The ``ImportArchives`` port on a directory of the file store's filesystem."""

    def __init__(self, root: str | os.PathLike[str], guard: DiskSpaceGuard) -> None:
        self.root = Path(root)
        self.guard = guard

    def check_room(self, incoming_bytes: int) -> None:
        self.guard.check()
        if self.guard.free_bytes() - incoming_bytes < self.guard.reserve_bytes:
            LOGGER.warning(
                "Refusing an import upload: it would not leave the reserve free "
                "incoming_bytes=%d reserve_bytes=%d",
                incoming_bytes,
                self.guard.reserve_bytes,
            )
            raise InsufficientStorageError(INSUFFICIENT_STORAGE, INSUFFICIENT_STORAGE_MESSAGE)

    def path(self, workspace_id: UUID, import_id: UUID) -> Path:
        return self.root / workspace_id.hex / f"{import_id.hex}.upload"

    def writer(self, workspace_id: UUID, import_id: UUID) -> _DiskArchiveWriter:
        return _DiskArchiveWriter(self.path(workspace_id, import_id), self.guard)

    def remove(self, workspace_id: UUID, import_id: UUID) -> None:
        path = self.path(workspace_id, import_id)
        try:
            path.unlink(missing_ok=True)
        except OSError:
            LOGGER.warning("Could not remove an import archive path=%s", path, exc_info=True)

    def remove_workspace(self, workspace_id: UUID) -> None:
        """A deleted workspace's uploads (the sweep would take them later anyway)."""

        folder = self.root / workspace_id.hex
        if folder.is_symlink() or not folder.is_dir():
            return
        try:
            shutil.rmtree(folder)
        except OSError:
            LOGGER.warning("Could not remove a deleted workspace's uploads path=%s", folder)

    def sweep(self, keep: set[tuple[UUID, UUID]], older_than_seconds: float) -> int:
        """Remove uploads no import row names and received parts a killed
        process left, if older than ``older_than_seconds``; how many went."""

        removed = 0
        cutoff = time.time() - older_than_seconds
        if not self.root.is_dir():
            return 0
        for folder in self.root.iterdir():
            try:
                workspace_id = UUID(hex=folder.name)
            except ValueError:
                continue
            if not folder.is_dir() or folder.is_symlink():
                continue
            for path in folder.iterdir():
                name = path.name
                if name.endswith(".part"):
                    orphan = True
                elif name.endswith(".upload"):
                    try:
                        orphan = (workspace_id, UUID(hex=name.removesuffix(".upload"))) not in keep
                    except ValueError:
                        continue
                else:
                    continue
                try:
                    if orphan and path.lstat().st_mtime < cutoff:
                        path.unlink()
                        removed += 1
                except OSError:
                    LOGGER.warning("Could not sweep an import archive path=%s", path)
        return removed


@lru_cache(maxsize=1)
def get_import_archives() -> DiskImportArchives:
    """The application's archives (a FastAPI dependency tests may override)."""

    store = get_file_store()
    return DiskImportArchives(Path(config.FAMILY_FILES_DIR) / ".imports", store.guard)
