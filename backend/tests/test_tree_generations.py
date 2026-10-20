"""How many generations the tree shows: the member's saved limits (all generations by
default), the explicit ``up`` / ``down`` of other callers, and the people ceiling that
drops whole outer generations of a window too big to draw."""

from __future__ import annotations

import random
from uuid import UUID, uuid4

import pytest

from app.domain.graph import WINDOW_CAP, ChildLink, FamilyGraph, FamilyNode
from tests.family_support import Member, member, name

pytestmark = pytest.mark.asyncio

MODES = ("direct", "direct_siblings", "blood", "all")
LIMITS = {"ancestors": None, "descendants": None}


async def deep_line(alice: Member, older: int = 7, younger: int = 5) -> dict[int, str]:
    """A single line of descent: ``older`` generations of ancestors above the focus
    (generation 0) and ``younger`` generations of descendants below, each person with a
    partner; the ids by generation."""

    line: dict[int, str] = {}
    for generation in range(-older, younger + 1):
        line[generation] = (await alice.person(name(f"G{generation + older}", "Line")))["id"]
    for generation in range(-older, younger):
        partner = (await alice.person(name(f"P{generation + older}", "Married")))["id"]
        await alice.ok(
            "POST",
            "/api/families",
            {
                "partner1_id": line[generation],
                "partner2_id": partner,
                "children": [{"person_id": line[generation + 1]}],
            },
        )
    return line


def levels(tree: dict) -> dict[str, int]:
    return {person["id"]: person["generation"] for person in tree["people"]}


async def test_generation_limits_default_to_all_and_save_on_their_own(api_database):
    alice = await member(api_database, "alice")
    settings = await alice.ok("GET", "/api/me/tree-settings")
    assert {key: settings[key] for key in LIMITS} == LIMITS

    saved = await alice.ok("PATCH", "/api/me/tree-settings", {"ancestors": 2})
    assert (saved["ancestors"], saved["descendants"]) == (2, None)
    saved = await alice.ok("PATCH", "/api/me/tree-settings", {"descendants": 0})
    assert (saved["ancestors"], saved["descendants"]) == (2, 0)
    # Another field leaves the limits as they are; null is all generations again.
    saved = await alice.ok("PATCH", "/api/me/tree-settings", {"mode": "blood"})
    assert (saved["mode"], saved["ancestors"], saved["descendants"]) == ("blood", 2, 0)
    saved = await alice.ok("PATCH", "/api/me/tree-settings", {"ancestors": None})
    assert (saved["ancestors"], saved["descendants"]) == (None, 0)
    saved = await alice.ok("PATCH", "/api/me/tree-settings", {"ancestors": 5, "descendants": 3})
    assert (saved["ancestors"], saved["descendants"]) == (5, 3)
    saved = await alice.ok("PATCH", "/api/me/tree-settings", {"descendants": None})
    assert (saved["ancestors"], saved["descendants"]) == (5, None)
    settings = await alice.ok("GET", "/api/me/tree-settings")
    assert (settings["ancestors"], settings["descendants"]) == (5, None)
    saved = await alice.ok("PATCH", "/api/me/tree-settings", {"ancestors": 8, "descendants": 8})
    assert (saved["ancestors"], saved["descendants"]) == (8, 8)
    settings = await alice.ok("GET", "/api/me/tree-settings")
    assert (settings["ancestors"], settings["descendants"]) == (8, 8)

    for value in (-1, 9, 100, "all", "3", 2.5, True):
        for field in LIMITS:
            status, _code, _params = await alice.refused(
                "PATCH", "/api/me/tree-settings", {field: value}
            )
            assert status == 422, (field, value)
    settings = await alice.ok("GET", "/api/me/tree-settings")
    assert (settings["ancestors"], settings["descendants"]) == (8, 8)


async def test_all_generations_reach_the_oldest_ancestor_and_the_youngest_descendant(
    api_database,
):
    alice = await member(api_database, "alice")
    line = await deep_line(alice)
    for mode in MODES:
        tree = await alice.ok("GET", "/api/tree", focus=line[0], mode=mode)
        assert (tree["up"], tree["down"]) == (None, None), mode
        shown = levels(tree)
        assert {line[g]: g for g in line}.items() <= shown.items(), mode
        assert min(shown.values()) == -7 and max(shown.values()) == 5, mode
        assert tree["total"] == len(tree["people"]), mode
        # Nobody is beyond the window: no "+N" anywhere.
        assert tree["more_up"] == [] and tree["more_down"] == [], mode


