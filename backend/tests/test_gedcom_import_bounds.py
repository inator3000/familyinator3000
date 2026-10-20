"""GEDCOM import against files built to exhaust it, and the undo and cancel
edges: what the import builds from a file stays bounded, a broken ZIP is a
422, undo gives back what the import changed on the archive's own records,
and a late cancel still cancels. SQLite (FK on) and PostgreSQL alike.
"""

from __future__ import annotations

import struct
import time

import pytest

from app.application.imports.writer import Writer
from app.domain import dates
from app.domain.gedcom import encoding, mapping
from app.domain.gedcom.lines import parse
from tests.gedcom_support import ftb_bytes, imported, lines, photo, run_worker, upload, zipped
from tests.media_support import upload as upload_media


def _reason(job: dict) -> str:
    return job["detail"]["params"]["reason"]


def _codes(job: dict) -> set[str]:
    return {warning["code"] for warning in job["preview"]["warnings"]}


# -- ZIP files ----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_zip_declaring_too_many_entries_is_refused_before_it_is_read(owner, stores):
    data = bytearray(zipped({"family.ged": ftb_bytes(), "a.jpg": b"x"}))
    end = data.rfind(b"PK\x05\x06")
    struct.pack_into("<HH", data, end + 8, 60_000, 60_000)
    status, job = await upload(owner, bytes(data), "family.zip")
    assert status == 422, job
    assert _reason(job) == "zip_too_many_entries"


@pytest.mark.asyncio
@pytest.mark.parametrize(("marked", "comment"), [(True, 0), (False, 0), (False, 65_535)])
async def test_a_zip64_end_record_is_read_for_its_entry_count(owner, stores, marked, comment):
    # zipfile reads a zip64 record whenever its locator stands before the
    # end record, whether the end record points to it or not, and whatever
    # the length of the end record's comment.
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("family.ged", ftb_bytes())
        archive.comment = b"c" * comment
    data = bytearray(buffer.getvalue())
    end = data.rfind(b"PK\x05\x06")
    directory_size, directory_offset = struct.unpack_from("<II", data, end + 12)
    record = struct.pack(
        "<4sQHHIIQQQQ", b"PK\x06\x06", 44, 45, 45, 0, 0, 2_000_000, 2_000_000,
        directory_size, directory_offset,
    )  # fmt: skip
    locator = struct.pack("<4sIQI", b"PK\x06\x07", 0, end, 1)
    tail = bytearray(data[end:])
    if marked:
        struct.pack_into("<HH", tail, 8, 0xFFFF, 0xFFFF)
    data = data[:end] + record + locator + tail
    status, job = await upload(owner, bytes(data), "family.zip")
    assert status == 422, job
    assert _reason(job) == "zip_too_many_entries"


@pytest.mark.asyncio
async def test_a_zip_with_undecodable_member_names_is_unreadable_not_a_server_error(owner, stores):
    data = bytearray(zipped({"family.ged": ftb_bytes()}))
    directory = data.find(b"PK\x01\x02")
    (flags,) = struct.unpack_from("<H", data, directory + 8)
    struct.pack_into("<H", data, directory + 8, flags | 0x800)
    (length,) = struct.unpack_from("<H", data, directory + 28)
    data[directory + 46 : directory + 46 + length] = b"\xff" * (length - 4) + b".ged"
    status, job = await upload(owner, bytes(data), "family.zip")
    assert status == 422, job
    assert _reason(job) == "bad_zip"


