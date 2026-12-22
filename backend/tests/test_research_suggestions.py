"""Research suggestions on the server (the tree card counts all of them):
one rule (``SUGGESTION_RULE``) for the person page, the tree's panel and badge, the
legend's chips and the Dashboard's to-do. The person page listed these in the browser
before; the cases below are the browser's, now asked of the API."""

from __future__ import annotations

import pytest

from tests.family_support import Member, kovalenko, member, name, vital

pytestmark = pytest.mark.asyncio


async def page(alice: Member, person: dict | str) -> dict:
    pid = person if isinstance(person, str) else person["id"]
    return await alice.ok("GET", f"/api/people/{pid}")


async def keys(alice: Member, person: dict | str) -> list[str]:
    return [item["key"] for item in (await page(alice, person))["suggestions"]]


async def source_id(alice: Member) -> str:
    return (await alice.ok("POST", "/api/sources", {"title": "Metric book"}))["id"]


async def cite_all_names(alice: Member, person: dict) -> None:
    """Names cited: the lists below are about the rest."""

    found = await source_id(alice)
    for row in (await page(alice, person))["names"]:
        await alice.ok("POST", "/api/citations", {"source_id": found, "person_name_id": row["id"]})


async def event(alice: Member, event_type: str, text: str | None, participants: list, **fields):
    return await alice.ok(
        "POST",
        "/api/events",
        {
            "type": event_type,
            "date": {"text": text} if text else None,
            "participants": participants,
            **fields,
        },
    )


async def test_a_sparse_ancestor_asks_for_birth_death_parents_and_surname(api_database):
    alice = await member(api_database, "alice")
    paraskeviia = await alice.person(name("Параскевія"), sex="female", living_override=False)
    await cite_all_names(alice, paraskeviia)
    found = (await page(alice, paraskeviia))["suggestions"]
    assert [item["kind"] for item in found] == ["birth", "death", "parents", "photo", "surname"]
    birth, _death, _parents, photo, surname = found
    assert birth == {**birth, "key": "birth", "event_id": None}
    assert photo["photo"] == "none"
    # Nothing to take a surname from: asked for as unknown, and it can be answered.
    assert surname == {**surname, "name": None, "dismissable": True}
    assert not any(item["dismissable"] for item in found[:4])


async def test_the_living_are_not_asked_for_a_death(api_database):
    alice = await member(api_database, "alice")
    living = await alice.person(name("Олена", "Бондар"), sex="female", birth=vital("1990"))
    await cite_all_names(alice, living)
    assert "death" not in await keys(alice, living)


async def test_sources_for_the_birth_marriages_and_death_one_by_one(api_database):
    alice = await member(api_database, "alice")
    taras = await alice.person(
        name("Тарас", "Бойко"), sex="male", birth=vital("1921"), death=vital("1998")
    )
    hanna = await alice.person(name("Ганна", "Шевчук"), sex="female")
    family = await alice.ok(
        "POST", "/api/families", {"partner1_id": taras["id"], "partner2_id": hanna["id"]}
    )
    marriage = await event(
        alice, "marriage", "12 OCT 1947", [{"family_id": family["id"]}], place_text="Lubny"
    )
    # Not asked one by one: a residence (one of "the other events"), a birth he only witnessed.
    await event(alice, "residence", "1950", [{"person_id": taras["id"]}])
    son = await alice.person(name("Іван", "Бойко"))
    await event(
        alice,
        "birth",
        "1950",
        [{"person_id": son["id"]}, {"person_id": taras["id"], "role": "witness"}],
    )
    await cite_all_names(alice, taras)
    record = await page(alice, taras)
    birth_id, death_id = record["birth"]["event_id"], record["death"]["event_id"]
    assert [
        (item["key"], item.get("event_type"), item.get("count")) for item in record["suggestions"]
    ][:4] == [
        (f"source-{birth_id}", "birth", None),
        (f"source-{marriage['id']}", "marriage", None),
        (f"source-{death_id}", "death", None),
        ("events-source", None, 1),
    ]

    # A cited one is done.
    await alice.ok(
        "POST", "/api/citations", {"source_id": await source_id(alice), "event_id": death_id}
    )
    assert f"source-{death_id}" not in await keys(alice, taras)


