"""What a person's records say about them: lifespan, living, conflicts, age.

Pure functions over plain facts; the application layer gathers the facts
(the person's own events and the birth dates of their relatives).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date

from app.domain import dates
from app.domain.dates import GenealogicalDate

INDIVIDUAL_EVENT_TYPES = (
    "birth",
    "baptism",
    "death",
    "burial",
    "cremation",
    "residence",
    "move",
    "occupation",
    "education",
    "military_service",
    "emigration",
    "immigration",
    "census",
    "custom",
)
FAMILY_EVENT_TYPES = ("marriage", "divorce", "engagement", "annulment", "separation", "custom")
EVENT_TYPES = tuple(dict.fromkeys(INDIVIDUAL_EVENT_TYPES + FAMILY_EVENT_TYPES))
# Types that happen once in a life: two of them are competing claims, and
# claims that cannot both be true are a conflict. A second residence is not.
SINGLE_EVENT_TYPES = ("birth", "baptism", "death", "burial", "cremation")
DEATH_TYPES = ("death", "burial", "cremation")
ENDING_TYPES = ("divorce", "annulment", "separation")
# Nobody alive was born longer ago than this; a parent is not alive once a
# child was born this long ago.
LIVING_MAX_YEARS = 110
PARENT_MAX_YEARS = 95


@dataclass(frozen=True)
class EventFact:
    """One event the person is a principal of."""

    type: str
    date: GenealogicalDate | None
    preferred: bool
    description: str | None = None
    order: int = 0
    # What the caller knows the event by (its id); not part of the fact.
    ref: object = field(default=None, compare=False)


@dataclass(frozen=True)
class RelativeBirths:
    """Preferred birth dates of the people whose ages bound this person's."""

    children: Sequence[GenealogicalDate | None] = ()
    partners: Sequence[GenealogicalDate | None] = ()
    siblings: Sequence[GenealogicalDate | None] = ()


@dataclass(frozen=True)
class Vitals:
    birth: EventFact | None
    death: EventFact | None
    living: bool
    lifespan: str
    approx: bool
    conflicts: list[str] = field(default_factory=list)
    occupation: str | None = None
    age: int | None = None
    age_at_death: int | None = None


def preferred(events: Iterable[EventFact], event_type: str) -> EventFact | None:
    candidates = [event for event in events if event.type == event_type]
    for event in candidates:
        if event.preferred:
            return event
    return candidates[0] if candidates else None


def years_before(today: date, years: int) -> date:
    try:
        return today.replace(year=today.year - years)
    except ValueError:  # 29 February
        return today.replace(year=today.year - years, day=28)


def _born_before(birth: GenealogicalDate | None, cutoff: date) -> bool:
    return birth is not None and birth.latest is not None and birth.latest < cutoff


def is_living(
    events: Sequence[EventFact],
    living_override: bool | None,
    relatives: RelativeBirths,
    today: date,
) -> bool:
    """The override when set. Otherwise dead with any death, burial or
    cremation, or a birth more than 110 years ago; without a birth date, dead
    when a child was born more than 95 years ago or a partner or sibling more
    than 110. Anyone else counts as living (private)."""

    if living_override is not None:
        return living_override
    if any(event.type in DEATH_TYPES for event in events):
        return False
    birth = preferred(events, "birth")
    oldest_living = years_before(today, LIVING_MAX_YEARS)
    if birth is not None and birth.date is not None and birth.date.latest is not None:
        return not birth.date.latest < oldest_living
    oldest_parent = years_before(today, PARENT_MAX_YEARS)
    if any(_born_before(child, oldest_parent) for child in relatives.children):
        return False
    return not any(
        _born_before(other, oldest_living) for other in (*relatives.partners, *relatives.siblings)
    )


def conflicts(events: Sequence[EventFact]) -> list[str]:
    """Once-in-a-life event types with two claims that cannot both be true
    (14 May 1921 against 1923; abt. 1890 against 1891 is no conflict)."""

    found = []
    for event_type in SINGLE_EVENT_TYPES:
        dated = [event.date for event in events if event.type == event_type and event.date]
        if any(
            not dates.intersects(first, second)
            for index, first in enumerate(dated)
            for second in dated[index + 1 :]
        ):
            found.append(event_type)
    return found


def _whole_years(start: date, end: date) -> int:
    return end.year - start.year - ((end.month, end.day) < (start.month, start.day))


def age_between(start: GenealogicalDate | None, end: date | GenealogicalDate | None) -> int | None:
    """Whole years from ``start`` to ``end`` when every day both can mean gives
    the same number."""

    if start is None or start.earliest is None or start.latest is None or end is None:
        return None
    if isinstance(end, date):
        end_low = end_high = end
    else:
        if end.earliest is None or end.latest is None:
            return None
        end_low, end_high = end.earliest, end.latest
    youngest = _whole_years(start.latest, end_low)
    oldest = _whole_years(start.earliest, end_high)
    return youngest if youngest == oldest and youngest >= 0 else None


def lifespan(
    birth: GenealogicalDate | None, death: GenealogicalDate | None, *, living: bool
) -> str:
    """``1921–1998``, ``abt. 1890–1933``, ``abt. 1860–bef. 1920``, ``b. 1952``
    for the living, ``abt. 1865–?`` for the dead without a death date."""

    born = dates.short(birth) if birth is not None and birth.start is not None else None
    died = dates.short(death) if death is not None and death.start is not None else None
    if living and died is None:
        return f"b. {born}" if born else "no dates"
    if born is None and died is None:
        return "no dates"
    return f"{born or '?'}–{died or '?'}"


def vitals(
    events: Sequence[EventFact],
    living_override: bool | None,
    relatives: RelativeBirths,
    today: date,
) -> Vitals:
    birth = preferred(events, "birth")
    death = preferred(events, "death")
    living = is_living(events, living_override, relatives, today)
    birth_date = birth.date if birth else None
    death_date = death.date if death else None
    if death_date is None:
        burial = preferred(events, "burial") or preferred(events, "cremation")
        end_date = burial.date if burial else None
    else:
        end_date = death_date
    occupations = sorted(
        (event for event in events if event.type == "occupation" and event.description),
        key=lambda event: (
            event.date.sort_key if event.date and event.date.sort_key is not None else -1,
            event.order,
        ),
    )
    return Vitals(
        birth=birth,
        death=death,
        living=living,
        lifespan=lifespan(birth_date, death_date, living=living),
        approx=any(value is not None and not value.is_exact for value in (birth_date, death_date)),
        conflicts=conflicts(events),
        occupation=occupations[-1].description if occupations else None,
        age=age_between(birth_date, today) if living else None,
        age_at_death=None if living else age_between(birth_date, end_date),
    )


__all__ = [
    "DEATH_TYPES",
    "ENDING_TYPES",
    "EVENT_TYPES",
    "FAMILY_EVENT_TYPES",
    "INDIVIDUAL_EVENT_TYPES",
    "SINGLE_EVENT_TYPES",
    "EventFact",
    "RelativeBirths",
    "Vitals",
    "age_between",
    "conflicts",
    "is_living",
    "lifespan",
    "preferred",
    "vitals",
]
