"""The city a tree card names: where the person lived, else where they were born
(the rule is ``CITY_RULE`` in ``app.contracts.place_refs``).

It reads only what the snapshot has loaded already (the person's principal events
and their families'), so a window of any size costs no query per person."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from app.application.archive import store
from app.application.archive.places import PlaceIndex, record_day
from app.application.archive.summaries import Snapshot
from app.domain import dates
from app.domain import people as people_rules
from db.models import Event


def _has_place(event: Event, places: PlaceIndex) -> bool:
    return event.place_id in places or bool(_first_segment(event.place_text))


def _first_segment(text: str | None) -> str:
    return (text or "").split(",", 1)[0].strip()


def _residence_rank(event: Event) -> tuple:
    """Larger is the residence a card names: dated before undated; of dated ones
    the one whose stated date ends latest (an open end reaches furthest; "abt.
    1990" ends with 1990, not with its margin), then the later start; then the
    person's event order."""

    value = store.event_date(event)
    dated = value is not None and value.start is not None
    reach = 0
    if dated:
        assert value is not None
        reach = (dates.stated_end(value) or date.max).toordinal()
    return (dated, reach, event.date_sort_key or 0, store.event_order(event))


def _is_residence(event: Event) -> bool:
    """A residence; a family's is a custom "Residence" event (GEDCOM's FAM RESI),
    since the residence type itself is a person's."""

    if event.type == "residence":
        return True
    return event.type == "custom" and (event.custom_type or "").strip().casefold() == "residence"


def _residence(snap: Snapshot, person_id: UUID) -> Event | None:
    candidates = [
        event
        for event in snap.fact_events(person_id).values()
        if _is_residence(event) and _has_place(event, snap.places)
    ]
    return max(candidates, key=_residence_rank, default=None)


def _birth(snap: Snapshot, person_id: UUID) -> Event | None:
    birth = people_rules.preferred(snap.facts.get(person_id, []), "birth")
    event: Event | None = birth.ref if birth is not None else None  # type: ignore[assignment]
    return event if event is not None and _has_place(event, snap.places) else None


def city(snap: Snapshot, person_id: UUID) -> dict | None:
    source = "residence"
    event = _residence(snap, person_id)
    if event is None:
        source = "birth"
        event = _birth(snap, person_id)
    if event is None:
        return None
    places = snap.places
    if event.place_id is not None and event.place_id in places:
        day = record_day(event)
        return {
            "name": places.settlement_name(event.place_id, day),
            "place_id": places.settlement_of(event.place_id, day),
            "source": source,
        }
    return {"name": _first_segment(event.place_text), "place_id": None, "source": source}
