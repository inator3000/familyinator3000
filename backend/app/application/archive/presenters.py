"""Plain-dict projections of dates and events (the response models validate them)."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from app.domain.dates import GenealogicalDate
from db.models import Event, EventParticipant

_LABELS = {
    "military_service": "Military service",
}


def date_out(value: GenealogicalDate | None) -> dict | None:
    if value is None:
        return None

    def part(partial):
        if partial is None:
            return None
        return {"year": partial.year, "month": partial.month, "day": partial.day}

    return {
        "qualifier": value.qualifier,
        "calendar": value.calendar,
        "start": part(value.start),
        "end": part(value.end),
        "phrase": value.phrase,
        "display": value.display,
        "gedcom": value.gedcom,
        "earliest": value.earliest,
        "latest": value.latest,
        "sort_key": value.sort_key,
    }


def event_label(event: Event) -> str:
    if event.type == "custom":
        return event.custom_type or "Custom"
    return _LABELS.get(event.type, event.type.replace("_", " ").capitalize())


def event_out(
    event: Event,
    participants: list[EventParticipant],
    *,
    person_name: Callable[[UUID], str],
    family_name: Callable[[UUID], str],
    portrait: Callable[[UUID], str | None],
    event_date: Callable[[Event], GenealogicalDate | None],
) -> dict:
    return {
        "id": event.id,
        "type": event.type,
        "custom_type": event.custom_type,
        "label": event_label(event),
        "date": date_out(event_date(event)),
        "place_text": event.place_text,
        "description": event.description,
        "note": event.note,
        "participants": [
            {
                "person_id": participant.person_id,
                "family_id": participant.family_id,
                "role": participant.role,
                "position": participant.position,
                "display_name": person_name(participant.person_id)
                if participant.person_id is not None
                else family_name(participant.family_id),  # type: ignore[arg-type]
                "preferred": participant.preferred,
                "portrait_url": portrait(participant.person_id)
                if participant.person_id is not None
                else None,
            }
            for participant in sorted(participants, key=lambda item: item.position)
        ],
        "created_at": event.created_at,
        "updated_at": event.updated_at,
        "version": event.version,
    }
