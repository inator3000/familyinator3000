"""A place page's Events here by date (Misaka 19138 «places Events here не сортуються?»):
every event here once, in date order with the undated ones last, a marriage once with both
partners; the by-person grouping stays as it was."""

from __future__ import annotations

import pytest
from sqlalchemy import event as sa_event

from tests.family_support import member, name
from tests.test_places import inside, place

pytestmark = pytest.mark.asyncio


async def test_events_here_by_date_list_a_marriage_once_with_both_partners(api_database):
    if api_database.engine.dialect.name == "sqlite":
        # SQLite hands back an open row order reversed, so an unordered read cannot match
        # the recorded order by luck (with the two opposite events below).
        @sa_event.listens_for(api_database.engine.sync_engine, "connect")
        def reverse(dbapi_connection, _record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA reverse_unordered_selects = ON")
            cursor.close()

        await api_database.engine.dispose()

    alice = await member(api_database, "alice")
    village = await place(alice, "Зелена Долина")
    church = await place(
        alice, "Свято-Покровська церква", type="building", parents=[inside(village)]
    )
    mykola = await alice.person(
        name("Микола", "Коваль"), birth={"date": {"text": "2 FEB 1932"}, "place_id": village["id"]}
    )
    hanna = await alice.person(name("Ганна", "Коваль"), sex="female")
    petro = await alice.person(name("Петро", "Коваль"))
    family = await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": mykola["id"], "partner2_id": hanna["id"], "kind": "married"},
    )

    async def event(type_, date, **part):
        return (
            await alice.ok(
                "POST",
                "/api/events",
                {
                    "type": type_,
                    "date": {"text": date} if date else None,
                    "place_id": church["id"],
                    "participants": [part],
                },
            )
        )["id"]

    # Recorded out of date order, one without a date in the middle.
    burial = await event("burial", "6 NOV 2004", person_id=mykola["id"])
    undated = await event("baptism", None, person_id=hanna["id"])
    marriage = await event("marriage", "14 OCT 1955", family_id=family["id"])
    baptism = await event("baptism", "20 JUN 1960", person_id=petro["id"])

    # Events with two principals of their own (shared residences), not a family's: one
    # recorded Hanna first, one Mykola first, so no row order the database picks can pass
    # for the recorded one (Rei r2, r3 on #79).
    async def shared(date, first, second):
        return (
            await alice.ok(
                "POST",
                "/api/events",
                {
                    "type": "residence",
                    "date": {"text": date},
                    "place_id": village["id"],
                    "participants": [{"person_id": first["id"]}, {"person_id": second["id"]}],
                },
            )
        )["id"]

    lived = await shared("FROM 1956", hanna, mykola)
    moved = await shared("FROM 1975", mykola, hanna)

    page = await alice.ok("GET", f"/api/places/{village['id']}")
    births = [e["id"] for e in page["events_here"] if e["type"] == "birth"]
    assert [e["id"] for e in page["events_here"]] == [
        *births,
        marriage,
        lived,
        baptism,
        moved,
        burial,
        undated,
    ]
    people = {e["id"]: [p["id"] for p in e["people"]] for e in page["events_here"]}
    assert people[lived] == [hanna["id"], mykola["id"]]
    assert people[moved] == [mykola["id"], hanna["id"]]
    married = next(e for e in page["events_here"] if e["id"] == marriage)
    assert [p["display_name"] for p in married["people"]] == ["Микола Коваль", "Ганна Коваль"]
    assert [
        p["id"] for p in next(e for e in page["events_here"] if e["id"] == baptism)["people"]
    ] == [petro["id"]]

    # By person is as before: the marriage under both partners, people by name.
    groups = {g["person"]["id"]: [e["id"] for e in g["events"]] for g in page["people_here"]}
    assert marriage in groups[mykola["id"]] and marriage in groups[hanna["id"]]
    assert groups[petro["id"]] == [baptism]
