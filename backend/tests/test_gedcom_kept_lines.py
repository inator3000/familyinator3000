"""Lines of a GEDCOM file the archive has no field for stay through an import: the export
writes them back where they stood, in 5.5.1 and in 7.0, and importing that export loses
nothing either. Runs on SQLite (FK on) and, with ``INATOR_TEST_POSTGRES_URL``, on
PostgreSQL."""

from __future__ import annotations

from collections import Counter

import pytest
from sqlalchemy import select

from app.domain.gedcom import mapping
from app.domain.gedcom.lines import GedcomError, parse
from app.domain.gedcom.mapping import base
from db.models import Family
from tests.family_support import member
from tests.gedcom_roundtrip import export, without_header_time
from tests.gedcom_support import imported, lines

pytestmark = pytest.mark.asyncio
VERSIONS = pytest.mark.parametrize("version", ["5.5.1", "7.0"])


def facts(text: str) -> Counter:
    """Every line of the records as ``INDI.NOTE.SOUR.PAGE=p. 4``, pointers left out."""

    found, tags = Counter(), []
    for line in text.lstrip("\ufeff").splitlines():
        level, _, rest = line.partition(" ")
        if level == "0" and rest.startswith("@"):
            rest = rest.partition(" ")[2]
        tag, _, value = rest.partition(" ")
        tags[int(level) :] = [tag]
        found[".".join(tags) + ("" if value.startswith("@") or not value else f"={value}")] += 1
    return found


async def exported_twice(owner, api_database, stores, text: str, version: str) -> Counter:
    """The file imported and exported; that export imported elsewhere writes the same."""

    done = await imported(owner, api_database, stores, text.encode())
    assert done["status"] == "done", done
    first = (await export(owner, version)).decode("utf-8")
    other = await member(api_database, "elsewhere")
    assert (await imported(other, api_database, stores, first.encode()))["status"] == "done"
    second = (await export(other, version)).decode("utf-8")
    assert without_header_time(second) == without_header_time(first)
    return facts(first)


@VERSIONS
async def test_several_pieces_of_a_name_read_as_one(owner, api_database, stores, version):
    text = lines(
        "0 @I1@ INDI", "1 NAME Dr. Joseph Mary /Garcia Lopez/", "2 NPFX Dr.",
        "2 GIVN Joseph", "2 GIVN Mary", "2 SURN Garcia", "2 SURN Lopez",
        "2 NICK Pepe", "2 NICK Joe",
        "2 TRAN Хосе /Гарсия/", "3 LANG ru", "3 GIVN Хосе", "3 GIVN Мария", "3 SURN Гарсия",
        version="7.0",
    )  # fmt: skip

    found = await exported_twice(owner, api_database, stores, text, version)

    assert found["INDI.NAME.GIVN=Joseph Mary"] == 1
    assert found["INDI.NAME.SURN=Garcia Lopez"] == 1
    assert found["INDI.NAME.NICK=Pepe, Joe"] == 1
    assert found["INDI.NAME.TRAN.GIVN=Хосе Мария"] == 1
    (person,) = (await owner.ok("GET", "/api/people"))["items"]
    assert person["given"] == "Joseph Mary"


COUPLE = (
    "0 @I1@ INDI", "1 NAME Adam /Hrytsenko/", "1 SEX M",
    "0 @I2@ INDI", "1 NAME Eva /Hrytsenko/", "1 SEX F",
    "0 @I3@ INDI", "1 NAME Taras /Hrytsenko/",
    "1 FAMC @F1@", "2 STAT proven", "1 FAMC @F2@", "2 _LINKNOTE from the second record",
)  # fmt: skip


