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


# -- typed input --------------------------------------------------------------

# (typed, display): every form reads as the date the display names.
TYPED = [
    # numeric: with dots the day comes first; ISO year first
    ("07.07.2012", "7 Jul 2012"),
    ("7.7.2012", "7 Jul 2012"),
    ("31.12.1899", "31 Dec 1899"),
    ("07.2012", "Jul 2012"),
    ("7.2012", "Jul 2012"),
    ("2012-07-07", "7 Jul 2012"),
    ("2012-07", "Jul 2012"),
    ("2012-12", "Dec 2012"),
    ("2001-01", "Jan 2001"),
    ("0988-07-15", "15 Jul 988"),
    # Ukrainian and Russian month names, any case, nominative and genitive
    ("7 липня 2012", "7 Jul 2012"),
    ("липень 2012", "Jul 2012"),
    ("7 ЛИПНЯ 2012", "7 Jul 2012"),
    ("1 січня 1900", "1 Jan 1900"),
    ("лютий 1900", "Feb 1900"),
    ("14 травня 1921", "14 May 1921"),
    ("22 червня 1941", "22 Jun 1941"),
    ("1 вересня 1939", "1 Sep 1939"),
    ("листопад 1932", "Nov 1932"),
    ("31 грудня 1999", "31 Dec 1999"),
    ("7 июля 2012", "7 Jul 2012"),
    ("Июль 2012", "Jul 2012"),
    ("9 мая 1945", "9 May 1945"),
    ("май 1945", "May 1945"),
    ("12 апреля 1961", "12 Apr 1961"),
    ("декабрь 1991", "Dec 1991"),
    # the dotted abbreviations
    ("1 січ. 1900", "1 Jan 1900"),
    ("1 лют. 1900", "1 Feb 1900"),
    ("1 бер. 1900", "1 Mar 1900"),
    ("1 берез. 1900", "1 Mar 1900"),
    ("1 квіт. 1900", "1 Apr 1900"),
    ("1 трав. 1900", "1 May 1900"),
    ("1 черв. 1900", "1 Jun 1900"),
    ("1 лип. 1900", "1 Jul 1900"),
    ("1 серп. 1900", "1 Aug 1900"),
    ("1 вер. 1900", "1 Sep 1900"),
    ("1 верес. 1900", "1 Sep 1900"),
    ("1 жовт. 1900", "1 Oct 1900"),
    ("1 жов. 1900", "1 Oct 1900"),
    ("1 лист. 1900", "1 Nov 1900"),
    ("1 листоп. 1900", "1 Nov 1900"),
    ("1 лис. 1900", "1 Nov 1900"),
    ("1 груд. 1900", "1 Dec 1900"),
    ("1 янв. 1900", "1 Jan 1900"),
    ("1 февр. 1900", "1 Feb 1900"),
    ("1 мар. 1900", "1 Mar 1900"),
    ("1 апр. 1900", "1 Apr 1900"),
    ("1 июн. 1900", "1 Jun 1900"),
    ("1 июл. 1900", "1 Jul 1900"),
    ("1 авг. 1900", "1 Aug 1900"),
    ("1 сент. 1900", "1 Sep 1900"),
    ("1 окт. 1900", "1 Oct 1900"),
    ("1 нояб. 1900", "1 Nov 1900"),
    ("1 дек. 1900", "1 Dec 1900"),
    # the year word of a metric book is dropped
    ("7 липня 2012 р.", "7 Jul 2012"),
    ("7 липня 2012 року", "7 Jul 2012"),
    ("7 июля 2012 г.", "7 Jul 2012"),
    ("7 июля 2012 года", "7 Jul 2012"),
    ("1941–1945 рр.", "1941–1945"),
    ("07.07.2012 р.", "7 Jul 2012"),
    ("07.07.2012р.", "7 Jul 2012"),
    ("2012-07-07р.", "7 Jul 2012"),
    ("1941–1945рр.", "1941–1945"),
    # qualifiers, ranges and calendars with the new parts
    ("abt. 07.07.2012", "abt. 7 Jul 2012"),
    ("bef. 05.1945", "bef. May 1945"),
    ("aft. 2012-07", "aft. Jul 2012"),
    ("calc. 1.5.1910", "calc. 1 May 1910"),
    ("est. травень 1910", "est. May 1910"),
    ("bet. 1.5.1910 and 4.6.1912", "bet. 1 May 1910 and 4 Jun 1912"),
    ("BET 1.5.1910 AND 4.6.1912", "bet. 1 May 1910 and 4 Jun 1912"),
    ("from 01.1941 to 05.1945", "Jan 1941–May 1945"),
    ("FROM 22 червня 1941 TO 9 мая 1945", "22 Jun 1941–9 May 1945"),
    ("1.5.1910–4.6.1912", "1 May 1910–4 Jun 1912"),
    ("1.5.1910-4.6.1912", "1 May 1910–4 Jun 1912"),
    ("2012-07-07 - 2013-01-01", "7 Jul 2012–1 Jan 2013"),
    ("2012-07-07–2013-01-01", "7 Jul 2012–1 Jan 2013"),
    ("07.07.1894 O.S.", "7 Jul 1894 O.S."),
    ("@#DJULIAN@ 07.07.1894", "7 Jul 1894 O.S."),
    ("ABT @#DJULIAN@ 21.02.1894", "abt. 21 Feb 1894 O.S."),
    ("29.02.1900 O.S.", "29 Feb 1900 O.S."),
    ("29.02.2000", "29 Feb 2000"),
    # the month first, with a comma, a dot or an ordinal
    ("March 12, 1960", "12 Mar 1960"),
    ("Mar 12 1960", "12 Mar 1960"),
    ("Mar. 12, 1960", "12 Mar 1960"),
    ("march 12th, 1960", "12 Mar 1960"),
    ("12 March, 1960", "12 Mar 1960"),
    ("12th of March 1960", "12 Mar 1960"),
    ("March, 1960", "Mar 1960"),
    ("березня 12, 1960", "12 Mar 1960"),
    ("c. 1960-03-12", "abt. 12 Mar 1960"),
    # a year before 100: no day can be meant, or its zeros say it is a year
    ("May 45", "May 45"),
    ("Dec 0012", "Dec 12"),
    ("bef. Mar 12, 1960", "bef. 12 Mar 1960"),
    ("bet. Mar 12, 1960 and May 1, 1961", "bet. 12 Mar 1960 and 1 May 1961"),
    ("Mar 12, 1960 – May 1, 1961", "12 Mar 1960–1 May 1961"),
    # «about», as people and the tree write it
    ("c. 1930", "abt. 1930"),
    ("c.1930", "abt. 1930"),
    ("c 1930", "abt. 1930"),
    ("ca. 1930", "abt. 1930"),
    ("circa 1930", "abt. 1930"),
    ("Circa March 12, 1930", "abt. 12 Mar 1930"),
    ("~1930", "abt. 1930"),
    ("around 1930", "abt. 1930"),
    ("abt.1930", "abt. 1930"),
    ("бл. 1930", "abt. 1930"),
    ("бл.1930", "abt. 1930"),
    ("Бл. 1930 р.", "abt. 1930"),
    ("близько 1930", "abt. 1930"),
    ("близько 12 березня 1930 року", "abt. 12 Mar 1930"),
    ("біля 1930", "abt. 1930"),
    ("приблизно 1930", "abt. 1930"),
    ("около 1930", "abt. 1930"),
    ("ок. 1930 г.", "abt. 1930"),
    # before and after, since and until, a range
    ("до 1930", "bef. 1930"),
    ("до травня 1930", "bef. May 1930"),
    ("перед 1930", "bef. 1930"),
    ("після 1930", "aft. 1930"),
    ("Після 12.03.1930", "aft. 12 Mar 1930"),
    ("после 1930", "aft. 1930"),
    ("since 1930", "from 1930"),
    ("until 1930", "to 1930"),
    ("з 1930", "from 1930"),
    ("від 1930 до 1935", "1930–1935"),
    ("з 1 травня 1930 по 1935", "1 May 1930–1935"),
    ("між 1930 і 1935", "bet. 1930 and 1935"),
    ("між 1930 та 1935 рр.", "bet. 1930 and 1935"),
    ("между 1930 и 1935", "bet. 1930 and 1935"),
    # the same said by the form's own qualifier or its Julian switch
    ("ABT c. 1930", "abt. 1930"),
    ("BEF до 1930", "bef. 1930"),
    ("@#DJULIAN@ бл. 1890", "abt. 1890 O.S."),
    ("ABT @#DJULIAN@ c. 1890", "abt. 1890 O.S."),
    ("@#DJULIAN@ March 12, 1890", "12 Mar 1890 O.S."),
    ("@#DJULIAN@ між 1890 і 1895", "bet. 1890 and 1895 O.S."),
    # the old forms read as before
    ("1941-1945", "1941–1945"),
    ("14 May 1921", "14 May 1921"),
    ("14 MAY 1921", "14 May 1921"),
    ("abt. 1890", "abt. 1890"),
    ("21 Feb 1894 O.S.", "21 Feb 1894 O.S."),
    ("(сьоме липня 2012)", "сьоме липня 2012"),
]


