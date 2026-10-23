"""A partner who is the other partner's own ancestor (Misaka 19173, B-P3-2): the
family is saved, and every answer that shows it carries a warning that says what
the two are to each other, in the member's relation language. Fictional people.
"""

from __future__ import annotations

import pytest

from tests.family_support import kovalenko, member

pytestmark = pytest.mark.asyncio


async def test_a_partner_of_ones_own_ancestor_is_saved_with_a_warning(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    # Petro Hryhorovych and Kateryna are Andrii's great-grandparents.
    made = await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": family["andrii"], "partner2_id": family["kateryna"], "kind": "partners"},
    )
    andrii, kateryna = made["partner1"]["display_name"], made["partner2"]["display_name"]
    expected = {
        "code": "family.partner_is_relative",
        "message": f"{kateryna} is {andrii}’s great-grandmother",
        "ancestor_id": family["kateryna"],
        "descendant_id": family["andrii"],
    }
    assert made["warnings"] == [expected]
    # Kept: the family is there and says the same each time it is opened.
    assert (await alice.ok("GET", f"/api/families/{made['id']}"))["warnings"] == [expected]

    # In Ukrainian relation names: both people in the nominative.
    await alice.ok("PATCH", "/api/me/tree-settings", {"relation_language": "uk"})
    shown = await alice.ok("GET", f"/api/families/{made['id']}")
    assert shown["warnings"][0]["message"] == f"{kateryna} — прабаба, {andrii} — правнук"


async def test_the_quick_add_and_a_linked_partner_warn_too(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    added = await alice.ok(
        "POST",
        f"/api/people/{family['petro_h']}/relatives",
        {"relation": "partner", "person_id": family["oksana"]},
    )
    petro, oksana = added["family"]["partner1"]["display_name"], added["person"]["display_name"]
    assert [(w["ancestor_id"], w["message"]) for w in added["family"]["warnings"]] == [
        (family["petro_h"], f"{petro} is {oksana}’s great-grandfather")
    ]

    # Linking the second partner into a family that has one.
    alone = await alice.ok("POST", "/api/families", {"partner1_id": family["mykola"]})
    assert alone["warnings"] == []
    linked = await alice.ok(
        "PATCH", f"/api/families/{alone['id']}", {"partner2_id": family["iryna"]}
    )
    mykola, iryna = linked["partner1"]["display_name"], linked["partner2"]["display_name"]
    assert [w["message"] for w in linked["warnings"]] == [f"{mykola} is {iryna}’s grandfather"]


async def test_an_unrelated_partner_has_no_warning(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    # Liudmyla is Andrii's father's first wife: his stepmother, not his ancestor.
    made = await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": family["andrii"], "partner2_id": family["liudmyla"], "kind": "partners"},
    )
    assert made["warnings"] == []
    assert (await alice.ok("GET", f"/api/families/{family.families['natalia']}"))["warnings"] == []
