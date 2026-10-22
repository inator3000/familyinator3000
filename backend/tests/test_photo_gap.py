"""Research's Photo gap: a living person without a photo, with only old ones (10 years, 5
under 18) or with only undated ones; the tree, the person page and the dashboard agree."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from app.application import clock
from app.domain.dates import parse
from app.domain.people import photo_gap
from tests.family_support import Member, member, name, vital
from tests.media_support import image_bytes, upload

TODAY = date(2026, 10, 22)


def gap(birth: str | None, *photos: str | None, living: bool = True) -> str | None:
    return photo_gap(
        living=living,
        birth=parse(birth) if birth else None,
        photos=[parse(photo) if photo else None for photo in photos],
        today=TODAY,
    )


def test_no_photo_asks_for_one() -> None:
    assert gap("1960") == "none"
    assert gap(None) == "none"


def test_an_adult_with_only_old_photos_asks_for_a_recent_one() -> None:
    assert gap("1960", "2015", "1990") == "old"
    # Ten years to the day is not older than ten years.
    assert gap("1960", "22 OCT 2016") is None
    assert gap("1960", "21 OCT 2016") == "old"


def test_a_minor_asks_after_five_years() -> None:
    assert gap("2012", "2020") == "old"
    assert gap("2012", "2022") is None
    # The same photo is recent enough for an adult.
    assert gap("1990", "2020") is None
    # Turned 18 yesterday or today: the ten-year limit holds.
    assert gap("21 OCT 2008", "2020") is None
    assert gap("22 OCT 2008", "2020") is None
    assert gap("23 OCT 2008", "2020") == "old"


def test_an_undated_photo_set_asks_for_a_date() -> None:
    assert gap("1960", None, None) == "undated"
    # A phrase is no date.
    assert gap("1960", "(at the dacha)") == "undated"
    # One dated photo decides.
    assert gap("1960", None, "2024") is None
    assert gap("1960", None, "2001") == "old"


def test_approximate_dates_count_by_their_last_stated_day() -> None:
    assert gap("1960", "abt. 2016") is None
    assert gap("1960", "abt. 2015") == "old"
    assert gap("1960", "BET 2010 AND 2018") is None
    assert gap("1960", "BEF 2016") == "old"
    # An open end reaches today.
    assert gap("1960", "AFT 1990") is None


def test_the_dead_are_never_flagged() -> None:
    assert gap("1900", living=False) is None
    assert gap("1900", "1950", living=False) is None
    assert gap("1900", None, living=False) is None


# -- the API ---------------------------------------------------------------------


@pytest.fixture
def frozen(monkeypatch) -> None:
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 10, 22, 12, 0, tzinfo=UTC))


async def _photo(alice: Member, person_id: str, when: str | None, kind: str = "photo") -> None:
    status, body = await upload(alice, image_bytes(), "p.png", person_id=person_id, kind=kind)
    assert status == 201, body
    if when:
        await alice.ok("PATCH", f"/api/media/{body['id']}", {"date": {"text": when}})


@pytest.mark.asyncio
async def test_tree_person_page_and_dashboard_share_the_photo_gap(
    api_database, stores, frozen
) -> None:
    alice = await member(api_database, "alice")
    ids = {}
    for key, given, birth, death in (
        ("bare", "Bohdan", "1970", None),
        ("old", "Vira", "1965", None),
        ("minor", "Taras", "2014", None),
        ("recent", "Olena", "1980", None),
        ("undated", "Iryna", "1975", None),
        ("papers", "Stepan", "1972", None),
        ("dead", "Hryhorii", "1890", "1950"),
    ):
        fields = {"birth": vital(birth)}
        if death:
            fields["death"] = vital(death)
        ids[key] = (await alice.person(name(given, "Testenko"), **fields))["id"]
    # Partners and children so one tree holds everyone.
    for key in ("old", "minor", "recent", "undated", "papers", "dead"):
        await alice.ok(
            "POST",
            f"/api/people/{ids['bare']}/relatives",
            {"relation": "sibling", "person_id": ids[key]},
        )
    await _photo(alice, ids["old"], "2012")
    await _photo(alice, ids["minor"], "2020")
    await _photo(alice, ids["recent"], "2012")
    await _photo(alice, ids["recent"], "abt. 2023")
    await _photo(alice, ids["undated"], None)
    # A document shows nobody: Stepan still has no photo.
    await _photo(alice, ids["papers"], "2025", kind="document")
    await _photo(alice, ids["dead"], None)

    expected = {
        "bare": "none",
        "old": "old",
        "minor": "old",
        "recent": None,
        "undated": "undated",
        "papers": "none",
        "dead": None,
    }
    tree = await alice.ok("GET", "/api/tree", focus=ids["bare"], mode="all")
    drawn = {person["id"]: person["photo"] for person in tree["people"]}
    assert {key: drawn[pid] for key, pid in ids.items()} == expected
    for key, pid in ids.items():
        assert (await alice.ok("GET", f"/api/people/{pid}"))["photo"] == expected[key], key
    board = await alice.ok("GET", "/api/dashboard")
    assert board["research"]["photo"] == 5
