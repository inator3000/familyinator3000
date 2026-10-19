"""The living rule itself: own dates, descendants g generations down (110 − 15·g
years), partners and siblings, the bounded walk and the line a new ancestor
inherits."""

from __future__ import annotations

from datetime import date
from itertools import pairwise
from uuid import uuid4

import pytest

from app.domain import dates
from app.domain.graph import ChildLink, FamilyGraph, FamilyNode
from app.domain.people import (
    EventFact,
    RelativeBirth,
    RelativeBirths,
    descendant_max_years,
    is_living,
    living_evidence,
    oldest_line,
)

TODAY = date(2026, 6, 15)


def born(text: str) -> EventFact:
    return EventFact("birth", dates.parse(text), preferred=True)


def descendant(text: str | None, generations: int, ref: str = "d") -> RelativeBirth:
    return RelativeBirth(dates.parse(text) if text else None, ref, generations)


def evidence(events=(), *, descendants=(), partners=(), siblings=()):
    return living_evidence(
        list(events),
        RelativeBirths(descendants=descendants, partners=partners, siblings=siblings),
        TODAY,
    )


def test_each_generation_lowers_the_bound_by_fifteen_years():
    assert [descendant_max_years(g) for g in range(1, 8)] == [95, 80, 65, 50, 35, 20, 5]


@pytest.mark.parametrize(
    ("text", "generations", "living"),
    [
        # A child born in 1935 is 91: the parent can be alive, a grandparent cannot.
        ("1935", 1, True),
        ("1935", 2, False),
        ("1935", 3, False),
        # Someone born in 1965 is 61: under 65 for a great-grandparent, over 50 above.
        ("1965", 3, True),
        ("1965", 4, False),
        # Seven generations down the bound is 5 years; at eight the walk stops.
        ("2018", 7, False),
        ("2018", 8, True),
    ],
)
def test_dateless_ancestor_of_a_dated_descendant(text, generations, living):
    found = evidence(descendants=[descendant(text, generations)])
    assert found.living is living
    if living:
        assert (found.reason, found.relative, found.generations) == ("no_dates", None, None)
    else:
        assert (found.reason, found.year, found.relative, found.generations) == (
            "descendant_born",
            int(text),
            "d",
            generations,
        )


@pytest.mark.parametrize(
    ("text", "living"),
    [("14 Jun 1931", False), ("15 Jun 1931", True), ("16 Jun 1931", True)],
)
def test_a_child_born_exactly_95_years_ago_today_leaves_the_parent_living(text, living):
    assert evidence(descendants=[descendant(text, 1)]).living is living


@pytest.mark.parametrize(
    ("text", "living", "reason"),
    [
        ("14 Jun 1916", False, "born_over_110"),
        ("15 Jun 1916", True, "born_recently"),
        ("16 Jun 1916", True, "born_recently"),
    ],
)
def test_own_birth_exactly_110_years_ago_today_is_still_living(text, living, reason):
    found = evidence([born(text)])
    assert (found.living, found.reason, found.year) == (living, reason, 1916)


def test_approximate_dates_count_at_their_latest_day():
    # abt. 1928 can mean up to 1933: a child of 93 at most, so the parent may live.
    found = evidence(descendants=[descendant("ABT 1928", 1)])
    assert (found.living, found.reason) == (True, "no_dates")
    # bef. 1930: born at the latest in 1929, more than 95 years ago.
    found = evidence(descendants=[descendant("BEF 1930", 1)])
    assert (found.living, found.reason, found.year) == (False, "descendant_born", 1929)
    assert found.date.display == "bef. 1930"
    # aft. 1900 bounds nothing.
    assert evidence(descendants=[descendant("AFT 1900", 1)]).living is True


def test_the_strongest_descendant_is_named():
    found = evidence(
        descendants=[
            descendant("1925", 1, "child"),  # 101 + 15 = 116
            descendant("1940", 2, "grandchild"),  # 86 + 30 = 116 (a tie keeps the nearer)
            descendant("1950", 3, "great-grandchild"),  # 76 + 45 = 121
        ]
    )
    assert (found.reason, found.relative, found.generations, found.year) == (
        "descendant_born",
        "great-grandchild",
        3,
        1950,
    )


def test_an_exact_tie_names_the_nearer_generation():
    # 31 Dec 1925 for a child and 31 Dec 1940 for a grandchild bound the same day.
    found = evidence(
        descendants=[descendant("1940", 2, "grandchild"), descendant("1925", 1, "child")]
    )
    assert (found.relative, found.generations) == ("child", 1)
    line = oldest_line(
        None, [descendant("1990", 2, "grandchild"), descendant("1975", 1, "child")], TODAY
    )
    assert (line.ref, line.generations) == ("child", 1)


def test_oldest_line_compares_by_the_day():
    # The same year count (2026 − 1946 + 15 = 2026 − 1961 + 30), but the child's
    # 31 Dec 1946, 15 years back, is 31 Dec 1931 and the grandchild's 1 Jan 1961,
    # 30 years back, is 1 Jan 1931: the grandchild is the stronger evidence.
    line = oldest_line(
        None,
        [descendant("31 DEC 1946", 1, "child"), descendant("1 JAN 1961", 2, "grandchild")],
        TODAY,
    )
    assert (line.ref, line.latest) == ("grandchild", date(1961, 1, 1))


