"""Merging a duplicate person into another (Misaka 19138 item 6): every fact of the
merged person ends up on the one that stays, families of one couple become one, the
graph rules refuse a merge they cannot take, an old link opens the survivor, and the
preview shows exactly what the merge then does. SQLite and PostgreSQL."""

from __future__ import annotations

import pytest

from tests.family_support import Member, member, name, vital
from tests.media_support import image_bytes, upload

pytestmark = pytest.mark.asyncio


@pytest.fixture
def file_store(tmp_path):
    from inator_backend_kit import DiskSpaceGuard

    from app.infrastructure.file_store import DiskFileStore, get_file_store
    from app.main import app

    store = DiskFileStore(tmp_path / "family-files", DiskSpaceGuard(tmp_path, 0))
    app.dependency_overrides[get_file_store] = lambda: store
    try:
        yield store
    finally:
        app.dependency_overrides.pop(get_file_store, None)


async def _event(alice: Member, kind: str, date: str | None, place: str | None = None, **target):
    participants = [{"person_id": target["person_id"]}] if "person_id" in target else []
    if "family_id" in target:
        participants = [{"family_id": target["family_id"]}]
    return await alice.ok(
        "POST",
        "/api/events",
        {
            "type": kind,
            "date": {"text": date} if date else None,
            "place_text": place,
            "participants": participants,
        },
    )


async def _source(alice: Member, title: str) -> str:
    return (await alice.ok("POST", "/api/sources", {"title": title}))["id"]


async def _cite(alice: Member, source_id: str, **target) -> dict:
    return await alice.ok("POST", "/api/citations", {"source_id": source_id, **target})


async def _merge(alice: Member, source: str, target: str) -> dict:
    return await alice.ok("POST", f"/api/people/{source}/merge", {"into": target})


def _event_rows(page: dict, kind: str) -> list[dict]:
    return [event for event in page["events"] if event["type"] == kind]


