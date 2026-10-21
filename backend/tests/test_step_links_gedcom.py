"""GEDCOM step links: the import works them into the derived shape (the child in
its own parent's family, the step-parent that parent's partner) and its preview
says so; undo removes all of it; the export never writes Step."""

from __future__ import annotations

import re

import pytest

from tests.gedcom_roundtrip import export
from tests.gedcom_support import imported, lines, run_worker, upload

pytestmark = pytest.mark.asyncio

# The usual Family Tree Maker / Ancestry shapes: Petro in Ivan and Hanna's family and
# again, Natural/Step, in Ivan and Oksana's; Marta only in Ivan and Oksana's,
# Natural/Step, with a citation (and Petro's left-out link cited too); Ruslan, Ivan's son,
# PEDI STEP and cited in a family of Oksana alone; Lev PEDI STEP in the second family; Yarema Step/Step
# under FAM.CHIL (the lines the archive keeps) to a couple nobody else links him to.
FTM = lines(
    "0 @I1@ INDI", "1 NAME Ivan /Hnatiuk/", "1 SEX M", "1 FAMS @F1@", "1 FAMS @F2@",
    "1 FAMS @F5@",
    "0 @I2@ INDI", "1 NAME Hanna /Hnatiuk/", "1 SEX F", "1 FAMS @F1@",
    "0 @I3@ INDI", "1 NAME Oksana /Hnatiuk/", "1 SEX F", "1 FAMS @F2@", "1 FAMS @F4@",
    "0 @I4@ INDI", "1 NAME Petro /Hnatiuk/", "1 SEX M", "1 FAMC @F1@", "1 FAMC @F2@",
    "2 SOUR @S1@", "3 PAGE p. 3",
    "0 @I10@ INDI", "1 NAME Ruslan /Hnatiuk/", "1 SEX M", "1 FAMC @F5@", "1 FAMC @F4@",
    "2 PEDI STEP", "2 SOUR @S1@", "3 PAGE p. 9",
    "0 @I5@ INDI", "1 NAME Marta /Hnatiuk/", "1 SEX F", "1 FAMC @F2@", "2 SOUR @S1@",
    "3 PAGE p. 7",
    "0 @I6@ INDI", "1 NAME Lev /Hnatiuk/", "1 SEX M", "1 FAMC @F1@", "1 FAMC @F2@",
    "2 PEDI STEP",
    "0 @I7@ INDI", "1 NAME Danylo /Moroz/", "1 SEX M", "1 FAMS @F3@",
    "0 @I8@ INDI", "1 NAME Zoia /Moroz/", "1 SEX F", "1 FAMS @F3@",
    "0 @I9@ INDI", "1 NAME Yarema /Bilyk/", "1 SEX M", "1 FAMC @F3@",
    "0 @F1@ FAM", "1 HUSB @I1@", "1 WIFE @I2@", "1 CHIL @I4@", "1 CHIL @I6@",
    "0 @F2@ FAM", "1 HUSB @I1@", "1 WIFE @I3@", "1 MARR", "2 DATE 1950",
    "1 CHIL @I4@", "2 _FREL Natural", "2 _MREL Step",
    "1 CHIL @I5@", "2 _FREL Natural", "2 _MREL Step",
    "1 CHIL @I6@",
    "0 @F4@ FAM", "1 WIFE @I3@", "1 CHIL @I10@",
    "0 @F5@ FAM", "1 HUSB @I1@", "1 CHIL @I10@",
    "0 @F3@ FAM", "1 HUSB @I7@", "1 WIFE @I8@",
    "1 CHIL @I9@", "2 _FREL Step", "2 _MREL Step",
    "0 @S1@ SOUR", "1 TITL Parish book",
)  # fmt: skip


async def _people(owner) -> dict[str, str]:
    body = await owner.ok("GET", "/api/people", limit=100)
    return {person["given"]: person["id"] for person in body["items"]}


