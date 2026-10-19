"""The family timeline: order, scope from a person, filters, cursor pages,
and the lifespans of the people in scope by generation."""

from __future__ import annotations

import pytest

from tests.family_support import Kovalenko, Member, kovalenko, member

pytestmark = pytest.mark.asyncio


async def everything(alice: Member, **query) -> list[dict]:
    return (await alice.ok("GET", "/api/timeline", limit=200, **query))["items"]


def principals(event: dict) -> set[str]:
    """Principal people by name (a family principal reads "A & B")."""

    return {
        person
        for p in event["participants"]
        if p["role"] == "principal"
        for person in p["display_name"].split(" & ")
    }


def sort_days(items: list[dict]) -> list:
    return [item["date"]["sort_key"] if item["date"] else None for item in items]


async def test_the_timeline_is_in_date_order_with_undated_events_last(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    await alice.ok(
        "POST",
        "/api/events",
        {"type": "occupation", "participants": [{"person_id": family["mykola"]}]},
    )
    items = await everything(alice, scope="everyone")
    keys = sort_days(items)
    dated = [key for key in keys if key is not None]
    assert dated == sorted(dated)
    assert keys[-1] is None and keys.index(None) == len(dated)
    assert items[0]["label"] == "Birth" and principals(items[0]) == {"Hryhorii Kovalenko"}
    assert all("proof" in item and "place" in item for item in items)


async def test_scope_follows_the_person_s_line(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    mykola = family["mykola"]

    def people(items):
        return {name for item in items for name in principals(item)}

    own = await everything(alice, person_id=mykola, scope="self")
    # His own events and his families' (the marriage with Hanna).
    assert all("Mykola Petrovych Kovalenko" in principals(item) for item in own)
    ancestors = await everything(alice, person_id=mykola, scope="ancestors")
    up = people(ancestors)
    assert {"Mykola Petrovych Kovalenko", "Petro Hryhorovych Kovalenko", "Hryhorii Kovalenko"} <= up
    # A partner is no ancestor: Hanna is there only through their marriage.
    assert not [item for item in ancestors if principals(item) == {"Hanna Ivanivna Kovalenko"}]
    assert "Andrii Petrovych Kovalenko" not in up
    down = people(await everything(alice, person_id=mykola, scope="descendants"))
    assert "Andrii Petrovych Kovalenko" in down and "Petro Hryhorovych Kovalenko" not in down
    total = (await alice.ok("GET", "/api/timeline", scope="everyone"))["total"]
    assert total > len(await everything(alice, person_id=mykola, scope="ancestors"))

    # Without a person, the scope is taken from the home person.
    await alice.ok("PUT", "/api/me/home-person", {"person_id": mykola})
    home = await alice.ok("GET", "/api/timeline", scope="self", limit=200)
    assert home["focus_id"] == mykola
    assert [item["id"] for item in home["items"]] == [item["id"] for item in own]


async def test_filters_by_type_place_and_years(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    births = await everything(alice, scope="everyone", types="birth")
    assert births and {item["type"] for item in births} == {"birth"}
    both = await alice.ok("GET", "/api/timeline?scope=everyone&types=birth&types=death&limit=200")
    assert {item["type"] for item in both["items"]} == {"birth", "death"}

    years = await everything(alice, scope="everyone", from_year=1921, to_year=1926)
    every = await everything(alice, scope="everyone")
    inside = [
        item["id"]
        for item in every
        if item["date"]
        and item["date"]["earliest"]
        and item["date"]["latest"]
        and item["date"]["earliest"] <= "1926-12-31"
        and item["date"]["latest"] >= "1921-01-01"
    ]
    assert [item["id"] for item in years] == inside
    assert {"14 May 1921", "19 Oct 1926"} <= {item["date"]["display"] for item in years}
    assert "1920" not in {item["date"]["display"] for item in years}

    region = await alice.ok(
        "POST", "/api/places", {"type": "region", "names": [{"name": "Poltava oblast"}]}
    )
    city = await alice.ok(
        "POST",
        "/api/places",
        {"names": [{"name": "Poltava"}], "parents": [{"parent_id": region["id"]}]},
    )
    death = (await alice.ok("GET", f"/api/people/{family['mykola']}"))["death"]["event_id"]
    await alice.ok("PATCH", f"/api/events/{death}", {"place_id": city["id"]})
    here = await everything(alice, scope="everyone", place_id=region["id"])
    assert [item["id"] for item in here] == [death]
    assert here[0]["place"]["name_then"] == "Poltava, Poltava oblast"


async def test_cursor_pages_cover_the_timeline_once(api_database):
    alice = await member(api_database, "alice")
    await kovalenko(alice)
    whole = [item["id"] for item in await everything(alice, scope="everyone")]
    seen, cursor = [], None
    while True:
        page = await alice.ok("GET", "/api/timeline", scope="everyone", limit=7, cursor=cursor)
        seen += [item["id"] for item in page["items"]]
        assert page["total"] == len(whole)
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert seen == whole and len(set(seen)) == len(seen)
    # A cursor belongs to its filters.
    first = await alice.ok("GET", "/api/timeline", scope="everyone", limit=7)
    status, _code, _params = await alice.refused(
        "GET", "/api/timeline", scope="self", limit=7, cursor=first["next_cursor"]
    )
    assert status in (400, 422)


async def lifespans(alice: Member, family: Kovalenko, key: str, scope: str) -> dict[str, dict]:
    found = await alice.ok("GET", "/api/timeline/people", person_id=family[key], scope=scope)
    return {item["person"]["id"]: item for item in found["people"]}


async def test_lifespans_by_generation_with_their_ends(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    up = await lifespans(alice, family, "mykola", "ancestors")
    assert up[family["mykola"]]["generation"] == 0
    assert up[family["petro_h"]]["generation"] == 1
    assert up[family["hryhorii"]]["generation"] == 2
    assert family["hanna"] not in up
    hryhorii = up[family["hryhorii"]]
    assert hryhorii["start"] == {"year": 1860, "approx": True, "conflict": False}
    assert hryhorii["end"] == {"year": 1920, "approx": True, "conflict": False}
    assert up[family["mykola"]]["end"] == {"year": 1998, "approx": False, "conflict": False}
    assert up[family["mariia"]]["start"] is None

    everyone = await lifespans(alice, family, "mykola", "everyone")
    assert everyone[family["hanna"]]["generation"] == 0  # a partner
    assert everyone[family["andrii"]]["generation"] == -2
    assert everyone[family["andrii"]]["end"] is None  # living: open past today
    generations = [item["generation"] for item in everyone.values()]
    connected = [g for g in generations if g is not None]
    assert connected == sorted(connected, reverse=True)

    # A second birth claim that cannot be true with the first: a conflicting start.
    await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "birth",
            "date": {"text": "1923"},
            "participants": [{"person_id": family["mykola"]}],
        },
    )
    again = await lifespans(alice, family, "mykola", "self")
    assert again[family["mykola"]]["start"]["conflict"] is True


async def test_the_timeline_of_another_workspace_s_person_is_not_found(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    bob = await member(api_database, "bob")
    for path in ("/api/timeline", "/api/timeline/people"):
        status, code, _params = await bob.refused("GET", path, person_id=family["mykola"])
        assert (status, code) == (404, "person.not_found")
    assert (await bob.ok("GET", "/api/timeline", scope="everyone"))["items"] == []
