"""The tree round's data: the card, minimap and generation-label settings, the
member's Home person on every tree answer, and the city a card names (where the
person lived, else where they were born, as the settlement was called then)."""

from __future__ import annotations

import pytest
from sqlalchemy import event

from tests.family_support import Member, member, name
from tests.test_places import inside, named, place

pytestmark = pytest.mark.asyncio

CARD_DEFAULTS = {
    "card_fields": ["patronymic"],
    "avatar_size": "small",
    "card_style": "side",
    "minimap": True,
    "generation_labels": True,
}


async def test_card_settings_default_save_on_their_own_and_replace_the_field_list(
    api_database,
):
    alice = await member(api_database, "alice")
    settings = await alice.ok("GET", "/api/me/tree-settings")
    assert {key: settings[key] for key in CARD_DEFAULTS} == CARD_DEFAULTS

    saved = await alice.ok(
        "PATCH", "/api/me/tree-settings", {"card_fields": ["city", "age", "relation"]}
    )
    assert saved["card_fields"] == ["city", "age", "relation"]
    # A list replaces the whole list, it is not merged into it.
    saved = await alice.ok("PATCH", "/api/me/tree-settings", {"card_fields": ["distance"]})
    assert saved["card_fields"] == ["distance"]
    saved = await alice.ok(
        "PATCH",
        "/api/me/tree-settings",
        {"avatar_size": "large", "card_style": "top", "minimap": False},
    )
    assert (saved["card_fields"], saved["avatar_size"], saved["card_style"]) == (
        ["distance"],
        "large",
        "top",
    )
    assert (saved["minimap"], saved["generation_labels"]) == (False, True)
    saved = await alice.ok("PATCH", "/api/me/tree-settings", {"generation_labels": False})
    assert (saved["minimap"], saved["generation_labels"]) == (False, False)
    # Another field leaves the cards alone; an empty list is no extra lines.
    saved = await alice.ok("PATCH", "/api/me/tree-settings", {"mode": "blood"})
    assert (saved["card_fields"], saved["avatar_size"]) == (["distance"], "large")
    saved = await alice.ok("PATCH", "/api/me/tree-settings", {"card_fields": []})
    assert saved["card_fields"] == []
    settings = await alice.ok("GET", "/api/me/tree-settings")
    assert {key: settings[key] for key in CARD_DEFAULTS} == {
        "card_fields": [],
        "avatar_size": "large",
        "card_style": "top",
        "minimap": False,
        "generation_labels": False,
    }

    refused = [
        {"card_fields": ["age", "age"]},
        {"card_fields": ["city", "birthplace"]},
        {"card_fields": "age"},
        {"avatar_size": "huge"},
        {"card_style": "bottom"},
        {"minimap": None, "generation_labels": [True]},
    ]
    for payload in refused:
        status, _code, _params = await alice.refused("PATCH", "/api/me/tree-settings", payload)
        assert status == 422, payload
    after = await alice.ok("GET", "/api/me/tree-settings")
    assert after == settings

    # The settings are the member's own.
    bob = await member(api_database, "bob")
    theirs = await bob.ok("GET", "/api/me/tree-settings")
    assert {key: theirs[key] for key in CARD_DEFAULTS} == CARD_DEFAULTS


async def test_every_tree_answer_names_the_home_person(api_database):
    alice = await member(api_database, "alice")
    empty = await alice.ok("GET", "/api/tree")
    assert (empty["focus_id"], empty["home_id"]) == (None, None)

    olena = (await alice.person(name("Olena", "Bondar")))["id"]
    stranger = (await alice.person(name("Taras", "Melnyk")))["id"]
    tree = await alice.ok("GET", "/api/tree", focus=olena)
    assert tree["home_id"] is None

    await alice.ok("PUT", "/api/me/home-person", {"person_id": olena})
    tree = await alice.ok("GET", "/api/tree")
    assert (tree["focus_id"], tree["home_id"]) == (olena, olena)
    # Refocused on someone the Home person is not related to: still named.
    tree = await alice.ok("GET", "/api/tree", focus=stranger)
    assert (tree["focus_id"], tree["home_id"]) == (stranger, olena)
    assert olena not in {person["id"] for person in tree["people"]}
    family = await alice.ok("GET", "/api/tree", focus=stranger, mode="family")
    assert family["home_id"] == olena


async def residence(alice: Member, person_id: str, date: str | None = None, **where) -> None:
    await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "residence",
            "date": {"text": date} if date else None,
            "participants": [{"person_id": person_id}],
            **where,
        },
    )


def cities(tree: dict) -> dict[str, dict | None]:
    return {person["id"]: person["city"] for person in tree["people"]}