async def test_an_ftm_file_imports_into_the_derived_shape_and_undoes_whole(
    owner, api_database, stores
):
    status, job = await upload(owner, FTM.encode())
    assert status == 201, job
    warnings = {item["code"]: item["count"] for item in job["preview"]["warnings"]}
    assert (warnings["step_link_merged"], warnings["step_link_split"]) == (3, 1)
    assert warnings["step_link_foster"] == 1

    await owner.ok("POST", f"/api/imports/{job['id']}/start")
    await run_worker(api_database, stores[1], stores[0])
    assert (await owner.ok("GET", f"/api/imports/{job['id']}"))["status"] == "done"
    people = await _people(owner)

    def parents(page: dict) -> list[set[tuple[str, str]]]:
        return [
            {(parent["person"]["given"], parent["relation"]) for parent in family["parents"]}
            for family in page["relatives"]["parents"]
        ]

    petro = await owner.ok("GET", f"/api/people/{people['Petro']}")
    assert parents(petro) == [{("Ivan", "birth"), ("Hanna", "birth")}]
    # The evidence of his left-out link to Ivan and Oksana is on his link to Ivan.
    assert [c["page"] for c in petro["relatives"]["parents"][0]["citations"]] == ["p. 3"]
    # Ruslan's link to Oksana alone goes with its family; its evidence is on Ruslan.
    ruslan = await owner.ok("GET", f"/api/people/{people['Ruslan']}")
    assert parents(ruslan) == [{("Ivan", "birth")}]
    assert [c["page"] for c in ruslan["citations"]] == ["p. 9"]
    lev = await owner.ok("GET", f"/api/people/{people['Lev']}")
    assert parents(lev) == [{("Ivan", "birth"), ("Hanna", "birth")}]
    marta = await owner.ok("GET", f"/api/people/{people['Marta']}")
    assert parents(marta) == [{("Ivan", "birth")}]
    (marta_link,) = marta["relatives"]["parents"]
    assert [c["page"] for c in marta_link["citations"]] == ["p. 7"]
    # Both of Ivan's wives are her step-mothers: Marta's mother is not recorded.
    assert [p["person"]["given"] for p in marta["relatives"]["step_parents"]] == [
        "Hanna",
        "Oksana",
    ]
    yarema = await owner.ok("GET", f"/api/people/{people['Yarema']}")
    assert parents(yarema) == [{("Danylo", "foster"), ("Zoia", "foster")}]

    oksana = await owner.ok("GET", f"/api/people/{people['Oksana']}")
    (with_ivan,) = oksana["relatives"]["families"]
    assert with_ivan["partner"]["given"] == "Ivan"
    assert with_ivan["marriage"]["date"]["display"] == "1950"
    assert with_ivan["children"] == []
    assert {c["person"]["given"] for c in with_ivan["stepchildren"]} == {
        "Petro",
        "Lev",
        "Marta",
        "Ruslan",
    }

    for version in ("5.5.1", "7.0"):
        text = (await export(owner, version)).decode("utf-8-sig")
        assert not re.search(r"(?i)\bstep", text), version

    await owner.ok("POST", f"/api/imports/{job['id']}/undo")
    await run_worker(api_database, stores[1], stores[0])
    assert (await owner.ok("GET", f"/api/imports/{job['id']}"))["status"] == "undone"
    assert await _people(owner) == {}
    text = (await export(owner, "7.0")).decode("utf-8-sig")
    assert "0 @F" not in text


async def test_a_round_trip_of_the_derived_shape_adds_no_step(owner, api_database, stores):
    await imported(owner, api_database, stores, FTM.encode())
    first = (await export(owner, "5.5.1")).decode("utf-8-sig")
    assert "_FREL" not in first and "_MREL" not in first


# Oksana's FAM of her own with Ruslan PEDI STEP: his link is left out (he is Ivan's son,
# and she is Ivan's wife), and the FAM is written only when it still holds something.
LONE_BASE = (
    "0 @I1@ INDI", "1 NAME Ivan /Hnatiuk/", "1 SEX M", "1 FAMS @F2@", "1 FAMS @F5@",
    "0 @I3@ INDI", "1 NAME Oksana /Hnatiuk/", "1 SEX F", "1 FAMS @F2@", "1 FAMS @F4@",
    "0 @I10@ INDI", "1 NAME Ruslan /Hnatiuk/", "1 SEX M", "1 FAMC @F5@", "1 FAMC @F4@",
    "2 PEDI STEP",
    "0 @I11@ INDI", "1 NAME Bohdan /Hnatiuk/", "1 SEX M",
    "0 @F2@ FAM", "1 HUSB @I1@", "1 WIFE @I3@", "1 MARR", "2 DATE 1950",
    "0 @F5@ FAM", "1 HUSB @I1@", "1 CHIL @I10@",
    "0 @S1@ SOUR", "1 TITL Parish book",
    "0 @F4@ FAM", "1 WIFE @I3@", "1 CHIL @I10@",
)  # fmt: skip


