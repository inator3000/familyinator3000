"""Where a photo was taken, from its own EXIF GPS block, and the one-off
reading of it for photos stored before the archive kept it.

The location is read once, from the original as uploaded, into
``media.latitude`` / ``media.longitude``; the original keeps its bytes. It
stays inside the workspace: the map is the only reader, and an export strips
it from the files unless «Keep photo locations» is on (``exports.locations``).
"""

from __future__ import annotations

import logging
import math
import warnings
from collections.abc import Callable
from dataclasses import dataclass
from io import BytesIO
from uuid import UUID

import anyio
from PIL import ExifTags, Image
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ports.files import FileStore, Variant
from db.models import Media

_logger = logging.getLogger(__name__)
# Photos read per transaction by the backfill.
BACKFILL_BATCH = 50
_IMAGE_FORMATS = ["JPEG", "PNG", "WEBP", "AVIF"]


@dataclass(frozen=True)
class Location:
    latitude: float
    longitude: float


def _text(value: object) -> str:
    if isinstance(value, bytes):
        value = value.decode("ascii", "replace")
    return str(value or "").strip("\x00 ").upper()


def _degrees(
    parts: object, ref: object, positive: str, negative: str, limit: float
) -> float | None:
    """Degrees, minutes and seconds (rationals) with their N/S or E/W
    reference as signed degrees; ``None`` for anything that is not one."""

    side = _text(ref)
    if side not in {positive, negative}:
        return None
    if not isinstance(parts, tuple | list) or not 1 <= len(parts) <= 3:
        return None
    try:
        numbers = [float(part) for part in parts]  # type: ignore[arg-type]
    except TypeError, ValueError, ZeroDivisionError:
        return None
    if not all(math.isfinite(n) and n >= 0 for n in numbers):
        return None
    value = sum(n / 60**i for i, n in enumerate(numbers))
    if value > limit:
        return None
    return -value if side == negative else value


def location(exif: Image.Exif) -> Location | None:
    """The photo's GPS position, rounded to 6 decimals (~0.1 m); ``None``
    without a usable one: no GPS block, a missing N/S or E/W reference, a
    zero denominator, a value out of range, a receiver that reported its
    fix void (``GPSStatus`` V), or exactly 0, 0 (a camera without a fix)."""

    try:
        gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
    except Exception:  # a broken EXIF block has no location
        return None
    if not gps or _text(gps.get(ExifTags.GPS.GPSStatus)) == "V":
        return None
    latitude = _degrees(
        gps.get(ExifTags.GPS.GPSLatitude), gps.get(ExifTags.GPS.GPSLatitudeRef), "N", "S", 90
    )
    longitude = _degrees(
        gps.get(ExifTags.GPS.GPSLongitude), gps.get(ExifTags.GPS.GPSLongitudeRef), "E", "W", 180
    )
    if latitude is None or longitude is None or (latitude == 0 and longitude == 0):
        return None
    return Location(round(latitude, 6), round(longitude, 6))


def stored_location(data: bytes) -> Location | None:
    """The GPS position in a stored original's EXIF, read from its header
    only (no pixel is decoded): the backfill's reader. A PNG whose EXIF
    chunk sits after its pixels is not read here (an upload reads it, as it
    decodes the whole image anyway)."""

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data), formats=_IMAGE_FORMATS) as image:
                raw = image.info.get("exif")
        if not raw:
            return None
        exif = Image.Exif()
        exif.load(raw)
    except Exception:  # an unreadable header has no location
        return None
    return location(exif)


@dataclass
class BackfillCounts:
    read: int = 0
    found: int = 0
    missing: int = 0
    failed: int = 0


async def backfill(
    sessions: async_sessionmaker[AsyncSession],
    files: FileStore,
    reader: Callable[[bytes], Location | None] = stored_location,
) -> BackfillCounts:
    """Read the location of every photo stored before ``media.gps_read``
    existed, once: each row is marked read with what was found. Safe to run
    again and alongside another process (a row already read is skipped; two
    runs write the same values). A file that cannot be read, or is not on
    disk, is counted and left unmarked for the next start; it never stops the
    others. Every row's original is written before the row, so a missing one
    means the store is not where the app looks (an unmounted or late-restored
    directory): its photos are read once it is back, and until then each start
    logs them as missing. Logs counts only, never a location or a file name."""

    counts = BackfillCounts()
    after: UUID | None = None
    while True:
        query = select(Media.id, Media.workspace_id).where(Media.gps_read.is_(False))
        if after is not None:
            query = query.where(Media.id > after)
        async with sessions() as db:
            rows = (await db.execute(query.order_by(Media.id).limit(BACKFILL_BATCH))).all()
        if not rows:
            break
        after = rows[-1].id
        found: dict[UUID, Location | None] = {}
        for media_id, workspace_id in rows:
            try:
                data = await anyio.to_thread.run_sync(
                    files.read, workspace_id, media_id, Variant.ORIGINAL
                )
            except Exception:  # one bad file never stops the rest
                counts.failed += 1
                continue
            if data is None:
                counts.missing += 1
                continue
            place = await anyio.to_thread.run_sync(reader, data)
            counts.read += 1
            counts.found += place is not None
            found[media_id] = place
        if found:
            async with sessions() as db:
                for media_id, place in found.items():
                    await db.execute(
                        update(Media)
                        .where(Media.id == media_id, Media.gps_read.is_(False))
                        .values(
                            gps_read=True,
                            latitude=place.latitude if place else None,
                            longitude=place.longitude if place else None,
                            # Reading the file is no edit: an imported photo
                            # stays unedited (``imports.changes``).
                            updated_at=Media.updated_at,
                        )
                    )
                await db.commit()
    # A warning, because the app's log shows nothing below one: this line appears at
    # most once per start, and only while photos are left to read.
    if counts.read or counts.missing or counts.failed:
        _logger.warning(
            "Photo locations read: %d files, %d with GPS, %d missing, %d unreadable",
            counts.read,
            counts.found,
            counts.missing,
            counts.failed,
        )
    return counts
