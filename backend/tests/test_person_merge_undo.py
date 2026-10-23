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
