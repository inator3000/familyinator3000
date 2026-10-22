"""A family of unknown kind with a Marriage event counts as married wherever it is shown
(Misaka 19088: an undated marriage drew a single line): the tree's family ``kind`` (the
double line), the relation names (wife, not partner) and the person page's relatives.
An explicit ``partners`` stays partners, and the stored kind never changes."""

from __future__ import annotations

import pytest

from tests.family_support import member, name

pytestmark = pytest.mark.asyncio


async def _couples(alice) -> dict[str, str]:
    """Тарас and four partners: an undated Marriage event on an ``unknown`` family (their
    daughter Леся), the same with a divorce, an ``unknown`` family without one (their son
    Марко, Оксана's, Галина's and Зоя's stepson) and ``partners`` with one."""

    ids: dict[str, str] = {}
    for key, given, sex in (
        ("taras", "Тарас", "male"),
        ("oksana", "Оксана", "female"),
        ("halyna", "Галина", "female"),
        ("iryna", "Ірина", "female"),
        ("zoia", "Зоя", "female"),
        ("lesia", "Леся", "female"),
        ("marko", "Марко", "male"),
    ):
        ids[key] = (await alice.person(name(given, "Мельник"), sex=sex))["id"]
    for key, kind, events, children in (
        ("oksana", "unknown", ("marriage",), ["lesia"]),
        ("halyna", "unknown", ("marriage", "divorce"), []),
        ("iryna", "unknown", (), ["marko"]),
        ("zoia", "partners", ("marriage",), []),
    ):
        family = await alice.ok(
            "POST",
            "/api/families",
            {
                "partner1_id": ids["taras"],
                "partner2_id": ids[key],
                "kind": kind,
                "children": [{"person_id": ids[child]} for child in children],
            },
        )
        ids[f"{key}.family"] = family["id"]
        for event_type in events:
            # No date: the person page reads "no date · Marriage with …".
            await alice.ok(
                "POST",
                "/api/events",
                {"type": event_type, "participants": [{"family_id": family["id"]}]},
            )
    await alice.ok("PUT", "/api/me/home-person", {"person_id": ids["taras"]})
    return ids


async def test_an_undated_marriage_makes_an_unknown_family_married_on_the_tree(api_database):
    alice = await member(api_database, "alice")
    ids = await _couples(alice)

    tree = await alice.ok("GET", "/api/tree", focus=ids["taras"], mode="all")
    families = {family["id"]: family for family in tree["families"]}
    oksana = families[ids["oksana.family"]]
    assert (oksana["kind"], oksana["marriage"], oksana["ended"]) == ("married", None, False)
    halyna = families[ids["halyna.family"]]
    # An ended marriage still reads ended (the dashed line).
    assert (halyna["kind"], halyna["ended"]) == ("married", True)
    assert families[ids["iryna.family"]]["kind"] == "unknown"
    assert families[ids["zoia.family"]]["kind"] == "partners"

    names = {p["id"]: p["kinship"]["name"] for p in tree["people"] if p["kinship"]}
    assert names[ids["oksana"]] == "wife"
    assert names[ids["halyna"]] == "ex-wife"
    assert names[ids["iryna"]] == "partner"
    assert names[ids["zoia"]] == "partner"

    path = await alice.ok("GET", "/api/tree/path", **{"from": ids["taras"], "to": ids["oksana"]})
    assert path["kinship"]["name"] == "wife"

    await alice.ok("PATCH", "/api/me/tree-settings", {"relation_language": "uk"})
    tree = await alice.ok("GET", "/api/tree", focus=ids["taras"], mode="all")
    names = {p["id"]: p["kinship"]["name"] for p in tree["people"] if p["kinship"]}
    assert names[ids["oksana"]] == "дружина"
    assert names[ids["iryna"]] == "партнерка"
    assert names[ids["zoia"]] == "партнерка"


async def test_the_person_page_reads_the_same_kind_and_the_stored_kind_stays(api_database):
    alice = await member(api_database, "alice")
    ids = await _couples(alice)

    page = await alice.ok("GET", f"/api/people/{ids['taras']}")
    kinds = {family["partner"]["id"]: family["kind"] for family in page["relatives"]["families"]}
    assert kinds == {
        ids["oksana"]: "married",
        ids["halyna"]: "married",
        ids["iryna"]: "unknown",
        ids["zoia"]: "partners",
    }

    # A child's parents and step-parents read it too ("Тарас's wife", not "partner").
    lesia = await alice.ok("GET", f"/api/people/{ids['lesia']}")
    assert [family["kind"] for family in lesia["relatives"]["parents"]] == ["married"]
    marko = await alice.ok("GET", f"/api/people/{ids['marko']}")
    assert [family["kind"] for family in marko["relatives"]["parents"]] == ["unknown"]
    steps = {
        step["person"]["id"]: (step["kind"], step["ended"])
        for step in marko["relatives"]["step_parents"]
    }
    assert steps == {
        ids["oksana"]: ("married", False),
        ids["halyna"]: ("married", True),
        ids["zoia"]: ("partners", False),
    }

    # The family itself (the Edit family form) keeps the stored kind.
    family = await alice.ok("GET", f"/api/families/{ids['oksana.family']}")
    assert family["kind"] == "unknown"
