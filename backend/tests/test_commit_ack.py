"""A commit whose acknowledgement is lost (the database applied it, the
connection dropped before the answer came back) keeps the files of the rows
it committed: photos of a batch upload, a replaced portrait and media
attached to an imported archive stay downloadable (audit 2026-10-27
D-P1-3). Runs on SQLite (FK on) and, with ``INATOR_TEST_POSTGRES_URL``, on
PostgreSQL, where the transaction's status decides."""

from __future__ import annotations

import contextlib

import pytest
from inator_backend_kit.file_storage import CommitCheck
from inator_backend_kit.uow import SQLAlchemyUnitOfWork

from app.application.imports import runner
from app.application.imports.writer import Writer
from tests.family_support import member, name
from tests.gedcom_support import (
    ftb_bytes,
    imported,
    lines,
    photo,
    run_worker,
    zipped,
)
from tests.gedcom_support import (
    upload as import_upload,
)
from tests.media_support import download, image_bytes, upload, upload_many
from tests.test_missing_media import attach

pytestmark = pytest.mark.asyncio


class LostAcknowledgement(OSError):
    pass


class LostConnection(Exception):
    """The driver's error for a connection gone mid-COMMIT (not an OSError,
    which an import takes for an unreadable file and does not retry)."""


@pytest.fixture
def decided_by_transaction(api_database_url, monkeypatch):
    """On PostgreSQL every commit check must judge the captured transaction
    (``pg_xact_status``), never fall back to "is the row there?", which
    answers no while a COMMIT is still being applied."""

    asked: list[str | None] = []
    real_call = CommitCheck.__call__

    async def call(self):
        asked.append(self.transaction_id)
        return await real_call(self)

    monkeypatch.setattr(CommitCheck, "__call__", call)
    yield
    assert asked, "no commit was checked"
    if api_database_url.startswith("postgresql"):
        assert None not in asked


@contextlib.contextmanager
def commits_lose_their_answer(monkeypatch):
    """Every unit of work commits, then fails as if the answer never came."""

    real_commit = SQLAlchemyUnitOfWork.commit

    async def commit_then_lose_ack(self):
        await real_commit(self)
        raise LostAcknowledgement("COMMIT applied; acknowledgement lost")

    with monkeypatch.context() as patch:
        patch.setattr(SQLAlchemyUnitOfWork, "commit", commit_then_lose_ack)
        yield


async def _downloads(user, path: str) -> int:
    status, _, _ = await download(user, path)
    return status


async def test_a_batch_upload_whose_commit_answer_was_lost_keeps_every_photo(
    api_database, stores, monkeypatch, decided_by_transaction
) -> None:
    alice = await member(api_database, "alice")
    with commits_lose_their_answer(monkeypatch), pytest.raises(LostAcknowledgement):
        await upload_many(
            alice,
            [(image_bytes("red"), "a.png"), (image_bytes("blue"), "b.png")],
            kind="photo",
        )

    items = (await alice.ok("GET", "/api/media"))["items"]
    assert len(items) == 2
    for media in items:
        for variant in ("file", "thumbnail", "preview"):
            assert await _downloads(alice, f"/api/media/{media['id']}/{variant}") == 200, variant


async def test_a_replaced_portrait_whose_commit_answer_was_lost_stays(
    api_database, stores, monkeypatch, decided_by_transaction
) -> None:
    alice = await member(api_database, "alice")
    person = await alice.person(name("Mykola", "Kovalenko"))
    status, photo = await upload(
        alice, image_bytes(size=(100, 100)), "face.png", kind="photo", person_id=person["id"]
    )
    assert status == 201, photo
    path = f"/api/people/{person['id']}/portrait"
    crop = {"x": 0.1, "y": 0.1, "w": 0.5, "h": 0.5}
    await alice.ok("PUT", path, {"media_id": photo["id"], "crop": crop})

    with commits_lose_their_answer(monkeypatch), pytest.raises(LostAcknowledgement):
        await alice.call("PUT", path, {"media_id": photo["id"], "crop": {**crop, "x": 0.2}})

    page = await alice.ok("GET", f"/api/people/{person['id']}")
    assert page["portrait"]["crop"]["x"] == 0.2  # the replacement committed
    assert await _downloads(alice, page["portrait_url"]) == 200


async def test_media_attached_to_an_import_whose_commit_answer_was_lost_stays(
    owner, api_database, stores, monkeypatch, decided_by_transaction
) -> None:
    gedcom = lines(
        "0 @I1@ INDI", "1 NAME Taras /Bilyk/", "1 OBJE @M1@",
        "0 @M1@ OBJE", "1 FILE photos/taras.jpg", "2 FORM jpg",
    ).encode()  # fmt: skip
    assert (await imported(owner, api_database, stores, gedcom))["status"] == "done"

    with commits_lose_their_answer(monkeypatch), pytest.raises(LostAcknowledgement):
        await attach(owner, "taras.jpg")

    assert (await owner.ok("GET", "/api/missing-media"))["total"] == 0
    (media,) = (await owner.ok("GET", "/api/media"))["items"]
    assert await _downloads(owner, f"/api/media/{media['id']}/file") == 200


async def test_an_imported_photo_and_portrait_whose_commit_answers_were_lost_stay(
    owner, api_database, stores, monkeypatch, decided_by_transaction
) -> None:
    """A ZIP's media chunk and portrait chunk each commit, then lose the
    answer once; the job goes on and every file of what it committed stays."""

    real_chunk = Writer._chunk
    lost: list[str] = []

    async def chunk_then_lose_ack(self, *args, **kwargs):
        before = {key: self.result.get(key, 0) for key in ("media", "portraits")}
        await real_chunk(self, *args, **kwargs)
        for key, count in before.items():
            if self.result.get(key, 0) > count and key not in lost:
                lost.append(key)
                raise LostConnection("COMMIT applied; acknowledgement lost")

    monkeypatch.setattr(Writer, "_chunk", chunk_then_lose_ack)
    monkeypatch.setattr(runner.QUEUE, "backoff", lambda _attempts: 0.0)  # retry at once
    data = zipped({"family.ged": ftb_bytes(), "media/mykola.jpg": photo(400, 300)})
    status, job = await import_upload(owner, data, "family.zip")
    assert status == 201, job
    await owner.ok("POST", f"/api/imports/{job['id']}/start")
    await run_worker(api_database, stores[1], stores[0])
    monkeypatch.undo()

    done = await owner.ok("GET", f"/api/imports/{job['id']}")
    assert done["status"] == "done", done
    (media,) = (await owner.ok("GET", "/api/media"))["items"]
    for variant in ("file", "thumbnail", "preview"):
        assert await _downloads(owner, f"/api/media/{media['id']}/{variant}") == 200, variant
    (portrait,) = [p for p in (await owner.ok("GET", "/api/people"))["items"] if p["portrait_url"]]
    assert await _downloads(owner, portrait["portrait_url"]) == 200
    assert lost == ["media", "portraits"]  # both chunks lost their answer once
