"""Settings → Research suggestions (Misaka 19471): a group turned off leaves every list of
research suggestions at once (the person page, the tree's cards, slots and legend, the
Dashboard's counters) for every member of the archive; turned back on, everything is as it
was. Viewers read the switches; owners and editors change them; other archives never see
them."""

from __future__ import annotations

from uuid import UUID

import pytest

from db.models import WorkspaceMembership
from tests.app_http import app_request
from tests.family_support import Member, kovalenko, member, name, vital

pytestmark = pytest.mark.asyncio

SETTINGS = "/api/research-settings"
# The switches: the tree legend's chip groups and the suggestion kinds each one makes.
GROUPS = {
    "parents": ("parents",),
    "birth": ("birth",),
    "death": ("death",),
    "sources": ("source", "events_source", "names_source"),
    "conflicts": ("conflict",),
    "duplicates": ("duplicate",),
    "photo": ("photo",),
    "names": ("patronymic", "surname"),
    "sex": ("sex",),
}
# The Dashboard's research counters each group's suggestions make.
COUNTERS = {
    "parents": ("without_parents", "missing_parents"),
    "birth": ("without_birth_date",),
    "death": ("without_death",),
    "sources": (
        "unsourced_facts",
        "unsourced_events",
        "unsourced_names",
        "unsourced_people",
        "without_sources",
    ),
    "conflicts": ("with_conflicts",),
    "duplicates": ("possible_duplicates",),
    "photo": ("photo",),
    "names": ("names_to_add",),
    "sex": ("sex_unknown",),
}


async def tree(alice: Member, focus: str) -> dict:
    return await alice.ok("GET", "/api/tree", focus=focus, up=8, down=8, mode="all")


async def lists(alice: Member, focus: str) -> dict[str, list[str]]:
    """Every drawn card's suggestion kinds, by person id."""

    return {p["id"]: p["suggestions"] for p in (await tree(alice, focus))["people"]}


async def board(alice: Member) -> dict[str, int]:
    return (await alice.ok("GET", "/api/dashboard"))["research"]


async def page_kinds(alice: Member, person_id: str) -> list[str]:
    page = await alice.ok("GET", f"/api/people/{person_id}")
    return [item["kind"] for item in page["suggestions"]]


