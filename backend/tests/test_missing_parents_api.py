"""The parents a person lacks, on their page as the tree and the research counters
count them: the birth family and its empty slots, even after a birth parent is
unlinked from a family that keeps an adoptive, foster or unknown one (PR #55 r3)."""

from __future__ import annotations

import pytest

from tests.family_support import member, name

pytestmark = pytest.mark.asyncio


async def _person(alice, given: str, sex: str) -> str:
    return (await alice.person(name(given, "Melnyk"), sex=sex))["id"]


async def _family(alice, *partners: str | None, children: list[dict] | None = None) -> str:
    payload = {"partner1_id": partners[0], "partner2_id": partners[1], "children": children or []}
    return (await alice.ok("POST", "/api/families", payload))["id"]


async def _missing(alice, person_id: str) -> dict:
    return (await alice.ok("GET", f"/api/people/{person_id}"))["missing_parents"]


async def _tree_missing(alice, person_id: str) -> dict | None:
    tree = await alice.ok("GET", "/api/tree", focus=person_id, mode="direct")
    return next((item for item in tree["missing_parents"] if item["person_id"] == person_id), None)


@pytest.mark.parametrize("relation", ["adopted", "foster", "unknown"])
async def test_an_unlinked_birth_parent_leaves_one_slot_and_the_new_parent_fills_it(
    api_database, relation
):
    alice = await member(api_database, "alice")
    vasyl = await _person(alice, "Vasyl", "male")
    iryna = await _person(alice, "Iryna", "female")
    ostap = await _person(alice, "Ostap", "male")
    family = await _family(
        alice,
        vasyl,
        iryna,
        children=[{"person_id": ostap, "relation1": "birth", "relation2": relation}],
    )
    await alice.ok("PATCH", f"/api/families/{family}", {"partner1_id": None})

    # The page offers a father only, into the family that keeps Iryna, as the tree counts it.
    assert await _missing(alice, ostap) == {
        "family_id": family,
        "missing": 1,
        "father": True,
        "mother": False,
    }
    tree = await _tree_missing(alice, ostap)
    assert tree is not None
    assert (tree["family_id"], tree["missing"]) == (family, 1)

    father = await alice.ok(
        "POST",
        f"/api/people/{ostap}/relatives",
        {"relation": "parent", "person": {"names": [name("Taras", "Melnyk")], "sex": "male"}},
    )
    assert father["family"]["id"] == family
    record = await alice.ok("GET", f"/api/people/{ostap}")
    assert [item["family_id"] for item in record["relatives"]["parents"]] == [family]
    assert {parent["person"]["id"] for parent in record["relatives"]["parents"][0]["parents"]} == {
        father["person"]["id"],
        iryna,
    }
    assert record["missing_parents"] == {
        "family_id": family,
        "missing": 0,
        "father": False,
        "mother": False,
    }
    assert await _tree_missing(alice, ostap) is None


async def test_the_ordinary_cases_count_as_before(api_database):
    alice = await member(api_database, "alice")
    petro = await _person(alice, "Petro", "male")
    hanna = await _person(alice, "Hanna", "female")
    kit = await _person(alice, "Kit", "unknown")
    orphan = await _person(alice, "Orest", "male")
    both = await _person(alice, "Bohdan", "male")
    mothers = await _person(alice, "Marta", "female")
    unknowns = await _person(alice, "Ulas", "male")
    adopted = await _person(alice, "Arsen", "male")

    # Arsen is the couple's adopted son only: no birth family, so both birth parents are missing.
    both_family = await _family(
        alice,
        petro,
        hanna,
        children=[
            {"person_id": both},
            {"person_id": adopted, "relation1": "adopted", "relation2": "adopted"},
        ],
    )
    mother_family = await _family(alice, None, hanna, children=[{"person_id": mothers}])
    unknown_family = await _family(alice, kit, None, children=[{"person_id": unknowns}])

    cases = {
        orphan: {"family_id": None, "missing": 2, "father": True, "mother": True},
        both: {"family_id": both_family, "missing": 0, "father": False, "mother": False},
        mothers: {"family_id": mother_family, "missing": 1, "father": True, "mother": False},
        # A parent of unknown sex: either slot may be the free one.
        unknowns: {"family_id": unknown_family, "missing": 1, "father": True, "mother": True},
        adopted: {"family_id": None, "missing": 2, "father": True, "mother": True},
    }
    for person_id, expected in cases.items():
        assert await _missing(alice, person_id) == expected, person_id
        tree = await _tree_missing(alice, person_id)
        counted = (tree["family_id"], tree["missing"]) if tree else (expected["family_id"], 0)
        assert counted == (expected["family_id"], expected["missing"]), person_id
