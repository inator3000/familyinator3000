"""Which relatives the tree shows (direct line, with siblings, blood, all)
and the tree settings each member keeps per archive."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from app.domain.graph import ChildLink, FamilyGraph, FamilyNode
from db.models import WorkspaceMembership
from tests.app_http import app_request
from tests.family_support import Kovalenko, Member, kovalenko, member, name

pytestmark = pytest.mark.asyncio

MODES = ("direct", "direct_siblings", "blood", "all")


async def wider_kovalenko(alice: Member) -> Kovalenko:
    """The fixture with the relatives that tell the modes apart: Mykola's first,
    childless wife Vira, Petro's brother Vasyl with his line (cousin Taras and
    Taras's daughter Zoia), Lidiia's son Roman, Hanna's brother Pavlo, Olha's
    childless husband Serhii and Natalia's son Maksym from her first marriage."""

    family = await kovalenko(alice)

    async def add(key: str, given: str, surname: str, sex: str) -> None:
        family.people[key] = (await alice.person(name(given, surname), sex=sex))["id"]

    async def union(key: str, partner1: str | None, partner2: str | None, children=()) -> None:
        body = await alice.ok(
            "POST",
            "/api/families",
            {
                "partner1_id": family[partner1] if partner1 else None,
                "partner2_id": family[partner2] if partner2 else None,
                "children": [{"person_id": family[child]} for child in children],
            },
        )
        family.families[key] = body["id"]

    for key, given, surname, sex in (
        ("vira", "Vira", "Lysenko", "female"),
        ("vasyl", "Vasyl", "Kovalenko", "male"),
        ("motria", "Motria", "Kravets", "female"),
        ("taras", "Taras", "Kovalenko", "male"),
        ("yevheniia", "Yevheniia", "Savchenko", "female"),
        ("zoia", "Zoia", "Kovalenko", "female"),
        ("ihor", "Ihor", "Tkachenko", "male"),
        ("roman", "Roman", "Tkachenko", "male"),
        ("pavlo", "Pavlo", "Shevchuk", "male"),
        ("serhii", "Serhii", "Moroz", "male"),
        ("oleh", "Oleh", "Rudenko", "male"),
        ("maksym", "Maksym", "Rudenko", "male"),
    ):
        await add(key, given, surname, sex)
    await union("vira", "mykola", "vira")
    await alice.ok(
        "POST",
        f"/api/families/{family.families['hryhorii']}/children",
        {"person_id": family["vasyl"]},
    )
    await union("vasyl", "vasyl", "motria", ["taras"])
    await union("taras", "taras", "yevheniia", ["zoia"])
    await union("lidiia", "ihor", "lidiia", ["roman"])
    await alice.ok(
        "POST",
        f"/api/families/{family.families['ivan_sh']}/children",
        {"person_id": family["pavlo"]},
    )
    await union("olha", "serhii", "olha")
    await union("oleh", "oleh", "natalia", ["maksym"])
    return family


def keys(family: Kovalenko, tree: dict) -> set[str]:
    by_id = {pid: key for key, pid in family.people.items()}
    return {by_id[person["id"]] for person in tree["people"]}


DIRECT = {
    "mykola", "hanna", "vira",
    "petro_h", "kateryna", "hryhorii", "paraskeviia", "fedir", "mariia",
    "petro_m", "olha", "ivan_m", "liudmyla", "natalia",
    "iryna", "andrii", "oksana",
}  # fmt: skip
SIBLINGS = {"lidiia", "stepan", "vasyl"}
BLOOD = {"taras", "motria", "zoia", "yevheniia", "roman", "ihor"}
ALL = {"ivan_sh", "oleksandra", "pavlo", "serhii", "oleh", "maksym"}


