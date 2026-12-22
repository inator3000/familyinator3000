"""What a running server keeps of an archive between requests: one snapshot, for as long
as the archive stays the same, while the background workers do their rounds. Fictional
people; SQLite (FK on) and PostgreSQL."""

from __future__ import annotations

import asyncio
import gc
from collections import Counter
from datetime import UTC, datetime
from uuid import UUID

import pytest
from inator_backend_kit.notifications import InstallationNotifications
from sqlalchemy import event, insert, select, update

from app import main
from app.application import clock
from app.application.archive import summaries
from app.application.archive.summaries import Snapshot
from app.application.imports import package
from db.models import GedcomImport, Notification, Person, PersonName
from db.revisions import revision
from tests.family_support import member, name
from tests.gedcom_support import ftb_bytes, run_worker, upload

pytestmark = pytest.mark.asyncio

PAGES = ("/api/people", "/api/dashboard", "/api/upcoming")


@pytest.fixture(autouse=True)
def nothing_kept():
    summaries.forget_kept()
    yield
    summaries.forget_kept()


@pytest.fixture
def statements(api_database):
    """How often each statement ran, by its first words and table."""

    seen: Counter[str] = Counter()

    def ran(_connection, _cursor, statement, *_rest) -> None:
        words = statement.split()
        if words[0] == "UPDATE":
            seen[f"UPDATE {words[1]}"] += 1
        elif words[0] == "SELECT" and "FROM" in words:
            seen[f"SELECT {words[words.index('FROM') + 1]}"] += 1

    engine = api_database.engine.sync_engine
    event.listen(engine, "before_cursor_execute", ran)
    yield seen
    event.remove(engine, "before_cursor_execute", ran)


def whole_archives(workspace_id) -> int:
    """The whole-archive snapshots in memory, kept or not."""

    gc.collect()
    return sum(
        1
        for found in gc.get_objects()
        if type(found) is Snapshot and found.workspace_id == workspace_id
    )


async def test_pages_read_the_archive_once_while_the_workers_run(
    api_database, statements, monkeypatch
):
    alice = await member(api_database, "alice")
    await alice.person(name("Ганна", "Коваль"), sex="female")

    # The app's own jobs, each round a fraction of a second after the last.
    jobs = InstallationNotifications.periodic_jobs
    monkeypatch.setattr(
        InstallationNotifications,
        "periodic_jobs",
        lambda self: jobs(
            self,
            delivery_interval_seconds=0.05,
            delivery_initial_delay_seconds=0,
            prune_initial_delay_seconds=0,
            daily_initial_delay_seconds=0,
        ),
    )
    monkeypatch.setattr(main, "get_session", lambda: api_database.session_factory)
    monkeypatch.setattr(main, "IMPORT_POLL_SECONDS", 0.05)
    async with main.lifespan(main.app):
        for path in PAGES:
            await alice.ok("GET", path)
        statements.clear()
        async with asyncio.timeout(30):
            while statements["UPDATE notification_deliveries"] < 5:
                await asyncio.sleep(0.05)
        for path in PAGES:
            await alice.ok("GET", path)
        assert statements["SELECT person_names"] == 0

        # An edit is still seen at once.
        await alice.person(name("Петро", "Коваль"), sex="male")
        assert len((await alice.ok("GET", "/api/people"))["items"]) == 2


async def test_an_edit_leaves_one_snapshot_of_the_archive_in_memory(api_database):
    alice = await member(api_database, "alice")
    for number in range(5):
        person = await alice.person(name(f"Person{number}", "Fictional"), sex="male")
        for path in PAGES:
            await alice.ok("GET", path)
    assert whole_archives(await _workspace(api_database, person)) == 1


async def test_the_outdated_snapshot_is_gone_while_the_next_is_built(api_database, monkeypatch):
    alice = await member(api_database, "alice")
    person = await alice.person(name("Ганна", "Коваль"), sex="female")
    workspace_id = await _workspace(api_database, person)
    await alice.ok("GET", "/api/people")
    assert whole_archives(workspace_id) == 1
    await alice.person(name("Петро", "Коваль"), sex="male")

    build, alive = summaries._build, []

    async def counted(db, workspace_id, person_ids, *rest):
        if person_ids is None:
            alive.append(whole_archives(workspace_id))
        return await build(db, workspace_id, person_ids, *rest)

    monkeypatch.setattr(summaries, "_build", counted)
    await alice.ok("GET", "/api/people")
    assert alive == [0]


