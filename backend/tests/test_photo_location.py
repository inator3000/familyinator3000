"""Where a photo was taken, read once from the original's EXIF GPS into
``media.latitude`` / ``media.longitude``: at upload, at a GEDZIP import, and by
the one-off backfill for the photos stored before. Synthetic JPEGs only.
Every API test runs on SQLite and, with ``INATOR_TEST_POSTGRES_URL``, on
PostgreSQL."""

from __future__ import annotations

import logging
from io import BytesIO
from uuid import UUID

import pytest
from PIL import Image, TiffImagePlugin
from sqlalchemy import select, update

from app.application.media import gps
from db.models import Media
from tests.media_support import PDF, image_bytes, upload

pytestmark = pytest.mark.asyncio

KYIV = ((50.0, 27.0, 0.0), "N", (30.0, 31.0, 24.6), "E")


def gps_jpeg(
    latitude=(50.0, 27.0, 0.0),
    latitude_ref="N",
    longitude=(30.0, 31.0, 24.6),
    longitude_ref="E",
    status: str | None = None,
    fmt: str = "JPEG",
) -> bytes:
    """A small generated image with an EXIF GPS block (refs left out when None)."""

    block: dict[int, object] = {2: latitude, 4: longitude}
    if latitude_ref is not None:
        block[1] = latitude_ref
    if longitude_ref is not None:
        block[3] = longitude_ref
    if status is not None:
        block[9] = status
    exif = Image.Exif()
    exif[0x8825] = block
    out = BytesIO()
    Image.new("RGB", (64, 48), "teal").save(out, fmt, exif=exif)
    return out.getvalue()


@pytest.mark.parametrize(
    ("refs", "expected"),
    [
        (("N", "E"), (50.45, 30.5235)),
        (("S", "W"), (-50.45, -30.5235)),
        (("N", "W"), (50.45, -30.5235)),
    ],
)
async def test_degrees_minutes_seconds_and_their_side(refs, expected):
    data = gps_jpeg(latitude_ref=refs[0], longitude_ref=refs[1])
    found = gps.stored_location(data)
    assert found is not None
    assert (found.latitude, found.longitude) == pytest.approx(expected, abs=1e-6)


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(image_bytes(fmt="JPEG"), id="no-gps"),
        # The suite's older test image: a latitude without N/S and no longitude.
        pytest.param(image_bytes(fmt="JPEG", exif_orientation=6), id="no-reference"),
        pytest.param(gps_jpeg(latitude_ref=None), id="latitude-without-side"),
        pytest.param(gps_jpeg((0.0, 0.0, 0.0), "N", (0.0, 0.0, 0.0), "E"), id="zero-zero"),
        pytest.param(gps_jpeg(status="V"), id="void-fix"),
        pytest.param(gps_jpeg(latitude=(91.0, 0.0, 0.0)), id="latitude-out-of-range"),
        pytest.param(gps_jpeg(longitude=(181.0, 0.0, 0.0)), id="longitude-out-of-range"),
        pytest.param(
            gps_jpeg(latitude=(TiffImagePlugin.IFDRational(50, 0), 0.0, 0.0)),
            id="zero-denominator",
        ),
        pytest.param(gps_jpeg(latitude_ref="Q"), id="unknown-side"),
        pytest.param(b"\xff\xd8\xff\xe1\x00\x10Exif\x00\x00II*\x00", id="truncated-file"),
        pytest.param(PDF, id="not-an-image"),
    ],
)
async def test_no_usable_location_is_none(data):
    assert gps.stored_location(data) is None


async def _row(api_database, media_id: str) -> Media:
    async with api_database.session_factory() as db:
        return (await db.execute(select(Media).where(Media.id == UUID(media_id)))).scalar_one()


async def test_an_upload_keeps_where_the_photo_was_taken(owner, api_database, stores):
    status, item = await upload(owner, gps_jpeg(), "kyiv.jpg", kind="photo")
    assert status == 201, item
    row = await _row(api_database, item["id"])
    assert (row.latitude, row.longitude) == pytest.approx((50.45, 30.5235), abs=1e-6)
    assert row.gps_read is True
    # The API answer of an upload does not carry it: only the map shows it.
    assert "latitude" not in item and "longitude" not in item


@pytest.mark.parametrize(
    ("data", "name", "kind"),
    [
        (image_bytes(fmt="PNG"), "plain.png", "photo"),
        (gps_jpeg(status="V"), "void.jpg", "photo"),
        (PDF, "letter.pdf", "document"),
    ],
)
async def test_an_upload_without_gps_is_read_and_has_none(
    owner, api_database, stores, data, name, kind
):
    status, item = await upload(owner, data, name, kind=kind)
    assert status == 201, item
    row = await _row(api_database, item["id"])
    assert (row.latitude, row.longitude, row.gps_read) == (None, None, True)


