"""The export as bytes a response streams: a ``.ged`` file, or a ZIP of it
with the media files (GEDZIP ``.gdz`` for 7.0, a ``.zip`` like Family Tree
Builder's for 5.5.1).

Two steps. Building reads the archive and writes the GEDCOM text to a
temporary file: it holds the whole archive in memory for a few seconds, so
a process builds one export at a time (another gets 409 ``export.busy``),
and the archive is let go before anything is sent. Sending reads that file
in pieces and, for a ZIP, each media file from the store when its turn
comes (the ZIP written as a stream, data descriptors, no seeking): a slow
or vanished client holds a file handle, not the archive or the slot.

Photos in a ZIP lose where they were taken (``locations.strip``) unless the
user keeps it; the archive's own files are never changed. A photo whose
location cannot be taken out safely stays out of the ZIP: the user is told
which and why before the download (``left_out``), and the comment says which
way it went and names them. Its GEDCOM record stays, so importing
the export lists its file as missing, like any file a GEDCOM names and a ZIP lacks.
"""

from __future__ import annotations

import io
import tempfile
import threading
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import IO
from uuid import UUID

import anyio
from inator_backend_kit import close_clean_read_transaction
from inator_backend_kit.context import OperationContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.exports import locations
from app.application.exports.gedcom import Exporter, load, zip_name
from app.application.imports.package import path_forms
from app.ports.files import FileStore, Variant

GEDCOM_TYPE = "text/vnd.familysearch.gedcom"
GEDZIP_TYPE = "application/vnd.familysearch.gedcom+zip"
ZIP_TYPE = "application/zip"
GEDCOM_MEMBER = "gedcom.ged"
_PIECE = 1024 * 1024
# Formats that are compressed already: stored in the ZIP as they are.
_STORED = ("image/", "application/pdf")
# Building holds the archive in memory (a 20 000-person one takes about
# 600 MiB): one build per process at a time.
MAX_BUILDS = 1
_SLOTS = threading.BoundedSemaphore(MAX_BUILDS)
PHOTO_TYPES = ("image/jpeg", "image/png", "image/webp", "image/avif")
# The ZIP comment's limit is 65 535 bytes; the list of names stops well before.
_COMMENT_NAMES = 60_000
SUMMARY_KEPT = "Familyinator3000 export: photo locations kept."
SUMMARY_REMOVED = "Familyinator3000 export: photo locations removed."


@dataclass
class ExportFile:
    file_name: str
    media_type: str
    chunks: Iterator[bytes]


@dataclass(frozen=True)
class _File:
    """What the ZIP needs of one media item once the archive is let go."""

    media_id: UUID
    path: str
    created_at: datetime | None
    content_type: str


class _Sink(io.RawIOBase):
    """Where ``zipfile`` writes; the stream drains it piece by piece."""

    def __init__(self) -> None:
        self.parts: list[bytes] = []
        self.size = 0

    def writable(self) -> bool:
        return True

    def write(self, data) -> int:  # type: ignore[override]
        self.parts.append(bytes(data))
        self.size += len(data)
        return len(data)

    def drain(self) -> bytes:
        out = b"".join(self.parts)
        self.parts, self.size = [], 0
        return out


def _write_text(exporter: Exporter) -> IO[bytes]:
    """The GEDCOM text in a temporary file, at its start."""

    handle = tempfile.TemporaryFile()  # noqa: SIM115 - the stream closes it
    try:
        pending: list[str] = []
        size = 0
        for line in exporter.text_lines():
            pending.append(line)
            size += len(line) + 1
            if size >= _PIECE:
                handle.write(("\n".join(pending) + "\n").encode("utf-8"))
                pending, size = [], 0
        if pending:
            handle.write(("\n".join(pending) + "\n").encode("utf-8"))
        handle.seek(0)
    except BaseException:
        handle.close()
        raise
    return handle


def _text(handle: IO[bytes]) -> Iterator[bytes]:
    with handle:
        while piece := handle.read(_PIECE):
            yield piece


def summary(keep_locations: bool, left_out: list[str], unavailable: list[str] | None = None) -> str:
    """Reserve space for both causes, even if either list would fill the comment."""
    if unavailable:
        noun = "file" if len(unavailable) == 1 else "files"
        head = f"{len(unavailable)} original {noun} unavailable:"
        budget = _COMMENT_NAMES // 2
        return (
            _locations_summary(keep_locations, left_out, budget)
            + "\n"
            + _listed(head, unavailable, budget)
        )
    return _locations_summary(keep_locations, left_out, _COMMENT_NAMES)


