"""The People list sorted by closeness to the member's Home person (``sort=kin``)."""

from __future__ import annotations

from uuid import UUID

import pytest

from db.models import WorkspaceMembership
from tests.app_http import app_request
from tests.family_support import Kovalenko, Member, member, name
from tests.test_tree_modes import wider_kovalenko

pytestmark = pytest.mark.asyncio

# Steps from Petro Mykolaiovych in the wider Kovalenko family.
FROM_PETRO = [
    {"petro_m"},
    # parents, brother and sister, both wives, the children of both marriages
    {"mykola", "hanna", "olha", "ivan_m", "liudmyla", "natalia", "iryna", "andrii", "oksana"},
    # grandparents, his father's half-sister and other wife, his mother's brother, his
    # sister's husband, his wife's first husband and her son by him
    {
        "petro_h",
        "kateryna",
        "lidiia",
        "vira",
        "ivan_sh",
        "oleksandra",
        "pavlo",
        "serhii",
        "oleh",
        "maksym",
    },
    # great-grandparents, a great-uncle, the half-aunt's husband and son (a cousin)
    {"hryhorii", "paraskeviia", "vasyl", "fedir", "mariia", "stepan", "ihor", "roman"},
    {"motria", "taras"},
    {"yevheniia", "zoia"},
    # no connection at all
    {"zinaida"},
]
# Steps from Andrii: his half-sister Iryna (father's side) and half-brother Maksym
# (mother's side) are one step, like his full sister.
FROM_ANDRII_FIRST = [
    {"andrii"},
    {"petro_m", "natalia", "oksana", "iryna", "maksym"},
    {"mykola", "hanna", "olha", "ivan_m", "liudmyla", "oleh"},
]


async def ids(alice: Member, **query) -> list[str]:
    seen, cursor = [], None
    while True:
        page = await alice.ok("GET", "/api/people", limit=200, cursor=cursor, **query)
        seen += [item["id"] for item in page["items"]]
        if not page["has_more"]:
            return seen
        cursor = page["next_cursor"]


async def family_with_stranger(alice: Member) -> Kovalenko:
    family = await wider_kovalenko(alice)
    family.people["zinaida"] = (await alice.person(name("Zinaida", "Prykhodko"), sex="female"))[
        "id"
    ]
    return family


def expected(family: Kovalenko, groups: list[set[str]], by_name: list[str]) -> list[str]:
    """The groups nearest first, each in the name order."""

    order = []
    for group in groups:
        members = {family[key] for key in group}
        order += [pid for pid in by_name if pid in members]
    return order


async def test_kin_orders_by_steps_from_the_home_person_then_by_name(api_database):
    alice = await member(api_database, "alice")
    family = await family_with_stranger(alice)
    assert set().union(*FROM_PETRO) == set(family.people)
    by_name = await ids(alice, sort="name")

    # Without a Home person: the name order.
    assert await ids(alice, sort="kin") == by_name

    await alice.ok("PUT", "/api/me/home-person", {"person_id": family["petro_m"]})
    assert await ids(alice, sort="kin") == expected(family, FROM_PETRO, by_name)

    await alice.ok("PUT", "/api/me/home-person", {"person_id": family["andrii"]})
    kin = await ids(alice, sort="kin")
    first = expected(family, FROM_ANDRII_FIRST, by_name)
    assert kin[: len(first)] == first
    assert kin[-1] == family["zinaida"]

    # The name sort and a search without a sort stay as they were.
    assert await ids(alice, sort="name") == by_name
    assert await ids(alice) == by_name
    searched = await ids(alice, q="Kovalenko")
    assert searched == [pid for pid in by_name if pid in set(searched)]


async def test_kin_pages_across_step_boundaries_and_keeps_filters(api_database):
    alice = await member(api_database, "alice")
    family = await family_with_stranger(alice)
    await alice.ok("PUT", "/api/me/home-person", {"person_id": family["petro_m"]})
    full = await ids(alice, sort="kin")

    seen, cursor = [], None
    while True:
        page = await alice.ok("GET", "/api/people", sort="kin", limit=4, cursor=cursor)
        assert page["total"] == len(full)
        seen += [item["id"] for item in page["items"]]
        if not page["has_more"]:
            break
        cursor = page["next_cursor"]
    assert seen == full

    # A cursor of the kin order is refused by another sort.
    first = await alice.ok("GET", "/api/people", sort="kin", limit=4)
    status, _code, _params = await alice.refused(
        "GET", "/api/people", sort="name", limit=4, cursor=first["next_cursor"]
    )
    assert status == 400

    for query in (
        {"living": "true"},
        {"living": "false", "sex": "female"},
        {"conflicts": "true"},
        {"missing_parents": "true"},
        {"unsourced": "true"},
        {"q": "Kovalenko", "sex": "male"},
    ):
        matching = set(await ids(alice, sort="name", **query))
        assert matching, query
        assert await ids(alice, sort="kin", **query) == [pid for pid in full if pid in matching], (
            query
        )


async def test_kin_follows_each_members_own_home_person(api_database):
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    family = await family_with_stranger(alice)
    space = (await alice.ok("GET", "/api/auth/me"))["default_workspace_id"]
    bob_id = (await bob.ok("GET", "/api/auth/me"))["id"]
    async with api_database.session_factory() as db:
        db.add(WorkspaceMembership(workspace_id=UUID(space), user_id=UUID(bob_id), role="viewer"))
        await db.commit()

    async def bob_ok(method: str, path: str, payload: dict | None = None) -> dict:
        status, body, _cookies = await app_request(
            method,
            path,
            payload=payload,
            headers={"authorization": f"Bearer {bob.token}", "x-workspace-id": space},
            client_host=bob.host,
        )
        assert status == 200, body
        return body

    await alice.ok("PUT", "/api/me/home-person", {"person_id": family["petro_m"]})
    by_name = await ids(alice, sort="name")
    alice_kin = expected(family, FROM_PETRO, by_name)

    # Bob has no Home person in Alice's archive yet: the name order for him.
    page = await bob_ok("GET", "/api/people?sort=kin&limit=200")
    assert [item["id"] for item in page["items"]] == by_name

    await bob_ok("PUT", "/api/me/home-person", {"person_id": family["andrii"]})
    page = await bob_ok("GET", "/api/people?sort=kin&limit=200")
    first = expected(family, FROM_ANDRII_FIRST, by_name)
    assert [item["id"] for item in page["items"]][: len(first)] == first
    assert await ids(alice, sort="kin") == alice_kin