async def city_of(alice: Member, person_id: str) -> dict | None:
    return cities(await alice.ok("GET", "/api/tree", focus=person_id))[person_id]


async def villages(alice: Member) -> dict[str, dict]:
    """Fictional Poltava places: a renamed village in a district, a house in the
    village with an old and a new address, a parish, a town."""

    region = await place(alice, "Poltava oblast", type="region")
    district = await place(alice, "Lubny raion", type="district", parents=[inside(region)])
    village = await place(
        alice,
        named("Krasnopillia", "TO 1945"),
        named("Zelena Dolyna", "FROM 1946"),
        parents=[inside(district)],
    )
    house = await place(
        alice,
        named("Lenina St 12", "TO 2015"),
        named("Sadova St 12", "FROM 2016"),
        type="building",
        parents=[inside(village)],
    )
    parish = await place(alice, "Saint Paraskeva parish", type="parish", parents=[inside(village)])
    town = await place(alice, "Lubny", parents=[inside(district)])
    return {
        "region": region,
        "district": district,
        "village": village,
        "house": house,
        "parish": parish,
        "town": town,
    }


async def test_a_residence_beats_the_birth_and_the_latest_dated_one_wins(api_database):
    alice = await member(api_database, "alice")
    places = await villages(alice)
    born_only = (
        await alice.person(
            name("Hanna", "Tkachenko"),
            birth={"date": {"text": "1930"}, "place_id": places["town"]["id"]},
        )
    )["id"]
    assert await city_of(alice, born_only) == {
        "name": "Lubny",
        "place_id": places["town"]["id"],
        "source": "birth",
    }

    moved = (
        await alice.person(
            name("Petro", "Tkachenko"),
            birth={"date": {"text": "1931"}, "place_id": places["town"]["id"]},
        )
    )["id"]
    await residence(alice, moved, "1950", place_id=places["town"]["id"])
    assert (await city_of(alice, moved))["source"] == "residence"
    # The later one wins, whatever order the residences were entered in.
    await residence(alice, moved, "BET 1960 AND 1998", place_id=places["village"]["id"])
    await residence(alice, moved, "1970", place_text="Kremenchuk, Poltava oblast")
    await residence(alice, moved, None, place_text="Kyiv")
    assert await city_of(alice, moved) == {
        "name": "Zelena Dolyna",
        "place_id": places["village"]["id"],
        "source": "residence",
    }
    # An approximate date ends with its own year, not with its margin of years.
    vague = (await alice.person(name("Marta", "Tkachenko")))["id"]
    await residence(alice, vague, "ABT 1990", place_text="Vague")
    await residence(alice, vague, "1994", place_text="Known")
    await residence(alice, vague, "EST 1993", place_text="Estimated")
    await residence(alice, vague, "CAL 1993", place_text="Calculated")
    assert (await city_of(alice, vague))["name"] == "Known"
    # An open end reaches furthest: "from 1990" is where they live now.
    await residence(alice, moved, "FROM 1990", place_text="Poltava")
    assert await city_of(alice, moved) == {
        "name": "Poltava",
        "place_id": None,
        "source": "residence",
    }


async def test_the_birth_place_is_the_preferred_birth_s(api_database):
    alice = await member(api_database, "alice")
    person = (await alice.person(name("Yurii", "Panchenko"), birth={"place_text": "Alpha"}))["id"]
    second = await alice.ok(
        "POST",
        "/api/events",
        {"type": "birth", "place_text": "Beta", "participants": [{"person_id": person}]},
    )
    assert (await city_of(alice, person))["name"] == "Alpha"
    await alice.ok("POST", f"/api/events/{second['id']}/preferred", {"person_id": person})
    assert await city_of(alice, person) == {"name": "Beta", "place_id": None, "source": "birth"}


async def test_undated_residences_follow_the_event_order(api_database):
    alice = await member(api_database, "alice")
    person = (await alice.person(name("Ivan", "Hnatiuk"), birth={"place_text": "Lviv, Ukraine"}))[
        "id"
    ]
    assert await city_of(alice, person) == {"name": "Lviv", "place_id": None, "source": "birth"}
    await residence(alice, person, None, place_text="Stryi")
    await residence(alice, person, None, place_text="Drohobych, Lviv oblast")
    assert await city_of(alice, person) == {
        "name": "Drohobych",
        "place_id": None,
        "source": "residence",
    }
    # A residence without a place names nothing and is passed over.
    await residence(alice, person, "2001")
    await residence(alice, person, None, place_text=" , ")
    assert (await city_of(alice, person))["name"] == "Drohobych"