@VERSIONS
async def test_the_second_record_of_a_couple_keeps_its_lines(owner, api_database, stores, version):
    text = lines(
        *COUPLE,
        "0 @F1@ FAM", "1 HUSB @I1@", "1 WIFE @I2@", "1 CHIL @I3@", "1 _STATUS first",
        "1 NOTE @N1@",
        "0 @F2@ FAM", "1 HUSB @I2@", "2 _ROLE the bride", "1 WIFE @I1@", "2 _ROLE the groom",
        "1 CHIL @I3@", "2 _FREL Natural", "2 _MREL Adopted", "2 _CHILDNOTE eldest",
        "1 REFN 1947-12", "2 TYPE register", "1 _STATUS second",
        "1 NOTE @N1@", "1 NOTE From the register", "2 _SEEN 2020",
        "0 @N1@ NOTE Told by an aunt", "1 _TOLD 1988",
    )  # fmt: skip

    found = await exported_twice(owner, api_database, stores, text, version)

    assert found["FAM"] == 1
    assert found["FAM._STATUS=first"] == found["FAM._STATUS=second"] == 1
    assert found["FAM.REFN=1947-12"] == found["FAM.REFN.TYPE=register"] == 1
    # The second record names the couple the other way round: each line stays with its partner.
    assert found["FAM.HUSB._ROLE=the groom"] == found["FAM.WIFE._ROLE=the bride"] == 1
    assert found["FAM.CHIL._CHILDNOTE=eldest"] == 1
    # The line of the note both share comes once; the second's own note keeps its line.
    assert found["FAM.NOTE._TOLD=1988"] == found["FAM.NOTE._SEEN=2020"] == 1
    assert found["INDI.FAMC._LINKNOTE=from the second record"] == 1


@VERSIONS
async def test_a_note_both_records_of_a_couple_share_is_written_once(
    owner, api_database, stores, version
):
    text = lines(
        *COUPLE,
        "0 @F1@ FAM", "1 HUSB @I1@", "1 WIFE @I2@", "1 CHIL @I3@", "1 NOTE @N1@",
        "0 @F2@ FAM", "1 HUSB @I1@", "1 WIFE @I2@", "1 CHIL @I3@", "1 NOTE @N1@",
        "0 @N1@ NOTE Told by an aunt",
    )  # fmt: skip

    await exported_twice(owner, api_database, stores, text, version)

    exported = (await export(owner, version)).decode("utf-8")
    assert exported.count("Told by an aunt") == 1


NOTES = (
    "0 @I1@ INDI", "1 NAME Olena /Kravets/", "2 NOTE On the name", "3 SOUR @S1@", "4 PAGE name 1",
    "1 BIRT", "2 DATE 1901", "2 NOTE On the birth", "3 SOUR @S1@", "4 PAGE birth 2",
    "2 SOUR @S1@", "3 NOTE On the citation", "4 SOUR @S1@", "5 PAGE citation 3",
    "1 NOTE A life", "2 SOUR @S1@", "3 PAGE life 4", "1 {shared} @N1@", "1 OBJE @O1@",
    "0 @I2@ INDI", "1 NAME Petro /Kravets/", "1 {shared} @N1@",
    "0 @F1@ FAM", "1 HUSB @I2@", "1 WIFE @I1@", "1 NOTE On the family", "2 SOUR @S1@",
    "3 PAGE family 5",
    "0 @S1@ SOUR", "1 TITL Parish book", "1 NOTE On the source", "2 _SEEN 2019", "1 REPO @R1@",
    "0 @R1@ REPO", "1 NAME Archive", "1 NOTE On the archive", "2 _SEEN 2020",
    "0 @O1@ OBJE", "1 FILE olena.jpg", "2 FORM {jpg}", "1 NOTE On the photo", "2 _SEEN 2021",
    "0 @N1@ {shared} Told by an aunt", "1 REFN aunt-7", "1 SOUR @S1@", "2 PAGE aunt 6",
)  # fmt: skip


