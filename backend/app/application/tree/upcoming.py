"""Upcoming dates: birthdays, wedding and death anniversaries in the next N days.

The Dashboard card and the Timeline's Upcoming order read the same list. Days
count from the viewer's today (``clock.today``: the browser's zone), today
included. Only an exact single-day date recurs; a 29 February falls on
28 February in a common year. An event in its own year (0 years) is not an
anniversary yet.
"""

from __future__ import annotations

from datetime import date, timedelta
from uuid import UUID

from inator_backend_kit.context import OperationContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import store
from app.application.archive.summaries import snapshot
from app.application.archive.views import FamilyDates
from app.contracts.tree import UpcomingKind, UpcomingPageOut

RECURRING = ("birth", "marriage", "death")


def on_or_after(day: date, today: date) -> date:
    """The first day on or after ``today`` that is ``day``'s day and month."""

    def in_year(year: int) -> date:
        try:
            return day.replace(year=year)
        except ValueError:  # 29 February in a common year
            return date(year, 2, 28)

    found = in_year(today.year)
    return found if found >= today else in_year(today.year + 1)


async def upcoming(*, days: int, workspace: OperationContext, db: AsyncSession) -> UpcomingPageOut:
    snap = await snapshot(db, workspace.workspace_id)
    graph = snap.graph
    summaries = {person_id: snap.summary(person_id) for person_id in snap.people}
    families = FamilyDates(snap.principals, snap.places)
    today = snap.today
    last = today + timedelta(days=days - 1)
    found: dict[UUID, dict] = {}
    for item in snap.principals:
        event = item.event
        if event.type not in RECURRING or event.date_qualifier != "exact":
            continue
        day = event.date_earliest
        if day is None or day != event.date_latest:
            continue
        when = on_or_after(day, today)
        years = when.year - day.year
        if when > last or years <= 0:
            continue
        entry = found.setdefault(
            event.id,
            {
                "event_id": event.id,
                "date": store.event_date(event).display,  # type: ignore[union-attr]
                "on": when,
                "in_days": (when - today).days,
                "place": snap.places.of(event),
                "place_text": event.place_text,
                "years": years,
                "people": [],
                "ended": False,
                "kind": UpcomingKind.ANNIVERSARY,
            },
        )
        if item.participant.family_id is not None:
            if event.type != "marriage":
                continue
            family = graph.families.get(item.participant.family_id)
            entry["people"] += [summaries[pid] for pid in family.partners] if family else []
            entry["ended"] = families.ended(item.participant.family_id)
        elif event.type != "marriage" and item.participant.person_id in summaries:
            summary = summaries[item.participant.person_id]
            entry["people"].append(summary)
            if event.type == "death":
                entry["kind"] = UpcomingKind.DEATH
            else:
                entry["kind"] = UpcomingKind.BIRTHDAY if summary["living"] else UpcomingKind.BIRTH
    items = [entry for entry in found.values() if entry["people"]]
    # Soonest first; on one day the living's birthdays lead, then the oldest dates.
    items.sort(
        key=lambda entry: (
            entry["in_days"],
            entry["kind"] != UpcomingKind.BIRTHDAY,
            -entry["years"],
            str(entry["event_id"]),
        )
    )
    return UpcomingPageOut.model_validate({"today": today, "days": days, "items": items})
