"""The order events are listed in (Misaka 19263: «abt. 1997 · Baptism» stood above
«12 Dec 1997 · Birth»).

Every list goes by year; within a year exact days come before a month alone, a year
alone and approximate dates. One person's own events keep a life's frame within each
year: birth, then baptism, open it; death, then burial, close it. Lists that mix people
(Timeline, a place's events) use the plain order only. SQLite and PostgreSQL alike."""

from __future__ import annotations

import pytest

from tests.family_support import Member, member, name
from tests.gedcom_roundtrip import export
from tests.test_places import place

pytestmark = pytest.mark.asyncio


async def add_event(
    alice: Member, type_: str, date: str | None, *, place_id=None, **participant
) -> str:
    return (
        await alice.ok(
            "POST",
            "/api/events",
            {
                "type": type_,
                "date": {"text": date} if date else None,
                "place_id": place_id,
                "participants": [participant],
            },
        )
    )["id"]


async def person_events(alice: Member, person_id: str) -> list[str]:
    page = await alice.ok("GET", f"/api/people/{person_id}")
    return [event["type"] for event in page["events"]]


# Each case: the events as recorded (the one that should come last recorded first, so
# the order they were added in cannot pass for the right one), then the page's order.
PERSON_CASES = [
    # His case.
    ([("baptism", "ABT 1997"), ("birth", "12 DEC 1997")], ["birth", "baptism"]),
    ([("baptism", "5 MAR 1997"), ("birth", "ABT 1997")], ["birth", "baptism"]),
    ([("residence", "1997"), ("occupation", "5 MAR 1997")], ["occupation", "residence"]),
    ([("death", "ABT 1997"), ("residence", "3 MAR 1997")], ["residence", "death"]),
    ([("burial", "ABT 1997"), ("death", "12 DEC 1997")], ["death", "burial"]),
    # Across years plain chronology wins, even when the data look wrong.
    ([("birth", "1997"), ("baptism", "1996")], ["baptism", "birth"]),
    # An undated birth opens the list, an undated death closes it; other undated
    # events stay after the dated ones.
    (
        [("death", None), ("occupation", None), ("residence", "1990"), ("birth", None)],
        ["birth", "residence", "occupation", "death"],
    ),
]


@pytest.mark.parametrize(("recorded", "shown"), PERSON_CASES)
async def test_a_person_s_events_keep_a_life_s_frame_within_a_year(api_database, recorded, shown):
    alice = await member(api_database, "alice")
    olena = await alice.person(name("Олена", "Ткачук"), sex="female")
    for type_, date in recorded:
        await add_event(alice, type_, date, person_id=olena["id"])
    assert await person_events(alice, olena["id"]) == shown


async def test_a_godparent_s_part_stands_between_birth_and_death(api_database):
    # A baptism the person was godparent at is not their own: it does not open their year.
    alice = await member(api_database, "alice")
    olena = await alice.person(name("Олена", "Ткачук"), sex="female")
    child = await alice.person(name("Остап", "Мельник"))
    await add_event(alice, "occupation", "2 FEB 1997", person_id=olena["id"])
    await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "baptism",
            "date": {"text": "ABT 1997"},
            "participants": [
                {"person_id": child["id"]},
                {"person_id": olena["id"], "role": "godparent"},
            ],
        },
    )
    await add_event(alice, "birth", "ABT 1997", person_id=olena["id"])
    assert await person_events(alice, olena["id"]) == ["birth", "occupation", "baptism"]


async def lists_that_mix_people(alice: Member):
    """Two couples in one village in 1997: the Ткачуки's child born in December, the
    Мельники's wedding in March, and a stranger born «abt. 1997» with a residence there
    on 5 May. Recorded latest first."""

    village = await place(alice, "Зелена Долина")
    here = village["id"]
    ostap = await alice.person(name("Остап", "Ткачук"))
    ivan = await alice.person(name("Іван", "Мельник"))
    maria = await alice.person(name("Марія", "Мельник"), sex="female")
    stranger = await alice.person(name("Степан", "Бондар"))
    family = await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": ivan["id"], "partner2_id": maria["id"], "kind": "married"},
    )
    born_abt = await add_event(alice, "birth", "ABT 1997", place_id=here, person_id=stranger["id"])
    birth = await add_event(alice, "birth", "12 DEC 1997", place_id=here, person_id=ostap["id"])
    lived = await add_event(
        alice, "residence", "5 MAY 1997", place_id=here, person_id=stranger["id"]
    )
    wedding = await add_event(
        alice, "marriage", "8 MAR 1997", place_id=here, family_id=family["id"]
    )
    # The December birth stays below the March wedding (a person's frame does not apply
    # across people), and the stranger's approximate birth comes after every exact day.
    return here, [wedding, lived, birth, born_abt]


async def test_the_timeline_goes_by_year_then_exact_days_first(api_database):
    alice = await member(api_database, "alice")
    _here, expected = await lists_that_mix_people(alice)
    items = (await alice.ok("GET", "/api/timeline", scope="everyone", limit=200))["items"]
    assert [item["id"] for item in items] == expected


