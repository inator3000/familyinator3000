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
        "family_id": made["id"],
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


async def test_a_slip_made_through_a_parent_link_is_told_by_that_link(api_database):
    """Rei r1 on #87: G and B are partners; G becomes M's parent, then M becomes B's
    parent. The second link makes G B's grandfather, so its answer says so."""

    alice = await member(api_database, "alice")
    g = await alice.person({"type": "birth", "given": "Григорій", "surname": "Ткач"}, sex="male")
    b = await alice.person({"type": "birth", "given": "Оксана", "surname": "Ткач"}, sex="female")
    m = await alice.person({"type": "birth", "given": "Марія", "surname": "Ткач"}, sex="female")
    couple = await alice.ok(
        "POST", "/api/families", {"partner1_id": g["id"], "partner2_id": b["id"]}
    )
    assert couple["warnings"] == []
    first = await alice.ok(
        "POST", f"/api/people/{m['id']}/relatives", {"relation": "parent", "person_id": g["id"]}
    )
    assert first["family"]["warnings"] == []

    second = await alice.ok(
        "POST", f"/api/people/{b['id']}/relatives", {"relation": "parent", "person_id": m["id"]}
    )

    assert second["family"]["warnings"] == [
        {
            "code": "family.partner_is_relative",
            "message": "Григорій Ткач is Оксана Ткач’s grandfather",
            "family_id": couple["id"],
            "ancestor_id": g["id"],
            "descendant_id": b["id"],
        }
    ]
    # Told once: a later change in the same line does not repeat an old slip.
    again = await alice.ok(
        "PATCH", f"/api/families/{second['family']['id']}", {"note": "Метрична книга"}
    )
    assert again["warnings"] == []


async def test_a_merge_that_makes_the_slip_says_so_before_and_after(api_database):
    """Rei r2 on #87: G and B are partners, G is M's parent, and B2 (a second Оксана
    Ткач) is M's child. Merging B2 into B makes G B's grandfather: the preview, where
    the member decides, and the merge's answer say so."""

    alice = await member(api_database, "alice")

    async def person(given, sex):
        return (await alice.person({"type": "birth", "given": given, "surname": "Ткач"}, sex=sex))[
            "id"
        ]

    g, b, m, b2 = (
        await person("Григорій", "male"),
        await person("Оксана", "female"),
        await person("Марія", "female"),
        await person("Оксана", "female"),
    )
    couple = await alice.ok("POST", "/api/families", {"partner1_id": g, "partner2_id": b})
    await alice.ok("POST", f"/api/people/{m}/relatives", {"relation": "parent", "person_id": g})
    await alice.ok("POST", f"/api/people/{b2}/relatives", {"relation": "parent", "person_id": m})
    expected = [
        {
            "code": "family.partner_is_relative",
            "message": "Григорій Ткач is Оксана Ткач’s grandfather",
            "family_id": couple["id"],
            "ancestor_id": g,
            "descendant_id": b,
        }
    ]

    preview = await alice.ok("POST", f"/api/people/{b2}/merge-preview", {"into": b})
    assert preview["warnings"] == expected
    merged = await alice.ok("POST", f"/api/people/{b2}/merge", {"into": b})
    assert merged["warnings"] == expected
    # A slip already on the merged person is not one the merge made (Rei r3 on #87):
    # X is B3's grandfather and already her partner; B3 merged into an unrelated B4.
    x, mid, b3, b4 = (
        await person("Ярема", "male"),
        await person("Ліна", "female"),
        await person("Олеся", "female"),
        await person("Олеся", "female"),
    )
    await alice.ok("POST", f"/api/people/{mid}/relatives", {"relation": "parent", "person_id": x})
    await alice.ok("POST", f"/api/people/{b3}/relatives", {"relation": "parent", "person_id": mid})
    await alice.ok("POST", "/api/families", {"partner1_id": x, "partner2_id": b3})
    preview = await alice.ok("POST", f"/api/people/{b3}/merge-preview", {"into": b4})
    assert preview["warnings"] == []
    # A merge that makes no new slip says nothing.
    other = await person("Іван", "male")
    twin = await person("Іван", "male")
    assert (await alice.ok("POST", f"/api/people/{twin}/merge", {"into": other}))["warnings"] == []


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
