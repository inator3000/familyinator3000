"""Close family date notices: what the daily look (backend-kit's daily notices running
``notices.close_dates.tell``) stores for each member, and Remind ahead's routes."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

import pytest
from inator_backend_kit.notifications import Channel, Notifier
from sqlalchemy import delete, select

from app.application.notices.close_dates import DAILY
from app.application.notices.events import EVENTS
from app.infrastructure.notifications import TABLES
from db.models import DailyNoticeState, Notification, UserPreferences, WorkspaceMembership
from tests.family_support import Member, member, name, vital

pytestmark = pytest.mark.asyncio

# No account here names a time zone, so it counts in UTC: past the default time, 09:00.
SAT_5_DEC = datetime(2026, 12, 5, 9, 5, tzinfo=UTC)


def at(day: datetime, days: int) -> datetime:
    return day.replace(day=day.day + days)


async def look(api_database, instant: datetime) -> int:
    notifier = Notifier(
        EVENTS,
        TABLES,
        available=(Channel.INBOX, Channel.PUSH),
        clock=lambda: instant,
        preferences_model=UserPreferences,
    )
    return await DAILY.run(notifier, api_database.session_factory, now=instant)


async def me(who: Member) -> dict:
    return await who.ok("GET", "/api/auth/me")


async def told(api_database, who: Member) -> list[tuple[str, str, str, str]]:
    """What the member was told, oldest first: (event, title, body, url)."""

    user_id = UUID((await me(who))["id"])
    async with api_database.session_factory() as db:
        rows = await db.execute(
            select(Notification.event, Notification.title, Notification.body, Notification.url)
            .where(Notification.user_id == user_id)
            .order_by(Notification.created_at, Notification.id)
        )
        return [tuple(row) for row in rows]


async def join(api_database, owner: Member, other: Member) -> Member:
    """``other`` as a viewer of ``owner``'s archive, acting in it."""

    space = (await me(owner))["default_workspace_id"]
    other_id = (await me(other))["id"]
    async with api_database.session_factory() as db:
        db.add(WorkspaceMembership(workspace_id=UUID(space), user_id=UUID(other_id), role="viewer"))
        await db.commit()
    return replace(other, workspace=space)


async def close(who: Member, *people: dict) -> None:
    await who.ok("POST", "/api/me/close-family", {"person_ids": [p["id"] for p in people]})


def person_link(person: dict, workspace: str) -> str:
    return f"/people/{person['id']}?workspace={workspace}"


async def test_only_the_members_own_close_family_is_told(api_database):
    alice = await member(api_database, "alice")
    bob = await join(api_database, alice, await member(api_database, "bob"))
    space = (await me(alice))["default_workspace_id"]
    olena = await alice.person(name("Olena", "Kovalenko"), birth=vital("5 DEC 1988"))
    petro = await alice.person(name("Petro", "Kovalenko"), birth=vital("5 DEC 1960"))
    await alice.person(name("Hanna", "Kovalenko"), birth=vital("5 DEC 1962"))
    await close(alice, olena)
    await close(bob, petro)

    assert await look(api_database, SAT_5_DEC) == 2

    assert await told(api_database, alice) == [
        ("dates.birthday", "Olena Kovalenko turns 38", "Today", person_link(olena, space)),
        (
            "dates.digest",
            f"Close family · {(await me(alice))['workspaces'][0]['name']}",
            "Today: Olena Kovalenko turns 38",
            f"/timeline?scope=everyone&upcoming=14&close=true&workspace={space}",
        ),
    ]
    bobs = await told(api_database, bob)
    assert [row[:3] for row in bobs] == [
        ("dates.birthday", "Petro Kovalenko turns 66", "Today"),
        ("dates.digest", bobs[1][1], "Today: Petro Kovalenko turns 66"),
    ]


async def test_an_empty_close_family_is_told_nothing(api_database):
    alice = await member(api_database, "alice")
    bob = await join(api_database, alice, await member(api_database, "bob"))
    olena = await alice.person(name("Olena", "Kovalenko"), birth=vital("5 DEC 1988"))
    await close(alice, olena)

    await look(api_database, SAT_5_DEC)

    assert await told(api_database, bob) == []
    assert len(await told(api_database, alice)) == 2


