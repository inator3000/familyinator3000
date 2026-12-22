"""Reads and writes of the family archive shared by every command and query."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from inator_backend_kit import workspace_owned_row_or_error
from sqlalchemy import delete, exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.application.errors import event_not_found, family_not_found, person_not_found
from app.domain import event_order as event_rules
from app.domain import names as name_rules
from app.domain.dates import GenealogicalDate, PartialDate
from app.domain.graph import ChildLink, FamilyGraph, FamilyNode
from db.models import (
    ClosePerson,
    Event,
    EventParticipant,
    Family,
    FamilyChild,
    GedcomRecord,
    HomePerson,
    MergedRecord,
    Person,
    PersonName,
    Workspace,
    utc_now,
)


async def lock_archive(db: AsyncSession, workspace_id: UUID) -> None:
    """Serialise changes to one workspace's people, families and events.

    The graph rules (no cycles, two birth parents, one family per pair, one
    preferred event per type) are checked against the whole graph; two
    writers checked against each other's old state could break them. On
    PostgreSQL this is a row lock on the workspace only these writers take
    (``FOR NO KEY UPDATE`` leaves plain inserts referencing the workspace
    alone). SQLite (tests) renders no lock.
    """

    await db.execute(
        select(Workspace.id).where(Workspace.id == workspace_id).with_for_update(key_share=True)
    )


# -- owned rows ----------------------------------------------------------------


async def get_person(db: AsyncSession, workspace_id: UUID, person_id: UUID) -> Person:
    return await workspace_owned_row_or_error(
        db,
        Person,
        person_id,
        workspace_id,
        error_factory=lambda _detail: person_not_found(),
        detail="Person not found",
    )


async def read_as(db: AsyncSession, workspace_id: UUID, kind: str, record_id: UUID) -> UUID:
    """The record an id reads as: a merged one's survivor (``kind``: person, family or
    place), else the id itself."""

    found = (
        await db.execute(
            select(MergedRecord.to_id).where(
                MergedRecord.workspace_id == workspace_id,
                MergedRecord.kind == kind,
                MergedRecord.from_id == record_id,
            )
        )
    ).scalar_one_or_none()
    return found or record_id


async def redirect(db: AsyncSession, workspace_id: UUID, kind: str, old: UUID, new: UUID) -> None:
    """``old`` reads as ``new`` from now on, and so does whatever read as ``old``; the
    row names the imports ``old`` came from."""

    imports = sorted(
        {
            str(import_id)
            for import_id in (
                await db.execute(
                    select(GedcomRecord.import_id).where(
                        GedcomRecord.workspace_id == workspace_id,
                        GedcomRecord.kind == kind,
                        GedcomRecord.record_id == old,
                    )
                )
            ).scalars()
        }
    )
    await db.execute(
        update(MergedRecord)
        .where(
            MergedRecord.workspace_id == workspace_id,
            MergedRecord.kind == kind,
            MergedRecord.to_id == old,
        )
        .values(to_id=new),
        execution_options={"synchronize_session": False},
    )
    db.add(
        MergedRecord(workspace_id=workspace_id, kind=kind, from_id=old, to_id=new, imports=imports)
    )
    await db.flush()


def joined_text(kept: str | None, other: str | None) -> str | None:
    """The text of two records that become one: both, the same one once."""

    if not other or other == kept:
        return kept
    if not kept:
        return other
    return f"{kept}\n\n{other}"


def join_texts(kept: str | None, other: str | None) -> tuple[str, str | None]:
    """``joined_text`` and what it did: ``none``, ``kept`` (the first alone, or the same
    twice), ``taken`` (the second alone) or ``joined``."""

    text = joined_text(kept, other)
    if not text:
        return "none", text
    if text == kept:
        return "kept", text
    return ("joined" if kept else "taken"), text


async def get_family(db: AsyncSession, workspace_id: UUID, family_id: UUID) -> Family:
    return await workspace_owned_row_or_error(
        db,
        Family,
        family_id,
        workspace_id,
        error_factory=lambda _detail: family_not_found(),
        detail="Family not found",
    )


async def get_event(
    db: AsyncSession, workspace_id: UUID, event_id: UUID, path: str | None = None
) -> Event:
    return await workspace_owned_row_or_error(
        db,
        Event,
        event_id,
        workspace_id,
        error_factory=lambda _detail: event_not_found(path),
        detail="Event not found",
    )


async def check_people(
    db: AsyncSession, workspace_id: UUID, references: Iterable[tuple[UUID | None, str]]
) -> None:
    """Each ``(person_id, path)`` names a person of this workspace; another
    workspace's id answers like one that never existed."""

    wanted = [(pid, path) for pid, path in references if pid is not None]
    if not wanted:
        return
    known = set(
        (
            await db.execute(
                select(Person.id).where(
                    Person.workspace_id == workspace_id,
                    Person.id.in_({pid for pid, _ in wanted}),
                )
            )
        ).scalars()
    )
    for pid, path in wanted:
        if pid not in known:
            raise person_not_found(path)


