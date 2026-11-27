"""``GET /api/search``: the shell's "/" dialog over people, places and sources.

Each group reads the workspace's own list query, so it finds what the list
finds (any script) and nothing of another workspace; the closest titles come
first, at most ``limit`` per group, with the list's total and a link to it.
"""

from __future__ import annotations

import pytest

from tests.family_support import Member, member, name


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