@pytest.mark.parametrize(("typed", "shown"), TYPED)
def test_typed_dates_read_as_the_date_they_name(typed, shown):
    value = dates.read(typed)
    assert value.display == shown
    # Stored and shown as today: the canonical form reads back as the same date.
    assert parse(value.gedcom) == value


def test_a_typed_phrase_keeps_its_words():
    value = dates.read("INT 07.07.2012 (сьоме липня 2012 р.)")
    assert (value.display, value.phrase) == ("7 Jul 2012", "сьоме липня 2012 р.")


def test_an_interpreted_about_is_read_with_its_phrase():
    value = dates.read("INT c. 1930 (on the back)")
    assert (value.qualifier, value.display, value.phrase) == ("about", "abt. 1930", "on the back")


def test_a_phrase_after_an_about_keeps_its_words():
    value = dates.read("INT March 12, 1960 (c. 1960 on the back, до війни)")
    assert (value.display, value.phrase) == ("12 Mar 1960", "c. 1960 on the back, до війни")


# (typed, field, message): what the field shows.
REFUSED = [
    ("32.07.2012", "start.day", "Jul 2012 has no day 32"),
    ("31.04.1921", "start.day", "Apr 1921 has no day 31"),
    ("00.07.2012", "start.day", "Jul 2012 has no day 0"),
    ("29.02.1900", "start.day", "Feb 1900 has no day 29"),
    ("30.02.1900 O.S.", "start.day", "Feb 1900 has no day 30 in the Julian calendar"),
    ("2012-02-30", "start.day", "Feb 2012 has no day 30"),
    ("07.13.2012", "text", "There is no month 13: with dots the day comes first (13.07.2012)"),
    ("13.13.2012", "text", "The month goes from 1 to 12"),
    ("07.00.2012", "text", "The month goes from 1 to 12"),
    ("13.2012", "text", "The month goes from 1 to 12"),
    ("2012-13-01", "text", "The month goes from 1 to 12"),
    ("07.07.12", "text", "Write the year in full, as in 07.07.2012"),
    ("7.12", "text", "Write the year in full, as in 7.12.2012"),
    ("13.07", "text", "Write the year in full, as in 13.07.2012"),
    ("07.07", "text", "Write the year in full, as in 07.07.2012"),
    ("7.45", "text", "Write the year in full, as in 7.2012"),
    ("bet. 1.5.10 and 1912", "text", "Write the year in full, as in 1.5.2012"),
    # with slashes, or hyphens and the year last, the day and the month can swap
    (
        "03/04/1960",
        "text",
        "03/04/1960 can mean 3 Apr or 4 Mar 1960: write the month as a word, 3 Apr 1960",
    ),
    (
        "3-4-1960",
        "text",
        "3-4-1960 can mean 3 Apr or 4 Mar 1960: write the month as a word, 3 Apr 1960",
    ),
    (
        "abt. 03/04/1960",
        "text",
        "03/04/1960 can mean 3 Apr or 4 Mar 1960: write the month as a word, 3 Apr 1960",
    ),
    ("25/03/1960", "text", "Write 25/03/1960 with the month as a word: 25 Mar 1960"),
    ("03/25/1960", "text", "Write 03/25/1960 with the month as a word: 25 Mar 1960"),
    ("07/07/2012", "text", "Write 07/07/2012 with the month as a word: 7 Jul 2012"),
    *[
        (
            slashed,
            "text",
            f"{slashed} is not clear: write the month as a word and the year in full, 7 Jul 2012",
        )
        for slashed in ("07/2012", "03/04/60", "25/25/1960")
    ],
    # a day and a month without a year (the 12 was read as the year 12)
    ("Mar 12", "text", "Mar 12 has no year: write 12 Mar 1960"),
    ("12 березня", "text", "12 березня has no year: write 12 Mar 1960"),
    ("bef. Mar 12", "text", "Mar 12 has no year: write 12 Mar 1960"),
    ("bet. Mar 12 and Mar 14, 1960", "text", "Mar 12 has no year: write 12 Mar 1960"),
    # two qualifiers that disagree, or one inside a range
    ("BEF c. 1930", "text", "Choose one: before or about"),
    (
        "bet. c. 1930 and 1935",
        "text",
        "Write each end of a range as a plain date: 1930, Mar 1930 or 12 Mar 1930",
    ),
    (
        "c. 1930–1935",
        "text",
        "Write each end of a range as a plain date: 1930, Mar 1930 or 12 Mar 1930",
    ),
    ("May 12, 45", "text", "Write the year in full, as in 12 May 1960"),
    # the Cyrillic с: «since» in Russian, or the c. of circa typed on that keyboard
    ("с. 1930", "text", "Write abt. 1930 or from 1930: this с can mean either"),
    ("7 липеня 2012", "start.month", "Unknown month 'липеня'"),
    ("1941-45", "end", "The end comes before the start"),
    # a year and a month that can also be a shortened range of years
    (
        "1910-12",
        "text",
        "1910-12 can mean Dec 1910 or the years 1910–1912: write 12.1910 or 1910–1912",
    ),
    (
        "2000-05",
        "text",
        "2000-05 can mean May 2000 or the years 2000–2005: write 05.2000 or 2000–2005",
    ),
    ("1910-12 рр.", "end", "The end comes before the start"),
    ("1941-05 рр.", "end", "The end comes before the start"),
    ("seventh", None, "Not a date: write it as 7 Jul 2012, 07.07.2012, Jul 2012 or 2012"),
]


