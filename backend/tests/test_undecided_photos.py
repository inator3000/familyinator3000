"""One photo, several missing files with its name: nothing is attached until a member says
whose it is. Runs on SQLite (FK on) and, with ``INATOR_TEST_POSTGRES_URL``, on
PostgreSQL."""

from __future__ import annotations

import json
from uuid import uuid4

import pytest

from tests.app_http import app_request_raw
from tests.family_support import member
from tests.gedcom_support import imported, lines, photo, zipped
from tests.media_support import multipart
from tests.test_missing_media import attach, missing

pytestmark = pytest.mark.asyncio

ADAM, EVA = "C:\\Photos\\One\\portrait.jpg", "C:\\Photos\\Two\\portrait.jpg"
FAMILY = lines(
    "0 @I1@ INDI", "1 NAME Adam /Kravets/", "1 OBJE", "2 FILE " + ADAM, "2 TITL Adam in 1920",
    "2 NOTE By the studio in Poltava",
    "2 _PRIM Y",
    "0 @I2@ INDI", "1 NAME Eva /Kravets/", "1 OBJE", "2 FILE " + EVA, "2 TITL Eva in 1950",
    "2 _PRIM Y",
    "0 @I3@ INDI", "1 NAME Taras /Kravets/", "1 OBJE", "2 FILE photos/two/PORTRAIT.jpg",
    "1 OBJE", "2 FILE " + EVA,
).encode()  # fmt: skip


async def upload_to(owner, entry_id: str, name: str, data: bytes) -> tuple[int, dict]:
    body, kind = multipart([(data, name)], {"entry_id": entry_id}, "image/jpeg")
    status, _headers, raw = await app_request_raw(
        "POST",
        "/api/missing-media/files",
        body=body,
        content_type=kind,
        headers={"authorization": f"Bearer {owner.token}"},
        client_host=owner.host,
    )
    return status, json.loads(raw)


async def attach_zip(owner, members: dict[str, bytes]) -> dict:
    status, _headers, raw = await app_request_raw(
        "POST",
        "/api/missing-media/zip",
        body=zipped(members),
        content_type="application/zip",
        headers={"authorization": f"Bearer {owner.token}"},
        client_host=owner.host,
    )
    assert status == 200, raw
    return json.loads(raw)


async def undecided(owner) -> dict:
    return await owner.ok("GET", "/api/missing-media/undecided")


async def shown(owner) -> dict[str, list[str]]:
    """The titles of each person's photos, and whether one is their portrait."""

    out = {}
    for item in (await owner.ok("GET", "/api/people"))["items"]:
        page = await owner.ok("GET", f"/api/people/{item['id']}")
        titles = sorted(media["title"] for media in page["media"])
        out[item["given"]] = titles + (["(portrait)"] if item["portrait_url"] else [])
    return out


async def paths(owner) -> list[str]:
    return sorted(item["path"] for item in (await missing(owner))["items"])


async def choices(owner) -> dict[str, dict]:
    """The paths offered for the one waiting name, by path."""

    (name,) = (await undecided(owner))["names"]
    return {choice["path"]: choice for choice in name["choices"]}


NOBODY = {"Adam": [], "Eva": [], "Taras": []}


async def test_a_name_with_several_paths_attaches_nothing_and_asks(owner, api_database, stores):
    await imported(owner, api_database, stores, FAMILY)
    before = await paths(owner)

    answer = await attach(owner, "portrait.jpg")

    assert answer == {
        "attached": 0, "unmatched": [], "refused": [], "undecided": ["portrait.jpg"],
    }  # fmt: skip
    assert await shown(owner) == NOBODY
    assert await paths(owner) == before
    asked = await undecided(owner)
    assert asked["total"] == 1
    assert asked["photos"][0]["name"] == "portrait.jpg"
    assert asked["photos"][0]["preview_url"]
    offered = await choices(owner)
    # Three different paths; the two entries with Eva's path are one choice.
    assert set(offered) == {ADAM, EVA, "photos/two/PORTRAIT.jpg"}
    assert [target["label"] for target in offered[ADAM]["targets"]] == ["Adam Kravets"]
    assert [target["label"] for target in offered[EVA]["targets"]] == [
        "Eva Kravets", "Taras Kravets",
    ]  # fmt: skip


