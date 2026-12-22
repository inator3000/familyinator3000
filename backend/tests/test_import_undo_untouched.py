"""«Undo this import» only while nothing the import made was touched:
an untouched import undoes whole; a change to its people, families, events or places, an
addition on them by hand, a merge with one of its people, a later import using its place or
its person made Home turns undo off with the reason, and the request then answers 409. A
manual event on an imported person is never deleted (audit B-P1-1)."""

from __future__ import annotations

from contextlib import contextmanager
from uuid import UUID

import pytest
from sqlalchemy import select

from app.application.imports.writer import Writer
from db.models import GedcomRecord
from tests.app_http import app_request_raw
from tests.family_support import Member, name, vital
from tests.gedcom_support import imported, lines, photo, run_worker, zipped
from tests.media_support import multipart
from tests.media_support import upload as upload_media

pytestmark = pytest.mark.asyncio

FILE = lines(
    "0 @I1@ INDI",
    "1 NAME Тарас /Дорошенко/",
    "1 SEX M",
    "1 BIRT",
    "2 DATE 1891",
    "2 PLAC Зіньків",
    "0 @I2@ INDI",
    "1 NAME Ганна /Лисенко/",
    "1 SEX F",
    "0 @I3@ INDI",
    "1 NAME Остап /Дорошенко/",
    "1 SEX M",
    "0 @F1@ FAM",
    "1 HUSB @I1@",
    "1 WIFE @I2@",
    "1 CHIL @I3@",
    "0 @S1@ SOUR",
    "1 TITL Метрична книга",
).encode()

LATER = lines("0 @I1@ INDI", "1 NAME Марко /Гнатюк/", "1 DEAT", "2 PLAC Зіньків").encode()
# The same, giving the place coordinates.
LATER_MAP = lines(
    "0 @I1@ INDI",
    "1 NAME Марко /Гнатюк/",
    "1 DEAT",
    "2 PLAC Зіньків",
    "3 MAP",
    "4 LATI N50.2",
    "4 LONG E34.4",
).encode()

UNTOUCHED = {
    "person": 0,
    "family": 0,
    "event": 0,
    "place": 0,
    "source": 0,
    "repository": 0,
    "media": 0,
    "merged": 0,
    "home": 0,
}


@contextmanager
def _slipping_in():
    """Writes that passed the read-only check just before the job became active (the
    archive is read-only while it runs): the routes without the check."""

    from app.main import app
    from app.transport.dependencies import get_family_context, get_import_context

    app.dependency_overrides[get_family_context] = get_import_context
    try:
        yield
    finally:
        app.dependency_overrides.pop(get_family_context, None)


async def _people(owner: Member) -> dict[str, dict]:
    found = {}
    for item in (await owner.ok("GET", "/api/people"))["items"]:
        found[item["given"]] = await owner.ok("GET", f"/api/people/{item['id']}")
    return found


async def _undo_state(owner: Member, job_id: str) -> dict:
    return await owner.ok("GET", f"/api/imports/{job_id}/undo")


def _touched(state: dict) -> dict:
    return {kind: value for kind, value in state["changed"].items() if value}


async def test_an_untouched_import_undoes_whole(owner, api_database, stores) -> None:
    mine = await owner.person(name("Олена", "Кравець"), sex="female", birth=vital("1990"))
    job = await imported(owner, api_database, stores, FILE)
    state = await _undo_state(owner, job["id"])
    assert (state["available"], state["reason"], state["changed"]) == (True, None, UNTOUCHED)
    assert (state["person"], state["family"], state["event"], state["place"]) == (3, 1, 1, 1)
    assert state["source"] == 1
    listed = (await owner.ok("GET", "/api/imports"))["items"]
    assert [item["changed"] for item in listed] == [UNTOUCHED]

    await owner.ok("POST", f"/api/imports/{job['id']}/undo")
    await run_worker(api_database, stores[1], stores[0])
    assert (await owner.ok("GET", f"/api/imports/{job['id']}"))["status"] == "undone"
    assert list(await _people(owner)) == ["Олена"]
    assert (await owner.ok("GET", "/api/places"))["items"] == []
    assert (await owner.ok("GET", "/api/sources"))["items"] == []
    assert (await owner.ok("GET", f"/api/people/{mine['id']}"))["id"] == mine["id"]


