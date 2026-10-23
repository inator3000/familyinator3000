"""Research's "Possible duplicate" (Misaka 19138 item 6, the plan in 19143): the same given
name and surname in any script, and a birth at most two years apart or the same parents;
"Not a duplicate" hides the pair for good. SQLite and PostgreSQL."""

from __future__ import annotations

import pytest

from app.domain.duplicates import match_key
from tests.family_support import Member, member, name, vital


async def _duplicates(alice: Member, person: dict) -> list[tuple[str, int | None, str]]:
    page = await alice.ok("GET", f"/api/people/{person['id']}")
    return [
        (item["display_name"], item["birth_year"], item["reason"])
        for item in page["possible_duplicates"]
    ]


def test_one_key_for_a_name_in_either_script() -> None:
    assert match_key("Іван") == match_key("Иван") == match_key("Ivan") == match_key("IVAN")
    assert match_key("Григорій") == match_key("Григорий") == match_key("Hryhorii")
    assert match_key("Коваленко") == match_key("Kovalenko") == match_key("Kovalénko")
    assert match_key("Мар'яна") == match_key("Maryana") == match_key("Mariana")
    assert match_key("Michał") == match_key("Michal") and match_key("Łukasz") == match_key("Lukasz")
    assert match_key("Петро") != match_key("Павло")
    assert match_key(None) == match_key("") == ""


@pytest.mark.asyncio
async def test_the_same_person_in_cyrillic_and_latin_is_suggested_on_both_pages(
    api_database,
) -> None:
    alice = await member(api_database, "alice")
    ivan = await alice.person(name("Іван", "Коваленко", "Петрович"), birth=vital("1890"))
    latin = await alice.person(name("Ivan", "Kovalenko"), birth=vital("ABT 1891"))
    russian = await alice.person(name("Иван", "Коваленко"), birth=vital("1892"))
    await alice.person(name("Іван", "Бондар"), birth=vital("1890"))  # another surname
    await alice.person(name("Петро", "Коваленко"), birth=vital("1890"))  # another given name
    assert await _duplicates(alice, ivan) == [
        ("Ivan Kovalenko", 1891, "years"),
        ("Иван Коваленко", 1892, "years"),
    ]
    assert await _duplicates(alice, latin) == [
        ("Іван Петрович Коваленко", 1890, "years"),
        ("Иван Коваленко", 1892, "years"),
    ]
    assert [found[0] for found in await _duplicates(alice, russian)] == [
        "Ivan Kovalenko",
        "Іван Петрович Коваленко",
    ]


@pytest.mark.asyncio
async def test_two_years_apart_is_suggested_three_is_not(api_database) -> None:
    alice = await member(api_database, "alice")
    first = await alice.person(name("Марія", "Шевченко"), birth=vital("1900"))
    await alice.person(name("Mariia", "Shevchenko"), birth=vital("1902"))
    await alice.person(name("Мария", "Шевченко"), birth=vital("1897"))
    await alice.person(name("Марія", "Шевченко"))  # no birth, no parents: nothing says so
    assert await _duplicates(alice, first) == [("Mariia Shevchenko", 1902, "years")]


@pytest.mark.asyncio
async def test_the_same_parents_without_birth_years_are_suggested(api_database) -> None:
    alice = await member(api_database, "alice")
    father = await alice.person(name("Петро", "Бондар"), sex="male")
    mother = await alice.person(name("Олена"), sex="female")
    one = await alice.person(name("Оксана", "Бондар"))
    two = await alice.person(name("Oksana", "Bondar"))
    # A namesake sister born years later (the first Oksana died young): not a duplicate.
    three = await alice.person(name("Оксана", "Бондар"), birth=vital("1931"))
    four = await alice.person(name("Оксана", "Бондар"), birth=vital("1925"))
    await alice.ok(
        "POST",
        "/api/families",
        {
            "partner1_id": father["id"],
            "partner2_id": mother["id"],
            "children": [{"person_id": p["id"]} for p in (one, two, three, four)],
        },
    )
    # Without a year of her own, the first Oksana may be any of them.
    assert sorted(await _duplicates(alice, one), key=str) == sorted(
        [
            ("Oksana Bondar", None, "parents"),
            ("Оксана Бондар", 1925, "parents"),
            ("Оксана Бондар", 1931, "parents"),
        ],
        key=str,
    )
    # Two years six years apart say they are sisters.
    assert [found[1] for found in await _duplicates(alice, three)] == [None, None]


@pytest.mark.asyncio
async def test_not_a_duplicate_hides_the_pair_for_good(api_database) -> None:
    alice = await member(api_database, "alice")
    ivan = await alice.person(name("Іван", "Коваленко"), birth=vital("1890"))
    latin = await alice.person(name("Ivan", "Kovalenko"), birth=vital("1891"))
    third = await alice.person(name("Іван", "Коваленко"), birth=vital("1890"))
    page = await alice.ok("POST", f"/api/people/{latin['id']}/not-duplicate", {"other": ivan["id"]})
    assert [item["id"] for item in page["possible_duplicates"]] == [third["id"]]
    # Again is harmless; both pages agree, on every read.
    await alice.ok("POST", f"/api/people/{ivan['id']}/not-duplicate", {"other": latin["id"]})
    assert [d[0] for d in await _duplicates(alice, ivan)] == ["Іван Коваленко"]
    assert [d[0] for d in await _duplicates(alice, latin)] == ["Іван Коваленко"]
    # Merged into its other duplicate, Ivan's answer holds for the survivor.
    await alice.ok("POST", f"/api/people/{ivan['id']}/merge", {"into": third["id"]})
    assert await _duplicates(alice, third) == []
    assert await _duplicates(alice, latin) == []
    status, code, params = await alice.refused(
        "POST",
        f"/api/people/{latin['id']}/not-duplicate",
        {"other": "00000000-0000-7000-8000-000000000000"},
    )
    assert (status, code, params.get("path")) == (404, "person.not_found", "other")


@pytest.mark.asyncio
async def test_never_a_person_with_themself(api_database) -> None:
    alice = await member(api_database, "alice")
    twice = await alice.person(
        name("Тарас", "Бойко"), name("Taras", "Boiko", type="also_known_as"), birth=vital("1950")
    )
    assert await _duplicates(alice, twice) == []
    page = await alice.ok(
        "POST", f"/api/people/{twice['id']}/not-duplicate", {"other": twice["id"]}
    )
    assert page["possible_duplicates"] == []
