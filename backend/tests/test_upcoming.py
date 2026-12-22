"""Upcoming dates: birthdays, wedding and death anniversaries in the
next N days, today included, counted from the viewer's day."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.application import clock
from tests.family_support import Member, member, name, vital

pytestmark = pytest.mark.asyncio


@pytest.fixture
def instant(monkeypatch) -> list[datetime]:
    """The frozen clock; replace its one item to move time."""

    frozen = [datetime(2026, 12, 27, 12, 0, tzinfo=UTC)]
    monkeypatch.setattr(clock, "now", lambda: frozen[0])
    return frozen


def rows(page: dict) -> list[tuple]:
    return [
        (
            item["kind"],
            item["on"],
            item["in_days"],
            item["years"],
            [p["id"] for p in item["people"]],
        )
        for item in page["items"]
    ]


async def married(alice: Member, one: dict, two: dict, text: str) -> str:
    family = await alice.ok(
        "POST", "/api/families", {"partner1_id": one["id"], "partner2_id": two["id"]}
    )
    await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "marriage",
            "date": {"text": text},
            "participants": [{"family_id": family["id"]}],
        },
    )
    return family["id"]


async def test_the_range_runs_over_new_year(api_database, instant):
    alice = await member(api_database, "alice")
    sofiia = await alice.person(name("Софія", "Гриценко"), sex="female", birth=vital("27 DEC 1987"))
    stepan = await alice.person(
        name("Степан", "Гриценко"), sex="male", birth=vital("2 JAN 1926"), death=vital("9 JAN 1961")
    )
    mykola = await alice.person(name("Микола", "Гриценко"), sex="male", birth=vital("1950"))
    liudmyla = await alice.person(name("Людмила", "Гриценко"), sex="female", birth=vital("1952"))
    await married(alice, mykola, liudmyla, "31 DEC 1980")

    week = await alice.ok("GET", "/api/upcoming", days=7)
    assert (week["today"], week["days"]) == ("2026-12-27", 7)
    assert rows(week) == [
        ("birthday", "2026-12-27", 0, 39, [sofiia["id"]]),
        ("anniversary", "2026-12-31", 4, 46, [mykola["id"], liudmyla["id"]]),
        # The dead's birthday counts the years into next year; so does the death.
        ("birth", "2027-01-02", 6, 101, [stepan["id"]]),
    ]
    assert week["items"][2]["date"] == "2 Jan 1926"
    # The last day is today + 6: the death on 9 January needs 14.
    fortnight = await alice.ok("GET", "/api/upcoming", days=14)
    assert rows(fortnight)[-1] == ("death", "2027-01-09", 13, 66, [stepan["id"]])
    # A birthday that has passed this year comes round next year, a year older; each
    # date shows once, at its next time, even in a range of a year.
    taras = await alice.person(name("Тарас", "Гриценко"), sex="male", birth=vital("20 DEC 1990"))
    year = rows(await alice.ok("GET", "/api/upcoming", days=366))
    assert year[-1] == ("birthday", "2027-12-20", 358, 37, [taras["id"]])
    assert [row[4] for row in year].count([sofiia["id"]]) == 1


async def test_an_ended_marriage_says_so(api_database, instant):
    """Both partners living is not «N years married» after a divorce."""

    alice = await member(api_database, "alice")
    mykola = await alice.person(name("Микола", "Гриценко"), sex="male", birth=vital("1950"))
    liudmyla = await alice.person(name("Людмила", "Гриценко"), sex="female", birth=vital("1952"))
    taras = await alice.person(name("Тарас", "Гриценко"), sex="male", birth=vital("1951"))
    olha = await alice.person(name("Ольга", "Савчук"), sex="female", birth=vital("1953"))
    family_id = await married(alice, mykola, liudmyla, "31 DEC 1980")
    await married(alice, taras, olha, "29 DEC 1979")
    await alice.ok(
        "POST",
        "/api/events",
        {"type": "divorce", "date": {"text": "1990"}, "participants": [{"family_id": family_id}]},
    )

    page = await alice.ok("GET", "/api/upcoming", days=7)
    assert [(item["years"], item["ended"]) for item in page["items"]] == [(47, False), (46, True)]


async def test_29_february_falls_on_28_february_in_a_common_year(api_database, instant):
    alice = await member(api_database, "alice")
    leap = await alice.person(name("Орися", "Гриценко"), sex="female", birth=vital("29 FEB 2000"))

    instant[0] = datetime(2027, 2, 25, 12, 0, tzinfo=UTC)
    common = await alice.ok("GET", "/api/upcoming", days=7)
    assert rows(common) == [("birthday", "2027-02-28", 3, 27, [leap["id"]])]

    instant[0] = datetime(2028, 2, 25, 12, 0, tzinfo=UTC)
    leap_year = await alice.ok("GET", "/api/upcoming", days=7)
    assert rows(leap_year) == [("birthday", "2028-02-29", 4, 28, [leap["id"]])]

    # Past 28 February in a common year it waits for the next one.
    instant[0] = datetime(2027, 3, 1, 12, 0, tzinfo=UTC)
    later = await alice.ok("GET", "/api/upcoming", days=366)
    assert rows(later) == [("birthday", "2028-02-29", 365, 28, [leap["id"]])]


async def test_a_year_of_366_days_reaches_the_day_before_today_across_a_29_february(
    api_database, instant
):
    """The Timeline's «Next year» asks for 366 days; with a 29 February in
    the window, 365 would stop a day short of yesterday's date next year."""

    alice = await member(api_database, "alice")
    may = await alice.person(name("Марія", "Гриценко"), sex="female", birth=vital("31 MAY 1990"))
    instant[0] = datetime(2027, 6, 1, 12, 0, tzinfo=UTC)
    short = await alice.ok("GET", "/api/upcoming", days=365)
    assert rows(short) == []
    year = await alice.ok("GET", "/api/upcoming", days=366)
    assert rows(year) == [("birthday", "2028-05-31", 365, 38, [may["id"]])]


