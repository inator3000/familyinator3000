"""Upcoming dates: birthdays, wedding and death anniversaries in the next N days.

The Dashboard card and the Timeline's Upcoming order read the same list. Days
count from the viewer's today (``clock.today``: the viewer's zone, see clock.py), today
included. An exact single-day date recurs; a 29 February falls on 28 February in
a common year. An event in its own year (0 years) is not an anniversary yet.

The archive's switches (Settings → Upcoming dates, ``archive_switches``) change
it: «Ages of the dead» (on by default) gives a dead person's birthday its age;
«Approximate and month-only dates» (off by default) also counts an approximate
day («abt.», «est.», «calc.») like an exact one, and a date with a month but no
day in the month it comes round, after the days. Year-only dates and ranges
never count. «Birthdays», «Wedding anniversaries» and «Death anniversaries» (on
by default) take their dates off the list.
"""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from datetime import date, timedelta
from uuid import UUID

from inator_backend_kit.context import OperationContext
from inator_backend_kit.pagination import CursorCodec
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import store
from app.application.archive.summaries import snapshot
from app.application.archive.views import FamilyDates
from app.contracts.tree import (
    UpcomingKind,
    UpcomingPageOut,
    UpcomingPersonOut,
    UpcomingSettingsOut,
    UpcomingSettingsPatch,
)
from app.domain import dates
from app.ports.persistence import UnitOfWorkFactory
from db.models import ArchiveSwitch, Event

RECURRING = ("birth", "marriage", "death")


@dataclass(frozen=True)
class UpcomingSettings:
    """The archive's switches; a switch nobody set is at the default here."""

    dead_ages: bool = True
    inexact_dates: bool = False
    birthdays: bool = True
    wedding_anniversaries: bool = True
    death_anniversaries: bool = True

    def off_types(self) -> list[str]:
        """The event types the switches leave out, in ``RECURRING``'s order."""

        on = {
            "birth": self.birthdays,
            "marriage": self.wedding_anniversaries,
            "death": self.death_anniversaries,
        }
        return [event_type for event_type in RECURRING if not on[event_type]]


async def load_settings(db: AsyncSession, workspace_id: UUID) -> UpcomingSettings:
    # Only Upcoming's own switches: the table holds the archive's other switches too.
    own = [item.name for item in fields(UpcomingSettings)]
    rows = (
        await db.execute(
            select(ArchiveSwitch.switch, ArchiveSwitch.enabled).where(
                ArchiveSwitch.workspace_id == workspace_id, ArchiveSwitch.switch.in_(own)
            )
        )
    ).all()
    return replace(UpcomingSettings(), **{switch: on for switch, on in rows})


async def get_settings(workspace: OperationContext, db: AsyncSession) -> UpcomingSettingsOut:
    settings = await load_settings(db, workspace.workspace_id)
    return UpcomingSettingsOut.model_validate(settings, from_attributes=True)