async def test_a_gedzip_photo_keeps_where_it_was_taken(owner, api_database, stores):
    from tests.gedcom_support import imported, lines, zipped

    gedcom = lines(
        "0 @I1@ INDI",
        "1 NAME Олена /Гриценко/",
        "1 OBJE",
        "2 FILE media/olena.jpg",
        "3 FORM jpg",
    ).encode()
    data = zipped({"family.ged": gedcom, "media/olena.jpg": gps_jpeg(latitude_ref="S")})
    done = await imported(owner, api_database, stores, data, "family.zip")
    assert done["result"]["media"] == 1, done["result"]
    async with api_database.session_factory() as db:
        (row,) = (await db.execute(select(Media))).scalars().all()
    assert (row.latitude, row.longitude) == pytest.approx((-50.45, 30.5235), abs=1e-6)
    assert row.gps_read is True


class _FlakyStore:
    """The test's file store, with reads of some files failing."""

    def __init__(self, store, failing: set[UUID]) -> None:
        self.store = store
        self.failing = failing

    def read(self, workspace_id, file_id, variant):
        if file_id in self.failing:
            raise OSError("disk says no")
        return self.store.read(workspace_id, file_id, variant)


async def _as_before_the_columns(api_database) -> None:
    """Every image row as the migration leaves a photo stored before it."""

    async with api_database.session_factory() as db:
        await db.execute(
            update(Media)
            .where(Media.content_type.like("image/%"))
            .values(gps_read=False, latitude=None, longitude=None, updated_at=Media.updated_at)
        )
        await db.commit()


async def test_the_backfill_reads_old_photos_once_and_skips_bad_files(
    owner, api_database, stores, caplog
):
    store = stores[0]
    ids = {}
    for label, data in {
        "kyiv": gps_jpeg(),
        "south": gps_jpeg(latitude_ref="S", longitude_ref="W"),
        "plain": image_bytes(fmt="JPEG"),
        "gone": gps_jpeg(),
        "broken": gps_jpeg(),
    }.items():
        status, item = await upload(owner, data, f"{label}.jpg", kind="photo")
        assert status == 201, item
        ids[label] = UUID(item["id"])
    status, letter = await upload(owner, PDF, "letter.pdf", kind="document")
    assert status == 201
    await _as_before_the_columns(api_database)
    async with api_database.session_factory() as db:
        edited = {row.id: row.updated_at for row in (await db.execute(select(Media))).scalars()}
    gone = next(store.root.glob(f"*/{ids['gone'].hex}.orig"))
    gone.unlink()

    caplog.set_level(logging.INFO, logger=gps.__name__)
    flaky = _FlakyStore(store, {ids["broken"]})
    counts = await gps.backfill(api_database.session_factory, flaky)
    assert (counts.read, counts.found, counts.missing, counts.failed) == (3, 2, 1, 1)

    async with api_database.session_factory() as db:
        rows = {row.id: row for row in (await db.execute(select(Media))).scalars()}
    assert (rows[ids["kyiv"]].latitude, rows[ids["kyiv"]].longitude) == pytest.approx(
        (50.45, 30.5235), abs=1e-6
    )
    assert (rows[ids["south"]].latitude, rows[ids["south"]].longitude) == pytest.approx(
        (-50.45, -30.5235), abs=1e-6
    )
    for label in ("kyiv", "south", "plain"):
        assert rows[ids[label]].gps_read is True, label
    assert rows[ids["plain"]].latitude is None
    # The unreadable file and the one not on disk (the store not where the app looks)
    # wait for the next start; the PDF was never an image to read.
    assert (rows[ids["broken"]].gps_read, rows[ids["gone"]].gps_read) == (False, False)
    assert rows[UUID(letter["id"])].gps_read is True
    # Reading is no edit: nothing looks changed by a person.
    assert {media_id: row.updated_at for media_id, row in rows.items()} == edited
    # Counts only: no coordinate and no file name in the log.
    text = caplog.text
    assert "3 files, 2 with GPS, 1 missing, 1 unreadable" in text
    assert "50.45" not in text and "30.52" not in text and ".jpg" not in text

    # Run again with the store back: only the two left are read, and now they read.
    flaky.failing.clear()
    gone.write_bytes(gps_jpeg())
    again = await gps.backfill(api_database.session_factory, flaky)
    assert (again.read, again.found, again.missing, again.failed) == (2, 2, 0, 0)
    third = await gps.backfill(api_database.session_factory, flaky)
    assert (third.read, third.missing, third.failed) == (0, 0, 0)
