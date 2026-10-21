"""People, their names, derived summaries and relatives on the Kovalenko family."""

from __future__ import annotations

import pytest

from tests.family_support import kovalenko, member, name, vital

pytestmark = pytest.mark.asyncio


def by_id(items, key="id"):
    return {item[key]: item for item in items}


async def test_relatives_classify_half_siblings_and_keep_step_children_apart(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)

    mykola = await alice.ok("GET", f"/api/people/{family['mykola']}")
    siblings = mykola["relatives"]["siblings"]
    assert [(s["person"]["id"], s["kind"]) for s in siblings] == [(family["lidiia"], "half")]
    assert [p["id"] for p in siblings[0]["through"]] == [family["kateryna"]]
    parents = mykola["relatives"]["parents"]
    assert {p["person"]["id"] for p in parents[0]["parents"]} == {
        family["petro_h"],
        family["kateryna"],
    }
    assert {p["relation"] for p in parents[0]["parents"]} == {"birth"}
    (marriage,) = mykola["relatives"]["families"]
    assert marriage["partner"]["id"] == family["hanna"]
    assert marriage["marriage"]["date"]["display"] == "12 Oct 1947"
    assert [c["person"]["id"] for c in marriage["children"]] == [
        family["petro_m"],
        family["olha"],
        family["ivan_m"],
    ]

    andrii = await alice.ok("GET", f"/api/people/{family['andrii']}")
    kinds = {s["person"]["id"]: s for s in andrii["relatives"]["siblings"]}
    assert kinds[family["oksana"]]["kind"] == "full"
    assert kinds[family["iryna"]]["kind"] == "half"
    assert [p["id"] for p in kinds[family["iryna"]]["through"]] == [family["petro_m"]]

    natalia = await alice.ok("GET", f"/api/people/{family['natalia']}")
    (union,) = natalia["relatives"]["families"]
    children = {c["person"]["id"] for c in union["children"]}
    assert children == {family["andrii"], family["oksana"]}
    assert family["iryna"] not in children

    petro = await alice.ok("GET", f"/api/people/{family['petro_m']}")
    first, second = petro["relatives"]["families"]
    assert first["partner"]["id"] == family["liudmyla"]
    assert first["ended"] is True
    assert first["divorce"]["date"]["display"] == "1980"
    assert second["ended"] is False


async def test_summary_lifespans_living_and_conflicts(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    page = await alice.ok("GET", "/api/people", limit=200)
    people = by_id(page["items"])
    summary = {key: people[pid] for key, pid in family.people.items()}

    assert summary["mykola"]["lifespan"] == "1921–1998"
    assert summary["mykola"]["conflict"] is True
    assert summary["mykola"]["conflicts"] == ["birth"]
    assert summary["mykola"]["birth"]["date"]["display"] == "14 May 1921"
    assert summary["mykola"]["age_at_death"] == 76
    assert summary["mykola"]["occupation"] == "Fitter"
    assert summary["petro_h"]["lifespan"] == "abt. 1890–1933"
    assert summary["petro_h"]["approx"] is True
    assert summary["hryhorii"]["lifespan"] == "abt. 1860–bef. 1920"
    assert summary["paraskeviia"]["lifespan"] == "abt. 1865–?"
    assert summary["mariia"]["lifespan"] == "no dates"
    assert summary["olha"]["lifespan"] == "b. 1952"

    assert summary["hryhorii"]["living"] is False
    # No death recorded: abt. 1865 is more than 110 years ago.
    assert summary["paraskeviia"]["living"] is False
    # No dates at all, but her daughter was born in 1895.
    assert summary["mariia"]["living"] is False
    assert summary["andrii"]["living"] is True
    assert summary["andrii"]["age"] is not None

    newcomer = await alice.person(name("Taras", "Kovalenko"))
    assert newcomer["living"] is True
    assert newcomer["lifespan"] == "no dates"

    # Married women show their birth surname on tree nodes.
    assert summary["hanna"]["display_name"] == "Hanna Ivanivna Kovalenko"
    assert summary["hanna"]["birth_surname"] == "Shevchuk"
    assert summary["paraskeviia"]["birth_surname"] == "unknown"
    assert {(n["type"], n["script"]) for n in summary["hanna"]["other_names"]} == {
        ("birth", "latin"),
        ("birth", "cyrillic"),
    }

    # "abt. 1890" and "1891" can both be true: no conflict.
    await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "birth",
            "date": {"text": "1891"},
            "participants": [{"person_id": family["petro_h"]}],
        },
    )
    petro = await alice.ok("GET", f"/api/people/{family['petro_h']}")
    assert petro["conflict"] is False


