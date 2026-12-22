"""Places with dated names and jurisdictions: names then and now on events
and sources, the no-cycle rule, merge, search across eras and scripts,
workspace isolation."""

from __future__ import annotations

import pytest

from tests.family_support import Member, member, name

pytestmark = pytest.mark.asyncio


def named(text: str, valid: str | None = None, lang: str | None = None) -> dict:
    return {"name": text, "valid": {"text": valid} if valid else None, "lang": lang}


def inside(place: dict, valid: str | None = None) -> dict:
    return {"parent_id": place["id"], "valid": {"text": valid} if valid else None}


async def place(alice: Member, *names, type="settlement", parents=(), **fields) -> dict:
    return await alice.ok(
        "POST",
        "/api/places",
        {
            "type": type,
            "names": [named(n) if isinstance(n, str) else n for n in names],
            "parents": list(parents),
            **fields,
        },
    )


async def poltava(alice: Member) -> dict[str, dict]:
    """The spec's hierarchy: the region renamed (gubernia until 1925, oblast
    from 1937), the village renamed in 1919 and moved from the uyezd to the
    raion in 1923."""

    region = await place(
        alice,
        named("Poltava gubernia", "TO 1925"),
        named("Poltava oblast", "FROM 1937"),
        type="region",
    )
    uyezd = await place(alice, "Myrhorod uyezd", type="district", parents=[inside(region)])
    raion = await place(alice, "Myrhorod raion", type="district", parents=[inside(region)])
    village = await place(
        alice,
        named("Sorochintsy", "TO 1918"),
        named("Velyki Sorochyntsi", "FROM 1919"),
        named("Великі Сорочинці", "FROM 1919", "uk"),
        parents=[inside(uyezd, "TO 1923"), inside(raion, "FROM 1923")],
    )
    church = await place(
        alice, "Transfiguration Church", type="building", parents=[inside(village)]
    )
    return {"region": region, "uyezd": uyezd, "raion": raion, "village": village, "church": church}


async def event_at(alice: Member, person_id: str, place_id: str | None, when: str | None, **kw):
    return await alice.ok(
        "POST",
        "/api/events",
        {
            "type": kw.pop("type", "residence"),
            "date": {"text": when} if when else None,
            "place_id": place_id,
            "participants": [{"person_id": person_id}],
            **kw,
        },
    )


async def test_an_event_shows_its_place_then_and_now(api_database):
    alice = await member(api_database, "alice")
    places = await poltava(alice)
    mykola = await alice.person(name("Mykola", "Kovalenko"))
    village = places["village"]["id"]

    async def at(when):
        return (await event_at(alice, mykola["id"], village, when))["place"]

    then = await at("14 MAY 1921")
    assert (then["name"], then["name_today"]) == ("Velyki Sorochyntsi", "Velyki Sorochyntsi")
    assert then["name_then"] == "Velyki Sorochyntsi, Myrhorod uyezd, Poltava gubernia"
    assert then["name_now"] == "Velyki Sorochyntsi, Myrhorod raion, Poltava oblast"
    old = await at("1900")
    assert old["name_then"] == "Sorochintsy, Myrhorod uyezd, Poltava gubernia"
    assert (old["name"], old["name_today"]) == ("Sorochintsy", "Velyki Sorochyntsi")
    # "bef. 1919" falls in 1918 at the latest, "aft. 1918" in 1919 at the earliest.
    assert (await at("BEF 1919"))["name_then"] == "Sorochintsy, Myrhorod uyezd, Poltava gubernia"
    assert (await at("AFT 1918"))["name_then"] == (
        "Velyki Sorochyntsi, Myrhorod uyezd, Poltava gubernia"
    )
    # 1923: both jurisdictions hold; the one that started then wins.
    assert (await at("1923"))["name_then"] == "Velyki Sorochyntsi, Myrhorod raion, Poltava gubernia"
    # 1930: the region has no name recorded: the last one before the gap.
    assert (await at("1930"))["name_then"] == "Velyki Sorochyntsi, Myrhorod raion, Poltava gubernia"
    undated = await at(None)
    assert undated["name_then"] == undated["name_now"]
    # The record's own wording stays beside the place.
    worded = await event_at(
        alice, mykola["id"], village, "1921", place_text="Сорочинцы Миргородскаго уезда"
    )
    assert worded["place_text"] == "Сорочинцы Миргородскаго уезда"

    page = await alice.ok("GET", f"/api/people/{mykola['id']}")
    assert [p["name"] for p in page["places"]] == ["Velyki Sorochyntsi"]
    # A source made there is named as of its own date.
    source = await alice.ok(
        "POST",
        "/api/sources",
        {"title": "Metric book", "date": {"text": "1921"}, "place_id": village},
    )
    assert source["place"]["name_then"] == "Velyki Sorochyntsi, Myrhorod uyezd, Poltava gubernia"
    listed = (await alice.ok("GET", "/api/sources"))["items"][0]
    assert listed["place"]["id"] == village


