"""Settings → Upcoming dates (Misaka 19816): «Ages of the dead» and «Approximate and
month-only dates», set for the whole archive by its owners and editors."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy import text

from app.application import clock
from db.models import ArchiveSwitch, WorkspaceMembership
from tests.app_http import app_request
from tests.family_support import member, name, vital

pytestmark = pytest.mark.asyncio

SETTINGS = "/api/upcoming-settings"


@pytest.fixture(autouse=True)
def frozen(monkeypatch) -> None:
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 12, 27, 12, 0, tzinfo=UTC))


def rows(page: dict) -> list[tuple]:
    return [
        (item["kind"], item["on"], item["years"], item["approx"], item["month_only"])
        for item in page["items"]
    ]


async def test_ages_of_the_dead_on_by_default_and_off_without_an_age(api_database):
    alice = await member(api_database, "alice")
    await alice.person(
        name("Степан", "Гриценко"), sex="male", birth=vital("2 JAN 1926"), death=vital("1 JAN 1961")
    )
    await alice.person(name("Софія", "Гриценко"), sex="female", birth=vital("27 DEC 1987"))
    assert await alice.ok("GET", SETTINGS) == {"dead_ages": True, "inexact_dates": False}
    assert rows(await alice.ok("GET", "/api/upcoming", days=7)) == [
        ("birthday", "2026-12-27", 39, None, False),
        ("death", "2027-01-01", 66, None, False),
        ("birth", "2027-01-02", 101, None, False),
    ]

    assert await alice.ok("PATCH", SETTINGS, {"dead_ages": False}) == {
        "dead_ages": False,
        "inexact_dates": False,
    }
    # Only the dead's birthday loses its age: the living's and the death keep theirs.
    assert rows(await alice.ok("GET", "/api/upcoming", days=7)) == [
        ("birthday", "2026-12-27", 39, None, False),
        ("death", "2027-01-01", 66, None, False),
        ("birth", "2027-01-02", None, None, False),
    ]
    await alice.ok("PATCH", SETTINGS, {"dead_ages": True})
    assert rows(await alice.ok("GET", "/api/upcoming", days=7))[2][2] == 101


async def test_approximate_and_month_only_dates_count_only_when_on(api_database):
    alice = await member(api_database, "alice")
    texts = {
        "about": "ABT 28 DEC 1950",
        "estimated": "EST 30 DEC 1940",
        "calculated": "CAL 2 JAN 1930",
        "december": "DEC 1960",
        "january": "ABT JAN 1970",
        "november": "NOV 1980",  # the range does not touch November
        "year": "1950",
        "before": "BEF 29 DEC 1950",
        "between": "BET 27 DEC 1950 AND 29 DEC 1950",
        "this_december": "DEC 2026",  # not a year old yet
    }
    for written in texts.values():
        await alice.person(name("Іван", "Гриценко"), sex="male", birth=vital(written))
    assert (await alice.ok("GET", "/api/upcoming", days=7))["items"] == []

    assert (await alice.ok("PATCH", SETTINGS, {"inexact_dates": True}))["inexact_dates"]
    page = await alice.ok("GET", "/api/upcoming", days=7)
    assert rows(page) == [
        # Approximate days among the days, with their mark.
        ("birthday", "2026-12-28", 76, "abt.", False),
        ("birthday", "2026-12-30", 86, "est.", False),
        ("birthday", "2027-01-02", 97, "calc.", False),
        # Then the months the range touches, without a day: this one, then January.
        ("birthday", "2026-12-01", 66, None, True),
        ("birthday", "2027-01-01", 57, "abt.", True),
    ]
    assert [item["in_days"] for item in page["items"][3:]] == [0, 5]
    assert page["items"][4]["date"] == "abt. Jan 1970"


async def test_viewers_read_the_switches_and_cannot_change_them(api_database):
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    await alice.ok("PATCH", SETTINGS, {"inexact_dates": True})
    # Bob's own archive keeps the defaults.
    assert await bob.ok("GET", SETTINGS) == {"dead_ages": True, "inexact_dates": False}

    space = (await alice.ok("GET", "/api/auth/me"))["default_workspace_id"]
    bob_id = (await bob.ok("GET", "/api/auth/me"))["id"]
    async with api_database.session_factory() as db:
        db.add(WorkspaceMembership(workspace_id=UUID(space), user_id=UUID(bob_id), role="viewer"))
        await db.commit()

    async def as_viewer(method: str, payload: dict | None = None):
        status, body, _cookies = await app_request(
            method,
            SETTINGS,
            payload=payload,
            headers={"authorization": f"Bearer {bob.token}", "x-workspace-id": space},
            client_host=bob.host,
        )
        return status, body

    assert await as_viewer("GET") == (200, {"dead_ages": True, "inexact_dates": True})
    assert (await as_viewer("PATCH", {"dead_ages": False}))[0] == 403
    assert await alice.ok("GET", SETTINGS) == {"dead_ages": True, "inexact_dates": True}
    status, _code, _params = await alice.refused("PATCH", SETTINGS, {"ages": False})
    assert status == 422


async def test_a_dead_birthday_keeps_its_place_without_its_age(api_database):
    """Rei r1 on #134: switching the age off must not reorder the day."""

    alice = await member(api_database, "alice")
    await alice.person(
        name("Гнат", "Гриценко"), sex="male", birth=vital("28 DEC 1890"), death=vital("1961")
    )
    await alice.person(
        name("Петро", "Гриценко"), sex="male", birth=vital("1950"), death=vital("28 DEC 2000")
    )
    on = rows(await alice.ok("GET", "/api/upcoming", days=3))
    assert [(kind, years) for kind, _on, years, *_ in on] == [("birth", 136), ("death", 26)]
    await alice.ok("PATCH", SETTINGS, {"dead_ages": False})
    off = rows(await alice.ok("GET", "/api/upcoming", days=3))
    assert [(kind, years) for kind, _on, years, *_ in off] == [("birth", None), ("death", 26)]


async def test_the_archive_s_other_switches_do_not_reach_upcoming(api_database):
    """Rei r1 on #134: ``archive_switches`` holds every archive switch; a later one (here
    written past the CHECK, which knows only today's two) must not break Upcoming."""

    alice = await member(api_database, "alice")
    await alice.ok("PATCH", SETTINGS, {"dead_ages": False})
    space = UUID((await alice.ok("GET", "/api/auth/me"))["default_workspace_id"])
    async with api_database.session_factory() as db:
        if db.bind.dialect.name == "sqlite":
            await db.execute(text("PRAGMA ignore_check_constraints = ON"))
        else:
            await db.execute(
                text("ALTER TABLE archive_switches DROP CONSTRAINT ck_archive_switches_switch")
            )
        db.add(ArchiveSwitch(workspace_id=space, switch="research_x", enabled=True))
        await db.commit()
    assert await alice.ok("GET", SETTINGS) == {"dead_ages": False, "inexact_dates": False}
    assert (await alice.ok("GET", "/api/upcoming", days=7))["days"] == 7