async def test_preferred_event_switches_the_lifespan(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    card = family.events["mykola.birth_card"]

    event = await alice.ok("POST", f"/api/events/{card}/preferred", {"person_id": family["mykola"]})
    assert [p["preferred"] for p in event["participants"]] == [True]
    mykola = await alice.ok("GET", f"/api/people/{family['mykola']}")
    assert mykola["lifespan"] == "1923–1998"
    births = [e for e in mykola["events"] if e["type"] == "birth"]
    assert sorted(e["preferred"] for e in births) == [False, True]

    status, code, _params = await alice.refused(
        "POST", f"/api/events/{card}/preferred", {"person_id": family["hanna"]}
    )
    assert (status, code) == (422, "event.not_a_principal")

    # Deleting the preferred claim hands the preference back to the other.
    await alice.ok("DELETE", f"/api/events/{card}")
    mykola = await alice.ok("GET", f"/api/people/{family['mykola']}")
    assert mykola["lifespan"] == "1921–1998"
    assert mykola["conflict"] is False


async def test_search_matches_every_name_across_scripts(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)

    async def found(q: str) -> set[str]:
        page = await alice.ok("GET", "/api/people", q=q, limit=200)
        return {item["id"] for item in page["items"]}

    assert {family["mykola"], family["hanna"]} <= await found("Коваленко")
    hanna = await found("Hanna")
    assert family["hanna"] in hanna
    assert await found("ганна") == hanna
    assert family["hanna"] in await found("shevchuk")
    assert family["hanna"] in await found("Шевчук іванівна")
    assert family["mykola"] in await found("mykola kovalenko")
    assert family["mykola"] in await found("николай")
    assert family["iryna"] in await found("kovalenko iryna")
    assert family["hanna"] not in await found("hanna ruban")
    assert await found("Paraskevìia") == {family["paraskeviia"]}


async def test_filters_sorts_and_pages(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)

    conflicted = await alice.ok("GET", "/api/people", conflicts="true")
    assert [item["id"] for item in conflicted["items"]] == [family["mykola"]]
    living = await alice.ok("GET", "/api/people", living="true", limit=200)
    assert {item["id"] for item in living["items"]} == {
        family[key]
        for key in ("olha", "ivan_m", "liudmyla", "natalia", "iryna", "andrii", "oksana")
    }
    orphans = await alice.ok("GET", "/api/people", missing_parents="true", limit=200)
    assert family["hryhorii"] in {item["id"] for item in orphans["items"]}
    assert family["mykola"] not in {item["id"] for item in orphans["items"]}

    by_birth = await alice.ok("GET", "/api/people", sort="birth", limit=3)
    assert [item["id"] for item in by_birth["items"]] == [
        family["hryhorii"],
        family["paraskeviia"],
        family["fedir"],
    ]
    seen, cursor = [], None
    while True:
        page = await alice.ok("GET", "/api/people", sort="name", limit=7, cursor=cursor)
        assert page["total"] == len(family.people)
        seen += [item["id"] for item in page["items"]]
        if not page["has_more"]:
            break
        cursor = page["next_cursor"]
    assert sorted(seen) == sorted(family.people.values())
    assert len(seen) == len(set(seen))
    # Unknown surnames sort last.
    assert set(seen[-2:]) == {family["paraskeviia"], family["mariia"]}

    status, _code, _params = await alice.refused(
        "GET", "/api/people", sort="birth", limit=7, cursor=cursor
    )
    assert status == 400


async def test_summary_names_the_script_of_the_primary_name(api_database):
    # The client tells "the same name in another script" from a birth name by this, so a
    # Cyrillic married name over a Cyrillic birth name is not "another script" (Misaka 18618).
    alice = await member(api_database, "alice")
    nina = await alice.person(
        name("Ніна", "Гаврилюк", "Степанівна", type="married"),
        name("Ніна", "Левчук", "Степанівна"),
        sex="female",
    )
    mykola = await alice.person(
        name("Mykola", "Kovalenko", "Petrovych"), name("Микола", "Коваленко", "Петрович")
    )
    assert nina["display_script"] == "cyrillic"
    assert [(n["type"], n["script"]) for n in nina["other_names"]] == [("birth", "cyrillic")]
    assert mykola["display_script"] == "latin"
    listed = {item["id"]: item for item in (await alice.ok("GET", "/api/people"))["items"]}
    assert listed[nina["id"]]["display_script"] == "cyrillic"
    assert listed[mykola["id"]]["display_script"] == "latin"


async def test_names_patch_keeps_ids_and_moves_updated_at(api_database):
    alice = await member(api_database, "alice")
    person = await alice.person(
        name("Hanna", "Shevchuk", "Ivanivna"),
        birth=vital("19 OCT 1926", "Lubny"),
        sex="female",
    )
    birth_name = person["names"][0]
    patched = await alice.ok(
        "PATCH",
        f"/api/people/{person['id']}",
        {
            "names": [
                name("Hanna", "Kovalenko", "Ivanivna", type="married"),
                {**name("Hanna", "Shevchuk", "Ivanivna"), "id": birth_name["id"]},
            ]
        },
    )
    assert [n["type"] for n in patched["names"]] == ["married", "birth"]
    assert patched["names"][1]["id"] == birth_name["id"]
    assert patched["display_name"] == "Hanna Ivanivna Kovalenko"
    assert patched["birth_surname"] == "Shevchuk"
    assert patched["updated_at"] > person["updated_at"]

    status, code, params = await alice.refused(
        "PATCH",
        f"/api/people/{person['id']}",
        {"names": [{**name("X"), "id": person["id"]}]},
    )
    assert (status, code, params["path"]) == (422, "person.name_not_found", "names[0].id")
    status, _code, _params = await alice.refused(
        "PATCH", f"/api/people/{person['id']}", {"names": []}
    )
    assert status == 422

    # A date beyond the calendar's ends is the client's error, not a 500.
    status, _code, _params = await alice.refused(
        "POST", "/api/people", {"names": [name("Adam")], "birth": vital("BEF 1")}
    )
    assert status == 422