@pytest.mark.asyncio
async def test_missing_media_zip_attaches_by_path_and_refuses_a_non_zip(
    owner, api_database, stores
):
    from tests.app_http import app_request_raw

    await imported(owner, api_database, stores, ftb_bytes())
    missing = await owner.ok("GET", "/api/missing-media")
    assert [item["path"] for item in missing["items"]] == [
        r"C:\Users\Olha\Pictures\Родина\mykola.jpg"
    ]

    async def send(body: bytes) -> tuple[int, bytes]:
        status, _headers, raw = await app_request_raw(
            "POST",
            "/api/missing-media/zip",
            body=body,
            content_type="application/zip",
            headers={"authorization": f"Bearer {owner.token}"},
            client_host=owner.host,
        )
        return status, raw

    status, raw = await send(b"this is not a zip file at all")
    assert status == 422, raw
    assert b"import.unreadable" in raw
    status, raw = await send(zipped({"Pictures/Родина/mykola.jpg": photo(300, 300)}))
    assert status == 200, raw
    assert b'"attached":1' in raw
    assert (await owner.ok("GET", "/api/missing-media"))["items"] == []


# -- what the mapping builds -----------------------------------------------------------


@pytest.mark.asyncio
async def test_files_and_pointers_of_one_media_record_are_bounded(owner, stores):
    text = lines(
        "0 @O1@ OBJE",
        *[f"1 FILE photos/p{number}.jpg" for number in range(2000)],
        "0 @I1@ INDI",
        "1 NAME Many /Photos/",
        *["1 OBJE @O1@"] * 2000,
    )
    started = time.monotonic()
    status, job = await upload(owner, text.encode())
    assert status == 201, job
    assert time.monotonic() - started < 20
    assert {"too_many_files", "too_many_media_links"} <= _codes(job)
    assert job["preview"]["counts"]["media_files"] == mapping.MAX_FILES
    assert job["preview"]["counts"]["media_links"] == mapping.MAX_MEDIA_REFS


@pytest.mark.asyncio
async def test_a_shared_note_is_copied_only_to_the_column_limit(owner, stores):
    note = "x" * 1_000_000
    text = lines(
        "0 @N1@ NOTE " + note, "0 @I1@ INDI", "1 NAME Noted /Once/", *["1 NOTE @N1@"] * 1000
    )
    status, job = await upload(owner, text.encode())
    assert status == 201, job
    assert "value_cut" in _codes(job)


@pytest.mark.asyncio
async def test_a_shared_note_copied_past_the_text_budget_is_refused(owner, stores):
    note = "y" * 300_000
    people = [row for n in range(600) for row in (f"0 @I{n}@ INDI", "1 NOTE @N1@")]
    status, job = await upload(owner, lines("0 @N1@ NOTE " + note, *people).encode())
    assert status == 422, job
    assert _reason(job) == "too_much_text"


def test_conflicting_claims_are_found_in_linear_time():
    rows = ["0 @I1@ INDI", "1 NAME Born /Often/"]
    rows += [row for _ in range(6000) for row in ("1 BIRT", "2 DATE 1900")]
    rows += ["1 BIRT", "2 DATE 1950", "1 DEAT", "2 DATE BEF 1960", "1 DEAT", "2 DATE AFT 1955"]
    (person,) = mapping.map_archive(parse(lines(*rows))).people
    started = time.monotonic()
    assert mapping.single_conflicts(person) == ["birth"]
    assert time.monotonic() - started < 1.0
    # Open bounds always reach: "bef. 1960" and "aft. 1955" can both be true.
    assert dates.intersects(dates.parse("BEF 1960"), dates.parse("AFT 1955"))


# -- character sets ---------------------------------------------------------------------


def test_a_declared_utf8_file_with_one_stray_byte_stays_utf8():
    text = "0 HEAD\n1 CHAR UTF-8\n" + "1 NAME José /Müller/\n" * 20 + "1 NOTE it\x92s\n"
    data = text.encode("utf-8").replace(b"it\xc2\x92s", b"it\x92s")
    decoded = encoding.decode(data)
    assert decoded.encoding == "utf-8"
    assert "José /Müller/" in decoded.text
    assert decoded.replaced == 1


def test_a_western_ansi_file_stays_western():
    data = "0 HEAD\n1 CHAR ANSI\n1 NAME Jürgen /Müller/\n1 NAME Zoë /Brontë/\n".encode("cp1252")
    decoded = encoding.decode(data)
    assert decoded.encoding == "windows-1252"
    assert "Jürgen /Müller/" in decoded.text


