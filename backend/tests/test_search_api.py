"""``GET /api/search``: the shell's "/" dialog over people, places and sources.

Each group reads the workspace's own list query, so it finds what the list
finds (any script) and nothing of another workspace; the closest titles come
first, at most ``limit`` per group, with the list's total and a link to it.

The search has a time budget: once it is spent, the groups not asked yet
answer ``timeout`` with no hits. Here that clock is the test's own and stands
still unless a test moves it, so a slow CI runner cannot turn a group into an
empty ``timeout`` (the release gate's flaky ``places[postgresql]``, #297).
"""

from __future__ import annotations

import inator_backend_kit.search as kit_search
import pytest

from app.application import search as providers
from tests.family_support import Member, member, name


class _Clock:
    """The search budget's clock: still until a test moves it."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture(autouse=True)
def budget_clock(monkeypatch) -> _Clock:
    clock = _Clock()
    real = kit_search.run_search

    async def run_search(*args, **kwargs):
        return await real(*args, **{**kwargs, "clock": clock})

    monkeypatch.setattr(kit_search, "run_search", run_search)
    return clock


async def _search(m: Member, q: str, **query) -> dict:
    return await m.ok("GET", "/api/search", q=q, **query)


def _group(answer: dict, key: str) -> dict:
    return next(group for group in answer["groups"] if group["key"] == key)


async def _place(m: Member, text: str) -> str:
    return (await m.ok("POST", "/api/places", {"names": [{"name": text}]}))["id"]


async def _source(m: Member, title: str) -> str:
    return (await m.ok("POST", "/api/sources", {"title": title}))["id"]


@pytest.mark.asyncio
async def test_each_group_finds_its_own_workspace_rows_only(api_database) -> None:
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    mine = {
        "people": (await alice.person(name("Ostap", "Kovalenko")))["id"],
        "places": await _place(alice, "Kovalenkivka"),
        "sources": await _source(alice, "Kovalenko letters"),
    }
    theirs = {
        (await bob.person(name("Ostap", "Kovalenko")))["id"],
        await _place(bob, "Kovalenkivka"),
        await _source(bob, "Kovalenko letters"),
    }

    answer = await _search(alice, "Kovalenk")

    assert [group["key"] for group in answer["groups"]] == ["people", "places", "sources"]
    for key, own_id in mine.items():
        group = _group(answer, key)
        assert group["error"] is None, key
        assert [hit["id"] for hit in group["hits"]] == [own_id], key
        assert group["total"] == 1, key
        assert group["hits"][0]["url"] == f"/{key}/{own_id}"
    assert not theirs & {hit["id"] for group in answer["groups"] for hit in group["hits"]}


@pytest.mark.asyncio
async def test_closest_titles_come_first_up_to_the_limit(api_database) -> None:
    alice = await member(api_database, "alice")
    # The list's own order is by surname: Ivanenko, Petrovska, (none).
    anywhere = (await alice.person(name("Ivanka", "Petrovska")))["id"]
    starts = (await alice.person(name("Petro", "Ivanenko")))["id"]
    whole = (await alice.person(name("Petro")))["id"]

    people = _group(await _search(alice, "petro"), "people")

    assert [hit["id"] for hit in people["hits"]] == [whole, starts, anywhere]
    assert [hit["score"] for hit in people["hits"]] == [1.0, 0.8, 0.6]

    limited = _group(await _search(alice, "petro", limit=2), "people")

    assert [hit["id"] for hit in limited["hits"]] == [whole, starts]
    assert limited["total"] == 3
    assert limited["more_url"] == "/people?q=petro"


@pytest.mark.asyncio
async def test_a_name_in_another_script_is_found_after_title_matches(api_database) -> None:
    alice = await member(api_database, "alice")
    cyrillic = (await alice.person(name("Остап", "Коваленко")))["id"]
    latin = (await alice.person(name("Ostap", "Kovalenko")))["id"]

    people = _group(await _search(alice, "Kovalenko"), "people")

    assert [hit["id"] for hit in people["hits"]] == [latin, cyrillic]
    assert people["hits"][1]["score"] < people["hits"][0]["score"]


@pytest.mark.asyncio
async def test_groups_past_a_spent_budget_answer_timeout_not_an_empty_list(
    api_database, budget_clock, monkeypatch
) -> None:
    """People run past the budget: they still answer, the places and sources
    after them say ``timeout`` (not "nothing found"), and they answer again
    on the next search."""

    alice = await member(api_database, "alice")
    person = (await alice.person(name("Ostap", "Kovalenko")))["id"]
    await _place(alice, "Kovalenkivka")
    await _source(alice, "Kovalenko letters")
    people_search = providers.PeopleProvider.search

    async def slow_people(self, *args, **kwargs):
        result = await people_search(self, *args, **kwargs)
        budget_clock.now += 2.5
        return result

    monkeypatch.setattr(providers.PeopleProvider, "search", slow_people)

    answer = await _search(alice, "Kovalenk")

    people = _group(answer, "people")
    assert people["error"] is None
    assert [hit["id"] for hit in people["hits"]] == [person]
    for key in ("places", "sources"):
        group = _group(answer, key)
        assert (group["error"], group["hits"], group["total"]) == ("timeout", [], None), key

    monkeypatch.setattr(providers.PeopleProvider, "search", people_search)
    again = await _search(alice, "Kovalenk")

    assert [_group(again, key)["total"] for key in ("people", "places", "sources")] == [1, 1, 1]


@pytest.mark.asyncio
async def test_a_blank_query_answers_empty_groups(api_database) -> None:
    alice = await member(api_database, "alice")
    await alice.person(name("Ostap", "Kovalenko"))

    answer = await _search(alice, "   ")

    assert answer["query"] == ""
    assert [group["key"] for group in answer["groups"]] == ["people", "places", "sources"]
    assert all(group["hits"] == [] for group in answer["groups"])
    status, _body, _cookies = await alice.call("GET", "/api/search", q="")
    assert status == 422


@pytest.mark.asyncio
async def test_search_needs_a_signed_in_member(api_database) -> None:
    alice = await member(api_database, "alice")
    status, _body, _cookies = await Member(token="not-a-token", host=alice.host).call(
        "GET", "/api/search", q="Kovalenko"
    )

    assert status == 401


@pytest.mark.asyncio
async def test_a_whole_name_past_the_lists_first_page_comes_first(api_database) -> None:
    """The list sorts by surname and puts a person without one last: the search
    still ranks every match, so the lone "Ivan" beats 45 surnamed namesakes."""

    alice = await member(api_database, "alice")
    for index in range(45):
        await alice.person(name("Ivan", f"Surname{index:02d}"))
    whole = (await alice.person(name("Ivan")))["id"]

    people = _group(await _search(alice, "Ivan", limit=3), "people")

    assert people["hits"][0]["id"] == whole
    assert people["hits"][0]["score"] == 1.0
    assert len(people["hits"]) == 3
    assert people["total"] == 46


@pytest.mark.asyncio
async def test_a_place_and_a_source_past_the_first_rows_come_first(api_database) -> None:
    alice = await member(api_database, "alice")
    for index in range(45):
        await _place(alice, f"Aaa Lviv {index:02d}")
        await _source(alice, f"Aaa Lviv letters {index:02d}")
    place = await _place(alice, "Lviv")
    source = await _source(alice, "Lviv")

    answer = await _search(alice, "Lviv", limit=2)

    assert _group(answer, "places")["hits"][0]["id"] == place
    assert _group(answer, "sources")["hits"][0]["id"] == source
    assert _group(answer, "places")["total"] == 46


@pytest.mark.asyncio
async def test_a_persons_whole_other_name_beats_partial_titles(api_database) -> None:
    """Other names rank too: a person also known as "Petro" comes before more
    partial title matches than ``limit``."""

    alice = await member(api_database, "alice")
    for index in range(3):
        await alice.person(name("Petrovych", f"Aaa{index}"))
    person = (await alice.person(name("Zenon", "Zzz"), name("Petro", type="also_known_as")))["id"]

    people = _group(await _search(alice, "Petro", limit=1), "people")

    assert [(hit["id"], hit["score"]) for hit in people["hits"]] == [(person, 1.0)]


@pytest.mark.asyncio
async def test_a_places_whole_other_name_beats_partial_titles(api_database) -> None:
    """A place once called "Lviv" comes before more partial title matches than
    ``limit``."""

    alice = await member(api_database, "alice")
    for index in range(3):
        await _place(alice, f"Aaa Lviv {index}")
    place = (await alice.ok("POST", "/api/places", {"names": [{"name": "Zzz"}, {"name": "Lviv"}]}))[
        "id"
    ]

    places = _group(await _search(alice, "Lviv", limit=1), "places")

    assert [(hit["id"], hit["score"]) for hit in places["hits"]] == [(place, 1.0)]
