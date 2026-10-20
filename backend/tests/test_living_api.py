"""The living rule through the API: every summary, the person page's
``living_derived`` and ``oldest_line``, the people filter, the tree and the
dashboard read the same answer, also when they load only a few people."""

from __future__ import annotations

from datetime import UTC, date, datetime, time

import pytest

from app.application import clock
from app.application.archive import summaries
from tests.family_support import Member, member, name, vital

pytestmark = pytest.mark.asyncio

TODAY = date(2026, 6, 15)


@pytest.fixture(autouse=True)
def _fixed_today(monkeypatch):
    monkeypatch.setattr(clock, "now", lambda: datetime.combine(TODAY, time(12), UTC))


async def person(alice: Member, given: str, birth: str | None = None, **fields) -> str:
    body = await alice.person(name(given), birth=vital(birth) if birth else None, **fields)
    return body["id"]


async def family(alice: Member, partner1, partner2=None, children=()) -> str:
    body = await alice.ok(
        "POST",
        "/api/families",
        {
            "partner1_id": partner1,
            "partner2_id": partner2,
            "children": [{"person_id": child} for child in children],
        },
    )
    return body["id"]


async def ancestors(alice: Member, child: str, label: str, count: int) -> list[str]:
    """``count`` dateless ancestors in a line above ``child``: [parent, grandparent, ...]."""

    line = []
    below = child
    for generation in range(1, count + 1):
        above = await person(alice, f"{label}{generation}")
        await family(alice, above, children=[below])
        line.append(above)
        below = above
    return line


def ref(person_id: str, display_name: str) -> dict:
    return {"id": person_id, "display_name": display_name}


async def derived(alice: Member, person_id: str) -> dict:
    return (await alice.ok("GET", f"/api/people/{person_id}"))["living_derived"]


async def test_chains_of_dateless_ancestors(api_database):
    alice = await member(api_database, "alice")
    c35 = await person(alice, "Born1935", "1935")
    a = await ancestors(alice, c35, "A", 3)
    c65 = await person(alice, "Born1965", "1965")
    b = await ancestors(alice, c65, "B", 4)
    c18 = await person(alice, "Born2018", "2018")
    e = await ancestors(alice, c18, "E", 8)

    # 2026 − 1935 = 91: under 95 for a parent, over 80 for a grandparent.
    assert await derived(alice, a[0]) == {
        "living": True,
        "reason": "no_dates",
        "year": None,
        "relative": None,
        "relation": None,
        "generations": None,
        "date": None,
    }
    assert await derived(alice, a[1]) == {
        "living": False,
        "reason": "descendant_born",
        "year": 1935,
        "relative": ref(c35, "Born1935"),
        "relation": None,
        "generations": 2,
        "date": "1935",
    }
    assert (await derived(alice, a[2]))["generations"] == 3
    # 2026 − 1965 = 61: under 65 for a great-grandparent, over 50 one more up.
    assert [(await derived(alice, pid))["living"] for pid in b] == [True, True, True, False]
    assert (await derived(alice, b[3]))["generations"] == 4
    # Eight-year-old: seven generations up is deceased (bound 5), the eighth is past the walk.
    assert [(await derived(alice, pid))["living"] for pid in e] == [True] * 6 + [False, True]

    page = await alice.ok("GET", f"/api/people/{a[0]}")
    assert page["living"] is True
    assert page["oldest_line"] == {
        "person": ref(c35, "Born1935"),
        "year": 1935,
        "generations": 1,
        "date": "1935",
        "latest": "1935-12-31",
    }
    page = await alice.ok("GET", f"/api/people/{c35}")
    assert page["living_derived"]["reason"] == "born_recently"
    assert page["oldest_line"] == {
        "person": ref(c35, "Born1935"),
        "year": 1935,
        "generations": 0,
        "date": "1935",
        "latest": "1935-12-31",
    }
    # The seventh ancestor's only dated descendant is out of reach for a new parent.
    assert (await alice.ok("GET", f"/api/people/{e[6]}"))["oldest_line"] is None
    assert (await alice.ok("GET", f"/api/people/{e[5]}"))["oldest_line"]["generations"] == 6

    deceased = {a[1], a[2], b[3], e[6]}
    everyone = {c35, c65, c18, *a, *b, *e}
    listed = await alice.ok("GET", "/api/people", living="false", limit=200)
    assert {item["id"] for item in listed["items"]} == deceased
    listed = await alice.ok("GET", "/api/people", living="true", limit=200)
    assert {item["id"] for item in listed["items"]} == everyone - deceased
    dashboard = await alice.ok("GET", "/api/dashboard")
    assert dashboard["totals"]["living"] == len(everyone - deceased)

    # A window that holds only the ancestor still walks the whole line down.
    for top, living in ((a[2], False), (b[3], False), (e[6], False), (e[7], True)):
        tree = await alice.ok("GET", "/api/tree", focus=top, up=0, down=0)
        (node,) = [item for item in tree["people"] if item["id"] == top]
        assert node["living"] is living
    tree = await alice.ok("GET", "/api/tree", focus=c65, up=4, down=0)
    assert {item["id"]: item["living"] for item in tree["people"]} == {
        c65: True,
        b[0]: True,
        b[1]: True,
        b[2]: True,
        b[3]: False,
    }