async def test_an_omitted_window_follows_the_settings_and_an_explicit_one_wins(api_database):
    alice = await member(api_database, "alice")
    line = await deep_line(alice)
    await alice.ok("PATCH", "/api/me/tree-settings", {"ancestors": 2, "descendants": 1})
    for mode in MODES:
        tree = await alice.ok("GET", "/api/tree", focus=line[0], mode=mode)
        assert (tree["up"], tree["down"]) == (2, 1), mode
        shown = levels(tree)
        assert min(shown.values()) == -2 and max(shown.values()) == 1, mode
        # The edges say what is beyond them.
        assert {item["person_id"]: item["hidden"] for item in tree["more_up"]}[line[-2]] == 10
        assert line[1] in {item["person_id"] for item in tree["more_down"]}

        # Explicit bounds keep working and leave the settings alone; one side omitted
        # follows the setting for that side.
        tree = await alice.ok("GET", "/api/tree", focus=line[0], up=4, down=0, mode=mode)
        assert (tree["up"], tree["down"]) == (4, 0)
        shown = levels(tree)
        assert min(shown.values()) == -4 and max(shown.values()) == 0, mode
        tree = await alice.ok("GET", "/api/tree", focus=line[0], up=0, mode=mode)
        assert (tree["up"], tree["down"]) == (0, 1)
        shown = levels(tree)
        assert min(shown.values()) == 0 and max(shown.values()) == 1, mode
    settings = await alice.ok("GET", "/api/me/tree-settings")
    assert (settings["ancestors"], settings["descendants"]) == (2, 1)

    # The default mode follows the setting together with the limits.
    await alice.ok("PATCH", "/api/me/tree-settings", {"ancestors": None, "mode": "blood"})
    tree = await alice.ok("GET", "/api/tree", focus=line[0])
    assert (tree["mode"], tree["up"], tree["down"]) == ("blood", None, 1)
    assert min(levels(tree).values()) == -7

    status, _code, _params = await alice.refused("GET", "/api/tree", focus=line[0], up=9)
    assert status == 422


async def test_the_family_card_keeps_one_generation_whatever_the_settings(api_database):
    alice = await member(api_database, "alice")
    line = await deep_line(alice, older=3, younger=3)
    card = await alice.ok("GET", "/api/tree", focus=line[0], mode="family")
    assert (card["up"], card["down"]) == (1, 1)
    assert set(levels(card).values()) == {-1, 0, 1}


def village(generations: int, couples: int, seed: int = 7) -> tuple[FamilyGraph, list[list[UUID]]]:
    """A fictional village: each generation's children pair off at random with each
    other and with people married in from outside, 1 to 4 children a couple; the
    people by generation."""

    rng = random.Random(seed)
    people: list[list[UUID]] = [[uuid4() for _ in range(couples * 2)]]
    families: list[FamilyNode] = []
    for generation in range(generations - 1):
        pool = people[generation][:]
        rng.shuffle(pool)
        children: list[UUID] = []
        for index in range(couples):
            left = pool[2 * index] if 2 * index < len(pool) else uuid4()
            right = pool[2 * index + 1] if 2 * index + 1 < len(pool) else uuid4()
            kids = [uuid4() for _ in range(rng.randint(1, 4))]
            children += kids
            families.append(
                FamilyNode(
                    id=uuid4(),
                    partner1_id=left,
                    partner2_id=right,
                    children=tuple(ChildLink(kid, n) for n, kid in enumerate(kids)),
                    order=len(families),
                )
            )
        people.append(children)
    return FamilyGraph(families), people


async def test_the_ceiling_drops_whole_outer_generations_and_leaves_their_markers():
    graph, people = village(generations=10, couples=40)
    focus = people[5][0]
    for mode in ("direct", "direct_siblings", "blood"):
        full = graph.window(focus, None, None, mode, cap=10**6)
        cap = len(full.generation) * 2 // 3
        window = graph.window(focus, None, None, mode, cap=cap)
        assert len(window.generation) <= cap, mode
        assert window.total == len(full.generation), mode
        # Exactly the window of the generations it reports: whole rows, nothing half cut.
        assert window.up is not None or window.down is not None, mode
        same = graph.window(focus, window.up, window.down, mode, cap=10**6)
        assert window.generation == same.generation, mode
        assert set(window.families) == set(same.families), mode
        # The widest that fits: one generation more on either cut side does not.
        wider = [
            (window.up + 1, window.down) if window.up is not None else None,
            (window.up, window.down + 1) if window.down is not None else None,
        ]
        assert any(
            len(graph.window(focus, *bounds, mode, cap=10**6).generation) > cap
            for bounds in wider
            if bounds is not None
        ), mode
        # The cut edge keeps its "+N" markers for the generations it dropped.
        if window.up is not None:
            edge = [pid for pid, level in window.generation.items() if level == -window.up]
            assert edge and all(pid in window.more_up for pid in edge if graph.parent_ids(pid))
        hidden = set(full.generation) - set(window.generation)
        marked = sum(window.more_up.values()) + sum(window.more_down.values())
        assert hidden and marked, mode


