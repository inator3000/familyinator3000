"""The family timeline: events in date order and the lifespans of the people
in scope."""

from __future__ import annotations

from enum import StrEnum
from uuid import UUID

from inator_backend_kit import StrictResponseModel
from pydantic import Field

from app.contracts.events import EventOut
from app.contracts.people import PersonSummaryOut


class TimelineScope(StrEnum):
    SELF = "self"
    ANCESTORS = "ancestors"
    DESCENDANTS = "descendants"
    EVERYONE = "everyone"


class TimelineOrder(StrEnum):
    OLDEST = "oldest"
    NEWEST = "newest"


ORDER_RULE = (
    "oldest: by year, earliest first; newest: by year, latest first. Within a year exact days "
    "come first either way, then a month alone, a year alone and approximate dates; undated "
    "events are last either way"
)


SCOPE_RULE = (
    "self: the person; ancestors: the person and their ancestors; descendants: the person and "
    "their descendants; everyone: the whole archive. The person defaults to your home person "
    "(else the last edited)"
)


class TimelineEventOut(EventOut):
    list_year: int | None = Field(
        description="The year the list files the event under (bef. 1960 → 1959, aft. 1920 → "
        "1920, bet./from → the first year, O.S. dates by their Gregorian day); null undated"
    )


class TimelinePageOut(StrictResponseModel):
    focus_id: UUID | None = Field(description="The person the scope is taken from")
    items: list[TimelineEventOut] = Field(
        description="Events with a principal in scope, by date; undated ones last"
    )
    next_cursor: str | None
    has_more: bool
    total: int


class LifeEndOut(StrictResponseModel):
    year: int = Field(description="The year the date starts in")
    approx: bool = Field(description="Not an exact date (abt., bef., bet. …): drawn faded")
    conflict: bool = Field(description="Claims that cannot all be true: drawn hatched")


class LifespanOut(StrictResponseModel):
    person: PersonSummaryOut
    generation: int | None = Field(
        description="1 parents, 2 grandparents, … of the focus; -1 children; 0 the focus, "
        "partners and siblings; null not connected"
    )
    start: LifeEndOut | None = Field(description="The preferred birth")
    end: LifeEndOut | None = Field(
        description="The preferred death; null for the living (open past today) or unknown"
    )


class GenerationCountOut(StrictResponseModel):
    generation: int | None = Field(description="As a lifespan's `generation`")
    count: int


class TimelinePeopleOut(StrictResponseModel):
    focus: PersonSummaryOut | None
    people: list[LifespanOut] = Field(
        description="Oldest generation first, then by birth year and name"
    )
    next_cursor: str | None
    has_more: bool
    total: int = Field(description="The people in scope")
    generations: list[GenerationCountOut] = Field(
        description="The people in scope per generation, in the order of `people`"
    )
    first_birth: int | None = Field(description="The earliest birth year in scope")
    first_death_unborn: int | None = Field(
        description="The earliest death year in scope of someone whose birth is not known"
    )