async def test_the_chosen_one_gets_what_the_import_would_have_given(owner, api_database, stores):
    job = await imported(owner, api_database, stores, FAMILY)
    await attach(owner, "portrait.jpg")
    (waiting,) = (await undecided(owner))["photos"]
    entry = (await choices(owner))[EVA]["entry_id"]

    done = await owner.ok(
        "POST", f"/api/missing-media/undecided/{waiting['id']}", {"entry_ids": [entry]}
    )

    # Both entries with Eva's path.
    assert done == {"attached": 2}
    assert await shown(owner) == {
        "Adam": [], "Eva": ["Eva in 1950", "(portrait)"], "Taras": ["Eva in 1950"],
    }  # fmt: skip
    assert await paths(owner) == [ADAM, "photos/two/PORTRAIT.jpg"]
    assert (await undecided(owner))["total"] == 0
    assert (await owner.ok("GET", f"/api/imports/{job['id']}/undo"))["available"]


async def test_the_note_of_the_record_comes_with_the_choice(owner, api_database, stores):
    await imported(owner, api_database, stores, FAMILY)
    await attach(owner, "portrait.jpg")
    (waiting,) = (await undecided(owner))["photos"]
    entry = (await choices(owner))[ADAM]["entry_id"]
    await owner.ok("POST", f"/api/missing-media/undecided/{waiting['id']}", {"entry_ids": [entry]})
    chosen = await owner.ok("GET", f"/api/media/{waiting['id']}")
    assert chosen["description"] == "By the studio in Poltava"


async def test_one_photo_can_be_several_of_them(owner, api_database, stores):
    await imported(owner, api_database, stores, FAMILY)
    await attach(owner, "portrait.jpg")
    (waiting,) = (await undecided(owner))["photos"]
    offered = await choices(owner)

    await owner.ok(
        "POST",
        f"/api/missing-media/undecided/{waiting['id']}",
        {"entry_ids": [offered[ADAM]["entry_id"], offered[EVA]["entry_id"]]},
    )

    assert await paths(owner) == ["photos/two/PORTRAIT.jpg"]
    found = await shown(owner)
    assert {name: len(titles) for name, titles in found.items()} == {
        "Adam": 2, "Eva": 2, "Taras": 1,
    }  # fmt: skip
    assert (await owner.ok("GET", "/api/media"))["total"] == 1


async def test_none_of_them_leaves_an_ordinary_photo(owner, api_database, stores):
    await imported(owner, api_database, stores, FAMILY)
    before = await paths(owner)
    await attach(owner, "portrait.jpg")
    (waiting,) = (await undecided(owner))["photos"]
    route = f"/api/missing-media/undecided/{waiting['id']}"

    assert await owner.ok("POST", route, {"entry_ids": []}) == {"attached": 0}

    assert await undecided(owner) == {"photos": [], "total": 0, "names": []}
    assert await paths(owner) == before
    assert (await owner.ok("GET", f"/api/media/{waiting['id']}"))["links"] == []
    status, code, _params = await owner.refused("POST", route, {"entry_ids": []})
    assert (status, code) == (404, "missing_media.not_waiting")


async def test_a_choice_someone_else_made_meanwhile_is_refused(owner, api_database, stores):
    await imported(owner, api_database, stores, FAMILY)
    await attach(owner, "portrait.jpg")
    (waiting,) = (await undecided(owner))["photos"]
    entry = (await choices(owner))[ADAM]["entry_id"]
    await owner.ok("DELETE", f"/api/missing-media/{entry}")

    status, code, _params = await owner.refused(
        "POST", f"/api/missing-media/undecided/{waiting['id']}", {"entry_ids": [entry]}
    )

    assert (status, code) == (404, "missing_media.not_found")
    assert (await undecided(owner))["total"] == 1
    assert await shown(owner) == NOBODY