async def test_only_the_preferred_birth_and_marriage_are_asked_a_source(api_database):
    """A second birth that agrees with the first (abt. 1921 beside 1921) and a family's second
    marriage record are no conflict and not preferred: no source is asked for them one by one
    (they are among "the other events")."""

    alice = await member(api_database, "alice")
    taras = await alice.person(name("Тарас", "Бойко"), sex="male", birth=vital("1921"))
    hanna = await alice.person(name("Ганна", "Шевчук"), sex="female")
    family = await alice.ok(
        "POST", "/api/families", {"partner1_id": taras["id"], "partner2_id": hanna["id"]}
    )
    marriage = await event(alice, "marriage", "1947", [{"family_id": family["id"]}])
    second_marriage = await event(alice, "marriage", "ABT 1947", [{"family_id": family["id"]}])
    second_birth = await event(alice, "birth", "ABT 1921", [{"person_id": taras["id"]}])
    await cite_all_names(alice, taras)
    record = await page(alice, taras)
    assert not record["conflicts"]
    found = [item["key"] for item in record["suggestions"]]
    assert found[:3] == [
        f"source-{record['birth']['event_id']}",
        f"source-{marriage['id']}",
        "events-source",
    ]
    assert f"source-{second_birth['id']}" not in found
    assert f"source-{second_marriage['id']}" not in found
    assert record["suggestions"][2]["count"] == 2


async def test_two_marriages_of_one_year_in_the_server_s_order(api_database):
    """19263: «5 Mar 1990» ahead of «abt. 1990», though the approximate one's first day
    (1 Jan) comes earlier."""

    alice = await member(api_database, "alice")
    petro = await alice.person(name("Петро", "Коваль"), sex="male", birth=vital("1960"))
    marriages = {}
    for text, partner in (("ABT 1990", "Ганна"), ("5 MAR 1990", "Олена")):
        wife = await alice.person(name(partner, "Бондар"), sex="female")
        family = await alice.ok(
            "POST", "/api/families", {"partner1_id": petro["id"], "partner2_id": wife["id"]}
        )
        marriages[text] = await event(alice, "marriage", text, [{"family_id": family["id"]}])
    found = [key for key in await keys(alice, petro) if key.startswith("source-")]
    assert found[1:] == [
        f"source-{marriages['5 MAR 1990']['id']}",
        f"source-{marriages['ABT 1990']['id']}",
    ]


async def test_competing_births_ask_for_the_preferred_one_first_not_a_source(api_database):
    alice = await member(api_database, "alice")
    mykola = await alice.person(name("Микола", "Коваленко"), sex="male", birth=vital("1921"))
    card = await event(alice, "birth", "1923", [{"person_id": mykola["id"]}])
    await cite_all_names(alice, mykola)
    found = await keys(alice, mykola)
    assert found[0] == "conflict-birth"
    # Neither birth is asked a source for until one is chosen; the card is no "other event".
    assert not [key for key in found if key.startswith("source-")]
    assert card["id"] not in "".join(found)


async def test_names_from_the_father_and_the_sex_the_patronymic_tells(api_database):
    alice = await member(api_database, "alice")
    father = await alice.person(name("Олександр", "Гаврилюк"), sex="male")
    daughter = await alice.person(name("Оксана"), sex="female")
    unknown = await alice.person(name("Тарас", None, "Олександрович"))
    await alice.ok(
        "POST",
        "/api/families",
        {
            "partner1_id": father["id"],
            "children": [{"person_id": daughter["id"]}, {"person_id": unknown["id"]}],
        },
    )
    hers = {item["kind"]: item for item in (await page(alice, daughter))["suggestions"]}
    assert (hers["patronymic"]["name"], hers["surname"]["name"]) == ("Олександрівна", "Гаврилюк")
    assert "sex" not in hers
    his = {item["kind"]: item for item in (await page(alice, unknown))["suggestions"]}
    assert his["sex"]["sex_hint"] == {"sex": "male", "patronymic": "Олександрович"}
    # Without a sex the name forms have no form to give: the surname is asked as unknown.
    assert "patronymic" not in his
    assert his["surname"]["name"] is None


