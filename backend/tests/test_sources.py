"""Repositories, sources and citations: numbering, the exactly-one-target
rule, delete policies, search and what a source shows."""

from __future__ import annotations

import pytest

from tests.family_support import Member, kovalenko, member, name

pytestmark = pytest.mark.asyncio

METRIC_BOOK = {
    "title": "Metric book, Transfiguration Church, Velyki Sorochyntsi",
    "kind": "church_record",
    "call_number": "f. 1011, op. 1, spr. 2133",
    "date": {"text": "1921"},
    "repository": {"name": "State Archive of Poltava Oblast", "short_name": "DAPO"},
}


async def source(alice: Member, **fields) -> dict:
    return await alice.ok("POST", "/api/sources", {"title": "Untitled", **fields})


async def cite(alice: Member, source_id: str, **target) -> dict:
    return await alice.ok("POST", "/api/citations", {"source_id": source_id, **target})


async def test_sources_are_numbered_and_keep_a_new_repository(api_database):
    alice = await member(api_database, "alice")
    s1 = await source(alice, **METRIC_BOOK)
    s2 = await source(alice, title="Military registration card", kind="military_record")
    assert (s1["label"], s2["label"]) == ("S1", "S2")
    assert s1["repository"]["short_name"] == "DAPO"
    assert s1["date"]["display"] == "1921"

    repositories = (await alice.ok("GET", "/api/repositories"))["items"]
    assert [(r["name"], r["sources"]) for r in repositories] == [
        ("State Archive of Poltava Oblast", 1)
    ]
    # A deleted number is not handed out again.
    await alice.ok("DELETE", f"/api/sources/{s2['id']}")
    s3 = await source(alice, title="Letter", kind="letter", repository_id=repositories[0]["id"])
    assert s3["label"] == "S3"
    assert s3["repository"]["id"] == repositories[0]["id"]

    # Another member's numbering starts at S1.
    bob = await member(api_database, "bob")
    assert (await source(bob))["label"] == "S1"


