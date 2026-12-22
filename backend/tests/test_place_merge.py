"""Merging a place into another keeps everything it held: its note, its position on the
map, its photos and its old links; the preview says beforehand what a merge would do."""

from __future__ import annotations

import pytest

from tests.family_support import Member, member, name
from tests.media_support import image_bytes, upload
from tests.test_person_merge import file_store  # noqa: F401
from tests.test_places import event_at, inside, named, place

pytestmark = pytest.mark.asyncio

# When a row was written, and the version its form goes by.
MOMENTS = {"updated_at", "version"}
HERE, THERE = {"latitude": 50.02, "longitude": 33.94}, {"latitude": 49.59, "longitude": 34.55}


async def merge(alice: Member, source: dict, target: dict, *, preview: bool = False) -> dict:
    route = "merge-preview" if preview else "merge"
    return await alice.ok("POST", f"/api/places/{source['id']}/{route}", {"into": target["id"]})


def position(record: dict) -> dict:
    return {"latitude": record["latitude"], "longitude": record["longitude"]}


async def test_the_note_and_the_coordinates_pass_to_a_place_without_them(api_database):
    alice = await member(api_database, "alice")
    old = await place(alice, "Sorochyntsi", note="The fair since 1720", **HERE)
    new = await place(alice, "Velyki Sorochyntsi")
    merged = await merge(alice, old, new)
    assert (merged["note"], position(merged)) == ("The fair since 1720", HERE)
    assert (merged["note_result"], merged["coordinates_result"]) == ("taken", "taken")
    page = await alice.ok("GET", f"/api/places/{new['id']}")
    assert (page["note"], position(page)) == ("The fair since 1720", HERE)


async def test_two_notes_are_joined_and_the_same_one_is_kept_once(api_database):
    alice = await member(api_database, "alice")
    first = await place(alice, "Poltava", note="Burnt in 1709")
    second = await place(alice, "Poltava", note="A fair every July")
    third = await place(alice, "Poltava", note="A fair every July")
    joined = await merge(alice, first, second)
    assert joined["note"] == "A fair every July\n\nBurnt in 1709"
    assert joined["note_result"] == "joined"
    again = await place(alice, "Poltava", note="A fair every July")
    assert (await merge(alice, again, third))["note"] == "A fair every July"


@pytest.mark.parametrize(
    ("theirs", "result"),
    [(THERE, "conflict"), (HERE, "same"), ({}, "kept")],
    ids=["different", "the same", "none to give"],
)
async def test_the_place_that_stays_keeps_its_own_coordinates(api_database, theirs, result):
    alice = await member(api_database, "alice")
    source, target = await place(alice, "Gone", **theirs), await place(alice, "Stays", **HERE)
    merged = await merge(alice, source, target)
    assert (position(merged), merged["coordinates_result"]) == (HERE, result)


async def test_an_old_link_opens_the_place_that_stays(api_database):
    alice = await member(api_database, "alice")
    first, second, third = [await place(alice, text) for text in ("One", "Two", "Three")]
    ivan = await alice.person(name("Іван", "Коваленко"))
    await event_at(alice, ivan["id"], first["id"], "1900")
    await merge(alice, first, second)
    # The survivor merged too: both old links follow it.
    await merge(alice, second, third)
    for gone in (first, second):
        assert (await alice.ok("GET", f"/api/places/{gone['id']}"))["id"] == third["id"]
        assert (await alice.ok("GET", "/api/timeline", place_id=gone["id"]))["total"] == 1
    # Nothing is left to open once the last one is deleted.
    lonely = await place(alice, "Lonely")
    last = await place(alice, "Last")
    await merge(alice, lonely, last)
    await alice.ok("DELETE", f"/api/places/{last['id']}")
    status, code, _params = await alice.refused("GET", f"/api/places/{lonely['id']}")
    assert (status, code) == (404, "place.not_found")