async def test_what_was_done_with_the_photo_meanwhile_stays(owner, api_database, stores):
    """Renamed, described and linked to Adam by hand while it waited."""

    await imported(owner, api_database, stores, FAMILY)
    await attach(owner, "portrait.jpg")
    (waiting,) = (await undecided(owner))["photos"]
    route = f"/api/media/{waiting['id']}"
    adam = next(
        row for row in (await owner.ok("GET", "/api/people"))["items"] if row["given"] == "Adam"
    )
    await owner.ok("PATCH", route, {"title": "Grandfather", "description": "From the attic"})
    linked = await owner.ok("POST", f"{route}/links", {"person_id": adam["id"]})
    entry = (await choices(owner))[ADAM]["entry_id"]

    await owner.ok("POST", f"/api/missing-media/undecided/{waiting['id']}", {"entry_ids": [entry]})

    photo_ = await owner.ok("GET", route)
    assert (photo_["title"], photo_["description"]) == ("Grandfather", "From the attic")
    assert [link["id"] for link in photo_["links"]] == [link["id"] for link in linked["links"]]
    assert await shown(owner) == NOBODY | {"Adam": ["Grandfather", "(portrait)"]}


async def test_a_photo_form_opened_before_the_choice_does_not_write_over_it(
    owner, api_database, stores
):
    """The choice fills in the title the photo's form shows; it is no edit by hand, so the
    import can still be undone."""

    job = await imported(owner, api_database, stores, FAMILY)
    await attach(owner, "portrait.jpg")
    (waiting,) = (await undecided(owner))["photos"]
    route = f"/api/media/{waiting['id']}"
    opened = await owner.ok("GET", route)
    entry = (await choices(owner))[EVA]["entry_id"]
    await owner.ok("POST", f"/api/missing-media/undecided/{waiting['id']}", {"entry_ids": [entry]})

    status, code, params = await owner.refused(
        "PATCH", route, {"title": "Portrait of a lady", "seen_version": opened["version"]}
    )
    assert (status, code, params["changed_by_you"]) == (409, "record_changed", True)
    assert (await owner.ok("GET", route))["title"] == "Eva in 1950"
    assert (await owner.ok("GET", f"/api/imports/{job['id']}/undo"))["available"]


async def test_an_import_resumed_after_a_stop_stores_each_waiting_photo_once(
    owner, api_database, stores, monkeypatch
):
    from app.application.imports import runner, writer
    from tests.gedcom_support import run_worker, upload

    monkeypatch.setattr(writer, "MEDIA_CHUNK", 1)
    files = {"a/portrait.jpg": photo(200, 200), "b/portrait.jpg": photo(210, 200)}
    status, job = await upload(owner, zipped({"family.ged": FAMILY, **files}), "family.zip")
    assert status == 201, job
    await owner.ok("POST", f"/api/imports/{job['id']}/start")
    original, calls = writer.Writer._store_waiting, []

    async def stops_once(self, batch):
        calls.append(len(batch))
        if len(calls) == 2:
            raise RuntimeError("the server stopped")
        await original(self, batch)

    monkeypatch.setattr(writer.Writer, "_store_waiting", stops_once)
    monkeypatch.setattr(runner.QUEUE, "backoff", lambda _attempts: 0.0)
    await run_worker(api_database, stores[1], stores[0])

    # The first, the second that stopped, and after the restart the second alone.
    assert calls == [1, 1, 1]
    assert (await owner.ok("GET", f"/api/imports/{job['id']}"))["status"] == "done"
    assert sorted(row["file_name"] for row in (await undecided(owner))["photos"]) == [
        "portrait.jpg", "portrait.jpg",
    ]  # fmt: skip
    assert (await owner.ok("GET", "/api/media"))["total"] == 2


async def test_the_same_photo_sent_twice_waits_once(owner, api_database, stores):
    await imported(owner, api_database, stores, FAMILY)
    await attach(owner, "portrait.jpg", photo(200, 200))
    await attach(owner, "Portrait.jpg", photo(200, 200))
    await attach(owner, "portrait.jpg", photo(300, 200))
    assert (await undecided(owner))["total"] == 2
    assert (await owner.ok("GET", "/api/media"))["total"] == 2


async def test_nothing_is_asked_once_the_missing_files_are_gone(owner, api_database, stores):
    await imported(owner, api_database, stores, FAMILY)
    await attach(owner, "portrait.jpg")
    await owner.ok("DELETE", "/api/missing-media")
    assert await undecided(owner) == {"photos": [], "total": 0, "names": []}