async def test_a_manual_event_on_an_imported_person_is_never_undone(
    owner, api_database, stores
) -> None:
    job = await imported(owner, api_database, stores, FILE)
    taras = (await _people(owner))["Тарас"]
    event = await owner.ok(
        "POST",
        "/api/events",
        {
            "type": "occupation",
            "date": {"text": "1920"},
            "participants": [{"person_id": taras["id"]}],
        },
    )
    state = await _undo_state(owner, job["id"])
    assert (state["available"], state["reason"]) == (False, "import.changed")
    assert _touched(state) == {"person": 1}
    status, code, params = await owner.refused("POST", f"/api/imports/{job['id']}/undo")
    assert (status, code, params["person"]) == (409, "import.changed", 1)
    await run_worker(api_database, stores[1], stores[0])
    assert (await owner.ok("GET", f"/api/imports/{job['id']}"))["status"] == "done"
    assert (await owner.ok("GET", f"/api/events/{event['id']}"))["id"] == event["id"]
    listed = (await owner.ok("GET", "/api/imports"))["items"]
    assert listed[0]["changed"]["person"] == 1


async def _edit_person(owner: Member, people: dict, _job) -> None:
    await owner.ok("PATCH", f"/api/people/{people['Тарас']['id']}", {"living_override": False})


async def _add_name(owner: Member, people: dict, _job) -> None:
    hanna = people["Ганна"]
    names = [
        {"id": item["id"], "given": item["given"], "surname": item["surname"]}
        for item in hanna["names"]
    ]
    names.append({"type": "married", "given": "Ганна", "surname": "Дорошенко"})
    await owner.ok("PATCH", f"/api/people/{hanna['id']}", {"names": names})


async def _edit_family(owner: Member, people: dict, _job) -> None:
    (family,) = people["Тарас"]["relatives"]["families"]
    await owner.ok("PATCH", f"/api/families/{family['family_id']}", {"kind": "married"})


async def _link_a_child(owner: Member, people: dict, _job) -> None:
    child = await owner.person(name("Іванка", "Дорошенко"), sex="female")
    (family,) = people["Тарас"]["relatives"]["families"]
    await owner.ok(
        "POST", f"/api/families/{family['family_id']}/children", {"person_id": child["id"]}
    )


async def _link_a_partner(owner: Member, people: dict, _job) -> None:
    partner = await owner.person(name("Марія", "Бойко"), sex="female")
    await owner.ok(
        "POST",
        "/api/families",
        {"partner1_id": people["Остап"]["id"], "partner2_id": partner["id"], "kind": "married"},
    )


async def _link_as_a_child(owner: Member, people: dict, _job) -> None:
    mother = await owner.person(name("Софія", "Лисенко"), sex="female")
    await owner.ok(
        "POST",
        "/api/families",
        {"partner1_id": mother["id"], "children": [{"person_id": people["Ганна"]["id"]}]},
    )


async def _cite(owner: Member, people: dict, _job) -> None:
    source = await owner.ok("POST", "/api/sources", {"title": "Сповідний розпис"})
    await owner.ok(
        "POST", "/api/citations", {"source_id": source["id"], "person_id": people["Остап"]["id"]}
    )


async def _photo(owner: Member, people: dict, _job) -> None:
    status, item = await upload_media(owner, photo(), "ostap.jpg")
    assert status == 201, item
    await owner.ok("POST", f"/api/media/{item['id']}/links", {"person_id": people["Остап"]["id"]})


