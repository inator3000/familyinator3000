"""An archive whose names all share one duplicate key (audit 2 C-P2-2): numbered
placeholders, Fictional00001 … Fictional04373, are one key once the digits go, and the
importer takes 4 373 of them in seconds. On it the Dashboard used to pair everyone with
everyone on the request path (45 s, gigabytes, the whole server stalled). Now the server
answers others meanwhile, the Dashboard comes within a budget, and a person lists at most
``LIMIT`` possible duplicates. A Research group turned off is not worked out at all.
SQLite and PostgreSQL."""

from __future__ import annotations

import time
import tracemalloc
from uuid import UUID

import anyio
import pytest

from app.domain.duplicates import LIMIT, Candidate, find, pair
from tests.app_http import app_request
from tests.family_support import member, name, vital
from tests.gedcom_support import imported, lines, upload

# Generous for a slow runner: the Dashboard of this archive takes about a second locally,
# and took 45-55 s before.
DASHBOARD_BUDGET = 20.0
# The longest a public request may wait while the Dashboard works.
VERSION_BUDGET = 2.0
# Traced while the dense file is read and measured; listing every pair took about 1 000 MiB.
PREVIEW_PEAK_BUDGET = 300 * 1024 * 1024


def dense_archive() -> bytes:
    """Lane C's fictional archive: seven generations, three children per couple, everyone
    born the same year as their generation, every name one key."""

    people: list[tuple[int, int, str]] = []
    families: list[tuple[int, int, list[int]]] = []

    def add(level: int) -> int:
        people.append((len(people) + 1, level, "M"))
        return len(people)

    def grow(person: int, level: int) -> None:
        if level == 7:
            return
        people.append((len(people) + 1, level, "F"))
        spouse = len(people)
        kids = [add(level + 1) for _ in range(3)]
        families.append((person, spouse, kids))
        for kid in kids:
            grow(kid, level + 1)

    grow(add(0), 0)
    parents = {kid: n for n, (_, _, kids) in enumerate(families, 1) for kid in kids}
    spouses = {p: n for n, (a, b, _) in enumerate(families, 1) for p in (a, b)}
    rows = ["0 HEAD", "1 GEDC", "2 VERS 5.5.1", "1 CHAR UTF-8"]
    for person, level, sex in people:
        rows += [
            f"0 @I{person}@ INDI",
            f"1 NAME Fictional{person:05} /Generational/",
            f"1 SEX {sex}",
            "1 BIRT",
            f"2 DATE 28 OCT {1840 + level * 25}",
        ]
        if person in parents:
            rows.append(f"1 FAMC @F{parents[person]}@")
        if person in spouses:
            rows.append(f"1 FAMS @F{spouses[person]}@")
    for n, (husband, wife, kids) in enumerate(families, 1):
        rows += [f"0 @F{n}@ FAM", f"1 HUSB @I{husband}@", f"1 WIFE @I{wife}@"]
        rows += [f"1 CHIL @I{kid}@" for kid in kids]
    rows.append("0 TRLR")
    return ("\n".join(rows) + "\n").encode()


def test_the_nearest_births_come_first_and_a_dismissal_makes_room() -> None:
    def ivan(n: int, year: int) -> Candidate:
        keys = frozenset({("ivan", "kovalenko")})
        return Candidate(id=UUID(int=n), keys=keys, birth_year=year, parents=frozenset())

    me, older, same, younger = ivan(1, 1900), ivan(2, 1898), ivan(3, 1900), ivan(4, 1901)
    everyone = [me, older, same, younger]
    assert find([me.id], everyone, limit=2) == {me.id: [(same.id, "years"), (younger.id, "years")]}
    dismissed = {pair(me.id, same.id)}
    assert find([me.id], everyone, dismissed, limit=2) == {
        me.id: [(younger.id, "years"), (older.id, "years")]
    }


@pytest.mark.asyncio
async def test_the_import_preview_of_a_namesake_file_counts_everyone_without_listing_pairs(
    owner, api_database, stores
) -> None:
    data = dense_archive()
    done = await imported(owner, api_database, stores, data, "dense.ged")
    assert done["status"] == "done", done

    tracemalloc.start()
    try:
        status, job = await upload(owner, data, "dense-again.ged")
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert status == 201, job
    found = job["preview"]["duplicates"]
    assert found["count"] == 4373
    assert all(example.endswith("— already in the archive") for example in found["examples"])
    assert peak < PREVIEW_PEAK_BUDGET, peak