def test_death_and_burial_win_over_any_birth():
    death = EventFact("death", dates.parse("2020"), preferred=True)
    found = evidence([born("1990"), death])
    assert (found.living, found.reason, found.year) == (False, "death_recorded", 2020)
    found = evidence([EventFact("burial", dates.parse("ABT 1950"), preferred=True)])
    assert (found.reason, found.year) == ("death_recorded", 1950)
    found = evidence([EventFact("death", None, preferred=True)])
    assert (found.living, found.reason, found.year) == (False, "death_recorded", None)


def test_own_birth_wins_over_descendants():
    found = evidence([born("1960")], descendants=[descendant("1900", 1)])
    assert (found.living, found.reason, found.year) == (True, "born_recently", 1960)


def test_partners_and_siblings_over_110():
    found = evidence(
        partners=[RelativeBirth(dates.parse("1920"), "young partner")],
        siblings=[RelativeBirth(dates.parse("1910"), "sister"), RelativeBirth(None, "brother")],
    )
    assert (found.living, found.reason, found.relation, found.relative, found.year) == (
        False,
        "relative_born",
        "sibling",
        "sister",
        1910,
    )
    found = evidence(partners=[RelativeBirth(dates.parse("1905"), "husband")])
    assert (found.reason, found.relation, found.relative) == ("relative_born", "partner", "husband")
    # 106 years: a partner that old can still be alive.
    assert evidence(partners=[RelativeBirth(dates.parse("1920"), "p")]).living is True


def test_the_override_decides_but_the_evidence_ignores_it():
    events = [born("1990")]
    relatives = RelativeBirths()
    assert is_living(events, False, relatives, TODAY) is False
    assert living_evidence(events, relatives, TODAY).living is True
    old = RelativeBirths(descendants=[descendant("1900", 1)])
    assert is_living([], True, old, TODAY) is True
    assert is_living([], None, old, TODAY) is False


def test_relatives_are_read_only_when_no_own_date_decides():
    def explode() -> RelativeBirths:
        raise AssertionError("walked")

    assert living_evidence([born("1990")], explode, TODAY).reason == "born_recently"
    called = []

    def lazy() -> RelativeBirths:
        called.append(True)
        return RelativeBirths()

    assert living_evidence([], lazy, TODAY).reason == "no_dates"
    assert called == [True]


def test_oldest_line_keeps_the_strongest_evidence():
    # Own birth 1945: 81. A child of 1970: 56 + 15 = 71.
    line = oldest_line(dates.parse("1945"), [descendant("1970", 1, "child")], TODAY, ref="me")
    assert (line.ref, line.year, line.generations) == ("me", 1945, 0)
    # No own birth; a child of 1975 (66) against a grandchild of 1960 (96).
    line = oldest_line(
        None, [descendant("1975", 1, "child"), descendant("1960", 2, "grandchild")], TODAY
    )
    assert (line.ref, line.year, line.generations) == ("grandchild", 1960, 2)
    # A new parent is one generation further: a descendant seven down is out of reach.
    assert oldest_line(None, [descendant("2018", 7)], TODAY) is None
    assert oldest_line(None, [descendant(None, 1)], TODAY) is None


def _chain(length: int) -> tuple[FamilyGraph, list]:
    """people[0] is the youngest; people[i + 1] is people[i]'s parent."""

    people = [uuid4() for _ in range(length)]
    families = [
        FamilyNode(uuid4(), partner1_id=parent, children=(ChildLink(child),))
        for child, parent in pairwise(people)
    ]
    return FamilyGraph(families), people


def test_descendant_walk_is_bounded():
    graph, people = _chain(10)
    walk = graph.descendant_generations(people[9], 7)
    assert walk == [(people[9 - g], g) for g in range(1, 8)]


def test_descendant_walk_counts_every_path_length_of_a_pedigree_loop():
    # The grandparent's son marries the grandparent's granddaughter (his niece).
    grandparent, son, daughter, niece, child = (uuid4() for _ in range(5))
    graph = FamilyGraph(
        [
            FamilyNode(
                uuid4(), partner1_id=grandparent, children=(ChildLink(son), ChildLink(daughter))
            ),
            FamilyNode(uuid4(), partner1_id=daughter, children=(ChildLink(niece),)),
            FamilyNode(uuid4(), partner1_id=son, partner2_id=niece, children=(ChildLink(child),)),
        ]
    )
    walk = graph.descendant_generations(grandparent, 7)
    assert (child, 2) in walk and (child, 3) in walk
    assert len(walk) == len(set(walk))


def test_descendant_walk_survives_a_cycle_in_the_data():
    first, second = uuid4(), uuid4()
    graph = FamilyGraph(
        [
            FamilyNode(uuid4(), partner1_id=first, children=(ChildLink(second),)),
            FamilyNode(uuid4(), partner1_id=second, children=(ChildLink(first),)),
        ]
    )
    assert graph.descendant_generations(first, 7) == [(second, 1)]
