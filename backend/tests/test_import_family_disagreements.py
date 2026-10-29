"""Two FAM records of one couple import as one family (audit 2 B-P2-3, Misaka 20484):
a child link reads by partner, not by slot; the second record's evidence for a child
the first already has is kept; and where the two disagree on how a child belongs to a
parent, the review screen asks and the import keeps the answer. SQLite and, with
``INATOR_TEST_POSTGRES_URL``, PostgreSQL; GEDCOM 5.5.1 and 7.0."""

from __future__ import annotations

import pytest

from tests.gedcom_support import imported, lines, run_worker, upload

pytestmark = pytest.mark.asyncio

VERSIONS = pytest.mark.parametrize("version", ["5.5.1", "7.0"])
PEOPLE = (
    "0 @I1@ INDI", "1 NAME Alpha /Vyhadana/", "1 SEX F",
    "0 @I2@ INDI", "1 NAME Beta /Vyhadanyi/", "1 SEX M",
    "0 @I3@ INDI", "1 NAME Little /Vyhadanyi/",
)  # fmt: skip


async def _links(owner) -> tuple[list[tuple[str, str]], list[str]]:
    """The child's parents with their relation, and the pages cited for the links."""

    child = next(
        p for p in (await owner.ok("GET", "/api/people"))["items"] if p["given"] == "Little"
    )
    page = await owner.ok("GET", f"/api/people/{child['id']}")
    parents = page["relatives"]["parents"]
    links = sorted((p["person"]["given"], p["relation"]) for f in parents for p in f["parents"])
    return links, [c["page"] for f in parents for c in f["citations"]]


@VERSIONS
async def test_a_second_record_with_husb_and_wife_swapped_keeps_each_relation_with_its_parent(
    owner, api_database, stores, version
):
    data = lines(
        *PEOPLE, "1 FAMC @F2@", "2 _FREL adopted", "2 _MREL birth",
        "0 @F1@ FAM", "1 HUSB @I1@", "1 WIFE @I2@",
        "0 @F2@ FAM", "1 HUSB @I2@", "1 WIFE @I1@", "1 CHIL @I3@",
        version=version,
    ).encode()  # fmt: skip
    done = await imported(owner, api_database, stores, data)
    assert done["status"] == "done", done
    # F2's HUSB (Beta) adopted, its WIFE (Alpha) birth — whatever F1's slots say.
    assert (await _links(owner))[0] == [("Alpha", "birth"), ("Beta", "adopted")]


@VERSIONS
async def test_the_second_record_s_evidence_for_a_child_both_have_is_kept(
    owner, api_database, stores, version
):
    data = lines(
        *PEOPLE, "1 FAMC @F1@", "1 FAMC @F2@", "2 SOUR @S1@", "3 PAGE adoption evidence p. 7",
        "0 @F1@ FAM", "1 HUSB @I2@", "1 WIFE @I1@", "1 CHIL @I3@",
        "0 @F2@ FAM", "1 HUSB @I2@", "1 WIFE @I1@", "1 CHIL @I3@",
        "0 @S1@ SOUR", "1 TITL A fictional record",
        version=version,
    ).encode()  # fmt: skip
    done = await imported(owner, api_database, stores, data)
    assert done["status"] == "done", done
    assert (await _links(owner))[1] == ["adoption evidence p. 7"]
    assert done["result"]["citations"] == 1


def _disagreeing(version: str) -> bytes:
    # F1: Little is the birth child of both. F2 (the same couple, slots swapped): Beta
    # adopted him.
    return lines(
        *PEOPLE, "1 FAMC @F1@", "1 FAMC @F2@", "2 _FREL adopted", "2 _MREL birth",
        "0 @F1@ FAM", "1 HUSB @I2@", "1 WIFE @I1@", "1 CHIL @I3@",
        "0 @F2@ FAM", "1 HUSB @I2@", "1 WIFE @I1@", "1 CHIL @I3@",
        version=version,
    ).encode()  # fmt: skip


async def _start(owner, api_database, stores, data: bytes, body: dict | None) -> dict:
    status, job = await upload(owner, data)
    assert status == 201, job
    conflicts = job["preview"]["relation_conflicts"]
    if body is not None:
        await owner.ok("POST", f"/api/imports/{job['id']}/start", body)
    else:
        await owner.ok("POST", f"/api/imports/{job['id']}/start")
    await run_worker(api_database, stores[1], stores[0])
    done = await owner.ok("GET", f"/api/imports/{job['id']}")
    assert done["status"] == "done", done
    return {"conflicts": conflicts, "job": done}