@pytest.mark.asyncio
async def test_the_import_preview_counts_people_twice_in_a_file_beyond_any_limit(
    owner, api_database, stores
) -> None:
    # More namesakes than one person lists: each after the first has an earlier one.
    rows = []
    for number in range(1, LIMIT + 6):
        rows += [f"0 @I{number}@ INDI", "1 NAME Ivan /Bilyk/", "1 BIRT", "2 DATE 1900"]
    data = lines(*rows, "0 @I99@ INDI", "1 NAME Taras /Bilyk/").encode()

    status, job = await upload(owner, data, "namesakes.ged")

    assert status == 201, job
    found = job["preview"]["duplicates"]
    assert found["count"] == LIMIT + 4
    assert all(example.endswith("— twice in the file") for example in found["examples"])

    done = await imported(
        owner,
        api_database,
        stores,
        lines("0 @I1@ INDI", "1 NAME Іван /Білик/", "1 BIRT", "2 DATE 1901").encode(),
    )
    assert done["status"] == "done", done
    status, job = await upload(owner, data, "namesakes-again.ged")
    assert status == 201, job
    found = job["preview"]["duplicates"]
    assert found["count"] == LIMIT + 5
    assert all(example.endswith("— already in the archive") for example in found["examples"])


@pytest.mark.asyncio
async def test_the_import_preview_does_not_count_a_couple_s_namesake_children(owner) -> None:
    # Same couple, same name, births more than the rule's years apart: siblings, not one
    # person entered twice, here as in Research.
    data = lines(
        "0 @I1@ INDI",
        "1 NAME Ivan /Bilyk/",
        "1 BIRT",
        "2 DATE 1900",
        "1 FAMC @F1@",
        "0 @I2@ INDI",
        "1 NAME Ivan /Bilyk/",
        "1 BIRT",
        "2 DATE 1905",
        "1 FAMC @F1@",
        "0 @I3@ INDI",
        "1 NAME Petro /Bilyk/",
        "1 FAMS @F1@",
        "0 @I4@ INDI",
        "1 NAME Olena /Bilyk/",
        "1 FAMS @F1@",
        "0 @F1@ FAM",
        "1 HUSB @I3@",
        "1 WIFE @I4@",
        "1 CHIL @I1@",
        "1 CHIL @I2@",
    ).encode()

    status, job = await upload(owner, data, "siblings.ged")

    assert status == 201, job
    assert job["preview"]["duplicates"]["count"] == 0


@pytest.mark.asyncio
async def test_a_namesake_archive_neither_stalls_the_server_nor_lists_everyone(
    owner, api_database, stores
) -> None:
    job = await imported(owner, api_database, stores, dense_archive(), "dense.ged")
    assert job["status"] == "done", job
    waits: list[float] = []
    took: list[float] = []

    async def dashboard() -> None:
        started = time.monotonic()
        board = await owner.ok("GET", "/api/dashboard")
        took.append(time.monotonic() - started)
        assert board["totals"]["people"] == 4373
        assert board["research"]["possible_duplicates"] == 4373
        group.cancel_scope.cancel()

    async def version() -> None:
        while True:
            # From when it is due: a stalled server delays the sleep's wake-up too.
            due = time.monotonic() + 0.1
            await anyio.sleep(0.1)
            status, _body, _cookies = await app_request("GET", "/api/version")
            assert status == 200
            waits.append(time.monotonic() - due)

    async with anyio.create_task_group() as group:
        group.start_soon(dashboard)
        group.start_soon(version)
    assert took and took[0] < DASHBOARD_BUDGET, took
    assert waits and max(waits) < VERSION_BUDGET, (len(waits), max(waits, default=None))

    # The youngest generation: 2 187 namesakes born the same year; the page lists LIMIT.
    youngest = (await owner.ok("GET", "/api/people", q="Fictional04373"))["items"][0]
    page = await owner.ok("GET", f"/api/people/{youngest['id']}")
    assert len(page["possible_duplicates"]) == LIMIT
    assert all(item["reason"] == "years" for item in page["possible_duplicates"])
    kinds = [item["kind"] for item in page["suggestions"]]
    assert kinds.count("duplicate") == LIMIT


@pytest.mark.asyncio
async def test_duplicates_turned_off_are_not_worked_out(api_database) -> None:
    alice = await member(api_database, "alice")
    ivan = await alice.person(name("Іван", "Коваленко"), birth=vital("1890"))
    await alice.person(name("Ivan", "Kovalenko"), birth=vital("1891"))

    async def listed() -> list[str]:
        page = await alice.ok("GET", f"/api/people/{ivan['id']}")
        return [item["display_name"] for item in page["possible_duplicates"]]

    assert await listed() == ["Ivan Kovalenko"]
    await alice.ok("PATCH", "/api/research-settings", {"group": "duplicates", "on": False})
    assert await listed() == []
    await alice.ok("PATCH", "/api/research-settings", {"group": "duplicates", "on": True})
    assert await listed() == ["Ivan Kovalenko"]