async def test_not_needed_takes_it_off_the_page_the_tree_and_the_counters(api_database):
    alice = await member(api_database, "alice")
    father = await alice.person(name("Олександр", "Гаврилюк"), sex="male")
    child = await alice.person(name("Оксана"), sex="unknown", birth=vital("1990"))
    await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": father["id"], "children": [{"person_id": child["id"]}]},
    )
    path = f"/api/people/{child['id']}/not-needed"

    async def tree_kinds() -> list[str]:
        tree = await alice.ok("GET", "/api/tree", focus=child["id"], mode="all")
        return next(p for p in tree["people"] if p["id"] == child["id"])["suggestions"]

    before = await keys(alice, child)
    assert {"sex", "surname"} <= set(before)
    board = (await alice.ok("GET", "/api/dashboard"))["research"]
    # The child's surname only (no sex, so no form of the father's to give); the father has
    # no father on record to take a patronymic from.
    assert (board["sex_unknown"], board["names_to_add"]) == (1, 1)

    answered = await alice.ok("POST", path, {"kind": "sex"})
    assert [item["key"] for item in answered["suggestions"]] == [k for k in before if k != "sex"]
    assert answered["sex"] == "unknown"  # kept unknown, never set
    # Once is enough; again is harmless.
    await alice.ok("POST", path, {"kind": "sex"})
    await alice.ok("POST", path, {"kind": "surname"})
    after = await keys(alice, child)
    assert "sex" not in after and "surname" not in after
    assert await tree_kinds() == [
        item["kind"] for item in (await page(alice, child))["suggestions"]
    ]
    board = (await alice.ok("GET", "/api/dashboard"))["research"]
    assert (board["sex_unknown"], board["names_to_add"]) == (0, 0)

    # A gap is not answered away.
    status, _code, _params = await alice.refused("POST", path, {"kind": "birth"})
    assert status == 422


async def test_not_needed_on_a_patronymic_counts_off_on_its_own(api_database):
    alice = await member(api_database, "alice")
    father = await alice.person(name("Олександр", "Гаврилюк", "Іванович"), sex="male")
    # A surname of her own, no patronymic: the patronymic alone makes her a name to add.
    daughter = await alice.person(name("Оксана", "Гаврилюк"), sex="female", birth=vital("1990"))
    await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": father["id"], "children": [{"person_id": daughter["id"]}]},
    )
    hers = {item["kind"]: item for item in (await page(alice, daughter))["suggestions"]}
    assert hers["patronymic"]["name"] == "Олександрівна" and "surname" not in hers
    assert (await alice.ok("GET", "/api/dashboard"))["research"]["names_to_add"] == 1

    await alice.ok("POST", f"/api/people/{daughter['id']}/not-needed", {"kind": "patronymic"})
    assert "patronymic" not in await keys(alice, daughter)
    tree = await alice.ok("GET", "/api/tree", focus=daughter["id"], mode="all")
    drawn = next(p for p in tree["people"] if p["id"] == daughter["id"])
    assert "patronymic" not in drawn["suggestions"]
    assert (await alice.ok("GET", "/api/dashboard"))["research"]["names_to_add"] == 0


async def test_a_card_on_the_top_row_counts_the_hint_from_a_father_not_drawn(api_database):
    """The window's top row: the birth father is outside it, and his name forms still give the
    card the page's «Add patronymic» (badge == panel)."""

    alice = await member(api_database, "alice")
    father = await alice.person(name("Олександр", "Гаврилюк"), sex="male")
    daughter = await alice.person(name("Оксана"), sex="female", birth=vital("1990"))
    await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": father["id"], "children": [{"person_id": daughter["id"]}]},
    )
    tree = await alice.ok("GET", "/api/tree", focus=daughter["id"], up=0, down=0, mode="all")
    assert [p["id"] for p in tree["people"]] == [daughter["id"]]
    listed = [item["kind"] for item in (await page(alice, daughter))["suggestions"]]
    assert "patronymic" in listed
    assert tree["people"][0]["suggestions"] == listed


async def test_a_merge_keeps_the_merged_person_s_answers(api_database):
    alice = await member(api_database, "alice")
    one = await alice.person(name("Хома", "Бойко"), birth=vital("1900"))
    two = await alice.person(name("Khoma", "Boiko"), birth=vital("1901"))
    await alice.ok("POST", f"/api/people/{one['id']}/not-needed", {"kind": "sex"})
    assert "sex" in await keys(alice, two)
    await alice.ok("POST", f"/api/people/{one['id']}/merge", {"into": two["id"]})
    assert "sex" not in await keys(alice, two)