@pytest.mark.parametrize(
    ("extra", "written", "kept"),
    [
        ((), False, None),
        (("1 CHIL @I11@",), True, None),
        (("1 NOTE Kept the household book",), True, "Kept the household book"),
        (("1 SOUR @S1@", "2 PAGE p. 11"), True, "p. 11"),
        (("1 OBJE", "2 FILE photos/house.jpg", "3 FORM jpg"), True, "house.jpg"),
        (("1 MARR", "2 DATE 1960"), True, "1960"),
        (("1 _HOUSEHOLD Kept",), True, "_HOUSEHOLD"),
        # An untouched lone FAM with nothing in it is written as before.
        (("0 @F6@ FAM", "1 WIFE @I3@"), True, None),
    ],
    ids=["empty", "own-child", "note", "source", "media", "marriage", "extension", "untouched"],
)
async def test_a_step_parents_own_fam_is_written_while_it_holds_anything(
    owner, api_database, stores, extra, written, kept
):
    done = await imported(owner, api_database, stores, lines(*LONE_BASE, *extra).encode())
    assert done["status"] == "done", done
    text = (await export(owner, "7.0")).decode("utf-8-sig")
    assert len(re.findall(r"(?m)^0 @[^@]+@ FAM\b", text)) == (3 if written else 2), text
    if kept:
        assert kept in text
    people = await _people(owner)
    ruslan = await owner.ok("GET", f"/api/people/{people['Ruslan']}")
    assert [p["person"]["given"] for p in ruslan["relatives"]["step_parents"]] == ["Oksana"]
    if extra == ("1 CHIL @I11@",):
        bohdan = await owner.ok("GET", f"/api/people/{people['Bohdan']}")
        (family,) = bohdan["relatives"]["parents"]
        assert [p["person"]["given"] for p in family["parents"]] == ["Oksana"]


async def test_a_couple_left_without_children_or_marriage_stays_a_couple(
    owner, api_database, stores
):
    # Petro is in Ivan and Hanna's family and again, Natural/Step, in Ivan and Oksana's,
    # which has no MARR: after his link is left out, Ivan and Oksana are still a couple.
    data = lines(
        "0 @I1@ INDI", "1 NAME Ivan /Hnatiuk/", "1 SEX M", "1 FAMS @F1@", "1 FAMS @F2@",
        "0 @I2@ INDI", "1 NAME Hanna /Hnatiuk/", "1 SEX F", "1 FAMS @F1@",
        "0 @I3@ INDI", "1 NAME Oksana /Hnatiuk/", "1 SEX F", "1 FAMS @F2@",
        "0 @I4@ INDI", "1 NAME Petro /Hnatiuk/", "1 SEX M", "1 FAMC @F1@", "1 FAMC @F2@",
        "0 @F1@ FAM", "1 HUSB @I1@", "1 WIFE @I2@", "1 CHIL @I4@",
        "0 @F2@ FAM", "1 HUSB @I1@", "1 WIFE @I3@",
        "1 CHIL @I4@", "2 _FREL Natural", "2 _MREL Step",
    )  # fmt: skip
    await imported(owner, api_database, stores, data.encode())
    people = await _people(owner)
    oksana = await owner.ok("GET", f"/api/people/{people['Oksana']}")
    (with_ivan,) = oksana["relatives"]["families"]
    assert with_ivan["partner"]["given"] == "Ivan"
    assert [c["person"]["given"] for c in with_ivan["stepchildren"]] == ["Petro"]
    petro = await owner.ok("GET", f"/api/people/{people['Petro']}")
    assert [p["person"]["given"] for p in petro["relatives"]["step_parents"]] == ["Oksana"]
