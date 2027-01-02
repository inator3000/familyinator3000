"""GEDCOM import as a client sees it: upload, review, import in the
background, the records it made, cancel and undo. Every test runs on a
SQLite file (FK on) and, with ``INATOR_TEST_POSTGRES_URL``, on its own
PostgreSQL database; each has its own file store and upload directory.
"""

from __future__ import annotations

import os
from dataclasses import replace
from io import BytesIO

import anyio
import httpx
import pytest
from PIL import Image

from app.main import app
from app.transport.dependencies import get_import_limits
from tests import media_support
from tests.app_http import PUBLIC_ORIGIN
from tests.family_support import Member, member
from tests.gedcom_support import (
    LIMITS,
    ftb_bytes,
    imported,
    lines,
    photo,
    run_worker,
    upload,
    zipped,
)

pytestmark = pytest.mark.asyncio

MiB = 1024 * 1024


async def people_named(owner: Member, query: str) -> list[dict]:
    body = await owner.ok("GET", "/api/people", q=query)
    return body["items"]


async def test_ftb_file_preview_import_and_undo(owner, api_database, stores):
    status, job = await upload(owner, ftb_bytes())
    assert status == 201, job
    preview = job["preview"]
    assert job["status"] == "ready"
    assert preview["file"]["program"] == "MyHeritage Family Tree Builder"
    assert preview["file"]["gedcom_version"] == "5.5.1"
    assert preview["file"]["encoding"] == "utf-8"
    assert preview["counts"]["people"] == 5
    assert preview["counts"]["families"] == 2
    assert preview["media"] == {
        "present": 0,
        "missing": 1,
        "too_large": 0,
        "missing_examples": [r"C:\Users\Olha\Pictures\Родина\mykola.jpg"],
        "undecided": 0,
    }
    assert preview["conflicts"]["count"] == 1
    tags = {item["tag"]: item["count"] for item in preview["custom_tags"]}
    assert tags["_UID"] == 4 and tags["_UPD"] == 2 and tags["SUBM"] == 1
    # Nothing is written before the start.
    assert await people_named(owner, "Коваленко") == []

    await owner.ok("POST", f"/api/imports/{job['id']}/start")
    await run_worker(api_database, stores[1], stores[0])
    done = await owner.ok("GET", f"/api/imports/{job['id']}")
    assert done["status"] == "done", done
    result = done["result"]
    assert result["people"] == 5 and result["families"] == 2
    assert result["sources"] == 2 and result["repositories"] == 1
    assert result["missing_media"] == 1

    found = await people_named(owner, "Микола")
    assert len(found) == 1
    mykola = await owner.ok("GET", f"/api/people/{found[0]['id']}")
    names = mykola["names"]
    assert (names[0]["given"], names[0]["patronymic"], names[0]["surname"]) == (
        "Микола",
        "Петрович",
        "Коваленко",
    )

    counts = await owner.ok("GET", f"/api/imports/{job['id']}/undo")
    assert counts["person"] == 5 and counts["family"] == 2
    await owner.ok("POST", f"/api/imports/{job['id']}/undo")
    await run_worker(api_database, stores[1], stores[0])
    undone = await owner.ok("GET", f"/api/imports/{job['id']}")
    assert undone["status"] == "undone", undone
    assert await people_named(owner, "Коваленко") == []
    places = await owner.ok("GET", "/api/places")
    assert places["items"] == []


async def given_names(owner: Member) -> list[str]:
    body = await owner.ok("GET", "/api/people")
    found = []
    for item in body["items"]:
        person = await owner.ok("GET", f"/api/people/{item['id']}")
        found.append(person["names"][0]["given"])
    return sorted(found)


async def test_ansi_over_cyrillic_bytes_reads_as_windows_1251(owner, api_database, stores):
    data = ftb_bytes(char="ANSI", encoding="cp1251")
    status, job = await upload(owner, data)
    assert status == 201, job
    file = job["preview"]["file"]
    assert (file["encoding"], file["declared_charset"], file["encoding_reason"]) == (
        "windows-1251",
        "ANSI",
        "detected",
    )
    # The user can read it as Western instead, and back.
    wrong = await owner.ok(
        "POST", f"/api/imports/{job['id']}/encoding", {"encoding": "windows-1252"}
    )
    assert wrong["preview"]["first_person"] != "Микола Петрович Коваленко"
    right = await owner.ok("POST", f"/api/imports/{job['id']}/encoding", {"encoding": None})
    assert right["preview"]["file"]["encoding"] == "windows-1251"
    await owner.ok("POST", f"/api/imports/{job['id']}/start")
    await run_worker(api_database, stores[1], stores[0])
    assert "Микола" in await given_names(owner)


