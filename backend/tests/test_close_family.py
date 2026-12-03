"""Close family: each member's own list of people in an archive (``/api/me/close-family``),
the People and Upcoming filters on it, and what a merge, an import undo and the GEDCOM
export do with it."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

import pytest

from app.application import clock
from db.models import WorkspaceMembership
from tests.family_support import Member, member, name, vital
from tests.gedcom_roundtrip import export, without_header_time
from tests.gedcom_support import imported, lines, run_worker

pytestmark = pytest.mark.asyncio


@pytest.fixture
def instant(monkeypatch) -> list[datetime]:
    frozen = [datetime(2026, 12, 3, 12, 0, tzinfo=UTC)]
    monkeypatch.setattr(clock, "now", lambda: frozen[0])
    return frozen


async def join(api_database, alice: Member, bob: Member, role: str = "viewer") -> Member:
    """Bob as a member of Alice's archive, acting in it."""

    space = (await alice.ok("GET", "/api/auth/me"))["default_workspace_id"]
    bob_id = (await bob.ok("GET", "/api/auth/me"))["id"]
    async with api_database.session_factory() as db:
        db.add(WorkspaceMembership(workspace_id=UUID(space), user_id=UUID(bob_id), role=role))
        await db.commit()
    return replace(bob, workspace=space)


async def union(alice: Member, one: dict | None, two: dict | None, children=()) -> str:
    body = await alice.ok(
        "POST",
        "/api/families",
        {
            "partner1_id": one["id"] if one else None,
            "partner2_id": two["id"] if two else None,
            "children": [{"person_id": child["id"]} for child in children],
        },
    )
    return body["id"]


async def close_ids(who: Member) -> list[str]:
    return [item["id"] for item in (await who.ok("GET", "/api/me/close-family"))["items"]]


async def people_ids(who: Member, **query) -> set[str]:
    page = await who.ok("GET", "/api/people", limit=200, **query)
    return {item["id"] for item in page["items"]}


async def test_two_members_of_one_archive_keep_their_own_lists(api_database, instant):
    alice = await member(api_database, "alice")
    bob = await join(api_database, alice, await member(api_database, "bob"))
    olena = await alice.person(name("Olena", "Kovalenko"), sex="female", birth=vital("5 DEC 1988"))
    petro = await alice.person(name("Petro", "Kovalenko"), sex="male", birth=vital("9 DEC 1960"))
    hanna = await alice.person(name("Hanna", "Kovalenko"), sex="female", birth=vital("20 DEC 1962"))
    parents = await union(alice, petro, hanna)

    await alice.ok("POST", "/api/me/close-family", {"person_ids": [olena["id"], petro["id"]]})
    # A viewer keeps a list too; adding twice keeps one row.
    await bob.ok("POST", "/api/me/close-family", {"person_ids": [hanna["id"], hanna["id"]]})

    assert await close_ids(alice) == [olena["id"], petro["id"]]
    assert await close_ids(bob) == [hanna["id"]]

    # People: each sees their own hearts and their own filter.
    assert await people_ids(alice, close="true") == {olena["id"], petro["id"]}
    assert await people_ids(bob, close="true") == {hanna["id"]}
    assert await people_ids(bob, close="false") == {olena["id"], petro["id"]}
    rows = (await bob.ok("GET", "/api/people"))["items"]
    assert {row["id"]: row["close"] for row in rows} == {
        olena["id"]: False,
        petro["id"]: False,
        hanna["id"]: True,
    }

    # Upcoming: Alice's Close family has Olena's and Petro's birthdays and Petro's wedding
    # (one partner is enough); Bob's has Hanna's birthday and the same wedding.
    await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "marriage",
            "date": {"text": "15 DEC 1985"},
            "participants": [{"family_id": parents}],
        },
    )

    def dated(page: dict) -> set[tuple[str, tuple[str, ...]]]:
        return {
            (item["kind"], tuple(sorted(p["id"] for p in item["people"]))) for item in page["items"]
        }

    pair = tuple(sorted((petro["id"], hanna["id"])))
    assert dated(await alice.ok("GET", "/api/upcoming", days=30, close="true")) == {
        ("birthday", (olena["id"],)),
        ("birthday", (petro["id"],)),
        ("anniversary", pair),
    }
    assert dated(await bob.ok("GET", "/api/upcoming", days=30, close="true")) == {
        ("birthday", (hanna["id"],)),
        ("anniversary", pair),
    }
    everyone = await bob.ok("GET", "/api/upcoming", days=30)
    assert len(everyone["items"]) == 4

    # Bob taking Petro out touches only Bob's list (Petro was never in it).
    await bob.ok("DELETE", f"/api/me/close-family/{petro['id']}")
    assert await close_ids(alice) == [olena["id"], petro["id"]]
    await alice.ok("DELETE", f"/api/me/close-family/{petro['id']}")
    assert await close_ids(alice) == [olena["id"]]
    assert await close_ids(bob) == [hanna["id"]]