async def test_no_snapshot_is_kept_while_an_import_reads_its_file(
    owner, api_database, stores, monkeypatch
):
    person = await owner.person(name("Ганна", "Коваль"), sex="female")
    workspace_id = await _workspace(api_database, person)
    read, alive = package.read, []

    def counted(*args):
        alive.append(whole_archives(workspace_id))
        return read(*args)

    monkeypatch.setattr(package, "read", counted)
    await owner.ok("GET", "/api/people")
    status, job = await upload(owner, ftb_bytes())
    assert (status, alive) == (201, [0])
    await owner.ok("GET", "/api/people")
    assert whole_archives(workspace_id) == 1
    await owner.ok("POST", f"/api/imports/{job['id']}/start")
    await run_worker(api_database, stores[1], stores[0])
    assert alive == [0, 0]


async def test_an_import_s_own_row_is_no_change_of_the_archive(owner, api_database, stores):
    person = await owner.person(name("Ганна", "Коваль"), sex="female")
    workspace_id = await _workspace(api_database, person)
    _status, job = await upload(owner, ftb_bytes())

    async def flushed(model, row_id: str, **values) -> bool:
        before = revision(workspace_id)
        async with api_database.session_factory() as session:
            row = await session.get(model, UUID(row_id))
            for key, value in values.items():
                setattr(row, key, value)
            await session.commit()
        return revision(workspace_id) != before

    assert not await flushed(GedcomImport, job["id"], file_name="other.ged")
    assert await flushed(Person, person["id"], sex="male")


async def test_pages_asked_for_together_read_the_archive_once(api_database, statements):
    alice = await member(api_database, "alice")
    await alice.person(name("Ганна", "Коваль"), sex="female")
    statements.clear()
    await asyncio.gather(*(alice.ok("GET", "/api/people") for _ in range(6)))
    once = statements["SELECT person_names"]
    await alice.person(name("Петро", "Коваль"), sex="male")
    statements.clear()
    await alice.ok("GET", "/api/people")
    assert once == statements["SELECT person_names"]


async def test_large_archives_are_not_all_kept(api_database, monkeypatch):
    monkeypatch.setattr(summaries, "KEPT_PEOPLE", 3)
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 12, 22, 12, tzinfo=UTC))
    kept = []
    for username in ("alice", "bob", "carol"):
        who = await member(api_database, username)
        for given in ("Ганна", "Петро"):
            person = await who.person(name(given, "Коваль"), sex="unknown")
        await who.ok("GET", "/api/people")
        kept.append(await _workspace(api_database, person))
    # Two people each: a second one would pass three. The last one read stays.
    assert [whole_archives(workspace_id) for workspace_id in kept] == [0, 0, 1]


async def test_only_writes_to_archive_tables_count(api_database):
    alice = await member(api_database, "alice")
    person = await alice.person(name("Ганна", "Коваль"), sex="female")
    workspace_id = await _workspace(api_database, person)

    async def written(statement) -> bool:
        before = revision(workspace_id)
        async with api_database.session_factory() as session:
            await session.execute(statement)
            await session.commit()
        return revision(workspace_id) != before

    assert not await written(update(Notification).values(read_at=None))
    assert not await written(update(Notification.__table__).values(read_at=None))
    assert await written(update(Person).values(sex="male"))
    assert await written(update(PersonName.__table__).values(given="Марія"))
    assert await written(
        insert(Person.__table__).from_select(["id"], select(Person.id).where(Person.id.is_(None)))
    )


async def _workspace(database, person: dict) -> UUID:
    async with database.session_factory() as session:
        found = await session.execute(
            select(Person.workspace_id).where(Person.id == UUID(person["id"]))
        )
        return found.scalar_one()
