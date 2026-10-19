"""Proof states: one rule on every payload. A conflict beats a citation, a
name's citation confirms that name only, and a person is sourced by any
citation about them, a child link included."""

from __future__ import annotations

import pytest

from tests.family_support import kovalenko, member

pytestmark = pytest.mark.asyncio


def by_id(items: list[dict]) -> dict[str, dict]:
    return {item["id"]: item for item in items}


async def test_proof_states_on_the_person_page_and_events(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    s1 = await alice.ok("POST", "/api/sources", {"title": "Metric book", "kind": "church_record"})
    s2 = await alice.ok("POST", "/api/sources", {"title": "Military card"})
    birth, card = family.events["mykola.birth"], family.events["mykola.birth_card"]
    for event_id, source_id in (
        (birth, s1["id"]),
        (card, s2["id"]),
        (family.events["mykola.service"], s2["id"]),
    ):
        await alice.ok("POST", "/api/citations", {"source_id": source_id, "event_id": event_id})

    page = await alice.ok("GET", f"/api/people/{family['mykola']}")
    events = by_id(page["events"])
    # 1921 against 1923: both claims stay conflicting though each is cited.
    assert events[birth]["proof"] == events[card]["proof"] == "conflicting"
    assert events[family.events["mykola.service"]]["proof"] == "confirmed"
    assert events[family.events["mykola.marriage"]]["proof"] == "unconfirmed"
    assert [c["source"]["label"] for c in events[birth]["citations"]] == ["S1"]
    # The same on the event and the family payloads.
    assert (await alice.ok("GET", f"/api/events/{card}"))["proof"] == "conflicting"
    union = await alice.ok("GET", f"/api/families/{family.families['mykola']}")
    assert [e["proof"] for e in union["events"]] == ["unconfirmed"]

    # Make the claims agree: the card now says 1921 too.
    await alice.ok("PATCH", f"/api/events/{card}", {"date": {"text": "1921"}})
    page = await alice.ok("GET", f"/api/people/{family['mykola']}")
    assert by_id(page["events"])[card]["proof"] == "confirmed"
    assert page["conflict"] is False

    # An uncited claim in a conflict is conflicting, not unconfirmed.
    await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "death",
            "date": {"text": "1940"},
            "participants": [{"person_id": family["olha"]}],
        },
    )
    await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "death",
            "date": {"text": "1950"},
            "participants": [{"person_id": family["olha"]}],
        },
    )
    olha = await alice.ok("GET", f"/api/people/{family['olha']}")
    assert sorted(e["proof"] for e in olha["events"] if e["type"] == "death") == [
        "conflicting",
        "conflicting",
    ]


