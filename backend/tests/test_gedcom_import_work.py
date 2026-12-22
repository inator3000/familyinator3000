"""What reading a GEDCOM file costs grows with the file, whatever the file holds.

Each file here is a few megabytes built so that a step which looks at the same bytes or
records again and again needs hours for it, and one that looks once needs well under a
second. It is read in a process of its own, which can be stopped: a regular expression
running for hours holds the interpreter's lock, and no timer inside the process fires.
"""

from __future__ import annotations

import os
import random
import subprocess
import sys
from pathlib import Path

import pytest

from app.application.imports import writer
from app.application.imports.writer import plan_families
from app.domain import dates
from app.domain.gedcom import encoding, mapping
from app.domain.gedcom.lines import GedcomError, parse
from app.domain.gedcom.mapping import records as mapping_records
from app.domain.text import one_line
from tests.gedcom_support import imported, lines, upload

BACKEND = Path(__file__).parents[1]
# Seconds: hundreds of times what a file takes, a small part of what it took.
STOP_AFTER = 120
MANY = 1_000_000
HEAD = "0 HEAD\n1 GEDC\n2 VERS 5.5.1\n1 CHAR UTF-8\n"
END = "\n0 TRLR\n"
PERSON = "0 @I1@ INDI\n"

READ = """
import sys
from app.application.imports.writer import plan_families
from app.domain.gedcom import encoding, mapping
from app.domain.gedcom.lines import parse
plan_families(mapping.map_archive(parse(encoding.decode(sys.stdin.buffer.read()).text)))
"""


def _ansi(value: bytes) -> bytes:
    return b"0 HEAD\n1 CHAR ANSI\n" + PERSON.encode() + b"1 NOTE " + value + END.encode()


def _record(*text: str) -> bytes:
    return "".join((HEAD, PERSON, *text, END)).encode()


FILES = {
    "letters without a space in an 8-bit file": lambda: _ansi(b"\xe9 " + b"a" * MANY),
    "spaces inside a place": lambda: _record("1 BIRT\n2 PLAC a", " " * MANY, "b"),
    "spaces inside a source title": lambda: _record("0 @S1@ SOUR\n1 TITL a", " " * MANY, "b"),
    "parentheses inside a date": lambda: _record("1 BIRT\n2 DATE INT ", "(" * MANY),
    "digits inside a date": lambda: _record("1 BIRT\n2 DATE ", "1" * MANY),
    "words before a date, again and again": lambda: _record(
        *["1 EVEN\n2 DATE " + "бл. " * 240_000 + "1930\n" for _ in range(35)]
    ),
    "spaces after a year": lambda: _record("1 BIRT\n2 DATE 1", " " * MANY, "x"),
    "spaces inside coordinates": lambda: _record(
        "1 BIRT\n2 PLAC a\n3 MAP\n4 LATI N1", " " * MANY, "x\n4 LONG E1"
    ),
    "slashes inside a name": lambda: _record("1 NAME ", "/" * MANY),
    "at signs inside a note": lambda: _record("1 NOTE ", "@" * MANY),
    "one address in many lines": lambda: _record(
        "0 @R1@ REPO\n1 ADDR ", "a" * 900_000, "\n", "2 CITY aab\n" * 150_000
    ),
    "a person with many associations": lambda: _record(
        "1 EVEN\n" * 150_000, "1 ASSO @I1@\n2 RELA godfather\n" * 150_000
    ),
}


# One person who is a child of 100,000 families, whose FAM records say how.
CHILD_OF_MANY = """
import sys
from app.domain.gedcom import mapping
from app.domain.gedcom.lines import parse
mapping.map_archive(parse(sys.stdin.read()))
"""

# One name for everyone, the same parents, and births that tell the later ones apart.
NAMESAKES = """
import sys
from app.application.imports.preview import _duplicates
from app.domain.gedcom import mapping
from app.domain.gedcom.lines import parse
archive = mapping.map_archive(parse(sys.stdin.read()))
_duplicates(archive.people, archive.families, [])
"""


def _families(children: int) -> str:
    """The FAM records of one couple (@I1@ and @I2@) with ``children``, 100 in each."""

    return "".join(
        f"0 @F{start}@ FAM\n1 HUSB @I1@\n1 WIFE @I2@\n"
        + "".join(f"1 CHIL @C{n}@\n" for n in range(start, min(start + 100, children)))
        for start in range(0, children, 100)
    )


# Only the file's first 64 KiB are searched for its character set, so one search over
# blank lines took seconds, not hours: many of them here.
DETECT = """
import sys
from app.domain.gedcom import encoding
data = sys.stdin.buffer.read()
for _ in range(200):
    encoding.detect(data)
"""


def _run(script: str, data: bytes) -> None:
    done = subprocess.run(
        [sys.executable, "-c", script],
        input=data,
        cwd=BACKEND,
        env={**os.environ, "DATABASE_URL": "sqlite+aiosqlite://"},
        capture_output=True,
        timeout=STOP_AFTER,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-2000:].decode()


