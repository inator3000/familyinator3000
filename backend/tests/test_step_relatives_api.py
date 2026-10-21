"""Step relatives over HTTP: no request can store a step link; a step-parent is a
partner of the child's parent, named by kinship and listed on both person pages;
the child of a single parent still lacks a parent in research and can get one."""

from __future__ import annotations

import pytest

from tests.family_support import member, name

pytestmark = pytest.mark.asyncio


async def _person(alice, given: str, sex: str) -> str:
    return (await alice.person(name(given, "Hnatiuk"), sex=sex))["id"]


async def _relative(alice, of: str, relation: str, **payload) -> dict:
    return await alice.ok("POST", f"/api/people/{of}/relatives", {"relation": relation, **payload})


async def test_no_request_stores_a_step_link(api_database):
    alice = await member(api_database, "alice")
    ivan, petro, oksana = [
        await _person(alice, given, sex)
        for given, sex in (("Ivan", "male"), ("Petro", "male"), ("Oksana", "female"))
    ]
    status, _code, _params = await alice.refused(
        "POST",
        f"/api/people/{petro}/relatives",
        {"relation": "parent", "person_id": oksana, "child_relation": "step"},
    )
    assert status == 422
    family = await alice.ok("POST", "/api/families", {"partner1_id": ivan})
    status, _code, _params = await alice.refused(
        "POST", f"/api/families/{family['id']}/children", {"person_id": petro, "relation1": "step"}
    )
    assert status == 422
    await alice.ok("POST", f"/api/families/{family['id']}/children", {"person_id": petro})
    status, _code, _params = await alice.refused(
        "PATCH", f"/api/families/{family['id']}/children/{petro}", {"relation1": "step"}
    )
    assert status == 422
    status, _code, _params = await alice.refused(
        "PATCH",
        f"/api/families/{family['id']}",
        {"partner2_id": oksana, "children_relation": "step"},
    )
    assert status == 422
    stored = await alice.ok("GET", f"/api/families/{family['id']}")
    assert stored["partner2"] is None
    assert [(c["relation1"], c["relation2"]) for c in stored["children"]] == [("birth", "birth")]


async def _ivans_family(alice) -> dict[str, str]:
    """Ivan's son Petro (his mother unknown); Ivan's wife Oksana, her son Lev by
    Bohdan; Ivan and Oksana's daughter Marta."""

    people = {
        key: await _person(alice, key.capitalize(), sex)
        for key, sex in (
            ("ivan", "male"),
            ("petro", "male"),
            ("oksana", "female"),
            ("lev", "male"),
            ("bohdan", "male"),
            ("marta", "female"),
        )
    }
    await _relative(alice, people["ivan"], "child", person_id=people["petro"])
    couple = await _relative(alice, people["ivan"], "partner", person_id=people["oksana"])
    await alice.ok("PATCH", f"/api/families/{couple['family']['id']}", {"kind": "married"})
    await alice.ok(
        "POST", f"/api/families/{couple['family']['id']}/children", {"person_id": people["marta"]}
    )
    await alice.ok(
        "POST",
        "/api/families",
        {
            "partner1_id": people["bohdan"],
            "partner2_id": people["oksana"],
            "children": [{"person_id": people["lev"]}],
        },
    )
    people["couple"] = couple["family"]["id"]
    return people


async def test_kinship_names_step_relatives_through_the_marriage(api_database):
    alice = await member(api_database, "alice")
    people = await _ivans_family(alice)

    await alice.ok("PUT", "/api/me/home-person", {"person_id": people["petro"]})
    tree = await alice.ok("GET", "/api/tree", focus=people["petro"], mode="all")
    kinship = {person["id"]: person["kinship"] for person in tree["people"]}
    assert kinship[people["oksana"]] == {"name": "stepmother", "coefficient": None, "blood": False}
    assert kinship[people["lev"]] == {"name": "stepbrother", "coefficient": None, "blood": False}
    assert kinship[people["marta"]]["name"] == "half-sister"

    await alice.ok("PUT", "/api/me/home-person", {"person_id": people["oksana"]})
    tree = await alice.ok("GET", "/api/tree", focus=people["oksana"], mode="all")
    kinship = {person["id"]: person["kinship"] for person in tree["people"]}
    assert kinship[people["petro"]] == {"name": "stepson", "coefficient": None, "blood": False}