async def test_a_photo_sent_to_one_entry_needs_no_name(owner, api_database, stores):
    await imported(owner, api_database, stores, FAMILY)
    adam = next(item for item in (await missing(owner))["items"] if item["path"] == ADAM)

    status, answer = await upload_to(owner, adam["id"], "IMG_2041.jpeg", photo())

    assert (status, answer["attached"], answer["undecided"]) == (200, 1, [])
    assert await shown(owner) == NOBODY | {"Adam": ["Adam in 1920", "(portrait)"]}
    assert ADAM not in await paths(owner)
    status, answer = await upload_to(owner, adam["id"], "IMG_2041.jpeg", photo())
    assert (status, answer["detail"]["code"]) == (404, "missing_media.not_found")


async def test_the_same_folder_on_two_drives_is_two_paths(owner, api_database, stores):
    text = lines(
        "0 @I1@ INDI", "1 NAME Adam /Kravets/", "1 OBJE", "2 FILE C:\\Photos\\1.jpg",
        "0 @I2@ INDI", "1 NAME Eva /Kravets/", "1 OBJE", "2 FILE D:\\Photos\\1.jpg",
    )  # fmt: skip
    archive = zipped({"family.ged": text.encode(), "Photos/1.jpg": photo()})
    await imported(owner, api_database, stores, archive, "family.zip")
    assert await shown(owner) == {"Adam": [], "Eva": []}
    assert set(await choices(owner)) == {"C:\\Photos\\1.jpg", "D:\\Photos\\1.jpg"}


async def test_entries_with_one_path_share_the_photo(owner, api_database, stores):
    text = lines(
        "0 @I1@ INDI", "1 NAME Adam /Kravets/", "1 OBJE", "2 FILE C:\\Photos\\both.jpg",
        "0 @I2@ INDI", "1 NAME Eva /Kravets/", "1 OBJE", "2 FILE c:/photos/Both.jpg",
    )  # fmt: skip
    await imported(owner, api_database, stores, text.encode())
    assert (await attach(owner, "both.jpg"))["attached"] == 1
    assert await shown(owner) == {"Adam": ["both"], "Eva": ["both"]}


@pytest.mark.parametrize("later", [False, True], ids=["in the import", "added later"])
async def test_a_zip_goes_by_the_path(owner, api_database, stores, later):
    """Adam's photo is in the ZIP and Eva's is not: she does not get his."""

    files = {"One/portrait.jpg": photo()}
    if later:
        await imported(owner, api_database, stores, FAMILY)
        assert (await attach_zip(owner, files))["attached"] == 1
    else:
        job = await imported(
            owner, api_database, stores, zipped({"family.ged": FAMILY, **files}), "family.zip"
        )
        assert (job["preview"]["media"]["present"], job["preview"]["media"]["missing"]) == (1, 3)
        assert job["preview"]["media"]["undecided"] == 0
    assert await shown(owner) == NOBODY | {"Adam": ["Adam in 1920", "(portrait)"]}
    assert (await undecided(owner))["total"] == 0

    # The same ZIP again: Adam's file is his, so it is nobody else's.
    assert (await attach_zip(owner, files))["attached"] == 0
    assert (await undecided(owner))["total"] == 0
    assert (await shown(owner))["Eva"] == []


@pytest.mark.parametrize("later", [False, True], ids=["in the import", "added later"])
async def test_a_bare_name_in_a_zip_is_asked_about(owner, api_database, stores, later):
    files = {"portrait.jpg": photo()}
    if later:
        await imported(owner, api_database, stores, FAMILY)
        assert (await attach_zip(owner, files))["undecided"] == ["portrait.jpg"]
    else:
        job = await imported(
            owner, api_database, stores, zipped({"family.ged": FAMILY, **files}), "family.zip"
        )
        assert job["preview"]["media"]["undecided"] == 1
        assert job["result"]["undecided_media"] == 1
        assert (await owner.ok("GET", f"/api/imports/{job['id']}/undo"))["available"]
    assert await shown(owner) == NOBODY
    (waiting,) = (await undecided(owner))["photos"]
    entry = (await choices(owner))[ADAM]["entry_id"]

    await owner.ok("POST", f"/api/missing-media/undecided/{waiting['id']}", {"entry_ids": [entry]})

    assert await shown(owner) == NOBODY | {"Adam": ["Adam in 1920", "(portrait)"]}