async def test_each_group_off_leaves_every_surface_and_on_restores_it(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    focus = family["mykola"]
    # A possible duplicate of unknown sex drawn beside him and a second birth of his, so
    # every group has something to take away.
    twin = await alice.person(name("Mykola", "Kovalenko"), sex="unknown", birth=vital("1922"))
    await alice.ok(
        "POST", "/api/families", {"partner1_id": twin["id"], "partner2_id": family["hanna"]}
    )
    await alice.ok(
        "POST",
        "/api/events",
        {"type": "birth", "date": {"text": "1923"}, "participants": [{"person_id": focus}]},
    )
    assert (await alice.ok("GET", SETTINGS)) == {"off": []}

    before_lists = await lists(alice, focus)
    before_board = await board(alice)
    before_tree = await tree(alice, focus)
    assert before_tree["suggestions_off"] == []
    assert before_tree["missing_parents"]

    for group, kinds in GROUPS.items():
        having = [pid for pid, found in before_lists.items() if set(found) & set(kinds)]
        assert having, f"the fixture has no {group} suggestion"
        assert await alice.ok("PATCH", SETTINGS, {"group": group, "on": False}) == {"off": [group]}
        assert await alice.ok("GET", SETTINGS) == {"off": [group]}

        drawn = await tree(alice, focus)
        assert drawn["suggestions_off"] == [group]
        assert {p["id"]: p["suggestions"] for p in drawn["people"]} == {
            pid: [kind for kind in found if kind not in kinds]
            for pid, found in before_lists.items()
        }, group
        for pid in having[:2]:
            assert not set(await page_kinds(alice, pid)) & set(kinds), group
        # The research mode's "add parents" slots and the Photo gap are suggestions too.
        assert bool(drawn["missing_parents"]) == (group != "parents")
        if group == "photo":
            assert all(p["photo"] is None for p in drawn["people"])
            for pid in having[:2]:
                assert (await alice.ok("GET", f"/api/people/{pid}"))["photo"] is None
        # Exactly the group's own counters read 0; every other one is as it was.
        assert any(before_board[key] for key in COUNTERS[group]), group
        assert await board(alice) == {
            **before_board,
            **dict.fromkeys(COUNTERS[group], 0),
        }, group

        assert await alice.ok("PATCH", SETTINGS, {"group": group, "on": True}) == {"off": []}
        assert await lists(alice, focus) == before_lists, group
        assert await board(alice) == before_board, group
        assert (await tree(alice, focus))["missing_parents"] == before_tree["missing_parents"]


async def test_the_dashboard_counts_nothing_of_an_off_group(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    before = await board(alice)
    assert before["photo"] and before["missing_parents"] and before["unsourced_facts"]
    await alice.ok("PATCH", SETTINGS, {"group": "photo", "on": False})
    await alice.ok("PATCH", SETTINGS, {"group": "sources", "on": False})
    await alice.ok("PATCH", SETTINGS, {"group": "parents", "on": False})
    after = await board(alice)
    assert after == {
        **before,
        "photo": 0,
        "unsourced_facts": 0,
        "unsourced_events": 0,
        "unsourced_names": 0,
        "unsourced_people": 0,
        "without_sources": 0,
        "missing_parents": 0,
        "without_parents": 0,
    }
    # Listed in the switches' order, whatever order they were turned off in.
    assert (await alice.ok("GET", SETTINGS))["off"] == ["parents", "sources", "photo"]
    assert (await tree(alice, family["mykola"]))["suggestions_off"] == [
        "parents",
        "sources",
        "photo",
    ]


async def test_switching_to_the_same_state_changes_nothing(api_database):
    alice = await member(api_database, "alice")
    await alice.ok("PATCH", SETTINGS, {"group": "sex", "on": False})
    assert await alice.ok("PATCH", SETTINGS, {"group": "sex", "on": False}) == {"off": ["sex"]}
    await alice.ok("PATCH", SETTINGS, {"group": "sex", "on": True})
    assert await alice.ok("PATCH", SETTINGS, {"group": "sex", "on": True}) == {"off": []}
    status, _code, _params = await alice.refused("PATCH", SETTINGS, {"group": "sexes", "on": False})
    assert status == 422


async def test_the_archive_s_switches_viewers_read_and_cannot_change(api_database):
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    lonely = await alice.person(name("Ярина"), sex="unknown")
    await alice.ok("PATCH", SETTINGS, {"group": "sex", "on": False})
    assert "sex" not in await page_kinds(alice, lonely["id"])
    # Bob's own archive keeps every group on.
    assert await bob.ok("GET", SETTINGS) == {"off": []}

    space = (await alice.ok("GET", "/api/auth/me"))["default_workspace_id"]
    bob_id = (await bob.ok("GET", "/api/auth/me"))["id"]
    async with api_database.session_factory() as db:
        db.add(WorkspaceMembership(workspace_id=UUID(space), user_id=UUID(bob_id), role="viewer"))
        await db.commit()

    async def as_viewer(method: str, path: str, payload: dict | None = None):
        status, body, _cookies = await app_request(
            method,
            path,
            payload=payload,
            headers={"authorization": f"Bearer {bob.token}", "x-workspace-id": space},
            client_host=bob.host,
        )
        return status, body

    # Bob sees Alice's archive as she set it: the same switches, the same lists.
    assert await as_viewer("GET", SETTINGS) == (200, {"off": ["sex"]})
    status, page = await as_viewer("GET", f"/api/people/{lonely['id']}")
    assert status == 200
    assert "sex" not in [item["kind"] for item in page["suggestions"]]
    status, _body = await as_viewer("PATCH", SETTINGS, {"group": "sex", "on": True})
    assert status == 403
    assert await alice.ok("GET", SETTINGS) == {"off": ["sex"]}
