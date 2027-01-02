"""A member's Close family dates, told once a day per archive.

backend-kit's daily notices (``DAILY``) run the look: at the time each account picked (09:00
until it picks one) on its Preferences zone's clock (the zone chosen in Preferences, else the
one its browser reported, else UTC), it claims the (account, archive, day) and calls ``tell``
in one transaction, so a restart or a second replica never tells a day twice and a failure
stores neither. A day missed beyond the kit's after-midnight late look is not caught up.

``tell`` reads the member's Upcoming (``tree.upcoming``) for their today, filtered to their own
Close family, under the archive's Upcoming switches (kinds, approximate and month-only dates,
29 February, ages of the dead). What it stores:

- each date of today (a month-only date on its month's first day) under its kind
  (``events``), and with Remind ahead set (``remind_ahead``: 1, 3 or 7 days) each date that
  many days ahead under its kind again;
- one digest per (member, archive, day), "Today: … · In 3 days: …", whose tag replaces the
  day before's on the devices.

Remind ahead is the account's, the same in every archive (``close_family_preferences``); the
Close family it tells about is the member's own in each archive.

Each date is told once on its day and once ahead (``dedupe_key``): a rerun stores nothing new.
An empty Close family tells nothing; an archive where no member keeps one is not even claimed
(``has_close_family``).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from urllib.parse import urlencode
from uuid import UUID

from inator_backend_kit.context import OperationContext
from inator_backend_kit.notifications import DailyNotices, Notifier
from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.notices import events
from app.application.tree.upcoming import upcoming
from app.contracts.people import (
    CloseFamilyArchiveOut,
    CloseFamilyNoticesIn,
    CloseFamilyNoticesOut,
)
from app.contracts.tree import UpcomingKind, UpcomingOut, UpcomingPersonOut
from app.domain import names as name_rules
from app.ports.persistence import UnitOfWorkFactory
from db.models import (
    CloseFamilyPreferences,
    ClosePerson,
    DailyNoticeSettings,
    DailyNoticeState,
    User,
    Workspace,
    WorkspaceMembership,
)

# The zone of an account that has none, as everywhere in the app: its Preferences' or its
# browser's comes first.
DEFAULT_TIME_ZONE = "UTC"

EVENT_OF_KIND = {
    UpcomingKind.BIRTHDAY: events.BIRTHDAY,
    UpcomingKind.BIRTH: events.BIRTHDAY,
    UpcomingKind.ANNIVERSARY: events.WEDDING_ANNIVERSARY,
    UpcomingKind.DEATH: events.DEATH_ANNIVERSARY,
}


async def remind_ahead(db: AsyncSession, user_id: UUID) -> int:
    """The account's Remind ahead, for every archive: 0 (Off, no row) or 1, 3 or 7 days."""

    row = await db.get(CloseFamilyPreferences, user_id)
    return row.remind_ahead if row is not None else 0


async def get_notices(user_id: UUID, db: AsyncSession) -> CloseFamilyNoticesOut:
    """Remind ahead and every archive the account is in, each with the size of its own
    Close family there (nobody else's list is counted)."""

    counts = (
        select(func.count())
        .where(
            ClosePerson.workspace_id == WorkspaceMembership.workspace_id,
            ClosePerson.user_id == user_id,
        )
        .correlate(WorkspaceMembership)
        .scalar_subquery()
    )
    rows = await db.execute(
        select(Workspace.id, Workspace.name, counts)
        .join(WorkspaceMembership, WorkspaceMembership.workspace_id == Workspace.id)
        .where(WorkspaceMembership.user_id == user_id)
        .order_by(func.lower(Workspace.name), Workspace.id)
    )
    return CloseFamilyNoticesOut(
        remind_ahead=await remind_ahead(db, user_id),
        archives=[
            CloseFamilyArchiveOut(workspace_id=id_, name=name, total=total)
            for id_, name, total in rows
        ],
    )


