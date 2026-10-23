"""Whether an import is still untouched, and so can be undone (Misaka 19173/19175).

Undo is for the moment right after an import, when the file turns out to be the wrong
one. It stays only while nobody has touched what the import made since it finished:

- none of its people, families, events, places, sources, repositories or media changed
  (their ``updated_at``; a person's moves with its names too);
- nothing was added on them by hand: an event, a citation, a photo, a partner or a
  child linked in (each read from the added row, so it holds whichever command wrote it);
- none of its people or families took part in a merge;
- no later record points at its places, sources, repositories or media (another
  import's events at a place it created, a citation of its source, a new sub-place);
- none of its people is someone's Home person.

The answer counts the import's records touched, by kind; all zero is untouched.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import (
    Citation,
    Event,
    EventParticipant,
    Family,
    FamilyChild,
    GedcomImport,
    GedcomRecord,
    HomePerson,
    Media,
    MediaLink,
    MergedRecord,
    Person,
    PersonName,
    Place,
    PlaceParent,
    Portrait,
    Repository,
    Source,
)

KINDS = ("person", "family", "event", "place", "source", "repository", "media", "merged", "home")


def made(job_id: UUID, kind: str) -> Select:
    """The ids of the records of ``kind`` the import made (for places: created, not
    only given coordinates; those rows carry ``part_id = import_id``)."""

    statement = select(GedcomRecord.record_id).where(
        GedcomRecord.import_id == job_id, GedcomRecord.kind == kind
    )
    if kind == "place":
        statement = statement.where(GedcomRecord.part_id != GedcomRecord.import_id)
    return statement


def made_events(job_id: UUID) -> Select:
    """The import's events: those it wrote lines down for, and those of its people and
    families (the undo removes an event with its last principal)."""

    people, families = made(job_id, "person"), made(job_id, "family")
    return select(EventParticipant.event_id).where(
        or_(
            EventParticipant.event_id.in_(made(job_id, "event")),
            EventParticipant.person_id.in_(people),
            EventParticipant.family_id.in_(families),
        )
    )


def _since(job: GedcomImport) -> datetime:
    return job.finished_at or job.updated_at


async def _ids(db: AsyncSession, statement: Select) -> set[UUID]:
    return {value for value in (await db.execute(statement)).scalars() if value is not None}


async def changes_since(db: AsyncSession, job: GedcomImport) -> dict[str, int]:
    """How many of the import's records were changed, added to, merged or made Home
    since it finished, by kind (``KINDS``)."""

    since, job_id, workspace_id = _since(job), job.id, job.workspace_id
    people, families = made(job_id, "person"), made(job_id, "family")
    events, places = made_events(job_id), made(job_id, "place")
    sources, repositories, media = (
        made(job_id, "source"),
        made(job_id, "repository"),
        made(job_id, "media"),
    )
    own = {"workspace_id": workspace_id}

    def changed(model, ids: Select) -> Select:
        # A row a data migration wrote under the import later (0011's split family) and
        # nobody edited since has updated_at = created_at: still the import's own.
        return (
            select(model.id)
            .filter_by(**own)
            .where(model.id.in_(ids), model.updated_at > since, model.updated_at > model.created_at)
        )

    new_events = select(Event.id).filter_by(**own).where(Event.created_at > since)
    cited = select(Citation).filter_by(**own).where(Citation.updated_at > since).subquery()
    linked = select(MediaLink).filter_by(**own).where(MediaLink.created_at > since).subquery()
    portraits = select(Portrait).filter_by(**own).where(Portrait.created_at > since).subquery()

    touched: dict[str, set[UUID]] = {kind: set() for kind in KINDS}
    touched["person"] |= await _ids(db, changed(Person, people))
    # An event, a citation or a photo added on a person.
    touched["person"] |= await _ids(
        db,
        select(EventParticipant.person_id).where(
            EventParticipant.person_id.in_(people), EventParticipant.event_id.in_(new_events)
        ),
    )
    names = select(PersonName.id).where(PersonName.person_id.in_(people))
    for column in (cited.c.person_id, cited.c.child_id):
        touched["person"] |= await _ids(db, select(column).where(column.in_(people)))
    touched["person"] |= await _ids(
        db,
        select(PersonName.person_id).where(
            PersonName.id.in_(
                select(cited.c.person_name_id).where(cited.c.person_name_id.in_(names))
            )
        ),
    )
    for subquery in (linked, portraits):
        touched["person"] |= await _ids(
            db, select(subquery.c.person_id).where(subquery.c.person_id.in_(people))
        )
    # An import links only its own people: any other family one of them is in was
    # linked by hand (as a partner or a child), and so was anyone else in its families.
    for column in (Family.partner1_id, Family.partner2_id):
        touched["person"] |= await _ids(
            db,
            select(column).filter_by(**own).where(column.in_(people), Family.id.not_in(families)),
        )
        touched["family"] |= await _ids(
            db,
            select(Family.id)
            .filter_by(**own)
            .where(Family.id.in_(families), column.is_not(None), column.not_in(people)),
        )
    touched["person"] |= await _ids(
        db,
        select(FamilyChild.child_id).where(
            FamilyChild.child_id.in_(people), FamilyChild.family_id.not_in(families)
        ),
    )
    touched["family"] |= await _ids(
        db,
        select(FamilyChild.family_id).where(
            FamilyChild.family_id.in_(families), FamilyChild.child_id.not_in(people)
        ),
    )
    touched["home"] = await _ids(
        db, select(HomePerson.person_id).filter_by(**own).where(HomePerson.person_id.in_(people))
    )

    touched["family"] |= await _ids(db, changed(Family, families))
    touched["family"] |= await _ids(
        db,
        select(EventParticipant.family_id).where(
            EventParticipant.family_id.in_(families), EventParticipant.event_id.in_(new_events)
        ),
    )
    touched["family"] |= await _ids(
        db, select(cited.c.family_id).where(cited.c.family_id.in_(families))
    )
    touched["family"] |= await _ids(
        db, select(linked.c.family_id).where(linked.c.family_id.in_(families))
    )

    # The import's own events (an event added later counts on its people above).
    touched["event"] |= await _ids(db, changed(Event, events).where(Event.created_at <= since))
    touched["event"] |= await _ids(
        db,
        select(EventParticipant.event_id).where(
            EventParticipant.event_id.in_(events),
            EventParticipant.event_id.not_in(new_events),
            # (NULL NOT IN an empty list is true: the column is checked to be set.)
            or_(
                EventParticipant.person_id.is_not(None) & EventParticipant.person_id.not_in(people),
                EventParticipant.family_id.is_not(None)
                & EventParticipant.family_id.not_in(families),
            ),
        ),
    )
    for subquery in (cited, linked):
        touched["event"] |= await _ids(
            db,
            select(subquery.c.event_id).where(
                subquery.c.event_id.in_(events), subquery.c.event_id.not_in(new_events)
            ),
        )

    touched["place"] |= await _ids(db, changed(Place, places))
    for model in (Event, Source, Media):
        touched["place"] |= await _ids(
            db,
            select(model.place_id)
            .filter_by(**own)
            .where(model.place_id.in_(places), model.created_at > since),
        )
    touched["place"] |= await _ids(
        db,
        select(PlaceParent.parent_id).where(
            PlaceParent.parent_id.in_(places),
            PlaceParent.place_id.in_(
                select(Place.id).filter_by(**own).where(Place.created_at > since)
            ),
        ),
    )

    touched["source"] |= await _ids(db, changed(Source, sources))
    touched["source"] |= await _ids(
        db,
        select(Citation.source_id)
        .filter_by(**own)
        .where(Citation.source_id.in_(sources), Citation.created_at > since),
    )
    touched["source"] |= await _ids(
        db, select(linked.c.source_id).where(linked.c.source_id.in_(sources))
    )
    touched["repository"] |= await _ids(db, changed(Repository, repositories))
    touched["repository"] |= await _ids(
        db,
        select(Source.repository_id)
        .filter_by(**own)
        .where(Source.repository_id.in_(repositories), Source.created_at > since),
    )
    touched["media"] |= await _ids(db, changed(Media, media))
    touched["media"] |= await _ids(
        db, select(linked.c.media_id).where(linked.c.media_id.in_(media))
    )
    touched["media"] |= await _ids(
        db, select(portraits.c.media_id).where(portraits.c.media_id.in_(media))
    )

    # Another import's records naming one of its records (it reused a place or gave it
    # coordinates).
    for kind in ("place", "source", "repository", "media"):
        touched[kind] |= await _ids(
            db,
            select(GedcomRecord.record_id).where(
                GedcomRecord.workspace_id == workspace_id,
                GedcomRecord.kind == kind,
                GedcomRecord.import_id != job_id,
                GedcomRecord.record_id.in_(made(job_id, kind)),
            ),
        )

    # A merge with one of its people or families (``imports``: what the merged one
    # came from, should its rows have moved to the survivor).
    for from_id, imports in await db.execute(
        select(MergedRecord.from_id, MergedRecord.imports).where(
            MergedRecord.workspace_id == workspace_id
        )
    ):
        if str(job_id) in (imports or []):
            touched["merged"].add(from_id)
    merged = people.union(families)
    touched["merged"] |= await _ids(
        db,
        select(MergedRecord.from_id).where(
            MergedRecord.workspace_id == workspace_id,
            or_(MergedRecord.from_id.in_(merged), MergedRecord.to_id.in_(merged)),
        ),
    )
    return {kind: len(ids) for kind, ids in touched.items()}


def is_untouched(changes: dict[str, int]) -> bool:
    return not any(changes.values())


__all__ = ["KINDS", "changes_since", "is_untouched", "made", "made_events"]