async def test_photos_follow_an_old_link(api_database, file_store):  # noqa: F811
    alice = await member(api_database, "alice")
    old, new = await place(alice, "Old"), await place(alice, "New")
    status, media = await upload(
        alice, image_bytes(), "church.png", kind="photo", place_id=old["id"]
    )
    assert status == 201, media
    assert (await merge(alice, old, new))["moved_media"] == 1
    for place_id in (old["id"], new["id"]):
        found = await alice.ok("GET", "/api/media", place_id=place_id)
        assert [item["id"] for item in found["items"]] == [media["id"]]


async def test_the_preview_says_what_the_merge_does_and_changes_nothing(api_database):
    alice = await member(api_database, "alice")
    region = await place(alice, "Poltava oblast", type="region")
    uyezd = await place(alice, "Myrhorod uyezd", type="district")
    target = await place(alice, "Sorochyntsi", parents=[inside(region)], note="Kept", **HERE)
    source = await place(
        alice,
        "Sorochyntsi",
        named("Сорочинці", None, "uk"),
        parents=[inside(region), inside(uyezd, "TO 1923"), inside(target, "FROM 1950")],
        note="Moves",
        **THERE,
    )
    await place(alice, "Church", type="building", parents=[inside(source)])
    ivan = await alice.person(name("Іван", "Коваленко"))
    await event_at(alice, ivan["id"], source["id"], "1900")
    before = [await alice.ok("GET", f"/api/places/{row['id']}") for row in (source, target)]

    preview = await merge(alice, source, target, preview=True)
    after = [await alice.ok("GET", f"/api/places/{row['id']}") for row in (source, target)]
    assert after == before
    done = await merge(alice, source, target)

    def told(answer):
        """The answer without when its rows were written."""

        if isinstance(answer, dict):
            return {key: told(value) for key, value in answer.items() if key not in MOMENTS}
        return [told(value) for value in answer] if isinstance(answer, list) else answer

    assert told(preview) == told(done)
    assert {
        key: preview[key]
        for key in (
            "moved_names",
            "moved_parents",
            "moved_children",
            "moved_events",
            "kept_once",
            "note_result",
            "coordinates_result",
        )
    } == {
        "moved_names": 1,
        "moved_parents": 1,
        "moved_children": 1,
        "moved_events": 1,
        # «Sorochyntsi» and the region: both places had them.
        "kept_once": 2,
        "note_result": "joined",
        "coordinates_result": "conflict",
    }


async def test_a_place_inside_both_is_counted_as_kept_once(api_database):
    alice = await member(api_database, "alice")
    source, target = await place(alice, "Old name"), await place(alice, "New name")
    church = await place(alice, "Church", type="building", parents=[inside(source), inside(target)])
    merged = await merge(alice, source, target)
    assert (merged["kept_once"], merged["moved_children"]) == (1, 0)
    assert [row["place"]["id"] for row in merged["child_places"]] == [church["id"]]


async def test_a_place_goes_into_the_one_it_lies_in_and_the_other_way(api_database):
    alice = await member(api_database, "alice")
    region = await place(alice, "Region", type="region")
    town = await place(alice, "Town", parents=[inside(region)])
    house = await place(alice, "House", type="building", parents=[inside(town)])
    merged = await merge(alice, house, town)
    assert [p["parent"]["id"] for p in merged["parents"]] == [region["id"]]
    assert merged["child_places"] == []
    # The larger place into the smaller one: no link of the place to itself is left.
    merged = await merge(alice, region, town)
    assert (merged["parents"], merged["child_places"]) == ([], [])


async def test_the_preview_refuses_what_the_merge_refuses(api_database):
    alice = await member(api_database, "alice")
    a = await place(alice, "A")
    b = await place(alice, "B", parents=[inside(a)])
    c = await place(alice, "C", parents=[inside(b)])
    for route in ("merge-preview", "merge"):
        status, code, params = await alice.refused(
            "POST", f"/api/places/{a['id']}/{route}", {"into": c["id"]}
        )
        assert (status, code, params["path"]) == (422, "place.cycle", "into")