async def test_a_family_residence_counts_for_both_partners(api_database):
    alice = await member(api_database, "alice")
    places = await villages(alice)
    husband = (
        await alice.person(
            name("Mykhailo", "Savchuk"),
            birth={"date": {"text": "1900"}, "place_id": places["town"]["id"]},
        )
    )["id"]
    wife = (await alice.person(name("Oksana", "Savchuk")))["id"]
    family = await alice.ok("POST", "/api/families", {"partner1_id": husband, "partner2_id": wife})
    await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "custom",
            "custom_type": "Residence",
            "date": {"text": "1925"},
            "place_id": places["parish"]["id"],
            "participants": [{"family_id": family["id"]}],
        },
    )
    tree = cities(await alice.ok("GET", "/api/tree", focus=husband))
    # A parish inside a village gives the village, named as in 1925.
    expected = {
        "name": "Krasnopillia",
        "place_id": places["village"]["id"],
        "source": "residence",
    }
    assert tree[husband] == expected
    assert tree[wife] == expected


async def test_a_house_gives_its_village_named_as_on_the_event_s_date(api_database):
    alice = await member(api_database, "alice")
    places = await villages(alice)
    house = places["house"]["id"]
    village = places["village"]["id"]
    then = (await alice.person(name("Nadiia", "Kravets")))["id"]
    await residence(alice, then, "1938", place_id=house)
    now = (await alice.person(name("Stepan", "Kravets")))["id"]
    await residence(alice, now, "FROM 2017", place_id=house)
    born = (
        await alice.person(
            name("Lesia", "Kravets"), birth={"date": {"text": "1944"}, "place_id": house}
        )
    )["id"]
    undated = (await alice.person(name("Roman", "Kravets")))["id"]
    await residence(alice, undated, None, place_id=house)

    assert await city_of(alice, then) == {
        "name": "Krasnopillia",
        "place_id": village,
        "source": "residence",
    }
    assert await city_of(alice, now) == {
        "name": "Zelena Dolyna",
        "place_id": village,
        "source": "residence",
    }
    assert await city_of(alice, born) == {
        "name": "Krasnopillia",
        "place_id": village,
        "source": "birth",
    }
    # Without a date: as the village is called today.
    assert (await city_of(alice, undated))["name"] == "Zelena Dolyna"


async def test_a_place_with_no_settlement_above_it_names_itself(api_database):
    alice = await member(api_database, "alice")
    places = await villages(alice)
    farm = await place(alice, "Khutir Yar", type="other", parents=[inside(places["district"])])
    person = (await alice.person(name("Vasyl", "Yarovyi")))["id"]
    await residence(alice, person, "1912", place_id=farm["id"])
    assert await city_of(alice, person) == {
        "name": "Khutir Yar",
        "place_id": farm["id"],
        "source": "residence",
    }


async def test_nothing_recorded_gives_no_city(api_database):
    alice = await member(api_database, "alice")
    person = (await alice.person(name("Olha", "Moroz"), birth={"date": {"text": "1950"}}))["id"]
    other = (await alice.person(name("Iryna", "Moroz")))["id"]
    await alice.ok(
        "POST",
        "/api/events",
        {"type": "death", "place_text": "Odesa", "participants": [{"person_id": other}]},
    )
    assert await city_of(alice, person) is None
    assert await city_of(alice, other) is None


async def test_city_loads_with_the_window_not_per_person(api_database):
    """The tree answer issues the same number of statements for 3 people as for
    20, each with residences in a village."""

    alice = await member(api_database, "alice")
    places = await villages(alice)

    async def line(count: int) -> str:
        # Each next one added as the previous one's child: person and link in one call.
        person = (await alice.person(name("P0", "Line")))["id"]
        for index in range(count):
            await residence(alice, person, f"{1950 + index}", place_id=places["house"]["id"])
            if index + 1 < count:
                added = await alice.ok(
                    "POST",
                    f"/api/people/{person}/relatives",
                    {"relation": "child", "person": {"names": [name(f"P{index + 1}", "Line")]}},
                )
                person = added["person"]["id"]
        return person

    counts = []
    engine = api_database.engine.sync_engine
    # Each line is drawn right after it is added: the archive changed, so neither answer
    # comes from a kept snapshot.
    for size in (3, 20):
        focus = await line(size)
        statements: list[str] = []

        def count(*_args, statements=statements, **_kwargs):
            statements.append("x")

        event.listen(engine, "before_cursor_execute", count)
        try:
            tree = await alice.ok("GET", "/api/tree", focus=focus, mode="direct")
        finally:
            event.remove(engine, "before_cursor_execute", count)
        assert all(person["city"]["name"] == "Zelena Dolyna" for person in tree["people"])
        counts.append((len(tree["people"]), len(statements)))
    (few, small_count), (many, big_count) = counts
    assert (few, many) == (3, 20)
    assert small_count > 0
    assert big_count == small_count
