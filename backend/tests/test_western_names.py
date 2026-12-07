"""Western names (Misaka 12-05, topic 2080): a name's Goes by (``call_name``) that short forms
use, the suffix in the display name, ``_RUFNAME`` through GEDCOM, and the archive's
«Patronymics» switch (Settings → Names)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy import select

from app.application import clock
from app.application.notices.close_dates import DAILY
from app.application.notices.events import EVENTS
from app.infrastructure.notifications import TABLES
from db.models import Notification, UserPreferences, WorkspaceMembership
from tests.family_support import Member, member, name, vital
from tests.gedcom_roundtrip import export
from tests.gedcom_support import imported, lines

pytestmark = pytest.mark.asyncio

SETTINGS = "/api/name-settings"


def call_name_errors(body: dict) -> list[list]:
    return [error["loc"] for error in body["detail"] if error["loc"][-1] == "call_name"]


async def test_goes_by_must_be_a_run_of_the_given_names(api_database):
    alice = await member(api_database, "alice")
    for wrong in ("Tom", "woodrow", "Woodrow Thomas", "Thom"):
        status, body, _ = await alice.call(
            "POST",
            "/api/people",
            {"names": [name("Thomas Woodrow", "Wilson", call_name=wrong)]},
        )
        assert status == 422, wrong
        assert call_name_errors(body) == [["body", "names", 0, "call_name"]], wrong

    person = await alice.person(name("Thomas  Woodrow", "Wilson", call_name=" Woodrow "))
    assert person["names"][0]["call_name"] == "Woodrow"
    assert person["call_name"] == "Woodrow"
    # The full name keeps every given name.
    assert person["display_name"] == "Thomas  Woodrow Wilson"

    run = await alice.person(name("Mary Ann Louise", "Doe", call_name="Mary  Ann"))
    assert run["call_name"] == "Mary Ann"

    # Given names edited so the Goes by is gone: refused on that name's call_name.
    status, body, _ = await alice.call(
        "PATCH",
        f"/api/people/{person['id']}",
        {
            "names": [
                {**name("Thomas", "Wilson", call_name="Woodrow"), "id": person["names"][0]["id"]}
            ]
        },
    )
    assert status == 422
    assert call_name_errors(body) == [["body", "names", 0, "call_name"]]
    cleared = await alice.ok(
        "PATCH",
        f"/api/people/{person['id']}",
        {"names": [{**name("Thomas", "Wilson"), "id": person["names"][0]["id"]}]},
    )
    assert cleared["call_name"] is None


async def test_the_display_name_carries_the_suffix(api_database):
    alice = await member(api_database, "alice")
    father = await alice.person(name("John Fitzgerald", "Kennedy", nickname="Jack"))
    son = await alice.person(name("John Fitzgerald", "Kennedy", suffix="Jr.", nickname="John-John"))
    assert father["display_name"] == "John Fitzgerald Kennedy"
    assert son["display_name"] == "John Fitzgerald Kennedy Jr."
    assert son["names"][0]["display"] == "John Fitzgerald Kennedy Jr."
    listed = await alice.ok("GET", "/api/people", q="Kennedy")
    assert sorted(item["display_name"] for item in listed["items"]) == [
        "John Fitzgerald Kennedy",
        "John Fitzgerald Kennedy Jr.",
    ]


# -- the Close family digest: a short form the server writes -------------------------------

SAT_5_DEC = datetime(2026, 12, 5, 7, 5, tzinfo=UTC)


async def told(api_database, who: Member) -> list[str]:
    from inator_backend_kit.notifications import Channel, Notifier

    notifier = Notifier(
        EVENTS,
        TABLES,
        available=(Channel.INBOX, Channel.PUSH),
        clock=lambda: SAT_5_DEC,
        preferences_model=UserPreferences,
    )
    await DAILY.run(notifier, api_database.session_factory, now=SAT_5_DEC)
    user_id = UUID((await who.ok("GET", "/api/auth/me"))["id"])
    async with api_database.session_factory() as db:
        rows = await db.execute(
            select(Notification.title)
            .where(Notification.user_id == user_id)
            .order_by(Notification.created_at, Notification.id)
        )
        return [row[0] for row in rows]


async def test_short_forms_use_the_goes_by_name(api_database, monkeypatch):
    # The upcoming list counts from the clock's today, so the birthday and the wedding
    # are due on the day the digest runs, not on whatever day the suite runs.
    monkeypatch.setattr(clock, "now", lambda: SAT_5_DEC)
    alice = await member(api_database, "alice")
    woodrow = await alice.person(
        name("Thomas Woodrow", "Wilson", call_name="Woodrow"), birth=vital("5 DEC 1956")
    )
    edith = await alice.person(name("Edith Bolling", "Wilson"), birth=vital("15 OCT 1952"))
    family = await alice.ok(
        "POST", "/api/families", {"partner1_id": woodrow["id"], "partner2_id": edith["id"]}
    )
    await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "marriage",
            "date": {"text": "5 DEC 1985"},
            "participants": [{"family_id": family["id"]}],
        },
    )
    await alice.ok("POST", "/api/me/close-family", {"person_ids": [woodrow["id"]]})

    upcoming = await alice.ok("GET", "/api/upcoming", days=1)
    people = {person["id"]: person for item in upcoming["items"] for person in item["people"]}
    assert people[woodrow["id"]]["call_name"] == "Woodrow"
    assert people[edith["id"]]["call_name"] is None

    assert await told(api_database, alice) == [
        "Woodrow Wilson turns 70",
        "Woodrow and Edith Bolling Wilson: 41 years married",
        "Close family · " + (await alice.ok("GET", "/api/auth/me"))["workspaces"][0]["name"],
    ]


# -- GEDCOM ----------------------------------------------------------------------------------


def name_block(text: str, value: str) -> list[str]:
    """The lines under the ``1 NAME <value>`` line, up to the next level-1 line."""

    rows = text.splitlines()
    start = rows.index(f"1 NAME {value}")
    block = []
    for row in rows[start + 1 :]:
        if row.startswith(("0 ", "1 ")):
            break
        block.append(row)
    return block


PRESIDENTS = lines(
    "0 @I1@ INDI",
    "1 NAME Thomas Woodrow /Wilson/",
    "2 GIVN Thomas Woodrow",
    "2 _RUFNAME Woodrow",
    "0 @I2@ INDI",
    "1 NAME John Fitzgerald /Kennedy/ Jr.",
    "2 _RUFNAME Jack",
    "2 NICK John-John",
).encode()


async def calls(who: Member) -> dict[str, str | None]:
    page = await who.ok("GET", "/api/people")
    return {item["display_name"]: item["call_name"] for item in page["items"]}


@pytest.mark.parametrize("version", ["7.0", "5.5.1"])
async def test_rufname_is_goes_by_through_import_and_export(api_database, stores, version):
    owner = await member(api_database, "importer")
    await imported(owner, api_database, stores, PRESIDENTS)
    # «Jack» is no word of «John Fitzgerald»: kept as it came, not a Goes by.
    assert await calls(owner) == {
        "Thomas Woodrow Wilson": "Woodrow",
        "John Fitzgerald Kennedy Jr.": None,
    }

    text = (await export(owner, version)).decode("utf-8-sig")
    assert "2 _RUFNAME Woodrow" in name_block(text, "Thomas Woodrow /Wilson/")
    assert "2 _RUFNAME Jack" in name_block(text, "John Fitzgerald /Kennedy/ Jr.")
    if version == "7.0":
        assert "2 TAG _RUFNAME " in text.split("\n0 ", 1)[0]

    other = await member(api_database, "other")
    await imported(other, api_database, stores, text.encode(), "export.ged")
    assert await calls(other) == await calls(owner)
    again = (await export(other, version)).decode("utf-8-sig")
    assert name_block(again, "John Fitzgerald /Kennedy/ Jr.") == name_block(
        text, "John Fitzgerald /Kennedy/ Jr."
    )


async def test_rufname_is_read_after_the_patronymic_leaves_the_given_names(api_database, stores):
    owner = await member(api_database, "importer")
    data = lines(
        "0 @I1@ INDI",
        "1 NAME Іван Петрович /Коваленко/",
        "2 _RUFNAME Петрович",
        "0 @I2@ INDI",
        "1 NAME Mary Ann /Doe/",
        "2 ROMN Mary Ann /Doe/",
        "3 _RUFNAME Ann",
    ).encode()
    await imported(owner, api_database, stores, data)
    # Петрович went to the patronymic, so it is no given name to go by.
    assert (await calls(owner))["Іван Петрович Коваленко"] is None
    page = await owner.ok("GET", "/api/people", q="Doe")
    person = await owner.ok("GET", f"/api/people/{page['items'][0]['id']}")
    assert [item["call_name"] for item in person["names"]] == [None, "Ann"]


# -- Settings → Names: «Patronymics» ---------------------------------------------------------


async def test_patronymics_is_on_by_default_and_only_owners_and_editors_switch_it(
    api_database,
):
    alice = await member(api_database, "alice")
    hanna = await alice.person(name("Hanna", "Kovalenko", "Ivanivna"))
    assert await alice.ok("GET", SETTINGS) == {"patronymics": True}

    assert await alice.ok("PATCH", SETTINGS, {"patronymics": False}) == {"patronymics": False}
    assert await alice.ok("GET", SETTINGS) == {"patronymics": False}
    # The names and the display name do not change with the switch.
    again = await alice.ok("GET", f"/api/people/{hanna['id']}")
    assert again["display_name"] == "Hanna Ivanivna Kovalenko"
    assert again["names"][0]["patronymic"] == "Ivanivna"

    me = await alice.ok("GET", "/api/auth/me")
    bob = await member(api_database, "bob")
    bob_id = (await bob.ok("GET", "/api/auth/me"))["id"]
    async with api_database.session_factory() as db:
        db.add(
            WorkspaceMembership(
                workspace_id=UUID(me["default_workspace_id"]), user_id=UUID(bob_id), role="viewer"
            )
        )
        await db.commit()
    viewer = replace(bob, workspace=me["default_workspace_id"])
    assert await viewer.ok("GET", SETTINGS) == {"patronymics": False}
    status, _body, _ = await viewer.call("PATCH", SETTINGS, {"patronymics": True})
    assert status == 403
    assert await alice.ok("GET", SETTINGS) == {"patronymics": False}


async def test_a_merge_keeps_a_goes_by_of_either_twin_name(api_database):
    alice = await member(api_database, "alice")
    # The name that stays has none: the dropped twin's Goes by comes with the merge.
    stays = await alice.person(name("Thomas Woodrow", "Wilson"))
    goes = await alice.person(name("Thomas Woodrow", "Wilson", call_name="Woodrow"))
    await alice.ok("POST", f"/api/people/{goes['id']}/merge", {"into": stays["id"]})
    kept = await alice.ok("GET", f"/api/people/{stays['id']}")
    assert [(n["given"], n["call_name"]) for n in kept["names"]] == [("Thomas Woodrow", "Woodrow")]

    # Both have one: the name that stays keeps its own.
    stays = await alice.person(name("Mary Ann", "Doe", call_name="Mary"))
    goes = await alice.person(name("Mary Ann", "Doe", call_name="Ann"))
    await alice.ok("POST", f"/api/people/{goes['id']}/merge", {"into": stays["id"]})
    kept = await alice.ok("GET", f"/api/people/{stays['id']}")
    assert [n["call_name"] for n in kept["names"]] == ["Mary"]