async def test_a_vital_with_a_place_and_the_person_places_line(api_database):
    alice = await member(api_database, "alice")
    places = await poltava(alice)
    lubny = await place(alice, "Lubny")
    city = await place(alice, "Poltava", parents=[inside(places["region"])])
    mykola = await alice.person(
        name("Mykola", "Kovalenko"),
        birth={"date": {"text": "14 MAY 1921"}, "place_id": places["village"]["id"]},
        death={"date": {"text": "1998"}, "place_id": city["id"]},
    )
    assert mykola["birth"]["place"]["name_then"].startswith("Velyki Sorochyntsi, Myrhorod uyezd")
    assert mykola["death"]["place"]["name_then"] == "Poltava, Poltava oblast"
    church = await place(alice, "Saint Nicholas Church", type="building", parents=[inside(lubny)])
    await event_at(alice, mykola["id"], church["id"], "1946")
    await event_at(alice, mykola["id"], lubny["id"], "1947")
    await event_at(alice, mykola["id"], city["id"], "1950")
    page = await alice.ok("GET", f"/api/people/{mykola['id']}")
    assert [p["name"] for p in page["places"]] == ["Velyki Sorochyntsi", "Lubny", "Poltava"]

    status, code, params = await alice.refused(
        "POST",
        "/api/people",
        {"names": [name("Olha")], "birth": {"place_id": "0192f7d4-0000-7000-8000-000000000000"}},
    )
    assert (status, code, params["path"]) == (404, "place.not_found", "birth.place_id")


async def test_the_place_page_shows_names_jurisdictions_and_people(api_database):
    alice = await member(api_database, "alice")
    places = await poltava(alice)
    mykola = await alice.person(name("Mykola", "Kovalenko"))
    hanna = await alice.person(name("Hanna", "Shevchuk"))
    await event_at(alice, mykola["id"], places["village"]["id"], "14 MAY 1921", type="birth")
    await event_at(alice, hanna["id"], places["church"]["id"], "1926", type="baptism")

    page = await alice.ok("GET", f"/api/places/{places['village']['id']}")
    assert page["name"] == "Velyki Sorochyntsi"
    assert page["full_name"] == "Velyki Sorochyntsi, Myrhorod raion, Poltava oblast"
    assert page["other_names"] == ["Sorochintsy", "Великі Сорочинці"]
    assert [(n["name"], n["valid"]["display"], n["current"]) for n in page["names"]] == [
        ("Sorochintsy", "to 1918", False),
        ("Velyki Sorochyntsi", "from 1919", True),
        ("Великі Сорочинці", "from 1919", False),
    ]
    assert [(p["parent"]["name"], p["current"], p["name_then"]) for p in page["parents"]] == [
        ("Myrhorod uyezd", False, "Myrhorod uyezd, Poltava gubernia"),
        ("Myrhorod raion", True, "Myrhorod raion, Poltava gubernia"),
    ]
    assert [c["place"]["name"] for c in page["child_places"]] == ["Transfiguration Church"]
    # Events at the church count for the village it lies in.
    assert [p["person"]["display_name"] for p in page["people_here"]] == [
        "Mykola Kovalenko",
        "Hanna Shevchuk",
    ]
    assert [p["display_name"] for p in page["born_here"]] == ["Mykola Kovalenko"]
    assert (page["events"], page["people"], page["children"]) == (2, 2, 1)