async def test_a_name_citation_confirms_that_name_only(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    s1 = await alice.ok("POST", "/api/sources", {"title": "Metric book"})
    kateryna = await alice.ok("GET", f"/api/people/{family['kateryna']}")
    married, birth_name = kateryna["names"]
    await alice.ok(
        "POST", "/api/citations", {"source_id": s1["id"], "person_name_id": birth_name["id"]}
    )
    kateryna = await alice.ok("GET", f"/api/people/{family['kateryna']}")
    assert [n["proof"] for n in kateryna["names"]] == ["unconfirmed", "confirmed"]
    assert {e["proof"] for e in kateryna["events"]} == {"unconfirmed"}
    assert kateryna["sourced"] is True
    # Birth, death and the 1936 marriage.
    assert (kateryna["unsourced_names"], kateryna["unsourced_events"]) == (1, 3)
    assert married["id"] == kateryna["names"][0]["id"]


async def test_sourced_reaches_the_person_through_a_child_link(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    s1 = await alice.ok("POST", "/api/sources", {"title": "Metric book"})

    tree = await alice.ok("GET", "/api/tree", focus=family["lidiia"], up="1", down="0")
    nodes = {p["id"]: p for p in tree["people"]}
    assert not nodes[family["lidiia"]]["sourced"]

    await alice.ok(
        "POST",
        "/api/citations",
        {
            "source_id": s1["id"],
            "family_id": family.families["stepan"],
            "child_id": family["lidiia"],
        },
    )
    tree = await alice.ok("GET", "/api/tree", focus=family["lidiia"], up="1", down="0")
    nodes = {p["id"]: p for p in tree["people"]}
    # The link is the child's evidence; her parents are not sourced by it.
    assert nodes[family["lidiia"]]["sourced"] is True
    assert nodes[family["stepan"]]["sourced"] is False
    assert nodes[family["kateryna"]]["sourced"] is False
    lidiia = await alice.ok("GET", f"/api/people/{family['lidiia']}")
    assert [c["source"]["label"] for c in lidiia["relatives"]["parents"][0]["citations"]] == ["S1"]
    assert [s["supports"] for s in lidiia["sources"]] == [
        ["Child of Stepan Bondar & Kateryna Fedorivna Bondar"]
    ]

    # A family citation sources both partners; a family event too.
    await alice.ok(
        "POST",
        "/api/citations",
        {"source_id": s1["id"], "event_id": family.events["stepan.marriage"]},
    )
    stepan = await alice.ok("GET", f"/api/people/{family['stepan']}")
    assert stepan["sourced"] is True
    lists = await alice.ok("GET", "/api/people", q="Bondar")
    assert {p["display_name"]: p["sourced"] for p in lists["items"]} == {
        "Kateryna Fedorivna Bondar": True,
        "Lidiia Stepanivna Bondar": True,
        "Stepan Bondar": True,
    }


async def test_a_godparent_part_does_not_source_the_godparent(api_database):
    """The person page lists sources by the same rule as sourced: only the
    person's own facts count, not a part as witness or godparent."""

    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    s1 = await alice.ok("POST", "/api/sources", {"title": "Metric book"})
    await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "baptism",
            "date": {"text": "1925"},
            "participants": [
                {"person_id": family["lidiia"]},
                {"person_id": family["olha"], "role": "godparent"},
            ],
            "citations": [{"source_id": s1["id"]}],
        },
    )

    godparent = await alice.ok("GET", f"/api/people/{family['olha']}")
    baptism = next(e for e in godparent["events"] if e["type"] == "baptism")
    assert baptism["role"] == "godparent" and baptism["proof"] == "confirmed"
    assert godparent["sources"] == []
    assert godparent["sourced"] is False
    child = await alice.ok("GET", f"/api/people/{family['lidiia']}")
    assert [s["supports"] for s in child["sources"]] == [["Baptism · 1925"]]
    assert child["sourced"] is True


async def test_dashboard_counts_and_the_unsourced_filter_agree(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    before = (await alice.ok("GET", "/api/dashboard"))["research"]
    s1 = await alice.ok("POST", "/api/sources", {"title": "Interview with Olha"})
    olha = await alice.ok("GET", f"/api/people/{family['olha']}")
    # Olha has one name and one event: citing both leaves her nothing unsourced.
    await alice.ok(
        "POST", "/api/citations", {"source_id": s1["id"], "person_name_id": olha["names"][0]["id"]}
    )
    await alice.ok(
        "POST",
        "/api/citations",
        {"source_id": s1["id"], "event_id": family.events["olha.birth"], "page": "00:12"},
    )
    # Two citations of one event count it once.
    await alice.ok(
        "POST", "/api/citations", {"source_id": s1["id"], "event_id": family.events["olha.birth"]}
    )
    board = await alice.ok("GET", "/api/dashboard")
    after = board["research"]
    assert after["unsourced_events"] == before["unsourced_events"] - 1
    assert after["unsourced_names"] == before["unsourced_names"] - 1
    assert after["unsourced_facts"] == after["unsourced_events"] + after["unsourced_names"]
    assert after["unsourced_people"] == before["unsourced_people"] - 1
    assert after["without_sources"] == before["without_sources"] - 1
    assert board["totals"]["sources"] == 1

    listed = await alice.ok("GET", "/api/people", unsourced="true", limit="200")
    assert listed["total"] == after["unsourced_people"]
    assert family["olha"] not in {p["id"] for p in listed["items"]}
    clean = await alice.ok("GET", "/api/people", unsourced="false")
    assert [p["id"] for p in clean["items"]] == [family["olha"]]