@pytest.mark.parametrize(
    ("encoded", "expected"),
    [
        (lambda text: b"\xef\xbb\xbf" + text.encode("utf-8"), "utf-8"),
        (lambda text: text.encode("utf-16-le"), "utf-16-le"),
        (lambda text: b"\xff\xfe" + text.encode("utf-16-le"), "utf-16-le"),
        (lambda text: b"\xfe\xff" + text.encode("utf-16-be"), "utf-16-be"),
    ],
)
async def test_bom_and_utf16_files(owner, api_database, stores, encoded, expected):
    text = lines("0 @I1@ INDI", "1 NAME Олена /Бойко/", char="UNICODE")
    status, job = await upload(owner, encoded(text))
    assert status == 201, job
    assert job["preview"]["file"]["encoding"] == expected
    await owner.ok("POST", f"/api/imports/{job['id']}/start")
    await run_worker(api_database, stores[1], stores[0])
    assert await given_names(owner) == ["Олена"]


async def test_ansel_names_with_combining_marks(owner, api_database, stores):
    from app.domain.gedcom import ansel

    text = lines(
        "0 @I1@ INDI",
        "1 NAME José /Müller/",
        "0 @I2@ INDI",
        "1 NAME Łucja /Dvořák/",
        "0 @I3@ INDI",
        "1 NAME Ærø /Søren/",
        char="ANSEL",
    )
    data = ansel.encode(text)
    assert b"\xe2e" in data  # é is ANSEL acute + e
    status, job = await upload(owner, data)
    assert status == 201, job
    assert job["preview"]["file"]["encoding"] == "ansel"
    await owner.ok("POST", f"/api/imports/{job['id']}/start")
    await run_worker(api_database, stores[1], stores[0])
    assert await given_names(owner) == ["José", "Ærø", "Łucja"]


async def test_conc_cont_escapes_and_bare_cr_lines(owner, api_database, stores):
    text = lines(
        "0 @I1@ INDI",
        "1 NAME Ivan /Bilyk/",
        "1 NOTE Written by mail@@example.org on the",
        "2 CONC  first day",
        "2 CONT second line",
        "2 CONC ; done",
    ).replace("\n", "\r")
    status, job = await upload(owner, text.encode())
    assert status == 201, job
    await owner.ok("POST", f"/api/imports/{job['id']}/start")
    await run_worker(api_database, stores[1], stores[0])
    (item,) = (await owner.ok("GET", "/api/people"))["items"]
    person = await owner.ok("GET", f"/api/people/{item['id']}")
    assert person["biography"] == "Written by mail@example.org on the first day\nsecond line; done"


async def test_zip_with_media_links_region_portrait_and_missing_attach(owner, api_database, stores):
    from tests.app_http import app_request_raw

    gedcom = ftb_bytes(photo_path=r"C:\Users\Olha\Pictures\Родина\mykola.jpg")
    gedcom = gedcom.replace(
        b"0 @I2@ INDI\r\n",
        b"0 @I2@ INDI\r\n1 OBJE\r\n2 FILE photos/petro.jpg\r\n3 FORM jpg\r\n",
    )
    data = zipped({"family.ged": gedcom, "media/mykola.jpg": photo(400, 300)})
    status, job = await upload(owner, data, "family.zip")
    assert status == 201, job
    preview = job["preview"]
    assert preview["file"]["is_zip"] is True
    assert (preview["media"]["present"], preview["media"]["missing"]) == (1, 1)
    await owner.ok("POST", f"/api/imports/{job['id']}/start")
    await run_worker(api_database, stores[1], stores[0])
    done = await owner.ok("GET", f"/api/imports/{job['id']}")
    assert done["result"]["media"] == 1 and done["result"]["portraits"] == 1, done["result"]
    gallery = await owner.ok("GET", "/api/media")
    assert gallery["total"] == 1 if "total" in gallery else len(gallery["items"]) == 1
    (mykola,) = await people_named(owner, "Микола")
    page = await owner.ok("GET", f"/api/people/{mykola['id']}")
    assert page["portrait_url"]
    missing = await owner.ok("GET", "/api/missing-media")
    assert [item["path"] for item in missing["items"]] == ["photos/petro.jpg"]
    # The missing file, uploaded under its own name, lands on Petro.
    boundary = "xBOUNDARYx"
    body = (
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="petro.jpg"\r\n'
            "Content-Type: image/jpeg\r\n\r\n"
        ).encode()
        + photo(200, 200)
        + f"\r\n--{boundary}--\r\n".encode()
    )
    status, _headers, raw = await app_request_raw(
        "POST",
        "/api/missing-media/files",
        body=body,
        content_type=f"multipart/form-data; boundary={boundary}",
        headers={"authorization": f"Bearer {owner.token}"},
        client_host=owner.host,
    )
    assert status == 200, raw
    assert b'"attached":1' in raw
    assert (await owner.ok("GET", "/api/missing-media"))["items"] == []
    (petro,) = [item for item in await people_named(owner, "Петро") if "Микола" not in str(item)]
    photos = await owner.ok("GET", "/api/media", person_id=petro["id"])
    assert len(photos["items"]) == 1