async def test_the_archives_upcoming_switches_apply(api_database):
    alice = await member(api_database, "alice")
    olena = await alice.person(
        name("Olena", "Kovalenko"), birth=vital("5 DEC 1988"), death=vital("5 DEC 2020")
    )
    await close(alice, olena)
    await alice.ok("PATCH", "/api/upcoming-settings", {"birthdays": False})

    await look(api_database, SAT_5_DEC)

    assert [row[:3] for row in await told(api_database, alice)] == [
        ("dates.death_anniversary", "Olena Kovalenko died 6 years ago", "Today"),
        (
            "dates.digest",
            (await told(api_database, alice))[1][1],
            "Today: Olena Kovalenko died 6 years ago",
        ),
    ]


async def test_a_dead_persons_birthday_and_death_anniversary(api_database):
    alice = await member(api_database, "alice")
    ivan = await alice.person(
        name("Ivan", "Kovalenko"), birth=vital("5 DEC 1920"), death=vital("5 DEC 1990")
    )
    await close(alice, ivan)

    await look(api_database, SAT_5_DEC)

    rows = await told(api_database, alice)
    assert [row[:3] for row in rows] == [
        ("dates.birthday", "Ivan Kovalenko would be 106", "Today"),
        ("dates.death_anniversary", "Ivan Kovalenko died 36 years ago", "Today"),
        (
            "dates.digest",
            rows[2][1],
            "Today: Ivan Kovalenko would be 106, Ivan Kovalenko died 36 years ago",
        ),
    ]


async def test_29_february_is_told_on_28_february_of_a_common_year(api_database):
    alice = await member(api_database, "alice")
    olena = await alice.person(name("Olena", "Kovalenko"), birth=vital("29 FEB 2000"))
    await close(alice, olena)

    await look(api_database, datetime(2027, 2, 27, 9, 5, tzinfo=UTC))
    assert await told(api_database, alice) == []
    await look(api_database, datetime(2027, 2, 28, 9, 5, tzinfo=UTC))

    assert (await told(api_database, alice))[0][:3] == (
        "dates.birthday",
        "Olena Kovalenko turns 27",
        "Today",
    )


async def test_remind_ahead_tells_a_date_ahead_and_again_on_its_day(api_database):
    alice = await member(api_database, "alice")
    olena = await alice.person(name("Olena", "Kovalenko"), birth=vital("8 DEC 1988"))
    petro = await alice.person(name("Petro", "Kovalenko"), birth=vital("5 DEC 1960"))
    await close(alice, olena, petro)
    assert (await alice.ok("GET", "/api/me/close-family/notices"))["remind_ahead"] == 0
    saved = await alice.ok("PUT", "/api/me/close-family/notices", {"remind_ahead": 3})
    assert saved["remind_ahead"] == 3
    assert (await alice.refused("PUT", "/api/me/close-family/notices", {"remind_ahead": 2}))[
        0
    ] == 422

    await look(api_database, SAT_5_DEC)

    rows = await told(api_database, alice)
    # The ahead date's day is written in the account's format (the kit's dates).
    assert [row[:2] for row in rows] == [
        ("dates.birthday", "Petro Kovalenko turns 66"),
        ("dates.birthday", "Olena Kovalenko turns 38"),
        ("dates.digest", rows[2][1]),
    ]
    assert rows[0][2] == "Today"
    assert rows[1][2].startswith("In 3 days, ") and "8" in rows[1][2]
    assert rows[2][2] == "Today: Petro Kovalenko turns 66 · In 3 days: Olena Kovalenko turns 38"

    await look(api_database, at(SAT_5_DEC, 3))

    later = (await told(api_database, alice))[3:]
    assert [row[:3] for row in later] == [
        ("dates.birthday", "Olena Kovalenko turns 38", "Today"),
        ("dates.digest", later[1][1], "Today: Olena Kovalenko turns 38"),
    ]


async def test_a_member_of_two_archives_gets_a_digest_per_archive(api_database):
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    olena = await alice.person(name("Olena", "Kovalenko"), birth=vital("5 DEC 1988"))
    await close(alice, olena)
    alice_in_bobs = await join(api_database, bob, alice)
    stepan = await bob.person(name("Stepan", "Hrytsenko"), birth=vital("5 DEC 1950"))
    await close(alice_in_bobs, stepan)

    await look(api_database, SAT_5_DEC)

    names = {one["id"]: one["name"] for one in (await me(alice))["workspaces"]}
    digests = sorted(
        (title, body)
        for event, title, body, _url in await told(api_database, alice)
        if event == "dates.digest"
    )
    assert digests == sorted(
        [
            (
                f"Close family · {names[(await me(alice))['default_workspace_id']]}",
                "Today: Olena Kovalenko turns 38",
            ),
            (
                f"Close family · {names[alice_in_bobs.workspace]}",
                "Today: Stepan Hrytsenko turns 76",
            ),
        ]
    )


