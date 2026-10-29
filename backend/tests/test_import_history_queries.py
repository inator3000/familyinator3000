"""The import history asks whether each import was touched in one batch (audit 2 B-P3):
the number of statements does not grow with the number of imports, and each import's answer
is its own, as when it is asked alone."""

from __future__ import annotations

import pytest
from sqlalchemy import event

from tests.gedcom_support import imported, lines

pytestmark = pytest.mark.asyncio


def _file(number: int) -> bytes:
    return lines(
        "0 @I1@ INDI",
        f"1 NAME Василь{number} /Олійник/",
        "1 BIRT",
        "2 DATE 1900",
        "2 PLAC Козова",
        "0 @S1@ SOUR",
        f"1 TITL Сповідний розпис {number}",
    ).encode()


async def _statements(api_database, owner) -> tuple[int, dict]:
    count = [0]

    def counted(*_args) -> None:
        count[0] += 1

    engine = api_database.engine.sync_engine
    event.listen(engine, "before_cursor_execute", counted)
    try:
        page = await owner.ok("GET", "/api/imports")
    finally:
        event.remove(engine, "before_cursor_execute", counted)
    return count[0], page


async def test_the_history_asks_in_the_same_statements_for_one_import_or_many(
    owner, api_database, stores
) -> None:
    await imported(owner, api_database, stores, _file(1))
    one, page = await _statements(api_database, owner)
    assert len(page["items"]) == 1
    for number in range(2, 7):
        await imported(owner, api_database, stores, _file(number))
    many, page = await _statements(api_database, owner)
    assert len(page["items"]) == 6
    assert many == one


async def test_each_import_in_the_history_answers_for_itself(owner, api_database, stores) -> None:
    first = await imported(owner, api_database, stores, _file(1))
    second = await imported(owner, api_database, stores, _file(2))
    people = (await owner.ok("GET", "/api/people"))["items"]
    edited = next(person for person in people if person["given"] == "Василь1")
    await owner.ok("PATCH", f"/api/people/{edited['id']}", {"sex": "male"})

    items = {item["id"]: item for item in (await owner.ok("GET", "/api/imports"))["items"]}
    for job in (first, second):
        alone = await owner.ok("GET", f"/api/imports/{job['id']}/undo")
        assert items[job["id"]]["changed"] == alone["changed"]
    assert items[first["id"]]["changed"]["person"] == 1
    # The second file names the same place: the first import's place is used by it.
    assert items[first["id"]]["changed"]["place"] == 1
    assert not any(items[second["id"]]["changed"].values())
