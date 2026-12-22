"""Two members, or one member on two devices, edit the same record: the save of a form
opened before someone else's save is refused with who and when, and writes nothing. A
change the form does not show refuses nothing, and a client that sends no version is
never refused."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import UUID

import pytest
import pytest_asyncio
from sqlalchemy import delete, make_url

from db.models import User
from tests.databases import database_bundle
from tests.family_support import Member, member, name, vital
from tests.media_support import image_bytes, upload
from tests.test_close_family import join

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def archive(api_database):
    return await two_members(api_database)


async def two_members(database) -> tuple[Member, Member]:
    alice = await member(database, "alice")
    return alice, await join(database, alice, await member(database, "bob"), role="editor")


async def username(who: Member) -> str:
    return (await who.ok("GET", "/api/auth/me"))["username"]


# -- every record with an edit form ----------------------------------------------


@dataclass
class Form:
    """A record with an edit form: how it is read again, where a save goes, and what two
    people type into it."""

    path: str
    first: dict
    second: dict
    save_to: str | None = None

    async def open(self, who: Member) -> dict:
        if "/name-forms/" in self.path:
            rules = await who.ok("GET", "/api/name-forms")
            found = [*rules["patronymics"], *rules["surnames"]]
            return next(rule for rule in found if self.path.endswith(rule["id"]))
        return await who.ok("GET", self.path)

    @property
    def target(self) -> str:
        return self.save_to or self.path


async def _person(alice: Member) -> Form:
    person = await alice.person(name("Olena", "Kovalenko"))
    return Form(f"/api/people/{person['id']}", {"biography": "One"}, {"biography": "Two"})


async def _family(alice: Member) -> Form:
    one, two = [await alice.person(name(given)) for given in ("Petro", "Hanna")]
    family = await alice.ok(
        "POST", "/api/families", {"partner1_id": one["id"], "partner2_id": two["id"]}
    )
    return Form(f"/api/families/{family['id']}", {"kind": "married"}, {"partner1_id": None})


async def _child(alice: Member) -> Form:
    parent, child = [await alice.person(name(given)) for given in ("Petro", "Ivan")]
    family = await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": parent["id"], "children": [{"person_id": child["id"]}]},
    )
    path = f"/api/families/{family['id']}"
    return Form(
        path,
        {"relation1": "adopted"},
        {"relation1": "foster"},
        save_to=f"{path}/children/{child['id']}",
    )


async def _event(alice: Member) -> Form:
    person = await alice.person(name("Petro", "Kovalenko"))
    event = await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "baptism",
            "participants": [{"person_id": person["id"], "role": "principal"}],
        },
    )
    return Form(f"/api/events/{event['id']}", {"note": "One"}, {"note": "Two"})


async def _place(alice: Member) -> Form:
    place = await alice.ok(
        "POST", "/api/places", {"names": [{"name": "Lubny"}], "type": "settlement"}
    )
    return Form(f"/api/places/{place['id']}", {"note": "One"}, {"note": "Two"})


async def _source(alice: Member) -> Form:
    source = await alice.ok("POST", "/api/sources", {"title": "Metric book"})
    return Form(f"/api/sources/{source['id']}", {"note": "One"}, {"note": "Two"})


async def _repository(alice: Member) -> Form:
    repository = await alice.ok("POST", "/api/repositories", {"name": "State Archive"})
    return Form(f"/api/repositories/{repository['id']}", {"note": "One"}, {"note": "Two"})


async def _media(alice: Member) -> Form:
    _status, item = await upload(alice, image_bytes(), "wedding.jpg", kind="photo")
    return Form(f"/api/media/{item['id']}", {"description": "One"}, {"description": "Two"})


async def _patronymic(alice: Member) -> Form:
    rule = await alice.ok(
        "POST",
        "/api/name-forms/patronymics",
        {"kind": "exact", "name": "Оверко", "son": "Оверкович", "daughter": "Оверківна"},
    )
    path = f"/api/name-forms/patronymics/{rule['id']}"
    return Form(path, {"son": "Оверкійович"}, {"son": "Оверків"})


async def _surname(alice: Member) -> Form:
    rule = await alice.ok(
        "POST", "/api/name-forms/surnames", {"masculine": "ово", "feminine": "ова"}
    )
    path = f"/api/name-forms/surnames/{rule['id']}"
    return Form(path, {"feminine": "овая"}, {"feminine": "ово"})


Make = Callable[[Member], Awaitable[Form]]
FORMS: dict[str, Make] = {
    "person": _person,
    "family": _family,
    "child": _child,
    "event": _event,
    "place": _place,
    "source": _source,
    "repository": _repository,
    "media": _media,
    "patronymic": _patronymic,
    "surname": _surname,
}
every_form = pytest.mark.parametrize("make", FORMS.values(), ids=FORMS.keys())


@every_form
async def test_the_second_save_is_refused_with_who_and_when(archive, stores, make: Make):
    alice, bob = archive
    form = await make(alice)
    opened = await form.open(alice)
    await bob.ok("PATCH", form.target, {**form.first, "seen_version": opened["version"]})
    newer = await form.open(alice)

    late = {**form.second, "seen_version": opened["version"]}
    status, code, params = await alice.refused("PATCH", form.target, late)
    assert (status, code) == (409, "record_changed")
    assert params == {
        "changed_by": await username(bob),
        "changed_by_you": False,
        "changed_at": newer["version"],
    }
    # Nothing of the refused save was written.
    assert await form.open(alice) == newer

    # With the newer version loaded the same change goes in.
    await alice.ok("PATCH", form.target, {**form.second, "seen_version": newer["version"]})
    status, _code, params = await bob.refused(
        "PATCH", form.target, {**form.first, "seen_version": newer["version"]}
    )
    assert (status, params["changed_by"]) == (409, await username(alice))


@every_form
async def test_a_client_without_a_version_saves_as_before(archive, stores, make: Make):
    alice, bob = archive
    form = await make(alice)
    await bob.ok("PATCH", form.target, form.first)
    await alice.ok("PATCH", form.target, form.second)


async def test_ones_own_save_on_another_device_is_said_to_be_ones_own(archive):
    alice, _bob = archive
    form = await _person(alice)
    opened = await form.open(alice)
    await alice.ok("PATCH", form.path, {**form.first, "seen_version": opened["version"]})
    status, _code, params = await alice.refused(
        "PATCH", form.path, {**form.second, "seen_version": opened["version"]}
    )
    assert (status, params["changed_by_you"]) == (409, True)


async def test_a_deleted_account_leaves_the_time_without_a_name(archive, api_database):
    alice, bob = archive
    form = await _person(alice)
    opened = await form.open(alice)
    await bob.ok("PATCH", form.path, form.first)
    bob_id = (await bob.ok("GET", "/api/auth/me"))["id"]
    async with api_database.session_factory() as db:
        await db.execute(delete(User).where(User.id == UUID(bob_id)))
        await db.commit()
    status, _code, params = await alice.refused(
        "PATCH", form.path, {**form.second, "seen_version": opened["version"]}
    )
    assert (status, params["changed_by"], params["changed_by_you"]) == (409, None, False)
    assert params["changed_at"]


# -- what a person's form shows, and what it does not -------------------------------


def _names(person: dict) -> list[dict]:
    keys = ("id", "type", "given", "surname")
    return [{key: row[key] for key in keys} for row in person["names"]]


async def test_a_name_added_meanwhile_survives_an_older_form(archive):
    alice, bob = archive
    source = await alice.ok("POST", "/api/sources", {"title": "Marriage register"})
    opened = await alice.person(name("Olena", "Kovalenko"))
    path = f"/api/people/{opened['id']}"
    married = name("Olena", "Shevchenko", type="married", citations=[{"source_id": source["id"]}])
    await bob.ok("PATCH", path, {"names": [*_names(opened), married]})

    corrected = [{**_names(opened)[0], "given": "Olena Mariia"}]
    status, code, _params = await alice.refused(
        "PATCH", path, {"names": corrected, "seen_version": opened["version"]}
    )
    assert (status, code) == (409, "record_changed")
    now = await alice.ok("GET", path)
    assert [row["surname"] for row in now["names"]] == ["Kovalenko", "Shevchenko"]
    assert len(now["names"][1]["citations"]) == 1


async def test_what_the_persons_form_does_not_show_refuses_nothing(archive, stores):
    alice, bob = archive
    opened = await alice.person(name("Olena", "Kovalenko"), birth=vital("1921"))
    person, path = opened["id"], f"/api/people/{opened['id']}"
    source = await alice.ok("POST", "/api/sources", {"title": "Metric book"})
    # An event, its date, a relative, a photo and a source for the person as a whole.
    await bob.ok(
        "POST",
        "/api/events",
        {"type": "burial", "participants": [{"person_id": person, "role": "principal"}]},
    )
    await bob.ok("PATCH", f"/api/events/{opened['birth']['event_id']}", {"date": {"text": "1922"}})
    child = {"names": [name("Ivan", "Kovalenko")]}
    await bob.ok("POST", f"{path}/relatives", {"relation": "child", "person": child})
    await upload(bob, image_bytes(), "olena.jpg", kind="photo", person_id=person)
    await bob.ok("POST", "/api/citations", {"source_id": source["id"], "person_id": person})
    now = await alice.ok("GET", path)
    assert now["updated_at"] > opened["updated_at"]

    saved = await alice.ok(
        "PATCH", path, {"biography": "Born in Lubny", "seen_version": opened["version"]}
    )
    assert saved["biography"] == "Born in Lubny"
    assert len(saved["events"]) == 2


async def test_a_source_added_to_a_name_is_a_change_of_the_person(archive):
    alice, bob = archive
    opened = await alice.person(name("Olena", "Kovalenko"))
    source = await alice.ok("POST", "/api/sources", {"title": "Metric book"})
    cited = {"source_id": source["id"], "person_name_id": opened["names"][0]["id"]}
    citation = await bob.ok("POST", "/api/citations", cited)
    late = {"biography": "x", "seen_version": opened["version"]}
    _status, code, params = await alice.refused("PATCH", f"/api/people/{opened['id']}", late)
    assert (code, params["changed_by"]) == ("record_changed", await username(bob))

    # The source deleted with its citations takes it off the name again.
    seen = (await alice.ok("GET", f"/api/people/{opened['id']}"))["version"]
    assert citation["id"]
    await bob.ok("DELETE", f"/api/sources/{source['id']}", with_citations="true")
    status, _code, _params = await alice.refused(
        "PATCH", f"/api/people/{opened['id']}", {"biography": "x", "seen_version": seen}
    )
    assert status == 409


# -- changes made by a merge or a deletion ---------------------------------------------


async def test_a_merge_is_a_change_by_whoever_merged(archive):
    alice, bob = archive
    kept = await alice.person(name("Ivan", "Bondar"))
    gone = await alice.person(name("Іван", "Бондар"))
    wife = await alice.person(name("Hanna", "Bondar"))
    family = await alice.ok(
        "POST", "/api/families", {"partner1_id": gone["id"], "partner2_id": wife["id"]}
    )
    event = await alice.ok(
        "POST",
        "/api/events",
        {"type": "burial", "participants": [{"person_id": gone["id"], "role": "principal"}]},
    )
    await bob.ok("POST", f"/api/people/{gone['id']}/merge", {"into": kept["id"]})
    who = await username(bob)
    for path, opened, change in (
        (f"/api/people/{kept['id']}", kept, {"names": _names(kept)}),
        (f"/api/families/{family['id']}", family, {"partner1_id": None}),
        (f"/api/events/{event['id']}", event, {"note": "x"}),
    ):
        status, code, params = await alice.refused(
            "PATCH", path, {**change, "seen_version": opened["version"]}
        )
        assert (status, code, params["changed_by"]) == (409, "record_changed", who), path


async def test_a_place_merge_changes_the_places_events_sources_and_photos_it_moves(archive, stores):
    alice, bob = archive

    async def place(label: str, **fields) -> dict:
        return await alice.ok(
            "POST", "/api/places", {"type": "settlement", "names": [{"name": label}], **fields}
        )

    kept, gone = await place("Velyki Sorochyntsi"), await place("Sorochyntsi")
    church = await place("Church", parents=[{"parent_id": gone["id"]}])
    person = await alice.person(name("Petro", "Kovalenko"))
    event = await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "baptism",
            "place_id": gone["id"],
            "participants": [{"person_id": person["id"], "role": "principal"}],
        },
    )
    source = await alice.ok("POST", "/api/sources", {"title": "Book", "place_id": gone["id"]})
    _status, item = await upload(alice, image_bytes(), "church.jpg", kind="photo")
    photo = await alice.ok("PATCH", f"/api/media/{item['id']}", {"place_id": gone["id"]})
    await bob.ok("POST", f"/api/places/{gone['id']}/merge", {"into": kept["id"]})
    for path, opened, change in (
        (f"/api/places/{kept['id']}", kept, {"note": "x"}),
        (f"/api/places/{church['id']}", church, {"note": "x"}),
        (f"/api/events/{event['id']}", event, {"note": "x"}),
        (f"/api/sources/{source['id']}", source, {"note": "x"}),
        (f"/api/media/{photo['id']}", photo, {"description": "x"}),
    ):
        status, _code, params = await alice.refused(
            "PATCH", path, {**change, "seen_version": opened["version"]}
        )
        assert (status, params["changed_by"]) == (409, await username(bob)), path


async def test_a_deleted_person_is_a_change_of_the_events_and_families_they_were_in(archive):
    alice, bob = archive
    petro, hanna = [await alice.person(name(given)) for given in ("Petro", "Hanna")]
    family = await alice.ok(
        "POST", "/api/families", {"partner1_id": petro["id"], "partner2_id": hanna["id"]}
    )
    event = await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "baptism",
            "participants": [
                {"person_id": petro["id"], "role": "principal"},
                {"person_id": hanna["id"], "role": "godparent"},
            ],
        },
    )
    await bob.ok("DELETE", f"/api/people/{hanna['id']}")
    for path, opened, change in (
        (f"/api/events/{event['id']}", event, {"note": "x"}),
        (f"/api/families/{family['id']}", family, {"kind": "married"}),
    ):
        status, _code, params = await alice.refused(
            "PATCH", path, {**change, "seen_version": opened["version"]}
        )
        assert (status, params["changed_by"]) == (409, await username(bob)), path


# -- at the same moment ------------------------------------------------------------------


@every_form
async def test_of_two_saves_at_the_same_moment_one_is_refused(
    postgres_database: str, stores, make: Make
):
    """PostgreSQL only: both saves carry the version both forms were opened with."""

    url = make_url(postgres_database).set(drivername="postgresql+asyncpg")
    async with database_bundle(url.render_as_string(hide_password=False)) as database:
        alice, bob = await two_members(database)
        form = await make(alice)
        for _round in range(5):
            seen = (await form.open(alice))["version"]
            answers = await asyncio.gather(
                alice.call("PATCH", form.target, {**form.first, "seen_version": seen}),
                bob.call("PATCH", form.target, {**form.first, "seen_version": seen}),
            )
            assert sorted(status for status, _body, _cookies in answers) == [200, 409]