async def test_a_child_born_exactly_95_years_ago_today(api_database):
    alice = await member(api_database, "alice")
    on_the_day = await person(alice, "OnTheDay", "15 JUN 1931")
    day_before = await person(alice, "DayBefore", "14 JUN 1931")
    (parent_of_on_the_day,) = await ancestors(alice, on_the_day, "P", 1)
    (parent_of_day_before,) = await ancestors(alice, day_before, "Q", 1)
    assert (await derived(alice, parent_of_on_the_day))["living"] is True
    found = await derived(alice, parent_of_day_before)
    assert (found["living"], found["reason"], found["generations"], found["year"]) == (
        False,
        "descendant_born",
        1,
        1931,
    )


async def test_a_pedigree_loop_counts_the_longer_line(api_database, monkeypatch):
    alice = await member(api_database, "alice")
    grandparent = await person(alice, "Grandparent")
    son = await person(alice, "Son")
    daughter = await person(alice, "Daughter")
    niece = await person(alice, "Niece")
    child = await person(alice, "Child", "1958")
    await family(alice, grandparent, children=[son, daughter])
    await family(alice, daughter, children=[niece])
    await family(alice, son, niece, children=[child])

    # 68 years: a grandchild (80) through the son, a great-grandchild (65) through the niece.
    found = await derived(alice, grandparent)
    assert (found["living"], found["generations"], found["relative"]) == (
        False,
        3,
        ref(child, "Child"),
    )
    # A child or grandchild of 68 leaves the son and the daughter living.
    assert (await derived(alice, son))["living"] is True
    assert (await derived(alice, daughter))["living"] is True

    # Past the partial-read limit a snapshot reads everyone: same answer.
    monkeypatch.setattr(summaries, "PARTIAL_SNAPSHOT_LIMIT", 0)
    assert (await derived(alice, grandparent))["generations"] == 3
    tree = await alice.ok("GET", "/api/tree", focus=grandparent, up=0, down=0)
    assert [item["living"] for item in tree["people"] if item["id"] == grandparent] == [False]


async def test_override_death_partners_and_siblings(api_database):
    alice = await member(api_database, "alice")
    old_child = await person(alice, "OldChild", "1900")
    (parent,) = await ancestors(alice, old_child, "Parent", 1)

    page = await alice.ok("PATCH", f"/api/people/{parent}", {"living_override": True})
    assert page["living"] is True
    assert page["living_override"] is True
    assert page["living_derived"]["living"] is False
    assert page["living_derived"]["reason"] == "descendant_born"
    listed = await alice.ok("GET", "/api/people", living="true", limit=50)
    assert parent in {item["id"] for item in listed["items"]}
    young = await person(alice, "Young", "1990", living_override=False)
    page = await alice.ok("GET", f"/api/people/{young}")
    assert (page["living"], page["living_derived"]["living"]) == (False, True)

    died = await alice.person(name("Died"), birth=vital("1990"), death=vital("2020"))
    assert (died["living"], died["living_derived"]["reason"], died["living_derived"]["year"]) == (
        False,
        "death_recorded",
        2020,
    )

    widow = await person(alice, "Widow")
    husband = await person(alice, "Husband", "1910")
    await family(alice, husband, widow)
    assert await derived(alice, widow) == {
        "living": False,
        "reason": "relative_born",
        "year": 1910,
        "relative": ref(husband, "Husband"),
        "relation": "partner",
        "generations": None,
        "date": "1910",
    }
    sister = await person(alice, "Sister", "1912")
    brother = await person(alice, "Brother")
    young_wife = await person(alice, "YoungWife", "1925")
    await family(alice, await person(alice, "Father"), children=[sister, brother])
    await family(alice, brother, young_wife)
    found = await derived(alice, brother)
    assert (found["reason"], found["relation"], found["relative"]["id"]) == (
        "relative_born",
        "sibling",
        sister,
    )
    # 101 years: a partner that old can still be alive.
    assert (await derived(alice, young_wife))["living"] is True


async def test_an_approximate_birth_names_its_date_and_its_latest_year(api_database):
    alice = await member(api_database, "alice")
    child = await person(alice, "Abt1890", "ABT 1890")
    (parent,) = await ancestors(alice, child, "P", 1)
    page = await alice.ok("GET", f"/api/people/{parent}")
    # abt. 1890 can mean up to 1895: the year does the math, the date is what to show.
    found = page["living_derived"]
    assert (found["reason"], found["year"], found["date"]) == ("descendant_born", 1895, "abt. 1890")
    assert page["oldest_line"] == {
        "person": ref(child, "Abt1890"),
        "year": 1895,
        "generations": 1,
        "date": "abt. 1890",
        "latest": "1895-12-31",
    }
    own = (await alice.ok("GET", f"/api/people/{child}"))["living_derived"]
    assert (own["reason"], own["year"], own["date"]) == ("born_over_110", 1895, "abt. 1890")
    died = await alice.person(name("Died"), death=vital("ABT 1950"))
    assert (died["living_derived"]["year"], died["living_derived"]["date"]) == (1950, "abt. 1950")