async def test_a_place_cannot_lie_inside_itself(api_database):
    alice = await member(api_database, "alice")
    places = await poltava(alice)
    region, village = places["region"], places["village"]
    status, code, params = await alice.refused(
        "PATCH", f"/api/places/{region['id']}", {"parents": [inside(village)]}
    )
    assert (status, code, params["path"]) == (422, "place.cycle", "parents[0].parent_id")
    status, code, params = await alice.refused(
        "PATCH",
        f"/api/places/{village['id']}",
        {"parents": [inside(places["raion"]), inside(village)]},
    )
    assert (status, code, params["path"]) == (422, "place.cycle", "parents[1].parent_id")
    # Nothing changed.
    page = await alice.ok("GET", f"/api/places/{region['id']}")
    assert page["parents"] == []


async def test_merge_moves_everything_and_deletes_the_place(api_database):
    alice = await member(api_database, "alice")
    region = await place(alice, "Poltava oblast", type="region")
    keep = await place(alice, "Poltava", parents=[inside(region)])
    dup = await place(alice, "м. Полтава", "Poltava", parents=[inside(region)])
    plant = await place(alice, "Locomotive repair plant", type="building", parents=[inside(dup)])
    mykola = await alice.person(name("Mykola", "Kovalenko"))
    event = await event_at(alice, mykola["id"], dup["id"], "1950", type="occupation")
    source = await alice.ok("POST", "/api/sources", {"title": "Work record", "place_id": dup["id"]})

    merged = await alice.ok("POST", f"/api/places/{dup['id']}/merge", {"into": keep["id"]})
    assert (merged["moved_names"], merged["moved_events"], merged["moved_sources"]) == (1, 1, 1)
    assert merged["moved_children"] == 1
    assert [n["name"] for n in merged["names"]] == ["Poltava", "м. Полтава"]
    # The shared jurisdiction is not doubled.
    assert [p["parent"]["name"] for p in merged["parents"]] == ["Poltava oblast"]
    assert [c["place"]["id"] for c in merged["child_places"]] == [plant["id"]]
    assert (await alice.ok("GET", f"/api/events/{event['id']}"))["place"]["id"] == keep["id"]
    assert (await alice.ok("GET", f"/api/sources/{source['id']}"))["place"]["id"] == keep["id"]
    # The old link opens the place that stays; the lists have only that one.
    assert (await alice.ok("GET", f"/api/places/{dup['id']}"))["id"] == keep["id"]
    assert (await alice.ok("GET", "/api/places", q="Poltava"))["total"] == 2  # city + oblast

    status, code, params = await alice.refused(
        "POST", f"/api/places/{keep['id']}/merge", {"into": keep["id"]}
    )
    assert (status, code, params["path"]) == (422, "place.merge_self", "into")


async def test_a_merge_that_would_close_a_loop_is_refused(api_database):
    alice = await member(api_database, "alice")
    a = await place(alice, "A", type="region")
    c = await place(alice, "C", type="district", parents=[inside(a)])
    b = await place(alice, "B", parents=[inside(c)])
    # A into B: C (inside A) would lie inside B, and B inside C.
    status, code, params = await alice.refused(
        "POST", f"/api/places/{a['id']}/merge", {"into": b["id"]}
    )
    assert (status, code, params["path"]) == (422, "place.cycle", "into")
    assert (await alice.ok("GET", f"/api/places/{a['id']}"))["children"] == 1


