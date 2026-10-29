"""The Timeline's lifespans a page at a time (audit 2 C-P2-3): «Everyone» of a 4 373-person
archive drew every bar at once. The chart now asks for pages as Events does; each page also
says what the chart draws of the whole scope (how many per generation, the earliest year),
so the year axis and the generations' counts do not move as pages come. SQLite and
PostgreSQL."""

from __future__ import annotations

import pytest

from tests.family_support import kovalenko, member

pytestmark = pytest.mark.asyncio


async def test_pages_walk_the_whole_scope_once_with_its_axis_and_counts(api_database) -> None:
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    query = {"person_id": family["mykola"], "scope": "everyone"}
    whole = await alice.ok("GET", "/api/timeline/people", **query)
    assert not whole["has_more"] and whole["total"] == len(whole["people"]) > 6

    walked, cursor, seen = [], None, []
    while True:
        page = await alice.ok("GET", "/api/timeline/people", **query, limit=3, cursor=cursor)
        assert len(page["people"]) <= 3
        seen.append((page["total"], page["generations"], page["first_birth"]))
        walked += page["people"]
        if not page["has_more"]:
            break
        cursor = page["next_cursor"]
    assert walked == whole["people"]
    # Every page says the same of the whole scope.
    assert len(set(map(repr, seen))) == 1

    counts = {item["generation"]: item["count"] for item in whole["generations"]}
    assert counts == {
        level: sum(1 for item in whole["people"] if item["generation"] == level) for level in counts
    }
    assert [item["generation"] for item in whole["generations"]] == list(
        dict.fromkeys(item["generation"] for item in whole["people"])
    )
    assert whole["first_birth"] == 1860  # Hryhorii, abt. 1860
    assert whole["first_death_unborn"] is None  # nobody died without a birth

    # A cursor of another scope is refused.
    status, _body, _cookies = await alice.call(
        "GET",
        "/api/timeline/people",
        person_id=family["mykola"],
        scope="ancestors",
        limit=3,
        cursor=cursor,
    )
    assert status == 400
