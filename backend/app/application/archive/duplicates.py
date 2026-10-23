"""Possible duplicates of a person (``app.domain.duplicates``), read from the archive:
every name of the workspace (bucketed by its key, so only namesakes are compared), the
preferred birth years and parents of those namesakes, and the pairs a member answered
"Not a duplicate". The import preview reads everyone the same way (``archive_candidates``)."""

from __future__ import annotations

from collections import defaultdict
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain import duplicates
from app.domain import names as name_rules
from app.domain.graph import FamilyGraph
from db.models import DuplicateDismissal, Event, EventParticipant, PersonName


async def possible_duplicates(
    db: AsyncSession, workspace_id: UUID, person_id: UUID, graph: FamilyGraph
) -> list[dict]:
    """The person's possible duplicates: ``id``, ``display_name`` (the primary name),
    ``birth_year`` and ``reason`` (``years`` or ``parents``), by name."""

    rows = (
        await db.execute(
            select(
                PersonName.person_id,
                PersonName.position,
                PersonName.given,
                PersonName.patronymic,
                PersonName.surname,
            ).where(PersonName.workspace_id == workspace_id)
        )
    ).all()
    keys: dict[UUID, set[tuple[str, str]]] = defaultdict(set)
    primary: dict[UUID, tuple[int, str]] = {}
    for pid, position, given, patronymic, surname in rows:
        keys[pid] |= duplicates.name_keys([(given, surname)])
        if pid not in primary or position < primary[pid][0]:
            primary[pid] = (position, name_rules.full_name(given, patronymic, surname))
    mine = keys.get(person_id, set())
    if not mine:
        return []
    namesakes = {pid for pid, found in keys.items() if found & mine}
    if namesakes == {person_id}:
        return []
    years = await _birth_years(db, workspace_id, namesakes)
    dismissed = {
        (row.person1_id, row.person2_id)
        for row in (
            await db.execute(
                select(DuplicateDismissal).where(
                    DuplicateDismissal.workspace_id == workspace_id,
                    or_(
                        DuplicateDismissal.person1_id == person_id,
                        DuplicateDismissal.person2_id == person_id,
                    ),
                )
            )
        ).scalars()
    }
    candidates = [
        duplicates.Candidate(
            id=pid,
            keys=frozenset(keys[pid]),
            birth_year=years.get(pid),
            parents=frozenset(graph.parent_ids(pid)),
        )
        for pid in namesakes
    ]
    found = duplicates.find([person_id], candidates, dismissed).get(person_id, [])
    out = [
        {
            "id": pid,
            "display_name": primary[pid][1],
            "birth_year": years.get(pid),
            "reason": reason,
        }
        for pid, reason in found
    ]
    return sorted(
        out, key=lambda item: (name_rules.sort_key(item["display_name"]), str(item["id"]))
    )


async def archive_candidates(db: AsyncSession, workspace_id: UUID) -> list[duplicates.Candidate]:
    """Everyone of the archive with a name to compare, as the check reads them; no
    parents (the import preview compares a file's people with them, who share none)."""

    keys: dict[UUID, set[tuple[str, str]]] = defaultdict(set)
    for pid, given, surname in await db.execute(
        select(PersonName.person_id, PersonName.given, PersonName.surname).where(
            PersonName.workspace_id == workspace_id
        )
    ):
        keys[pid] |= duplicates.name_keys([(given, surname)])
    years = await _birth_years(db, workspace_id)
    return [
        duplicates.Candidate(
            id=pid, keys=frozenset(found), birth_year=years.get(pid), parents=frozenset()
        )
        for pid, found in keys.items()
        if found
    ]


async def _birth_years(
    db: AsyncSession, workspace_id: UUID, people: set[UUID] | None = None
) -> dict:
    """The year of each person's preferred birth (its first year), when dated (of
    ``people``, or of everyone)."""

    statement = (
        select(EventParticipant.person_id, Event.date_start_year, Event.date_earliest)
        .join(
            Event,
            (Event.id == EventParticipant.event_id)
            & (Event.workspace_id == EventParticipant.workspace_id),
        )
        .where(
            EventParticipant.workspace_id == workspace_id,
            EventParticipant.person_id.is_not(None),
            EventParticipant.role == "principal",
            EventParticipant.preferred.is_(True),
            Event.type == "birth",
        )
    )
    if people is not None:
        statement = statement.where(EventParticipant.person_id.in_(people))
    found: dict[UUID, int] = {}
    for pid, start_year, earliest in await db.execute(statement):
        year = start_year if start_year is not None else (earliest.year if earliest else None)
        if year is not None:
            found[pid] = year
    return found