async def test_each_mode_shows_its_relatives_of_mykola(api_database):
    alice = await member(api_database, "alice")
    family = await wider_kovalenko(alice)
    shown = {}
    for mode in MODES:
        tree = await alice.ok("GET", "/api/tree", focus=family["mykola"], up=3, down=2, mode=mode)
        assert tree["mode"] == mode
        assert tree["total"] == len(tree["people"])
        shown[mode] = keys(family, tree)

    # Direct line: no half-sister, no Stepan, no in-laws; Hanna and Vira as partners,
    # Liudmyla and Natalia as the mothers of Petro's children.
    assert shown["direct"] == DIRECT
    # With brothers and sisters: Lidiia with her father Stepan, Petro's brother Vasyl.
    assert shown["direct_siblings"] == DIRECT | SIBLINGS
    # Blood: every descendant of the window's ancestors, with the co-parents.
    assert shown["blood"] == DIRECT | SIBLINGS | BLOOD
    # All: Hanna's parents and brother, Olha's childless husband, Natalia's first family.
    assert shown["all"] == DIRECT | SIBLINGS | BLOOD | ALL

    tree = await alice.ok("GET", "/api/tree", focus=family["mykola"], up=3, down=2, mode="direct")
    families = {item["id"] for item in tree["families"]}
    assert family.families["stepan"] not in families
    assert family.families["olha"] not in families
    # Every family comes with all its partners; children are the ones in the window.
    people = {person["id"] for person in tree["people"]}
    for item in tree["families"]:
        assert {item["partner1_id"], item["partner2_id"]} - {None} <= people
        assert {child["person_id"] for child in item["children"]} <= people
    hryhorii = next(item for item in tree["families"] if item["id"] == family.families["hryhorii"])
    assert [child["person_id"] for child in hryhorii["children"]] == [family["petro_h"]]
    # Petro's parents have another child out of view: the "more" marker says so.
    hidden = {item["person_id"]: item["hidden"] for item in tree["more_down"]}
    assert hidden[family["hryhorii"]] == 3  # Vasyl, Taras, Zoia


async def test_the_focus_s_partners_and_the_window_bounds_in_every_mode(api_database):
    alice = await member(api_database, "alice")
    family = await wider_kovalenko(alice)
    shown: dict[tuple, set[str]] = {}
    partners_of = {
        "mykola": {"hanna", "vira"},
        "andrii": set(),
        "lidiia": {"ihor"},
        "hanna": {"mykola"},
    }
    for focus, partners in partners_of.items():
        for up, down in ((0, 0), (1, 0), (1, 1), (3, 2), (8, 8)):
            previous: set[str] = set()
            for mode in MODES:
                tree = await alice.ok(
                    "GET", "/api/tree", focus=family[focus], up=up, down=down, mode=mode
                )
                levels = [person["generation"] for person in tree["people"]]
                assert all(-up <= level <= down for level in levels), (focus, up, down, mode)
                now = keys(family, tree)
                assert partners <= now, (focus, mode)
                # Each mode shows everyone the narrower one does.
                assert previous <= now, (focus, up, down, mode, previous - now)
                previous = now
                shown[focus, up, down, mode] = now

    # One generation up, no descendants: Mykola's parents, Lidiia beside him with
    # her father; her son is beyond the window, his father Ihor stays as her
    # family's co-parent (the "+1" hangs from the couple).
    assert shown["mykola", 1, 0, "direct"] == {"mykola", "hanna", "vira", "petro_h", "kateryna"}
    assert shown["mykola", 1, 0, "direct_siblings"] == shown["mykola", 1, 0, "direct"] | {
        "lidiia",
        "stepan",
    }
    assert shown["mykola", 1, 0, "blood"] == shown["mykola", 1, 0, "direct_siblings"] | {"ihor"}
    # Siblings hang from their parents: with no generation up there are none.
    assert shown["mykola", 0, 0, "direct_siblings"] == {"mykola", "hanna", "vira"}
    # From Hanna: her own parents and brother are her direct line and siblings.
    assert {"ivan_sh", "oleksandra"} <= shown["hanna", 1, 0, "direct"]
    assert "pavlo" not in shown["hanna", 1, 0, "direct"]
    assert "pavlo" in shown["hanna", 1, 0, "direct_siblings"]


async def test_the_all_view_stops_at_its_cap_and_says_how_many(api_database, monkeypatch):
    from app.application.tree import queries

    alice = await member(api_database, "alice")
    family = await wider_kovalenko(alice)
    full = await alice.ok("GET", "/api/tree", focus=family["mykola"], up=3, down=2, mode="all")
    assert full["total"] == len(full["people"]) == len(DIRECT | SIBLINGS | BLOOD | ALL)

    monkeypatch.setattr(queries, "WINDOW_CAP", 12)
    capped = await alice.ok("GET", "/api/tree", focus=family["mykola"], up=3, down=2, mode="all")
    assert capped["total"] == full["total"]
    assert 0 < len(capped["people"]) <= 12
    people = {person["id"] for person in capped["people"]}
    assert family["mykola"] in people and family["hanna"] in people
    for item in capped["families"]:
        assert {item["partner1_id"], item["partner2_id"]} - {None} <= people
    # The narrower modes stay within it too, by dropping whole generations
    # (tests/test_tree_generations.py).
    blood = await alice.ok("GET", "/api/tree", focus=family["mykola"], up=3, down=2, mode="blood")
    assert len(blood["people"]) <= 12 < blood["total"]
    assert (blood["up"], blood["down"]) != (3, 2)