def two_way_line(up: int, down: int) -> tuple[FamilyGraph, UUID]:
    """A single line, ``up`` generations above the focus and ``down`` below, every
    parent married; the graph and the focus."""

    line = [uuid4() for _ in range(up + down + 1)]
    families = [
        FamilyNode(
            id=uuid4(),
            partner1_id=line[n],
            partner2_id=uuid4(),
            children=(ChildLink(line[n + 1], 0),),
            order=n,
        )
        for n in range(up + down)
    ]
    return FamilyGraph(families), line[up]


async def test_the_ceiling_cuts_the_farther_side_first_and_ancestors_on_a_tie():
    # Five up, three down: two people a generation, one in the youngest. The ancestors
    # are farther: they go first until both sides reach as far, then ancestors again on
    # the tie.
    graph, focus = two_way_line(5, 3)
    assert len(graph.window(focus, None, None, "direct", cap=10**6).generation) == 17
    cuts = {cap: graph.window(focus, None, None, "direct", cap=cap) for cap in (16, 14, 12, 10)}
    assert {cap: (w.up, w.down) for cap, w in cuts.items()} == {
        16: (4, None),  # one ancestor generation gone; the descendants' side untouched
        14: (3, None),  # both sides now reach 3: the tie is next
        12: (2, None),  # the tie went to the ancestors
        10: (2, 2),  # then the descendants, the farther side again
    }
    for cap, window in cuts.items():
        levels = set(window.generation.values())
        assert min(levels) == -window.up, cap
        assert max(levels) == (3 if window.down is None else window.down), cap
    # A side the cut left whole keeps the bound asked for.
    asked = graph.window(focus, 5, 8, "direct", cap=16)
    assert (asked.up, asked.down) == (4, 8)

    # The mirror: three up, five down, so the descendants go first and the ancestors'
    # side stays whole (null, or the bound asked for).
    graph, focus = two_way_line(3, 5)
    assert len(graph.window(focus, None, None, "direct", cap=10**6).generation) == 17
    cut = graph.window(focus, None, None, "direct", cap=16)
    assert (cut.up, cut.down) == (None, 4)
    assert min(cut.generation.values()) == -3 and max(cut.generation.values()) == 4
    asked = graph.window(focus, 6, None, "direct", cap=16)
    assert (asked.up, asked.down) == (6, 4)


async def test_explicit_bounds_inside_the_ceiling_are_not_cut():
    graph, people = village(generations=10, couples=40)
    focus = people[5][0]
    window = graph.window(focus, 1, 1, "blood")
    assert (window.up, window.down) == (1, 1)
    assert window.total == len(window.generation) <= WINDOW_CAP


async def test_a_family_of_a_few_hundred_never_reaches_the_ceiling():
    graph, people = village(generations=8, couples=14, seed=3)
    everyone = {pid for row in people for pid in row}
    assert 250 <= len(everyone) < WINDOW_CAP
    for focus in (people[0][0], people[4][1], people[-1][0]):
        for mode in MODES:
            window = graph.window(focus, None, None, mode)
            assert window.total == len(window.generation), mode
            assert (window.up, window.down) == (None, None), mode


async def test_the_api_reports_a_cut_window_and_how_many_it_left_out(api_database, monkeypatch):
    from app.application.tree import queries

    alice = await member(api_database, "alice")
    line = await deep_line(alice)
    full = await alice.ok("GET", "/api/tree", focus=line[0], mode="direct")
    monkeypatch.setattr(queries, "WINDOW_CAP", 12)
    cut = await alice.ok("GET", "/api/tree", focus=line[0], mode="direct")
    assert cut["total"] == len(full["people"]) > len(cut["people"]) > 0
    assert len(cut["people"]) <= 12
    assert isinstance(cut["up"], int) and cut["up"] < 7
    shown = levels(cut)
    assert min(shown.values()) == -cut["up"]
    assert line[-cut["up"]] in {item["person_id"] for item in cut["more_up"]}