async def test_every_fact_of_the_merged_person_ends_up_on_the_one_that_stays(
    api_database, file_store
) -> None:
    alice = await member(api_database, "alice")
    # Іван Коваленко entered twice: once in Cyrillic (born 1890), once in Latin (1891).
    ivan = await alice.person(
        name("Іван", "Коваленко", "Петрович"),
        sex="male",
        birth=vital("1890", "Полтава"),
    )
    twin = await alice.person(
        name("Ivan", "Kovalenko", "Petrovych"),
        name("Іван", "Коваленко", "Петрович"),
        sex="male",
        birth=vital("1891", "Poltava"),
        death=vital("1950"),
        biography="A carpenter.",
    )
    ivan_id, twin_id = ivan["id"], twin["id"]
    book = await _source(alice, "Метрична книга")
    census = await _source(alice, "Census 1897")

    # The same residence on both (type, date, place), each with its own citation.
    mine = await _event(alice, "residence", "1897", "Полтава", person_id=ivan_id)
    theirs = await _event(alice, "residence", "1897", "Полтава", person_id=twin_id)
    await _cite(alice, book, event_id=mine["id"])
    await _cite(alice, census, event_id=theirs["id"])
    occupation = await _event(alice, "occupation", "1910", person_id=twin_id)
    await _cite(alice, census, person_id=twin_id)
    twin_page = await alice.ok("GET", f"/api/people/{twin_id}")
    latin = twin_page["names"][0]
    await _cite(alice, book, person_name_id=latin["id"])

    # Relatives: the twin's parents, wife and son; the twin is alice's Home person.
    father = await alice.person(name("Петро", "Коваленко"), sex="male")
    mother = await alice.person(name("Ганна"), sex="female")
    wife = await alice.person(name("Марія", "Бондар"), sex="female")
    son = await alice.person(name("Микола", "Коваленко"), sex="male")
    parents = await alice.ok(
        "POST",
        "/api/families",
        {
            "partner1_id": father["id"],
            "partner2_id": mother["id"],
            "children": [{"person_id": twin_id}],
        },
    )
    await _cite(alice, book, family_id=parents["id"], child_id=twin_id)
    marriage = await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": twin_id, "partner2_id": wife["id"], "children": [{"person_id": son["id"]}]},
    )
    await alice.ok("PUT", "/api/me/home-person", {"person_id": twin_id})

    # A photo of the twin, cut as their portrait (Ivan has none).
    status, photo = await upload(alice, image_bytes(size=(400, 400)), "ivan.png", person_id=twin_id)
    assert status == 201, photo
    await alice.ok(
        "PUT",
        f"/api/people/{twin_id}/portrait",
        {"media_id": photo["id"], "crop": {"x": 0, "y": 0, "w": 0.5, "h": 0.5}},
    )

    answer = await _merge(alice, twin_id, ivan_id)
    after = answer["person"]
    assert after["id"] == ivan_id
    assert answer["moves"] == {
        "names": 1,
        "names_same": 1,
        "events": 3,  # birth 1891, death, occupation
        "events_same": 1,  # the residence
        "families": 1,
        "families_joined": 0,
        "parents": 1,
        "citations": 1,
        "media": 1,
        "portrait": "taken",
        "home": 1,
        "missing_media": 0,
    }

    # Names: Ivan's stays first; the Latin one becomes another name with its citation;
    # the identical Cyrillic one is there once.
    assert [n["display"] for n in after["names"]] == [
        "Іван Петрович Коваленко",
        "Ivan Petrovych Kovalenko",
    ]
    assert [c["source"]["id"] for c in after["names"][1]["citations"]] == [book]

    # Births compete (a conflict, Ivan's stays preferred); the residence is one event
    # with both citations; the occupation and the death moved.
    births = _event_rows(after, "birth")
    assert len(births) == 2 and "birth" in after["conflicts"]
    assert after["birth"]["date"]["display"] == "1890"
    (residence,) = _event_rows(after, "residence")
    assert residence["id"] == mine["id"]
    assert sorted(c["source"]["id"] for c in residence["citations"]) == sorted([book, census])
    assert [e["id"] for e in _event_rows(after, "occupation")] == [occupation["id"]]
    assert after["death"]["date"]["display"] == "1950"
    assert [c["source"]["id"] for c in after["citations"]] == [census]

    # Family: parents (with the link's citation), wife and son.
    (born_into,) = after["relatives"]["parents"]
    assert born_into["family_id"] == parents["id"]
    assert {p["person"]["id"] for p in born_into["parents"]} == {father["id"], mother["id"]}
    assert [c["source"]["id"] for c in born_into["citations"]] == [book]
    (own,) = after["relatives"]["families"]
    assert own["family_id"] == marriage["id"]
    assert own["partner"]["id"] == wife["id"]
    assert [child["person"]["id"] for child in own["children"]] == [son["id"]]

    # Photo, portrait, Home person, the other fields.
    assert [m["id"] for m in after["media"]] == [photo["id"]]
    assert after["portrait_url"] is not None
    assert (await alice.ok("GET", "/api/me/home-person"))["person"]["id"] == ivan_id
    assert after["biography"] == "A carpenter."

    # The old link opens the survivor; the tree focused on it shows the survivor.
    old = await alice.ok("GET", f"/api/people/{twin_id}")
    assert old["id"] == ivan_id
    tree = await alice.ok("GET", "/api/tree", focus=twin_id)
    assert tree["focus_id"] == ivan_id
    # The relatives' pages and the people list know only the survivor.
    son_page = await alice.ok("GET", f"/api/people/{son['id']}")
    (son_parents,) = son_page["relatives"]["parents"]
    assert {p["person"]["id"] for p in son_parents["parents"]} == {ivan_id, wife["id"]}
    listed = await alice.ok("GET", "/api/people", q="Kovalenko Ivan")
    assert [p["id"] for p in listed["items"]] == [ivan_id]