async def test_a_capped_window_stays_connected_to_the_focus():
    ids = [UUID(int=n + 1) for n in range(200)]
    families = []
    # A long line of couples, each with three children who marry the next couple's.
    for n in range(0, 180, 4):
        families.append(
            FamilyNode(
                id=uuid4(),
                partner1_id=ids[n],
                partner2_id=ids[n + 1],
                children=tuple(ChildLink(ids[n + k], k) for k in (2, 3, 4) if n + k < 200),
                order=n,
            )
        )
    graph = FamilyGraph(families)
    for cap in (3, 7, 10, 25, 1000):
        window = graph.window(ids[0], 8, 8, "all", cap=cap)
        assert len(window.generation) <= cap
        assert window.total >= len(window.generation)
        inside = set(window.generation)
        reached = {ids[0]}
        changed = True
        while changed:
            changed = False
            for fid in window.families:
                node = graph.families[fid]
                assert set(node.partners) <= inside
                members = {*node.partners, *(c.child_id for c in node.children)} & inside
                if members & reached and not members <= reached:
                    reached |= members
                    changed = True
        assert reached == inside, cap


# -- settings ---------------------------------------------------------------------


async def _workspace(alice: Member) -> str:
    return (await alice.ok("GET", "/api/auth/me"))["default_workspace_id"]


async def _user(alice: Member) -> str:
    return (await alice.ok("GET", "/api/auth/me"))["id"]


async def test_tree_settings_default_and_follow_the_member(api_database):
    alice = await member(api_database, "alice")
    family = await wider_kovalenko(alice)
    assert await alice.ok("GET", "/api/me/tree-settings") == {
        "mode": "direct",
        "newer_on_top": True,
        "family_sides": True,
        "ancestors": None,
        "descendants": None,
    }
    tree = await alice.ok("GET", "/api/tree", focus=family["mykola"])
    assert tree["mode"] == "direct" and keys(family, tree) == DIRECT

    assert await alice.ok("PATCH", "/api/me/tree-settings", {"mode": "blood"}) == {
        "mode": "blood",
        "newer_on_top": True,
        "family_sides": True,
        "ancestors": None,
        "descendants": None,
    }
    assert await alice.ok("PATCH", "/api/me/tree-settings", {"newer_on_top": False}) == {
        "mode": "blood",
        "newer_on_top": False,
        "family_sides": True,
        "ancestors": None,
        "descendants": None,
    }
    assert await alice.ok("GET", "/api/me/tree-settings") == {
        "mode": "blood",
        "newer_on_top": False,
        "family_sides": True,
        "ancestors": None,
        "descendants": None,
    }
    tree = await alice.ok("GET", "/api/tree", focus=family["mykola"])
    assert tree["mode"] == "blood" and keys(family, tree) == DIRECT | SIBLINGS | BLOOD
    # An explicit mode wins over the setting and does not change it.
    tree = await alice.ok("GET", "/api/tree", focus=family["mykola"], mode="direct")
    assert tree["mode"] == "direct"
    assert (await alice.ok("GET", "/api/me/tree-settings"))["mode"] == "blood"

    # Colouring by family side: on by default, saved on its own, the other fields kept.
    assert await alice.ok("PATCH", "/api/me/tree-settings", {"family_sides": False}) == {
        "mode": "blood",
        "newer_on_top": False,
        "family_sides": False,
        "ancestors": None,
        "descendants": None,
    }
    assert (await alice.ok("GET", "/api/me/tree-settings"))["family_sides"] is False
    assert (await alice.ok("PATCH", "/api/me/tree-settings", {"mode": "all"}))[
        "family_sides"
    ] is False
    await alice.ok("PATCH", "/api/me/tree-settings", {"family_sides": True, "mode": "blood"})
    status, _code, _params = await alice.refused(
        "PATCH", "/api/me/tree-settings", {"family_sides": "yes please"}
    )
    assert status == 422

    status, _code, _params = await alice.refused("PATCH", "/api/me/tree-settings", {"mode": "x"})
    assert status == 422
    status, _code, _params = await alice.refused(
        "PATCH", "/api/me/tree-settings", {"mode": "all", "colour": "red"}
    )
    assert status == 422
    status, _code, _params = await alice.refused("GET", "/api/tree", mode="cousins")
    assert status == 422


