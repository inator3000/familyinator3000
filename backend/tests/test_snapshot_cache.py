"""People and Dashboard keep the whole archive's snapshot between requests (audit
B-P2-1); a kept one must never show an archive as it was: every committed write,
row by row or in bulk, from a request or the import worker, and the viewer's next
day make the next answer new. Fictional people; SQLite (FK on) and PostgreSQL.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.application import clock
from db.revisions import revision
from tests.family_support import Member, member, name, vital
from tests.gedcom_support import ftb_bytes, imported

pytestmark = pytest.mark.asyncio


async def listed(m: Member) -> dict[str, dict]:
    page = await m.ok("GET", "/api/people", limit=200)
    return {item["id"]: item for item in page["items"]}


async def test_the_people_list_is_right_after_each_kind_of_write(api_database, stores):
    alice = await member(api_database, "alice")
    petro = await alice.person(name("Петро", "Коваль"), sex="male", birth=vital("1950"))
    hanna = await alice.person(name("Ганна", "Коваль"), sex="female")
    before = await listed(alice)  # warm
    assert set(before) == {petro["id"], hanna["id"]}
    assert (await alice.ok("GET", "/api/dashboard"))["totals"]["people"] == 2

    # A row changed through the unit of work.
    await alice.ok("PATCH", f"/api/people/{petro['id']}", {"names": [name("Павло", "Коваль")]})
    assert (await listed(alice))[petro["id"]]["given"] == "Павло"

    # A row added, then a family and its bulk-deleted child links.
    kid = await alice.person(name("Остап", "Коваль"), sex="male")
    family = await alice.ok(
        "POST",
        "/api/families",
        {
            "partner1_id": petro["id"],
            "partner2_id": hanna["id"],
            "children": [{"person_id": kid["id"]}],
        },
    )
    assert (await listed(alice))[kid["id"]]["given"] == "Остап"
    missing = await alice.ok("GET", "/api/people", missing_parents="true", limit=200)
    assert kid["id"] not in {item["id"] for item in missing["items"]}
    await alice.ok("DELETE", f"/api/families/{family['id']}")
    missing = await alice.ok("GET", "/api/people", missing_parents="true", limit=200)
    assert kid["id"] in {item["id"] for item in missing["items"]}

    # A person deleted, and a merge (its preview, rolled back, changes nothing).
    await alice.ok("DELETE", f"/api/people/{kid['id']}")
    assert kid["id"] not in await listed(alice)
    twin = await alice.person(name("Ганна", "Коваль"), sex="female")
    await listed(alice)
    await alice.ok("POST", f"/api/people/{twin['id']}/merge-preview", {"into": hanna["id"]})
    assert twin["id"] in await listed(alice)
    await alice.ok("POST", f"/api/people/{twin['id']}/merge", {"into": hanna["id"]})
    assert twin["id"] not in await listed(alice)

    # The import worker writes in its own session.
    done = await imported(alice, api_database, stores, ftb_bytes())
    assert done["status"] == "done", done
    after = await listed(alice)
    assert len(after) > 2
    assert (await alice.ok("GET", "/api/dashboard"))["totals"]["people"] == len(after)


async def test_another_archive_and_the_next_day_are_never_served_from_the_kept_one(
    api_database, monkeypatch
):
    frozen = [datetime(2026, 10, 23, 12, 0, tzinfo=UTC)]
    monkeypatch.setattr(clock, "now", lambda: frozen[0])
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    zoriana = await alice.person(name("Зоряна"), sex="female", birth=vital("24 OCT 2000"))
    await bob.person(name("Богдан"), sex="male")

    assert (await listed(alice))[zoriana["id"]]["age"] == 25
    assert [item["given"] for item in (await listed(bob)).values()] == ["Богдан"]
    frozen[0] = datetime(2026, 10, 24, 12, 0, tzinfo=UTC)  # her birthday
    assert (await listed(alice))[zoriana["id"]]["age"] == 26


async def test_written_sql_starting_with_with_counts_as_a_write(api_database):
    workspace_id = uuid4()  # names no archive: a statement that names none counts for all
    before = revision(workspace_id)
    async with api_database.session_factory() as session:
        await session.execute(text("WITH d AS (SELECT 1) DELETE FROM people WHERE 1 = 0"))
        await session.commit()
    assert revision(workspace_id) > before