async def test_two_families_of_the_same_couple_become_one(api_database, file_store) -> None:
    alice = await member(api_database, "alice")
    petro = await alice.person(name("Петро", "Мельник"), sex="male")
    petro_twin = await alice.person(name("Petro", "Melnyk"), sex="male")
    oksana = await alice.person(name("Оксана"), sex="female")
    first = await alice.person(name("Андрій", "Мельник"), sex="male")
    second = await alice.person(name("Олена", "Мельник"), sex="female")
    ours = await alice.ok(
        "POST",
        "/api/families",
        {
            "partner1_id": petro["id"],
            "partner2_id": oksana["id"],
            "children": [{"person_id": first["id"]}],
        },
    )
    theirs = await alice.ok(
        "POST",
        "/api/families",
        {
            "partner1_id": oksana["id"],
            "partner2_id": petro_twin["id"],
            "children": [{"person_id": second["id"]}],
        },
    )
    wedding = await _event(alice, "marriage", "1912", "Лубни", family_id=theirs["id"])
    await _event(alice, "marriage", "1912", "Лубни", family_id=ours["id"])

    answer = await _merge(alice, petro_twin["id"], petro["id"])
    assert answer["moves"]["families_joined"] == 1
    (family,) = answer["person"]["relatives"]["families"]
    assert family["family_id"] == ours["id"]
    assert family["partner"]["id"] == oksana["id"]
    assert sorted(child["person"]["id"] for child in family["children"]) == sorted(
        [first["id"], second["id"]]
    )
    # The identical wedding is one event.
    assert family["marriage"]["date"]["display"] == "1912"
    marriages = [
        event
        for event in (await alice.ok("GET", f"/api/people/{oksana['id']}"))["events"]
        if event["type"] == "marriage"
    ]
    assert len(marriages) == 1
    status, *_ = await alice.call("GET", f"/api/events/{wedding['id']}")
    assert status == 404
    status, *_ = await alice.call("GET", f"/api/families/{theirs['id']}")
    assert status == 404
    child = await alice.ok("GET", f"/api/people/{second['id']}")
    (born_into,) = child["relatives"]["parents"]
    assert born_into["family_id"] == ours["id"]


async def test_the_merges_the_graph_cannot_take_are_refused(api_database, file_store) -> None:
    alice = await member(api_database, "alice")
    grandfather = await alice.person(name("Григорій"), sex="male")
    father = await alice.person(name("Петро"), sex="male")
    son = await alice.person(name("Микола"), sex="male")
    wife = await alice.person(name("Марія"), sex="female")
    await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": grandfather["id"], "children": [{"person_id": father["id"]}]},
    )
    await alice.ok(
        "POST",
        "/api/families",
        {
            "partner1_id": father["id"],
            "partner2_id": wife["id"],
            "children": [{"person_id": son["id"]}],
        },
    )
    # Two different birth families for two people.
    a, b, c, d = [await alice.person(name(given)) for given in ("А", "Б", "В", "Г")]
    x = await alice.person(name("Хома"))
    y = await alice.person(name("Хома"))
    for one, two, child in ((a, b, x), (c, d, y)):
        await alice.ok(
            "POST",
            "/api/families",
            {
                "partner1_id": one["id"],
                "partner2_id": two["id"],
                "children": [{"person_id": child["id"]}],
            },
        )

    cases = [
        (father, father, "person.merge_self"),
        (grandfather, son, "person.merge_loop"),  # an ancestor
        (son, grandfather, "person.merge_loop"),  # a descendant
        (father, wife, "person.merge_couple"),
        (x, y, "person.merge_birth_parents"),
    ]
    for source, target, code in cases:
        for path in ("merge-preview", "merge"):
            status, found, params = await alice.refused(
                "POST", f"/api/people/{source['id']}/{path}", {"into": target["id"]}
            )
            assert (status, found, params.get("path")) == (422, code, "into"), (path, code)
    # Nothing changed.
    page = await alice.ok("GET", f"/api/people/{father['id']}")
    assert page["id"] == father["id"]
    status, found, _params = await alice.refused(
        "POST",
        f"/api/people/{father['id']}/merge",
        {"into": "00000000-0000-7000-8000-000000000000"},
    )
    assert (status, found) == (404, "person.not_found")


async def test_the_preview_changes_nothing_and_matches_the_merge(api_database, file_store) -> None:
    alice = await member(api_database, "alice")
    one = await alice.person(name("Ольга", "Шевченко"), birth=vital("1901"))
    two = await alice.person(name("Olha", "Shevchenko"), birth=vital("ABT 1902"))
    preview = await alice.ok("POST", f"/api/people/{two['id']}/merge-preview", {"into": one["id"]})
    assert len(_event_rows(preview["person"], "birth")) == 2
    # Still two people, as they were.
    assert (await alice.ok("GET", f"/api/people/{two['id']}"))["id"] == two["id"]
    assert len(_event_rows(await alice.ok("GET", f"/api/people/{one['id']}"), "birth")) == 1
    merged = await _merge(alice, two["id"], one["id"])
    assert merged["moves"] == preview["moves"]
    assert [n["display"] for n in merged["person"]["names"]] == [
        n["display"] for n in preview["person"]["names"]
    ]


