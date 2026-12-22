"""A photo uploaded after the import gets everything it would have got inside the
import's ZIP; a record deleted since is no longer named by the missing files. Runs on
SQLite (FK on) and, with ``INATOR_TEST_POSTGRES_URL``, on PostgreSQL."""

from __future__ import annotations

import pytest

from tests.family_support import member
from tests.gedcom_roundtrip import export
from tests.gedcom_support import imported, lines, photo, zipped
from tests.test_missing_media import attach, family_with_missing_files, missing

pytestmark = pytest.mark.asyncio

FAMILY = lines(
    "0 @I1@ INDI", "1 NAME Olena /Kravets/", "1 SEX F",
    "1 OBJE @O1@", "2 _PRIM Y", "2 _POSITION 40 30 160 150", "2 TITL Olena at the well",
    "2 _CUSTOM kept with the link",
    "0 @I2@ INDI", "1 NAME Petro /Kravets/", "1 SEX M", "1 OBJE @O1@", "2 _PRIM Y",
    "0 @O1@ OBJE", "1 FILE C:\\Albums\\Kravets Family.jpg", "2 FORM jpg", "3 TYPE photo",
    "1 NOTE By the well.", "1 _KIND photo", "1 _DATE 1921", "1 _PLAC Poltava, Ukraine",
    "1 _SCANNER Epson",
).encode()  # fmt: skip


async def _shown(owner, version: str) -> dict:
    """What the archive and its export say of the people's photos, ids aside."""

    people = {}
    for item in (await owner.ok("GET", "/api/people"))["items"]:
        page = await owner.ok("GET", f"/api/people/{item['id']}")
        (media,) = page["media"]
        record = await owner.ok("GET", f"/api/media/{media['id']}")
        people[item["display_name"]] = {
            "portrait": bool(item["portrait_url"]),
            "crop": page["portrait"] and page["portrait"].get("crop"),
            "region": media["region"],
            **{key: record[key] for key in ("title", "description", "kind", "file_name")},
            "date": record["date"] and record["date"]["display"],
            "place": record["place"] and record["place"]["name"],
        }
    return {"people": people, "gedcom": _record_lines(await export(owner, version))}


def _record_lines(exported: bytes) -> list[str]:
    text = exported.decode("utf-8-sig")
    records = ["0 " + record.strip() for record in text.split("\n0 ")]
    return [record for record in records if record.startswith(("0 @I", "0 @O"))]


@pytest.mark.parametrize("version", ["5.5.1", "7.0"])
async def test_a_photo_added_later_equals_one_in_the_zip(owner, api_database, stores, version):
    picture = photo()
    together = zipped({"family.ged": FAMILY, "Albums/Kravets Family.jpg": picture})
    await imported(owner, api_database, stores, together, "family.zip")
    expected = await _shown(owner, version)
    assert all(shown["portrait"] for shown in expected["people"].values())
    assert "_CUSTOM kept with the link" in "".join(expected["gedcom"])

    later = await member(api_database, "later")
    await imported(later, api_database, stores, FAMILY)
    answer = await attach(later, "Kravets Family.jpg", picture)

    assert answer["attached"] == 1
    assert await _shown(later, version) == expected


async def test_a_portrait_chosen_meanwhile_stays(owner, api_database, stores):
    from tests.media_support import upload

    await imported(owner, api_database, stores, FAMILY)
    olena = next(
        item for item in (await owner.ok("GET", "/api/people"))["items"] if item["given"] == "Olena"
    )
    _status, own = await upload(owner, photo(300, 300), "own.jpg", person_id=olena["id"])
    await owner.ok(
        "PUT",
        f"/api/people/{olena['id']}/portrait",
        {"media_id": own["id"], "crop": {"x": 0.1, "y": 0.1, "w": 0.5, "h": 0.5}},
    )
    before = (await owner.ok("GET", f"/api/people/{olena['id']}"))["portrait"]
    files = set(_portrait_files(stores[0]))

    assert (await attach(owner, "Kravets Family.jpg"))["attached"] == 1

    page = await owner.ok("GET", f"/api/people/{olena['id']}")
    assert page["portrait"] == before
    assert len(page["media"]) == 2
    # Petro's new portrait is stored; the one cut for Olena and not needed is not left behind.
    assert len(set(_portrait_files(stores[0])) - files) == 1


def _portrait_files(store) -> list[str]:
    return [str(path) for path in store.root.rglob("*portrait*")]


async def test_photos_added_later_leave_the_undo_on(owner, api_database, stores):
    job = await imported(owner, api_database, stores, FAMILY)
    await attach(owner, "Kravets Family.jpg")

    undo = await owner.ok("GET", f"/api/imports/{job['id']}/undo")

    assert undo["available"], undo


@pytest.mark.parametrize("gone", ["person", "source", "event"])
async def test_a_missing_file_forgets_what_was_deleted(owner, api_database, stores, gone):
    await imported(owner, api_database, stores, family_with_missing_files())
    listed = await missing(owner)
    path = "photos/birth-record.jpg" if gone == "event" else "photos/parish-page.jpg"
    entry = next(item for item in listed["items"] if item["path"] == path)
    target = next(target for target in entry["targets"] if target["kind"] == gone)
    route = {"person": "people", "source": "sources", "event": "events"}[gone]

    await owner.ok("DELETE", f"/api/{route}/{target['id']}")

    after = await missing(owner)
    assert after["total"] == 3
    assert after["link_total"] == listed["link_total"] - 1
    kept = next(item for item in after["items"] if item["path"] == path)
    assert kept["links"] == len(kept["targets"]) == entry["links"] - 1
    assert target["id"] not in {item["id"] for item in kept["targets"]}


async def test_deleting_a_person_takes_their_own_events_off_the_missing_files(
    owner, api_database, stores
):
    await imported(owner, api_database, stores, family_with_missing_files())
    taras = next(
        item for item in (await owner.ok("GET", "/api/people"))["items"] if item["given"] == "Taras"
    )

    await owner.ok("DELETE", f"/api/people/{taras['id']}")

    after = await missing(owner)
    # Taras's photo and his birth record still wait, shown with nobody.
    assert after["total"] == 3
    assert after["link_total"] == 2
    assert {item["path"]: item["links"] for item in after["items"]} == {
        "C:\\Albums\\Bilyk\\taras.jpg": 0,
        "photos/birth-record.jpg": 0,
        "photos/parish-page.jpg": 2,
    }
