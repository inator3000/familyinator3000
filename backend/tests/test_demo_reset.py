"""The public demo's reset (``python -m scripts.demo_reset``): what a visitor
finds after it, that it runs again to the same data, and that it never
touches an instance that is not a demo."""

from __future__ import annotations

import json

import pytest

from app import config
from scripts import demo_reset
from scripts.demo_reset import DemoResetRefused, reset
from tests.app_http import app_request
from tests.family_support import Member, member

SEED = json.loads(demo_reset.SEED_PATH.read_text(encoding="utf-8"))


@pytest.fixture
def demo_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "FAMILY_DEMO", True)


async def _visitor() -> Member:
    status, body, _cookies = await app_request(
        "POST",
        "/api/auth/login",
        payload={"username": "demo", "password": "familyinator3000"},
        client_host="visitor",
    )
    assert status == 200, body
    return Member(token=body["access_token"], host="visitor")


async def _in_archive(visitor: Member, name: str = SEED["archives"][0]["name"]) -> Member:
    me = await visitor.ok("GET", "/api/auth/me")
    archive = next(one for one in me["workspaces"] if one["name"] == name)
    return Member(token=visitor.token, host=visitor.host, workspace=archive["id"])


@pytest.mark.asyncio
async def test_a_visitor_finds_both_archives_with_their_home_person(
    api_database, stores, demo_on: None
) -> None:
    store, _archives = stores
    counts = await reset(store=store, sessions=api_database.session_factory)
    people = sum(len(one["people"]) for one in SEED["archives"])
    assert counts["archives"] == 2 and counts["people"] == people

    visitor = await _visitor()
    me = await visitor.ok("GET", "/api/auth/me")
    assert me["is_admin"] is False
    names = {one["name"]: one["id"] for one in me["workspaces"]}
    assert set(names) == {"Косачі й Драгоманови", "Roosevelt family"}
    # The reset named and added them; a visitor may not.
    for method, path in (
        ("POST", "/api/workspaces"),
        ("PATCH", f"/api/workspaces/{names['Roosevelt family']}"),
    ):
        status, _body, _cookies = await visitor.call(method, path, {"name": "Mine"})
        assert status == 403

    kosach = Member(token=visitor.token, host=visitor.host, workspace=names["Косачі й Драгоманови"])
    home = await kosach.ok("GET", "/api/me/home-person")
    lesia = await kosach.ok("GET", f"/api/people/{home['person']['id']}")
    assert lesia["display_name"].startswith("Лариса Петрівна Косач")
    assert {one["display"] for one in lesia["other_names"] if one["type"] == "also_known_as"} >= {
        "Леся Українка"
    }
    assert lesia["birth"]["date"]["calendar"] == "julian"
    assert (await kosach.ok("GET", "/api/name-settings"))["patronymics"] is True
    # Her birthplace's names over time: Zviahel, Novohrad-Volynskyi, Zviahel again.
    zviahel = await kosach.ok("GET", f"/api/places/{lesia['birth']['place']['id']}")
    assert [one["name"] for one in zviahel["names"] if one.get("lang") == "uk"][:3] == [
        "Звягель",
        "Новоград-Волинський",
        "Звягель",
    ]
    assert zviahel["parents"], "it lay in jurisdictions over time"
    assert lesia["sources"], "her facts cite her Wikidata item"

    roosevelts = Member(token=visitor.token, host=visitor.host, workspace=names["Roosevelt family"])
    home = await roosevelts.ok("GET", "/api/me/home-person")
    eleanor = await roosevelts.ok("GET", f"/api/people/{home['person']['id']}")
    assert eleanor["call_name"] == "Eleanor"
    assert (await roosevelts.ok("GET", "/api/name-settings"))["patronymics"] is False
    everyone = await roosevelts.ok("GET", "/api/people", limit=100)
    shown = {one["display_name"] for one in everyone["items"]}
    assert {"Theodore Roosevelt Sr.", "Theodore Roosevelt Jr.", "Theodore Roosevelt III"} <= shown


