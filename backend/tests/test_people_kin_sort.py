"""The People list sorted by closeness to the member's Home person (``sort=kin``)."""

from __future__ import annotations

from uuid import UUID

import pytest
from inator_backend_kit.pagination import CursorCodec

from db.models import WorkspaceMembership
from tests.app_http import app_request
from tests.family_support import Kovalenko, Member, member, name, wider_kovalenko

pytestmark = pytest.mark.asyncio

# From Petro Mykolaiovych in the wider Kovalenko family: first himself, his blood
# relatives by the length of the line and his wives ...
FROM_PETRO = [
    {"petro_m"},
    # parents, both wives, the children of both marriages
    {"mykola", "hanna", "liudmyla", "natalia", "iryna", "andrii", "oksana"},
    # grandparents, brother and sister
    {"petro_h", "kateryna", "ivan_sh", "oleksandra", "ivan_m", "olha"},
    # great-grandparents, his father's half-sister, his mother's brother
    {"hryhorii", "paraskeviia", "fedir", "mariia", "lidiia", "pavlo"},
    # a great-uncle, the half-aunt's son (a half-cousin)
    {"vasyl", "roman"},
    {"taras"},
    {"zoia"},
    # ... then those joined through a marriage, by steps: his father's other wife, his
    # sister's husband, his wife's first husband and her son by him
    {"vira", "serhii", "oleh", "maksym"},
    # his grandmother's other husband, the half-aunt's husband
    {"stepan", "ihor"},
    {"motria"},
    {"yevheniia"},
    # no connection at all
    {"zinaida"},
]
# From Andrii: his half-sister Iryna (father's side) and half-brother Maksym (mother's
# side) are blood, next to his full sister; his father's other wife Liudmyla and his
# mother's first husband Oleh come after every blood relative.
FROM_ANDRII = [
    {"andrii"},
    {"petro_m", "natalia"},
    {"mykola", "hanna", "oksana", "iryna", "maksym"},
    {"petro_h", "kateryna", "ivan_sh", "oleksandra", "ivan_m", "olha"},
    {"hryhorii", "paraskeviia", "fedir", "mariia", "lidiia", "pavlo"},
    {"vasyl", "roman"},
    {"taras"},
    {"zoia"},
    {"liudmyla", "oleh"},
    {"vira", "serhii"},
    {"stepan", "ihor"},
    {"motria"},
    {"yevheniia"},
    {"zinaida"},
]


async def ids(alice: Member, **query) -> list[str]:
    seen, cursor = [], None
    while True:
        page = await alice.ok("GET", "/api/people", limit=200, cursor=cursor, **query)
        seen += [item["id"] for item in page["items"]]
        if not page["has_more"]:
            return seen
        cursor = page["next_cursor"]


async def family_with_stranger(alice: Member) -> Kovalenko:
    family = await wider_kovalenko(alice)
    family.people["zinaida"] = (await alice.person(name("Zinaida", "Prykhodko"), sex="female"))[
        "id"
    ]
    return family


def expected(family: Kovalenko, groups: list[set[str]], by_name: list[str]) -> list[str]:
    """The groups nearest first, each in the name order."""

    order = []
    for group in groups:
        members = {family[key] for key in group}
        order += [pid for pid in by_name if pid in members]
    return order


async def test_kin_orders_blood_relatives_then_by_marriage_then_by_name(api_database):
    alice = await member(api_database, "alice")
    family = await family_with_stranger(alice)
    assert set().union(*FROM_PETRO) == set(family.people)
    by_name = await ids(alice, sort="name")

    # Without a Home person: the name order.
    assert await ids(alice, sort="kin") == by_name

    await alice.ok("PUT", "/api/me/home-person", {"person_id": family["petro_m"]})
    assert await ids(alice, sort="kin") == expected(family, FROM_PETRO, by_name)

    await alice.ok("PUT", "/api/me/home-person", {"person_id": family["andrii"]})
    assert await ids(alice, sort="kin") == expected(family, FROM_ANDRII, by_name)

    # The name sort and a search without a sort stay as they were.
    assert await ids(alice, sort="name") == by_name
    assert await ids(alice) == by_name
    searched = await ids(alice, q="Kovalenko")
    assert searched == [pid for pid in by_name if pid in set(searched)]