async def check_families(
    db: AsyncSession, workspace_id: UUID, references: Iterable[tuple[UUID | None, str]]
) -> None:
    wanted = [(fid, path) for fid, path in references if fid is not None]
    if not wanted:
        return
    known = set(
        (
            await db.execute(
                select(Family.id).where(
                    Family.workspace_id == workspace_id,
                    Family.id.in_({fid for fid, _ in wanted}),
                )
            )
        ).scalars()
    )
    for fid, path in wanted:
        if fid not in known:
            raise family_not_found(path)


# -- the graph -----------------------------------------------------------------


def family_node(family: Family, links: Iterable[FamilyChild], order: int = 0) -> FamilyNode:
    return FamilyNode(
        id=family.id,
        partner1_id=family.partner1_id,
        partner2_id=family.partner2_id,
        children=tuple(
            ChildLink(link.child_id, link.position, link.relation1, link.relation2)
            for link in sorted(links, key=lambda link: (link.position, str(link.child_id)))
        ),
        order=order,
    )


@dataclass
class GraphRows:
    graph: FamilyGraph
    families: dict[UUID, Family]
    links: dict[UUID, list[FamilyChild]]


async def load_graph(db: AsyncSession, workspace_id: UUID) -> GraphRows:
    """Every family of the workspace with its children."""

    families = list(
        (
            await db.execute(
                select(Family)
                .where(Family.workspace_id == workspace_id)
                .order_by(Family.created_at, Family.id)
                .execution_options(populate_existing=True)
            )
        ).scalars()
    )
    links: dict[UUID, list[FamilyChild]] = defaultdict(list)
    for link in (
        await db.execute(
            select(FamilyChild)
            .where(FamilyChild.workspace_id == workspace_id)
            .execution_options(populate_existing=True)
        )
    ).scalars():
        links[link.family_id].append(link)
    graph = FamilyGraph(
        family_node(family, links.get(family.id, []), order)
        for order, family in enumerate(families)
    )
    return GraphRows(graph, {family.id: family for family in families}, links)


async def home_person_id(db: AsyncSession, workspace_id: UUID, user_id: UUID) -> UUID | None:
    """The member's Home person in this archive, if they chose one."""

    return (
        await db.execute(
            select(HomePerson.person_id).where(
                HomePerson.workspace_id == workspace_id, HomePerson.user_id == user_id
            )
        )
    ).scalar_one_or_none()


async def close_person_ids(db: AsyncSession, workspace_id: UUID, user_id: UUID) -> set[UUID]:
    """The member's Close family in this archive: theirs alone, nobody else's."""

    return set(
        (
            await db.execute(
                select(ClosePerson.person_id).where(
                    ClosePerson.workspace_id == workspace_id, ClosePerson.user_id == user_id
                )
            )
        ).scalars()
    )


# -- names ---------------------------------------------------------------------


def set_name_fields(name: PersonName, fields: dict) -> None:
    for key in (
        "type",
        "given",
        "call_name",
        "patronymic",
        "surname",
        "prefix",
        "suffix",
        "nickname",
        "note",
    ):
        if key in fields:
            value = fields[key]
            setattr(name, key, value.value if hasattr(value, "value") else value)
    name.search_key = name_rules.search_key(
        (name.given, name.patronymic, name.surname, name.nickname)
    )


async def load_names(
    db: AsyncSession, workspace_id: UUID, person_ids: Iterable[UUID] | None = None
) -> dict[UUID, list[PersonName]]:
    statement = select(PersonName).where(PersonName.workspace_id == workspace_id)
    if person_ids is not None:
        ids = set(person_ids)
        if not ids:
            return {}
        statement = statement.where(PersonName.person_id.in_(ids))
    found: dict[UUID, list[PersonName]] = defaultdict(list)
    for name in (
        await db.execute(
            statement.order_by(PersonName.person_id, PersonName.position).execution_options(
                populate_existing=True
            )
        )
    ).scalars():
        found[name.person_id].append(name)
    return found


# -- dates ---------------------------------------------------------------------


def event_date(event: Event) -> GenealogicalDate | None:
    if event.date_qualifier is None:
        return None
    start = (
        PartialDate(event.date_start_year, event.date_start_month, event.date_start_day)
        if event.date_start_year is not None
        else None
    )
    end = (
        PartialDate(event.date_end_year, event.date_end_month, event.date_end_day)
        if event.date_end_year is not None
        else None
    )
    return GenealogicalDate(
        event.date_qualifier, start, end, event.date_calendar or "gregorian", event.date_phrase
    )