def test_ansel_gedcom_additions_decode():
    from app.domain.gedcom import ansel

    assert ansel.decode(b"Stra\xcfe") == ("Straße", 0)


# -- lines and names ----------------------------------------------------------------------


def test_v7_unescapes_a_leading_at_sign_on_every_cont_line():
    text = "0 HEAD\n1 GEDC\n2 VERS 7.0\n0 @I1@ INDI\n1 NOTE @@first\n2 CONT @@second\n2 CONT a@@b\n"
    (_head, person) = parse(text).records
    assert person.first("NOTE").value == "@first\n@second\na@@b"


def test_a_surname_first_name_keeps_the_given_name():
    (person,) = mapping.map_archive(parse(lines("0 @I1@ INDI", "1 NAME /Kovács/ János"))).people
    name = person.names[0]
    assert (name.given, name.surname, name.suffix) == ("János", "Kovács", None)


@pytest.mark.parametrize(("depth", "readable"), [(32, True), (33, False)])
def test_nesting_up_to_the_depth_limit(depth, readable):
    from app.domain.gedcom.lines import GedcomError

    text = lines("0 @I1@ INDI", *[f"{level} _X deep" for level in range(1, depth + 1)])
    if readable:
        assert parse(text).records
    else:
        with pytest.raises(GedcomError) as raised:
            parse(text)
        assert raised.value.code == "too_deep"


@pytest.mark.asyncio
async def test_nul_is_removed_and_a_lone_surrogate_never_reaches_the_archive(
    owner, api_database, stores
):
    data = lines("0 @I1@ INDI", "1 NAME Nu\x00ll /Clean/").encode("utf-8")
    done = await imported(owner, api_database, stores, data)
    assert "unstorable_characters" in {w["code"] for w in done["preview"]["warnings"]}
    found = (await owner.ok("GET", "/api/people", q="Clean"))["items"]
    assert [item["display_name"] for item in found] == ["Null Clean"]
    # UTF-16 with an unpaired surrogate decodes it as U+FFFD.
    data = b"\xff\xfe" + lines("0 @I2@ INDI", "1 NAME Lone /Half/").encode("utf-16-le").replace(
        "Half".encode("utf-16-le"), "Ha".encode("utf-16-le") + b"\x00\xd8"
    )
    status, job = await upload(owner, data)
    assert status == 201, job
    assert "undecodable_characters" in _codes(job)


# -- undo and cancel ------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_undo_takes_back_coordinates_given_to_a_place_of_the_archive(
    owner, api_database, stores
):
    place = "Великі Сорочинці, Миргородський повіт, Полтавська губернія"
    plain = lines("0 @I1@ INDI", "1 NAME Earlier /Import/", "1 BIRT", f"2 PLAC {place}")
    await imported(owner, api_database, stores, plain.encode())
    (village,) = (await owner.ok("GET", "/api/places", q="Великі Сорочинці"))["items"]
    assert village.get("latitude") is None
    second = await imported(owner, api_database, stores, ftb_bytes())
    place_page = await owner.ok("GET", f"/api/places/{village['id']}")
    assert place_page["latitude"] == pytest.approx(50.0167)
    await owner.ok("POST", f"/api/imports/{second['id']}/undo")
    await run_worker(api_database, stores[1], stores[0])
    place_page = await owner.ok("GET", f"/api/places/{village['id']}")
    assert place_page["latitude"] is None and place_page["longitude"] is None


@pytest.mark.asyncio
async def test_undo_keeps_a_source_the_archives_own_media_shows(owner, api_database, stores):
    done = await imported(owner, api_database, stores, ftb_bytes())
    sources = (await owner.ok("GET", "/api/sources"))["items"]
    (census,) = [item for item in sources if item["title"] == "Перепис 1926 року"]
    status, scan = await upload_media(owner, photo(), "census.jpg", source_id=census["id"])
    assert status == 201, scan
    await owner.ok("POST", f"/api/imports/{done['id']}/undo")
    await run_worker(api_database, stores[1], stores[0])
    titles = [item["title"] for item in (await owner.ok("GET", "/api/sources"))["items"]]
    assert titles == ["Перепис 1926 року"]
    linked = await owner.ok("GET", "/api/media", source_id=census["id"])
    assert [item["id"] for item in linked["items"]] == [scan["id"]]


