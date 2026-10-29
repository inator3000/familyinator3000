"""A shared NOTE / SNOTE and an extension pointer under a PLAC come back on export (audit 2
B-P2-4): the note's text is kept (written out under the place) and the pointer names the
kept record it pointed to, not ``@VOID@`` (5.5.1 and 7.0)."""

from __future__ import annotations

import pytest

from app.domain.gedcom import mapping
from app.domain.gedcom.lines import parse
from app.domain.gedcom.mapping.records import MAX_MAPPED_TEXT
from app.domain.gedcom.mapping.records import NOTE as NOTE_LIMIT
from tests.gedcom_roundtrip import export
from tests.gedcom_support import imported, lines, upload

pytestmark = pytest.mark.asyncio

NOTE = "Село перейменували після війни."


def _file(version: str, child: str, *records: str) -> bytes:
    return lines(
        "0 @I1@ INDI",
        "1 NAME Дмитро /Савчук/",
        "1 BIRT",
        "2 DATE 1900",
        "2 PLAC Новоселиця",
        child,
        *records,
        version=version,
    ).encode()


def _under_plac(text: str) -> list[str]:
    rows = text.splitlines()
    start = next(index for index, row in enumerate(rows) if row.startswith("2 PLAC Новоселиця"))
    found = []
    for row in rows[start + 1 :]:
        if not row[:1].isdigit() or int(row.split(" ", 1)[0]) <= 2:
            break
        found.append(row)
    return found


@pytest.mark.parametrize("version", ["5.5.1", "7.0"])
async def test_a_shared_note_on_a_place_keeps_its_text(owner, api_database, stores, version):
    tag = "SNOTE" if version == "7.0" else "NOTE"
    data = _file(version, f"3 {tag} @N1@", f"0 @N1@ {tag} {NOTE}")
    assert (await imported(owner, api_database, stores, data))["status"] == "done"
    text = (await export(owner, version)).decode()
    assert "@VOID@" not in text
    assert f"3 NOTE {NOTE}" in _under_plac(text)


@pytest.mark.parametrize("version", ["5.5.1", "7.0"])
async def test_an_extension_pointer_on_a_place_names_its_record(
    owner, api_database, stores, version
):
    data = _file(version, "3 _SOURCE @S1@", "0 @S1@ SOUR", "1 TITL Довідник населених пунктів")
    assert (await imported(owner, api_database, stores, data))["status"] == "done"
    text = (await export(owner, version)).decode()
    assert "@VOID@" not in text
    (pointer,) = [row for row in _under_plac(text) if "_SOURCE" in row]
    xref = pointer.split()[-1]
    assert f"0 {xref} SOUR" in text
    assert "Довідник населених пунктів" in text.split(f"0 {xref} SOUR", 1)[1].split("\n0 ", 1)[0]


async def test_a_shared_note_under_a_place_is_kept_once_and_cut(owner, stores) -> None:
    """As a shared note copied onto a record: one copy however often the place points to
    it, cut to the note limit, so what is kept stays as small as the file (Rei r1 on #179)."""

    note = "x" * 1_000_000
    text = lines(
        "0 @N1@ NOTE " + note,
        "0 @I1@ INDI",
        "1 BIRT",
        "2 PLAC Новоселиця",
        *["3 NOTE @N1@"] * 1000,
    )
    (person,) = mapping.map_archive(parse(text)).people
    (kept,) = [line for line in person.events[0].orig["plac"]["c"] if line["t"] == "NOTE"]
    assert kept["v"] == "x" * NOTE_LIMIT
    status, job = await upload(owner, text.encode())
    assert status == 201, job
    assert "value_cut" in {warning["code"] for warning in job["preview"]["warnings"]}


async def test_shared_notes_copied_under_places_past_the_text_budget_are_refused(
    owner, stores
) -> None:
    # Each place keeps one copy cut to the note limit: past the file's text budget the
    # file is refused, as for notes copied onto records.
    note = "y" * (NOTE_LIMIT + 1)
    births = [
        row
        for number in range(MAX_MAPPED_TEXT // NOTE_LIMIT + 10)
        for row in (f"0 @I{number}@ INDI", "1 BIRT", f"2 PLAC Село {number}", "3 NOTE @N1@")
    ]
    status, job = await upload(owner, lines("0 @N1@ NOTE " + note, *births).encode())
    assert status == 422, job
    assert job["detail"]["params"]["reason"] == "too_much_text"
