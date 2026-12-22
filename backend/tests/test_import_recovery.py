"""An import goes on after what passes by itself: a short disk or connection error, a server
stopped in the middle; and PostgreSQL knows the size of what was written. SQLite (FK on) and
PostgreSQL."""

from __future__ import annotations

import errno
from datetime import timedelta
from uuid import UUID

import pytest
from sqlalchemy import text, update

from app.application.imports import runner, writer
from db.models import GedcomImport
from tests.gedcom_support import imported, lines, photo, run_worker, upload, zipped

pytestmark = pytest.mark.asyncio

WITH_PHOTO = lines(
    "0 @I1@ INDI", "1 NAME Olena /Fictional/", "1 OBJE @O1@", "0 @O1@ OBJE", "1 FILE a.jpg"
).encode()


async def _started(owner, data: bytes, name: str = "family.ged") -> str:
    status, job = await upload(owner, data, name)
    assert status == 201, job
    await owner.ok("POST", f"/api/imports/{job['id']}/start")
    return job["id"]


@pytest.mark.parametrize(
    "error",
    [
        OSError(errno.EIO, "I/O error"),
        ConnectionRefusedError("the database restarts"),
        FileNotFoundError("a directory not mounted yet"),
        RuntimeError("anything else"),
    ],
    ids=["disk", "connection", "directory", "other"],
)
async def test_an_error_that_passes_is_tried_again(owner, api_database, stores, monkeypatch, error):
    monkeypatch.setattr(runner.QUEUE, "backoff", lambda _attempts: 0.0)
    store, archives = stores
    job_id = await _started(owner, zipped({"f.ged": WITH_PHOTO, "a.jpg": photo()}), "f.zip")
    write, failed = type(store).write, []

    def once(self, *args, **kwargs):
        if not failed:
            failed.append(True)
            raise error
        return write(self, *args, **kwargs)

    monkeypatch.setattr(type(store), "write", once)
    await run_worker(api_database, archives, store)
    job = await owner.ok("GET", f"/api/imports/{job_id}")
    assert failed
    assert (job["status"], job["error"]) == ("done", None)
    assert len((await owner.ok("GET", "/api/media"))["items"]) == 1


async def test_an_upload_that_is_gone_is_not_tried_again(owner, api_database, stores):
    store, archives = stores
    job_id = await _started(owner, WITH_PHOTO)
    async with api_database.session_factory() as session:
        job = await session.get(GedcomImport, UUID(job_id))
        archives.remove(job.workspace_id, job.id)
    assert await run_worker(api_database, archives, store) == 1
    job = await owner.ok("GET", f"/api/imports/{job_id}")
    assert (job["status"], job["error"]) == ("failed", "The uploaded file is gone; upload it again")


class Stopped(BaseException):
    """The server going down: nothing in the app catches it."""


async def test_an_import_goes_on_within_a_minute_of_a_stopped_server(
    owner, api_database, stores, monkeypatch
):
    monkeypatch.setattr(writer, "PEOPLE_CHUNK", 5)
    store, archives = stores
    people = [f"0 @I{n}@ INDI\n1 NAME Person{n} /Fictional/" for n in range(20)]
    job_id = await _started(owner, lines(*people).encode())
    write, chunks = writer.Writer._people, []

    async def stopping(self, chunk):
        if len(chunks) == 2:
            raise Stopped
        chunks.append(chunk)
        await write(self, chunk)

    with monkeypatch.context() as patched:
        patched.setattr(writer.Writer, "_people", stopping)
        with pytest.raises(Stopped):
            await run_worker(api_database, archives, store)
    # Claimed still: another worker leaves it alone.
    assert await run_worker(api_database, archives, store) == 0

    # A minute later.
    async with api_database.session_factory() as session:
        job = await session.get(GedcomImport, UUID(job_id))
        await session.execute(
            update(GedcomImport).values(
                available_at=job.available_at and job.available_at - timedelta(minutes=1),
                lease_expires_at=job.lease_expires_at - timedelta(minutes=1),
            )
        )
        await session.commit()
    assert await run_worker(api_database, archives, store) == 1
    assert (await owner.ok("GET", f"/api/imports/{job_id}"))["status"] == "done"
    assert (await owner.ok("GET", "/api/people", limit=200))["total"] == 20


async def _counted(database) -> dict[str, float]:
    """How many rows PostgreSQL believes each table has (-1: it never looked)."""

    async with database.session_factory() as session:
        rows = await session.execute(
            text(
                "SELECT relname, reltuples FROM pg_class WHERE relname IN"
                " ('people', 'person_names', 'gedcom_records')"
            )
        )
        return dict(rows.tuples().all())


async def test_postgresql_has_counted_the_rows_when_an_import_is_done(owner, api_database, stores):
    if api_database.engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL's planner only")
    people = [
        f"0 @I{n}@ INDI\n1 NAME Person{n} /Fictional/\n1 BIRT\n2 DATE 1900" for n in range(60)
    ]
    assert (await imported(owner, api_database, stores, lines(*people).encode()))[
        "status"
    ] == "done"
    counted = await _counted(api_database)
    assert len(counted) == 3
    assert min(counted.values()) >= 60, counted


async def test_postgresql_has_counted_the_rows_when_a_cancel_removes_them(
    owner, api_database, stores, monkeypatch
):
    if api_database.engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL's planner only")
    monkeypatch.setattr(writer, "PEOPLE_CHUNK", 60)
    people = [f"0 @I{n}@ INDI\n1 NAME Person{n} /Fictional/" for n in range(120)]
    job_id = await _started(owner, lines(*people).encode())
    write, remove, counted = writer.Writer._people, runner._undo, []

    async def cancelled(self, chunk):
        await write(self, chunk)
        await owner.ok("POST", f"/api/imports/{job_id}/cancel")

    async def undo(*args, **kwargs):
        counted.append(min((await _counted(api_database)).values()))
        await remove(*args, **kwargs)

    monkeypatch.setattr(writer.Writer, "_people", cancelled)
    monkeypatch.setattr(runner, "_undo", undo)
    await run_worker(api_database, stores[1], stores[0])
    assert (await owner.ok("GET", f"/api/imports/{job_id}"))["status"] == "cancelled"
    assert counted
    assert counted[0] >= 60
