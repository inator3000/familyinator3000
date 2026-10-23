"""The settlement a one-line list shows for a place (the tree panel, People, On this day,
Research suggestions, claim chips): the village a street or a church lies in, as named on the
record's date, with the place above it when another settlement has the same name; and the
People row's city, the tree card's."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from tests.family_support import Member, member, name
from tests.test_places import inside, named, place
from tests.test_tree_cards import residence

pytestmark = pytest.mark.asyncio

MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]


async def archive(alice: Member) -> dict[str, dict]:
    """Fictional people in real geography: a street in a renamed village in a raion in an
    oblast, two Oleksandrivkas in same-named raions of two oblasts, a unique village, a
    cemetery outside any settlement."""

    kirovohrad = await place(alice, "Кіровоградська обл.", type="region")
    donetsk = await place(alice, "Донецька обл.", type="region")
    raion_k = await place(
        alice, "Олександрівський р-н", type="district", parents=[inside(kirovohrad)]
    )
    raion_d = await place(alice, "Олександрівський р-н", type="district", parents=[inside(donetsk)])
    lubny = await place(alice, "Лубенський р-н", type="district", parents=[inside(kirovohrad)])
    village = await place(
        alice,
        named("Красносілля", "TO 1945"),
        named("Зелена Долина", "FROM 1946"),
        parents=[inside(lubny)],
    )
    street = await place(alice, "вул. Садова, 12", type="building", parents=[inside(village)])
    church = await place(
        alice, "Свято-Покровська церква", type="building", parents=[inside(village)]
    )
    olek_k = await place(alice, "Олександрівка", parents=[inside(raion_k)])
    olek_d = await place(alice, "Олександрівка", parents=[inside(raion_d)])
    olek_d_street = await place(alice, "вул. Миру, 3", type="building", parents=[inside(olek_d)])
    cemetery = await place(alice, "Цвинтар біля траси", type="cemetery", parents=[inside(lubny)])
    return {
        "kirovohrad": kirovohrad,
        "lubny": lubny,
        "village": village,
        "street": street,
        "church": church,
        "olek_k": olek_k,
        "olek_d": olek_d,
        "olek_d_street": olek_d_street,
        "cemetery": cemetery,
    }


async def born_at(alice: Member, given: str, date: str, place_id: str) -> str:
    person = await alice.person(
        name(given, "Тестенко"), birth={"date": {"text": date}, "place_id": place_id}
    )
    return person["id"]


async def people_rows(alice: Member) -> dict[str, dict]:
    page = await alice.ok("GET", "/api/people", limit=200)
    return {item["id"]: item for item in page["items"]}


async def tree_people(alice: Member, focus: str) -> dict[str, dict]:
    tree = await alice.ok("GET", "/api/tree", focus=focus)
    return {person["id"]: person for person in tree["people"]}


async def test_a_street_shows_its_village_as_named_on_the_event_s_date(api_database):
    alice = await member(api_database, "alice")
    places = await archive(alice)
    old = await born_at(alice, "Ганна", "1938", places["street"]["id"])
    new = await born_at(alice, "Степан", "1990", places["street"]["id"])

    rows = await people_rows(alice)
    assert rows[old]["birth"]["place"]["settlement"] == "Красносілля"
    assert rows[new]["birth"]["place"]["settlement"] == "Зелена Долина"
    # The full chain stays for the person page and the event page.
    assert rows[old]["birth"]["place"]["name_then"].startswith("вул. Садова, 12, Красносілля")
    # The tree panel reads the tree's people.
    panel = await tree_people(alice, old)
    assert panel[old]["birth"]["place"]["settlement"] == "Красносілля"


async def test_on_this_day_shows_the_settlement(api_database):
    alice = await member(api_database, "alice")
    places = await archive(alice)
    today = datetime.now(UTC).date()
    day = f"{today.day} {MONTHS[today.month - 1]} {today.year - 30}"
    person = await born_at(alice, "Олена", day, places["church"]["id"])

    board = await alice.ok("GET", "/api/dashboard")
    ours = [item for item in board["on_this_day"] if person in {p["id"] for p in item["people"]}]
    assert [item["place"]["settlement"] for item in ours] == ["Зелена Долина"]


async def test_same_name_settlements_get_the_place_above_that_tells_them_apart(api_database):
    alice = await member(api_database, "alice")
    places = await archive(alice)
    in_k = await born_at(alice, "Іван", "1950", places["olek_k"]["id"])
    in_d = await born_at(alice, "Петро", "1951", places["olek_d_street"]["id"])
    unique = await born_at(alice, "Марія", "1952", places["village"]["id"])

    rows = await people_rows(alice)
    # Their raions are called the same too: one level more.
    assert rows[in_k]["birth"]["place"]["settlement"] == "Олександрівка, Кіровоградська обл."
    assert rows[in_d]["birth"]["place"]["settlement"] == "Олександрівка, Донецька обл."
    assert rows[unique]["birth"]["place"]["settlement"] == "Зелена Долина"

    # A third one in a raion of its own: the raion is enough for it.
    kherson = await place(alice, "Херсонська обл.", type="region")
    raion = await place(alice, "Бериславський р-н", type="district", parents=[inside(kherson)])
    third = await place(alice, "Олександрівка", parents=[inside(raion)])
    in_h = await born_at(alice, "Ольга", "1953", third["id"])
    rows = await people_rows(alice)
    assert rows[in_h]["birth"]["place"]["settlement"] == "Олександрівка, Бериславський р-н"
    assert rows[in_k]["birth"]["place"]["settlement"] == "Олександрівка, Кіровоградська обл."

    # A fourth in another raion of Kirovohrad oblast: the raion parts it from that one, the
    # oblast from Donetsk's, so the Kirovohrad one needs both (Rei r1 on #76).
    kirovohrad = places["kirovohrad"]
    znamianka = await place(
        alice, "Знам'янський р-н", type="district", parents=[inside(kirovohrad)]
    )
    fourth = await place(alice, "Олександрівка", parents=[inside(znamianka)])
    in_z = await born_at(alice, "Тарас", "1954", fourth["id"])
    rows = await people_rows(alice)
    assert rows[in_k]["birth"]["place"]["settlement"] == (
        "Олександрівка, Олександрівський р-н, Кіровоградська обл."
    )
    assert rows[in_d]["birth"]["place"]["settlement"] == "Олександрівка, Донецька обл."
    assert rows[in_z]["birth"]["place"]["settlement"] == "Олександрівка, Знам'янський р-н"
    assert rows[in_h]["birth"]["place"]["settlement"] == "Олександрівка, Бериславський р-н"


async def test_a_namesake_in_the_same_places_is_left_out(api_database):
    # Two Ivanivkas of one raion cannot be told apart; the raion still parts both from the
    # third elsewhere, and the oblast is not needed for it (Rei r3 nit on #76).
    alice = await member(api_database, "alice")
    kherson = await place(alice, "Херсонська обл.", type="region")
    beryslav = await place(alice, "Бериславський р-н", type="district", parents=[inside(kherson)])
    sumy = await place(alice, "Сумська обл.", type="region")
    sumy_raion = await place(alice, "Сумський р-н", type="district", parents=[inside(sumy)])
    one = await place(alice, "Іванівка", parents=[inside(beryslav)])
    two = await place(alice, "Іванівка", parents=[inside(beryslav)])
    three = await place(alice, "Іванівка", parents=[inside(sumy_raion)])
    people = [await born_at(alice, "Іван", "1950", village["id"]) for village in (one, two, three)]

    rows = await people_rows(alice)
    assert [rows[pid]["birth"]["place"]["settlement"] for pid in people] == [
        "Іванівка, Бериславський р-н",
        "Іванівка, Бериславський р-н",
        "Іванівка, Сумський р-н",
    ]


async def test_a_place_above_settlement_level_or_in_none_keeps_its_own_name(api_database):
    alice = await member(api_database, "alice")
    places = await archive(alice)
    in_raion = await born_at(alice, "Василь", "1900", places["lubny"]["id"])
    buried = await born_at(alice, "Федір", "1901", places["cemetery"]["id"])

    rows = await people_rows(alice)
    assert rows[in_raion]["birth"]["place"]["settlement"] == "Лубенський р-н"
    assert rows[buried]["birth"]["place"]["settlement"] == "Цвинтар біля траси"


async def test_the_people_row_city_is_the_tree_card_s(api_database):
    alice = await member(api_database, "alice")
    places = await archive(alice)
    moved = await born_at(alice, "Надія", "1938", places["street"]["id"])
    await residence(alice, moved, "FROM 1970", place_id=places["olek_d_street"]["id"])
    stayed = await born_at(alice, "Роман", "1940", places["church"]["id"])

    rows = await people_rows(alice)
    cards = await tree_people(alice, moved) | await tree_people(alice, stayed)
    # A residence beats the birth.
    assert rows[moved]["city"] == {
        "name": "Олександрівка, Донецька обл.",
        "place_id": places["olek_d"]["id"],
        "source": "residence",
    }
    # The birth without a residence, named as on its date.
    assert rows[stayed]["city"] == {
        "name": "Красносілля",
        "place_id": places["village"]["id"],
        "source": "birth",
    }
    assert {pid: cards[pid]["city"] for pid in (moved, stayed)} == {
        pid: rows[pid]["city"] for pid in (moved, stayed)
    }