async def test_a_single_parents_child_lacks_a_parent_and_gets_a_mother(api_database):
    alice = await member(api_database, "alice")
    people = await _ivans_family(alice)

    tree = await alice.ok("GET", "/api/tree", focus=people["petro"], mode="direct")
    slots = {item["person_id"]: item["missing"] for item in tree["missing_parents"]}
    assert slots[people["petro"]] == 1
    mother = await _relative(
        alice,
        people["petro"],
        "parent",
        person={"names": [name("Hanna", "Hnatiuk")], "sex": "female"},
    )
    assert {mother["family"]["partner1"]["id"], mother["family"]["partner2"]["id"]} == {
        people["ivan"],
        mother["person"]["id"],
    }
    tree = await alice.ok("GET", "/api/tree", focus=people["petro"], mode="direct")
    assert people["petro"] not in {item["person_id"] for item in tree["missing_parents"]}


async def test_person_pages_list_the_step_parent_and_the_stepchildren(api_database):
    alice = await member(api_database, "alice")
    people = await _ivans_family(alice)

    petro = (await alice.ok("GET", f"/api/people/{people['petro']}"))["relatives"]
    (step_parent,) = petro["step_parents"]
    assert step_parent["person"]["id"] == people["oksana"]
    assert step_parent["parent"]["id"] == people["ivan"]
    assert (step_parent["family_id"], step_parent["kind"]) == (people["couple"], "married")
    assert step_parent["ended"] is False
    # Siblings stay as they were: Marta half, Lev step.
    assert {(s["person"]["id"], s["kind"]) for s in petro["siblings"]} == {
        (people["marta"], "half"),
        (people["lev"], "step"),
    }

    oksana = (await alice.ok("GET", f"/api/people/{people['oksana']}"))["relatives"]
    by_partner = {family["partner"]["id"]: family for family in oksana["families"]}
    with_ivan = by_partner[people["ivan"]]
    assert [c["person"]["id"] for c in with_ivan["children"]] == [people["marta"]]
    assert [(c["person"]["id"], c["family_id"]) for c in with_ivan["stepchildren"]] == [
        (people["petro"], petro["parents"][0]["family_id"])
    ]
    # Lev is her own son: no stepchildren in the family with Bohdan.
    assert by_partner[people["bohdan"]]["stepchildren"] == []
    assert oksana["step_parents"] == []

    # Marta's parents are Ivan and Oksana; her mother's other partner Bohdan is her
    # step-parent, her father is not.
    marta = (await alice.ok("GET", f"/api/people/{people['marta']}"))["relatives"]
    assert [(p["person"]["id"], p["parent"]["id"]) for p in marta["step_parents"]] == [
        (people["bohdan"], people["oksana"])
    ]
    # Lev's mother's husband Ivan is his stepfather; for Bohdan, Oksana's daughter
    # Marta is a stepchild, Ivan's son Petro is not.
    lev = (await alice.ok("GET", f"/api/people/{people['lev']}"))["relatives"]
    assert [p["person"]["id"] for p in lev["step_parents"]] == [people["ivan"]]
    bohdan = (await alice.ok("GET", f"/api/people/{people['bohdan']}"))["relatives"]
    assert [c["person"]["id"] for c in bohdan["families"][0]["stepchildren"]] == [people["marta"]]


async def test_a_parents_partner_who_is_also_a_parent_is_no_step_parent(api_database):
    alice = await member(api_database, "alice")
    ivan, hanna, petro = [
        await _person(alice, given, sex)
        for given, sex in (("Ivan", "male"), ("Hanna", "female"), ("Petro", "male"))
    ]
    # Petro is Ivan's son by birth and Hanna's adopted son, in two families,
    # and Ivan and Hanna are a couple.
    await alice.ok(
        "POST", "/api/families", {"partner1_id": ivan, "children": [{"person_id": petro}]}
    )
    await alice.ok(
        "POST",
        "/api/families",
        {"partner2_id": hanna, "children": [{"person_id": petro, "relation2": "adopted"}]},
    )
    await alice.ok("POST", "/api/families", {"partner1_id": ivan, "partner2_id": hanna})
    relatives = (await alice.ok("GET", f"/api/people/{petro}"))["relatives"]
    assert relatives["step_parents"] == []
    hanna_page = (await alice.ok("GET", f"/api/people/{hanna}"))["relatives"]
    (couple,) = [f for f in hanna_page["families"] if f["partner"]]
    assert couple["stepchildren"] == []
