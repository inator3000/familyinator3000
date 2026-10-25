""" "Today" is the viewer's calendar date: the IANA zone their browser sends in
X-Timezone, UTC without a valid one. At 2026-10-20 21:30 UTC it is already
21 October in Kyiv (00:30) and still 20 October in New York (17:30)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.application import clock
from tests.family_support import Member, member, name, vital

pytestmark = pytest.mark.asyncio

KYIV_PAST_MIDNIGHT = datetime(2026, 10, 20, 21, 30, tzinfo=UTC)
KYIV_BEFORE_MIDNIGHT = datetime(2026, 10, 20, 20, 59, tzinfo=UTC)


@pytest.fixture
def instant(monkeypatch) -> list[datetime]:
    """The frozen clock; replace its one item to move time."""

    frozen = [KYIV_PAST_MIDNIGHT]
    monkeypatch.setattr(clock, "now", lambda: frozen[0])
    return frozen


async def born_21_october(alice: Member) -> dict:
    return await alice.person(name("Zoriana", "Testenko"), sex="female", birth=vital("21 OCT 2017"))


def days(page: dict) -> list[tuple]:
    return [
        (day["kind"], day["years"], day["in_days"], [person["id"] for person in day["people"]])
        for day in page["items"]
    ]


async def test_upcoming_counts_from_the_viewers_date(api_database, instant):
    alice = await member(api_database, "alice")
    zoriana = await born_21_october(alice)

    kyiv = await replace(alice, zone="Europe/Kyiv").ok("GET", "/api/upcoming", days=1)
    assert kyiv["today"] == "2026-10-21"
    assert days(kyiv) == [("birthday", 9, 0, [zoriana["id"]])]
    assert (await replace(alice, zone="Europe/Kyiv").ok("GET", "/api/dashboard"))[
        "today"
    ] == "2026-10-21"
    # Chromium names Kyiv by its older alias.
    kiev = await replace(alice, zone="Europe/Kiev").ok("GET", "/api/upcoming", days=1)
    assert (kiev["today"], days(kiev)) == ("2026-10-21", days(kyiv))

    new_york = replace(alice, zone="America/New_York")
    assert days(await new_york.ok("GET", "/api/upcoming", days=1)) == []
    # Still the 20th in New York: Zoriana's birthday is tomorrow there.
    two = await new_york.ok("GET", "/api/upcoming", days=2)
    assert two["today"] == "2026-10-20"
    assert days(two) == [("birthday", 9, 1, [zoriana["id"]])]


async def test_a_missing_or_unknown_zone_is_utc(api_database, instant):
    alice = await member(api_database, "alice")
    await born_21_october(alice)

    for zone in (
        None,
        "",
        "Mars/Olympus_Mons",
        "Europe/",
        "../etc/passwd",
        "A" * 5000,
        # A header is Latin-1; as a file name these are 400 bytes.
        "Europe/" + "é" * 200,
        "localtime",
        "Factory",
    ):
        page = await replace(alice, zone=zone).ok("GET", "/api/upcoming", days=1)
        assert (page["today"], days(page)) == ("2026-10-20", []), zone
        board = await replace(alice, zone=zone).ok("GET", "/api/dashboard")
        assert board["today"] == "2026-10-20", zone


async def test_the_age_turns_at_the_viewers_midnight(api_database, instant):
    alice = await member(api_database, "alice")
    zoriana = await born_21_october(alice)
    path = f"/api/people/{zoriana['id']}"
    kyiv = replace(alice, zone="Europe/Kyiv")
    new_york = replace(alice, zone="America/New_York")

    instant[0] = KYIV_BEFORE_MIDNIGHT  # 23:59 in Kyiv
    assert (await kyiv.ok("GET", path))["age"] == 8
    instant[0] = KYIV_PAST_MIDNIGHT  # 00:30 in Kyiv, 17:30 in New York
    assert (await kyiv.ok("GET", path))["age"] == 9
    assert (await new_york.ok("GET", path))["age"] == 8
    assert (await alice.ok("GET", path))["age"] == 8  # no zone: UTC, still 20 October


async def test_no_request_is_the_utc_date(instant):
    """Jobs and the CLI have no viewer."""

    assert clock.today().isoformat() == "2026-10-20"
    token = clock.viewer_zone.set(clock.zone_named("Pacific/Kiritimati"))  # UTC+14
    try:
        assert clock.today().isoformat() == "2026-10-21"
    finally:
        clock.viewer_zone.reset(token)
    assert clock.today().isoformat() == "2026-10-20"


async def test_a_zone_is_an_iana_location_and_its_old_names_still_work():
    # Browsers on older tzdata still send the pre-2022 name of Kyiv.
    assert clock.zone_named("Europe/Kiev") == clock.zone_named("Europe/Kyiv")
    assert clock.zone_named("Europe/Kyiv") is not None
    # Files of the server's own zone database that name no place: a header
    # with one of them would otherwise pick the server's or a placeholder
    # zone for the viewer.
    for not_a_place in ("localtime", "posixrules", "Factory", "posix/Europe/Kyiv"):
        assert clock.zone_named(not_a_place) is None, not_a_place
    # Longer than a file name may be: no zone, not an error.
    assert clock.zone_named("Europe/" + "Ж" * 200) is None