def write_date(event: Event, value: GenealogicalDate | None) -> None:
    start = value.start if value else None
    end = value.end if value else None
    event.date_qualifier = value.qualifier if value else None
    event.date_calendar = value.calendar if value else None
    event.date_start_year = start.year if start else None
    event.date_start_month = start.month if start else None
    event.date_start_day = start.day if start else None
    event.date_end_year = end.year if end else None
    event.date_end_month = end.month if end else None
    event.date_end_day = end.day if end else None
    event.date_phrase = value.phrase if value else None
    event.date_earliest = value.earliest if value else None
    event.date_latest = value.latest if value else None
    event.date_sort_key = value.sort_key if value else None


# -- events --------------------------------------------------------------------


@dataclass(frozen=True)
class Participation:
    event: Event
    participant: EventParticipant


async def load_participations(
    db: AsyncSession,
    workspace_id: UUID,
    *,
    person_ids: Iterable[UUID] | None = None,
    family_ids: Iterable[UUID] | None = None,
    principal_only: bool = False,
) -> list[Participation]:
    """The events of these people or families (all of the workspace when
    neither is given), by date."""

    statement = (
        select(Event, EventParticipant)
        .join(
            EventParticipant,
            (EventParticipant.event_id == Event.id)
            & (EventParticipant.workspace_id == Event.workspace_id),
        )
        .where(Event.workspace_id == workspace_id)
    )
    if person_ids is not None or family_ids is not None:
        people = set(person_ids or ())
        families = set(family_ids or ())
        if not people and not families:
            return []
        statement = statement.where(
            EventParticipant.person_id.in_(people) | EventParticipant.family_id.in_(families)
        )
    if principal_only:
        statement = statement.where(EventParticipant.role == "principal")
    rows = await db.execute(statement.execution_options(populate_existing=True))
    found = [Participation(event, participant) for event, participant in rows]
    found.sort(key=event_order)
    return found


def event_order(item: Participation | Event) -> tuple:
    """The order of a list that mixes people (``event_order.chronological``)."""

    event = item.event if isinstance(item, Participation) else item
    return (
        *event_rules.chronological(event_date(event), event.type, event.custom_type),
        *_tie_break(event),
    )


def life_order(item: Participation | Event, *, own: bool = True) -> tuple:
    """The order of one person's events (``event_order.in_life``); ``own``: the
    person's own part in it."""

    event = item.event if isinstance(item, Participation) else item
    return (
        *event_rules.in_life(event_date(event), event.type, event.custom_type, own=own),
        *_tie_break(event),
    )


def _tie_break(event: Event) -> tuple:
    return (event.date_sort_key or 0, event.created_at, str(event.id))


def _by_day(item: Participation) -> tuple:
    event = item.event
    return (event.date_sort_key is None, event.date_sort_key or 0, event.created_at, str(event.id))


async def event_participants(
    db: AsyncSession, workspace_id: UUID, event_ids: Iterable[UUID]
) -> dict[UUID, list[EventParticipant]]:
    ids = set(event_ids)
    found: dict[UUID, list[EventParticipant]] = defaultdict(list)
    if not ids:
        return found
    for participant in (
        await db.execute(
            select(EventParticipant)
            .where(
                EventParticipant.workspace_id == workspace_id,
                EventParticipant.event_id.in_(ids),
            )
            .order_by(EventParticipant.event_id, EventParticipant.position)
            .execution_options(populate_existing=True)
        )
    ).scalars():
        found[participant.event_id].append(participant)
    return found


def preference_group(event: Event) -> tuple[str, str | None]:
    """Events compete for "preferred" within a type (a custom one by name)."""

    return event.type, event.custom_type.casefold() if event.custom_type else None


async def settle_preferred(
    db: AsyncSession,
    workspace_id: UUID,
    *,
    person_ids: Iterable[UUID] = (),
    family_ids: Iterable[UUID] = (),
    keep: set[tuple[UUID, UUID]] | None = None,
) -> None:
    """Each principal has exactly one preferred event per type: the one it
    had, else ``keep`` (``(target, event)`` pairs), else the earliest."""

    people, families = set(person_ids), set(family_ids)
    if not people and not families:
        return
    items = await load_participations(
        db, workspace_id, person_ids=people, family_ids=families, principal_only=True
    )
    groups: dict[tuple, list[Participation]] = defaultdict(list)
    for item in items:
        target = item.participant.person_id or item.participant.family_id
        groups[(target, *preference_group(item.event))].append(item)
    for (target, *_), group in groups.items():
        kept = [item for item in group if keep and (target, item.event.id) in keep]
        # The earliest by the stored day, not by the order lists show.
        preferred = [item for item in group if item.participant.preferred]
        chosen = min(kept or preferred or group, key=_by_day)
        for item in group:
            wanted = item is chosen
            if item.participant.preferred != wanted:
                item.participant.preferred = wanted
    await db.flush()