async def test_a_survivor_merged_again_keeps_the_old_links_working(
    api_database, file_store
) -> None:
    alice = await member(api_database, "alice")
    a, b, c = [await alice.person(name("Тарас", f"Бойко{i}")) for i in range(3)]
    await _merge(alice, a["id"], b["id"])
    await _merge(alice, b["id"], c["id"])
    for old in (a, b):
        assert (await alice.ok("GET", f"/api/people/{old['id']}"))["id"] == c["id"]
    # A survivor deleted: the old links answer "not found".
    await alice.ok("DELETE", f"/api/people/{c['id']}")
    status, found, _ = await alice.refused("GET", f"/api/people/{a['id']}")
    assert (status, found) == (404, "person.not_found")


async def test_another_archives_people_cannot_be_merged(api_database, file_store) -> None:

    alice = await member(api_database, "alice")
    one = await alice.person(name("Ярема"))
    two = await alice.person(name("Ярема"))
    stranger = await member(api_database, "bob")
    status, *_ = await stranger.call("POST", f"/api/people/{two['id']}/merge", {"into": one["id"]})
    assert status == 404  # another archive's people do not exist for bob


async def test_a_joined_family_keeps_the_earliest_marriage_as_preferred(
    api_database, file_store
) -> None:
    # Lists show «5 Mar 1990» above «abt. 1990» (19263), but the preferred claim of a
    # joined family is still the earliest by day: «abt. 1990» starts on 1 Jan 1990.
    alice = await member(api_database, "alice")
    petro = await alice.person(name("Петро", "Мельник"), sex="male")
    petro_twin = await alice.person(name("Petro", "Melnyk"), sex="male")
    oksana = await alice.person(name("Оксана"), sex="female")
    ours = await alice.ok(
        "POST", "/api/families", {"partner1_id": petro["id"], "partner2_id": oksana["id"]}
    )
    theirs = await alice.ok(
        "POST", "/api/families", {"partner1_id": oksana["id"], "partner2_id": petro_twin["id"]}
    )
    await _event(alice, "marriage", "5 MAR 1990", "Лубни", family_id=ours["id"])
    await _event(alice, "marriage", "ABT 1990", "Полтава", family_id=theirs["id"])

    answer = await _merge(alice, petro_twin["id"], petro["id"])
    (family,) = answer["person"]["relatives"]["families"]
    assert family["marriage"]["date"]["display"] == "abt. 1990"


async def test_events_that_differ_only_in_their_description_stay_two(
    api_database, file_store
) -> None:
    # Audit 2 B-P1-1: «Teacher» and «Carpenter» in 1920 are two claims, not one event;
    # only the really equal occupation of 1910 becomes one, with the citations of both.
    alice = await member(api_database, "alice")
    one = await alice.person(name("Іван", "Вигаданий"))
    two = await alice.person(name("Ivan", "Vyhadanyi"))
    school = await _source(alice, "School register")
    guild = await _source(alice, "Guild roll")
    ids = {}
    for person, year, description, source in (
        (one, "1920", "Teacher", school),
        (two, "1920", "Carpenter", guild),
        (one, "1910", "Teacher", school),
        (two, "1910", "Teacher", guild),
    ):
        event = await alice.ok(
            "POST",
            "/api/events",
            {
                "type": "occupation",
                "description": description,
                "date": {"text": year},
                "participants": [{"person_id": person["id"]}],
            },
        )
        await _cite(alice, source, event_id=event["id"])
        ids[(person["id"], year)] = event["id"]

    preview = await alice.ok("POST", f"/api/people/{two['id']}/merge-preview", {"into": one["id"]})
    assert (preview["moves"]["events"], preview["moves"]["events_same"]) == (1, 1)
    answer = await _merge(alice, two["id"], one["id"])
    assert answer["moves"] == preview["moves"]

    occupations = {
        (event["date"]["display"], event["description"]): event
        for event in _event_rows(answer["person"], "occupation")
    }
    assert sorted(occupations) == [("1910", "Teacher"), ("1920", "Carpenter"), ("1920", "Teacher")]
    sources = {key: [c["source"]["id"] for c in e["citations"]] for key, e in occupations.items()}
    # Each claim keeps the citation that supports it; the equal pair has both.
    assert sources[("1920", "Teacher")] == [school]
    assert sources[("1920", "Carpenter")] == [guild]
    assert sorted(sources[("1910", "Teacher")]) == sorted([school, guild])
    assert occupations[("1920", "Carpenter")]["id"] == ids[(two["id"], "1920")]