async def _edit_event(owner: Member, people: dict, _job) -> None:
    (birth,) = [item for item in people["Тарас"]["events"] if item["type"] == "birth"]
    await owner.ok("PATCH", f"/api/events/{birth['id']}", {"description": "у Зінькові"})


async def _witness(owner: Member, people: dict, _job) -> None:
    (birth,) = [item for item in people["Тарас"]["events"] if item["type"] == "birth"]
    mine = await owner.person(name("Петро", "Коваль"), sex="male")
    participants = [
        {"person_id": people["Тарас"]["id"]},
        {"person_id": mine["id"], "role": "witness"},
    ]
    await owner.ok("PATCH", f"/api/events/{birth['id']}", {"participants": participants})


async def _edit_source(owner: Member, _people: dict, _job) -> None:
    (source,) = (await owner.ok("GET", "/api/sources"))["items"]
    await owner.ok("PATCH", f"/api/sources/{source['id']}", {"note": "Фонд 1"})


async def _sub_place(owner: Member, _people: dict, _job) -> None:
    (place,) = (await owner.ok("GET", "/api/places"))["items"]
    await owner.ok(
        "POST",
        "/api/places",
        {
            "type": "settlement",
            "names": [{"name": "Пишне"}],
            "parents": [{"parent_id": place["id"]}],
        },
    )


async def _edit_place(owner: Member, _people: dict, _job) -> None:
    (place,) = (await owner.ok("GET", "/api/places"))["items"]
    await owner.ok("PATCH", f"/api/places/{place['id']}", {"note": "Полтавська губернія"})


async def _event_at_the_place(owner: Member, _people: dict, _job) -> None:
    (place,) = (await owner.ok("GET", "/api/places"))["items"]
    mine = await owner.person(name("Петро", "Коваль"), sex="male")
    await owner.ok(
        "POST",
        "/api/events",
        {"type": "birth", "place_id": place["id"], "participants": [{"person_id": mine["id"]}]},
    )


async def _cite_its_source(owner: Member, _people: dict, _job) -> None:
    (source,) = (await owner.ok("GET", "/api/sources"))["items"]
    mine = await owner.person(name("Петро", "Коваль"), sex="male")
    await owner.ok("POST", "/api/citations", {"source_id": source["id"], "person_id": mine["id"]})


async def _home(owner: Member, people: dict, _job) -> None:
    await owner.ok("PUT", "/api/me/home-person", {"person_id": people["Остап"]["id"]})


async def _merge_into_imported(owner: Member, people: dict, _job) -> None:
    mine = await owner.person(name("Тарас", "Дорошенко"), sex="male", birth=vital("1891"))
    await owner.ok("POST", f"/api/people/{mine['id']}/merge", {"into": people["Тарас"]["id"]})


async def _merge_imported_away(owner: Member, people: dict, _job) -> None:
    mine = await owner.person(name("Тарас", "Дорошенко"), sex="male", birth=vital("1891"))
    await owner.ok("POST", f"/api/people/{people['Тарас']['id']}/merge", {"into": mine["id"]})


async def _merge_its_place_away(owner: Member, _people: dict, _job) -> None:
    (place,) = (await owner.ok("GET", "/api/places"))["items"]
    mine = await owner.ok(
        "POST", "/api/places", {"type": "settlement", "names": [{"name": "Пишне"}]}
    )
    await owner.ok("POST", f"/api/places/{place['id']}/merge", {"into": mine["id"]})


