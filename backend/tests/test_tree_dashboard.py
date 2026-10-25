"""The tree window around a focus person and the dashboard's numbers."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from tests.family_support import kovalenko, member, name, vital

pytestmark = pytest.mark.asyncio

MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")


async def test_tree_window_around_mykola(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    tree = await alice.ok("GET", "/api/tree", focus=family["mykola"], up=3, down=2, mode="all")

    generation = {person["id"]: person["generation"] for person in tree["people"]}
    level = {key: generation.get(pid) for key, pid in family.people.items()}
    # All relatives: half-sister Lidiia and Stepan through Kateryna's second
    # marriage, Hanna's parents, Petro's two marriages with Liudmyla and Iryna.
    assert set(generation) == set(family.people.values())
    assert level["mykola"] == 0
    assert (level["petro_h"], level["kateryna"], level["stepan"]) == (-1, -1, -1)
    assert (level["hryhorii"], level["mariia"]) == (-2, -2)
    assert (level["lidiia"], level["hanna"]) == (0, 0)
    assert (level["ivan_sh"], level["oleksandra"]) == (-1, -1)
    assert (level["petro_m"], level["liudmyla"], level["natalia"]) == (1, 1, 1)
    assert (level["iryna"], level["andrii"], level["oksana"]) == (2, 2, 2)

    families = {item["id"]: item for item in tree["families"]}
    assert set(families) == set(family.families.values())
    assert families[family.families["mykola"]]["marriage"] == "12 Oct 1947"
    ended = families[family.families["liudmyla"]]
    assert (ended["marriage"], ended["divorce"], ended["ended"]) == ("1972", "1980", True)
    assert [c["person_id"] for c in families[family.families["stepan"]]["children"]] == [
        family["lidiia"]
    ]

    slots = {item["person_id"]: item for item in tree["missing_parents"]}
    direct = {pid for pid, item in slots.items() if item["direct"]}
    assert direct == {
        family[key]
        for key in ("hryhorii", "paraskeviia", "fedir", "mariia", "ivan_sh", "oleksandra")
    }
    assert all(slots[pid]["missing"] == 2 and slots[pid]["family_id"] is None for pid in direct)
    # Partners who married into the family have no parents recorded either.
    assert {family["stepan"], family["liudmyla"], family["natalia"]} <= set(slots)
    assert not slots.keys() & {family["mykola"], family["hanna"], family["iryna"]}
    assert tree["more_up"] == [] and tree["more_down"] == []

    # A great-grandchild below the window shows as "+1" under Andrii.
    await alice.ok(
        "POST",
        f"/api/people/{family['andrii']}/relatives",
        {"relation": "child", "person": {"names": [name("Marta", "Kovalenko")]}},
    )
    tree = await alice.ok("GET", "/api/tree", focus=family["mykola"], up=3, down=2, mode="all")
    assert tree["more_down"] == [{"person_id": family["andrii"], "hidden": 1}]

    # From Andrii one generation up, his father's ten ancestors are beyond it.
    narrow = await alice.ok("GET", "/api/tree", focus=family["andrii"], up=1, down=0, mode="all")
    hidden = {item["person_id"]: item["hidden"] for item in narrow["more_up"]}
    assert hidden == {family["petro_m"]: 10}
    narrow_people = {person["id"] for person in narrow["people"]}
    assert family["iryna"] in narrow_people and family["liudmyla"] in narrow_people
    assert {item["person_id"]: item["hidden"] for item in narrow["more_down"]} == {
        family["andrii"]: 1
    }


async def test_tree_focus_defaults_to_the_home_person(api_database):
    alice = await member(api_database, "alice")
    empty = await alice.ok("GET", "/api/tree")
    assert (empty["focus_id"], empty["people"]) == (None, [])
    family = await kovalenko(alice)
    latest = await alice.ok("GET", "/api/tree")
    assert latest["focus_id"] == family["mykola"]  # the last one edited (an event)

    home = await alice.ok("PUT", "/api/me/home-person", {"person_id": family["andrii"]})
    assert home["person"]["id"] == family["andrii"]
    assert (await alice.ok("GET", "/api/me/home-person"))["person"]["id"] == family["andrii"]
    assert (await alice.ok("GET", "/api/tree"))["focus_id"] == family["andrii"]
    await alice.ok("DELETE", "/api/me/home-person")
    assert (await alice.ok("GET", "/api/me/home-person"))["person"] is None
    status, _code, _params = await alice.refused("GET", "/api/tree", up=9)
    assert status == 422


async def test_dashboard_from_the_fixture(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    await alice.ok("PUT", "/api/me/home-person", {"person_id": family["andrii"]})

    today = datetime.now(UTC).date()
    day = f"{today.day} {MONTHS[today.month - 1]}"
    centenarian = await alice.person(
        name("Nina", "Shevchuk", "Ivanivna"),
        sex="female",
        birth=vital(f"{day} {today.year - 100}"),
        death=vital("1990"),
    )
    birthday = await alice.person(
        name("Danylo", "Kovalenko"), birth=vital(f"{day} {today.year - 30}")
    )
    couple = await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": centenarian["id"], "partner2_id": family["hryhorii"]},
    )
    await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "marriage",
            "date": {"text": f"{day} {today.year - 50}"},
            "participants": [{"family_id": couple["id"]}],
        },
    )
    # Not an exact day: no anniversary.
    await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "marriage",
            "date": {"text": f"ABT {day} {today.year - 60}"},
            "participants": [{"family_id": family.families["fedir"]}],
        },
    )

    board = await alice.ok("GET", "/api/dashboard")
    totals = board["totals"]
    assert totals["people"] == len(family.people) + 2
    assert totals["families"] == len(family.families) + 1
    assert totals["generations"] == 5  # Hryhorii → Petro → Mykola → Petro → Andrii
    assert (totals["first_birth_year"], totals["last_birth_year"]) == (1860, 1997)
    assert totals["living"] == 8

    assert board["home"]["person"]["id"] == family["andrii"]
    assert (board["home"]["parents"], board["home"]["partners"], board["home"]["children"]) == (
        2,
        0,
        0,
    )
    assert [(c["generation"], c["known"], c["of"]) for c in board["coverage"]] == [
        (1, 2, 2),
        (2, 2, 4),
        (3, 4, 8),
        (4, 4, 16),
        (5, 0, 32),
    ]
    # Today's dates are Upcoming's first day. The fixture's own dates may fall on today
    # too (Hanna, 19 Oct 1926).
    ours = {centenarian["id"], birthday["id"]}
    today_only = await alice.ok("GET", "/api/upcoming", days=1)
    days = [
        (item["kind"], item["years"], {p["id"] for p in item["people"]})
        for item in today_only["items"]
        if ours & {p["id"] for p in item["people"]}
    ]
    assert days == [
        ("birthday", 30, {birthday["id"]}),
        ("birth", 100, {centenarian["id"]}),
        ("anniversary", 50, {centenarian["id"], family["hryhorii"]}),
    ]

    assert board["research"] == {
        # Hryhorii, Paraskeviia, Fedir, Mariia, Stepan, Ivan Shevchuk,
        # Oleksandra, Liudmyla, Natalia, and the two new people.
        "without_parents": 11,
        "missing_parents": 11,
        "without_birth_date": 1,
        "with_conflicts": 1,
        # Nothing is cited: every event and name is a fact without a source.
        "unsourced_facts": 72,
        "unsourced_events": 43,
        "unsourced_names": 29,
        "unsourced_people": 22,
        "without_sources": 22,
        # No photos at all: everyone asks for one, the dead too (all of them lived after
        # photography came: the earliest, Hryhorii, died bef. 1920).
        "photo": 22,
        # Research's other suggestions (one rule with the person page): nobody shares a
        # name; Mariia and Paraskeviia died with no death recorded and have no surname;
        # Danylo's sex is unknown.
        "possible_duplicates": 0,
        "without_death": 2,
        "sex_unknown": 1,
        "names_to_add": 2,
    }
    recent = [item["person"]["id"] for item in board["recent"]]
    assert len(recent) == 5
    assert recent[0] in {centenarian["id"], family["hryhorii"], family["fedir"], family["mariia"]}


async def test_research_count_matches_the_missing_parents_filter(api_database):
    """Home's research card links to the filtered People list: both count a
    person with one known parent, only the old count skips them."""

    alice = await member(api_database, "alice")
    mother = await alice.person(name("Larysa", "Romaniuk"), sex="female")
    child = await alice.ok(
        "POST",
        f"/api/people/{mother['id']}/relatives",
        {"relation": "child", "person": {"names": [name("Artem", "Romaniuk")]}},
    )
    await alice.person(name("Marta"))

    research = (await alice.ok("GET", "/api/dashboard"))["research"]
    listed = await alice.ok("GET", "/api/people", missing_parents="true")
    assert research["missing_parents"] == listed["total"] == 3
    assert {item["id"] for item in listed["items"]} >= {child["person"]["id"]}
    assert research["without_parents"] == 2
