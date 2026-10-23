"""The order events are listed in.

Every list goes by the year an event falls in; within a year, exact days come
before a month alone, a year alone and approximate dates (``dates.chronology``),
then by day, then by the event's place in a life. Undated events come last.

One person's own events also keep a life's frame within each year: birth, then
baptism, open it; death, then burial or cremation, then probate or will close
it; everything else stands between them in the order above. Across years plain
chronology wins, even when the data look wrong (a baptism in 1996 stays ahead of
a birth in 1997). An undated birth still opens the list, and an undated death,
burial, cremation, probate or will closes it.

Lists that mix people (Timeline, a place's events, a source's citations) use the
plain order: one person's frame says nothing about another person's events.
"""

from __future__ import annotations

from app.domain import dates
from app.domain.dates import GenealogicalDate

# A life's frame. Probate and will have no type of their own: GEDCOM's PROB and
# WILL arrive as custom events under these names.
_RANK = {"birth": 0, "baptism": 1, "death": 3, "burial": 4, "cremation": 4}
_CUSTOM_RANK = {"probate": 5, "will": 5}
_BETWEEN = 2


def life_rank(event_type: str, custom_type: str | None = None) -> int:
    """Birth 0, baptism 1, anything else 2, death 3, burial or cremation 4,
    probate or will 5."""

    if event_type == "custom":
        return _CUSTOM_RANK.get((custom_type or "").strip().casefold(), _BETWEEN)
    return _RANK.get(event_type, _BETWEEN)


def chronological(
    value: GenealogicalDate | None, event_type: str, custom_type: str | None = None
) -> tuple[int, ...]:
    """The order of a list that mixes people: dated by year, precision and day,
    then by the place in a life; undated last."""

    rank = life_rank(event_type, custom_type)
    place = dates.chronology(value) if value is not None else None
    if place is None:
        return (1, 0, 0, 0, rank)
    return (0, *place, rank)


def in_life(
    value: GenealogicalDate | None,
    event_type: str,
    custom_type: str | None = None,
    *,
    own: bool = True,
) -> tuple[int, ...]:
    """The order of one person's events. ``own``: the person's own part in it
    (their birth, not a baptism they were godparent at); other parts stand
    between birth and death like any other event."""

    rank = life_rank(event_type, custom_type) if own else _BETWEEN
    place = dates.chronology(value) if value is not None else None
    if place is None:
        group = 0 if rank == 0 else 3 if rank > _BETWEEN else 2
        return (group, 0, rank, 0, 0)
    year, precision, day = place
    return (1, year, rank, precision, day)


__all__ = ["chronological", "in_life", "life_rank"]
