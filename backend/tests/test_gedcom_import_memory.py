"""Reading a GEDCOM file stays inside the memory the shipped Compose file gives the app
(``mem_limit: 1g``), and reading it in pieces reads the same text."""

from __future__ import annotations

import tracemalloc

import pytest

from app import config
from app.application.imports import package
from app.domain.gedcom import encoding, mapping
from app.domain.gedcom.lines import GedcomError, Limits, parse
from tests.gedcom_support import lines

MB = 1024 * 1024
# What 1 GB leaves for one file: the server itself takes about 200 MB.
ROOM = 750 * MB
SAMPLE = 60_000


def _peak(path, limits: Limits) -> tuple[int, str | None]:
    """The most memory reading ``path`` held, and why it was refused (None: it was read)."""

    refused = None
    tracemalloc.start()
    try:
        package.read(path, None, package.PackageLimits(line_limits=limits))
    except GedcomError as error:
        refused = error.code
    finally:
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
    return peak, refused


@pytest.mark.parametrize(
    "repeated",
    [
        "1 NOTE x",
        "1 EVEN",
        "1 BIRT\n2 DATE 1 JAN 1900",
        "1 _X\n2 _Y",
        "1 EVEN\n2 SOUR x",
        "1 NAME a",
    ],
)
def test_the_largest_file_of_short_lines_fits(tmp_path, repeated):
    path = tmp_path / "short.ged"
    count = SAMPLE // (repeated.count("\n") + 1)
    path.write_text(lines("0 @I1@ INDI", *[repeated] * count))
    peak, refused = _peak(path, Limits(max_lines=config.FAMILY_IMPORT_MAX_LINES))
    assert refused is None
    assert peak / SAMPLE * config.FAMILY_IMPORT_MAX_LINES < ROOM


def test_records_are_let_go_as_they_are_read(tmp_path, monkeypatch):
    path = tmp_path / "people.ged"
    path.write_text(
        lines(*(f"0 @I{n}@ INDI\n1 NAME Person{n}\n1 SEX M\n1 _X y\n1 _Y z" for n in range(8000)))
    )
    peak, refused = _peak(path, Limits())
    read = mapping.map_archive
    monkeypatch.setattr(mapping, "map_archive", lambda parsed, consume=False: read(parsed))
    kept, _refused = _peak(path, Limits())
    assert refused is None
    # Against the lines and what they became, all in memory together.
    assert peak < 0.85 * kept


def test_a_file_with_too_many_lines_is_refused_before_they_are_read(tmp_path):
    path = tmp_path / "many.ged"
    path.write_text(lines("0 @I1@ INDI", *["1 NOTE x"] * 500_000))
    peak, refused = _peak(path, Limits(max_lines=400_000))
    assert refused == "too_many_lines"
    # The file itself and what finding its character set takes; its lines take ten times that.
    assert peak < 2 * path.stat().st_size


def test_one_wide_character_does_not_widen_the_whole_file(tmp_path):
    path = tmp_path / "wide.ged"
    path.write_text(lines("0 @I1@ INDI", *["1 _X " + "a" * 100_000] * 150, "1 _X 🌳"))
    size = path.stat().st_size
    peak, refused = _peak(path, Limits())
    assert refused is None
    # The bytes and the values; as one text it would take four times the size and more.
    assert peak < 2.5 * size + 4 * MB


# -- the pieces --------------------------------------------------------------------------

TEXT = lines(
    "0 @I1@ INDI", "1 NAME Іван /Коваль/", "1 NOTE перший", "2 CONT другий", "2 CONC é🌳",
    "wrapped", "", "1 _LONG " + "довгий " * 30,
)  # fmt: skip


@pytest.mark.parametrize("block", [1, 2, 3, 7, 64, 1024])
@pytest.mark.parametrize("ending", ["\n", "\r\n", "\r"])
@pytest.mark.parametrize("name", ["utf-8", "utf-8-sig", "utf-16", "utf-16-be"])
def test_a_file_read_in_pieces_is_the_same_file(monkeypatch, name, ending, block):
    text = TEXT.replace("\n", ending)
    data = text.encode(name)
    monkeypatch.setattr(encoding, "BLOCK", block)
    reader = encoding.Reader(data)
    pieces = list(reader.pieces())
    assert "".join(pieces) == text
    assert reader.replaced == 0
    whole, parted = parse(text), parse(pieces)
    assert (parted.lines, parted.wrapped_lines, parted.notes) == (whole.lines, 1, 1)
    assert [_tree(node) for node in parted.records] == [_tree(node) for node in whole.records]


def _tree(node) -> tuple:
    return (node.line, node.tag, node.xref, node.value, [_tree(child) for child in node.children])