@pytest.mark.parametrize(
    ("touch", "expected"),
    [
        (_edit_person, {"person": 1}),
        (_add_name, {"person": 1}),
        (_edit_family, {"family": 1}),
        (_link_a_child, {"family": 1}),
        (_link_a_partner, {"person": 1}),
        (_link_as_a_child, {"person": 1}),
        (_cite, {"person": 1}),
        (_photo, {"person": 1}),
        (_edit_event, {"event": 1}),
        (_witness, {"event": 1}),
        (_edit_place, {"place": 1}),
        (_sub_place, {"place": 1}),
        (_edit_source, {"source": 1}),
        (_event_at_the_place, {"place": 1}),
        (_cite_its_source, {"source": 1}),
        (_home, {"home": 1}),
        (_merge_into_imported, {"merged": 1}),
        (_merge_imported_away, {"merged": 1}),
        (_merge_its_place_away, {"merged": 1}),
    ],
    ids=lambda value: getattr(value, "__name__", "").lstrip("_") or None,
)
async def test_a_touched_import_cannot_be_undone(
    owner, api_database, stores, touch, expected
) -> None:
    job = await imported(owner, api_database, stores, FILE)
    people = await _people(owner)
    await touch(owner, people, job)
    state = await _undo_state(owner, job["id"])
    assert state["available"] is False
    # (A merge also changes the people and families it joins.)
    touched = _touched(state)
    assert {kind: touched.get(kind) for kind in expected} == expected, touched
    status, code, _params = await owner.refused("POST", f"/api/imports/{job['id']}/undo")
    assert (status, code) == (409, "import.changed")
    await run_worker(api_database, stores[1], stores[0])
    assert (await owner.ok("GET", f"/api/imports/{job['id']}"))["status"] == "done"
    assert "Остап" in await _people(owner)


@pytest.mark.parametrize("later", [LATER, LATER_MAP], ids=["plain", "with coordinates"])
async def test_a_later_import_using_its_place_turns_undo_off(
    owner, api_database, stores, later
) -> None:
    first = await imported(owner, api_database, stores, FILE)
    second = await imported(owner, api_database, stores, later, name="later.ged")
    assert len((await owner.ok("GET", "/api/places"))["items"]) == 1
    state = await _undo_state(owner, first["id"])
    assert (state["available"], _touched(state)) == (False, {"place": 1})
    # The later one made nothing anyone touched: it undoes, and the first is free again.
    assert _touched(await _undo_state(owner, second["id"])) == {}
    await owner.ok("POST", f"/api/imports/{second['id']}/undo")
    await run_worker(api_database, stores[1], stores[0])
    assert (await _undo_state(owner, first["id"]))["available"] is True


async def test_a_change_after_the_check_answers_409(owner, api_database, stores) -> None:
    job = await imported(owner, api_database, stores, FILE)
    assert (await _undo_state(owner, job["id"]))["available"] is True
    await _edit_place(owner, {}, job)
    status, code, params = await owner.refused("POST", f"/api/imports/{job['id']}/undo")
    assert (status, code, params["place"]) == (409, "import.changed", 1)


async def test_a_change_after_the_request_stops_the_run(owner, api_database, stores) -> None:
    job = await imported(owner, api_database, stores, FILE)
    await owner.ok("POST", f"/api/imports/{job['id']}/undo")
    people = await _people(owner)
    with _slipping_in():
        await _cite(owner, people, job)
    await run_worker(api_database, stores[1], stores[0])
    after = await owner.ok("GET", f"/api/imports/{job['id']}")
    assert after["status"] == "done"
    assert after["changed"]["person"] == 1
    assert len(await _people(owner)) == 3


async def test_what_someone_does_while_the_import_runs_is_never_undone(
    owner, api_database, stores, monkeypatch
) -> None:
    """The run writes in chunks, and people are live from the first one: an event added
    and a person edited between two chunks (slipping past the read-only check) belong to
    whoever did it."""

    original = Writer._families
    done: dict = {}

    async def touch_then_write(self, chunk):
        if not done:
            people = await _people(owner)
            with _slipping_in():
                done["event"] = await owner.ok(
                    "POST",
                    "/api/events",
                    {"type": "occupation", "participants": [{"person_id": people["Тарас"]["id"]}]},
                )
                await _edit_person(owner, {"Тарас": people["Остап"]}, None)
        await original(self, chunk)

    monkeypatch.setattr(Writer, "_families", touch_then_write)
    job = await imported(owner, api_database, stores, FILE)
    assert job["status"] == "done"
    state = await _undo_state(owner, job["id"])
    assert (state["available"], _touched(state)) == (False, {"person": 2})
    status, code, _params = await owner.refused("POST", f"/api/imports/{job['id']}/undo")
    assert (status, code) == (409, "import.changed")
    assert (await owner.ok("GET", f"/api/events/{done['event']['id']}"))["type"] == "occupation"


