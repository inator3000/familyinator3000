"""``POST /api/dates/preview``: the event-date parser without saving anything."""

from __future__ import annotations

import pytest

from tests.app_http import app_request
from tests.family_support import member, name

pytestmark = pytest.mark.asyncio


@pytest.mark.parametrize(
    ("text", "display", "gedcom", "qualifier", "calendar"),
    [
        ("ABT 14 May 1921", "abt. 14 May 1921", "ABT 14 MAY 1921", "about", "gregorian"),
        ("BEF 1921", "bef. 1921", "BEF 1921", "before", "gregorian"),
        ("BET 1880 AND 1885", "bet. 1880 and 1885", "BET 1880 AND 1885", "between", "gregorian"),
        ("FROM 1941 TO 1945", "1941–1945", "FROM 1941 TO 1945", "from_to", "gregorian"),
        (
            "ABT @#DJULIAN@ 21 Feb 1894",
            "abt. 21 Feb 1894 O.S.",
            "ABT @#DJULIAN@ 21 FEB 1894",
            "about",
            "julian",
        ),
    ],
)
async def test_preview_reads_what_an_event_date_reads(
    api_database, text, display, gedcom, qualifier, calendar
):
    alice = await member(api_database, "alice")
    preview = await alice.ok("POST", "/api/dates/preview", {"text": text})
    assert (preview["display"], preview["gedcom"]) == (display, gedcom)
    assert (preview["qualifier"], preview["calendar"]) == (qualifier, calendar)
    saved = await alice.person(name("Dated"), birth={"date": {"text": text}})
    assert saved["birth"]["date"] == preview


async def test_preview_refuses_a_day_that_does_not_exist_like_an_event_does(api_database):
    alice = await member(api_database, "alice")
    status, body, _cookies = await alice.call("POST", "/api/dates/preview", {"text": "30 Feb 1921"})
    assert status == 422
    (error,) = body["detail"]
    assert error["msg"] == "Value error, start.day: Feb 1921 has no day 30"
    person = await alice.person(name("Dated"))
    status, event_body, _cookies = await alice.call(
        "POST",
        "/api/events",
        {
            "type": "birth",
            "date": {"text": "30 Feb 1921"},
            "participants": [{"person_id": person["id"]}],
        },
    )
    assert status == 422
    (event_error,) = event_body["detail"]
    assert event_error["msg"] == error["msg"]
    assert event_error["type"] == error["type"]
    assert event_error["loc"] == ["body", "date"]
    assert error["loc"] == ["body"]


async def test_preview_needs_a_signed_in_member(api_database):
    status, _body, _cookies = await app_request(
        "POST", "/api/dates/preview", payload={"text": "1921"}
    )
    assert status == 401


@pytest.mark.parametrize("text", ["07.07.2012", "7 липня 2012 р."])
async def test_preview_and_a_saved_date_read_typed_forms(api_database, text):
    alice = await member(api_database, "alice")
    preview = await alice.ok("POST", "/api/dates/preview", {"text": text})
    assert (preview["display"], preview["gedcom"]) == ("7 Jul 2012", "7 JUL 2012")
    saved = await alice.person(name("Dated"), birth={"date": {"text": text}})
    assert saved["birth"]["date"] == preview


async def test_preview_refuses_a_slashed_date_with_a_hint(api_database):
    alice = await member(api_database, "alice")
    status, body, _cookies = await alice.call("POST", "/api/dates/preview", {"text": "03/04/1960"})
    assert status == 422
    (error,) = body["detail"]
    assert error["msg"] == (
        "Value error, text: 03/04/1960 can mean 3 Apr or 4 Mar 1960: "
        "write the month as a word, 3 Apr 1960"
    )


@pytest.mark.parametrize("text", ["March 12, 1960", "c. 1930", "близько 1930", "до 1930"])
async def test_preview_and_a_saved_date_read_the_common_notations(api_database, text):
    alice = await member(api_database, "alice")
    preview = await alice.ok("POST", "/api/dates/preview", {"text": text})
    saved = await alice.person(name("Dated"), birth={"date": {"text": text}})
    assert saved["birth"]["date"] == preview