async def test_a_bare_name_only_one_path_has_is_attached(owner, api_database, stores):
    text = lines("0 @I1@ INDI", "1 NAME Adam /Kravets/", "1 OBJE", "2 FILE " + ADAM).encode()
    await imported(
        owner, api_database, stores, zipped({"f.ged": text, "x/portrait.jpg": photo()}), "f.zip"
    )
    assert await shown(owner) == {"Adam": ["portrait"]}


async def test_undoing_the_import_takes_its_waiting_photos(owner, api_database, stores):
    from tests.gedcom_support import run_worker

    archive = zipped({"family.ged": FAMILY, "portrait.jpg": photo()})
    job = await imported(owner, api_database, stores, archive, "family.zip")
    await owner.ok("POST", f"/api/imports/{job['id']}/undo")
    await run_worker(api_database, stores[1], stores[0])
    assert (await owner.ok("GET", "/api/media"))["total"] == 0


async def test_another_archive_cannot_see_or_place_the_photo(owner, api_database, stores):
    await imported(owner, api_database, stores, FAMILY)
    await attach(owner, "portrait.jpg")
    (waiting,) = (await undecided(owner))["photos"]
    entry = (await choices(owner))[ADAM]["entry_id"]
    stranger = await member(api_database, "stranger")
    await imported(stranger, api_database, stores, FAMILY)

    assert (await undecided(stranger))["total"] == 0
    route = "/api/missing-media/undecided/"
    foreign = await stranger.refused("POST", route + waiting["id"], {"entry_ids": [entry]})
    unknown = await stranger.refused("POST", route + str(uuid4()), {"entry_ids": [entry]})
    assert foreign == unknown
    status, answer = await upload_to(stranger, entry, "portrait.jpg", photo())
    assert (status, answer["detail"]["code"]) == (404, "missing_media.not_found")
    assert await shown(owner) == NOBODY


@pytest.mark.parametrize("repeat", [True, False])
async def test_retry_of_an_assigned_file_needs_a_choice(owner, api_database, stores, repeat):
    text = lines(
        "0 @I1@ INDI", "1 NAME Adam", "1 OBJE", "2 FILE " + ADAM,
        "0 @I2@ INDI", "1 NAME Eva", "1 OBJE", "2 FILE " + EVA,
    )  # fmt: skip
    await imported(owner, api_database, stores, text.encode())
    eva = next(item for item in (await missing(owner))["items"] if item["path"] == EVA)
    data = photo()
    assert (await upload_to(owner, eva["id"], "portrait.jpg", data))[0] == 200
    reply = await attach(owner, "portrait.jpg", data if repeat else photo(240, 320))
    if repeat:
        assert reply["undecided"] == ["portrait.jpg"]
        assert not (await shown(owner))["Adam"]
        assert set(await choices(owner)) == {ADAM}
        (waiting,) = (await undecided(owner))["photos"]
        await owner.ok(
            "POST",
            f"/api/missing-media/undecided/{waiting['id']}",
            {"entry_ids": [(await choices(owner))[ADAM]["entry_id"]]},
        )
    else:
        assert reply["attached"] == 1
    assert (await shown(owner))["Adam"]


@pytest.mark.parametrize("previous", ["Two/other.jpg", ADAM])
async def test_same_bytes_auto_attach_unless_another_path_matches_the_name(
    owner, api_database, stores, previous
):
    earlier = lines("0 @I@ INDI", "1 NAME Eva", "1 OBJE", "2 FILE " + previous)
    await imported(owner, api_database, stores, earlier.encode())
    (eva,) = (await missing(owner))["items"]
    data = photo()
    assert (await upload_to(owner, eva["id"], previous.split("/")[-1], data))[0] == 200

    later = lines("0 @I@ INDI", "1 NAME Adam", "1 OBJE", "2 FILE " + ADAM)
    await imported(owner, api_database, stores, later.encode())
    assert (await attach(owner, "portrait.jpg", data))["attached"] == 1
    assert (await shown(owner))["Adam"]