async def test_attaching_its_own_missing_photo_keeps_undo(owner, api_database, stores) -> None:
    data = lines(
        "0 @I1@ INDI",
        "1 NAME Петро /Ковальчук/",
        "1 BIRT",
        "2 PLAC Зіньків",
        "1 OBJE",
        "2 FILE photos/petro.jpg",
        "3 FORM jpg",
        # A place of its own facts, new inside one of the import's.
        "2 _PLAC Хутір, Зіньків",
    ).encode()
    job = await imported(owner, api_database, stores, data)
    body, content_type = multipart([(photo(200, 200), "petro.jpg")], {}, "image/jpeg")
    status, _headers, raw = await app_request_raw(
        "POST",
        "/api/missing-media/files",
        body=body,
        content_type=content_type,
        headers={"authorization": f"Bearer {owner.token}"},
        client_host=owner.host,
    )
    assert status == 200 and b'"attached":1' in raw, raw
    assert len((await owner.ok("GET", "/api/places"))["items"]) == 2
    state = await _undo_state(owner, job["id"])
    assert (state["available"], state["changed"], state["media"]) == (True, UNTOUCHED, 1)
    await owner.ok("POST", f"/api/imports/{job['id']}/undo")
    await run_worker(api_database, stores[1], stores[0])
    assert (await owner.ok("GET", "/api/media"))["items"] == []
    assert (await owner.ok("GET", "/api/people"))["items"] == []
    assert (await owner.ok("GET", "/api/places"))["items"] == []


async def test_attaching_its_missing_photos_as_a_zip_records_each_new_place_once(
    owner, api_database, stores
) -> None:
    """Two files of one ZIP, each with a new place of its own: both places are the
    import's, each recorded once, and both go with the undo."""

    data = lines(
        "0 @I1@ INDI",
        "1 NAME Петро /Ковальчук/",
        "1 BIRT",
        "2 PLAC Зіньків",
        "1 OBJE",
        "2 FILE photos/petro.jpg",
        "2 _PLAC Хутір, Зіньків",
        "0 @I2@ INDI",
        "1 NAME Ольга /Ковальчук/",
        "1 OBJE",
        "2 FILE photos/olha.jpg",
        "2 _PLAC Пишне, Зіньків",
    ).encode()
    job = await imported(owner, api_database, stores, data)
    status, _headers, raw = await app_request_raw(
        "POST",
        "/api/missing-media/zip",
        body=zipped({"petro.jpg": photo(200, 200), "olha.jpg": photo(210, 200)}),
        content_type="application/zip",
        headers={"authorization": f"Bearer {owner.token}"},
        client_host=owner.host,
    )
    assert status == 200 and b'"attached":2' in raw, raw
    async with api_database.session_factory() as db:
        rows = list(
            await db.execute(
                select(GedcomRecord.record_id).where(
                    GedcomRecord.import_id == UUID(job["id"]),
                    GedcomRecord.kind == "place",
                    GedcomRecord.part_id == UUID(int=0),
                )
            )
        )
    assert len(rows) == len({row[0] for row in rows}) == 3
    state = await _undo_state(owner, job["id"])
    assert (state["available"], state["place"], state["media"]) == (True, 3, 2)
    await owner.ok("POST", f"/api/imports/{job['id']}/undo")
    await run_worker(api_database, stores[1], stores[0])
    assert (await owner.ok("GET", "/api/places"))["items"] == []
