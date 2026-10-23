"""«Undo this import» after a person merge: it removes that import's own names, events,
citations and families wherever the merge moved them, keeps a merge survivor someone
else's record was merged into, and its confirmation counts what it removes. Then two
merges at once (PostgreSQL): the archive lock makes the second see the first."""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import make_url

from tests.databases import database_bundle
from tests.family_support import Member, member, name, vital
from tests.gedcom_support import imported, lines, run_worker

pytestmark = pytest.mark.asyncio

FILE = lines(
    "0 @I1@ INDI",
    "1 NAME Ivan /Kovalenko/",
    "1 SEX M",
    "1 BIRT",
    "2 DATE 1891",
    "2 PLAC Poltava",
    "1 RESI",
    "2 DATE 1897",
    "2 PLAC Poltava",
    "0 @I2@ INDI",
    "1 NAME Mariia /Bondar/",
    "1 SEX F",
    "0 @I3@ INDI",
    "1 NAME Ivan /Kovalenko/",
    "1 SEX M",
    "1 BIRT",
    "2 DATE 1892",
    "0 @F1@ FAM",
    "1 HUSB @I1@",
    "1 WIFE @I2@",
).encode()


async def _imported_people(owner: Member, given: str) -> list[dict]:
    page = await owner.ok("GET", "/api/people", q=given)
    return [item for item in page["items"] if item["given"] == given]


async def _undo(owner: Member, api_database, stores, job_id: str) -> dict:
    counts = await owner.ok("GET", f"/api/imports/{job_id}/undo")
    await owner.ok("POST", f"/api/imports/{job_id}/undo")
    await run_worker(api_database, stores[1], stores[0])
    assert (await owner.ok("GET", f"/api/imports/{job_id}"))["status"] == "undone"
    return counts


def _kinds(page: dict) -> list[str]:
    return sorted(event["type"] for event in page["events"])


async def test_undo_removes_what_the_import_brought_to_a_person_it_was_merged_into(
    owner, api_database, stores
) -> None:
    ivan = await owner.person(name("Іван", "Коваленко"), sex="male", birth=vital("1890"))
    await owner.ok(
        "POST",
        "/api/events",
        {
            "type": "occupation",
            "date": {"text": "1910"},
            "participants": [{"person_id": ivan["id"]}],
        },
    )
    job = await imported(owner, api_database, stores, FILE)
    first, _second = sorted(await _imported_people(owner, "Ivan"), key=lambda p: p["lifespan"])
    merged = await owner.ok("POST", f"/api/people/{first['id']}/merge", {"into": ivan["id"]})
    assert "birth" in merged["person"]["conflicts"]
    assert len(merged["person"]["relatives"]["families"]) == 1

    counts = await _undo(owner, api_database, stores, job["id"])
    # Mariia and the second Ivan; the merged Ivan's birth and residence, the other's birth.
    assert (counts["person"], counts["family"], counts["event"]) == (2, 1, 3)
    assert (counts["merged"], counts["name"]) == (0, 1)

    after = await owner.ok("GET", f"/api/people/{ivan['id']}")
    assert [n["display"] for n in after["names"]] == ["Іван Коваленко"]
    assert _kinds(after) == ["birth", "occupation"]
    assert after["birth"]["date"]["display"] == "1890"
    assert after["conflicts"] == []
    assert after["relatives"]["families"] == []