@VERSIONS
@pytest.mark.parametrize("source", ["5.5.1", "7.0"])
async def test_lines_under_notes_stay_with_the_note(owner, api_database, stores, source, version):
    words = (
        {"shared": "SNOTE", "jpg": "image/jpeg"}
        if source == "7.0"
        else {"shared": "NOTE", "jpg": "jpg"}
    )
    text = lines(*(row.format(**words) for row in NOTES), version=source)

    found = await exported_twice(owner, api_database, stores, text, version)

    for where in (
        "INDI.NAME.NOTE.SOUR.PAGE=name 1",
        "INDI.BIRT.NOTE.SOUR.PAGE=birth 2",
        "INDI.BIRT.SOUR.NOTE.SOUR.PAGE=citation 3",
        "INDI.NOTE.SOUR.PAGE=life 4",
        "FAM.NOTE.SOUR.PAGE=family 5",
        "SOUR.NOTE._SEEN=2019",
        "REPO.NOTE._SEEN=2020",
        "OBJE.NOTE._SEEN=2021",
    ):
        assert found[where] == 1, where
    # A shared note is copied to both people, its own lines with it. 7.0 has no REFN there.
    assert found["INDI.NOTE.SOUR.PAGE=aunt 6"] == 2
    assert found[f"INDI.NOTE.{'_REFN' if version == '7.0' else 'REFN'}=aunt-7"] == 2


async def test_the_review_counts_the_lines_under_notes(owner, api_database, stores):
    text = lines(
        "0 @I1@ INDI", "1 NAME Olena /Kravets/", "1 NOTE A life", "2 _SEEN 2019", "1 NOTE @N1@",
        "0 @I2@ INDI", "1 NAME Petro /Kravets/", "1 NOTE @N1@",
        "0 @N1@ NOTE Told by an aunt", "1 _TOLD 1988",
    )  # fmt: skip
    job = await imported(owner, api_database, stores, text.encode())
    tags = {row["tag"]: row["count"] for row in job["preview"]["custom_tags"]}
    assert tags == {"_SEEN": 1, "_TOLD": 1}


async def test_the_lines_of_a_shared_note_count_against_the_text_limit(monkeypatch):
    monkeypatch.setattr(base, "MAX_MAPPED_TEXT", 5_000)
    people = [
        row
        for number in range(100)
        for row in (f"0 @I{number}@ INDI", "1 NAME A /B/", "1 NOTE @N1@")
    ]
    text = lines(*people, "0 @N1@ NOTE x", *(f"1 _LINE {number}" for number in range(20)))
    with pytest.raises(GedcomError) as refused:
        mapping.map_archive(parse(text))
    assert refused.value.code == "too_much_text"


@VERSIONS
async def test_a_merge_keeps_the_lines_under_both_biographies(owner, api_database, stores, version):
    text = lines(
        "0 @I1@ INDI", "1 NAME Olena /Kravets/", "1 NOTE First life", "2 _SEEN 2019",
        "0 @I2@ INDI", "1 NAME Olena /Kravets/", "1 NOTE Second life", "2 _SEEN 2020",
    )  # fmt: skip
    await imported(owner, api_database, stores, text.encode())
    one, two = (await owner.ok("GET", "/api/people"))["items"]
    await owner.ok("POST", f"/api/people/{one['id']}/merge", {"into": two["id"]})

    found = facts((await export(owner, version)).decode("utf-8"))

    assert found["INDI"] == 1
    assert found["INDI.NOTE._SEEN=2019"] == found["INDI.NOTE._SEEN=2020"] == 1


