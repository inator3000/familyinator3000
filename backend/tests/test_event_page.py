"""The event page: an event names a family as its participant, and the page links to the
family's partners."""

from __future__ import annotations

import pytest

from tests.family_support import kovalenko, member

pytestmark = pytest.mark.asyncio


async def test_a_family_event_names_its_partners(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    witness = family["ivan_sh"]
    await alice.ok(
        "PATCH",
        f"/api/events/{family.events['mykola.marriage']}",
        {
            "participants": [
                {"family_id": family.families["mykola"], "role": "principal"},
                {"person_id": witness, "role": "witness"},
            ]
        },
    )

    page = await alice.ok("GET", f"/api/events/{family.events['mykola.marriage']}")

    assert [(p["family_id"], p["person_id"], p["role"]) for p in page["participants"]] == [
        (family.families["mykola"], None, "principal"),
        (None, witness, "witness"),
    ]
    assert len(page["families"]) == 1
    union = page["families"][0]
    assert union["id"] == family.families["mykola"]
    assert [p["id"] for p in union["partners"]] == [family["mykola"], family["hanna"]]
    assert union["partners"][0]["display_name"] == "Mykola Petrovych Kovalenko"
    assert union["partners"][0]["lifespan"]


async def test_a_persons_event_has_no_families(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)

    page = await alice.ok("GET", f"/api/events/{family.events['mykola.service']}")

    assert page["families"] == []
    assert [p["person_id"] for p in page["participants"]] == [family["mykola"]]


async def test_a_family_with_one_partner_left_names_that_one(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    await alice.ok("DELETE", f"/api/people/{family['hanna']}")

    page = await alice.ok("GET", f"/api/events/{family.events['mykola.marriage']}")

    assert [p["id"] for p in page["families"][0]["partners"]] == [family["mykola"]]