async def test_one_rule_for_the_cards_the_page_and_the_dashboard(api_database):
    """The tree card's count is the person page's list (its length and kinds), and the
    Dashboard's counters count the people the cards say."""

    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    tree = await alice.ok("GET", "/api/tree", focus=family["mykola"], up=8, down=8, mode="all")
    assert len(tree["people"]) == tree["total"] == len(family.people)
    for person in tree["people"]:
        listed = [item["kind"] for item in (await page(alice, person["id"]))["suggestions"]]
        assert person["suggestions"] == listed, person["display_name"]

    board = (await alice.ok("GET", "/api/dashboard"))["research"]

    def having(*kinds: str) -> int:
        return sum(1 for p in tree["people"] if set(p["suggestions"]) & set(kinds))

    assert board["missing_parents"] == having("parents")
    assert board["without_birth_date"] == having("birth")
    assert board["with_conflicts"] == having("conflict")
    assert board["unsourced_people"] == having("source", "events_source", "names_source")
    assert board["photo"] == having("photo")
    assert board["possible_duplicates"] == having("duplicate")
    assert board["without_death"] == having("death")
    assert board["sex_unknown"] == having("sex")
    assert board["names_to_add"] == having("patronymic", "surname")


# The to-do rows that open as a list of people, by the counter each one opens from.
LISTS = {
    "duplicates": ("possible_duplicates", {"duplicate"}),
    "birth": ("without_birth_date", {"birth"}),
    "death": ("without_death", {"death"}),
    "photo": ("photo", {"photo"}),
    "names": ("names_to_add", {"patronymic", "surname"}),
    "sex": ("sex_unknown", {"sex"}),
}


async def test_each_to_do_row_lists_the_people_it_counts(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    ostap = await alice.person(name("Остап", "Подвійний"), birth=vital("1890"))
    twin = await alice.person(name("Ostap", "Podviinyi"), birth=vital("1891"))
    await alice.person(name("Невідома"))
    tree = await alice.ok("GET", "/api/tree", focus=family["mykola"], up=8, down=8, mode="all")
    board = (await alice.ok("GET", "/api/dashboard"))["research"]

    for research, (counter, kinds) in LISTS.items():
        found = await alice.ok("GET", "/api/people", research=research)
        listed = {person["id"] for person in found["items"]}
        assert found["total"] == len(listed) == board[counter], research
        assert {p["id"] for p in tree["people"] if set(p["suggestions"]) & kinds} == {
            p["id"] for p in tree["people"] if p["id"] in listed
        }, research

    duplicates = await alice.ok("GET", "/api/people", research="duplicates")
    assert {p["id"] for p in duplicates["items"]} == {ostap["id"], twin["id"]}


async def test_a_to_do_list_pages_and_joins_the_other_filters(api_database):
    alice = await member(api_database, "alice")
    for year in ("1890", "1891", "1892"):
        await alice.person(name("Остап", "Подвійний"), birth=vital(year))
    await alice.person(name("Остап", "Інший"), birth=vital("1890"))

    first = await alice.ok("GET", "/api/people", research="duplicates", limit=2)
    rest = await alice.ok(
        "GET", "/api/people", research="duplicates", limit=2, cursor=first["next_cursor"]
    )
    assert (first["total"], len(first["items"]), len(rest["items"])) == (3, 2, 1)
    # A cursor belongs to its own list.
    status, _code, _params = await alice.refused(
        "GET", "/api/people", limit=2, cursor=first["next_cursor"]
    )
    assert status == 400
    assert (await alice.ok("GET", "/api/people", research="duplicates", q="Інший"))["total"] == 0


async def test_not_a_duplicate_and_a_group_turned_off_empty_the_list(api_database):
    alice = await member(api_database, "alice")
    ostap = await alice.person(name("Остап", "Подвійний"), birth=vital("1890"))
    twin = await alice.person(name("Остап", "Подвійний"), birth=vital("1891"))
    await alice.ok("PATCH", "/api/research-settings", {"group": "photo", "on": False})
    assert (await alice.ok("GET", "/api/people", research="photo"))["total"] == 0
    assert (await alice.ok("GET", "/api/people", research="duplicates"))["total"] == 2

    await alice.ok("POST", f"/api/people/{ostap['id']}/not-duplicate", {"other": twin["id"]})
    assert (await alice.ok("GET", "/api/people", research="duplicates"))["total"] == 0