async def set_notices(
    payload: CloseFamilyNoticesIn,
    user_id: UUID,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> CloseFamilyNoticesOut:
    async with uow_factory() as uow:
        row = await db.get(CloseFamilyPreferences, user_id)
        if row is None:
            row = CloseFamilyPreferences(user_id=user_id)
            db.add(row)
        row.remind_ahead = payload.remind_ahead
        await db.flush()
        result = await get_notices(user_id, db)
        await uow.commit()
        return result


# -- the words: the app's Upcoming wording (frontend lib/upcoming.ts) ----------------------


def _surname(person: UpcomingPersonOut) -> str:
    known = person.birth_surname if person.birth_surname != "unknown" else ""
    return person.surname or known


def _given(person: UpcomingPersonOut) -> str | None:
    """The given name short forms use: Goes by when set, else every given name."""
    return name_rules.short_given(person.given, person.call_name)


def _short(person: UpcomingPersonOut) -> str:
    return " ".join(part for part in (_given(person), _surname(person)) if part) or (
        person.display_name
    )


class _Names:
    """The names a template says, kept as data (the kit's ``texts``): a brace in a name is
    written as it is."""

    def __init__(self) -> None:
        self.texts: dict[str, str] = {}

    def __call__(self, value: str) -> str:
        key = f"n{len(self.texts)}"
        self.texts[key] = value
        return "{" + key + "}"


def _couple(names: _Names, first: UpcomingPersonOut, second: UpcomingPersonOut | None) -> str:
    if second is None:
        return names(_short(first))
    surname = _surname(first)
    first_given, second_given = _given(first), _given(second)
    if first_given and second_given and surname and surname == _surname(second):
        return f"{names(first_given)} and {names(second_given)} {names(surname)}"
    return f"{names(_short(first))} and {names(_short(second))}"


def _count(item: UpcomingOut) -> str:
    return f"{item.approx} {item.years}" if item.approx else str(item.years)


def _years(item: UpcomingOut) -> str:
    return f"{_count(item)} {'year' if item.years == 1 else 'years'}"


def line(item: UpcomingOut, names: _Names) -> str:
    """«Sofiia Hrytsenko turns 39», «Stepan … would be 100» (or «Stepan …’s birthday» with
    Ages of the dead off), «Hnat … died 65 years ago», «Mykola and Liudmyla Hrytsenko: 46
    years married» (both living, still married), else «… married 99 years ago»."""

    first = item.people[0]
    second = item.people[1] if len(item.people) > 1 else None
    if item.kind == UpcomingKind.ANNIVERSARY:
        pair = _couple(names, first, second)
        if not item.ended and all(person.living for person in item.people):
            return f"{pair}: {_years(item)} married"
        return f"{pair} married {_years(item)} ago"
    who = names(_short(first))
    if item.kind == UpcomingKind.BIRTHDAY:
        return f"{who} turns {_count(item)}"
    if item.kind == UpcomingKind.BIRTH:
        return f"{who}’s birthday" if item.years is None else f"{who} would be {_count(item)}"
    return f"{who} died {_years(item)} ago"


def _ahead_words(days: int) -> str:
    return "Tomorrow" if days == 1 else f"In {days} days"


# -- the links: each opens in its own archive (the frontend's ``?workspace=``) -------------


def _in(path: str, workspace_id: UUID, **query: str) -> str:
    return f"{path}?{urlencode({**query, 'workspace': str(workspace_id)})}"


def date_link(item: UpcomingOut, workspace_id: UUID) -> str:
    """The person's page; a wedding anniversary's opens the wedding, with both partners."""

    if item.kind == UpcomingKind.ANNIVERSARY:
        return _in(f"/events/{item.event_id}", workspace_id)
    return _in(f"/people/{item.people[0].id}", workspace_id)


def digest_link(workspace_id: UUID) -> str:
    """The Timeline's Upcoming of the member's Close family, two weeks ahead."""

    return _in("/timeline", workspace_id, scope="everyone", upcoming="14", close="true")


def digest_tag(workspace_id: UUID) -> str:
    """One digest per archive on a device: each day's replaces the one before."""

    return f"dates.digest:{workspace_id}"


# -- the day ---------------------------------------------------------------------------------


async def tell(
    db: AsyncSession,
    notifier: Notifier,
    *,
    user_id: UUID,
    workspace_id: UUID,
    name: str,
    day: date,
    today: date,
    instant: datetime,
) -> bool:
    """Stores the member's Close family dates of ``today`` (and Remind ahead's) in one
    archive; whether a digest was among them."""

    ahead = await remind_ahead(db, user_id)
    page = await upcoming(
        days=ahead + 1,
        close=True,
        today=today,
        workspace=OperationContext(actor_id=user_id, workspace_id=workspace_id),
        db=db,
    )
    # A month-only date comes on its month's first day; it has no day to remind ahead of.
    due = [item for item in page.items if item.on == today]
    coming = (
        [item for item in page.items if item.on == today + timedelta(days=ahead)] if ahead else []
    )
    coming = [item for item in coming if not item.month_only]
    if not due and not coming:
        return False
    digest = _Names()
    parts: list[str] = []
    for label, items in (
        ("Today", [item for item in due if not item.month_only]),
        ("This month", [item for item in due if item.month_only]),
        (_ahead_words(ahead), coming),
    ):
        if items:
            parts.append(f"{label}: " + ", ".join(line(item, digest) for item in items))
    for when, items in ((0, due), (ahead, coming)):
        for item in items:
            names = _Names()
            title = line(item, names)
            if item.month_only:
                body = "This month"
            elif when == 0:
                body = "Today"
            else:
                body = f"{_ahead_words(when)}, {{on:date}}"
            identity = tag = f"dates:{item.event_id}"
            if item.kind != UpcomingKind.ANNIVERSARY:
                person_id = item.people[0].id
                identity += f":{person_id}"
                # A device tag fits one UUID. Each person has one preferred birth and death.
                tag = f"{EVENT_OF_KIND[item.kind]}:{person_id}"
            await notifier.notify(
                db,
                user_id=user_id,
                event=EVENT_OF_KIND[item.kind],
                title=title,
                body=body,
                texts=names.texts,
                dates={"on": item.on},
                url=date_link(item, workspace_id),
                # Once on its day and once ahead, whatever reruns or Remind ahead's changes.
                dedupe_key=f"{identity}:{item.on}:{'ahead' if when else 'day'}",
                tag=tag,
                workspace_id=workspace_id,
                now=instant,
            )
    told = await notifier.notify(
        db,
        user_id=user_id,
        event=events.DIGEST,
        title="Close family · {archive}",
        body=" · ".join(parts),
        texts={"archive": name, **digest.texts},
        url=digest_link(workspace_id),
        dedupe_key=f"dates.digest:{workspace_id}:{day}",
        tag=digest_tag(workspace_id),
        workspace_id=workspace_id,
        now=instant,
    )
    return told is not None


async def has_close_family(db: AsyncSession, *, workspace_id: UUID, today: date) -> bool:
    """Whether any member keeps a Close family in the archive: one where nobody does is not
    claimed at all (a member with an empty list is told nothing by ``tell``)."""

    return bool(await db.scalar(select(exists().where(ClosePerson.workspace_id == workspace_id))))


# backend-kit runs the look (its ``daily-notices`` job, every 5 minutes).
DAILY = DailyNotices(
    tell,
    settings=DailyNoticeSettings,
    state=DailyNoticeState,
    users=User,
    workspaces=Workspace,
    memberships=WorkspaceMembership,
    prefilter=has_close_family,
    default_time_zone=DEFAULT_TIME_ZONE,
)
