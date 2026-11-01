"""While an import or undo of the archive runs, the archive is read-only (Misaka 20484,
audit B-P1-2): every archive write answers 409 ``import.in_progress``, reads stay open, the
import's own controls and a member's own settings too. So a Cancel never meets manual work;
should a write slip in all the same, the Cancel keeps what the import wrote rather than
delete a touched record."""

from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy import update

from app.application.imports.writer import Writer
from db.models import Person, utc_now
from tests.gedcom_support import imported, lines

pytestmark = pytest.mark.asyncio

FILE = lines(
    "0 @I1@ INDI",
    "1 NAME Мирослав /Ткачук/",
    "0 @I2@ INDI",
    "1 NAME Зиновій /Ткачук/",
    "0 @F1@ FAM",
    "1 HUSB @I1@",
    "1 CHIL @I2@",
).encode()


def between_chunks(monkeypatch, action) -> dict:
    """Run ``action(import_id, seen)`` once, after the people's chunk has committed and
    before the families' one: the public boundary where imported people are live."""

    original = Writer._families
    seen: dict = {}

    async def act_then_write(self, chunk):
        if not seen:
            seen["ran"] = True
            await action(self.import_id, seen)
        await original(self, chunk)

    monkeypatch.setattr(Writer, "_families", act_then_write)
    return seen


async def test_a_write_during_the_import_answers_409_and_cancel_leaves_nothing(
    owner, api_database, stores, monkeypatch
) -> None:
    """The audit's repro turned around: the manual event is refused, so the Cancel that
    follows removes the import whole and deletes nobody's work."""

    async def write_then_cancel(import_id, seen) -> None:
        person = (await owner.ok("GET", "/api/people"))["items"][0]
        seen["write"] = await owner.refused(
            "POST",
            "/api/events",
            {"type": "occupation", "participants": [{"person_id": person["id"]}]},
        )
        await owner.ok("POST", f"/api/imports/{import_id}/cancel")

    seen = between_chunks(monkeypatch, write_then_cancel)
    job = await imported(owner, api_database, stores, FILE)
    status, code, _params = seen["write"]
    assert (status, code) == (409, "import.in_progress")
    assert (job["status"], job["done"]) == ("cancelled", 0)
    assert (await owner.ok("GET", "/api/people"))["items"] == []


async def test_a_write_during_an_undo_says_undo_with_the_same_code(
    owner, api_database, stores
) -> None:
    job = await imported(owner, api_database, stores, FILE)
    assert job["status"] == "done"
    await owner.ok("POST", f"/api/imports/{job['id']}/undo")

    status, body, _cookies = await owner.call(
        "POST", "/api/places", {"names": [{"name": "Тернопіль"}]}
    )

    assert status == 409
    assert body["detail"]["code"] == "import.in_progress"
    assert body["detail"]["message"] == "Undo in progress — editing resumes when it finishes"


async def test_a_write_during_an_import_says_import(
    owner, api_database, stores, monkeypatch
) -> None:
    async def write(import_id, seen) -> None:
        seen["write"] = await owner.call("POST", "/api/places", {"names": [{"name": "Тернопіль"}]})

    seen = between_chunks(monkeypatch, write)
    await imported(owner, api_database, stores, FILE)

    status, body, _cookies = seen["write"]
    assert status == 409
    assert body["detail"]["message"] == "Import in progress — editing resumes when it finishes"


async def test_reads_stay_open_and_writes_resume_when_it_finishes(
    owner, api_database, stores, monkeypatch
) -> None:
    async def read(import_id, seen) -> None:
        people = (await owner.ok("GET", "/api/people"))["items"]
        seen["person"] = await owner.ok("GET", f"/api/people/{people[0]['id']}")
        seen["activity"] = await owner.ok("GET", "/api/imports/active")
        # A member's own settings are not the archive's.
        seen["settings"] = await owner.call("PATCH", "/api/me/tree-settings", {})
        seen["place"] = await owner.refused(
            "POST", "/api/places", {"names": [{"name": "Тернопіль"}]}
        )

    seen = between_chunks(monkeypatch, read)
    job = await imported(owner, api_database, stores, FILE)
    assert job["status"] == "done"
    assert seen["person"]["id"]
    assert (seen["activity"]["active"], seen["activity"]["job"]) == (True, "import")
    assert seen["activity"]["import_id"] == job["id"]
    assert seen["settings"][0] == 200
    assert seen["place"][:2] == (409, "import.in_progress")
    assert (await owner.ok("GET", "/api/imports/active"))["active"] is False
    place = await owner.ok("POST", "/api/places", {"names": [{"name": "Тернопіль"}]})
    assert place["id"]


async def test_a_cancel_after_a_write_slipped_in_keeps_the_touched_record(
    owner, api_database, stores, monkeypatch
) -> None:
    """A write that passed the check just before the import began (forced here straight
    in the database): the Cancel finds the import touched and keeps what it wrote."""

    async def touch_then_cancel(import_id, seen) -> None:
        person = (await owner.ok("GET", "/api/people"))["items"][0]
        seen["person"] = person
        async with api_database.session_factory() as db:
            await db.execute(
                update(Person)
                .where(Person.id == UUID(person["id"]))
                .values(biography="Written by hand during the import", updated_at=utc_now())
            )
            await db.commit()
        await owner.ok("POST", f"/api/imports/{import_id}/cancel")

    seen = between_chunks(monkeypatch, touch_then_cancel)
    job = await imported(owner, api_database, stores, FILE)
    kept = await owner.ok("GET", f"/api/people/{seen['person']['id']}")
    assert kept["biography"] == "Written by hand during the import"
    assert job["status"] == "cancelled"
    assert job["done"] > 0
    assert job["result"]["cancel"]["kept"]["person"] == 1
    assert job["changed"]["person"] == 1
    # What it wrote stays an import: not discarded as if nothing had been written.
    status, code, _params = await owner.refused("DELETE", f"/api/imports/{job['id']}")
    assert (status, code) == (409, "import.not_startable")


async def test_a_home_person_set_during_the_import_does_not_keep_it_on_cancel(
    owner, api_database, stores, monkeypatch
) -> None:
    """A member's Home person is their own setting, open while the import runs: making an
    imported person Home is no work on the archive, so the Cancel still removes the import
    whole, and the Home person goes with it (Rei r1 on #174)."""

    async def home_then_cancel(import_id, seen) -> None:
        person = (await owner.ok("GET", "/api/people"))["items"][0]
        seen["home"] = await owner.call("PUT", "/api/me/home-person", {"person_id": person["id"]})
        await owner.ok("POST", f"/api/imports/{import_id}/cancel")

    seen = between_chunks(monkeypatch, home_then_cancel)
    job = await imported(owner, api_database, stores, FILE)
    assert seen["home"][0] == 200
    assert (job["status"], job["done"]) == ("cancelled", 0)
    assert (await owner.ok("GET", "/api/people"))["items"] == []
    assert (await owner.ok("GET", "/api/me/home-person"))["person"] is None
