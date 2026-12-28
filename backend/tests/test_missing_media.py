"""Media files an import pointed to but never got: the list names each
file as the GEDCOM wrote it and what it is shown with, and a member can
forget one or all of them. Runs on SQLite (FK on) and, with
``INATOR_TEST_POSTGRES_URL``, on PostgreSQL."""

from __future__ import annotations

import json

import anyio
import pytest

from app.application.imports import attach as attaching
from app.application.imports import package as packages
from tests.app_http import app_request_raw
from tests.family_support import member
from tests.gedcom_support import imported, lines, photo, zipped

pytestmark = pytest.mark.asyncio


def family_with_missing_files() -> bytes:
    return lines(
        "0 @I1@ INDI", "1 NAME Taras /Bilyk/", "1 SEX M", "1 OBJE @M1@",
        "1 BIRT", "2 DATE 1901", "2 OBJE @M2@",
        "0 @I2@ INDI", "1 NAME Ivanna /Bilyk/", "1 SEX F", "1 OBJE @M3@",
        "0 @S1@ SOUR", "1 TITL Parish book of Zelenyi Hai", "1 OBJE @M3@",
        "0 @M1@ OBJE", "1 FILE C:\\Albums\\Bilyk\\taras.jpg", "2 FORM jpg",
        "0 @M2@ OBJE", "1 FILE photos/birth-record.jpg", "2 FORM jpg",
        "0 @M3@ OBJE", "1 FILE photos/parish-page.jpg", "2 FORM jpg",
    ).encode()  # fmt: skip


async def attach(owner, name: str, data: bytes | None = None) -> dict:
    from tests.app_http import app_request_raw

    boundary = "xBOUNDARYx"
    body = (
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
            "Content-Type: image/jpeg\r\n\r\n"
        ).encode()
        + (data or photo(200, 200))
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
    return json.loads(raw)


async def missing(owner) -> dict:
    return await owner.ok("GET", "/api/missing-media")


async def test_missing_files_list_their_path_and_what_they_are_shown_with(
    owner, api_database, stores
):
    done = await imported(owner, api_database, stores, family_with_missing_files())
    assert done["status"] == "done", done
    listed = await missing(owner)
    assert listed["total"] == 3
    assert listed["link_total"] == 4
    by_path = {item["path"]: item for item in listed["items"]}
    assert set(by_path) == {
        "C:\\Albums\\Bilyk\\taras.jpg",
        "photos/birth-record.jpg",
        "photos/parish-page.jpg",
    }
    (taras,) = by_path["C:\\Albums\\Bilyk\\taras.jpg"]["targets"]
    assert (taras["kind"], taras["label"]) == ("person", "Taras Bilyk")
    assert taras["person_id"] == taras["id"]
    (birth,) = by_path["photos/birth-record.jpg"]["targets"]
    assert birth["kind"] == "event" and "1901" in birth["label"]
    # An event opens on its person's page.
    assert birth["person_id"] == taras["id"]
    page = {(t["kind"], t["label"]) for t in by_path["photos/parish-page.jpg"]["targets"]}
    assert ("person", "Ivanna Bilyk") in page
    assert any(kind == "source" and "Parish book" in label for kind, label in page)
    source = next(t for t in by_path["photos/parish-page.jpg"]["targets"] if t["kind"] == "source")
    assert source["person_id"] is None


async def test_one_missing_file_is_forgotten_with_its_links(owner, api_database, stores):
    await imported(owner, api_database, stores, family_with_missing_files())
    listed = await missing(owner)
    page = next(item for item in listed["items"] if item["path"] == "photos/parish-page.jpg")
    people_before = (await owner.ok("GET", "/api/people"))["total"]

    assert await owner.ok("DELETE", f"/api/missing-media/{page['id']}") == {"deleted": 1}

    after = await missing(owner)
    assert after["total"] == 2 and after["link_total"] == 2
    assert "photos/parish-page.jpg" not in {item["path"] for item in after["items"]}
    # Its links went with it: the file uploaded now lands nowhere.
    assert await attach(owner, "parish-page.jpg") == {
        "attached": 0,
        "unmatched": ["parish-page.jpg"],
        "undecided": [],
        "refused": [],
    }
    status, _code, _params = await owner.refused("DELETE", f"/api/missing-media/{page['id']}")
    assert status == 404
    # Only the entry goes; the people and the source it was shown with stay.
    assert (await owner.ok("GET", "/api/people"))["total"] == people_before
    sources = await owner.ok("GET", "/api/sources")
    assert any("Parish book" in item["title"] for item in sources["items"])


async def test_every_missing_file_is_forgotten_at_once(owner, api_database, stores):
    await imported(owner, api_database, stores, family_with_missing_files())

    assert await owner.ok("DELETE", "/api/missing-media") == {"deleted": 3}

    assert await missing(owner) == {"items": [], "total": 0, "link_total": 0}
    assert await owner.ok("DELETE", "/api/missing-media") == {"deleted": 0}


async def test_another_workspace_cannot_forget_the_missing_files(owner, api_database, stores):
    await imported(owner, api_database, stores, family_with_missing_files())
    (first, *_rest) = (await missing(owner))["items"]
    stranger = await member(api_database, "stranger")

    status, code, _params = await stranger.refused("DELETE", f"/api/missing-media/{first['id']}")
    assert (status, code) == (404, "missing_media.not_found")
    assert await stranger.ok("DELETE", "/api/missing-media") == {"deleted": 0}

    assert (await missing(owner))["total"] == 3


async def test_two_zips_at_once_take_turns_with_their_files_in_memory(
    owner, api_database, stores, monkeypatch
):
    # Three files each, in two turns.
    monkeypatch.setattr(attaching, "ZIP_CHUNK", 2)
    other = await member(api_database, "another")
    for each in (owner, other):
        await imported(each, api_database, stores, family_with_missing_files())
    one = photo(200, 200)
    files = {
        name: one for name in ("taras.jpg", "photos/birth-record.jpg", "photos/parish-page.jpg")
    }
    held = most = 0
    turns = []
    read, attach_read = packages.Package.read, attaching._attach

    def counted_read(package, *args) -> bytes:
        nonlocal held, most
        data = read(package, *args)
        held += len(data)
        most = max(most, held)
        return data

    async def counted_attach(pairs, workspace, *args):
        nonlocal held
        turns.append(workspace.workspace_id)
        # Time for the other request to read its own files, if it may.
        await anyio.sleep(0.2)
        try:
            return await attach_read(pairs, workspace, *args)
        finally:
            held -= sum(len(data) for _entries, _name, data in pairs)

    monkeypatch.setattr(packages.Package, "read", counted_read)
    monkeypatch.setattr(attaching, "_attach", counted_attach)
    answers = []

    async def send_zip(each) -> None:
        status, _headers, raw = await app_request_raw(
            "POST",
            "/api/missing-media/zip",
            body=zipped(files),
            content_type="application/zip",
            headers={"authorization": f"Bearer {each.token}"},
            client_host=each.host,
        )
        answers.append((status, json.loads(raw)["attached"]))

    # A running import keeps the read slot until its end; the ZIPs do not wait for it.
    with anyio.fail_after(30):
        async with packages.read_slot(), anyio.create_task_group() as group:
            group.start_soon(send_zip, owner)
            group.start_soon(send_zip, other)

    assert answers == [(200, 3), (200, 3)]
    assert most == 2 * len(one)
    first, second = dict.fromkeys(turns)
    assert turns == [first, second, first, second]
