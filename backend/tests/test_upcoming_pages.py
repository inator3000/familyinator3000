"""A big archive's Upcoming: «Next year» of 4 373 people was 12 MB of JSON
and every row at once. The Timeline now asks for it a page at a time, as Events, and a date
names its people by what its row shows. SQLite and PostgreSQL."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from app.application import clock
from tests.app_http import app_request_raw
from tests.family_support import member, name, vital

pytestmark = pytest.mark.asyncio

# What one date may weigh: its row names a person, the payload need not carry their page.
BYTES_PER_DATE = 600


@pytest.fixture(autouse=True)
def instant(monkeypatch) -> list[datetime]:
    """The frozen clock; replace its one item to move time."""

    frozen = [datetime(2026, 12, 27, 12, 0, tzinfo=UTC)]
    monkeypatch.setattr(clock, "now", lambda: frozen[0])
    return frozen


async def twelve_birthdays(alice) -> None:
    """One a month, January to December, the living and the dead."""

    for month, text in enumerate(
        ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1
    ):
        await alice.person(
            name("Оксана", f"Гриценко{'-Мельник' * (month % 2)}", "Петрівна"),
            sex="female",
            birth=vital(f"{month} {text} {1900 + month * 7}"),
            death=vital(f"3 {text} {1990 + month}") if month % 3 == 0 else None,
        )


async def test_a_year_comes_a_page_at_a_time_in_the_same_order(api_database) -> None:
    alice = await member(api_database, "alice")
    await twelve_birthdays(alice)
    whole = await alice.ok("GET", "/api/upcoming", days=366)
    assert whole["total"] == len(whole["items"]) == 16  # 12 births and 4 deaths
    assert not whole["has_more"] and whole["next_cursor"] is None

    walked, cursor = [], None
    while True:
        page = await alice.ok("GET", "/api/upcoming", days=366, limit=5, cursor=cursor)
        assert len(page["items"]) <= 5 and page["total"] == 16
        walked += page["items"]
        if not page["has_more"]:
            break
        cursor = page["next_cursor"]
    assert walked == whole["items"]

    deaths = await alice.ok("GET", "/api/upcoming", days=366, types="death", limit=3)
    assert deaths["total"] == 4 and len(deaths["items"]) == 3 and deaths["has_more"]
    assert {item["kind"] for item in deaths["items"]} == {"death"}
    # A cursor of one list is refused by another.
    status, _body, _cookies = await alice.call(
        "GET", "/api/upcoming", days=30, limit=3, cursor=deaths["next_cursor"]
    )
    assert status == 400


async def test_a_date_names_its_people_without_their_whole_page(api_database) -> None:
    alice = await member(api_database, "alice")
    await twelve_birthdays(alice)
    status, _headers, raw = await app_request_raw(
        "GET", "/api/upcoming?days=366", headers={"authorization": f"Bearer {alice.token}"}
    )
    assert status == 200
    body = json.loads(raw)
    assert len(raw) / len(body["items"]) < BYTES_PER_DATE, len(raw) / len(body["items"])
    # What the row shows: «Оксана Гриценко would be 126», a link to her page.
    first = body["items"][0]["people"][0]
    assert first["given"] == "Оксана" and first["birth_surname"].startswith("Гриценко")
    assert first["id"] and first["living"] is False


async def test_a_page_after_midnight_is_refused_not_skipped(api_database, instant) -> None:
    # The order counts days from today; past midnight every date is a day
    # closer, so yesterday's cursor would skip some. It is refused; the list starts again.
    alice = await member(api_database, "alice")
    await twelve_birthdays(alice)
    instant[0] = datetime(2026, 12, 27, 23, 59, tzinfo=UTC)
    first = await alice.ok("GET", "/api/upcoming", days=366, limit=5)
    instant[0] = datetime(2026, 12, 28, 0, 1, tzinfo=UTC)
    status, body, _cookies = await alice.call(
        "GET", "/api/upcoming", days=366, limit=5, cursor=first["next_cursor"]
    )
    assert status == 400
    # The Timeline restarts its list on this code.
    assert body["detail"]["code"] == "cursor_query_mismatch"
    again = await alice.ok("GET", "/api/upcoming", days=366, limit=5)
    assert again["today"] == "2026-12-28" and again["total"] == 16


async def test_shared_birth_can_span_pages(api_database) -> None:
    alice = await member(api_database, "alice")
    twins = [await alice.person(name(given)) for given in ("First", "Second")]
    await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "birth",
            "date": {"text": "28 DEC 2000"},
            "participants": [{"person_id": p["id"], "role": "principal"} for p in twins],
        },
    )
    page = await alice.ok("GET", "/api/upcoming", days=7, limit=1)
    assert page["total"] == 2 and page["has_more"]
    last = await alice.ok("GET", "/api/upcoming", days=7, limit=1, cursor=page["next_cursor"])
    assert not last["has_more"]
    assert {p["items"][0]["people"][0]["id"] for p in (page, last)} == {t["id"] for t in twins}
