"""Another workspace's people, families and events do not exist for a member:
reading, changing or naming them answers 404 like an id never issued."""

from __future__ import annotations

import pytest

from tests.family_support import kovalenko, member, name

pytestmark = pytest.mark.asyncio


async def test_another_workspace_cannot_read_or_reference_the_archive(api_database):
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    family = await kovalenko(alice)
    mykola, union = family["mykola"], family.families["mykola"]
    event = family.events["mykola.marriage"]
    own = await bob.person(name("Bohdan", "Melnyk"))

    for method, path, payload in (
        ("GET", f"/api/people/{mykola}", None),
        ("PATCH", f"/api/people/{mykola}", {"sex": "unknown"}),
        ("DELETE", f"/api/people/{mykola}", None),
        ("GET", f"/api/families/{union}", None),
        ("PATCH", f"/api/families/{union}", {"kind": "partners"}),
        ("DELETE", f"/api/families/{union}", None),
        ("POST", f"/api/families/{union}/children", {"person_id": own["id"]}),
        ("DELETE", f"/api/families/{union}/children/{family['olha']}", None),
        ("GET", f"/api/events/{event}", None),
        ("PATCH", f"/api/events/{event}", {"note": "x"}),
        ("DELETE", f"/api/events/{event}", None),
        ("POST", f"/api/events/{event}/preferred", {"family_id": union}),
        (
            "POST",
            f"/api/people/{mykola}/relatives",
            {"relation": "partner", "person_id": own["id"]},
        ),
    ):
        status, code, _params = await bob.refused(method, path, payload)
        assert status == 404, (method, path, code)

    # Naming Alice's records in Bob's own requests.
    for method, path, payload, where in (
        ("POST", "/api/families", {"partner1_id": own["id"], "partner2_id": mykola}, "partner2_id"),
        (
            "POST",
            "/api/families",
            {"partner1_id": own["id"], "children": [{"person_id": mykola}]},
            "children[0].person_id",
        ),
        (
            "POST",
            f"/api/people/{own['id']}/relatives",
            {"relation": "parent", "person_id": mykola},
            "person_id",
        ),
        (
            "POST",
            f"/api/people/{own['id']}/relatives",
            {"relation": "child", "family_id": union, "person": {"names": [name("X")]}},
            "family_id",
        ),
        (
            "POST",
            "/api/events",
            {"type": "residence", "participants": [{"person_id": mykola}]},
            "participants[0].person_id",
        ),
        (
            "POST",
            "/api/events",
            {"type": "marriage", "participants": [{"family_id": union}]},
            "participants[0].family_id",
        ),
        ("PUT", "/api/me/home-person", {"person_id": mykola}, "person_id"),
    ):
        status, _code, params = await bob.refused(method, path, payload)
        assert (status, params.get("path")) == (404, where), (path, payload)
    status, _code, _params = await bob.refused("GET", "/api/tree", focus=mykola)
    assert status == 404

    page = await bob.ok("GET", "/api/people", q="Kovalenko")
    assert page["total"] == 0
    board = await bob.ok("GET", "/api/dashboard")
    assert (board["totals"]["people"], board["totals"]["families"]) == (1, 0)
    assert (await bob.ok("GET", "/api/tree"))["focus_id"] == own["id"]

    # Alice's archive is untouched by all of it.
    page = await alice.ok("GET", "/api/people", limit=200)
    assert page["total"] == len(family.people)
    assert (await alice.ok("GET", f"/api/families/{union}"))["kind"] == "married"