@pytest.mark.asyncio
async def test_a_visitor_lands_on_the_roosevelts_with_each_archive_in_its_own_relation_words(
    api_database, stores, demo_on: None
) -> None:
    store, _archives = stores
    await reset(store=store, sessions=api_database.session_factory)

    visitor = await _visitor()
    me = await visitor.ok("GET", "/api/auth/me")
    names = {one["id"]: one["name"] for one in me["workspaces"]}
    # The archive a fresh sign-in opens; the other one stays in the switcher.
    assert names[me["default_workspace_id"]] == "Roosevelt family"
    assert "Косачі й Драгоманови" in names.values()

    async def words_for_close_family(archive: str) -> set[str]:
        inside = Member(
            token=visitor.token,
            host=visitor.host,
            workspace=next(id_ for id_, name in names.items() if name == archive),
        )
        home = (await inside.ok("GET", "/api/me/home-person"))["person"]["id"]
        close = await inside.ok("GET", "/api/people", close="true", limit=100)
        words = set()
        for one in close["items"]:
            if one["id"] == home:
                continue
            path = await inside.ok("GET", "/api/tree/path", **{"from": home, "to": one["id"]})
            words.add(path["kinship"]["name"])
        return words

    # The tree names Eleanor's family in English and Lesia's in Ukrainian.
    assert {"mother", "father"} <= await words_for_close_family("Roosevelt family")
    assert {"мати", "батько"} <= await words_for_close_family("Косачі й Драгоманови")


@pytest.mark.asyncio
async def test_it_runs_again_to_the_same_data_and_signs_everyone_out(
    api_database, stores, demo_on: None
) -> None:
    store, _archives = stores
    await reset(store=store, sessions=api_database.session_factory)
    before = await _in_archive(await _visitor())
    first = await before.ok("GET", "/api/people")
    # A visitor's changes go with the next reset.
    await before.ok("DELETE", f"/api/people/{first['items'][0]['id']}")
    await reset(store=store, sessions=api_database.session_factory)
    status, _body, _cookies = await before.call("GET", "/api/people")
    assert status == 401
    after = await _in_archive(await _visitor())
    again = await after.ok("GET", "/api/people")
    assert [one["display_name"] for one in again["items"]] == [
        one["display_name"] for one in first["items"]
    ]


@pytest.mark.asyncio
async def test_it_refuses_an_instance_that_is_not_a_demo(api_database, stores) -> None:
    store, _archives = stores
    someone = await member(api_database, "someone")
    with pytest.raises(DemoResetRefused, match="FAMILY_DEMO"):
        await reset(store=store, sessions=api_database.session_factory)
    assert (await someone.ok("GET", "/api/auth/me"))["username"].startswith("someone")


@pytest.mark.asyncio
async def test_it_refuses_a_database_with_other_accounts(
    api_database, stores, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, _archives = stores
    someone = await member(api_database, "someone")
    await someone.person({"type": "birth", "given": "Olena", "surname": "Kovalenko"})
    monkeypatch.setattr(config, "FAMILY_DEMO", True)
    with pytest.raises(DemoResetRefused, match="besides 'demo'"):
        await reset(store=store, sessions=api_database.session_factory)
    assert (await someone.ok("GET", "/api/people"))["total"] == 1


def test_the_seed_holds_only_the_dead_born_by_1920() -> None:
    for archive in SEED["archives"]:
        for person in archive["people"]:
            kinds = {event["type"]: event for event in person["events"]}
            assert "death" in kinds and kinds["death"].get("date"), person["key"]
            born = kinds["birth"]["date"].replace("@#DJULIAN@ ", "").split()[-1]
            assert int(born) <= 1920, person["key"]
            assert SEED["wikidata"][person["key"]], "pinned to a revision"