async def _disagreeing_families(alice: Member) -> dict:
    """Petro and Oksana with their son Ivan; Petro entered again (Petro Melnyk) with
    Oksana and Ivan, and there Ivan is Petro's adopted son (audit 2 B-P2-3)."""

    petro = await alice.person(name("Петро", "Мельник"), sex="male")
    twin = await alice.person(name("Petro", "Melnyk"), sex="male")
    oksana = await alice.person(name("Оксана", "Мельник"), sex="female")
    ivan = await alice.person(name("Іван", "Мельник"), sex="male")
    family = await alice.ok(
        "POST",
        "/api/families",
        {
            "partner1_id": petro["id"],
            "partner2_id": oksana["id"],
            "children": [{"person_id": ivan["id"]}],
        },
    )
    await alice.ok(
        "POST",
        "/api/families",
        {
            "partner1_id": oksana["id"],
            "partner2_id": twin["id"],
            "children": [{"person_id": ivan["id"], "relation2": "adopted"}],
        },
    )
    return {"petro": petro, "twin": twin, "oksana": oksana, "ivan": ivan, "family": family}


async def _relation_to(alice: Member, child: dict, parent: dict) -> str:
    page = await alice.ok("GET", f"/api/people/{child['id']}")
    return next(
        p["relation"]
        for family in page["relatives"]["parents"]
        for p in family["parents"]
        if p["person"]["id"] == parent["id"]
    )


async def test_joined_families_that_disagree_on_a_child_list_it_and_keep_the_kept_claim(
    api_database, file_store
) -> None:
    alice = await member(api_database, "alice")
    people = await _disagreeing_families(alice)
    petro, twin, ivan = people["petro"], people["twin"], people["ivan"]
    preview = await alice.ok(
        "POST", f"/api/people/{twin['id']}/merge-preview", {"into": petro["id"]}
    )
    assert preview["relation_conflicts"] == [
        {
            "family_id": people["family"]["id"],
            "child_id": ivan["id"],
            "child_name": "Іван Мельник",
            "parent_id": petro["id"],
            "parent_name": "Петро Мельник",
            "co_parent_name": "Оксана Мельник",
            "kept": "birth",
            "other": "adopted",
            "chosen": "birth",
        }
    ]
    merged = await _merge(alice, twin["id"], petro["id"])
    assert merged["relation_conflicts"] == preview["relation_conflicts"]
    assert await _relation_to(alice, ivan, petro) == "birth"


async def test_the_other_claim_picked_for_a_merge_is_the_one_kept(api_database, file_store) -> None:
    alice = await member(api_database, "alice")
    people = await _disagreeing_families(alice)
    petro, twin, ivan = people["petro"], people["twin"], people["ivan"]
    choice = {
        "family_id": people["family"]["id"],
        "child_id": ivan["id"],
        "parent_id": petro["id"],
        "relation": "adopted",
    }
    body = {"into": petro["id"], "relations": [choice]}
    preview = await alice.ok("POST", f"/api/people/{twin['id']}/merge-preview", body)
    assert preview["relation_conflicts"][0]["chosen"] == "adopted"
    await alice.ok("POST", f"/api/people/{twin['id']}/merge", body)
    assert await _relation_to(alice, ivan, petro) == "adopted"
    assert await _relation_to(alice, ivan, people["oksana"]) == "birth"