async def test_undo_keeps_an_imported_person_someone_was_merged_into(
    owner, api_database, stores
) -> None:
    job = await imported(owner, api_database, stores, FILE)
    first, _second = sorted(await _imported_people(owner, "Ivan"), key=lambda p: p["lifespan"])
    ivan = await owner.person(name("Іван", "Коваленко"), sex="male", birth=vital("1890"))
    await owner.ok(
        "POST",
        "/api/events",
        {
            "type": "occupation",
            "date": {"text": "1910"},
            "participants": [{"person_id": ivan["id"]}],
        },
    )
    await owner.ok("POST", f"/api/people/{ivan['id']}/merge", {"into": first["id"]})

    counts = await _undo(owner, api_database, stores, job["id"])
    assert (counts["person"], counts["merged"], counts["name"]) == (2, 1, 1)

    # The survivor stays with what the member gave it; its old id and the merged one
    # both open it.
    for old in (first["id"], ivan["id"]):
        after = await owner.ok("GET", f"/api/people/{old}")
        assert after["id"] == first["id"]
        assert [n["display"] for n in after["names"]] == ["Іван Коваленко"]
        assert after["names"][0]["position"] == 0
        assert _kinds(after) == ["birth", "occupation"]
        assert after["birth"]["date"]["display"] == "1890"
    assert await _imported_people(owner, "Mariia") == []


async def test_undo_removes_two_people_of_the_same_import_merged_together(
    owner, api_database, stores
) -> None:
    job = await imported(owner, api_database, stores, FILE)
    first, second = sorted(await _imported_people(owner, "Ivan"), key=lambda p: p["lifespan"])
    await owner.ok("POST", f"/api/people/{second['id']}/merge", {"into": first["id"]})
    counts = await _undo(owner, api_database, stores, job["id"])
    assert (counts["person"], counts["merged"]) == (2, 0)
    for gone in (first, second):
        status, code, _ = await owner.refused("GET", f"/api/people/{gone['id']}")
        assert (status, code) == (404, "person.not_found")


async def test_two_merges_at_once_see_each_other(postgres_database: str) -> None:
    url = make_url(postgres_database).set(drivername="postgresql+asyncpg")
    async with database_bundle(url.render_as_string(hide_password=False)) as database:
        alice = await member(database, "alice")
        for round_number in range(4):
            one = await alice.person(name("Остап", f"Гончар {round_number}"))
            two = await alice.person(name("Ostap", f"Honchar {round_number}"))
            answers = await asyncio.gather(
                alice.call("POST", f"/api/people/{one['id']}/merge", {"into": two["id"]}),
                alice.call("POST", f"/api/people/{two['id']}/merge", {"into": one["id"]}),
            )
            # One merge happened; the other found its person gone, never a 500.
            assert sorted(status for status, _body, _c in answers) == [200, 404]
            (survivor,) = [body for status, body, _c in answers if status == 200]
            names = [n["display"] for n in survivor["person"]["names"]]
            assert len(names) == 2, names


async def _member_ivan(owner: Member, given: str = "Іван") -> dict:
    ivan = await owner.person(name(given, "Коваленко"), sex="male", birth=vital("1890"))
    await owner.ok(
        "POST",
        "/api/events",
        {
            "type": "occupation",
            "date": {"text": "1910"},
            "participants": [{"person_id": ivan["id"]}],
        },
    )
    return ivan


@pytest.mark.parametrize("chain", ["into the survivor", "the survivor into another"])
async def test_a_chain_of_merges_keeps_the_members_records_through_an_undo(
    owner, api_database, stores, chain
) -> None:
    """Rei r1: a second merge must not write the member's records down as the import's."""

    ivan = await _member_ivan(owner)
    job = await imported(owner, api_database, stores, FILE)
    first, _second = sorted(await _imported_people(owner, "Ivan"), key=lambda p: p["lifespan"])
    await owner.ok("POST", f"/api/people/{ivan['id']}/merge", {"into": first["id"]})
    third = await owner.person(name("Тарас", "Коваленко"), sex="male")
    if chain == "into the survivor":
        await owner.ok("POST", f"/api/people/{third['id']}/merge", {"into": first["id"]})
        survivor = first["id"]
    else:
        await owner.ok("POST", f"/api/people/{first['id']}/merge", {"into": third["id"]})
        survivor = third["id"]

    counts = await _undo(owner, api_database, stores, job["id"])
    # The file's Ivan name; its birth 1891, residence and the second Ivan's birth.
    assert (counts["name"], counts["event"]) == (1, 3)
    after = await owner.ok("GET", f"/api/people/{survivor}")
    assert sorted(n["display"] for n in after["names"]) == ["Іван Коваленко", "Тарас Коваленко"]
    assert _kinds(after) == ["birth", "occupation"]
    assert after["birth"]["date"]["display"] == "1890"