@pytest.mark.parametrize("name", FILES)
def test_a_file_is_read_in_one_pass(name):
    _run(READ, FILES[name]())


def test_a_child_of_very_many_families_is_linked_in_one_pass():
    count = 100_000
    _run(
        CHILD_OF_MANY,
        _record(
            *(f"1 FAMC @F{n}@\n" for n in range(count)),
            *(f"0 @F{n}@ FAM\n1 CHIL @I1@\n2 _FREL adopted\n" for n in range(count)),
        ),
    )


def test_a_couple_in_very_many_records_is_joined_in_one_pass():
    count = 190_000
    _run(
        READ,
        _record("0 @I2@ INDI\n", *(f"0 @C{n}@ INDI\n" for n in range(count)), _families(count)),
    )


def test_very_many_namesakes_with_the_same_parents_are_compared_in_one_pass():
    alike, apart = 40_000, 3_000
    names = "".join(f"1 NAME Same /{letter}ovenko/\n" for letter in "ABCDEFGHKLMNPRST")
    _run(
        NAMESAKES,
        _record(
            "0 @I2@ INDI\n",
            *(
                f"0 @C{n}@ INDI\n{names}1 BIRT\n2 DATE {1 if n < alike else 3 * (n - alike) + 9}\n"
                for n in range(alike + apart)
            ),
            _families(alike + apart),
        ),
    )


def test_blank_lines_before_the_character_set_are_passed_over_once():
    _run(DETECT, b"0 HEAD\n" + b"\n" * 65_536 + b"0 TRLR\n")


# -- family plans: the work is counted --------------------------------------------------


def _plan(*text: str):
    return plan_families(mapping.map_archive(parse(lines(*text))))


def _person(number: int) -> tuple[str, str]:
    return f"0 @I{number}@ INDI", f"1 NAME Person{number} /Fictional/"


def _family(number: int, parent: int, child: int) -> tuple[str, str, str]:
    return f"0 @F{number}@ FAM", f"1 HUSB @I{parent}@", f"1 CHIL @I{child}@"


def _cousins(generations: int, couples: int, group: int, *, circle: int | None = None):
    """A tree whose mates come from groups of ``group`` couples, so lines meet again and
    again, with its FAM records in no order. ``circle``: the first ancestor is also a child
    of this generation."""

    pick = random.Random(generations)
    people = [
        mapping.PersonRec(xref=f"{g}-{n}")
        for g in range(generations + 1)
        for n in range(2 * couples)
    ]
    families = []

    def family(partner1: str, partner2: str, children: list[str]) -> None:
        xref = f"F{len(families)}"
        families.append(
            mapping.FamilyRec(xref=xref, partner1=partner1, partner2=partner2, children=children)
        )

    for generation in range(generations):
        for start in range(0, couples, group):
            members = [f"{generation}-{n}" for n in range(2 * start, 2 * (start + group))]
            pick.shuffle(members)
            for index in range(group):
                child = 2 * (start + index)
                family(
                    members[2 * index],
                    members[2 * index + 1],
                    [f"{generation + 1}-{child}", f"{generation + 1}-{child + 1}"],
                )
    if circle is not None:
        family(f"{circle}-0", f"{circle}-1", ["0-0"])
    pick.shuffle(families)
    return mapping.Archive(
        mapping_records.Header(), people, families, [], [], [], [], mapping.Report()
    )


@pytest.mark.parametrize(
    ("generations", "couples", "group"),
    [(20, 2500, 50), (30, 200, 200), (40, 1250, 50), (3000, 1, 1)],
)
def test_no_tree_without_a_circle_is_too_complex(monkeypatch, generations, couples, group):
    monkeypatch.setattr(writer, "MAX_CIRCLE_STEPS", 0)
    archive = _cousins(generations, couples, group)
    plans, _alias = plan_families(archive)
    assert sum(len(plan.children) for plan in plans) == 2 * generations * couples
    assert not archive.report.counts


@pytest.mark.parametrize("generations", [30, 50])
def test_one_wrong_link_in_an_entangled_tree_leaves_the_rest(generations):
    archive = _cousins(generations, 200, 200, circle=generations)
    plans, _alias = plan_families(archive)
    left_out = archive.report.counts["link_cycle"]
    assert 1 <= left_out <= 10
    assert sum(len(plan.children) for plan in plans) == 2 * generations * 200 + 1 - left_out
    # Nobody is their own ancestor any more.
    assert not writer._circular(plans)


@pytest.mark.parametrize("closing", [0, 1, 2])
def test_a_link_that_closes_a_circle_is_left_out_whichever_comes_last(closing):
    links = [(0, 1), (1, 2), (2, 0)]
    links.append(links.pop(closing))
    archive = mapping.map_archive(
        parse(
            lines(
                *(line for n in range(3) for line in _person(n)),
                *(line for n, link in enumerate(links) for line in _family(n, *link)),
            )
        )
    )
    plans, _alias = plan_families(archive)
    assert sum(len(plan.children) for plan in plans) == 2
    assert archive.report.counts["link_cycle"] == 1
    last = links[-1]
    assert archive.report.examples["link_cycle"] == [f"@I{last[1]}@ in @F2@"]