async def test_hostile_files_are_refused_or_bounded(owner, api_database, stores):
    deep = lines("0 @I1@ INDI", *[f"{level} _X deep" for level in range(1, 10_001)])
    status, job = await upload(owner, deep.encode())
    assert status == 422, job
    assert job["detail"]["params"]["reason"] == "too_deep"

    huge_note = lines(
        "0 @I1@ INDI", "1 NAME A /B/", "1 NOTE start", *["2 CONC " + "x" * 200] * 6000
    )
    status, job = await upload(owner, huge_note.encode())
    assert status == 201, job
    codes = {warning["code"] for warning in job["preview"]["warnings"]}
    assert "value_cut" in codes  # the 1.2 MB note is cut to the biography's limit
    await owner.ok("DELETE", f"/api/imports/{job['id']}")

    garbage = b"0 HEAD\n1 CHAR ANSEL\n0 @I1@ INDI\n1 NAME \x80\x99\xff /\xa0\xbb/\n0 TRLR\n"
    status, job = await upload(owner, garbage)
    assert status == 201, job
    codes = {warning["code"] for warning in job["preview"]["warnings"]}
    assert "undecodable_characters" in codes
    await owner.ok("DELETE", f"/api/imports/{job['id']}")

    nul = lines("0 @I1@ INDI", "1 NAME Nu\x00ll /Sur\udcff/").encode("utf-8", "surrogatepass")
    status, job = await upload(owner, nul)
    assert status == 201, job
    await owner.ok("DELETE", f"/api/imports/{job['id']}")

    status, job = await upload(owner, b"\x00\x01 not a gedcom at all")
    assert status == 422, job

    # A pointer loop: a man listed as his own grandfather. The link that
    # closes the loop is left out; everything else is imported.
    loop = lines(
        "0 @I1@ INDI", "1 NAME Grand /Loop/", "1 FAMC @F2@",
        "0 @I2@ INDI", "1 NAME Son /Loop/", "1 FAMC @F1@",
        "0 @I3@ INDI", "1 NAME Grandson /Loop/", "1 FAMC @F2@",
        "0 @F1@ FAM", "1 HUSB @I1@", "1 CHIL @I2@",
        "0 @F2@ FAM", "1 HUSB @I2@", "1 CHIL @I3@", "1 CHIL @I1@",
    )  # fmt: skip
    done = await imported(owner, api_database, stores, loop.encode())
    assert done["status"] == "done"
    assert done["result"]["people"] == 3
    warnings = {w["code"]: w for w in done["preview"]["warnings"]}
    assert "one_sided_link" not in warnings
    # The link that closes the loop (Grand as Son's child) is the one left out.
    assert warnings["link_cycle"]["examples"] == ["@I1@ in @F2@"]