PETRO = lines(
    "0 @I1@ INDI",
    "1 NAME Petro /Shevchenko/",
    "1 SEX M",
    "1 BIRT",
    "2 DATE 1850",
    "2 PLAC Kyiv",
).encode()


@pytest.mark.parametrize("into", ["old", "new"])
@pytest.mark.parametrize("first", ["old", "new"])
async def test_the_same_file_imported_twice_and_merged_survives_undoing_either(
    owner, api_database, stores, into, first
) -> None:
    """Rei r1, r2: one fact brought by two imports stays until both are undone, whichever
    way the two were merged and whichever import goes first; then nothing is left."""

    jobs = {"old": await imported(owner, api_database, stores, PETRO, "petro.ged")}
    (older,) = await _imported_people(owner, "Petro")
    jobs["new"] = await imported(owner, api_database, stores, PETRO, "petro-again.ged")
    (newer,) = [p for p in await _imported_people(owner, "Petro") if p["id"] != older["id"]]
    people = {"old": older, "new": newer}
    source = people["new" if into == "old" else "old"]
    merged = await owner.ok(
        "POST", f"/api/people/{source['id']}/merge", {"into": people[into]["id"]}
    )
    assert (merged["moves"]["names_same"], merged["moves"]["events_same"]) == (1, 1)

    counts = await _undo(owner, api_database, stores, jobs[first]["id"])
    assert (counts["name"], counts["event"]) == (0, 0)
    after = await owner.ok("GET", f"/api/people/{people[into]['id']}")
    assert [n["display"] for n in after["names"]] == ["Petro Shevchenko"]
    assert after["birth"]["date"]["display"] == "1850"

    # The other import undone too: nothing of the file is left.
    second = "new" if first == "old" else "old"
    counts = await _undo(owner, api_database, stores, jobs[second]["id"])
    assert (counts["person"], counts["merged"]) == (1, 0)
    assert await _imported_people(owner, "Petro") == []
    status, code, _ = await owner.refused("GET", f"/api/people/{people[into]['id']}")
    assert (status, code) == (404, "person.not_found")


CITED = lines(
    "0 @S1@ SOUR",
    "1 TITL Metric book",
    "0 @I1@ INDI",
    "1 NAME Ivan /Kovalenko/",
    "1 SEX M",
    "1 SOUR @S1@",
    "2 PAGE 5",
).encode()


async def test_the_members_citation_outlives_the_imported_twin_it_was_merged_onto(
    owner, api_database, stores
) -> None:
    """Rei r1: of two identical citations the member's is the one kept."""

    job = await imported(owner, api_database, stores, CITED, "cited.ged")
    (ivan,) = await _imported_people(owner, "Ivan")
    (source,) = (await owner.ok("GET", "/api/sources"))["items"]
    mine = await owner.person(name("Іван", "Коваленко"), sex="male")
    await owner.ok(
        "POST", "/api/citations", {"source_id": source["id"], "person_id": mine["id"], "page": "5"}
    )
    merged = await owner.ok("POST", f"/api/people/{mine['id']}/merge", {"into": ivan["id"]})
    assert len(merged["person"]["citations"]) == 1

    counts = await _undo(owner, api_database, stores, job["id"])
    assert (counts["person"], counts["merged"]) == (0, 1)
    after = await owner.ok("GET", f"/api/people/{ivan['id']}")
    assert [n["display"] for n in after["names"]] == ["Іван Коваленко"]
    assert [c["source"]["id"] for c in after["citations"]] == [source["id"]]
    assert [s["id"] for s in (await owner.ok("GET", "/api/sources"))["items"]] == [source["id"]]