async def _duplicate_child(alice: Member, ivan_link: dict | None = None, **twin_link: str) -> dict:
    """Petro and Oksana with their son Ivan, and Ivan entered again in the same family."""

    petro = await alice.person(name("Петро", "Мельник"), sex="male")
    oksana = await alice.person(name("Оксана", "Мельник"), sex="female")
    ivan = await alice.person(name("Іван", "Мельник"), sex="male")
    twin = await alice.person(name("Ivan", "Melnyk"), sex="male")
    family = await alice.ok(
        "POST",
        "/api/families",
        {
            "partner1_id": petro["id"],
            "partner2_id": oksana["id"],
            "children": [
                {"person_id": ivan["id"], **(ivan_link or {})},
                {"person_id": twin["id"], **twin_link},
            ],
        },
    )
    return {"petro": petro, "oksana": oksana, "ivan": ivan, "twin": twin, "family": family}


async def test_a_duplicate_child_in_one_family_asks_and_keeps_the_survivor_s_relation(
    api_database, file_store
) -> None:
    alice = await member(api_database, "alice")
    people = await _duplicate_child(alice, relation1="adopted")
    petro, ivan, twin = people["petro"], people["ivan"], people["twin"]

    preview = await alice.ok(
        "POST", f"/api/people/{twin['id']}/merge-preview", {"into": ivan["id"]}
    )

    assert preview["relation_conflicts"] == [
        {
            "family_id": people["family"]["id"],
            "child_id": ivan["id"],
            "child_name": "Іван Мельник",
            "parent_id": petro["id"],
            "parent_name": "Петро Мельник",
            "co_parent_name": "Оксана Мельник",
            "kept": "birth",
            "other": "adopted",
            "chosen": "birth",
        }
    ]
    merged = await _merge(alice, twin["id"], ivan["id"])
    assert merged["relation_conflicts"] == preview["relation_conflicts"]
    assert await _relation_to(alice, ivan, petro) == "birth"


async def test_the_other_relation_picked_for_a_duplicate_child_is_the_one_kept(
    api_database, file_store
) -> None:
    alice = await member(api_database, "alice")
    people = await _duplicate_child(alice, relation1="adopted", relation2="foster")
    petro, oksana, ivan, twin = people["petro"], people["oksana"], people["ivan"], people["twin"]
    choice = {
        "family_id": people["family"]["id"],
        "child_id": ivan["id"],
        "parent_id": petro["id"],
        "relation": "adopted",
    }
    body = {"into": ivan["id"], "relations": [choice]}

    preview = await alice.ok("POST", f"/api/people/{twin['id']}/merge-preview", body)

    assert [(row["parent_id"], row["chosen"]) for row in preview["relation_conflicts"]] == [
        (petro["id"], "adopted"),
        (oksana["id"], "birth"),
    ]
    await alice.ok("POST", f"/api/people/{twin['id']}/merge", body)
    assert await _relation_to(alice, ivan, petro) == "adopted"
    assert await _relation_to(alice, ivan, oksana) == "birth"


async def test_a_duplicate_child_that_agrees_is_not_asked_about(api_database, file_store) -> None:
    alice = await member(api_database, "alice")
    people = await _duplicate_child(alice)

    preview = await alice.ok(
        "POST", f"/api/people/{people['twin']['id']}/merge-preview", {"into": people["ivan"]["id"]}
    )

    assert preview["relation_conflicts"] == []


async def test_each_row_of_a_duplicate_child_names_the_parent_s_partner(
    api_database, file_store
) -> None:
    alice = await member(api_database, "alice")
    people = await _duplicate_child(
        alice,
        ivan_link={"relation1": "adopted", "relation2": "adopted"},
        relation1="foster",
        relation2="foster",
    )
    preview = await alice.ok(
        "POST", f"/api/people/{people['twin']['id']}/merge-preview", {"into": people["ivan"]["id"]}
    )
    assert [
        (row["parent_name"], row["co_parent_name"]) for row in preview["relation_conflicts"]
    ] == [
        ("Петро Мельник", "Оксана Мельник"),
        ("Оксана Мельник", "Петро Мельник"),
    ]