async def test_a_person_of_another_archive_is_not_found(api_database):
    alice = await member(api_database, "alice")
    carol = await member(api_database, "carol")
    theirs = await carol.person(name("Ostap", "Bondar"), sex="male")

    status, code, _params = await alice.refused(
        "POST", "/api/me/close-family", {"person_ids": [theirs["id"]]}
    )
    assert (status, code) == (404, "person.not_found")
    assert await close_ids(carol) == []


async def test_a_merge_moves_every_members_rows_to_the_person_who_stays(api_database):
    alice = await member(api_database, "alice")
    bob = await join(api_database, alice, await member(api_database, "bob"), role="editor")
    kept = await alice.person(name("Mykola", "Petrenko"), sex="male", birth=vital("1950"))
    twin = await alice.person(name("Mykola", "Petrenko"), sex="male", birth=vital("1950"))
    await alice.ok("POST", "/api/me/close-family", {"person_ids": [kept["id"], twin["id"]]})
    await bob.ok("POST", "/api/me/close-family", {"person_ids": [twin["id"]]})

    await alice.ok("POST", f"/api/people/{twin['id']}/merge", {"into": kept["id"]})

    assert await close_ids(alice) == [kept["id"]]
    assert await close_ids(bob) == [kept["id"]]


FAMILY_GED = lines(
    "0 @I1@ INDI",
    "1 NAME Ivan /Shevchuk/",
    "1 SEX M",
    "0 @I2@ INDI",
    "1 NAME Oksana /Shevchuk/",
    "1 SEX F",
)


async def test_an_import_undo_takes_its_peoples_rows_and_is_never_blocked(
    owner, api_database, stores
):
    done = await imported(owner, api_database, stores, FAMILY_GED.encode())
    ivan = next(p for p in (await owner.ok("GET", "/api/people"))["items"] if p["given"] == "Ivan")
    mine = await owner.person(name("Olha", "Bilyk"), sex="female")
    await owner.ok("POST", "/api/me/close-family", {"person_ids": [ivan["id"], mine["id"]]})

    preview = await owner.ok("GET", f"/api/imports/{done['id']}/undo")
    assert preview["person"] == 2
    await owner.ok("POST", f"/api/imports/{done['id']}/undo")
    await run_worker(api_database, stores[1], stores[0])

    assert (await owner.ok("GET", f"/api/imports/{done['id']}"))["status"] == "undone"
    assert await close_ids(owner) == [mine["id"]]


async def test_the_gedcom_export_does_not_carry_close_family(owner):
    olena = await owner.person(name("Olena", "Kovalenko"), sex="female")
    await owner.person(name("Petro", "Kovalenko"), sex="male")
    before = without_header_time((await export(owner)).decode("utf-8"))
    await owner.ok("POST", "/api/me/close-family", {"person_ids": [olena["id"]]})

    assert without_header_time((await export(owner)).decode("utf-8")) == before