@pytest.mark.asyncio
async def test_a_person_who_is_a_child_of_hundreds_of_families_is_refused(owner, stores):
    count = writer.MAX_CHILD_FAMILIES + 1
    text = lines(
        *_person(0), *_person(1), *(line for n in range(count) for line in _family(n, 0, 1))
    )
    status, answer = await upload(owner, text.encode())
    assert status == 422, answer
    assert answer["detail"]["params"]["reason"] == "too_complex"


def test_only_the_people_of_a_circle_are_searched(monkeypatch):
    """A circle in the first 12 of 40 generations takes some 660 steps. With the thousands
    of people below it, it would take 3.6 million; with those above only, 13,000."""

    monkeypatch.setattr(writer, "MAX_CIRCLE_STEPS", 3000)
    archive = _cousins(40, 100, 100, circle=12)
    plans, _alias = plan_families(archive)
    left_out = archive.report.counts["link_cycle"]
    assert 1 <= left_out <= 10
    assert sum(len(plan.children) for plan in plans) == 2 * 40 * 100 + 1 - left_out


def test_the_search_for_a_circle_stops_at_its_limit(monkeypatch):
    monkeypatch.setattr(writer, "MAX_CIRCLE_STEPS", 1000)
    with pytest.raises(GedcomError) as refused:
        plan_families(_cousins(30, 20, 20, circle=30))
    assert refused.value.code == "too_complex"


# -- what is read stays the same ----------------------------------------------------------


@pytest.mark.parametrize("ending", ["\n", "\r\n", "\r"])
def test_the_character_set_is_read_with_every_line_ending(ending):
    text = ending.join(("0 HEAD", "1 SOUR x", "", "  1 CHAR  MACINTOSH", "0 @N1@ NOTE né", ""))
    decoded = encoding.decode(text.encode("mac_roman"))
    assert (decoded.encoding, decoded.declared) == ("macintosh", "MACINTOSH")
    assert "né" in decoded.text


def test_an_empty_character_set_does_not_take_the_next_line():
    decoded = encoding.decode(b"0 HEAD\n1 CHAR\n1 SOUR x\n0 TRLR\n")
    assert (decoded.encoding, decoded.declared) == ("utf-8", None)


def test_cyrillic_words_are_found_among_latin_ones():
    cyrillic = "Іван abcКоваль Марія plain words".encode("cp1251")
    assert encoding.looks_cp1251(cyrillic)
    assert not encoding.looks_cp1251("né café à demi, naïve".encode("cp1252"))


def test_one_line_joins_at_breaks_and_keeps_other_spaces():
    assert one_line("a  b \t\n c\u00a0 d\x00") == "a  b c\u00a0 d"


def test_a_typed_date_is_still_read_beside_long_words():
    words = "as the priest wrote it " * 60
    archive = mapping.map_archive(
        parse(
            lines(
                "0 @I1@ INDI", "1 BIRT", f"2 DATE INT 07.07.1930 ({words})",
                "1 DEAT", "2 DATE " + "бл. " * 200 + "1930",
            )
        )
    )  # fmt: skip
    birth, death = (event.date for event in archive.people[0].events)
    assert (birth.start.year, birth.start.month) == (1930, 7)
    assert death.phrase_only
    assert death.phrase.startswith("бл. бл.")


@pytest.mark.parametrize(
    ("text", "year", "phrase"),
    [
        ("INT 1900 (about (then))", 1900, "about (then)"),
        ("int 7 JUL 1900(a letter)", 1900, "a letter"),
        ("INT 1900 ()", 1900, None),
    ],
)
def test_an_interpreted_date_keeps_its_phrase(text, year, phrase):
    value = dates.parse(text)
    assert (value.start.year, value.phrase) == (year, phrase)


@pytest.mark.parametrize("text", ["INT 1900", "INT (words)", "INT 1900 (words", "INT 1900 (a) b"])
def test_an_interpreted_date_needs_a_date_and_a_phrase(text):
    with pytest.raises(dates.DateError):
        dates.parse(text)


@pytest.mark.asyncio
async def test_places_of_one_name_stay_apart_and_are_found_again(owner, api_database, stores):
    def file(*places: str) -> bytes:
        return lines(
            *(
                line
                for number, place in enumerate(places)
                for line in (*_person(number), "1 BIRT", f"2 PLAC {place}")
            )
        ).encode()

    first = file("Church, Upper, Land", "Church, Lower, Land", "Church", "church, upper, land")
    assert (await imported(owner, api_database, stores, first))["status"] == "done"
    status, again = await upload(owner, file("Church, Lower, Land", "Church", "Church, New, Land"))
    assert status == 201, again
    assert again["preview"]["places"]["matched"] == 2
    assert again["preview"]["places"]["places_to_create"] == 2
