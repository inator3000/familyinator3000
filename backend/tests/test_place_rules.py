"""Which name and which jurisdiction a place had on a day."""

from __future__ import annotations

from datetime import date
from uuid import uuid4

from app.domain.places import Link, Name, PlaceNode, Places, name_on, would_cycle


def _name(text: str, earliest: date | None = None, latest: date | None = None, position=0):
    return Name(uuid4(), position, earliest, latest, text)


def _link(parent, earliest: date | None = None, latest: date | None = None, position=0):
    return Link(uuid4(), position, earliest, latest, parent)


def test_the_name_valid_on_the_day_and_a_dated_rename_beats_an_undated_name():
    names = [
        _name("Poltava", position=0),
        _name("Poltava gubernia", latest=date(1925, 12, 31), position=1),
        _name("Poltava oblast", earliest=date(1937, 1, 1), position=2),
    ]
    assert name_on(names, date(1921, 5, 14)).name == "Poltava gubernia"
    assert name_on(names, date(2026, 1, 1)).name == "Poltava oblast"
    # 1930 lies between the two dated names: only the undated one holds.
    assert name_on(names, date(1930, 1, 1)).name == "Poltava"


def test_in_a_gap_the_last_name_before_it_then_the_first_after():
    names = [
        _name("Poltava gubernia", latest=date(1925, 12, 31)),
        _name("Poltava oblast", earliest=date(1937, 1, 1)),
    ]
    assert name_on(names, date(1930, 6, 1)).name == "Poltava gubernia"
    later = [_name("Dnipro", earliest=date(2016, 5, 19))]
    assert name_on(later, date(1900, 1, 1)).name == "Dnipro"


def test_two_names_valid_at_once_the_later_start_then_the_first_listed():
    names = [
        _name("Sorochintsy", latest=date(1919, 12, 31), position=0),
        _name("Velyki Sorochyntsi", earliest=date(1919, 1, 1), position=1),
        _name("Великі Сорочинці", earliest=date(1919, 1, 1), position=2),
    ]
    assert name_on(names, date(1919, 6, 1)).name == "Velyki Sorochyntsi"


def test_the_chain_follows_the_parents_of_the_day_and_stops_in_a_gap():
    region, uyezd, raion, village = (uuid4() for _ in range(4))
    places = Places(
        [
            PlaceNode(region, "region", [_name("Poltava gubernia")]),
            PlaceNode(uyezd, "district", [_name("Myrhorod uyezd")], [_link(region)]),
            PlaceNode(raion, "district", [_name("Myrhorod raion")], [_link(region)]),
            PlaceNode(
                village,
                "settlement",
                [_name("Velyki Sorochyntsi")],
                [
                    _link(uyezd, latest=date(1923, 12, 31)),
                    _link(raion, earliest=date(1930, 1, 1)),
                ],
            ),
        ]
    )
    assert places.full_name(village, date(1921, 1, 1)) == (
        "Velyki Sorochyntsi, Myrhorod uyezd, Poltava gubernia"
    )
    assert places.full_name(village, date(2000, 1, 1)) == (
        "Velyki Sorochyntsi, Myrhorod raion, Poltava gubernia"
    )
    # 1925–1929: no jurisdiction recorded, none is guessed.
    assert places.full_name(village, date(1926, 1, 1)) == "Velyki Sorochyntsi"


def test_a_place_cannot_lie_inside_itself():
    country, region, town = uuid4(), uuid4(), uuid4()
    places = Places(
        [
            PlaceNode(country, "country", [_name("Ukraine")]),
            PlaceNode(region, "region", [_name("Poltava oblast")], [_link(country)]),
            PlaceNode(town, "settlement", [_name("Poltava")], [_link(region)]),
        ]
    )
    assert would_cycle(places, country, [town]) == town
    assert would_cycle(places, town, [town]) == town
    assert would_cycle(places, town, [country]) is None