async def delete_orphan_events(db: AsyncSession, workspace_id: UUID, event_ids: Iterable[UUID]):
    """Delete those of ``event_ids`` left without a principal."""

    ids = set(event_ids)
    if not ids:
        return
    principal = aliased(EventParticipant)
    orphans = list(
        (
            await db.execute(
                select(Event.id).where(
                    Event.workspace_id == workspace_id,
                    Event.id.in_(ids),
                    ~exists().where(
                        principal.event_id == Event.id,
                        principal.workspace_id == workspace_id,
                        principal.role == "principal",
                    ),
                )
            )
        ).scalars()
    )
    if orphans:
        await db.execute(
            delete(Event).where(Event.workspace_id == workspace_id, Event.id.in_(orphans)),
            execution_options={"synchronize_session": False},
        )


async def remove_participations(
    db: AsyncSession,
    workspace_id: UUID,
    *,
    person_id: UUID | None = None,
    family_ids: Iterable[UUID] = (),
) -> set[UUID]:
    """Take a person or families out of every event; events left without a
    principal go too. The events they were in are returned."""

    condition = EventParticipant.workspace_id == workspace_id
    families = set(family_ids)
    if person_id is not None:
        condition &= EventParticipant.person_id == person_id
    elif families:
        condition &= EventParticipant.family_id.in_(families)
    else:
        return set()
    event_ids = set(
        (await db.execute(select(EventParticipant.event_id).where(condition))).scalars()
    )
    await db.execute(
        delete(EventParticipant).where(condition), execution_options={"synchronize_session": False}
    )
    await delete_orphan_events(db, workspace_id, event_ids)
    return event_ids


async def delete_families(db: AsyncSession, workspace_id: UUID, family_ids: Iterable[UUID]):
    ids = set(family_ids)
    if not ids:
        return
    await remove_participations(db, workspace_id, family_ids=ids)
    await db.execute(
        delete(FamilyChild).where(
            FamilyChild.workspace_id == workspace_id, FamilyChild.family_id.in_(ids)
        ),
        execution_options={"synchronize_session": False},
    )
    await db.execute(
        delete(Family).where(Family.workspace_id == workspace_id, Family.id.in_(ids)),
        execution_options={"synchronize_session": False},
    )


async def delete_empty_families(db: AsyncSession, workspace_id: UUID, family_ids: Iterable[UUID]):
    """Families among ``family_ids`` with no partner and no child left are deleted."""

    ids = set(family_ids)
    if not ids:
        return set()
    empty = set(
        (
            await db.execute(
                select(Family.id).where(
                    Family.workspace_id == workspace_id,
                    Family.id.in_(ids),
                    Family.partner1_id.is_(None),
                    Family.partner2_id.is_(None),
                    ~exists().where(
                        FamilyChild.family_id == Family.id,
                        FamilyChild.workspace_id == workspace_id,
                    ),
                )
            )
        ).scalars()
    )
    await delete_families(db, workspace_id, empty)
    return empty


async def touch_people(db: AsyncSession, workspace_id: UUID, person_ids: Iterable[UUID]) -> None:
    """A change to someone's names, events or family links is an edit of them."""

    ids = {pid for pid in person_ids if pid is not None}
    if ids:
        await db.execute(
            update(Person)
            .where(Person.workspace_id == workspace_id, Person.id.in_(ids))
            .values(updated_at=utc_now()),
            execution_options={"synchronize_session": False},
        )


async def touch_families(db: AsyncSession, workspace_id: UUID, family_ids: Iterable[UUID]):
    ids = set(family_ids)
    if ids:
        await db.execute(
            update(Family)
            .where(Family.workspace_id == workspace_id, Family.id.in_(ids))
            .values(updated_at=utc_now()),
            execution_options={"synchronize_session": False},
        )


async def family_partner_ids(
    db: AsyncSession, workspace_id: UUID, family_ids: Iterable[UUID]
) -> set[UUID]:
    ids = set(family_ids)
    if not ids:
        return set()
    rows = await db.execute(
        select(Family.partner1_id, Family.partner2_id).where(
            Family.workspace_id == workspace_id, Family.id.in_(ids)
        )
    )
    return {pid for row in rows for pid in row if pid is not None}
