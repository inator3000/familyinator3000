"""The graph rules, the tree's quick add and what deletes take with them."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

from db.models import Event, EventParticipant, Family, FamilyChild
from tests.family_support import kovalenko, member, name

pytestmark = pytest.mark.asyncio


async def _count(database, model) -> int:
    async with database.session_factory() as db:
        return (await db.execute(select(func.count()).select_from(model))).scalar_one()


async def test_nobody_becomes_their_own_ancestor_through_any_relation(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    # Hryhorii as a foster child of his great-great-grandson: a circle all the same.
    foster = await alice.ok("POST", "/api/families", {"partner1_id": family["andrii"]})
    status, code, params = await alice.refused(
        "POST",
        f"/api/families/{foster['id']}/children",
        {"person_id": family["hryhorii"], "relation1": "foster"},
    )
    assert (status, code, params["path"]) == (422, "family.cycle", "person_id")
    status, code, params = await alice.refused(
        "POST",
        "/api/families",
        {
            "partner1_id": family["andrii"],
            "children": [
                {"person_id": family["lidiia"], "relation1": "adopted"},
                {"person_id": family["petro_h"], "relation1": "foster"},
            ],
        },
    )
    assert (status, code, params["path"]) == (422, "family.cycle", "children[1].person_id")
    # A foster link two generations down closes the circle too.
    step = await alice.ok(
        "POST", "/api/families", {"partner1_id": family["oksana"], "kind": "partners"}
    )
    status, code, params = await alice.refused(
        "POST",
        f"/api/families/{step['id']}/children",
        {"person_id": family["mykola"], "relation1": "foster"},
    )
    assert (status, code, params["path"]) == (422, "family.cycle", "person_id")
    # Moving a descendant into a partner slot above them as well.
    status, code, params = await alice.refused(
        "PATCH", f"/api/families/{family.families['petro_h']}", {"partner2_id": family["andrii"]}
    )
    assert (status, code, params["path"]) == (422, "family.cycle", "partner2_id")
    # A child cannot be a partner of its own family.
    status, code, params = await alice.refused(
        "POST",
        "/api/families",
        {"partner1_id": family["olha"], "children": [{"person_id": family["olha"]}]},
    )
    assert (status, code, params["path"]) == (
        422,
        "family.child_is_partner",
        "children[0].person_id",
    )


async def test_at_most_two_birth_parents(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    stranger = await alice.person(name("Vasyl", "Tkachenko"), sex="male")
    # A third parent by adoption is fine.
    adoptive = await alice.ok(
        "POST",
        "/api/families",
        {
            "partner1_id": stranger["id"],
            "children": [{"person_id": family["oksana"], "relation1": "adopted"}],
        },
    )
    assert adoptive["children"][0]["relation1"] == "adopted"
    # By birth it is not.
    status, code, params = await alice.refused(
        "PATCH",
        f"/api/families/{adoptive['id']}/children/{family['oksana']}",
        {"relation1": "birth"},
    )
    assert (status, code, params["path"]) == (422, "family.too_many_birth_parents", "relation1")
    status, code, params = await alice.refused(
        "POST",
        "/api/families",
        {"partner1_id": stranger["id"], "children": [{"person_id": family["andrii"]}]},
    )
    assert (status, code, params["path"]) == (
        422,
        "family.too_many_birth_parents",
        "children[0].person_id",
    )


async def test_one_family_per_pair_whatever_the_order(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    status, code, params = await alice.refused(
        "POST",
        "/api/families",
        {"partner1_id": family["hanna"], "partner2_id": family["mykola"]},
    )
    assert (status, code) == (409, "family.duplicate_pair")
    assert params["family_id"] == family.families["mykola"]
    status, code, params = await alice.refused(
        "POST",
        f"/api/people/{family['natalia']}/relatives",
        {"relation": "partner", "person_id": family["petro_m"]},
    )
    assert (status, code, params["family_id"]) == (
        409,
        "family.duplicate_pair",
        family.families["natalia"],
    )
    status, code, _params = await alice.refused(
        "POST", "/api/families", {"partner1_id": family["olha"], "partner2_id": family["olha"]}
    )
    assert (status, code) == (422, "family.same_partner")


async def test_quick_add_relatives(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)

    # parent: into the birth family's empty slot, or a new birth family.
    slot = await alice.ok(
        "POST",
        f"/api/people/{family['paraskeviia']}/relatives",
        {"relation": "parent", "person": {"names": [name("Ivan", "Hrytsai")], "sex": "male"}},
    )
    assert slot["family"]["partner1"]["id"] == slot["person"]["id"]
    assert [c["person"]["id"] for c in slot["family"]["children"]] == [family["paraskeviia"]]
    mother = await alice.ok(
        "POST",
        f"/api/people/{family['paraskeviia']}/relatives",
        {"relation": "parent", "person": {"names": [name("Tetiana")], "sex": "female"}},
    )
    assert mother["family"]["id"] == slot["family"]["id"]
    assert mother["family"]["partner2"]["id"] == mother["person"]["id"]
    status, code, params = await alice.refused(
        "POST",
        f"/api/people/{family['paraskeviia']}/relatives",
        {"relation": "parent", "person": {"names": [name("Third")]}},
    )
    assert (status, code, params["family_id"]) == (409, "family.full", slot["family"]["id"])
    # The refused call created nobody.
    page = await alice.ok("GET", "/api/people", q="Third")
    assert page["total"] == 0

    # partner: a new family with both.
    partner = await alice.ok(
        "POST",
        f"/api/people/{family['oksana']}/relatives",
        {"relation": "partner", "person": {"names": [name("Maksym", "Lysenko")]}},
    )
    assert {partner["family"]["partner1"]["id"], partner["family"]["partner2"]["id"]} == {
        family["oksana"],
        partner["person"]["id"],
    }

    # child: the only family; a family_id among several; a new single-parent one.
    child = await alice.ok(
        "POST",
        f"/api/people/{family['oksana']}/relatives",
        {"relation": "child", "person": {"names": [name("Sofiia", "Lysenko")]}},
    )
    assert child["family"]["id"] == partner["family"]["id"]
    status, code, params = await alice.refused(
        "POST",
        f"/api/people/{family['petro_m']}/relatives",
        {"relation": "child", "person": {"names": [name("Nobody")]}},
    )
    assert (status, code, params["path"]) == (422, "family.required", "family_id")
    status, code, params = await alice.refused(
        "POST",
        f"/api/people/{family['petro_m']}/relatives",
        {
            "relation": "child",
            "family_id": family.families["mykola"],
            "person": {"names": [name("Nobody")]},
        },
    )
    assert (status, code, params["path"]) == (422, "family.not_a_partner", "family_id")
    adopted = await alice.ok(
        "POST",
        f"/api/people/{family['petro_m']}/relatives",
        {
            "relation": "child",
            "family_id": family.families["natalia"],
            "child_relation": "adopted",
            "person": {"names": [name("Roman", "Kovalenko")]},
        },
    )
    roman = next(
        c for c in adopted["family"]["children"] if c["person"]["id"] == adopted["person"]["id"]
    )
    assert (roman["relation1"], roman["relation2"], roman["position"]) == ("adopted", "adopted", 2)
    single = await alice.ok(
        "POST",
        f"/api/people/{family['olha']}/relatives",
        {"relation": "child", "person": {"names": [name("Daryna")]}},
    )
    assert single["family"]["partner1"]["id"] == family["olha"]
    assert single["family"]["partner2"] is None

    # sibling: the birth family, or a parentless one.
    sister = await alice.ok(
        "POST",
        f"/api/people/{family['olha']}/relatives",
        {"relation": "sibling", "person": {"names": [name("Nina", "Kovalenko")]}},
    )
    assert sister["family"]["id"] == family.families["mykola"]
    lone = await alice.person(name("Orest"))
    sibling = await alice.ok(
        "POST",
        f"/api/people/{lone['id']}/relatives",
        {"relation": "sibling", "person": {"names": [name("Ostap")]}},
    )
    assert sibling["family"]["partner1"] is None and sibling["family"]["partner2"] is None
    assert {c["person"]["id"] for c in sibling["family"]["children"]} == {
        lone["id"],
        sibling["person"]["id"],
    }
    page = await alice.ok("GET", f"/api/people/{lone['id']}")
    assert [s["kind"] for s in page["relatives"]["siblings"]] == ["full"]

    # Linking an existing person runs the same rules.
    status, code, params = await alice.refused(
        "POST",
        f"/api/people/{family['mykola']}/relatives",
        {"relation": "parent", "person_id": family["andrii"]},
    )
    assert status == 409  # his birth family already has two parents
    status, code, params = await alice.refused(
        "POST",
        f"/api/people/{family['andrii']}/relatives",
        {"relation": "child", "person_id": family["hryhorii"]},
    )
    assert (status, code, params["path"]) == (422, "family.cycle", "person_id")


async def test_a_new_child_with_its_other_parent_chosen(api_database):
    alice = await member(api_database, "alice")
    taras = await alice.person(name("Тарас", "Мельник"), sex="male")
    olena = await alice.person(name("Олена", "Мельник"), sex="female")
    iryna = await alice.person(name("Ірина", "Гнатюк"), sex="female")
    couple = await alice.ok(
        "POST",
        f"/api/people/{taras['id']}/relatives",
        {"relation": "partner", "person_id": olena["id"]},
    )
    path = f"/api/people/{taras['id']}/relatives"

    # Without a partner: a new single-parent family beside the couple, and a new one again:
    # an existing partner-less family is joined by its family_id.
    alone = await alice.ok(
        "POST",
        path,
        {"relation": "child", "without_partner": True, "person": {"names": [name("Марко")]}},
    )
    assert alone["family"]["id"] != couple["family"]["id"]
    assert alone["family"]["partner1"]["id"] == taras["id"]
    assert alone["family"]["partner2"] is None
    again = await alice.ok(
        "POST",
        path,
        {"relation": "child", "without_partner": True, "person": {"names": [name("Лука")]}},
    )
    assert again["family"]["id"] not in {alone["family"]["id"], couple["family"]["id"]}
    assert [c["person"]["id"] for c in again["family"]["children"]] == [again["person"]["id"]]
    joined = await alice.ok(
        "POST",
        path,
        {
            "relation": "child",
            "family_id": alone["family"]["id"],
            "person": {"names": [name("Яким")]},
        },
    )
    assert [c["person"]["id"] for c in joined["family"]["children"]] == [
        alone["person"]["id"],
        joined["person"]["id"],
    ]

    # Someone else: a new couple of the two with the child in it, in one call.
    other = await alice.ok(
        "POST",
        path,
        {
            "relation": "child",
            "other_parent_id": iryna["id"],
            "child_relation": "adopted",
            "person": {"names": [name("Дарина")]},
        },
    )
    assert {other["family"]["partner1"]["id"], other["family"]["partner2"]["id"]} == {
        taras["id"],
        iryna["id"],
    }
    [darina] = other["family"]["children"]
    assert (darina["person"]["id"], darina["relation1"], darina["relation2"]) == (
        other["person"]["id"],
        "adopted",
        "adopted",
    )
    page = await alice.ok("GET", f"/api/people/{taras['id']}")
    assert len(page["relatives"]["families"]) == 4
    child = await alice.ok("GET", f"/api/people/{other['person']['id']}")
    assert {p["person"]["id"] for f in child["relatives"]["parents"] for p in f["parents"]} == {
        taras["id"],
        iryna["id"],
    }

    # A pair that already has a family is refused whole: the family is named, nobody is made.
    status, code, params = await alice.refused(
        "POST",
        path,
        {"relation": "child", "other_parent_id": olena["id"], "person": {"names": [name("Ніхто")]}},
    )
    assert (status, code, params["path"], params["family_id"]) == (
        409,
        "family.duplicate_pair",
        "other_parent_id",
        couple["family"]["id"],
    )
    assert (await alice.ok("GET", "/api/people", q="Ніхто"))["total"] == 0

    # The other parent may not be the child's own descendant.
    status, code, params = await alice.refused(
        "POST",
        f"/api/people/{olena['id']}/relatives",
        {"relation": "child", "other_parent_id": darina["person"]["id"], "person_id": taras["id"]},
    )
    assert (status, code, params["path"]) == (422, "family.cycle", "other_parent_id")

    unknown = "01900000-0000-7000-8000-000000000000"
    for body in (
        {"relation": "partner", "without_partner": True},
        {"relation": "sibling", "other_parent_id": iryna["id"]},
        {"relation": "child", "without_partner": True, "family_id": couple["family"]["id"]},
        {"relation": "child", "without_partner": True, "other_parent_id": iryna["id"]},
    ):
        status, _code, _params = await alice.refused(
            "POST", path, {**body, "person": {"names": [name("Ніхто")]}}
        )
        assert status == 422, body
    status, _code, _params = await alice.refused(
        "POST",
        f"/api/people/{taras['id']}/relatives",
        {"relation": "child", "other_parent_id": iryna["id"], "person_id": iryna["id"]},
    )
    assert status == 422
    status, _code, _params = await alice.refused(
        "POST",
        path,
        {"relation": "child", "other_parent_id": unknown, "person": {"names": [name("Ніхто")]}},
    )
    assert status in (404, 422)
    assert (await alice.ok("GET", "/api/people", q="Ніхто"))["total"] == 0


async def test_deletes_leave_no_orphan_families_or_events(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    families_before = await _count(api_database, Family)

    # A shared residence survives losing one of its two principals.
    shared = await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "residence",
            "date": {"text": "1946"},
            "place_text": "Lubny",
            "participants": [
                {"person_id": family["mykola"]},
                {"person_id": family["hanna"]},
                {"person_id": family["olha"], "role": "witness"},
            ],
        },
    )
    hryhorii_only = await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "census",
            "date": {"text": "1897"},
            "participants": [{"person_id": family["hryhorii"]}],
        },
    )

    await alice.ok("DELETE", f"/api/people/{family['mykola']}")
    survivor = await alice.ok("GET", f"/api/events/{shared['id']}")
    assert [p["person_id"] for p in survivor["participants"]] == [family["hanna"], family["olha"]]
    # His family with Hanna stays (she and the children are in it), one partner short.
    union = await alice.ok("GET", f"/api/families/{family.families['mykola']}")
    assert union["partner1"] is None and union["partner2"]["id"] == family["hanna"]
    # His parents' family had him as its only child but keeps its partners.
    parents = await alice.ok("GET", f"/api/families/{family.families['petro_h']}")
    assert parents["children"] == []
    hanna = await alice.ok("GET", f"/api/people/{family['hanna']}")
    assert hanna["relatives"]["families"][0]["partner"] is None

    # Hryhorii, then Paraskeviia: their family loses its last partner and child.
    await alice.ok("DELETE", f"/api/people/{family['hryhorii']}")
    status, code, _params = await alice.refused("GET", f"/api/events/{hryhorii_only['id']}")
    assert (status, code) == (404, "event.not_found")
    await alice.ok("DELETE", f"/api/people/{family['petro_h']}")
    await alice.ok("DELETE", f"/api/people/{family['paraskeviia']}")
    status, code, _params = await alice.refused(
        "GET", f"/api/families/{family.families['hryhorii']}"
    )
    assert (status, code) == (404, "family.not_found")
    assert await _count(api_database, Family) == families_before - 1

    # A child removed from a parentless family takes the family with it.
    orphan = await alice.ok(
        "POST",
        "/api/families",
        {"children": [{"person_id": family["lidiia"], "relation1": "unknown"}]},
    )
    removed = await alice.ok("DELETE", f"/api/families/{orphan['id']}/children/{family['lidiia']}")
    assert removed == {"ok": True, "family_deleted": True}

    # Deleting a family takes its events, not its people.
    await alice.ok("DELETE", f"/api/families/{family.families['liudmyla']}")
    status, code, _params = await alice.refused(
        "GET", f"/api/events/{family.events['liudmyla.divorce']}"
    )
    assert status == 404
    iryna = await alice.ok("GET", f"/api/people/{family['iryna']}")
    assert iryna["relatives"]["parents"] == []

    async with api_database.session_factory() as db:
        principal_less = (
            await db.execute(
                select(func.count())
                .select_from(Event)
                .where(
                    ~select(EventParticipant.id)
                    .where(
                        EventParticipant.event_id == Event.id,
                        EventParticipant.role == "principal",
                    )
                    .exists()
                )
            )
        ).scalar_one()
        empty_families = (
            await db.execute(
                select(func.count())
                .select_from(Family)
                .where(
                    Family.partner1_id.is_(None),
                    Family.partner2_id.is_(None),
                    ~select(FamilyChild.child_id)
                    .where(FamilyChild.family_id == Family.id)
                    .exists(),
                )
            )
        ).scalar_one()
    assert (principal_less, empty_families) == (0, 0)


async def test_event_principals_follow_the_event_type(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    status, code, params = await alice.refused(
        "POST",
        "/api/events",
        {"type": "marriage", "participants": [{"person_id": family["olha"]}]},
    )
    assert (status, code, params["path"]) == (
        422,
        "event.principal_kind",
        "participants[0].person_id",
    )
    status, code, params = await alice.refused(
        "POST",
        "/api/events",
        {"type": "baptism", "participants": [{"person_id": family["olha"], "role": "godparent"}]},
    )
    assert (status, code) == (422, "event.principal_required")
    baptism = await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "baptism",
            "date": {"text": "MAY 1921"},
            "participants": [
                {"person_id": family["mykola"]},
                {"person_id": family["lidiia"], "role": "godparent"},
                {"person_id": family["stepan"], "role": "witness"},
            ],
        },
    )
    assert [p["role"] for p in baptism["participants"]] == ["principal", "godparent", "witness"]
    lidiia = await alice.ok("GET", f"/api/people/{family['lidiia']}")
    assert any(e["id"] == baptism["id"] and e["role"] == "godparent" for e in lidiia["events"])
    hanna = await alice.ok("GET", f"/api/people/{family['hanna']}")
    marriage = next(e for e in hanna["events"] if e["type"] == "marriage")
    assert marriage["family"]["partner_name"] == "Mykola Petrovych Kovalenko"
    status, code, _params = await alice.refused(
        "POST", "/api/events", {"type": "custom", "participants": [{"person_id": family["olha"]}]}
    )
    assert status == 422
    custom = await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "custom",
            "custom_type": "Name day",
            "date": {"text": "11 JUL 1952"},
            "participants": [{"person_id": family["olha"]}],
        },
    )
    assert custom["label"] == "Name day"


async def test_quick_added_adoptive_and_birth_parents_keep_their_own_families(api_database):
    alice = await member(api_database, "alice")
    child = await alice.person(name("Taras"))

    async def parent(given: str, relation: str | None = None) -> dict:
        payload = {"relation": "parent", "person": {"names": [name(given)]}}
        if relation:
            payload["child_relation"] = relation
        return await alice.ok("POST", f"/api/people/{child['id']}/relatives", payload)

    adoptive_mother = await parent("Adoptive mother", "adopted")
    birth_father = await parent("Birth father")
    adoptive_father = await parent("Adoptive father", "adopted")
    birth_mother = await parent("Birth mother")
    assert adoptive_mother["family"]["id"] == adoptive_father["family"]["id"]
    assert birth_father["family"]["id"] == birth_mother["family"]["id"]
    assert adoptive_mother["family"]["id"] != birth_father["family"]["id"]

    page = await alice.ok("GET", f"/api/people/{child['id']}")
    families = {
        frozenset(p["person"]["display_name"] for p in f["parents"]): {
            p["relation"] for p in f["parents"]
        }
        for f in page["relatives"]["parents"]
    }
    assert families == {
        frozenset({"Adoptive mother", "Adoptive father"}): {"adopted"},
        frozenset({"Birth father", "Birth mother"}): {"birth"},
    }
    # Both adoptive slots taken: a third adoptive parent starts another family.
    step_parent = await parent("Foster parent", "foster")
    third = await parent("Third adoptive parent", "adopted")
    assert third["family"]["id"] not in {
        adoptive_mother["family"]["id"],
        birth_father["family"]["id"],
        step_parent["family"]["id"],
    }

    mother = await alice.ok("GET", f"/api/people/{adoptive_mother['person']['id']}")
    assert [f["partner"]["display_name"] for f in mother["relatives"]["families"]] == [
        "Adoptive father"
    ]
