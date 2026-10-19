"""Genealogical dates: the GEDCOM grammar, calendars, bounds and overlaps."""

from __future__ import annotations

from datetime import date

import pytest

from app.domain import dates
from app.domain.dates import DateError, GenealogicalDate, PartialDate, parse

# (GEDCOM in, display, canonical GEDCOM out)
FORMS = [
    ("14 MAY 1921", "14 May 1921", "14 MAY 1921"),
    ("MAY 1921", "May 1921", "MAY 1921"),
    ("1921", "1921", "1921"),
    ("ABT 1890", "abt. 1890", "ABT 1890"),
    ("CAL 1890", "calc. 1890", "CAL 1890"),
    ("EST 1890", "est. 1890", "EST 1890"),
    ("BEF 1920", "bef. 1920", "BEF 1920"),
    ("AFT 1944", "aft. 1944", "AFT 1944"),
    ("BET 1880 AND 1885", "bet. 1880 and 1885", "BET 1880 AND 1885"),
    ("FROM 1941 TO 1945", "1941–1945", "FROM 1941 TO 1945"),
    ("FROM 1952", "from 1952", "FROM 1952"),
    ("TO 1960", "to 1960", "TO 1960"),
    ("@#DJULIAN@ 21 FEB 1894", "21 Feb 1894 O.S.", "@#DJULIAN@ 21 FEB 1894"),
    (
        "BET @#DJULIAN@ 1880 AND @#DJULIAN@ 1885",
        "bet. 1880 and 1885 O.S.",
        "BET @#DJULIAN@ 1880 AND @#DJULIAN@ 1885",
    ),
    (
        "(in the spring after the war)",
        "in the spring after the war",
        "(in the spring after the war)",
    ),
    ("INT 14 MAY 1921 (fourteenth of May)", "14 May 1921", "INT 14 MAY 1921 (fourteenth of May)"),
]


@pytest.mark.parametrize(("source", "shown", "canonical"), FORMS)
def test_gedcom_forms_round_trip(source, shown, canonical):
    value = parse(source)
    assert (value.display, value.gedcom) == (shown, canonical)
    assert parse(value.gedcom) == value
    # The display form reads back as the same date (a phrase-only date's
    # display is its bare phrase, which is no date syntax).
    if value.start is not None:
        assert parse(value.display).gedcom == value.gedcom.replace(
            f" ({value.phrase})", ""
        ).replace("INT ", "")


def test_lenient_input_reads_as_the_canonical_form():
    assert parse("  abt.   1890 ").gedcom == "ABT 1890"
    assert parse("14 may 1921").gedcom == "14 MAY 1921"
    assert parse("14 September 1921").gedcom == "14 SEP 1921"
    assert parse("1941-1945").gedcom == "FROM 1941 TO 1945"
    assert parse("JULIAN 21 FEB 1894").gedcom == "@#DJULIAN@ 21 FEB 1894"
    assert parse("BET @#DJULIAN@ 1880 AND 1885").calendar == "julian"


def test_julian_dates_convert_to_gregorian_across_the_century_leap_days():
    # 10 days apart until the Julian 29 Feb 1700, 11 until 1800, 12 until 1900, then 13.
    assert parse("@#DJULIAN@ 18 FEB 1700").earliest == date(1700, 2, 28)
    assert parse("@#DJULIAN@ 29 FEB 1700").earliest == date(1700, 3, 11)
    assert parse("@#DJULIAN@ 29 FEB 1800").earliest == date(1800, 3, 12)
    assert parse("@#DJULIAN@ 29 FEB 1900").earliest == date(1900, 3, 13)
    assert parse("@#DJULIAN@ 1 MAR 1900").earliest == date(1900, 3, 14)
    assert parse("@#DJULIAN@ 5 OCT 1582").earliest == date(1582, 10, 15)
    assert parse("21 Feb 1894 O.S.").earliest == date(1894, 3, 5)


@pytest.mark.parametrize(
    "source",
    ["29 FEB 1900", "30 FEB 1904", "31 APR 1921", "@#DJULIAN@ 30 FEB 1900", "0 MAY 1921"],
)
def test_days_that_do_not_exist_are_refused(source):
    with pytest.raises(DateError):
        parse(source)


def test_leap_days_follow_their_calendar():
    assert parse("29 FEB 2000").earliest == date(2000, 2, 29)
    assert parse("@#DJULIAN@ 29 FEB 1900").start == PartialDate(1900, 2, 29)


@pytest.mark.parametrize(
    "source", ["BET 1885 AND 1880", "FROM 1945 TO 1941", "BET 1880", "14 FOO 1921", "", "ABT"]
)
def test_malformed_and_backwards_dates_are_refused(source):
    with pytest.raises(DateError):
        parse(source)


def test_parts_are_validated_like_parsed_text():
    with pytest.raises(DateError):
        GenealogicalDate("exact", PartialDate(1921, None, 14))
    with pytest.raises(DateError):
        GenealogicalDate("exact", PartialDate(1921), PartialDate(1922))
    with pytest.raises(DateError):
        GenealogicalDate("about")
    assert GenealogicalDate(phrase="unknown").display == "unknown"


def test_bounds_widen_partial_and_approximate_dates():
    assert dates.bounds(parse("1921")) == (date(1921, 1, 1), date(1921, 12, 31))
    assert dates.bounds(parse("FEB 1924")) == (date(1924, 2, 1), date(1924, 2, 29))
    assert dates.bounds(parse("ABT 1890")) == (date(1885, 1, 1), date(1895, 12, 31))
    assert dates.bounds(parse("BEF 1920")) == (None, date(1919, 12, 31))
    assert dates.bounds(parse("AFT 1944")) == (date(1945, 1, 1), None)
    assert dates.bounds(parse("FROM 1952")) == (date(1952, 1, 1), None)
    assert dates.bounds(parse("TO 1960")) == (None, date(1960, 12, 31))
    assert dates.bounds(parse("BET 1880 AND 1885")) == (date(1880, 1, 1), date(1885, 12, 31))
    assert dates.bounds(parse("(phrase)")) == (None, None)


def test_overlapping_claims_agree_and_disjoint_ones_conflict():
    assert not dates.intersects(parse("14 MAY 1921"), parse("1923"))
    assert dates.intersects(parse("ABT 1890"), parse("1891"))
    assert dates.intersects(parse("BEF 1920"), parse("1919"))
    assert not dates.intersects(parse("BEF 1920"), parse("1920"))
    assert dates.intersects(parse("AFT 1900"), parse("BEF 1920"))
    assert dates.intersects(parse("(phrase)"), parse("1921"))


def test_sort_keys_order_by_day_then_qualifier():
    ordered = ["BEF 1920", "1920", "ABT 1920", "MAY 1920", "14 MAY 1920", "AFT 1920", "1921"]
    keys = [parse(text).sort_key for text in ordered]
    assert keys == sorted(keys)
    assert parse("(phrase)").sort_key is None


@pytest.mark.parametrize(
    "source", ["BEF 1", "bef. 1 Jan 1", "AFT 9999", "AFT 31 DEC 9999", "BEF @#DJULIAN@ 2 JAN 1"]
)
def test_open_bounds_beyond_the_first_or_last_day_are_refused(source):
    with pytest.raises(DateError):
        parse(source)
    assert parse("BEF 2").latest == date(1, 12, 31)
