"""The tree's relation language (``relation_language`` in the tree settings): the
relation names of ``GET /api/tree`` and ``GET /api/tree/path`` in English or in
Ukrainian; nothing else in the answers changes."""

from __future__ import annotations

import pytest

from tests.family_support import member
from tests.test_tree_kinship_api import FROM_ANDRII, kinship_by_person, kovalenko_with_stranger

pytestmark = pytest.mark.asyncio

# The wider Kovalenko family seen from Andrii, in Ukrainian.
FROM_ANDRII_UK = {
    "petro_m": "батько",
    "natalia": "мати",
    "oksana": "сестра",
    "iryna": "єдинокровна сестра",
    "maksym": "єдиноутробний брат",
    "mykola": "дід",
    "olha": "тітка",
    "ivan_sh": "прадід",
    "pavlo": "двоюрідний дід",
    "fedir": "прапрадід",
    "lidiia": "неповнорідна двоюрідна баба",
    "roman": "неповнорідний двоюрідний дядько",
    "taras": "троюрідний дід",
    "zoia": "троюрідна тітка",
    "liudmyla": "мачуха",
    "oleh": "вітчим",
    "serhii": "дядько",
    "motria": "двоюрідна прабаба",
    "ihor": "партнер неповнорідної двоюрідної баби",
    "vira": "партнерка діда",
}


async def test_the_relation_language_is_english_by_default_and_saved_on_its_own(api_database):
    alice = await member(api_database, "alice")
    settings = await alice.ok("GET", "/api/me/tree-settings")
    assert settings["relation_language"] == "en"

    saved = await alice.ok("PATCH", "/api/me/tree-settings", {"relation_language": "uk"})
    assert saved == {**settings, "relation_language": "uk"}
    assert await alice.ok("GET", "/api/me/tree-settings") == saved
    # Another setting leaves it alone.
    saved = await alice.ok("PATCH", "/api/me/tree-settings", {"minimap": False})
    assert saved["relation_language"] == "uk"

    for wrong in ("ru", "UK", "", 1, ["uk"]):
        status, _code, _params = await alice.refused(
            "PATCH", "/api/me/tree-settings", {"relation_language": wrong}
        )
        assert status == 422, wrong
    assert (await alice.ok("GET", "/api/me/tree-settings"))["relation_language"] == "uk"

    # It is the member's own.
    bob = await member(api_database, "bob")
    assert (await bob.ok("GET", "/api/me/tree-settings"))["relation_language"] == "en"


async def test_the_tree_names_relatives_in_the_members_language(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko_with_stranger(alice)
    await alice.ok("PUT", "/api/me/home-person", {"person_id": family["andrii"]})
    english = await alice.ok("GET", "/api/tree", focus=family["mykola"], mode="all")

    await alice.ok("PATCH", "/api/me/tree-settings", {"relation_language": "uk"})
    ukrainian = await alice.ok("GET", "/api/tree", focus=family["mykola"], mode="all")
    found = kinship_by_person(ukrainian)
    for key, (_english, coefficient) in FROM_ANDRII.items():
        assert found[family[key]] == {
            "name": FROM_ANDRII_UK[key],
            "coefficient": coefficient,
            "blood": coefficient is not None,
        }, key
    # Only the names differ.
    for tree in (english, ukrainian):
        for person in tree["people"]:
            if person["kinship"]:
                person["kinship"]["name"] = ""
    assert ukrainian == english

    await alice.ok("PATCH", "/api/me/tree-settings", {"relation_language": "en"})
    again = kinship_by_person(
        await alice.ok("GET", "/api/tree", focus=family["mykola"], mode="all")
    )
    for key, (name, _coefficient) in FROM_ANDRII.items():
        assert again[family[key]]["name"] == name, key


async def test_the_path_is_named_in_the_members_language(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko_with_stranger(alice)
    query = {"from": family["petro_m"], "to": family["zoia"]}
    english = await alice.ok("GET", "/api/tree/path", **query)
    assert english["kinship"]["name"] == "second cousin"

    await alice.ok("PATCH", "/api/me/tree-settings", {"relation_language": "uk"})
    ukrainian = await alice.ok("GET", "/api/tree/path", **query)
    assert ukrainian["kinship"] == {**english["kinship"], "name": "троюрідна сестра"}
    assert {**ukrainian, "kinship": None} == {**english, "kinship": None}
    in_law = await alice.ok(
        "GET", "/api/tree/path", **{"from": family["andrii"], "to": family["vira"]}
    )
    assert in_law["kinship"]["name"] == "партнерка діда"


async def test_a_request_can_name_its_language_over_the_setting(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko_with_stranger(alice)
    await alice.ok("PUT", "/api/me/home-person", {"person_id": family["andrii"]})
    query = {"focus": family["mykola"], "mode": "all"}

    found = kinship_by_person(await alice.ok("GET", "/api/tree", **query, relation_language="uk"))
    assert found[family["pavlo"]]["name"] == "двоюрідний дід"
    path = await alice.ok(
        "GET",
        "/api/tree/path",
        relation_language="uk",
        **{"from": family["andrii"], "to": family["pavlo"]},
    )
    assert path["kinship"]["name"] == "двоюрідний дід"

    await alice.ok("PATCH", "/api/me/tree-settings", {"relation_language": "uk"})
    found = kinship_by_person(await alice.ok("GET", "/api/tree", **query, relation_language="en"))
    assert found[family["pavlo"]]["name"] == "great-uncle"
    path = await alice.ok(
        "GET",
        "/api/tree/path",
        relation_language="en",
        **{"from": family["andrii"], "to": family["pavlo"]},
    )
    assert path["kinship"]["name"] == "great-uncle"
    # Asking does not change the setting.
    assert (await alice.ok("GET", "/api/me/tree-settings"))["relation_language"] == "uk"

    for endpoint, params in (
        ("/api/tree", query),
        ("/api/tree/path", {"from": family["andrii"], "to": family["pavlo"]}),
    ):
        status, _code, _params = await alice.refused(
            "GET", endpoint, **params, relation_language="ru"
        )
        assert status == 422, endpoint
