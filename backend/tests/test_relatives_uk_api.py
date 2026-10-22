"""The person page names each relative in Ukrainian too, for the tree panel's Relatives
rows when the tree's Relation names are Українська: by sex, line and link, with the
words the tree's cards use."""

from __future__ import annotations

import pytest

from tests.family_support import member, name

pytestmark = pytest.mark.asyncio


async def _person(alice, given: str, sex: str) -> str:
    return (await alice.person(name(given, "Hnatiuk"), sex=sex))["id"]


async def _family(alice) -> dict[str, str]:
    """Ivan's son Petro (his mother unknown); Ivan's wife Oksana, her son Lev by her
    partner Bohdan; Ivan and Oksana's daughter Marta and their adopted son Yurii."""

    people = {
        key: await _person(alice, key.capitalize(), sex)
        for key, sex in (
            ("ivan", "male"),
            ("petro", "male"),
            ("oksana", "female"),
            ("lev", "male"),
            ("bohdan", "male"),
            ("marta", "female"),
            ("yurii", "male"),
        )
    }
    await alice.ok(
        "POST",
        f"/api/people/{people['ivan']}/relatives",
        {"relation": "child", "person_id": people["petro"]},
    )
    couple = await alice.ok(
        "POST",
        f"/api/people/{people['ivan']}/relatives",
        {"relation": "partner", "person_id": people["oksana"]},
    )
    family = couple["family"]["id"]
    await alice.ok("PATCH", f"/api/families/{family}", {"kind": "married"})
    await alice.ok("POST", f"/api/families/{family}/children", {"person_id": people["marta"]})
    await alice.ok(
        "POST",
        f"/api/families/{family}/children",
        {"person_id": people["yurii"], "relation1": "adopted", "relation2": "adopted"},
    )
    await alice.ok(
        "POST",
        "/api/families",
        {
            "partner1_id": people["bohdan"],
            "partner2_id": people["oksana"],
            "children": [{"person_id": people["lev"]}],
        },
    )
    return people


def _roles(page: dict) -> dict[str, str]:
    """Each relative's given name → their Ukrainian role (and link, for step rows)."""

    relatives = page["relatives"]
    found: dict[str, str] = {}

    def put(person: dict, role: str) -> None:
        found[person["given"]] = role

    for family in relatives["parents"]:
        for parent in family["parents"]:
            put(parent["person"], parent["role_uk"])
    for step in relatives["step_parents"]:
        put(step["person"], f"{step['role_uk']} · {step['link_uk']}")
    for family in relatives["families"]:
        if family["partner"]:
            put(family["partner"], family["partner_role_uk"])
        for child in family["children"]:
            put(child["person"], child["role_uk"])
        for child in family["stepchildren"]:
            put(child["person"], f"{child['role_uk']} · {child['link_uk']}")
    for sibling in relatives["siblings"]:
        put(sibling["person"], sibling["role_uk"])
    return found


async def test_each_relative_is_named_in_ukrainian_by_sex_line_and_link(api_database):
    alice = await member(api_database, "alice")
    people = await _family(alice)

    petro = await alice.ok("GET", f"/api/people/{people['petro']}")
    assert _roles(petro) == {
        "Ivan": "батько",
        "Oksana": "мачуха · дружина батька",
        "Marta": "єдинокровна сестра",
        "Yurii": "названий брат",
        "Lev": "зведений брат",
    }
    oksana = await alice.ok("GET", f"/api/people/{people['oksana']}")
    assert _roles(oksana) == {
        "Ivan": "чоловік",
        "Marta": "донька",
        "Yurii": "усиновлений син",
        "Bohdan": "партнер",
        "Lev": "син",
        "Petro": "пасинок · син чоловіка",
    }
    yurii = await alice.ok("GET", f"/api/people/{people['yurii']}")
    assert _roles(yurii) == {
        "Ivan": "усиновлювач",
        "Oksana": "усиновлювачка",
        "Bohdan": "вітчим · партнер матері",
        "Marta": "названа сестра",
        "Petro": "названий брат",
        "Lev": "названий брат",
    }
    # A half-sibling through the mother.
    marta = await alice.ok("GET", f"/api/people/{people['marta']}")
    assert _roles(marta)["Lev"] == "єдиноутробний брат"


async def test_the_words_follow_the_shown_kind_and_an_ended_link(api_database):
    """A family of kind unknown with an undated Marriage is shown married (#71): its partner
    is дружина, as on the card, and a step-parent from it is дружина батька; after a divorce
    the step-parent's and the stepchild's links say колишня, the partner row does not (as in
    English, where the family's dates say it)."""

    alice = await member(api_database, "alice")
    people = {
        key: await _person(alice, key.capitalize(), sex)
        for key, sex in (
            ("taras", "male"),
            ("oksana", "female"),
            ("halyna", "female"),
            ("iryna", "female"),
            ("marko", "male"),
            ("bohdan", "male"),
            ("lev", "male"),
        )
    }
    for partner, events, children in (
        ("oksana", ("marriage",), []),
        ("halyna", ("marriage", "divorce"), []),
        ("iryna", (), ["marko"]),
    ):
        family = await alice.ok(
            "POST",
            "/api/families",
            {
                "partner1_id": people["taras"],
                "partner2_id": people[partner],
                "kind": "unknown",
                "children": [{"person_id": people[child]} for child in children],
            },
        )
        for event_type in events:
            await alice.ok(
                "POST",
                "/api/events",
                {"type": event_type, "participants": [{"family_id": family["id"]}]},
            )
    await alice.ok(
        "POST",
        "/api/families",
        {
            "partner1_id": people["bohdan"],
            "partner2_id": people["halyna"],
            "children": [{"person_id": people["lev"]}],
        },
    )

    taras = await alice.ok("GET", f"/api/people/{people['taras']}")
    kinds = {f["partner"]["given"]: f["kind"] for f in taras["relatives"]["families"]}
    assert kinds == {"Oksana": "married", "Halyna": "married", "Iryna": "unknown"}
    assert _roles(taras) == {
        "Oksana": "дружина",
        "Halyna": "дружина",
        "Iryna": "партнерка",
        "Marko": "син",
        "Lev": "пасинок · син колишньої дружини",
    }
    marko = await alice.ok("GET", f"/api/people/{people['marko']}")
    assert _roles(marko) == {
        "Taras": "батько",
        "Iryna": "мати",
        "Oksana": "мачуха · дружина батька",
        "Halyna": "мачуха · колишня дружина батька",
        "Lev": "зведений брат",
    }