async def test_remind_ahead_is_set_once_for_every_archive(api_database):
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    olena = await alice.person(name("Olena", "Kovalenko"), birth=vital("8 DEC 1988"))
    await close(alice, olena)
    alice_in_bobs = await join(api_database, bob, alice)
    stepan = await bob.person(name("Stepan", "Hrytsenko"), birth=vital("8 DEC 1950"))
    await close(alice_in_bobs, stepan)

    # Set once, from her own archive; Bob's archive reads the same value.
    await alice.ok("PUT", "/api/me/close-family/notices", {"remind_ahead": 3})
    assert (await alice_in_bobs.ok("GET", "/api/me/close-family/notices"))["remind_ahead"] == 3

    await look(api_database, SAT_5_DEC)

    digests = sorted(
        body
        for event, _title, body, _url in await told(api_database, alice)
        if event == "dates.digest"
    )
    assert digests == [
        "In 3 days: Olena Kovalenko turns 38",
        "In 3 days: Stepan Hrytsenko turns 76",
    ]


async def test_the_summary_lists_every_archive_with_only_the_callers_own_close_family(
    api_database,
):
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    alices, bobs = (
        (await me(alice))["default_workspace_id"],
        (await me(bob))["default_workspace_id"],
    )
    olena = await alice.person(name("Olena", "Kovalenko"), birth=vital("8 DEC 1988"))
    await close(alice, olena)
    # Names whose order (by name, any case) is neither the archives' age nor plain byte order.
    await alice.ok("PATCH", f"/api/workspaces/{alices}", {"name": "beta family"})
    await bob.ok("PATCH", f"/api/workspaces/{bobs}", {"name": "Charlie archive"})
    alpha = (await alice.ok("POST", "/api/workspaces", {"name": "alpha archive"}))["id"]
    alice_in_bobs = await join(api_database, bob, alice)
    stepan = await bob.person(name("Stepan", "Hrytsenko"), birth=vital("8 DEC 1950"))
    hanna = await bob.person(name("Hanna", "Hrytsenko"), birth=vital("8 DEC 1952"))
    # Bob's own list in his archive, where Alice keeps nobody.
    await close(bob, stepan, hanna)

    summary = await alice_in_bobs.ok("GET", "/api/me/close-family/notices")
    assert [(a["name"], a["total"], a["workspace_id"]) for a in summary["archives"]] == [
        ("alpha archive", 0, alpha),
        ("beta family", 1, alices),
        ("Charlie archive", 0, bobs),
    ]
    # Bob sees his own archive and list only; Alice's are none of his.
    theirs = (await bob.ok("GET", "/api/me/close-family/notices"))["archives"]
    assert [(a["workspace_id"], a["total"]) for a in theirs] == [(bobs, 2)]


async def test_a_rerun_tells_nothing_twice(api_database):
    alice = await member(api_database, "alice")
    olena = await alice.person(name("Olena", "Kovalenko"), birth=vital("5 DEC 1988"))
    await close(alice, olena)
    await alice.ok("PUT", "/api/me/close-family/notices", {"remind_ahead": 1})
    await look(api_database, at(SAT_5_DEC, -1))
    await look(api_database, SAT_5_DEC)
    first = await told(api_database, alice)
    assert len(first) == 4

    # A later look the same day, and one that lost the kit's claim: the dates' own keys
    # still tell each date once on its day and once ahead.
    await look(api_database, SAT_5_DEC.replace(minute=30))
    async with api_database.session_factory() as db:
        await db.execute(delete(DailyNoticeState))
        await db.commit()
    await look(api_database, SAT_5_DEC.replace(minute=35))

    assert await told(api_database, alice) == first


