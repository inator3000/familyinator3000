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
        # Rows come back reversed wherever a query leaves their order open, so the people
        # of an event cannot follow the database's row order by luck (Rei r2 on #79).
        @sa_event.listens_for(api_database.engine.sync_engine, "checkout")
        def reverse(dbapi_connection, _record, _proxy):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA reverse_unordered_selects = ON")
            cursor.close()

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
    # One event with two principals of its own (a shared residence), not a family's.
    shared = (
        await alice.ok(
            "POST",
            "/api/events",
            {
                "type": "residence",
                "date": {"text": "FROM 1956"},
                "place_id": village["id"],
                "participants": [{"person_id": hanna["id"]}, {"person_id": mykola["id"]}],
            },
        )
    )["id"]

    page = await alice.ok("GET", f"/api/places/{village['id']}")
    births = [e["id"] for e in page["events_here"] if e["type"] == "birth"]
    assert [e["id"] for e in page["events_here"]] == [
        *births,
        marriage,
        shared,
        baptism,
        burial,
        undated,
    ]
    lived = next(e for e in page["events_here"] if e["id"] == shared)
    assert [p["id"] for p in lived["people"]] == [hanna["id"], mykola["id"]]
    married = next(e for e in page["events_here"] if e["id"] == marriage)
    assert [p["display_name"] for p in married["people"]] == ["Микола Коваль", "Ганна Коваль"]
    assert [
        p["id"] for p in next(e for e in page["events_here"] if e["id"] == baptism)["people"]
    ] == [petro["id"]]

    # By person is as before: the marriage under both partners, people by name.
    groups = {g["person"]["id"]: [e["id"] for e in g["events"]] for g in page["people_here"]}
    assert marriage in groups[mykola["id"]] and marriage in groups[hanna["id"]]
    assert groups[petro["id"]] == [baptism]