async def test_tree_settings_are_per_member_and_per_archive(api_database):
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    await alice.ok("PATCH", "/api/me/tree-settings", {"mode": "all", "newer_on_top": False})
    # Bob's own archive: the defaults.
    assert await bob.ok("GET", "/api/me/tree-settings") == {
        "mode": "direct",
        "newer_on_top": True,
        "family_sides": True,
        "ancestors": None,
        "descendants": None,
    }

    # Bob as a viewer of Alice's archive keeps his own view there, and hers stays.
    alice_space = await _workspace(alice)
    bob_space = await _workspace(bob)
    async with api_database.session_factory() as db:
        db.add(
            WorkspaceMembership(
                workspace_id=UUID(alice_space), user_id=UUID(await _user(bob)), role="viewer"
            )
        )
        await db.commit()

    async def bob_in(space: str, method: str, payload: dict | None = None):
        status, body, _cookies = await app_request(
            method,
            "/api/me/tree-settings",
            payload=payload,
            headers={"authorization": f"Bearer {bob.token}", "x-workspace-id": space},
            client_host=bob.host,
        )
        assert status == 200, body
        return body

    assert await bob_in(alice_space, "GET") == {
        "mode": "direct",
        "newer_on_top": True,
        "family_sides": True,
        "ancestors": None,
        "descendants": None,
    }
    assert await bob_in(alice_space, "PATCH", {"mode": "blood"}) == {
        "mode": "blood",
        "newer_on_top": True,
        "family_sides": True,
        "ancestors": None,
        "descendants": None,
    }
    assert await alice.ok("GET", "/api/me/tree-settings") == {
        "mode": "all",
        "newer_on_top": False,
        "family_sides": True,
        "ancestors": None,
        "descendants": None,
    }
    # ... and his own archive is untouched by it.
    assert (await bob_in(bob_space, "GET"))["mode"] == "direct"


async def test_the_family_card_window_keeps_siblings_own_families_outside(api_database):
    """The person page's and Home's diagram: the person's families and the parents with
    every family of each parent; a sibling's spouse and children stay outside, so the
    sibling's "+N" counts them."""

    alice = await member(api_database, "alice")
    family = await wider_kovalenko(alice)
    card = await alice.ok("GET", "/api/tree", focus=family["mykola"], up=1, down=1, mode="family")
    assert card["mode"] == "family"
    # One generation each way at most, and the answer says how far it went.
    deep = await alice.ok("GET", "/api/tree", focus=family["mykola"], up=3, down=2, mode="family")
    assert (deep["up"], deep["down"]) == (1, 1)
    assert keys(family, deep) == keys(family, card)
    flat = await alice.ok("GET", "/api/tree", focus=family["mykola"], up=0, down=1, mode="family")
    assert flat["up"] == 0 and "kateryna" not in keys(family, flat)
    assert keys(family, card) == {
        "mykola", "hanna", "vira", "petro_m", "olha", "ivan_m",
        "petro_h", "kateryna", "stepan", "lidiia",
    }  # fmt: skip
    hidden = {item["person_id"]: item["hidden"] for item in card["more_down"]}
    assert hidden[family["lidiia"]] == 1  # Roman, with his father Ihor outside the card
    assert hidden[family["petro_m"]] == 3  # Iryna, Andrii, Oksana
    assert family["olha"] not in hidden  # her husband Serhii is outside, no children
    up = {item["person_id"]: item["hidden"] for item in card["more_up"]}
    assert up[family["petro_h"]] == 2 and up[family["hanna"]] == 2

    # Petro's card: both his families, his parents' family with his brothers and sister.
    petro = await alice.ok("GET", "/api/tree", focus=family["petro_m"], up=1, down=1, mode="family")
    assert keys(family, petro) == {
        "petro_m", "liudmyla", "natalia", "iryna", "andrii", "oksana",
        "mykola", "hanna", "vira", "olha", "ivan_m",
    }  # fmt: skip
    # The family card is not a tree setting.
    status, _code, _params = await alice.refused(
        "PATCH", "/api/me/tree-settings", {"mode": "family"}
    )
    assert status == 422