async def test_kin_pages_across_step_boundaries_and_keeps_filters(api_database):
    alice = await member(api_database, "alice")
    family = await family_with_stranger(alice)
    await alice.ok("PUT", "/api/me/home-person", {"person_id": family["petro_m"]})
    full = await ids(alice, sort="kin")

    seen, cursor = [], None
    while True:
        page = await alice.ok("GET", "/api/people", sort="kin", limit=4, cursor=cursor)
        assert page["total"] == len(full)
        seen += [item["id"] for item in page["items"]]
        if not page["has_more"]:
            break
        cursor = page["next_cursor"]
    assert seen == full

    # A cursor of the kin order is refused by another sort.
    first = await alice.ok("GET", "/api/people", sort="kin", limit=4)
    status, _code, _params = await alice.refused(
        "GET", "/api/people", sort="name", limit=4, cursor=first["next_cursor"]
    )
    assert status == 400

    for query in (
        {"living": "true"},
        {"living": "false", "sex": "female"},
        {"conflicts": "true"},
        {"missing_parents": "true"},
        {"unsourced": "true"},
        {"q": "Kovalenko", "sex": "male"},
    ):
        matching = set(await ids(alice, sort="name", **query))
        assert matching, query
        assert await ids(alice, sort="kin", **query) == [pid for pid in full if pid in matching], (
            query
        )


async def test_kin_follows_each_members_own_home_person(api_database):
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    family = await family_with_stranger(alice)
    space = (await alice.ok("GET", "/api/auth/me"))["default_workspace_id"]
    bob_id = (await bob.ok("GET", "/api/auth/me"))["id"]
    async with api_database.session_factory() as db:
        db.add(WorkspaceMembership(workspace_id=UUID(space), user_id=UUID(bob_id), role="viewer"))
        await db.commit()

    async def bob_ok(method: str, path: str, payload: dict | None = None) -> dict:
        status, body, _cookies = await app_request(
            method,
            path,
            payload=payload,
            headers={"authorization": f"Bearer {bob.token}", "x-workspace-id": space},
            client_host=bob.host,
        )
        assert status == 200, body
        return body

    await alice.ok("PUT", "/api/me/home-person", {"person_id": family["petro_m"]})
    by_name = await ids(alice, sort="name")
    alice_kin = expected(family, FROM_PETRO, by_name)

    # Bob has no Home person in Alice's archive yet: the name order for him.
    page = await bob_ok("GET", "/api/people?sort=kin&limit=200")
    assert [item["id"] for item in page["items"]] == by_name

    await bob_ok("PUT", "/api/me/home-person", {"person_id": family["andrii"]})
    page = await bob_ok("GET", "/api/people?sort=kin&limit=200")
    assert [item["id"] for item in page["items"]] == expected(family, FROM_ANDRII, by_name)
    assert await ids(alice, sort="kin") == alice_kin


