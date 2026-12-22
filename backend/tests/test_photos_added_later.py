"""A photo uploaded after the import gets everything it would have got inside the
import's ZIP; a record deleted since is no longer named by the missing files. Runs on
SQLite (FK on) and, with ``INATOR_TEST_POSTGRES_URL``, on PostgreSQL."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from db.models import GedcomRecord, MissingMedia
from tests.family_support import member
from tests.gedcom_roundtrip import export, workspace_of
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
    "2 MAP", "3 LATI N49.59", "3 LONG E34.55",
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


def _shared(name: str, xref: str) -> bytes:
    """An import that names ``both.jpg`` on a source, with pointers of its own."""

    return lines(
        "0 @S1@ SOUR", f"1 TITL Book {name}", f"1 OBJE {xref}", f"2 _LINK {name}",
        f"0 {xref} OBJE", "1 FILE both.jpg", "2 FORM jpg", f"1 _FROM {name}", "2 _BOOK @S1@",
        f"1 NOTE Album {name}", f"2 {'_SEEN' if name == 'two' else '_PAGE'} {name}",
    ).encode()  # fmt: skip


@pytest.mark.parametrize("version", ["5.5.1", "7.0"])
async def test_a_photo_two_imports_name_keeps_the_lines_of_the_first(
    owner, api_database, stores, version
):
    """The second's lines point into its own file: they are not written on the first's."""

    await imported(owner, api_database, stores, _shared("one", "@O1@"))
    await imported(owner, api_database, stores, _shared("two", "@O2@"))
    # One source shown by both, as after a merge.
    async with api_database.session_factory() as db:
        first, second = (
            await db.execute(select(MissingMedia).order_by(MissingMedia.created_at))
        ).scalars()
        second.links = [*second.links, {**second.links[0], "id": first.links[0]["id"]}]
        await db.commit()

    assert (await attach(owner, "both.jpg"))["attached"] == 1

    text = (await export(owner, version)).decode("utf-8")
    (record,) = [row for row in text.split("\n0 ") if " OBJE" in row.split("\n")[0]]
    assert "_FROM one" in record and "_FROM two" not in record
    assert "_PAGE one" in record and "_SEEN two" not in record
    one, two = (
        next(row for row in text.split("\n0 ") if f"Book {name}" in row) for name in ("one", "two")
    )
    assert "_LINK one" in one and "_LINK two" not in one
    assert "_LINK two" in two


async def test_a_photo_two_records_name_keeps_the_lines_of_both(owner, api_database, stores):
    # Both point to one shared note besides: its own line comes once, as its text does.
    text = lines(
        "0 @N1@ NOTE From the attic", "1 _TOLD 1988",
        "0 @S1@ SOUR", "1 TITL Book", "1 OBJE @O1@", "1 OBJE @O2@", "2 _LINK second",
        "0 @O1@ OBJE", "1 FILE both.jpg", "2 FORM jpg", "1 NOTE First", "2 _SEEN 2019", "1 NOTE @N1@",
        "0 @O2@ OBJE", "1 FILE both.jpg", "2 FORM jpg", "1 NOTE Second", "2 _SEEN 2020",
        "1 NOTE @N1@",
        "1 _BOX 7",
    )  # fmt: skip
    await imported(owner, api_database, stores, text.encode())

    assert (await attach(owner, "both.jpg"))["attached"] == 1

    exported = (await export(owner, "5.5.1")).decode("utf-8")
    assert exported.count(" OBJE\n1 FILE") == 1
    for line in ("_SEEN 2019", "_SEEN 2020", "_TOLD 1988", "_BOX 7", "_LINK second", "Second"):
        assert exported.count(line) == 1, line


async def test_a_long_pointer_comes_back_for_a_photo_added_later(owner, api_database, stores):
    xref = "@" + "O" * 70 + "@"
    together = _shared("one", xref)
    await imported(
        owner, api_database, stores, zipped({"f.ged": together, "both.jpg": photo()}), "f.zip"
    )
    later = await member(api_database, "later")
    await imported(later, api_database, stores, together)
    assert (await attach(later, "both.jpg", photo()))["attached"] == 1
    kept = []
    for who in (owner, later):
        async with api_database.session_factory() as db:
            kept.append(
                (
                    await db.execute(
                        select(GedcomRecord.xref, GedcomRecord.data).where(
                            GedcomRecord.workspace_id == await workspace_of(who),
                            GedcomRecord.kind == "media",
                        )
                    )
                ).all()
            )
    assert kept[0] == kept[1]
    assert kept[1][0].data["orig"]["xref"] == xref


def _portrait_files(store) -> list[str]:
    return [str(path) for path in store.root.rglob("*portrait*")]


async def test_photos_added_later_leave_the_undo_on(owner, api_database, stores):
    job = await imported(owner, api_database, stores, FAMILY)
    await attach(owner, "Kravets Family.jpg")

    undo = await owner.ok("GET", f"/api/imports/{job['id']}/undo")

    assert undo["available"], undo


async def stored_links(api_database) -> set[tuple[str, str]]:
    """What the rows themselves still name, not what the list shows of them."""

    async with api_database.session_factory() as db:
        rows = (await db.execute(select(MissingMedia.links))).scalars()
        return {(link["target"], link["id"]) for links in rows for link in links}


async def test_a_place_cleared_since_takes_the_coordinates_of_the_next_photo(
    owner, api_database, stores
):
    from tests.gedcom_support import run_worker

    place = await owner.ok("POST", "/api/places", {"names": [{"name": "Lone hill"}]})
    route = f"/api/places/{place['id']}"
    record = "0 @O{0}@ OBJE\n1 FILE {0}.jpg\n1 _PLAC Lone hill\n2 MAP\n3 LATI N4{0}\n3 LONG E30"
    text = lines(
        "0 @I1@ INDI", "1 NAME Olena /Kravets/", *(f"1 OBJE @O{n}@" for n in range(1, 5)),
        *(record.format(n) for n in range(1, 5)),
    )  # fmt: skip
    # The first photo is in the import's ZIP: the import itself gives the place coordinates.
    job = await imported(
        owner, api_database, stores, zipped({"f.ged": text.encode(), "1.jpg": photo()}), "f.zip"
    )
    assert (await owner.ok("GET", route))["latitude"] == 41
    for number in (2, 3):
        await owner.ok("PATCH", route, {"latitude": None, "longitude": None})
        assert (await attach(owner, f"{number}.jpg"))["attached"] == 1
        assert (await owner.ok("GET", route))["latitude"] == 40 + number
    # Nothing to give any more: the place has its own.
    assert (await attach(owner, "4.jpg"))["attached"] == 1
    assert (await owner.ok("GET", route))["latitude"] == 43

    await owner.ok("POST", f"/api/imports/{job['id']}/undo")
    await run_worker(api_database, stores[1], stores[0])

    assert (await owner.ok("GET", route))["latitude"] is None


async def test_the_undo_removes_a_place_of_the_import_a_later_photo_filled(
    owner, api_database, stores
):
    from tests.gedcom_support import run_worker

    text = FAMILY.replace(b"Poltava, Ukraine", b"Lone hill").replace(
        b"1 SEX F\n", b"1 SEX F\n1 BIRT\n2 PLAC Lone hill\n"
    )
    job = await imported(owner, api_database, stores, text)
    (place,) = (await owner.ok("GET", "/api/places"))["items"]
    await attach(owner, "Kravets Family.jpg")
    assert (await owner.ok("GET", f"/api/places/{place['id']}"))["latitude"] == 49.59

    await owner.ok("POST", f"/api/imports/{job['id']}/undo")
    await run_worker(api_database, stores[1], stores[0])

    assert (await owner.ok("GET", "/api/places"))["items"] == []


async def test_the_undo_takes_back_what_a_photo_added_later_gave_a_place(
    owner, api_database, stores
):
    from tests.gedcom_support import run_worker

    # A place the archive had before, without coordinates.
    place = await owner.ok("POST", "/api/places", {"names": [{"name": "Lone hill"}]})
    text = FAMILY.replace(b"Poltava, Ukraine", b"Lone hill")
    job = await imported(owner, api_database, stores, text)
    await attach(owner, "Kravets Family.jpg")
    route = f"/api/places/{place['id']}"
    assert (await owner.ok("GET", route))["latitude"] == 49.59

    await owner.ok("POST", f"/api/imports/{job['id']}/undo")
    await run_worker(api_database, stores[1], stores[0])

    assert (await owner.ok("GET", route))["latitude"] is None
    assert (await owner.ok("GET", "/api/media"))["total"] == 0


@pytest.mark.parametrize("gone", ["person", "source", "event", "family"])
async def test_a_missing_file_forgets_what_was_deleted(owner, api_database, stores, gone):
    couple = "0 @F1@ FAM\n1 HUSB @I1@\n1 WIFE @I2@\n1 OBJE @M3@\n0 TRLR\n"
    text = family_with_missing_files().decode().replace("0 TRLR\n", couple)
    await imported(owner, api_database, stores, text.encode())
    listed = await missing(owner)
    path = "photos/birth-record.jpg" if gone == "event" else "photos/parish-page.jpg"
    entry = next(item for item in listed["items"] if item["path"] == path)
    target = next(target for target in entry["targets"] if target["kind"] == gone)
    assert (gone, target["id"]) in await stored_links(api_database)
    route = {"person": "people", "source": "sources", "event": "events", "family": "families"}[gone]

    await owner.ok("DELETE", f"/api/{route}/{target['id']}")

    after = await missing(owner)
    assert after["total"] == 3
    assert after["link_total"] == listed["link_total"] - 1
    kept = next(item for item in after["items"] if item["path"] == path)
    assert kept["links"] == len(kept["targets"]) == entry["links"] - 1
    assert target["id"] not in {item["id"] for item in kept["targets"]}
    assert (gone, target["id"]) not in await stored_links(api_database)


async def test_a_family_that_goes_with_its_last_child_is_forgotten(owner, api_database, stores):
    text = lines(
        "0 @I1@ INDI", "1 NAME Taras /Bilyk/", "1 FAMC @F1@",
        "0 @F1@ FAM", "1 CHIL @I1@", "1 OBJE", "2 FILE children.jpg",
    )  # fmt: skip
    await imported(owner, api_database, stores, text.encode())
    ((kind, family),) = await stored_links(api_database)
    assert kind == "family"
    (taras,) = (await owner.ok("GET", "/api/people"))["items"]

    await owner.ok("DELETE", f"/api/families/{family}/children/{taras['id']}")

    assert await stored_links(api_database) == set()
    assert (await missing(owner))["total"] == 1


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