async def test_a_duplicate_child_s_relation_pick_counts_for_the_birth_parent_rule(
    api_database, file_store
) -> None:
    # Ivan is adopted by Petro and has a second birth parent elsewhere: picking the twin's
    # «birth» for Petro would give him three.
    alice = await member(api_database, "alice")
    people = await _duplicate_child(alice, ivan_link={"relation1": "adopted"})
    petro, ivan, twin = people["petro"], people["ivan"], people["twin"]
    other = await alice.person(name("Марія", "Мельник"), sex="female")
    await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": other["id"], "children": [{"person_id": ivan["id"]}]},
    )

    choice = {
        "family_id": people["family"]["id"],
        "child_id": ivan["id"],
        "parent_id": petro["id"],
        "relation": "birth",
    }
    words = await _refusal_words(alice, "merge", twin, {"into": ivan["id"], "relations": [choice]})
    assert words.endswith("Merge the parents first, or try the other answer")

    await _merge(alice, twin["id"], ivan["id"])
    assert await _relation_to(alice, ivan, petro) == "adopted"


async def _refusal_words(alice: Member, path: str, source: dict, payload: dict) -> str:
    status, body, _cookies = await alice.call("POST", f"/api/people/{source['id']}/{path}", payload)
    assert (status, body["detail"]["code"]) == (422, "person.merge_birth_parents")
    return body["detail"]["message"]


async def test_a_birth_parent_refusal_names_only_the_ways_out_that_exist(
    api_database, file_store
) -> None:
    alice = await member(api_database, "alice")
    first = "They have different birth parents: merged, the person would have more than two. "
    first += "Merge the parents first"

    # No shared family: nothing to answer, and the swap breaks the same rule.
    a, b, c = [await alice.person(name(given)) for given in ("А", "Б", "В")]
    x = await alice.person(name("Хома"))
    y = await alice.person(name("Хома"))
    await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": a["id"], "partner2_id": b["id"], "children": [{"person_id": x["id"]}]},
    )
    await alice.ok(
        "POST", "/api/families", {"partner1_id": c["id"], "children": [{"person_id": y["id"]}]}
    )
    for source, target in ((x, y), (y, x)):
        for path in ("merge-preview", "merge"):
            assert await _refusal_words(alice, path, source, {"into": target["id"]}) == first

    # Ivan's birth link to Petro with the twin's birth parent makes three, the twin's
    # adopted link makes two: the swap is the way out.
    petro = await alice.person(name("Петро", "Мельник"), sex="male")
    ivan = await alice.person(name("Іван", "Мельник"), sex="male")
    twin = await alice.person(name("Ivan", "Melnyk"), sex="male")
    await alice.ok(
        "POST",
        "/api/families",
        {
            "partner1_id": petro["id"],
            "children": [
                {"person_id": ivan["id"]},
                {"person_id": twin["id"], "relation1": "adopted"},
            ],
        },
    )
    for given, child in (("Марія", ivan), ("Ольга", twin)):
        parent = await alice.person(name(given, "Мельник"), sex="female")
        await alice.ok(
            "POST",
            "/api/families",
            {"partner1_id": parent["id"], "children": [{"person_id": child["id"]}]},
        )
    words = await _refusal_words(alice, "merge-preview", twin, {"into": ivan["id"]})
    assert words == f"{first}, or try keeping the other person"
    await alice.ok("POST", f"/api/people/{ivan['id']}/merge-preview", {"into": twin["id"]})


async def test_a_duplicate_child_s_pick_reads_each_parent_with_the_twin_listed_first(
    api_database, file_store
) -> None:
    # The twin's link comes first in the family, and the pick is about the second parent.
    alice = await member(api_database, "alice")
    petro = await alice.person(name("Петро", "Мельник"), sex="male")
    oksana = await alice.person(name("Оксана", "Мельник"), sex="female")
    ivan = await alice.person(name("Іван", "Мельник"), sex="male")
    twin = await alice.person(name("Ivan", "Melnyk"), sex="male")
    family = await alice.ok(
        "POST",
        "/api/families",
        {
            "partner1_id": petro["id"],
            "partner2_id": oksana["id"],
            "children": [
                {"person_id": twin["id"], "relation1": "foster"},
                {"person_id": ivan["id"], "relation2": "adopted"},
            ],
        },
    )
    other = await alice.person(name("Марія", "Мельник"), sex="female")
    await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": other["id"], "children": [{"person_id": ivan["id"]}]},
    )
    choice = {
        "family_id": family["id"],
        "child_id": ivan["id"],
        "parent_id": oksana["id"],
        "relation": "birth",
    }

    status, code, _ = await alice.refused(
        "POST", f"/api/people/{twin['id']}/merge", {"into": ivan["id"], "relations": [choice]}
    )

    assert (status, code) == (422, "person.merge_birth_parents")
    await _merge(alice, twin["id"], ivan["id"])
    assert await _relation_to(alice, ivan, oksana) == "adopted"