@pytest.mark.asyncio
async def test_a_cancel_after_the_last_chunk_still_cancels(
    owner, api_database, stores, monkeypatch
):
    status, job = await upload(owner, ftb_bytes())
    assert status == 201, job
    await owner.ok("POST", f"/api/imports/{job['id']}/start")
    original = Writer.run

    async def run_then_cancel(self, done):
        await original(self, done)
        await owner.ok("POST", f"/api/imports/{job['id']}/cancel")

    monkeypatch.setattr(Writer, "run", run_then_cancel)
    await run_worker(api_database, stores[1], stores[0])
    after = await owner.ok("GET", f"/api/imports/{job['id']}")
    assert after["status"] == "cancelled"
    assert after["done"] == 0 and after["cancel_requested"] is False
    assert (await owner.ok("GET", "/api/people"))["items"] == []


def test_the_sweep_removes_leftover_uploads_and_parts_only(tmp_path):
    import os
    from uuid import uuid4

    from inator_backend_kit import DiskSpaceGuard

    from app.infrastructure.import_archives import DiskImportArchives

    archives = DiskImportArchives(tmp_path / ".imports", DiskSpaceGuard(tmp_path, 0))
    workspace, kept, orphan, fresh = uuid4(), uuid4(), uuid4(), uuid4()
    for import_id in (kept, orphan, fresh):
        archives.path(workspace, import_id).parent.mkdir(parents=True, exist_ok=True)
        archives.path(workspace, import_id).write_bytes(b"0 HEAD")
    part = archives.path(workspace, kept).parent / ".x.upload.abc.part"
    part.write_bytes(b"half")
    old = 1_000_000_000
    for path in (archives.path(workspace, kept), archives.path(workspace, orphan), part):
        os.utime(path, (old, old))
    assert archives.sweep({(workspace, kept)}, older_than_seconds=3600) == 2
    assert archives.path(workspace, kept).exists()
    assert archives.path(workspace, fresh).exists()  # too young to be a leftover
    assert not archives.path(workspace, orphan).exists() and not part.exists()


@pytest.mark.asyncio
async def test_a_shared_note_under_citations_is_copied_only_to_the_column_limit(owner, stores):
    note = "z" * 1_000_000
    text = lines(
        "0 @N1@ NOTE " + note,
        "0 @S1@ SOUR",
        "1 TITL Register",
        "0 @I1@ INDI",
        "1 NAME Cited /Often/",
        "1 SOUR @S1@",
        *["2 NOTE @N1@"] * 300,
    )
    started = time.monotonic()
    status, job = await upload(owner, text.encode())
    assert status == 201, job
    assert time.monotonic() - started < 20
    (cut,) = [w for w in job["preview"]["warnings"] if w["code"] == "value_cut"]
    assert any(example.startswith("citation note") for example in cut["examples"])


@pytest.mark.asyncio
async def test_relations_written_under_the_family_child_line_count(owner, api_database, stores):
    from sqlalchemy import select

    from db.models import FamilyChild

    text = lines(
        "0 @I1@ INDI", "1 NAME Father /Ftm/", "1 SEX M",
        "0 @I2@ INDI", "1 NAME Mother /Ftm/", "1 SEX F",
        "0 @I3@ INDI", "1 NAME Adopted /Ftm/",
        "0 @I4@ INDI", "1 NAME Own /Ftm/", "1 FAMC @F1@", "2 _FREL Foster",
        "0 @F1@ FAM", "1 HUSB @I1@", "1 WIFE @I2@",
        "1 CHIL @I3@", "2 _FREL Adopted", "2 _MREL Natural",
        "1 CHIL @I4@", "2 _FREL Adopted",
    )  # fmt: skip
    done = await imported(owner, api_database, stores, text.encode())
    assert done["status"] == "done", done
    async with api_database.session_factory() as db:
        rows = (await db.execute(select(FamilyChild.relation1, FamilyChild.relation2))).all()
    # FAM.CHIL counts; the child's own FAMC wins where it says something.
    assert sorted(rows) == [("adopted", "birth"), ("foster", "birth")]


