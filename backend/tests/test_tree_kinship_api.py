"""Kinship over HTTP: ``kinship`` on every tree person, relative to the person in the
centre (``anchor_id``), and ``GET /api/tree/path``."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from db.models import WorkspaceMembership
from tests.app_http import app_request
from tests.family_support import Kovalenko, Member, member, name, wider_kovalenko

pytestmark = pytest.mark.asyncio

# The wider Kovalenko family seen from Andrii: (name, coefficient).
FROM_ANDRII = {
    "petro_m": ("father", "1/2"),
    "natalia": ("mother", "1/2"),
    "oksana": ("sister", "1/2"),
    "iryna": ("half-sister", "1/4"),
    "maksym": ("half-brother", "1/4"),
    "mykola": ("grandfather", "1/4"),
    "olha": ("aunt", "1/4"),
    "ivan_sh": ("great-grandfather", "1/8"),
    "pavlo": ("great-uncle", "1/8"),
    "fedir": ("great-great-grandfather", "1/16"),
    "lidiia": ("half great-aunt", "1/16"),
    "roman": ("half first cousin once removed", "1/32"),
    "taras": ("first cousin twice removed", "1/32"),
    "zoia": ("second cousin once removed", "1/64"),
    "liudmyla": ("stepmother", None),
    "oleh": ("stepfather", None),
    "serhii": ("uncle by marriage", None),
    "motria": ("great-great-aunt by marriage", None),
    "ihor": ("half great-uncle by marriage", None),
    "vira": ("grandfather's partner", None),
}


async def kovalenko_with_stranger(alice: Member) -> Kovalenko:
    family = await wider_kovalenko(alice)
    stranger = await alice.person(name("Zinaida", "Prykhodko"), sex="female")
    family.people["zinaida"] = stranger["id"]
    return family


def kinship_by_person(tree: dict) -> dict[str, dict | None]:
    return {person["id"]: person["kinship"] for person in tree["people"]}


async def test_tree_centred_on_the_home_person_names_everyone_from_them(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko_with_stranger(alice)
    await alice.ok("PUT", "/api/me/home-person", {"person_id": family["andrii"]})

    for focus in ({"focus": family["andrii"]}, {}):
        tree = await alice.ok("GET", "/api/tree", mode="all", **focus)
        assert (tree["focus_id"], tree["home_id"], tree["anchor_id"]) == (family["andrii"],) * 3
        found = kinship_by_person(tree)
        assert found[family["andrii"]] is None
        for key, (expected_name, coefficient) in FROM_ANDRII.items():
            assert found[family[key]] == {
                "name": expected_name,
                "coefficient": coefficient,
                "blood": coefficient is not None,
            }, key


async def test_tree_centred_on_someone_else_names_everyone_from_them(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko_with_stranger(alice)
    await alice.ok("PUT", "/api/me/home-person", {"person_id": family["andrii"]})

    tree = await alice.ok("GET", "/api/tree", focus=family["oksana"], mode="all")
    assert (tree["focus_id"], tree["anchor_id"]) == (family["oksana"], family["oksana"])
    # The Home person stays the member's own, whoever is in the centre.
    assert tree["home_id"] == family["andrii"]
    found = kinship_by_person(tree)
    assert found[family["oksana"]] is None
    assert found[family["andrii"]] == {"name": "brother", "coefficient": "1/2", "blood": True}
    assert found[family["mykola"]]["name"] == "grandfather"
    # Every relation reads as the path from the centre names it.
    for person_id, kinship in found.items():
        if person_id == family["oksana"]:
            continue
        path = await alice.ok(
            "GET", "/api/tree/path", **{"from": family["oksana"], "to": person_id}
        )
        assert kinship == path["kinship"], person_id

    # Someone with no connection to the centre has none, the Home person included.
    alone = await alice.ok("GET", "/api/tree", focus=family["zinaida"])
    assert alone["anchor_id"] == family["zinaida"]
    assert kinship_by_person(alone) == {family["zinaida"]: None}


async def test_tree_without_a_home_person_names_everyone_from_the_centre(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko_with_stranger(alice)

    tree = await alice.ok("GET", "/api/tree", focus=family["mykola"], mode="all")
    assert (tree["home_id"], tree["anchor_id"]) == (None, family["mykola"])
    found = kinship_by_person(tree)
    assert found[family["mykola"]] is None
    assert found[family["andrii"]] == {"name": "grandson", "coefficient": "1/4", "blood": True}
    assert found[family["petro_m"]]["name"] == "son"

    # With no focus asked the tree centres on someone, and counts from them.
    default = await alice.ok("GET", "/api/tree")
    assert default["anchor_id"] == default["focus_id"] is not None
    assert kinship_by_person(default)[default["focus_id"]] is None


async def test_an_empty_archive_has_no_anchor(api_database):
    alice = await member(api_database, "alice")
    tree = await alice.ok("GET", "/api/tree")
    assert (tree["focus_id"], tree["anchor_id"], tree["people"]) == (None, None, [])


async def test_each_member_is_named_from_their_own_home_person(api_database):
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    family = await kovalenko_with_stranger(alice)
    space = (await alice.ok("GET", "/api/auth/me"))["default_workspace_id"]
    bob_id = (await bob.ok("GET", "/api/auth/me"))["id"]
    async with api_database.session_factory() as db:
        db.add(WorkspaceMembership(workspace_id=UUID(space), user_id=UUID(bob_id), role="viewer"))
        await db.commit()

    async def bob_get(path: str) -> dict:
        status, body, _cookies = await app_request(
            "GET",
            path,
            headers={"authorization": f"Bearer {bob.token}", "x-workspace-id": space},
            client_host=bob.host,
        )
        assert status == 200, body
        return body

    await alice.ok("PUT", "/api/me/home-person", {"person_id": family["andrii"]})
    status, body, _cookies = await app_request(
        "PUT",
        "/api/me/home-person",
        payload={"person_id": family["mykola"]},
        headers={"authorization": f"Bearer {bob.token}", "x-workspace-id": space},
        client_host=bob.host,
    )
    assert status == 200, body

    # Each member's tree opens on their own Home person and counts from them.
    tree = await bob_get("/api/tree?mode=all")
    assert (tree["home_id"], tree["anchor_id"]) == (family["mykola"], family["mykola"])
    assert kinship_by_person(tree)[family["andrii"]]["name"] == "grandson"
    tree = await alice.ok("GET", "/api/tree", mode="all")
    assert (tree["home_id"], tree["anchor_id"]) == (family["andrii"], family["andrii"])
    assert kinship_by_person(tree)[family["mykola"]]["name"] == "grandfather"
    path = await bob_get(f"/api/tree/path?from={family['mykola']}&to={family['petro_m']}")
    assert path["kinship"]["name"] == "son"


async def test_path_runs_a_second_cousin_through_the_great_grandparents(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko_with_stranger(alice)
    path = await alice.ok(
        "GET", "/api/tree/path", **{"from": family["petro_m"], "to": family["zoia"]}
    )
    assert path["kinship"] == {"name": "second cousin", "coefficient": "1/32", "blood": True}
    chain = ["petro_m", "mykola", "petro_h", "hryhorii", "vasyl", "taras", "zoia"]
    assert path["people"] == [family[key] for key in chain]
    assert path["links"] == [
        {
            "from_id": family[upper],
            "to_id": family[lower],
            "kind": kind,
            "family_id": family.families[joining],
        }
        for upper, lower, kind, joining in (
            ("petro_m", "mykola", "parent", "mykola"),
            ("mykola", "petro_h", "parent", "petro_h"),
            ("petro_h", "hryhorii", "parent", "hryhorii"),
            ("hryhorii", "vasyl", "child", "hryhorii"),
            ("vasyl", "taras", "child", "vasyl"),
            ("taras", "zoia", "child", "taras"),
        )
    ]


async def test_path_runs_an_in_law_through_the_marriage(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko_with_stranger(alice)
    path = await alice.ok(
        "GET", "/api/tree/path", **{"from": family["petro_m"], "to": family["serhii"]}
    )
    assert path["kinship"] == {"name": "brother-in-law", "coefficient": None, "blood": False}
    assert path["people"] == [family[key] for key in ("petro_m", "mykola", "olha", "serhii")]
    assert [(link["kind"], link["family_id"]) for link in path["links"]] == [
        ("parent", family.families["mykola"]),
        ("child", family.families["mykola"]),
        ("partner", family.families["olha"]),
    ]
    back = await alice.ok(
        "GET", "/api/tree/path", **{"from": family["serhii"], "to": family["petro_m"]}
    )
    assert back["kinship"]["name"] == "brother-in-law"
    assert back["people"] == list(reversed(path["people"]))


async def test_path_names_the_other_grandparent_where_full_sisters_lines_meet(api_database):
    alice = await member(api_database, "alice")
    people: dict[str, str] = {}
    for key, given, surname, sex in (
        ("zakhar", "Zakhar", "Hrytsenko", "male"),
        ("solomiia", "Solomiia", "Hrytsenko", "female"),
        ("oryna", "Oryna", "Hrytsenko", "female"),
        ("myroslava", "Myroslava", "Hrytsenko", "female"),
        ("khrystyna", "Khrystyna", "Hrytsenko", "female"),
        ("raisa", "Raisa", "Hrytsenko", "female"),
        ("marko", "Marko", "Savchuk", "male"),
        ("alina", "Alina", "Levchenko", "female"),
        ("bozhena", "Bozhena", "Kozak", "female"),
    ):
        people[key] = (await alice.person(name(given, surname), sex=sex))["id"]

    async def union(partner1: str | None, partner2: str | None, children: tuple) -> None:
        await alice.ok(
            "POST",
            "/api/families",
            {
                "partner1_id": people[partner1] if partner1 else None,
                "partner2_id": people[partner2] if partner2 else None,
                "children": [{"person_id": people[child]} for child in children],
            },
        )

    await union("zakhar", "solomiia", ("myroslava", "khrystyna"))
    await union("zakhar", "oryna", ("raisa",))
    await union(None, "myroslava", ("marko",))
    await union(None, "khrystyna", ("alina",))
    await union(None, "raisa", ("bozhena",))

    full = await alice.ok(
        "GET", "/api/tree/path", **{"from": people["marko"], "to": people["alina"]}
    )
    assert full["kinship"] == {"name": "first cousin", "coefficient": "1/8", "blood": True}
    assert len(full["turn_partners"]) == 1
    assert {full["people"][2], *full["turn_partners"]} == {people["zakhar"], people["solomiia"]}

    half = await alice.ok(
        "GET", "/api/tree/path", **{"from": people["marko"], "to": people["bozhena"]}
    )
    assert half["kinship"]["coefficient"] == "1/16"
    assert half["people"][2] == people["zakhar"]
    assert half["turn_partners"] == []


async def test_path_without_a_connection_and_to_oneself(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko_with_stranger(alice)
    apart = await alice.ok(
        "GET", "/api/tree/path", **{"from": family["petro_m"], "to": family["zinaida"]}
    )
    assert apart == {"kinship": None, "people": [], "links": [], "turn_partners": []}
    same = await alice.ok(
        "GET", "/api/tree/path", **{"from": family["petro_m"], "to": family["petro_m"]}
    )
    assert same == {
        "kinship": None,
        "people": [family["petro_m"]],
        "links": [],
        "turn_partners": [],
    }


async def test_path_refuses_people_outside_the_archive(api_database):
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    family = await kovalenko_with_stranger(alice)
    bobs = await bob.person(name("Borys", "Lytvyn"), sex="male")

    for start, end in (
        (family["petro_m"], str(uuid4())),
        (str(uuid4()), family["petro_m"]),
        (family["petro_m"], bobs["id"]),
        (bobs["id"], family["petro_m"]),
    ):
        status, code, _params = await alice.refused(
            "GET", "/api/tree/path", **{"from": start, "to": end}
        )
        assert (status, code) == (404, "person.not_found"), (start, end)

    status, _body, _cookies = await app_request(
        "GET", f"/api/tree/path?from={family['petro_m']}&to={family['zoia']}"
    )
    assert status == 401