async def test_a_citation_names_exactly_one_target(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    s1 = await source(alice)
    birth = family.events["mykola.birth"]
    for payload in (
        {"source_id": s1["id"]},
        {"source_id": s1["id"], "event_id": birth, "person_id": family["mykola"]},
        {"source_id": s1["id"], "child_id": family["mykola"]},
        {"event_id": birth},
        {"event_id": birth, "source_id": s1["id"], "source": {"title": "Also"}},
    ):
        status, _code, _params = await alice.refused("POST", "/api/citations", payload)
        assert status == 422, payload

    mykola = await alice.ok("GET", f"/api/people/{family['mykola']}")
    union = family.families["petro_h"]
    made = [
        await cite(alice, s1["id"], event_id=birth),
        await cite(alice, s1["id"], person_name_id=mykola["names"][0]["id"]),
        await cite(alice, s1["id"], family_id=union),
        await cite(alice, s1["id"], family_id=union, child_id=family["mykola"]),
        await cite(alice, s1["id"], person_id=family["mykola"]),
    ]
    assert [c["target"]["kind"] for c in made] == ["event", "name", "family", "child", "person"]
    # Hanna is not a child of Petro's family.
    status, code, params = await alice.refused(
        "POST",
        "/api/citations",
        {"source_id": s1["id"], "family_id": union, "child_id": family["hanna"]},
    )
    assert (status, code, params.get("path")) == (404, "family.child_not_found", "child_id")


async def test_another_workspace_cannot_see_or_cite_the_records(api_database):
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    family = await kovalenko(alice)
    s1 = await source(alice, **METRIC_BOOK)
    citation = await cite(alice, s1["id"], event_id=family.events["mykola.birth"])
    repository = s1["repository"]["id"]
    mykola = await alice.ok("GET", f"/api/people/{family['mykola']}")

    for method, path, payload in (
        ("GET", f"/api/sources/{s1['id']}", None),
        ("PATCH", f"/api/sources/{s1['id']}", {"title": "x"}),
        ("DELETE", f"/api/sources/{s1['id']}", None),
        ("GET", f"/api/repositories/{repository}", None),
        ("PATCH", f"/api/repositories/{repository}", {"name": "x"}),
        ("DELETE", f"/api/repositories/{repository}", None),
        ("GET", f"/api/citations/{citation['id']}", None),
        ("PATCH", f"/api/citations/{citation['id']}", {"page": "x"}),
        ("DELETE", f"/api/citations/{citation['id']}", None),
    ):
        status, _code, _params = await bob.refused(method, path, payload)
        assert status == 404, (method, path)
    assert (await bob.ok("GET", "/api/sources"))["total"] == 0
    assert (await bob.ok("GET", "/api/repositories"))["items"] == []

    own = await source(bob)
    own_person = await bob.person(name("Bohdan", "Melnyk"))
    for payload, where in (
        ({"source_id": own["id"], "event_id": family.events["mykola.birth"]}, "event_id"),
        (
            {"source_id": own["id"], "person_name_id": mykola["names"][0]["id"]},
            "person_name_id",
        ),
        ({"source_id": own["id"], "family_id": family.families["mykola"]}, "family_id"),
        ({"source_id": own["id"], "person_id": family["mykola"]}, "person_id"),
        ({"source_id": s1["id"], "person_id": own_person["id"]}, "source_id"),
        (
            {"source": {"title": "x", "repository_id": repository}, "person_id": own_person["id"]},
            "source.repository_id",
        ),
    ):
        status, _code, params = await bob.refused("POST", "/api/citations", payload)
        assert (status, params.get("path")) == (404, where), payload
    status, _code, params = await bob.refused(
        "POST", "/api/sources", {"title": "x", "repository_id": repository}
    )
    assert (status, params.get("path")) == (404, "repository_id")
    status, _code, params = await bob.refused(
        "PATCH",
        f"/api/citations/{(await cite(bob, own['id'], person_id=own_person['id']))['id']}",
        {"source_id": s1["id"]},
    )
    assert (status, params.get("path")) == (404, "source_id")


async def test_a_cited_source_is_kept_unless_its_citations_go_too(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    s1 = await source(alice, **METRIC_BOOK)
    first = await cite(alice, s1["id"], event_id=family.events["mykola.birth"])
    await cite(alice, s1["id"], person_id=family["mykola"])

    status, code, params = await alice.refused("DELETE", f"/api/sources/{s1['id']}")
    assert (status, code, params.get("citations")) == (409, "source.cited", "2")
    assert (await alice.ok("GET", f"/api/citations/{first['id']}"))["id"] == first["id"]

    # The confirm named one citation, but two cite it now: nothing goes.
    status, code, params = await alice.refused(
        "DELETE", f"/api/sources/{s1['id']}", with_citations="true", citations="1"
    )
    assert (status, code, params.get("citations")) == (409, "source.cited", "2")
    assert (await alice.ok("GET", f"/api/citations/{first['id']}"))["id"] == first["id"]

    deleted = await alice.ok(
        "DELETE", f"/api/sources/{s1['id']}", with_citations="true", citations="2"
    )
    assert deleted == {"ok": True, "citations_deleted": 2}
    status, _code, _params = await alice.refused("GET", f"/api/citations/{first['id']}")
    assert status == 404
    person = await alice.ok("GET", f"/api/people/{family['mykola']}")
    assert person["sources"] == [] and person["citations"] == []

    # Deleting a repository keeps its sources, without it.
    s2 = await source(alice, title="Census", repository={"name": "Family box"})
    gone = await alice.ok("DELETE", f"/api/repositories/{s2['repository']['id']}")
    assert gone == {"ok": True, "sources_detached": 1}
    assert (await alice.ok("GET", f"/api/sources/{s2['id']}"))["repository"] is None


async def test_deleting_a_target_deletes_its_citations(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    s1 = await source(alice)
    by_event = await cite(alice, s1["id"], event_id=family.events["mykola.service"])
    by_link = await cite(
        alice, s1["id"], family_id=family.families["mykola"], child_id=family["olha"]
    )
    hanna = await alice.ok("GET", f"/api/people/{family['hanna']}")
    second_name = hanna["names"][1]
    by_name = await cite(alice, s1["id"], person_name_id=second_name["id"])
    by_person = await cite(alice, s1["id"], person_id=family["ivan_m"])
    kept = await cite(alice, s1["id"], person_id=family["mykola"])

    await alice.ok("DELETE", f"/api/events/{family.events['mykola.service']}")
    await alice.ok("DELETE", f"/api/families/{family.families['mykola']}/children/{family['olha']}")
    await alice.ok(
        "PATCH",
        f"/api/people/{family['hanna']}",
        {
            "names": [
                {k: v for k, v in hanna["names"][0].items() if k in ("id", "given", "surname")}
            ]
        },
    )
    await alice.ok("DELETE", f"/api/people/{family['ivan_m']}")
    for gone in (by_event, by_link, by_name, by_person):
        status, _code, _params = await alice.refused("GET", f"/api/citations/{gone['id']}")
        assert status == 404, gone["target"]
    assert (await alice.ok("GET", f"/api/citations/{kept['id']}"))["id"] == kept["id"]
    shown = await alice.ok("GET", f"/api/sources/{s1['id']}")
    assert shown["citations"] == 1


async def test_an_events_and_a_names_citations_save_with_them(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    s4 = await source(alice, title="Letter from Hanna to Nina", kind="letter")
    created = await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "residence",
            "date": {"text": "1946"},
            "place_text": "Lubny",
            "participants": [{"person_id": family["mykola"]}, {"person_id": family["hanna"]}],
            "citations": [
                {"source_id": s4["id"], "page": "p. 2", "quality": "secondary"},
                {"source": {"title": "Interview with Olha", "kind": "interview"}},
            ],
        },
    )
    assert [(c["source"]["label"], c["page"], c["quality"]) for c in created["citations"]] == [
        ("S1", "p. 2", "secondary"),
        ("S2", None, None),
    ]
    assert created["proof"] == "confirmed"
    letter, interview = created["citations"]

    # Keep the letter (edited), drop the interview, add a new one.
    updated = await alice.ok(
        "PATCH",
        f"/api/events/{created['id']}",
        {
            "citations": [
                {"id": letter["id"], "source_id": s4["id"], "page": "p. 2–3", "excerpt": "we live"},
                {"source_id": interview["source"]["id"], "note": "her memory"},
            ]
        },
    )
    assert updated["citations"][0]["id"] == letter["id"]
    assert updated["citations"][0]["page"] == "p. 2–3"
    assert updated["citations"][0]["quality"] is None  # the whole item is what is kept
    assert updated["citations"][1]["id"] != interview["id"]
    status, _code, _params = await alice.refused("GET", f"/api/citations/{interview['id']}")
    assert status == 404
    # Omitted: unchanged; a citation of another fact cannot be kept here.
    same = await alice.ok("PATCH", f"/api/events/{created['id']}", {"note": "x"})
    assert [c["id"] for c in same["citations"]] == [c["id"] for c in updated["citations"]]
    other = await cite(alice, s4["id"], person_id=family["mykola"])
    status, code, params = await alice.refused(
        "PATCH",
        f"/api/events/{created['id']}",
        {"citations": [{"id": other["id"], "source_id": s4["id"]}]},
    )
    assert (status, code, params.get("path")) == (422, "citation.not_on_fact", "citations[0].id")
    # One kept citation listed twice would become two different items: refused, nothing saved.
    kept = updated["citations"][0]
    status, code, params = await alice.refused(
        "PATCH",
        f"/api/events/{created['id']}",
        {
            "citations": [
                {"id": kept["id"], "source_id": s4["id"], "page": "a"},
                {"id": kept["id"], "source_id": s4["id"], "page": "b"},
            ]
        },
    )
    assert (status, code, params.get("path")) == (422, "citation.not_on_fact", "citations[1].id")
    still = await alice.ok("GET", f"/api/events/{created['id']}")
    assert [(c["id"], c["page"]) for c in still["citations"]] == [
        (c["id"], c["page"]) for c in updated["citations"]
    ]
    status, _code, params = await alice.refused(
        "PATCH",
        f"/api/events/{created['id']}",
        {"citations": [{"source": {"title": " "}}]},
    )
    assert status == 422

    mykola = await alice.ok("GET", f"/api/people/{family['mykola']}")
    names = [
        {k: v for k, v in row.items() if k in ("id", "type", "given", "patronymic", "surname")}
        for row in mykola["names"]
    ]
    names.append(
        {
            "type": "other",
            "given": "Николай",
            "patronymic": "Петровичъ",
            "surname": "Коваленко",
            "citations": [{"source_id": s4["id"], "page": "ark. 45", "quality": "primary"}],
        }
    )
    page = await alice.ok("PATCH", f"/api/people/{family['mykola']}", {"names": names})
    in_records = page["names"][-1]
    assert [(c["page"], c["quality"]) for c in in_records["citations"]] == [("ark. 45", "primary")]
    assert in_records["proof"] == "confirmed"
    assert page["names"][0]["proof"] == "unconfirmed"


async def test_search_filter_sort_and_pages(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    s1 = await source(alice, **METRIC_BOOK)
    await source(alice, title="Перепис населення 1897", kind="census", author="Ревізор")
    s3 = await source(alice, title="Employment record book", kind="civil_record")
    await cite(alice, s3["id"], person_id=family["mykola"])
    await cite(alice, s3["id"], event_id=family.events["mykola.occupation"])
    await cite(alice, s1["id"], person_id=family["mykola"])

    async def titles(**query) -> list[str]:
        return [item["label"] for item in (await alice.ok("GET", "/api/sources", **query))["items"]]

    assert await titles(q="dapo") == ["S1"]
    assert await titles(q="2133") == ["S1"]
    assert await titles(q="perepys") == ["S2"]  # Cyrillic title, Latin query
    assert await titles(q="ревізор") == ["S2"]
    assert await titles(kind="census") == ["S2"]
    assert await titles(sort="title") == ["S3", "S1", "S2"]
    assert await titles(sort="most_cited") == ["S3", "S1", "S2"]
    assert await titles(sort="recently_cited") == ["S1", "S3", "S2"]

    first = await alice.ok("GET", "/api/sources", sort="most_cited", limit="2")
    assert [i["label"] for i in first["items"]] == ["S3", "S1"] and first["has_more"]
    assert first["total"] == 3
    rest = await alice.ok(
        "GET", "/api/sources", sort="most_cited", limit="2", cursor=first["next_cursor"]
    )
    assert [i["label"] for i in rest["items"]] == ["S2"] and not rest["has_more"]
    row = first["items"][0]
    assert (row["citations"], row["people"]) == (2, 1)
    # A cursor belongs to its query.
    status, _code, _params = await alice.refused(
        "GET", "/api/sources", sort="most_cited", kind="census", cursor=first["next_cursor"]
    )
    assert status in (400, 422)


async def test_what_a_source_shows_by_person(api_database):
    alice = await member(api_database, "alice")
    family = await kovalenko(alice)
    s1 = await source(alice, **METRIC_BOOK)
    mykola = await alice.ok("GET", f"/api/people/{family['mykola']}")
    await cite(alice, s1["id"], event_id=family.events["mykola.birth"], page="ark. 45")
    await cite(alice, s1["id"], person_name_id=mykola["names"][0]["id"])
    await cite(alice, s1["id"], family_id=family.families["petro_h"], child_id=family["mykola"])
    await cite(alice, s1["id"], event_id=family.events["mykola.marriage"])

    shown = await alice.ok("GET", f"/api/sources/{s1['id']}")
    assert (shown["citations"], shown["people"]) == (4, 2)
    groups = {
        group["display_name"]: [f["label"] for f in group["facts"]] for group in shown["shows"]
    }
    assert groups == {
        "Hanna Ivanivna Kovalenko": ["Marriage · 12 Oct 1947"],
        "Mykola Petrovych Kovalenko": [
            "Birth · 14 May 1921",
            "Marriage · 12 Oct 1947",
            "Name · Mykola Petrovych Kovalenko",
            "Child of Petro Hryhorovych Kovalenko & Kateryna Fedorivna Bondar",
        ],
    }
    # People by surname, then given name: Hanna before Mykola.
    assert shown["shows"][0]["display_name"].startswith("Hanna")
    assert shown["shows"][1]["facts"][0]["citation"]["page"] == "ark. 45"

    page = await alice.ok("GET", f"/api/people/{family['mykola']}")
    assert [(s["source"]["label"], s["citations"]) for s in page["sources"]] == [("S1", 4)]
    assert page["sources"][0]["supports"][0] == "Birth · 14 May 1921"
    assert page["relatives"]["parents"][0]["citations"][0]["source"]["label"] == "S1"