async def test_a_duplicate_child_in_two_families_of_one_parent_is_asked_once_per_family(
    api_database, file_store
) -> None:
    # Rei r1 on #219: keyed by child and parent alone, the last row's answer won in both
    # families, and the preview had shown something else.
    alice = await member(api_database, "alice")
    petro = await alice.person(name("Петро", "Мельник"), sex="male")
    oksana = await alice.person(name("Оксана", "Мельник"), sex="female")
    maria = await alice.person(name("Марія", "Мельник"), sex="female")
    ivan = await alice.person(name("Іван", "Мельник"), sex="male")
    twin = await alice.person(name("Ivan", "Melnyk"), sex="male")

    async def family_with(partner: dict, ours: str, theirs: str) -> dict:
        return await alice.ok(
            "POST",
            "/api/families",
            {
                "partner1_id": petro["id"],
                "partner2_id": partner["id"],
                "children": [
                    {"person_id": ivan["id"], "relation1": ours, "relation2": "foster"},
                    {"person_id": twin["id"], "relation1": theirs, "relation2": "foster"},
                ],
            },
        )

    first = await family_with(oksana, "adopted", "foster")
    second = await family_with(maria, "foster", "adopted")

    preview = await alice.ok(
        "POST", f"/api/people/{twin['id']}/merge-preview", {"into": ivan["id"]}
    )
    rows = {row["family_id"]: row for row in preview["relation_conflicts"]}
    assert (rows[first["id"]]["chosen"], rows[first["id"]]["co_parent_name"]) == (
        "adopted",
        "Оксана Мельник",
    )
    assert (rows[second["id"]]["chosen"], rows[second["id"]]["co_parent_name"]) == (
        "foster",
        "Марія Мельник",
    )

    # What the dialog sends when the member leaves the preview's answers: each stands.
    merged = await alice.ok(
        "POST",
        f"/api/people/{twin['id']}/merge",
        {
            "into": ivan["id"],
            "relations": [
                {
                    "family_id": row["family_id"],
                    "child_id": row["child_id"],
                    "parent_id": row["parent_id"],
                    "relation": row["chosen"],
                }
                for row in preview["relation_conflicts"]
            ],
        },
    )

    assert merged["relation_conflicts"] == preview["relation_conflicts"]
    page = await alice.ok("GET", f"/api/people/{ivan['id']}")
    relation = {
        family["family_id"]: next(
            parent["relation"]
            for parent in family["parents"]
            if parent["person"]["id"] == petro["id"]
        )
        for family in page["relatives"]["parents"]
    }
    assert relation == {first["id"]: "adopted", second["id"]: "foster"}


async def test_a_merge_choice_that_is_not_one_of_the_claims_is_refused(
    api_database, file_store
) -> None:
    alice = await member(api_database, "alice")
    people = await _disagreeing_families(alice)
    petro, twin, ivan, oksana = people["petro"], people["twin"], people["ivan"], people["oksana"]
    family = people["family"]["id"]
    for choice in (
        {
            "family_id": family,
            "child_id": ivan["id"],
            "parent_id": petro["id"],
            "relation": "foster",
        },
        {
            "family_id": family,
            "child_id": ivan["id"],
            "parent_id": oksana["id"],
            "relation": "birth",
        },
        # The right claim, of a family it was not asked about.
        {
            "family_id": ivan["id"],
            "child_id": ivan["id"],
            "parent_id": petro["id"],
            "relation": "adopted",
        },
    ):
        status, code, _ = await alice.refused(
            "POST", f"/api/people/{twin['id']}/merge", {"into": petro["id"], "relations": [choice]}
        )
        assert (status, code) == (422, "person.merge_relation_choice")
    # Nothing merged.
    assert (await alice.ok("GET", f"/api/people/{twin['id']}"))["id"] == twin["id"]
