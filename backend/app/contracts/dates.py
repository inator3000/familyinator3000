"""Genealogical dates on the wire: the parts in, the parts plus their derived
forms out. ``text`` reads a GEDCOM value or a display form instead."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Annotated, Self

from inator_backend_kit import (
    StrictRequestModel,
    StrictResponseModel,
    bounded_string,
    normalize_optional_string,
)
from pydantic import BeforeValidator, Field, model_validator

from app.domain import dates
from app.domain.dates import GenealogicalDate, PartialDate


class DateQualifier(StrEnum):
    EXACT = "exact"
    ABOUT = "about"
    CALCULATED = "calculated"
    ESTIMATED = "estimated"
    BEFORE = "before"
    AFTER = "after"
    BETWEEN = "between"
    FROM_TO = "from_to"
    FROM = "from"
    TO = "to"


class DateCalendar(StrEnum):
    GREGORIAN = "gregorian"
    JULIAN = "julian"


def _blank_to_none(value: object) -> object:
    return normalize_optional_string(value) if isinstance(value, str) else value


Phrase = Annotated[
    Annotated[str, bounded_string(max_length=500)] | None, BeforeValidator(_blank_to_none)
]
DateText = Annotated[
    Annotated[str, bounded_string(min_length=1, max_length=200, strip_whitespace=True)] | None,
    BeforeValidator(_blank_to_none),
]


class PartialDateIn(StrictRequestModel):
    year: int = Field(ge=dates.MIN_YEAR, le=dates.MAX_YEAR)
    month: int | None = Field(default=None, ge=1, le=12)
    day: int | None = Field(default=None, ge=1, le=31)


class DateIn(StrictRequestModel):
    """A date as its parts, or as ``text`` (``14 MAY 1921``, ``abt. 1890``,
    ``BET 1880 AND 1885``, ``1941–1945``, ``@#DJULIAN@ 21 FEB 1894``,
    ``21 Feb 1894 O.S.``, ``(phrase)``) or as people type it (``07.07.2012``,
    ``2012-07-07``, ``March 12, 1960``, ``c. 1930``, ``близько 1930``, ``7 липня 2012 р.``). A phrase alone is a date too."""

    text: DateText = Field(
        default=None,
        description="GEDCOM, display or typed form (07.07.2012, 2012-07-07, March 12, 1960, "
        "c. 1930, бл. 1930, до 1930, після 1930, 7 липня 2012 р.); replaces the parts. A date "
        "that can mean two days (03/04/1960) is refused",
    )
    qualifier: DateQualifier = DateQualifier.EXACT
    start: PartialDateIn | None = None
    end: PartialDateIn | None = None
    calendar: DateCalendar = DateCalendar.GREGORIAN
    phrase: Phrase = None

    @model_validator(mode="after")
    def _a_real_date(self) -> Self:
        self.value()
        return self

    def value(self) -> GenealogicalDate:
        try:
            if self.text is not None:
                if self.start is not None or self.end is not None:
                    raise dates.DateError("Send the text or the parts, not both", "text")
                parsed = dates.read(self.text)
                if self.phrase is not None and parsed.phrase is None:
                    return GenealogicalDate(
                        parsed.qualifier, parsed.start, parsed.end, parsed.calendar, self.phrase
                    )
                return parsed
            return GenealogicalDate(
                self.qualifier.value,
                PartialDate(self.start.year, self.start.month, self.start.day)
                if self.start
                else None,
                PartialDate(self.end.year, self.end.month, self.end.day) if self.end else None,
                self.calendar.value,
                self.phrase,
            )
        except dates.DateError as error:
            where = f"{error.field}: " if error.field else ""
            raise ValueError(f"{where}{error}") from None


class PartialDateOut(StrictResponseModel):
    year: int
    month: int | None
    day: int | None


class DateOut(StrictResponseModel):
    qualifier: DateQualifier
    calendar: DateCalendar
    start: PartialDateOut | None
    end: PartialDateOut | None
    phrase: str | None
    display: str = Field(description="14 May 1921, abt. 1890, bet. 1880 and 1885, 1941–1945")
    gedcom: str = Field(description="The GEDCOM DATE value")
    earliest: date | None = Field(description="First day it can mean, proleptic Gregorian")
    latest: date | None = Field(description="Last day it can mean, proleptic Gregorian")
    sort_key: int | None
