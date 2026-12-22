"""A place's page holds the first rows of its lists and the rest comes a page at a time:
a region's page once held every event inside it. SQLite and PostgreSQL."""

from __future__ import annotations

import json

import pytest

from app.application.places.queries import PAGE_ROWS
from tests.family_support import member
from tests.gedcom_support import imported, lines

pytestmark = pytest.mark.asyncio

PEOPLE = 2 * PAGE_ROWS + 20
CURSORS = ("events", "people", "born", "married", "died")


async def _region(owner, api_database, stores, people: int = PEOPLE) -> str:
    """A region with ``people`` born in its villages; every second one also died there."""

    rows = []
    for n in range(people):
        rows += [f"0 @I{n}@ INDI", f"1 NAME Person{n:03} /Fictional/", "1 BIRT"]
        rows += [f"2 DATE {1700 + n}", f"2 PLAC Village{n % 7}, Region"]
        if n % 2:
            rows += ["1 DEAT", f"2 DATE {1760 + n}", f"2 PLAC Village{n % 5}, Region"]
    assert (await imported(owner, api_database, stores, lines(*rows).encode()))["status"] == "done"
    found = await owner.ok("GET", "/api/places", q="Region", limit=200)
    return next(item["id"] for item in found["items"] if item["name"] == "Region")


async def _rest(owner, path: str, cursor: str | None, **query) -> list[dict]:
    found = []
    while cursor is not None:
        page = await owner.ok("GET", path, cursor=cursor, limit=30, **query)
        assert 0 < len(page["items"]) <= 30
        assert page["has_more"] is (page["next_cursor"] is not None)
        found += page["items"]
        cursor = page["next_cursor"]
    return found


async def test_every_row_comes_once_and_in_order(owner, api_database, stores):
    region = await _region(owner, api_database, stores)
    page = await owner.ok("GET", f"/api/places/{region}")
    assert (page["events"], page["people"]) == (PEOPLE + PEOPLE // 2, PEOPLE)
    for name in ("events", "people", "born", "died"):
        assert len(page[f"{name}_here"]) == PAGE_ROWS

    path = f"/api/places/{region}"
    events = page["events_here"] + await _rest(owner, f"{path}/events", page["events_cursor"])
    years = [event["date"]["start"]["year"] for event in events]
    assert len({event["id"] for event in events}) == len(events) == page["events"]
    assert years == sorted(years)

    names = [f"Person{n:03} Fictional" for n in range(PEOPLE)]
    people = page["people_here"] + await _rest(owner, f"{path}/people", page["people_cursor"])
    assert [row["person"]["display_name"] for row in people] == names
    assert [len(row["events"]) for row in people] == [1 + n % 2 for n in range(PEOPLE)]

    for part, expected in (("born", names), ("died", names[1::2])):
        rest = await _rest(owner, f"{path}/people", page[f"{part}_cursor"], part=part)
        shown = [person["display_name"] for person in page[f"{part}_here"]]
        assert shown + [row["person"]["display_name"] for row in rest] == expected
    assert (page["married_here"], page["married_cursor"]) == ([], None)


async def test_a_larger_place_does_not_make_a_larger_answer(owner, api_database, stores):
    region = await _region(owner, api_database, stores)
    answer = await owner.ok("GET", f"/api/places/{region}")
    rows = len(answer["events_here"]) + sum(len(r["events"]) for r in answer["people_here"])
    assert rows <= 3 * PAGE_ROWS
    assert len(json.dumps(answer)) < 400_000


async def test_a_short_list_has_no_cursor(owner, api_database, stores):
    region = await _region(owner, api_database, stores, people=5)
    page = await owner.ok("GET", f"/api/places/{region}")
    assert len(page["events_here"]) == page["events"] == 7
    assert [page[f"{name}_cursor"] for name in CURSORS] == [None] * 5


async def test_a_cursor_is_for_its_own_list(owner, api_database, stores):
    region = await _region(owner, api_database, stores)
    page = await owner.ok("GET", f"/api/places/{region}")
    for path, query in (
        ("people", {"cursor": page["events_cursor"]}),
        ("people", {"cursor": page["people_cursor"], "part": "born"}),
        ("events", {"cursor": "nonsense"}),
    ):
        status, _body, _cookies = await owner.call("GET", f"/api/places/{region}/{path}", **query)
        assert status == 400

    # The last row shown is gone: the list starts over.
    last = page["events_here"][-1]["id"]
    await owner.ok("DELETE", f"/api/events/{last}")
    status, body, _cookies = await owner.call(
        "GET", f"/api/places/{region}/events", cursor=page["events_cursor"]
    )
    assert (status, body["detail"]["code"]) == (400, "cursor_query_mismatch")


async def test_a_place_saved_answers_with_what_was_saved(owner, api_database, stores):
    region = await _region(owner, api_database, stores, people=5)
    await owner.ok("GET", f"/api/places/{region}")  # the archive is kept as it was
    saved = await owner.ok(
        "PATCH", f"/api/places/{region}", {"names": [{"name": "Land"}], "note": "Renamed"}
    )
    assert (saved["name"], saved["note"], len(saved["events_here"])) == ("Land", "Renamed", 7)
    assert (await owner.ok("GET", f"/api/places/{region}"))["name"] == "Land"


async def test_another_archive_s_place_has_no_rows(owner, api_database, stores):
    region = await _region(owner, api_database, stores, people=5)
    stranger = await member(api_database, "stranger")
    for path in ("events", "people"):
        status, _body, _cookies = await stranger.call("GET", f"/api/places/{region}/{path}")
        assert status == 404


async def test_a_merged_place_s_id_gives_the_rows_of_the_one_that_stays(
    owner, api_database, stores
):
    region = await _region(owner, api_database, stores)
    gone = await owner.ok("POST", "/api/places", {"type": "region", "names": [{"name": "Area"}]})
    await owner.ok("POST", f"/api/places/{gone['id']}/merge", {"into": region})
    page = await owner.ok("GET", f"/api/places/{gone['id']}")
    assert page["id"] == region
    for path, cursor in (("events", "events_cursor"), ("people", "people_cursor")):
        rows = await owner.ok("GET", f"/api/places/{gone['id']}/{path}", cursor=page[cursor])
        assert len(rows["items"]) == PAGE_ROWS