async def set_settings(
    payload: UpcomingSettingsPatch,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> UpcomingSettingsOut:
    """Set the switches the payload names; the others stay as they are."""

    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        for item in fields(UpcomingSettings):
            value = getattr(payload, item.name)
            if value is None:
                continue
            row = await db.get(ArchiveSwitch, (workspace_id, item.name))
            if row is None:
                db.add(ArchiveSwitch(workspace_id=workspace_id, switch=item.name, enabled=value))
            else:
                row.enabled = value
        await db.flush()
        result = UpcomingSettingsOut.model_validate(
            await load_settings(db, workspace_id), from_attributes=True
        )
        await uow.commit()
        return result


def on_or_after(day: date, today: date) -> date:
    """The first day on or after ``today`` that is ``day``'s day and month."""

    def in_year(year: int) -> date:
        try:
            return day.replace(year=year)
        except ValueError:  # 29 February in a common year
            return date(year, 2, 28)

    found = in_year(today.year)
    return found if found >= today else in_year(today.year + 1)


@dataclass(frozen=True)
class _Recurring:
    """What of an event's date comes round: a day, or (``month_only``) a month."""

    day: date
    month_only: bool
    approx: str | None


def _recurring(event: Event, inexact: bool) -> _Recurring | None:
    if event.date_qualifier == "exact":
        day = event.date_earliest
        if day is not None and day == event.date_latest:
            return _Recurring(day, False, None)
    if not inexact or event.date_end_year is not None:
        return None
    approx = dates.APPROXIMATE_PREFIX.get(event.date_qualifier or "")
    if event.date_qualifier != "exact" and approx is None:
        return None  # before / after / a range: no day or month of its own
    value = store.event_date(event)
    if value is None or value.start is None or value.start.month is None:
        return None  # a year alone never counts
    if value.start.day is None:
        return _Recurring(date(value.start.year, value.start.month, 1), True, approx)
    # The day an approximate date states (its bounds widen it by years).
    stated = dates.stated_end(value)
    return _Recurring(stated, False, approx) if stated is not None else None


def _months(today: date, last: date) -> dict[int, date]:
    """Each month the range touches, by month number: its first day in the range's year
    (the earliest when a year's range touches a month twice)."""

    found: dict[int, date] = {}
    year, month = today.year, today.month
    while (year, month) <= (last.year, last.month):
        found.setdefault(month, date(year, month, 1))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return found


# The list's order: month-only after the days, the day, living birthdays first, the oldest
# date first, the event and its principal.
UPCOMING_CURSOR = CursorCodec(
    namespace="familyinator.upcoming",
    sort="soonest",
    version=2,
    key_types=(int, int, int, int, UUID, str),
)


def _person(summary: dict) -> dict:
    """What a row names of a person (``UpcomingPersonOut``)."""

    return {key: summary[key] for key in UpcomingPersonOut.model_fields}


def _key(entry: dict) -> tuple:
    return (
        int(entry["month_only"]),
        entry["in_days"],
        int(entry["kind"] != UpcomingKind.BIRTHDAY),
        -entry["years"],
        entry["event_id"],
        str(entry["people"][0]["id"]) if entry["kind"] != UpcomingKind.ANNIVERSARY else "",
    )


def _comparable(key: tuple) -> tuple:
    return (*key[:-2], str(key[-2]), key[-1])


async def upcoming(
    *,
    days: int,
    types: list[str] | None = None,
    limit: int | None = None,
    cursor: str | None = None,
    close: bool = False,
    today: date | None = None,
    workspace: OperationContext,
    db: AsyncSession,
) -> UpcomingPageOut:
    """The dates of ``types`` (all that are on when none) in the next ``days``; with ``limit``
    a page of them after ``cursor``. Days count from ``today``: the viewer's (``clock``)
    unless a job names the member's own (the daily notices)."""

    snap = await snapshot(db, workspace.workspace_id, today=today)
    # The key counts days from the viewer's today: a cursor of another day is refused.
    query = {
        "days": str(days),
        "types": ",".join(sorted(types or ())) or None,
        "today": snap.today.isoformat(),
    }
    # Only the caller's own Close family: a date counts when one of its people is in it
    # (a wedding, either partner).
    mine = None
    if close:
        query["close"] = "true"
        mine = await store.close_person_ids(db, workspace.workspace_id, workspace.actor_id)
    after = UPCOMING_CURSOR.decode(cursor, query=query) if cursor else None
    settings = await load_settings(db, workspace.workspace_id)
    graph = snap.graph
    summaries = {person_id: snap.summary(person_id) for person_id in snap.people}
    families = FamilyDates(snap.principals, snap.places)
    today = snap.today
    last = today + timedelta(days=days - 1)
    months = _months(today, last)
    off_types = settings.off_types()
    found: dict[tuple[UUID, UUID | None], dict] = {}
    for item in snap.principals:
        event = item.event
        if event.type not in RECURRING or event.type in off_types:
            continue
        if types and event.type not in types:
            continue
        # Several births (deaths, weddings) on record are claims of one: the preferred
        # one counts, as on the person's page.
        if not item.participant.preferred:
            continue
        recurring = _recurring(event, settings.inexact_dates)
        if recurring is None:
            continue
        if recurring.month_only:
            if recurring.day.month not in months:
                continue
            when = months[recurring.day.month]
        else:
            when = on_or_after(recurring.day, today)
            if when > last:
                continue
        years = when.year - recurring.day.year
        if years <= 0:
            continue
        # A wedding belongs to the couple, but twins can differ in living status,
        # preferred dates and Close family membership.
        entry = found.setdefault(
            (event.id, item.participant.person_id),
            {
                "event_id": event.id,
                "date": store.event_date(event).display,  # type: ignore[union-attr]
                "on": when,
                "in_days": max((when - today).days, 0),
                "month_only": recurring.month_only,
                "approx": recurring.approx,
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
            entry["people"] += (
                [_person(summaries[pid]) for pid in family.partners] if family else []
            )
            entry["ended"] = families.ended(item.participant.family_id)
        elif event.type != "marriage" and item.participant.person_id in summaries:
            summary = summaries[item.participant.person_id]
            entry["people"].append(_person(summary))
            if event.type == "death":
                entry["kind"] = UpcomingKind.DEATH
            elif summary["living"]:
                entry["kind"] = UpcomingKind.BIRTHDAY
            else:
                entry["kind"] = UpcomingKind.BIRTH
    items = [
        entry
        for entry in found.values()
        if entry["people"]
        and (mine is None or any(person["id"] in mine for person in entry["people"]))
    ]
    # Days soonest first, then the months without a day; on one day the living's birthdays
    # lead, then the oldest dates.
    items.sort(key=lambda entry: _comparable(_key(entry)))
    total = len(items)
    if after is not None:
        mark = _comparable(tuple(after))
        items = [entry for entry in items if _comparable(_key(entry)) > mark]
    page = items if limit is None else items[:limit]
    has_more = len(items) > len(page)
    next_cursor = UPCOMING_CURSOR.encode(*_key(page[-1]), query=query) if has_more else None
    # Ages of the dead off: their birthdays lose the age, not their place in the list.
    if not settings.dead_ages:
        for entry in page:
            if entry["kind"] == UpcomingKind.BIRTH:
                entry["years"] = None
    return UpcomingPageOut.model_validate(
        {
            "today": today,
            "days": days,
            "items": page,
            "next_cursor": next_cursor,
            "has_more": has_more,
            "total": total,
            "off_types": off_types,
        }
    )