def _locations_summary(keep_locations: bool, left_out: list[str], budget: int) -> str:
    """The ZIP's comment: whether photo locations went, and the photos left out."""

    if keep_locations:
        return SUMMARY_KEPT
    if not left_out:
        return SUMMARY_REMOVED
    count = len(left_out)
    one = count == 1
    head = (
        f"Familyinator3000 export: photo locations removed; {count} "
        f"{'photo' if one else 'photos'} left out because {'its' if one else 'their'} location "
        f'could not be removed safely ("Keep photo locations" includes {"it" if one else "them"}):'
    )
    return _listed(head, left_out, budget)


def _listed(head: str, left_out: list[str], budget: int) -> str:
    names, size = [], len(head.encode("utf-8"))
    for name in left_out:
        size += len(name.encode("utf-8")) + 1
        if size > budget:
            names.append("…")
            break
        names.append(name)
    return "\n".join([head, *names])


def _zip(
    handle: IO[bytes],
    workspace_id: UUID,
    files: list[_File],
    store: FileStore,
    keep_locations: bool,
) -> Iterator[bytes]:
    sink = _Sink()
    left_out: list[str] = []
    unavailable: list[str] = []
    with handle, zipfile.ZipFile(sink, "w", zipfile.ZIP_DEFLATED) as archive:
        with archive.open(GEDCOM_MEMBER, "w") as member:
            while piece := handle.read(_PIECE):
                member.write(piece)
                if sink.size >= _PIECE:
                    yield sink.drain()
        for item in files:
            try:
                data = store.read(workspace_id, item.media_id, Variant.ORIGINAL)
            except OSError:
                data = None
            if data is None:
                unavailable.append(item.path)
                continue
            if not keep_locations and item.content_type in PHOTO_TYPES:
                stripped = locations.strip(data, item.content_type)
                if stripped is None:
                    left_out.append(item.path)
                    continue
                data = stripped
            info = zipfile.ZipInfo(item.path, _zip_time(item.created_at))
            stored = item.content_type.startswith(_STORED)
            info.compress_type = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
            archive.writestr(info, data)
            del data
            yield sink.drain()
        archive.comment = summary(keep_locations, left_out, unavailable).encode("utf-8")
    yield sink.drain()


def _zip_time(moment: datetime | None) -> tuple[int, int, int, int, int, int]:
    moment = moment or datetime.now(UTC)
    year = min(max(moment.year, 1980), 2107)
    return (year, moment.month, moment.day, moment.hour, moment.minute, moment.second)


def exporter_for(snapshot, version: str, with_media: bool, now: datetime) -> Exporter:
    """The export of ``snapshot``; with the media, each file has its path in the ZIP."""

    paths: dict = {}
    if with_media:
        # A generated member must never also answer a missing FILE reference.
        used = {key for item in snapshot.missing for key in path_forms(item.path)}
        paths = {media.id: zip_name(media, used) for media in snapshot.media}
    return Exporter(snapshot, version, with_media=with_media, now=now, media_paths=paths)


async def _build(
    version: str, with_media: bool, workspace_id: UUID, db: AsyncSession, stamp: datetime
) -> tuple[IO[bytes], list[_File]]:
    """Read the archive, write its text; the file and the media to add."""

    if not _SLOTS.acquire(blocking=False):
        raise errors.export_busy()
    try:
        # Auth may have started a READ COMMITTED transaction. Start afresh so
        # names, links and other rows all reflect the first archive read.
        await close_clean_read_transaction(db)
        if db.get_bind().dialect.name == "postgresql":
            await db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        snapshot = await load(db, workspace_id)
        exporter = exporter_for(snapshot, version, with_media, stamp)
        handle = await anyio.to_thread.run_sync(_write_text, exporter)
        files = [
            _File(media.id, exporter.media_paths[media.id], media.created_at, media.content_type)
            for media in snapshot.media
        ] if with_media else []  # fmt: skip
        return handle, files
    finally:
        _SLOTS.release()


async def export_gedcom(
    version: str,
    with_media: bool,
    workspace: OperationContext,
    db: AsyncSession,
    store: FileStore,
    keep_locations: bool = False,
) -> ExportFile:
    stamp = datetime.now(UTC)
    handle, files = await _build(version, with_media, workspace.workspace_id, db, stamp)
    day = stamp.strftime("%Y-%m-%d")
    if not with_media:
        return ExportFile(f"familyinator-{day}.ged", GEDCOM_TYPE, _text(handle))
    chunks = _zip(handle, workspace.workspace_id, files, store, keep_locations)
    if version == "7.0":
        return ExportFile(f"familyinator-{day}.gdz", GEDZIP_TYPE, chunks)
    return ExportFile(f"familyinator-{day}-gedcom-5.5.1.zip", ZIP_TYPE, chunks)


__all__ = [
    "GEDCOM_TYPE",
    "GEDZIP_TYPE",
    "PHOTO_TYPES",
    "ZIP_TYPE",
    "ExportFile",
    "export_gedcom",
    "exporter_for",
    "summary",
]