async def test_zip_members_over_the_limit_are_never_read(owner, api_database, stores):
    import struct

    gedcom = lines("0 @I1@ INDI", "1 NAME Big /Photo/", "1 OBJE", "2 FILE big.jpg").encode()
    data = bytearray(zipped({"family.ged": gedcom, "big.jpg": photo()}))
    # Declare the photo 1 GB unpacked, in both headers.
    for signature, offset in ((b"PK\x03\x04", 22), (b"PK\x01\x02", 24)):
        start = 0
        while (start := data.find(signature, start)) != -1:
            name_at = 30 if signature == b"PK\x03\x04" else 46
            name_length = struct.unpack_from("<H", data, start + (26 if name_at == 30 else 28))[0]
            if bytes(data[start + name_at : start + name_at + name_length]) == b"big.jpg":
                struct.pack_into("<I", data, start + offset, 1_000_000_000)
            start += 4
    status, job = await upload(owner, bytes(data), "family.zip")
    assert status == 201, job
    assert job["preview"]["media"]["too_large"] == 1
    await owner.ok("POST", f"/api/imports/{job['id']}/start")
    await run_worker(api_database, stores[1], stores[0])
    missing = await owner.ok("GET", "/api/missing-media")
    assert [item["reason"] for item in missing["items"]] == ["too_large"]


async def test_one_import_at_a_time_and_cancel_removes_what_it_wrote(owner, api_database, stores):
    status, job = await upload(owner, ftb_bytes())
    await owner.ok("POST", f"/api/imports/{job['id']}/start")
    status, second = await upload(owner, ftb_bytes())
    assert status == 409 and second["detail"]["code"] == "import.in_progress"
    cancelled = await owner.ok("POST", f"/api/imports/{job['id']}/cancel")
    assert cancelled["cancel_requested"] is True
    await run_worker(api_database, stores[1], stores[0])
    final = await owner.ok("GET", f"/api/imports/{job['id']}")
    assert final["status"] == "cancelled"
    assert (await owner.ok("GET", "/api/people"))["items"] == []
    # A cancelled upload can be discarded; then a new one starts.
    await owner.ok("DELETE", f"/api/imports/{job['id']}")
    status, _again = await upload(owner, ftb_bytes())
    assert status == 201


async def test_another_workspace_sees_no_import(owner, api_database, stores):
    _status, job = await upload(owner, ftb_bytes())
    stranger = await member(api_database, "stranger")
    status, code, _params = await stranger.refused("GET", f"/api/imports/{job['id']}")
    assert (status, code) == (404, "import.not_found")
    assert (await stranger.ok("GET", "/api/imports"))["items"] == []


async def test_reimport_matches_places_and_keeps_extensions(owner, api_database, stores):
    from sqlalchemy import select

    from db.models import GedcomRecord

    first = await imported(owner, api_database, stores, ftb_bytes())
    assert first["result"]["places_created"] == 3
    status, job = await upload(owner, ftb_bytes())
    assert status == 201, job
    assert job["preview"]["places"]["matched"] == 1 and job["preview"]["places"]["new"] == 0
    assert job["preview"]["duplicates"]["count"] == 5
    async with api_database.session_factory() as db:
        rows = (
            await db.execute(
                select(GedcomRecord.xref, GedcomRecord.data).where(
                    GedcomRecord.kind == "person", GedcomRecord.xref == "@I1@"
                )
            )
        ).all()
    ((_xref, data),) = rows
    tags = {item["t"]: item.get("v") for item in data["ext"]}
    assert tags["_UID"] == "6A1D1F0C1D0B4AF1B8E3C3A2B1F00001"
    assert tags["RIN"] == "MH:I1"


async def test_a_photo_only_a_source_shows_is_a_scan(owner, api_database, stores) -> None:
    text = lines(
        "0 @I1@ INDI",
        "1 NAME Остап /Кравець/",
        "1 OBJE @O1@",
        "1 SOUR @S1@",
        "0 @S1@ SOUR",
        "1 TITL Метрична книга",
        "1 OBJE @O2@",
        "0 @O1@ OBJE",
        "1 FILE portrait.jpg",
        "0 @O2@ OBJE",
        "1 FILE page.jpg",
    ).encode()
    files = {"family.ged": text, "portrait.jpg": photo(), "page.jpg": photo(300, 400)}
    await imported(owner, api_database, stores, zipped(files), "family.zip")
    items = (await owner.ok("GET", "/api/media"))["items"]
    assert {item["title"]: item["kind"] for item in items} == {"portrait": "photo", "page": "scan"}


