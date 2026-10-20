"""The export as bytes a response streams: a ``.ged`` file, or a ZIP of it
with the media files (GEDZIP ``.gdz`` for 7.0, a ``.zip`` like Family Tree
Builder's for 5.5.1).

The archive is read in one go before anything is sent; the file is then
written as it is sent, never held whole: GEDCOM text in pieces of about a
mebibyte, each media file read from the file store when its turn comes.
The ZIP is written as a stream (data descriptors, no seeking).
"""

from __future__ import annotations

import io
import threading
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime

from inator_backend_kit.context import OperationContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.exports.gedcom import Exporter, load, zip_name
from app.ports.files import FileStore, Variant

GEDCOM_TYPE = "text/vnd.familysearch.gedcom"
GEDZIP_TYPE = "application/vnd.familysearch.gedcom+zip"
ZIP_TYPE = "application/zip"
GEDCOM_MEMBER = "gedcom.ged"
_PIECE = 1024 * 1024
# Formats that are compressed already: stored in the ZIP as they are.
_STORED = ("image/", "application/pdf")
# Each export holds its archive in memory while it streams: a process
# writes one at a time and answers 409 to another (a 20 000-person archive
# takes about 600 MiB while it streams).
MAX_EXPORTS = 1
_SLOTS = threading.BoundedSemaphore(MAX_EXPORTS)


@dataclass
class ExportFile:
    file_name: str
    media_type: str
    chunks: Iterator[bytes]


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


def _text(exporter: Exporter) -> Iterator[bytes]:
    pending: list[str] = []
    size = 0
    for line in exporter.text_lines():
        pending.append(line)
        size += len(line) + 1
        if size >= _PIECE:
            yield ("\n".join(pending) + "\n").encode("utf-8")
            pending, size = [], 0
    if pending:
        yield ("\n".join(pending) + "\n").encode("utf-8")


def _zip(exporter: Exporter, store: FileStore) -> Iterator[bytes]:
    snapshot = exporter.snapshot
    sink = _Sink()
    with zipfile.ZipFile(sink, "w", zipfile.ZIP_DEFLATED) as archive:
        with archive.open(GEDCOM_MEMBER, "w") as handle:
            for piece in _text(exporter):
                handle.write(piece)
                if sink.size >= _PIECE:
                    yield sink.drain()
        for media in snapshot.media:
            data = store.read(snapshot.workspace_id, media.id, Variant.ORIGINAL)
            if data is None:
                continue
            info = zipfile.ZipInfo(exporter.media_paths[media.id], _zip_time(media.created_at))
            stored = media.content_type.startswith(_STORED)
            info.compress_type = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
            archive.writestr(info, data)
            del data
            yield sink.drain()
    yield sink.drain()


def _zip_time(moment: datetime | None) -> tuple[int, int, int, int, int, int]:
    moment = moment or datetime.now(UTC)
    year = min(max(moment.year, 1980), 2107)
    return (year, moment.month, moment.day, moment.hour, moment.minute, moment.second)


def exporter_for(snapshot, version: str, with_media: bool, now: datetime) -> Exporter:
    """The export of ``snapshot``; with the media, each file has its path in the ZIP."""

    paths: dict = {}
    if with_media:
        used: set[str] = set()
        paths = {media.id: zip_name(media, used) for media in snapshot.media}
    return Exporter(snapshot, version, with_media=with_media, now=now, media_paths=paths)


def _holding(chunks: Iterator[bytes]) -> Iterator[bytes]:
    """The chunks, with this export's slot given back when they end, fail
    or the client goes away (the stream is closed then)."""

    try:
        yield from chunks
    finally:
        _SLOTS.release()


async def export_gedcom(
    version: str,
    with_media: bool,
    workspace: OperationContext,
    db: AsyncSession,
    store: FileStore,
) -> ExportFile:
    if not _SLOTS.acquire(blocking=False):
        raise errors.export_busy()
    try:
        snapshot = await load(db, workspace.workspace_id)
        stamp = datetime.now(UTC)
        exporter = exporter_for(snapshot, version, with_media, stamp)
    except BaseException:
        _SLOTS.release()
        raise
    day = stamp.strftime("%Y-%m-%d")
    if not with_media:
        name, media_type, chunks = f"familyinator-{day}.ged", GEDCOM_TYPE, _text(exporter)
    elif version == "7.0":
        name, media_type, chunks = f"familyinator-{day}.gdz", GEDZIP_TYPE, _zip(exporter, store)
    else:
        name, media_type = f"familyinator-{day}-gedcom-5.5.1.zip", ZIP_TYPE
        chunks = _zip(exporter, store)
    return ExportFile(name, media_type, _holding(chunks))


__all__ = [
    "GEDCOM_TYPE",
    "GEDZIP_TYPE",
    "ZIP_TYPE",
    "ExportFile",
    "export_gedcom",
    "exporter_for",
]
