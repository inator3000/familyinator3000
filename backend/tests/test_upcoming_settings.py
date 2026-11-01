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


def switches(dead_ages: bool = True, inexact_dates: bool = False) -> dict[str, bool]:
    """The whole answer, every kind at its default (on)."""

    return {
        "dead_ages": dead_ages,
        "inexact_dates": inexact_dates,
        "birthdays": True,
        "wedding_anniversaries": True,
        "death_anniversaries": True,
    }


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
    assert await alice.ok("GET", SETTINGS) == switches()
    assert rows(await alice.ok("GET", "/api/upcoming", days=7)) == [
        ("birthday", "2026-12-27", 39, None, False),
        ("death", "2027-01-01", 66, None, False),
        ("birth", "2027-01-02", 101, None, False),
    ]

    assert await alice.ok("PATCH", SETTINGS, {"dead_ages": False}) == switches(dead_ages=False)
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
    assert await bob.ok("GET", SETTINGS) == switches()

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

    assert await as_viewer("GET") == (200, switches(inexact_dates=True))
    assert (await as_viewer("PATCH", {"dead_ages": False}))[0] == 403
    assert await alice.ok("GET", SETTINGS) == switches(inexact_dates=True)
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
    assert await alice.ok("GET", SETTINGS) == switches(dead_ages=False)
    assert (await alice.ok("GET", "/api/upcoming", days=7))["days"] == 7


async def _archive(alice) -> None:
    """A birthday (of the living and of the dead), a wedding and a death on the list."""

    await alice.person(name("Софія", "Гриценко"), sex="female", birth=vital("27 DEC 1987"))
    await alice.person(
        name("Степан", "Гриценко"), sex="male", birth=vital("2 JAN 1926"), death=vital("1 JAN 1961")
    )
    one = await alice.person(name("Микола", "Гриценко"), sex="male", birth=vital("1950"))
    two = await alice.person(name("Людмила", "Гриценко"), sex="female", birth=vital("1952"))
    family = await alice.ok(
        "POST", "/api/families", {"partner1_id": one["id"], "partner2_id": two["id"]}
    )
    await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "marriage",
            "date": {"text": "31 DEC 1980"},
            "participants": [{"family_id": family["id"]}],
        },
    )


def kinds(page: dict) -> list[str]:
    return [item["kind"] for item in page["items"]]


# Misaka 20820: «можливість вимкнути народження/весілля/смерті».
async def test_an_off_kind_leaves_the_list_and_says_so(api_database):
    alice = await member(api_database, "alice")
    await _archive(alice)
    settings = await alice.ok("GET", SETTINGS)
    assert (
        settings["birthdays"],
        settings["wedding_anniversaries"],
        settings["death_anniversaries"],
    ) == (True, True, True)
    page = await alice.ok("GET", "/api/upcoming", days=7)
    assert kinds(page) == ["birthday", "anniversary", "death", "birth"]
    assert (page["total"], page["off_types"]) == (4, [])

    # Birthdays: the living's and the dead's alike.
    await alice.ok("PATCH", SETTINGS, {"birthdays": False})
    page = await alice.ok("GET", "/api/upcoming", days=7)
    assert kinds(page) == ["anniversary", "death"]
    assert (page["total"], page["off_types"]) == (2, ["birth"])

    await alice.ok("PATCH", SETTINGS, {"birthdays": True, "wedding_anniversaries": False})
    page = await alice.ok("GET", "/api/upcoming", days=7)
    assert kinds(page) == ["birthday", "death", "birth"]
    assert (page["total"], page["off_types"]) == (3, ["marriage"])

    await alice.ok("PATCH", SETTINGS, {"wedding_anniversaries": True, "death_anniversaries": False})
    page = await alice.ok("GET", "/api/upcoming", days=7)
    assert kinds(page) == ["birthday", "anniversary", "birth"]
    assert (page["total"], page["off_types"]) == (3, ["death"])


async def test_with_every_kind_off_the_list_is_empty_and_says_all_three(api_database):
    alice = await member(api_database, "alice")
    await _archive(alice)
    await alice.ok(
        "PATCH",
        SETTINGS,
        {"birthdays": False, "wedding_anniversaries": False, "death_anniversaries": False},
    )
    page = await alice.ok("GET", "/api/upcoming", days=366)
    assert page["items"] == []
    assert (page["total"], page["has_more"], page["next_cursor"]) == (0, False, None)
    assert page["off_types"] == ["birth", "marriage", "death"]


async def test_a_type_asked_for_cannot_bring_an_off_kind_back(api_database):
    alice = await member(api_database, "alice")
    await _archive(alice)
    await alice.ok("PATCH", SETTINGS, {"death_anniversaries": False})
    assert (await alice.ok("GET", "/api/upcoming", days=7, types="death"))["total"] == 0
    page = await alice.ok("GET", "/api/upcoming?days=7&types=death&types=birth")
    assert kinds(page) == ["birthday", "birth"]
    assert page["total"] == 2


async def test_pages_and_total_count_only_the_kinds_on(api_database):
    alice = await member(api_database, "alice")
    await _archive(alice)
    await alice.ok("PATCH", SETTINGS, {"wedding_anniversaries": False})
    first = await alice.ok("GET", "/api/upcoming", days=7, limit=2)
    assert kinds(first) == ["birthday", "death"]
    assert (first["total"], first["has_more"]) == (3, True)
    second = await alice.ok("GET", "/api/upcoming", days=7, limit=2, cursor=first["next_cursor"])
    assert kinds(second) == ["birth"]
    assert (second["total"], second["has_more"], second["next_cursor"]) == (3, False, None)

    # A cursor from before a switch moved stays good: the rest of the list, without the off kind.
    await alice.ok("PATCH", SETTINGS, {"wedding_anniversaries": True, "death_anniversaries": False})
    after = await alice.ok("GET", "/api/upcoming", days=7, limit=2, cursor=first["next_cursor"])
    assert kinds(after) == ["birth"]
    assert after["total"] == 3


async def test_the_kinds_are_the_archives_own(api_database):
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    await _archive(alice)
    await _archive(bob)
    await alice.ok("PATCH", SETTINGS, {"birthdays": False})
    assert (await bob.ok("GET", "/api/upcoming", days=7))["off_types"] == []
    assert (await bob.ok("GET", SETTINGS))["birthdays"] is True
