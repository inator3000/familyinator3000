"""Genealogical dates: partial, approximate, bounded or ranged, Gregorian or Julian.

The value follows the GEDCOM 5.5.1 / 7.0 date grammar: a qualifier, a start
and an optional end partial date (``{year, month?, day?}``), a calendar and a
free-text phrase (a phrase alone is a date too). From it come the forms people
read (``display``), the GEDCOM ``DATE`` value, proleptic-Gregorian
``earliest`` / ``latest`` bounds and a ``sort_key``.

``parse`` reads GEDCOM strings and the display forms back; ``read`` also
reads what people type (``07.07.2012``, ``March 12, 1960``, ``бл. 1930``, ``7 липня 2012 р.``).
Formatting a parsed value gives the canonical form.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

Qualifier = Literal[
    "exact",
    "about",
    "calculated",
    "estimated",
    "before",
    "after",
    "between",
    "from_to",
    "from",
    "to",
]
Calendar = Literal["gregorian", "julian"]

QUALIFIERS: tuple[str, ...] = (
    "exact",
    "about",
    "calculated",
    "estimated",
    "before",
    "after",
    "between",
    "from_to",
    "from",
    "to",
)
CALENDARS: tuple[str, ...] = ("gregorian", "julian")
RANGED = ("between", "from_to")
APPROXIMATE = ("about", "calculated", "estimated")
# How far "about 1890" reaches either way.
APPROXIMATION_YEARS = 5
MIN_YEAR = 1
MAX_YEAR = 9999

MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
_MONTH_NAMES = (
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
)
_DISPLAY_PREFIX = {
    "about": "abt.",
    "calculated": "calc.",
    "estimated": "est.",
    "before": "bef.",
    "after": "aft.",
    "from": "from",
    "to": "to",
}
# The mark an approximate date shows before itself: «abt.», «calc.», «est.».
APPROXIMATE_PREFIX = {qualifier: _DISPLAY_PREFIX[qualifier] for qualifier in APPROXIMATE}
_GEDCOM_PREFIX = {
    "about": "ABT",
    "calculated": "CAL",
    "estimated": "EST",
    "before": "BEF",
    "after": "AFT",
    "from": "FROM",
    "to": "TO",
}
_JULIAN_ESCAPE = "@#DJULIAN@"
_GREGORIAN_ESCAPE = "@#DGREGORIAN@"
# Sorts "bef. 1920" ahead of "1920" and "aft. 1920" behind it.
_SORT_RANK = {"before": 0, "to": 1, "after": 3}


class DateError(ValueError):
    """A date that cannot be read or does not exist; ``field`` names the part."""

    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.field = field


@dataclass(frozen=True)
class PartialDate:
    year: int
    month: int | None = None
    day: int | None = None


@dataclass(frozen=True)
class GenealogicalDate:
    qualifier: str = "exact"
    start: PartialDate | None = None
    end: PartialDate | None = None
    calendar: str = "gregorian"
    phrase: str | None = None

    def __post_init__(self) -> None:
        validate(self)

    @property
    def phrase_only(self) -> bool:
        return self.start is None

    @property
    def is_exact(self) -> bool:
        return self.start is not None and self.qualifier == "exact"

    @property
    def display(self) -> str:
        return display(self)

    @property
    def gedcom(self) -> str:
        return gedcom(self)

    @property
    def earliest(self) -> date | None:
        return bounds(self)[0]

    @property
    def latest(self) -> date | None:
        return bounds(self)[1]

    @property
    def sort_key(self) -> int | None:
        return sort_key(self)


# -- calendars ---------------------------------------------------------------


def is_leap(year: int, calendar: str) -> bool:
    if calendar == "julian":
        return year % 4 == 0
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def days_in_month(year: int, month: int, calendar: str) -> int:
    if month == 2:
        return 29 if is_leap(year, calendar) else 28
    return 30 if month in (4, 6, 9, 11) else 31


def _day_number(year: int, month: int, day: int, calendar: str) -> int:
    """The Julian day number of a day of either calendar."""

    a = (14 - month) // 12
    y = year + 4800 - a
    m = month + 12 * a - 3
    number = day + (153 * m + 2) // 5 + 365 * y + y // 4
    if calendar == "julian":
        return number - 32083
    return number - y // 100 + y // 400 - 32045


# Julian day number of 0001-01-01 (proleptic Gregorian) minus date.toordinal() of it.
_ORDINAL_OFFSET = 1721425


def to_gregorian(year: int, month: int, day: int, calendar: str) -> date:
    """The proleptic-Gregorian day, clamped to what ``date`` holds."""

    ordinal = _day_number(year, month, day, calendar) - _ORDINAL_OFFSET
    return date.fromordinal(min(max(ordinal, date.min.toordinal()), date.max.toordinal()))


def _shift_years(day: date, years: int) -> date:
    year = min(max(day.year + years, MIN_YEAR), MAX_YEAR)
    if day.month == 2 and day.day == 29 and not is_leap(year, "gregorian"):
        return date(year, 2, 28)
    return day.replace(year=year)


def years_before(day: date, years: int) -> date:
    """The same day ``years`` earlier (29 February falls on the 28th)."""

    return _shift_years(day, -years)


# -- validation --------------------------------------------------------------


def _validate_partial(part: PartialDate, calendar: str, field: str) -> None:
    if not MIN_YEAR <= part.year <= MAX_YEAR:
        raise DateError(f"The year goes from {MIN_YEAR} to {MAX_YEAR}", f"{field}.year")
    if part.month is None:
        if part.day is not None:
            raise DateError("A day needs a month", f"{field}.day")
        return
    if not 1 <= part.month <= 12:
        raise DateError("The month goes from 1 to 12", f"{field}.month")
    if part.day is not None and not 1 <= part.day <= days_in_month(part.year, part.month, calendar):
        raise DateError(
            f"{MONTHS[part.month - 1].title()} {part.year} has no day {part.day}"
            + (" in the Julian calendar" if calendar == "julian" else ""),
            f"{field}.day",
        )


def validate(value: GenealogicalDate) -> None:
    if value.qualifier not in QUALIFIERS:
        raise DateError("Unknown qualifier", "qualifier")
    if value.calendar not in CALENDARS:
        raise DateError("Only Gregorian and Julian dates are supported", "calendar")
    if value.phrase is not None and not value.phrase.strip():
        raise DateError("A phrase cannot be blank", "phrase")
    if value.start is None:
        if value.phrase is None:
            raise DateError("A date needs a start or a phrase", "start")
        if value.end is not None:
            raise DateError("A phrase-only date has no end", "end")
        if value.qualifier != "exact":
            raise DateError("A phrase-only date has no qualifier", "qualifier")
        return
    _validate_partial(value.start, value.calendar, "start")
    # The bounds are days ``date`` can hold: nothing lies before the first
    # day or after the last.
    if value.qualifier == "before" and _low(value.start, value.calendar) <= date.min:
        raise DateError("Nothing comes before the first day of year 1", "start")
    if value.qualifier == "after" and _high(value.start, value.calendar) >= date.max:
        raise DateError("Nothing comes after the last day of year 9999", "start")
    if value.qualifier in RANGED:
        if value.end is None:
            raise DateError("A range needs an end", "end")
        _validate_partial(value.end, value.calendar, "end")
        if _low(value.end, value.calendar) < _low(value.start, value.calendar):
            raise DateError("The end comes before the start", "end")
    elif value.end is not None:
        raise DateError("Only 'between' and 'from_to' dates have an end", "end")


# -- bounds and sorting ------------------------------------------------------


def _low(part: PartialDate, calendar: str) -> date:
    return to_gregorian(part.year, part.month or 1, part.day or 1, calendar)


def _high(part: PartialDate, calendar: str) -> date:
    month = part.month or 12
    day = part.day or days_in_month(part.year, month, calendar)
    return to_gregorian(part.year, month, day, calendar)


def bounds(value: GenealogicalDate) -> tuple[date | None, date | None]:
    """The first and last day (proleptic Gregorian) the date can mean;
    ``None`` is open on that side."""

    start, calendar = value.start, value.calendar
    if start is None:
        return None, None
    low, high = _low(start, calendar), _high(start, calendar)
    match value.qualifier:
        case "exact":
            return low, high
        case "about" | "calculated" | "estimated":
            return _shift_years(low, -APPROXIMATION_YEARS), _shift_years(high, APPROXIMATION_YEARS)
        case "before":
            return None, low - timedelta(days=1)
        case "after":
            return high + timedelta(days=1), None
        case "from":
            return low, None
        case "to":
            return None, high
    assert value.end is not None
    return low, _high(value.end, calendar)


def stated_end(value: GenealogicalDate) -> date | None:
    """The last day the date itself states, without the margin ``bounds`` gives an
    approximate one: "abt. 1990" ends with 1990, "bet. 1960 and 1998" with 1998,
    "bef. 1950" on 1949-12-31. ``None`` when the end is open ("from 1990", "aft.
    1990") or the date has no start."""

    if value.start is None:
        return None
    if value.qualifier in APPROXIMATE:
        return _high(value.start, value.calendar)
    return bounds(value)[1]


def sort_key(value: GenealogicalDate) -> int | None:
    """Orders dates by the day they name; phrase-only dates have none."""

    if value.start is None:
        return None
    rank = _SORT_RANK.get(value.qualifier, 2)
    # "aft. 1920" comes after every day of 1920; anything else at its first day.
    day = _high if value.qualifier == "after" else _low
    return day(value.start, value.calendar).toordinal() * 10 + rank


def chronology(value: GenealogicalDate) -> tuple[int, int, int] | None:
    """Where a date stands in a list: ``(year, precision, day)``. Lists go by the
    year the date falls in; within a year an exact day comes first (0), then a
    month alone (1), then a year alone (2), then a date that is only approximate,
    bounded or ranged (3); then by the day it names. "bef. 1998" falls in 1997
    (the day before), "aft. 1920" in 1920 (its last day), "bet. 1920 and 1925" and
    "from 1920 to 1925" in 1920 (the first day).
    Phrase-only dates have none. ``sort_key`` stays the stored day order."""

    start, calendar = value.start, value.calendar
    if start is None:
        return None
    if value.qualifier == "before":
        day = _low(start, calendar) - timedelta(days=1)
    elif value.qualifier == "after":
        day = _high(start, calendar)
    else:
        day = _low(start, calendar)
    if value.qualifier != "exact":
        precision = 3
    elif start.day is not None:
        precision = 0
    else:
        precision = 1 if start.month is not None else 2
    # The year of the (proleptic Gregorian) day, as for ``bounds``: "30 Dec 1900"
    # O.S. is 12 Jan 1901.
    return day.year, precision, day.toordinal()


def intersects(first: GenealogicalDate, second: GenealogicalDate) -> bool:
    """Whether the two dates can name the same day (open bounds always reach)."""

    first_low, first_high = bounds(first)
    second_low, second_high = bounds(second)
    if first_low is not None and second_high is not None and first_low > second_high:
        return False
    return not (second_low is not None and first_high is not None and second_low > first_high)


# -- formatting --------------------------------------------------------------


def _display_part(part: PartialDate) -> str:
    pieces = []
    if part.day is not None:
        pieces.append(str(part.day))
    if part.month is not None:
        pieces.append(MONTHS[part.month - 1].title())
    pieces.append(str(part.year))
    return " ".join(pieces)


def _gedcom_part(part: PartialDate, calendar: str) -> str:
    pieces = [_JULIAN_ESCAPE] if calendar == "julian" else []
    if part.day is not None:
        pieces.append(str(part.day))
    if part.month is not None:
        pieces.append(MONTHS[part.month - 1])
    pieces.append(str(part.year))
    return " ".join(pieces)


def display(value: GenealogicalDate) -> str:
    """``14 May 1921``, ``abt. 1890``, ``bet. 1880 and 1885``, ``1941–1945``,
    ``21 Feb 1894 O.S.``; a phrase-only date reads as its phrase."""

    if value.start is None:
        assert value.phrase is not None
        return value.phrase
    start = _display_part(value.start)
    if value.qualifier == "exact":
        text = start
    elif value.qualifier == "between":
        assert value.end is not None
        text = f"bet. {start} and {_display_part(value.end)}"
    elif value.qualifier == "from_to":
        assert value.end is not None
        text = f"{start}–{_display_part(value.end)}"
    else:
        text = f"{_DISPLAY_PREFIX[value.qualifier]} {start}"
    return f"{text} O.S." if value.calendar == "julian" else text


def short(value: GenealogicalDate) -> str:
    """The year form lifespans use: ``1921``, ``abt. 1890``, ``bef. 1920``."""

    if value.start is None:
        return "?"
    year = str(value.start.year)
    if value.qualifier in ("exact", "from"):
        return year
    if value.qualifier in RANGED:
        assert value.end is not None
        if value.end.year == value.start.year:
            return year
        return f"{year}/{value.end.year}"
    return f"{_DISPLAY_PREFIX[value.qualifier]} {year}"


def _escape_phrase(phrase: str) -> str:
    return phrase.replace("(", "[").replace(")", "]")


def gedcom(value: GenealogicalDate) -> str:
    """The GEDCOM ``DATE`` value: ``14 MAY 1921``, ``ABT 1890``, ``BET 1880 AND
    1885``, ``FROM 1941 TO 1945``, ``@#DJULIAN@ 21 FEB 1894``. A phrase alone
    is ``(phrase)``; an exact date with a phrase ``INT 14 MAY 1921 (phrase)``.
    Other dates keep their phrase outside the value (GEDCOM 7 ``PHRASE``)."""

    if value.start is None:
        assert value.phrase is not None
        return f"({_escape_phrase(value.phrase)})"
    start = _gedcom_part(value.start, value.calendar)
    if value.qualifier == "exact":
        if value.phrase is not None:
            return f"INT {start} ({_escape_phrase(value.phrase)})"
        return start
    if value.qualifier in RANGED:
        assert value.end is not None
        end = _gedcom_part(value.end, value.calendar)
        if value.qualifier == "between":
            return f"BET {start} AND {end}"
        return f"FROM {start} TO {end}"
    return f"{_GEDCOM_PREFIX[value.qualifier]} {start}"


def _gedcom7_part(part: PartialDate, calendar: str) -> str:
    pieces = ["JULIAN"] if calendar == "julian" else []
    if part.day is not None:
        pieces.append(str(part.day))
    if part.month is not None:
        pieces.append(MONTHS[part.month - 1])
    pieces.append(str(part.year))
    return " ".join(pieces)


def gedcom7(value: GenealogicalDate) -> tuple[str, str | None]:
    """The GEDCOM 7 ``DATE`` value and its ``PHRASE``: ``JULIAN 21 FEB 1894``,
    ``BET 1880 AND 1885``; a date known only as words is an empty value with
    the words as the phrase (7.0 has no ``INT`` and no ``(…)``)."""

    if value.start is None:
        return "", value.phrase
    start = _gedcom7_part(value.start, value.calendar)
    if value.qualifier == "exact":
        text = start
    elif value.qualifier in RANGED:
        assert value.end is not None
        end = _gedcom7_part(value.end, value.calendar)
        text = (
            f"BET {start} AND {end}" if value.qualifier == "between" else f"FROM {start} TO {end}"
        )
    else:
        text = f"{_GEDCOM_PREFIX[value.qualifier]} {start}"
    return text, value.phrase


# -- parsing -----------------------------------------------------------------

_KEYWORDS = {
    "ABT": "about",
    "ABT.": "about",
    "ABOUT": "about",
    "CAL": "calculated",
    "CALC": "calculated",
    "CALC.": "calculated",
    "EST": "estimated",
    "EST.": "estimated",
    "BEF": "before",
    "BEF.": "before",
    "BEFORE": "before",
    "AFT": "after",
    "AFT.": "after",
    "AFTER": "after",
}
_DASHES = re.compile(r"\s*[–—]\s*")
_YEAR_RANGE = re.compile(r"^(.*\d)\s*-\s*(\d.*)$")


def _parse_month(token: str) -> int | None:
    lowered = token.lower().rstrip(".")
    for index, name in enumerate(_MONTH_NAMES):
        if lowered == name or (len(lowered) >= 3 and name.startswith(lowered)):
            return index + 1
    return None


def _parse_part(tokens: list[str], calendar: str | None) -> tuple[PartialDate, str | None]:
    """``[escape] [day] [month] year`` → the part and the calendar it names."""

    tokens = list(tokens)
    if tokens and tokens[0].upper() in (_JULIAN_ESCAPE, "JULIAN"):
        calendar, tokens = "julian", tokens[1:]
    elif tokens and tokens[0].upper() in (_GREGORIAN_ESCAPE, "GREGORIAN"):
        calendar, tokens = "gregorian", tokens[1:]
    elif tokens and tokens[0].startswith("@#"):
        raise DateError("Only Gregorian and Julian dates are supported", "calendar")
    if not 1 <= len(tokens) <= 3 or not tokens[-1].isdigit():
        raise DateError("Not a date: write it as 7 Jul 2012, 07.07.2012, Jul 2012 or 2012")
    year = int(tokens[-1])
    month = day = None
    if len(tokens) >= 2:
        month = _parse_month(tokens[-2])
        if month is None:
            raise DateError(f"Unknown month {tokens[-2]!r}", "start.month")
    if len(tokens) == 3:
        if not tokens[0].isdigit():
            raise DateError(f"Not a day: {tokens[0]!r}", "start.day")
        day = int(tokens[0])
    return PartialDate(year, month, day), calendar


def _split_on(tokens: list[str], word: str) -> tuple[list[str], list[str]] | None:
    upper = [token.upper() for token in tokens]
    if word not in upper:
        return None
    index = upper.index(word)
    return tokens[:index], tokens[index + 1 :]


def _calendar_of(*calendars: str | None) -> str:
    named = {calendar for calendar in calendars if calendar is not None}
    if len(named) > 1:
        raise DateError("Both ends of a range use the same calendar", "calendar")
    return named.pop() if named else "gregorian"


def parse(text: str) -> GenealogicalDate:
    """A GEDCOM date value or a display form (``abt. 1890``, ``1941–1945``,
    ``21 Feb 1894 O.S.``) as a value. Raises ``DateError``."""

    source = " ".join(text.split())
    if not source:
        raise DateError("A date cannot be blank")
    if source.startswith("(") and source.endswith(")"):
        return GenealogicalDate(phrase=source[1:-1].strip() or None)
    phrase = None
    if source.upper().startswith("INT "):
        # The phrase runs from the first parenthesis after the date to the last character.
        opening = source.find("(", 5)
        if opening < 0 or not source.endswith(")"):
            raise DateError("An interpreted date reads INT <date> (<phrase>)")
        source, phrase = source[4:opening].rstrip(), source[opening + 1 : -1].strip() or None
    old_style = False
    for suffix in (" O.S.", " OS", " O.S"):
        if source.upper().endswith(suffix):
            source, old_style = source[: -len(suffix)].rstrip(), True
            break
    source = _DASHES.sub(" – ", source)
    range_match = _YEAR_RANGE.match(source)
    if range_match and "–" not in source and not source.upper().startswith(("BET", "FROM")):
        source = f"{range_match.group(1)} – {range_match.group(2)}"
    tokens = source.split(" ")
    head = tokens[0].upper()
    calendar = "julian" if old_style else None

    if head in ("BET", "BET.", "BETWEEN"):
        split = _split_on(tokens[1:], "AND")
        if split is None:
            raise DateError("A 'between' date reads BET <date> AND <date>")
        start, start_calendar = _parse_part(split[0], calendar)
        end, end_calendar = _parse_part(split[1], start_calendar or calendar)
        return GenealogicalDate(
            "between", start, end, _calendar_of(start_calendar, end_calendar, calendar), phrase
        )
    if head == "FROM":
        split = _split_on(tokens[1:], "TO")
        if split is None:
            start, start_calendar = _parse_part(tokens[1:], calendar)
            return GenealogicalDate(
                "from", start, None, _calendar_of(start_calendar, calendar), phrase
            )
        start, start_calendar = _parse_part(split[0], calendar)
        end, end_calendar = _parse_part(split[1], start_calendar or calendar)
        return GenealogicalDate(
            "from_to", start, end, _calendar_of(start_calendar, end_calendar, calendar), phrase
        )
    if head == "TO":
        start, start_calendar = _parse_part(tokens[1:], calendar)
        return GenealogicalDate("to", start, None, _calendar_of(start_calendar, calendar), phrase)
    if "–" in tokens:
        index = tokens.index("–")
        start, start_calendar = _parse_part(tokens[:index], calendar)
        end, end_calendar = _parse_part(tokens[index + 1 :], start_calendar or calendar)
        return GenealogicalDate(
            "from_to", start, end, _calendar_of(start_calendar, end_calendar, calendar), phrase
        )
    if head in _KEYWORDS:
        start, start_calendar = _parse_part(tokens[1:], calendar)
        return GenealogicalDate(
            _KEYWORDS[head], start, None, _calendar_of(start_calendar, calendar), phrase
        )
    start, start_calendar = _parse_part(tokens, calendar)
    return GenealogicalDate("exact", start, None, _calendar_of(start_calendar, calendar), phrase)


# -- typed input -------------------------------------------------------------

# Month names as Ukrainian and Russian metric books and people write them:
# nominative, genitive and the usual abbreviations (any case, dot or not).
_CYRILLIC_MONTHS = {
    word: month
    for month, words in enumerate(
        (
            "січень січня січ янв январь января",
            "лютий лютого лют февраль февраля февр фев",
            "березень березня берез бер март марта мар",
            "квітень квітня квіт апрель апреля апр",
            "травень травня трав май мая",
            "червень червня черв июнь июня июн",
            "липень липня лип июль июля июл",
            "серпень серпня серп август августа авг",
            "вересень вересня верес вер сентябрь сентября сент сен",
            "жовтень жовтня жовт жов октябрь октября окт",
            "листопад листопада листоп лист лис ноябрь ноября нояб ноя",
            "грудень грудня груд декабрь декабря дек",
        ),
        start=1,
    )
    for word in words.split()
}
_CYRILLIC_WORD = re.compile(r"(?<!\w)([^\W\d_]+)\.?(?!\w)")
# "7 липня 2012 р.", "1941–1945 рр.", "7 июля 2012 года": the year word after a year.
_YEAR_WORD = re.compile(r"(?<=\d)\s*(?:р|рр|року|рік|г|гг|года|год)\.?(?!\w)", re.IGNORECASE)
_YEARS_WORD = re.compile(r"(?<=\d)\s*(?:рр|гг)\.?(?!\w)", re.IGNORECASE)
# 2012-07-07, 2012-07; "1941-1945" and "1941-45" stay year ranges, and a
# "1910-12" that can also be the years 1910–1912 is asked about.
_ISO = re.compile(r"(?<![\w./-])(\d{4})-(?:(\d{2})-(\d{2})|(0[1-9]|1[0-2]))(?![\w./-])")
# 07.07.2012, 7.7.2012, 07.2012: with dots the day always comes first.
_DOTTED = re.compile(r"(?<![\w./])(?:(\d{1,2})\.)?(\d{1,2})\.(\d+)(?![\w/]|\.\d)")
# 03/04/1960 and 03-04-1960: which one is the month is a matter of country.
_SWAPPED = re.compile(r"(?<![\w./-])(?:(\d{1,2})([/-])(\d{1,2})\2(\d+)|\d{1,2}/\d{1,4})(?![\w/-])")
# "March 12, 1960", "Mar. 12th 1960": the month first (its word is one of MONTHS by then).
_MONTH_FIRST = re.compile(
    r"(?<!\w)([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?\s*(?:,\s*|\s)(\d{1,4})(?!\w)",
    re.IGNORECASE,
)
_ORDINAL = re.compile(r"(?<!\w)(\d{1,2})(?:st|nd|rd|th)(?:\s+of)?(?=\s)", re.IGNORECASE)
_COMMA = re.compile(r",\s*(?=\d{3,4}(?!\w))")
_NO_YEAR = re.compile(r"([^\W\d_]+)\.?\s+(\d{1,2})|(\d{1,2})\s+([^\W\d_]+)\.?")
# The dates of a text whose qualifiers are GEDCOM's by then.
_PARTS = re.compile(r"^(?:ABT|BEF|AFT|BET|FROM|TO)\s+|\s+(?:AND|TO)\s+|\s*[–—]\s*|\s+O\.?S\.?$")
# The words before a date, English, Ukrainian and Russian, and the GEDCOM one they are.
_QUALIFIER_WORDS = {
    "ABT": r"abt\.?|about|around|approx\.?|approximately|circa|ca\.?|c\.?|~"
    r"|близько|біля|бл\.?|приблизно|прибл\.?|около|ок\.?|примерно",
    "BEF": r"bef\.?|before|до|перед",
    "AFT": r"aft\.?|after|після|после",
    "BET": r"bet\.?|between|між|между",
    "FROM": r"from|since|від|з|із|от",
    "TO": r"to|until|till",
}
_QUALIFIER = re.compile(
    "(?:"
    + "|".join(f"(?P<{word}>{forms})" for word, forms in _QUALIFIER_WORDS.items())
    + r")(?:\s+|(?=\d))",
    re.IGNORECASE,
)
_QUALIFIER_NAMES = {
    "ABT": "about",
    "BEF": "before",
    "AFT": "after",
    "BET": "between",
    "FROM": "from",
    "TO": "to",
}
# What stands between the two dates of a range, after "between" and after "from".
_RANGE_WORDS = {
    "BET": (" AND ", re.compile(r"\s+(?:and|і|й|та|и)\s+", re.IGNORECASE)),
    "FROM": (" TO ", re.compile(r"\s+(?:to|until|till|до|по)\s+", re.IGNORECASE)),
}
# "c. 1930–1935": one word cannot say it of both ends.
_QUALIFIED_RANGE = re.compile(r"(?:ABT|BEF|AFT|TO)\s.*(?:\d\s*-\s*\d|[–—])")
_PLAIN_ENDS = "Write each end of a range as a plain date: 1930, Mar 1930 or 12 Mar 1930"
_CYRILLIC_ES = re.compile(r"[сС]\.?\s*(?=\d)")
_JULIAN_FIRST = re.compile(re.escape(_JULIAN_ESCAPE) + r"\s+", re.IGNORECASE)


def _named(day: int | None, month: int, year: int) -> str:
    if not 1 <= month <= 12:
        raise DateError("The month goes from 1 to 12", "text")
    words = (str(day),) if day is not None else ()
    return " ".join((*words, MONTHS[month - 1], str(year)))


def _iso(match: re.Match[str], years: bool) -> str:
    year, month, day = match.group(1), match.group(2) or match.group(4), match.group(3)
    if day is None:
        if years:  # "1941-05 рр.": years, not a month
            return match.group(0)
        if int(month) > int(year[-2:]):
            end = int(year) // 100 * 100 + int(month)
            raise DateError(
                f"{match.group(0)} can mean {MONTHS[int(month) - 1].title()} {year} or the "
                f"years {year}–{end}: write {month}.{year} or {year}–{end}",
                "text",
            )
    return _named(int(day) if day else None, int(month), int(year))


def _dotted(match: re.Match[str]) -> str:
    day, month, year = match.group(1), int(match.group(2)), match.group(3)
    if len(year) < 3:
        # "07.07.12" and "13.07" (a day and a month) keep both numbers; "7.45" is a month.
        kept = (day or match.group(2), match.group(2) if day else year)
        if day is None and not 1 <= int(year) <= 12:
            kept = (match.group(2),)
        example = ".".join(kept) + ".2012"
        raise DateError(f"Write the year in full, as in {example}", "text")
    if month > 12 and day is not None and 1 <= int(day) <= 12:
        raise DateError(
            f"There is no month {month}: with dots the day comes first ({month}.{day}.{year})",
            "text",
        )
    return _named(int(day) if day is not None else None, month, int(year))


def _month_word(match: re.Match[str]) -> str:
    month = _CYRILLIC_MONTHS.get(match.group(1).lower())
    return MONTHS[month - 1] if month else match.group(0)


def _swapped(match: re.Match[str]) -> DateError:
    """Never guessed: the sentence names what the text can mean and how to write it."""

    typed, first, second, year = match.group(0), match.group(1), match.group(3), match.group(4)
    readings = []
    if first and len(year) >= 3:
        for day, month in ((int(first), int(second)), (int(second), int(first))):
            try:
                _validate_partial(PartialDate(int(year), month, day), "gregorian", "start")
            except DateError:
                continue
            readings.append((day, MONTHS[month - 1].title()))
    readings = list(dict.fromkeys(readings))
    if not readings:
        return DateError(
            f"{typed} is not clear: write the month as a word and the year in full, 7 Jul 2012",
            "text",
        )
    day, month = readings[0]
    if len(readings) == 1:
        return DateError(
            f"Write {typed} with the month as a word: {day} {month} {int(year)}", "text"
        )
    other_day, other_month = readings[1]
    return DateError(
        f"{typed} can mean {day} {month} or {other_day} {other_month} {int(year)}: "
        f"write the month as a word, {day} {month} {int(year)}",
        "text",
    )


def _qualified(text: str) -> str:
    """The words before the date as GEDCOM's: ``c. 1930`` → ``ABT 1930``, ``між 1930 і
    1935`` → ``BET 1930 AND 1935``. A calendar escape before them (the form's Julian
    switch) goes after the date as O.S., and a word that says again what the form's own
    qualifier says counts once."""

    found: list[str] = []
    julian = False
    while True:
        escape = _JULIAN_FIRST.match(text)
        if escape is not None and _QUALIFIER.match(text, escape.end()):
            julian, text = True, text[escape.end() :]
        match = _QUALIFIER.match(text)
        if match is None:
            break
        found.append(match.lastgroup or "")
        text = text[match.end() :]
        if found[-1] in _RANGE_WORDS:
            break
    if _CYRILLIC_ES.match(text):
        year = _CYRILLIC_ES.sub("", text, count=1)
        raise DateError(f"Write abt. {year} or from {year}: this с can mean either", "text")
    if not found:
        return text
    if len(set(found)) > 1:
        names = " or ".join(_QUALIFIER_NAMES[word] for word in dict.fromkeys(found))
        raise DateError(f"Choose one: {names}", "text")
    word = found[0]
    if word in _RANGE_WORDS:
        joiner, between = _RANGE_WORDS[word]
        parts = between.split(text, maxsplit=1)
        if any(_QUALIFIER.match(part) for part in parts):
            raise DateError(_PLAIN_ENDS, "text")
        text = joiner.join(parts)
    if julian and not re.search(r"\sO\.?S\.?$", text, re.IGNORECASE):
        text = f"{text} O.S."
    return f"{word} {text}"


def _month_first(match: re.Match[str]) -> str:
    month = _parse_month(match.group(1))
    if month is None:
        return match.group(0)
    if len(match.group(3)) < 3:
        example = f"{match.group(2)} {MONTHS[month - 1].title()} 1960"
        raise DateError(f"Write the year in full, as in {example}", "text")
    return f"{match.group(2)} {MONTHS[month - 1]} {match.group(3)}"


def _refuse_a_missing_year(typed: str, text: str) -> None:
    """A day beside a month and nothing else: "Mar 12" would read as March of year 12.
    ``typed`` is ``text`` before its month names became MONTHS, for the message."""

    for shown, part in zip(_PARTS.split(typed), _PARTS.split(text), strict=False):
        match = _NO_YEAR.fullmatch(part)
        month = _parse_month(match.group(1) or match.group(4)) if match else None
        if match is None or month is None:
            continue
        day = int(match.group(2) or match.group(3))
        if 1 <= day <= 31:
            raise DateError(
                f"{shown} has no year: write {day} {MONTHS[month - 1].title()} 1960", "text"
            )


def read(text: str) -> GenealogicalDate:
    """A date as people type it: everything ``parse`` reads, and also

    - ``07.07.2012`` / ``07.2012`` (with dots the day comes first), ISO ``2012-07-07`` /
      ``2012-07`` (a ``1910-12`` that can also be the years 1910–1912 is asked about);
    - the month first (``March 12, 1960``, ``Mar 12 1960``);
    - Ukrainian or Russian month names with a year word (``7 липня 2012 р.``);
    - the qualifier in words: ``c. 1930``, ``circa 1930``, ``бл. 1930``, ``близько 1930``,
      ``до 1930``, ``після 1930``, ``між 1930 і 1935``.

    A date that can mean two days (``03/04/1960``) is refused with both named. GEDCOM
    files keep to ``parse``. Raises ``DateError``."""

    # A phrase in parentheses keeps its words as typed.
    cut = text.find("(")
    head, tail = (text, "") if cut < 0 else (text[:cut], text[cut:])
    swapped = _SWAPPED.search(head)
    if swapped is not None:
        raise _swapped(swapped)
    years = _YEARS_WORD.search(head) is not None
    head = " ".join(_YEAR_WORD.sub("", head).split())
    interpreted = head[:4].upper() == "INT "
    head = _qualified(head[4:] if interpreted else head)
    head = _ISO.sub(lambda match: _iso(match, years), head)
    head = _DOTTED.sub(_dotted, head)
    if _QUALIFIED_RANGE.match(head):
        raise DateError(_PLAIN_ENDS, "text")
    typed, head = head, _CYRILLIC_WORD.sub(_month_word, head)
    _refuse_a_missing_year(typed, head)
    head = _MONTH_FIRST.sub(_month_first, head)
    head = _COMMA.sub(" ", _ORDINAL.sub(r"\1", head))
    return parse(f"{'INT ' if interpreted else ''}{head}{' ' if tail else ''}{tail}")


__all__ = [
    "APPROXIMATE",
    "APPROXIMATE_PREFIX",
    "CALENDARS",
    "QUALIFIERS",
    "DateError",
    "GenealogicalDate",
    "PartialDate",
    "bounds",
    "chronology",
    "display",
    "gedcom",
    "intersects",
    "parse",
    "read",
    "short",
    "sort_key",
    "to_gregorian",
]