async def test_suggestions_are_the_home_persons_nearest_not_yet_in_the_list(api_database):
    alice = await member(api_database, "alice")
    bob = await join(api_database, alice, await member(api_database, "bob"))

    async def person(given: str, surname: str, sex: str) -> dict:
        return await alice.person(name(given, surname), sex=sex)

    olena = await person("Olena", "Kovalenko", "female")
    petro = await person("Petro", "Kovalenko", "male")
    hanna = await person("Hanna", "Kovalenko", "female")
    vira = await person("Vira", "Lysenko", "female")
    iryna = await person("Iryna", "Kovalenko", "female")
    andrii = await person("Andrii", "Kovalenko", "male")
    ivan = await person("Ivan", "Kovalenko", "male")
    mariia = await person("Mariia", "Kovalenko", "female")
    stepan = await person("Stepan", "Kovalenko", "male")
    taras = await person("Taras", "Melnyk", "male")
    dmytro = await person("Dmytro", "Melnyk", "male")
    sofiia = await person("Sofiia", "Melnyk", "female")
    maks = await person("Maks", "Melnyk", "male")
    stranger = await person("Zinaida", "Prykhodko", "female")
    await union(alice, petro, hanna, [olena, andrii])
    await union(alice, petro, vira, [iryna])  # a half-sister
    await union(alice, ivan, mariia, [petro, stepan])  # grandparents; an uncle
    await union(alice, taras, olena, [sofiia])
    await union(alice, dmytro, None, [taras])  # father-in-law
    await union(alice, None, sofiia, [maks])  # a grandson

    # No Home person: nothing to suggest.
    empty = await alice.ok("GET", "/api/me/close-family/suggestions")
    assert empty == {"home": None, "items": []}

    await alice.ok("PUT", "/api/me/home-person", {"person_id": olena["id"]})
    await alice.ok("POST", "/api/me/close-family", {"person_ids": [hanna["id"]]})
    found = await alice.ok("GET", "/api/me/close-family/suggestions")

    assert found["home"]["id"] == olena["id"]
    relation = {item["person"]["id"]: item["relation"] for item in found["items"]}
    # Parents, partners, children, siblings, grandparents, grandchildren; Hanna is in
    # the list already. Not the uncle, the father-in-law, Vira or a stranger.
    assert [item["person"]["id"] for item in found["items"]] == [
        petro["id"],
        taras["id"],
        sofiia["id"],
        andrii["id"],
        iryna["id"],
        ivan["id"],
        mariia["id"],
        maks["id"],
    ]
    assert relation[petro["id"]] == "father"
    assert relation[taras["id"]] == "partner"
    assert relation[iryna["id"]] == "half-sister"
    assert relation[maks["id"]] == "grandson"
    for nobody in (stepan, dmytro, vira, stranger):
        assert nobody["id"] not in relation
    # Suggesting adds nothing.
    assert await close_ids(alice) == [hanna["id"]]

    # Bob, in the same archive with no Home person of his own, gets none of Alice's.
    assert await bob.ok("GET", "/api/me/close-family/suggestions") == {"home": None, "items": []}


async def test_suggestions_name_the_relation_in_the_members_relation_language(api_database):
    alice = await member(api_database, "alice")
    olena = await alice.person(name("Olena", "Kovalenko"), sex="female")
    petro = await alice.person(name("Petro", "Kovalenko"), sex="male")
    maks = await alice.person(name("Maks", "Melnyk"), sex="male")
    sofiia = await alice.person(name("Sofiia", "Melnyk"), sex="female")
    await union(alice, petro, None, [olena])
    await union(alice, None, olena, [sofiia])
    await union(alice, None, sofiia, [maks])
    await alice.ok("PUT", "/api/me/home-person", {"person_id": olena["id"]})

    def named(found: dict) -> dict[str, str]:
        return {item["person"]["id"]: item["relation"] for item in found["items"]}

    english = named(await alice.ok("GET", "/api/me/close-family/suggestions"))
    assert (english[petro["id"]], english[maks["id"]]) == ("father", "grandson")

    # The same words as on the tree and the path.
    await alice.ok("PATCH", "/api/me/tree-settings", {"relation_language": "uk"})
    ukrainian = named(await alice.ok("GET", "/api/me/close-family/suggestions"))
    assert (ukrainian[petro["id"]], ukrainian[maks["id"]]) == ("батько", "онук")


async def test_a_cursor_of_the_close_family_list_is_refused_by_the_whole_list(
    api_database, instant
):
    alice = await member(api_database, "alice")
    olena = await alice.person(name("Olena", "Kovalenko"), sex="female", birth=vital("5 DEC 1988"))
    petro = await alice.person(name("Petro", "Kovalenko"), sex="male", birth=vital("9 DEC 1960"))
    await alice.person(name("Hanna", "Kovalenko"), sex="female", birth=vital("20 DEC 1962"))
    await alice.ok("POST", "/api/me/close-family", {"person_ids": [olena["id"], petro["id"]]})

    # People: the close list's cursor would skip rows of the whole list.
    page = await alice.ok("GET", "/api/people", close="true", limit=1)
    assert page["has_more"]
    status, _code, _params = await alice.refused(
        "GET", "/api/people", limit=1, cursor=page["next_cursor"]
    )
    assert status == 400

    # Upcoming: the same for the dates.
    dates = await alice.ok("GET", "/api/upcoming", days=30, close="true", limit=1)
    assert dates["has_more"]
    status, _code, _params = await alice.refused(
        "GET", "/api/upcoming", days=30, limit=1, cursor=dates["next_cursor"]
    )
    assert status == 400