@VERSIONS
async def test_the_review_asks_where_the_two_records_disagree_and_the_import_keeps_the_answer(
    owner, api_database, stores, version
):
    asked = await _start(owner, api_database, stores, _disagreeing(version), None)
    assert asked["conflicts"] == [
        {
            "child": "@I3@",
            "child_name": "Little Vyhadanyi",
            "parent": "@I2@",
            "parent_name": "Beta Vyhadanyi",
            "claims": ["birth", "adopted"],
            "chosen": "birth",
        }
    ]
    # No answer: the first record's claim.
    assert (await _links(owner))[0] == [("Alpha", "birth"), ("Beta", "birth")]


@VERSIONS
async def test_the_other_claim_picked_on_the_review_is_the_one_imported(
    owner, api_database, stores, version
):
    choice = {"child": "@I3@", "parent": "@I2@", "relation": "adopted"}
    answered = await _start(
        owner, api_database, stores, _disagreeing(version), {"relations": [choice]}
    )
    assert answered["job"]["preview"]["relation_conflicts"][0]["chosen"] == "adopted"
    assert (await _links(owner))[0] == [("Alpha", "birth"), ("Beta", "adopted")]


async def test_a_choice_that_is_not_one_of_the_claims_is_refused(owner, api_database, stores):
    status, job = await upload(owner, _disagreeing("5.5.1"))
    assert status == 201, job
    for choice in (
        {"child": "@I3@", "parent": "@I2@", "relation": "foster"},
        {"child": "@I3@", "parent": "@I1@", "relation": "adopted"},
    ):
        status, code, _ = await owner.refused(
            "POST", f"/api/imports/{job['id']}/start", {"relations": [choice]}
        )
        assert (status, code) == (422, "import.relation_choice")
    # Still waiting for its review.
    assert (await owner.ok("GET", f"/api/imports/{job['id']}"))["status"] == "ready"


async def test_a_link_only_the_second_record_makes_is_imported_as_it_says_without_asking(
    owner, api_database, stores
):
    # Rei r1 (#186): the first record names Little with no FAMC of his own: it claims
    # nothing, so the second's «adopted» is no disagreement.
    data = lines(
        *PEOPLE, "1 FAMC @F2@", "2 _FREL adopted",
        "0 @F1@ FAM", "1 HUSB @I2@", "1 WIFE @I1@", "1 CHIL @I3@",
        "0 @F2@ FAM", "1 HUSB @I2@", "1 WIFE @I1@", "1 CHIL @I3@",
    ).encode()  # fmt: skip
    asked = await _start(owner, api_database, stores, data, None)
    assert asked["conflicts"] == []
    assert (await _links(owner))[0] == [("Alpha", "birth"), ("Beta", "adopted")]


def _three_records() -> bytes:
    # F1 birth, F2 adopted, F3 foster: Beta and Little, three times.
    return lines(
        *PEOPLE, "1 FAMC @F1@", "1 FAMC @F2@", "2 _FREL adopted", "1 FAMC @F3@", "2 _FREL foster",
        "0 @F1@ FAM", "1 HUSB @I2@", "1 WIFE @I1@", "1 CHIL @I3@",
        "0 @F2@ FAM", "1 HUSB @I2@", "1 WIFE @I1@", "1 CHIL @I3@",
        "0 @F3@ FAM", "1 HUSB @I2@", "1 WIFE @I1@", "1 CHIL @I3@",
    ).encode()  # fmt: skip


@pytest.mark.parametrize("pick", ["birth", "adopted", "foster"])
async def test_three_records_that_disagree_ask_once_with_every_claim(
    owner, api_database, stores, pick
):
    # Rei r1 (#186): one question per child and parent, whatever the number of records.
    choice = {"child": "@I3@", "parent": "@I2@", "relation": pick}
    answered = await _start(owner, api_database, stores, _three_records(), {"relations": [choice]})
    (row,) = answered["conflicts"]
    assert (row["claims"], row["chosen"]) == (["birth", "adopted", "foster"], "birth")
    assert (await _links(owner))[0] == [("Alpha", "birth"), ("Beta", pick)]