@VERSIONS
async def test_the_words_for_a_parent_and_a_role_stay(owner, api_database, stores, version):
    text = lines(
        "0 @I1@ INDI", "1 NAME Olena /Kravets/", "2 TYPE OTHER", "3 PHRASE on the stage",
        "1 FAMC @F1@", "2 PEDI OTHER", "3 PHRASE Ward of the parish",
        "1 FAMC @F2@", "2 PEDI ADOPTED", "3 PHRASE by court order",
        "1 BAPM", "2 DATE 1901",
        "2 ASSO @I2@", "3 PHRASE Aunt Maria", "3 ROLE GODP", "4 PHRASE Godmother",
        "2 ASSO @I3@", "3 ROLE WITN", "4 PHRASE Neighbour",
        "2 ASSO @I3@", "3 ROLE OTHER", "4 PHRASE Cantor",
        "0 @I2@ INDI", "1 NAME Maria /Bondar/",
        "0 @I3@ INDI", "1 NAME Petro /Bondar/",
        "0 @F1@ FAM", "1 HUSB @I3@", "1 CHIL @I1@",
        "0 @F2@ FAM", "1 WIFE @I2@", "1 CHIL @I1@",
        version="7.0",
    )  # fmt: skip

    found = await exported_twice(owner, api_database, stores, text, version)

    seven = version == "7.0"
    phrase, role = ("PHRASE", "ROLE") if seven else ("_PHRASE", "RELA")
    assert found[f"INDI.NAME.TYPE.{phrase}=on the stage"] == 1
    assert found[f"INDI.FAMC.PEDI.{phrase}=Ward of the parish"] == 1
    assert found[f"INDI.FAMC.PEDI.{phrase}=by court order"] == 1
    assert found["INDI.BAPM.ASSO.PHRASE=Aunt Maria"] == 1
    assert found[f"INDI.BAPM.ASSO.{role}.{phrase}=Godmother"] == 1
    assert found[f"INDI.BAPM.ASSO.{role}.{phrase}=Neighbour"] == 1
    # Petro is named twice: a witness, and the other line as it was written.
    assert sum(count for where, count in found.items() if where.endswith("=Cantor")) == 1
    assert found["INDI.BAPM.ASSO"] == 3


@VERSIONS
async def test_a_word_for_a_role_in_a_5_5_1_file_stays(owner, api_database, stores, version):
    text = lines(
        "0 @I1@ INDI", "1 NAME Olena /Kravets/", "1 BAPM", "2 DATE 1901",
        "2 ASSO @I2@", "3 RELA Хрещена мати",
        "0 @I2@ INDI", "1 NAME Maria /Bondar/",
    )  # fmt: skip

    found = await exported_twice(owner, api_database, stores, text, version)

    where = "INDI.BAPM.ASSO.ROLE.PHRASE" if version == "7.0" else "INDI.BAPM.ASSO.RELA"
    assert found[f"{where}=Хрещена мати"] == 1


@VERSIONS
async def test_a_witness_named_again_on_the_person_keeps_both_words(
    owner, api_database, stores, version
):
    """The baptism names Maria a witness, the person's own ASSO a godmother."""

    text = lines(
        "0 @I1@ INDI", "1 NAME Olena /Kravets/", "1 BAPM", "2 DATE 1901",
        "2 ASSO @I2@", "3 RELA Witness", "1 ASSO @I2@", "2 RELA Godmother",
        "0 @I2@ INDI", "1 NAME Maria /Bondar/",
    )  # fmt: skip

    found = await exported_twice(owner, api_database, stores, text, version)

    assert sum(count for where, count in found.items() if where.endswith("=Godmother")) == 1
    assert found["INDI.BAPM.ASSO"] == found["INDI.ASSO"] == 1


@VERSIONS
async def test_words_that_no_longer_hold_are_not_written(owner, api_database, stores, version):
    text = lines(
        "0 @I1@ INDI", "1 NAME Olena /Kravets/", "1 FAMC @F1@", "2 PEDI ADOPTED",
        "3 PHRASE by court order",
        "0 @I2@ INDI", "1 NAME Petro /Kravets/",
        "0 @F1@ FAM", "1 HUSB @I2@", "1 CHIL @I1@",
        version="7.0",
    )  # fmt: skip
    await imported(owner, api_database, stores, text.encode())
    olena = next(
        row for row in (await owner.ok("GET", "/api/people"))["items"] if row["given"] == "Olena"
    )
    async with api_database.session_factory() as db:
        family = await db.scalar(select(Family.id))
    await owner.ok(
        "PATCH",
        f"/api/families/{family}/children/{olena['id']}",
        {"relation1": "foster", "relation2": "foster"},
    )

    assert "court order" not in (await export(owner, version)).decode("utf-8")