@pytest.mark.parametrize(("typed", "field", "message"), REFUSED)
def test_typed_dates_that_cannot_be_are_refused_with_a_reason(typed, field, message):
    with pytest.raises(DateError) as caught:
        dates.read(typed)
    assert (caught.value.field, str(caught.value)) == (field, message)


@pytest.mark.parametrize(
    "typed",
    [
        "07.07.2012",
        "2012-07-07",
        "2012-07",
        "7 липня 2012 р.",
        "March 12, 1960",
        "c. 1930",
        "до 1930",
    ],
)
def test_gedcom_files_keep_to_the_gedcom_grammar(typed):
    # An import reads a non-standard DATE as a phrase, as before.
    with pytest.raises(DateError):
        parse(typed)


@pytest.mark.parametrize(
    ("text", "year"),
    [
        ("BEF 1998", 1997),
        ("BEF 1 JAN 1998", 1997),
        ("BEF 5 MAR 1998", 1998),
        ("AFT 1920", 1920),
        ("BET 1920 AND 1925", 1920),
        ("FROM 1920 TO 1925", 1920),
        ("TO 1920", 1920),
        ("ABT 1920", 1920),
        # Old Style: the Gregorian day's year (30 Dec 1900 O.S. is 12 Jan 1901).
        ("@#DJULIAN@ 30 DEC 1900", 1901),
        ("@#DJULIAN@ 1900", 1900),
    ],
)
def test_bounded_and_ranged_dates_fall_in_a_year_for_lists(text, year):
    # Lists of events go by the year a date falls in.
    place = dates.chronology(dates.parse(text))
    assert place is not None and place[0] == year
    if dates.parse(text).qualifier != "exact":
        # Listed after the exact days, months and years of that year.
        exact = dates.chronology(dates.parse(f"31 DEC {year}"))
        assert exact is not None and exact[:2] < place[:2]
