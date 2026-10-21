"""Linking a partner with the children's relation to them is one command."""

from __future__ import annotations

import pytest

from tests.family_support import member, name

pytestmark = pytest.mark.asyncio


async def _person(alice, given: str) -> str:
    return (await alice.ok("POST", "/api/people", {"names": [name(given, "Rudenko")]}))["id"]


async def test_linking_partner1_sets_only_the_relation_to_partner1(api_database):
    alice = await member(api_database, "alice")
    father, child, stepmother = [
        await _person(alice, given) for given in ("Ivan", "Petro", "Oksana")
    ]
    family = await alice.ok(
        "POST", "/api/families", {"partner2_id": father, "children": [{"person_id": child}]}
    )
    linked = await alice.ok(
        "PATCH",
        f"/api/families/{family['id']}",
        {"partner1_id": stepmother, "children_relation": "adopted"},
    )
    assert linked["partner1"]["id"] == stepmother
    assert [(c["relation1"], c["relation2"]) for c in linked["children"]] == [("adopted", "birth")]


async def _relations(alice, family_id: str) -> tuple[str | None, list[str]]:
    family = await alice.ok("GET", f"/api/families/{family_id}")
    partner2 = family["partner2"]["id"] if family["partner2"] else None
    return partner2, [child["relation2"] for child in family["children"]]


async def test_a_refused_partner_leaves_the_childrens_relations_alone(api_database):
    alice = await member(api_database, "alice")
    mother, first, second, other, new = [
        await _person(alice, given) for given in ("Olena", "Iryna", "Andrii", "Taras", "Roman")
    ]
    family = await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": mother, "children": [{"person_id": first}, {"person_id": second}]},
    )
    existing = await alice.ok(
        "POST", "/api/families", {"partner1_id": mother, "partner2_id": other}
    )

    status, code, params = await alice.refused(
        "PATCH",
        f"/api/families/{family['id']}",
        {"partner2_id": other, "children_relation": "adopted"},
    )
    assert (status, code, params["family_id"]) == (409, "family.duplicate_pair", existing["id"])
    assert await _relations(alice, family["id"]) == (None, ["birth", "birth"])

    await alice.ok(
        "PATCH",
        f"/api/families/{family['id']}",
        {"partner2_id": new, "children_relation": "adopted"},
    )
    assert await _relations(alice, family["id"]) == (new, ["adopted", "adopted"])


async def test_a_third_birth_parent_through_the_link_is_refused_whole(api_database):
    alice = await member(api_database, "alice")
    father, mother, stepmother, child, newcomer = [
        await _person(alice, given) for given in ("Ivan", "Hanna", "Oksana", "Petro", "Vasyl")
    ]
    await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": father, "partner2_id": mother, "children": [{"person_id": child}]},
    )
    family = await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": stepmother, "children": [{"person_id": child, "relation1": "foster"}]},
    )

    status, code, params = await alice.refused(
        "PATCH",
        f"/api/families/{family['id']}",
        {"partner2_id": newcomer, "children_relation": "birth"},
    )
    assert (status, code, params["path"]) == (
        422,
        "family.too_many_birth_parents",
        "children_relation",
    )
    assert await _relations(alice, family["id"]) == (None, ["birth"])


async def test_the_relation_needs_one_partner_in_the_patch(api_database):
    alice = await member(api_database, "alice")
    mother, child = [await _person(alice, given) for given in ("Olena", "Iryna")]
    family = await alice.ok(
        "POST", "/api/families", {"partner1_id": mother, "children": [{"person_id": child}]}
    )
    status, _, _ = await alice.refused(
        "PATCH", f"/api/families/{family['id']}", {"children_relation": "adopted"}
    )
    assert status == 422