async def test_only_exact_single_days_of_past_years_count(api_database, instant):
    alice = await member(api_database, "alice")
    for text in ("ABT 28 DEC 1950", "DEC 1950", "1950", "BET 27 DEC 1950 AND 29 DEC 1950"):
        await alice.person(name("Іван", "Неточний"), sex="male", birth=vital(text))
    # Born this year: no birthday yet.
    await alice.person(name("Марта", "Гриценко"), sex="female", birth=vital("28 DEC 2026"))

    page = await alice.ok("GET", "/api/upcoming", days=30)
    assert page["items"] == []


async def test_the_range_is_one_day_to_a_year(api_database, instant):
    alice = await member(api_database, "alice")
    for days in (0, 367):
        status, _code, _params = await alice.refused("GET", "/api/upcoming", days=days)
        assert status == 422, days
    assert (await alice.ok("GET", "/api/upcoming"))["days"] == 14


async def test_a_row_can_show_who_the_people_are(api_database, instant):
    """The mini profile of a couple needs each one's years and portrait."""

    alice = await member(api_database, "alice")
    mykola = await alice.person(name("Микола", "Гриценко"), sex="male", birth=vital("4 MAR 1952"))
    liudmyla = await alice.person(
        name("Людмила", "Гриценко"), sex="female", birth=vital("12 JUN 1955")
    )
    await married(alice, mykola, liudmyla, "31 DEC 1980")
    item = (await alice.ok("GET", "/api/upcoming", days=7))["items"][0]
    assert [(p["id"], p["lifespan"], p["portrait_url"]) for p in item["people"]] == [
        (mykola["id"], "b. 1952", None),
        (liudmyla["id"], "b. 1955", None),
    ]


async def test_the_livings_birthdays_lead_their_day(api_database, instant):
    alice = await member(api_database, "alice")
    dead = await alice.person(name("Остап"), birth=vital("30 DEC 1901"), death=vital("1970"))
    living = await alice.person(name("Леся"), birth=vital("30 DEC 1990"))
    page = await alice.ok("GET", "/api/upcoming", days=7)
    assert [(kind, people) for kind, _on, _in, _years, people in rows(page)] == [
        ("birthday", [living["id"]]),
        ("birth", [dead["id"]]),
    ]


async def _claim(alice: Member, kind: str, text: str, **target) -> dict:
    return await alice.ok(
        "POST",
        "/api/events",
        {"type": kind, "date": {"text": text}, "participants": [target]},
    )


async def test_competing_dates_count_once_by_the_preferred_one(api_database, instant):
    # Two births, two deaths, two weddings on record: an import or a merge keeps both
    # claims and marks one preferred, the one the person's page goes by.
    alice = await member(api_database, "alice")
    ivan = await alice.person(
        name("Іван", "Гриценко"), birth=vital("28 DEC 1920"), death=vital("29 DEC 1990")
    )
    olha = await alice.person(name("Ольга", "Гриценко"), sex="female", birth=vital("1922"))
    family = await married(alice, ivan, olha, "30 DEC 1945")
    other = await _claim(alice, "birth", "1 JAN 1921", person_id=ivan["id"])
    await _claim(alice, "death", "2 JAN 1991", person_id=ivan["id"])
    await _claim(alice, "marriage", "3 JAN 1946", family_id=family)

    def told(page: dict) -> list[tuple]:
        return [(item["kind"], item["on"]) for item in page["items"]]

    assert told(await alice.ok("GET", "/api/upcoming", days=30)) == [
        ("birth", "2026-12-28"),
        ("death", "2026-12-29"),
        ("anniversary", "2026-12-30"),
    ]
    # Make preferred moves the day.
    await alice.ok("POST", f"/api/events/{other['id']}/preferred", {"person_id": ivan["id"]})
    assert told(await alice.ok("GET", "/api/upcoming", days=30)) == [
        ("death", "2026-12-29"),
        ("anniversary", "2026-12-30"),
        ("birth", "2027-01-01"),
    ]