async def test_the_timeline_pages_follow_the_same_order(api_database):
    alice = await member(api_database, "alice")
    _here, expected = await lists_that_mix_people(alice)
    seen, cursor = [], None
    while True:
        query = {"scope": "everyone", "limit": 1, **({"cursor": cursor} if cursor else {})}
        page = await alice.ok("GET", "/api/timeline", **query)
        seen += [item["id"] for item in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert seen == expected


async def newest_first_case(alice: Member) -> list[str]:
    """The mixed-people case, plus a later year and an undated event: newest first."""

    _here, oldest = await lists_that_mix_people(alice)
    wedding, lived, birth, born_abt = oldest
    someone = await alice.person(name("Олена", "Шевчук"), sex="female")
    later = await add_event(alice, "residence", "2 FEB 1998", person_id=someone["id"])
    undated = await add_event(alice, "occupation", None, person_id=someone["id"])
    # One day, two places in a life: newest first puts the later one (the death) first.
    lost = await alice.person(name("Петро", "Гнатюк"))
    died = await add_event(alice, "death", "9 JUN 1999", person_id=lost["id"])
    born = await add_event(alice, "birth", "9 JUN 1999", person_id=lost["id"])
    # The latest year first; within 1997 the exact days latest first, the approximate
    # birth still after them; the undated event last.
    return [died, born, later, birth, lived, wedding, born_abt, undated]


async def test_the_timeline_can_go_newest_first_with_undated_events_last(api_database):
    alice = await member(api_database, "alice")
    expected = await newest_first_case(alice)
    query = {"scope": "everyone", "limit": 200}
    newest = (await alice.ok("GET", "/api/timeline", order="newest", **query))["items"]
    assert [item["id"] for item in newest] == expected
    oldest = (await alice.ok("GET", "/api/timeline", order="oldest", **query))["items"]
    died, born, later, birth, lived, wedding, born_abt, undated = expected
    assert [item["id"] for item in oldest] == [
        wedding,
        lived,
        birth,
        born_abt,
        later,
        born,
        died,
        undated,
    ]


async def test_timeline_items_name_the_year_the_list_files_them_under(api_database):
    """Decade headers group by the year the list sorts by: «bef. 1960» falls in 1959."""

    alice = await member(api_database, "alice")
    someone = await alice.person(name("Олена", "Шевчук"), sex="female")
    before = await add_event(alice, "residence", "BEF 1960", person_id=someone["id"])
    after = await add_event(alice, "occupation", "AFT 1920", person_id=someone["id"])
    about = await add_event(alice, "birth", "ABT 1900", person_id=someone["id"])
    undated = await add_event(alice, "education", None, person_id=someone["id"])
    items = (await alice.ok("GET", "/api/timeline", scope="everyone", limit=200))["items"]
    years = {item["id"]: item["list_year"] for item in items}
    assert years == {before: 1959, after: 1920, about: 1900, undated: None}


async def test_newest_first_pages_cover_the_timeline_once(api_database):
    alice = await member(api_database, "alice")
    expected = await newest_first_case(alice)
    seen, cursor = [], None
    while True:
        query = {"scope": "everyone", "order": "newest", "limit": 3}
        page = await alice.ok(
            "GET", "/api/timeline", **query, **({"cursor": cursor} if cursor else {})
        )
        seen += [item["id"] for item in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert seen == expected
    # A cursor belongs to its direction.
    first = await alice.ok("GET", "/api/timeline", scope="everyone", order="newest", limit=2)
    status, _code, _params = await alice.refused(
        "GET",
        "/api/timeline",
        scope="everyone",
        order="oldest",
        limit=2,
        cursor=first["next_cursor"],
    )
    assert status in (400, 422)


async def test_a_place_s_events_here_go_by_year_then_exact_days_first(api_database):
    alice = await member(api_database, "alice")
    here, expected = await lists_that_mix_people(alice)
    page = await alice.ok("GET", f"/api/places/{here}")
    assert [event["id"] for event in page["events_here"]] == expected


async def test_the_gedcom_export_writes_a_person_s_events_in_a_life_s_frame(api_database):
    alice = await member(api_database, "alice")
    olena = await alice.person(name("Олена", "Ткачук"), sex="female")
    await add_event(alice, "burial", "ABT 1997", person_id=olena["id"])
    await add_event(alice, "death", "12 DEC 1997", person_id=olena["id"])
    await add_event(alice, "baptism", "ABT 1950", person_id=olena["id"])
    await add_event(alice, "birth", "12 DEC 1950", person_id=olena["id"])
    first = await export(alice)
    text = first.decode("utf-8")
    tags = [row.split()[1] for row in text.splitlines() if row[:2] == "1 "]
    events = [tag for tag in tags if tag in {"BIRT", "BAPM", "DEAT", "BURI"}]
    assert events == ["BIRT", "BAPM", "DEAT", "BURI"]