# Misaka 19515: the family of a sister's husband sat among the blood relatives. Taras
# (Home) with his wife, his parents, a sister whose husband brings his own parents and
# brother, a half-brother by his father's second wife, that wife's son by her first
# husband, a fourth cousin through his father's line, the cousin's sister who married the
# half-brother (blood, but her card reads sister-in-law: the nearer relationship) and
# someone not connected at all.
IN_LAW_PEOPLE = {
    "taras": ("Тарас", "Коваль", "male"),
    "nataliia": ("Наталія", "Литвин", "female"),
    "bohdan": ("Богдан", "Коваль", "male"),
    "iryna": ("Ірина", "Коваль", "female"),
    "oksana": ("Оксана", "Коваль", "female"),
    "kyrylo": ("Кирило", "Коваль", "male"),
    "andrii": ("Андрій", "Коваль", "male"),
    "yakiv": ("Яків", "Коваль", "male"),
    "semen": ("Семен", "Коваль", "male"),
    "ostap": ("Остап", "Коваль", "male"),
    "mariia": ("Марія", "Коваль", "female"),
    "olena": ("Олена", "Мельник", "female"),
    "ivan": ("Іван", "Мельник", "male"),
    "petro": ("Петро", "Мельник", "male"),
    "roman": ("Роман", "Мельник", "male"),
    "olha": ("Ольга", "Мельник", "female"),
    "vasyl": ("Василь", "Гуменюк", "male"),
    "mykola": ("Микола", "Гуменюк", "male"),
    "liudmyla": ("Людмила", "Гуменюк", "female"),
    "stepan": ("Степан", "Гуменюк", "male"),
    "vira": ("Віра", "Бойко", "female"),
    "ihor": ("Ігор", "Романюк", "male"),
    "denys": ("Денис", "Романюк", "male"),
    "zoia": ("Зоя", "Олійник", "female"),
}
IN_LAW_FAMILIES = [
    ("ostap", None, ["semen", "mariia"]),
    ("semen", None, ["yakiv"]),
    ("yakiv", None, ["andrii"]),
    ("andrii", None, ["bohdan"]),
    ("bohdan", "iryna", ["taras", "oksana"]),
    ("taras", "nataliia", []),
    ("mariia", None, ["olena"]),
    ("olena", None, ["ivan"]),
    ("ivan", None, ["petro"]),
    ("petro", None, ["roman", "olha"]),
    ("vasyl", "oksana", []),
    ("mykola", "liudmyla", ["vasyl", "stepan"]),
    ("ihor", "vira", ["denys"]),
    ("bohdan", "vira", ["kyrylo"]),
    ("kyrylo", "olha", []),
]
FROM_TARAS = [
    {"taras"},
    # his wife and his parents
    {"nataliia", "bohdan", "iryna"},
    # his sister, his half-brother, his grandfather
    {"oksana", "kyrylo", "andrii"},
    {"yakiv"},
    {"semen"},
    {"ostap"},
    {"mariia"},
    {"olena"},
    {"ivan"},
    {"petro"},
    # the fourth cousin: still blood, so ahead of everyone by marriage
    {"roman"},
    # the stepbrother: one step away, yet not blood
    {"denys"},
    # the sister's husband, the half-brother's wife, the stepmother and her first husband
    {"vasyl", "olha", "vira", "ihor"},
    # the sister's husband's parents and brother
    {"mykola", "liudmyla", "stepan"},
    {"zoia"},
]


async def test_kin_puts_relatives_by_marriage_after_every_blood_relative(api_database):
    alice = await member(api_database, "alice")
    family = Kovalenko()
    for key, (given, surname, sex) in IN_LAW_PEOPLE.items():
        family.people[key] = (await alice.person(name(given, surname), sex=sex))["id"]
    for partner1, partner2, children in IN_LAW_FAMILIES:
        await alice.ok(
            "POST",
            "/api/families",
            {
                "partner1_id": family[partner1],
                "partner2_id": family[partner2] if partner2 else None,
                "children": [{"person_id": family[child]} for child in children],
            },
        )
    assert set().union(*FROM_TARAS) == set(family.people)
    await alice.ok("PUT", "/api/me/home-person", {"person_id": family["taras"]})
    by_name = await ids(alice, sort="name")

    assert await ids(alice, sort="kin") == expected(family, FROM_TARAS, by_name)


async def test_kin_refuses_a_cursor_of_the_steps_only_order(api_database):
    alice = await member(api_database, "alice")
    family = await family_with_stranger(alice)
    await alice.ok("PUT", "/api/me/home-person", {"person_id": family["petro_m"]})
    query = {
        "q": None,
        "living": None,
        "sex": None,
        "conflicts": None,
        "missing_parents": None,
        "unsourced": None,
    }
    # The next-page cursor a People page sorted by kin gave before relatives by marriage
    # moved after the blood ones: (steps, surname key, given key, id).
    older = CursorCodec(
        namespace="familyinator.people", sort="kin", key_types=(int, str, str, UUID)
    ).encode(2, "0kovalenko", "olha", UUID(family["olha"]), query=query)

    status, _code, _params = await alice.refused(
        "GET", "/api/people", sort="kin", limit=4, cursor=older
    )
    assert status == 400
    page = await alice.ok("GET", "/api/people", sort="kin", limit=4)
    assert page["has_more"]
    assert (await alice.ok("GET", "/api/people", sort="kin", limit=4, cursor=page["next_cursor"]))[
        "items"
    ]