async def test_a_used_place_is_not_deleted(api_database):
    alice = await member(api_database, "alice")
    region = await place(alice, "Poltava oblast", type="region")
    city = await place(alice, "Poltava", parents=[inside(region)])
    mykola = await alice.person(name("Mykola"))
    await event_at(alice, mykola["id"], city["id"], "1950")
    status, code, params = await alice.refused("DELETE", f"/api/places/{city['id']}")
    assert (status, code, params) == (
        409,
        "place.in_use",
        {"events": "1", "sources": "0", "children": "0", "media": "0"},
    )
    status, code, params = await alice.refused("DELETE", f"/api/places/{region['id']}")
    assert (status, params["children"]) == (409, "1")
    spare = await place(alice, "Spare")
    assert (await alice.ok("DELETE", f"/api/places/{spare['id']}")) == {"ok": True}


async def test_search_finds_any_name_of_any_era_in_any_script(api_database):
    alice = await member(api_database, "alice")
    await poltava(alice)
    await place(alice, "Сорочинці", type="other")
    await place(alice, "Lubny")

    async def found(**query):
        return sorted(p["name"] for p in (await alice.ok("GET", "/api/places", **query))["items"])

    # An old name finds the place under today's name.
    assert await found(q="sorochintsy") == ["Velyki Sorochyntsi"]
    # Latin finds Cyrillic and Cyrillic finds Latin.
    assert await found(q="Sorochyntsi") == ["Velyki Sorochyntsi", "Сорочинці"]
    assert await found(q="Лубни") == ["Lubny"]
    assert await found(q="myrhorod", type="district") == ["Myrhorod raion", "Myrhorod uyezd"]


async def test_lists_sort_and_page(api_database):
    alice = await member(api_database, "alice")
    places = await poltava(alice)
    kyiv = await place(alice, "Kyiv")
    people = [await alice.person(name(given)) for given in ("A", "B", "C")]
    for person in people:
        await event_at(alice, person["id"], kyiv["id"], "1950")
    await event_at(alice, people[0]["id"], places["church"]["id"], "1921")

    by_people = (await alice.ok("GET", "/api/places", sort="people"))["items"]
    assert [p["name"] for p in by_people[:2]] == ["Kyiv", "Myrhorod raion"]
    assert by_people[0]["people"] == 3
    seen, cursor = [], None
    while True:
        page = await alice.ok("GET", "/api/places", limit=2, cursor=cursor)
        seen += [p["id"] for p in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    everything = (await alice.ok("GET", "/api/places", limit=200))["items"]
    assert seen == [p["id"] for p in everything] and len(seen) == 6


async def test_another_workspace_s_places_are_not_found(api_database):
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    theirs = await place(alice, "Velyki Sorochyntsi")
    mine = await place(bob, "Lubny")
    bobs_person = await bob.person(name("Ivan"))

    for method, path, payload, where in (
        ("GET", f"/api/places/{theirs['id']}", None, None),
        ("PATCH", f"/api/places/{theirs['id']}", {"note": "x"}, None),
        ("DELETE", f"/api/places/{theirs['id']}", None, None),
        ("POST", f"/api/places/{theirs['id']}/merge", {"into": mine["id"]}, None),
        ("POST", f"/api/places/{mine['id']}/merge", {"into": theirs["id"]}, "into"),
        (
            "PATCH",
            f"/api/places/{mine['id']}",
            {"parents": [inside(theirs)]},
            "parents[0].parent_id",
        ),
        (
            "POST",
            "/api/events",
            {
                "type": "birth",
                "place_id": theirs["id"],
                "participants": [{"person_id": bobs_person["id"]}],
            },
            "place_id",
        ),
        ("POST", "/api/sources", {"title": "Census", "place_id": theirs["id"]}, "place_id"),
        ("GET", f"/api/timeline?place_id={theirs['id']}&scope=everyone", None, "place_id"),
    ):
        status, code, params = await bob.refused(method, path, payload)
        assert (status, code, params.get("path")) == (404, "place.not_found", where), path
    assert [p["name"] for p in (await bob.ok("GET", "/api/places"))["items"]] == ["Lubny"]