async def test_a_wedding_anniversary_opens_the_wedding(api_database):
    alice = await member(api_database, "alice")
    space = (await me(alice))["default_workspace_id"]
    petro = await alice.person(name("Petro", "Kovalenko"), birth=vital("9 MAR 1960"))
    hanna = await alice.person(name("Hanna", "Kovalenko"), birth=vital("20 MAR 1962"))
    family = await alice.ok(
        "POST", "/api/families", {"partner1_id": petro["id"], "partner2_id": hanna["id"]}
    )
    wedding = await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "marriage",
            "date": {"text": "5 DEC 1985"},
            "participants": [{"family_id": family["id"]}],
        },
    )
    await close(alice, hanna)

    await look(api_database, SAT_5_DEC)

    assert (await told(api_database, alice))[0] == (
        "dates.wedding_anniversary",
        "Petro and Hanna Kovalenko: 41 years married",
        "Today",
        f"/events/{wedding['id']}?workspace={space}",
    )


async def test_a_month_only_date_is_told_on_its_months_first_day_and_never_ahead(api_database):
    alice = await member(api_database, "alice")
    olena = await alice.person(name("Olena", "Kovalenko"), birth=vital("DEC 1988"))
    await close(alice, olena)
    await alice.ok("PATCH", "/api/upcoming-settings", {"inexact_dates": True})
    await alice.ok("PUT", "/api/me/close-family/notices", {"remind_ahead": 3})

    await look(api_database, datetime(2026, 11, 28, 9, 5, tzinfo=UTC))
    assert await told(api_database, alice) == []
    await look(api_database, datetime(2026, 12, 1, 9, 5, tzinfo=UTC))
    await look(api_database, SAT_5_DEC)

    rows = await told(api_database, alice)
    assert [row[:3] for row in rows] == [
        ("dates.birthday", "Olena Kovalenko turns 38", "This month"),
        ("dates.digest", rows[1][1], "This month: Olena Kovalenko turns 38"),
    ]


async def test_an_account_without_a_time_zone_is_told_at_nine_utc(api_database):
    alice = await member(api_database, "alice")
    olena = await alice.person(name("Olena", "Kovalenko"), birth=vital("5 DEC 1988"))
    await close(alice, olena)

    # 09:05 in Kyiv and 08:55 in UTC are both before the account's nine o'clock.
    for early in (SAT_5_DEC.replace(hour=7), SAT_5_DEC.replace(hour=8, minute=55)):
        assert await look(api_database, early) == 0
    assert await look(api_database, SAT_5_DEC) == 1


async def test_a_person_with_two_births_on_record_is_told_on_the_preferred_one(api_database):
    alice = await member(api_database, "alice")
    sofiia = await alice.person(name("Sofiia", "Hrytsenko"), birth=vital("6 DEC 1987"))
    await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "birth",
            "date": {"text": "5 DEC 1987"},
            "participants": [{"person_id": sofiia["id"]}],
        },
    )
    await close(alice, sofiia)

    assert await look(api_database, SAT_5_DEC) == 0
    assert await look(api_database, at(SAT_5_DEC, 1)) == 1
    assert (await told(api_database, alice))[0][:3] == (
        "dates.birthday",
        "Sofiia Hrytsenko turns 39",
        "Today",
    )


@pytest.mark.parametrize("both", [False, True])
async def test_shared_birth_tells_each_close_person_once(api_database, both):
    alice = await member(api_database, "alice")
    first = await alice.person(name("First", "Sample"), death=vital("1 JAN 2020"))
    second = await alice.person(name("Second", "Sample"))
    await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "birth",
            "date": {"text": "5 DEC 2000"},
            "participants": [{"person_id": p["id"], "role": "principal"} for p in (first, second)],
        },
    )
    await close(alice, *([second, first] if both else [second]))
    space = (await me(alice))["default_workspace_id"]
    await look(api_database, SAT_5_DEC)
    await look(api_database, SAT_5_DEC)
    *notices, digest = await told(api_database, alice)
    expected = [("Second Sample turns 26", person_link(second, space))]
    if both:
        expected.append(("First Sample would be 26", person_link(first, space)))
    assert [(row[1], row[3]) for row in notices] == expected
    assert digest[2] == "Today: " + ", ".join(title for title, _ in expected)
    async with api_database.session_factory() as db:
        tags = await db.scalars(
            select(Notification.tag).where(Notification.event == "dates.birthday")
        )
        assert len(set(tags)) == len(expected)
