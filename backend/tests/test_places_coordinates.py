"""Places with and without their own coordinates: the Places list filters by them, and the
Map's «N places have no coordinates» counts exactly the places that filter lists.
SQLite and PostgreSQL."""

from __future__ import annotations

import pytest

from tests.family_support import Member

pytestmark = pytest.mark.asyncio


async def place(alice: Member, text: str, type="settlement", at=None) -> dict:
    coordinates = {"latitude": at[0], "longitude": at[1]} if at else {}
    return await alice.ok(
        "POST", "/api/places", {"type": type, "names": [{"name": text}], **coordinates}
    )


async def names(alice: Member, **query) -> list[str]:
    page = await alice.ok("GET", "/api/places", **query)
    return [item["name"] for item in page["items"]]


async def test_the_list_filters_by_coordinates_and_the_map_counts_the_same(owner, api_database):
    await place(owner, "Verbivka", at=(49.61, 34.21))
    await place(owner, "Kyiv", at=(50.45, 30.52))
    await place(owner, "Verbivka cemetery", "cemetery")
    await place(owner, "Lviv")
    await place(owner, "Poltava oblast", "region")

    assert await names(owner, coordinates="without") == [
        "Lviv",
        "Poltava oblast",
        "Verbivka cemetery",
    ]
    assert await names(owner, coordinates="with") == ["Kyiv", "Verbivka"]
    assert await names(owner, coordinates="without", type="settlement") == ["Lviv"]
    assert await names(owner, coordinates="without", q="verbivka") == ["Verbivka cemetery"]
    assert len(await names(owner)) == 5

    without = await owner.ok("GET", "/api/places", coordinates="without")
    the_map = await owner.ok("GET", "/api/map/places")
    assert the_map["without_coordinates"] == without["total"] == 3


async def test_a_page_of_one_filter_does_not_continue_another(owner, api_database):
    for index in range(3):
        await place(owner, f"Village {index}")
    first = await owner.ok("GET", "/api/places", coordinates="without", limit=1)
    assert first["next_cursor"]
    status, _code, _params = await owner.refused(
        "GET", "/api/places", coordinates="with", limit=1, cursor=first["next_cursor"]
    )
    assert status == 400


async def test_an_unknown_coordinates_value_is_refused(owner, api_database):
    status, _code, _params = await owner.refused("GET", "/api/places", coordinates="maybe")
    assert status == 422