@pytest.mark.parametrize("path", ["/api/imports/gedcom", "/api/missing-media/zip"])
async def test_a_photo_is_saved_while_a_large_file_uploads(owner, stores, path: str) -> None:
    app.dependency_overrides[get_import_limits] = lambda: replace(LIMITS, max_bytes=1024 * MiB)
    arriving, photo_saved = anyio.Event(), anyio.Event()

    async def slow_file():
        # Some 2 MB/s, until the photo is there.
        while not photo_saved.is_set():
            yield b"\0" * (100 * 1024)
            arriving.set()
            await anyio.sleep(0.05)

    async def upload_slowly() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=PUBLIC_ORIGIN) as client:
            await client.post(
                path,
                content=slow_file(),
                headers={
                    "authorization": f"Bearer {owner.token}",
                    "origin": PUBLIC_ORIGIN,
                    "content-type": "application/octet-stream",
                    "content-length": str(200 * MiB),
                },
            )

    noise = BytesIO()
    Image.frombytes("RGB", (200, 200), os.urandom(200 * 200 * 3)).save(noise, "PNG")
    async with anyio.create_task_group() as group:
        group.start_soon(upload_slowly)
        # Without room for it the photo would wait 30 seconds and be refused.
        with anyio.fail_after(10):
            await arriving.wait()
            status, body = await media_support.upload(owner, noise.getvalue(), "photo.png")
        photo_saved.set()
    assert status == 201, body


@pytest.mark.parametrize("free", [0, 1, 2, 3])
async def test_import_shares_media_allowance_with_uploads_and_undecided(
    owner, api_database, stores, monkeypatch, free
):
    from tests import gedcom_support

    limits = replace(gedcom_support.FILE_LIMITS, media_max=1 + free)
    monkeypatch.setattr(gedcom_support, "FILE_LIMITS", limits)
    assert (await media_support.upload(owner, photo(), "old.jpg", kind="photo"))[0] == 201
    text = lines(
        "0 @A@ INDI", "1 NAME Alpha", "1 OBJE", "2 FILE a.jpg", "1 OBJE", "2 FILE one/c.jpg",
        "0 @B@ INDI", "1 NAME Beta", "1 OBJE", "2 FILE b.jpg", "1 OBJE", "2 FILE two/c.jpg",
    )  # fmt: skip
    names = ["a.jpg", "b.jpg", "c.jpg"]
    data = zipped({"tree.ged": text.encode(), **{name: photo() for name in names}})
    job = await imported(owner, api_database, stores, data, "tree.zip")
    assert job["status"] == "done"
    assert (await owner.ok("GET", "/api/media"))["total"] == 1 + free
    assert (await owner.ok("GET", "/api/missing-media/undecided"))["total"] == int(free == 3)
    missing = (await owner.ok("GET", "/api/missing-media"))["items"]
    assert {item["path"] for item in missing if item["reason"] == "media_limit"} == set(
        names[free:2]
    )
    assert job["result"].get("media_skipped", 0) == 3 - free
    assert job["result"].get("skipped_names", []) == names[free:]


@pytest.mark.parametrize("ambiguous", [False, True])
async def test_media_allowance_is_checked_again_under_lock(
    owner, api_database, stores, monkeypatch, ambiguous
):
    from app.application.archive import store
    from app.application.media import reads
    from tests import gedcom_support

    assert (await media_support.upload(owner, photo(), "old.jpg", kind="photo"))[0] == 201
    limits = replace(gedcom_support.FILE_LIMITS, media_max=1)
    monkeypatch.setattr(gedcom_support, "FILE_LIMITS", limits)
    # Simulate an existing upload invisible in an unlocked estimate.
    lock, count = store.lock_archive, reads.count_media
    locked = set()

    async def acquire(db, workspace_id):
        await lock(db, workspace_id)
        locked.add(db)

    async def estimate(db, workspace_id):
        return await count(db, workspace_id) if db in locked else 0

    monkeypatch.setattr(store, "lock_archive", acquire)
    monkeypatch.setattr(reads, "count_media", estimate)
    text = lines(
        "0 @A@ INDI", "1 NAME Alpha", "1 OBJE", "2 FILE one/c.jpg",
        "0 @B@ INDI", "1 NAME Beta", "1 OBJE", "2 FILE two/c.jpg",
    )  # fmt: skip
    data = zipped({"tree.ged": text.encode(), "c.jpg" if ambiguous else "one/c.jpg": photo()})
    job = await imported(owner, api_database, stores, data, "tree.zip")
    assert job["status"] == "failed" and "media" in job["error"]
    monkeypatch.setattr(reads, "count_media", count)
    assert (await owner.ok("GET", "/api/media"))["total"] == 1