@pytest.mark.asyncio
async def test_a_retried_import_keeps_links_of_records_with_long_xrefs(
    owner, api_database, stores, monkeypatch
):
    from sqlalchemy import select, update

    from db.models import Family, GedcomImport

    husband, wife = "@" + "H" * 70 + "@", "@" + "W" * 70 + "@"
    text = lines(
        f"0 {husband} INDI", "1 NAME Long /Husband/",
        f"0 {wife} INDI", "1 NAME Long /Wife/",
        "0 @F1@ FAM", f"1 HUSB {husband}", f"1 WIFE {wife}",
    )  # fmt: skip
    status, job = await upload(owner, text.encode())
    assert status == 201, job
    await owner.ok("POST", f"/api/imports/{job['id']}/start")
    original = Writer._families
    failures = []

    async def fail_once(self, chunk):
        if not failures:
            failures.append(True)
            raise RuntimeError("the database went away")
        await original(self, chunk)

    monkeypatch.setattr(Writer, "_families", fail_once)
    await run_worker(api_database, stores[1], stores[0])
    async with api_database.session_factory() as db:
        await db.execute(update(GedcomImport).values(available_at=GedcomImport.updated_at))
        await db.commit()
    await run_worker(api_database, stores[1], stores[0])
    after = await owner.ok("GET", f"/api/imports/{job['id']}")
    assert after["status"] == "done", after
    async with api_database.session_factory() as db:
        ((partner1, partner2),) = (
            await db.execute(select(Family.partner1_id, Family.partner2_id))
        ).all()
    assert partner1 is not None and partner2 is not None


@pytest.mark.asyncio
async def test_missing_files_wait_while_an_import_runs(owner, api_database, stores):
    from tests.app_http import app_request_raw

    status, job = await upload(owner, ftb_bytes())
    assert status == 201, job
    await owner.ok("POST", f"/api/imports/{job['id']}/start")
    status, _headers, raw = await app_request_raw(
        "POST",
        "/api/missing-media/zip",
        body=zipped({"mykola.jpg": photo()}),
        content_type="application/zip",
        headers={"authorization": f"Bearer {owner.token}"},
        client_host=owner.host,
    )
    assert status == 409, raw
    assert b"import.in_progress" in raw


@pytest.mark.asyncio
async def test_a_job_whose_attempts_ran_out_does_not_block_missing_files(
    owner, api_database, stores
):
    from uuid import UUID

    from sqlalchemy import update

    from db.models import GedcomImport
    from tests.app_http import app_request_raw

    await imported(owner, api_database, stores, ftb_bytes())
    status, job = await upload(owner, lines("0 @I1@ INDI", "1 NAME Stuck /Job/").encode())
    assert status == 201, job
    await owner.ok("POST", f"/api/imports/{job['id']}/start")
    # What the lease queue leaves after the last failed attempt.
    async with api_database.session_factory() as db:
        await db.execute(
            update(GedcomImport)
            .where(GedcomImport.id == UUID(job["id"]))
            .values(status="running", available_at=None, attempt_count=3)
        )
        await db.commit()
    assert (await owner.ok("GET", f"/api/imports/{job['id']}"))["status"] == "failed"
    status, _headers, raw = await app_request_raw(
        "POST",
        "/api/missing-media/zip",
        body=zipped({"Pictures/Родина/mykola.jpg": photo(300, 300)}),
        content_type="application/zip",
        headers={"authorization": f"Bearer {owner.token}"},
        client_host=owner.host,
    )
    assert status == 200, raw
    assert b'"attached":1' in raw
