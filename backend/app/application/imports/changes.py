"""Whether an import is still untouched, and so can be undone (Misaka 19173/19175).

Undo is for the moment right after an import, when the file turns out to be the wrong
one. It stays only while nobody has touched what the import made:

- none of its people, families, events, places, sources, repositories or media changed
  (their ``updated_at``; a person's moves with its names too);
- nothing was added on them by hand: an event, a citation, a photo, a partner or a
  child linked in (each read from the added row, so it holds whichever command wrote it);
- none of its people or families took part in a merge;
- no later record points at its places, sources, repositories or media (another
  import's events at a place it created, a citation of its source, a new sub-place);
- none of its people is someone's Home person.

The import's own rows are told from anyone else's by time. Its run writes every row with
one stamp (``Writer.stamp``, ``result["written_at"]``) as both ``created_at`` and
``updated_at``: a row created at another time was added by someone else, even while the
run was still writing, and a row whose ``updated_at`` moved off its ``created_at`` was
edited. An import written before the stamp compares with the time it finished instead.
Photos the import's own missing files became (``missing.attach_files``, recorded under
the import) count as the import's.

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


# ``gedcom_records``' part of a record's own row. Other parts: a place the import only
# gave coordinates to (``part_id = import_id``), the lines of a person or family merged
# into this one (``part_id`` = the merged id, ``people.merge.Merger.carry_kept``).
NO_PART = UUID(int=0)


def made(job_id: UUID, kind: str) -> Select:
    """The ids of the records of ``kind`` the import made: its own rows only."""

    return select(GedcomRecord.record_id).where(
        GedcomRecord.import_id == job_id,
        GedcomRecord.kind == kind,
        GedcomRecord.part_id == NO_PART,
    )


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


class _Clock:
    """When a row was written, against the import's run."""

    def __init__(self, job: GedcomImport) -> None:
        written = (job.result or {}).get("written_at")
        self.stamp = datetime.fromisoformat(written) if written else None
        self.since = job.finished_at or job.updated_at

    def later(self, column):
        """Written by someone else than the run (for an older import: after it finished)."""

        return column != self.stamp if self.stamp is not None else column > self.since

    def edited(self, model):
        """A row changed after it was written. (An older import: changed since it
        finished, and not a row a data migration wrote under it later, nobody editing it
        since, as 0011's split family: those have ``updated_at = created_at``.)"""

        if self.stamp is not None:
            return model.updated_at != model.created_at
        return (model.updated_at > self.since) & (model.updated_at > model.created_at)


async def _ids(db: AsyncSession, statement: Select) -> set[UUID]:
    return {value for value in (await db.execute(statement)).scalars() if value is not None}


async def changes_since(db: AsyncSession, job: GedcomImport) -> dict[str, int]:
    """How many of the import's records were changed, added to, merged or made Home
    by anyone else than its run, by kind (``KINDS``)."""

    clock, job_id, workspace_id = _Clock(job), job.id, job.workspace_id
    people, families = made(job_id, "person"), made(job_id, "family")
    events, places = made_events(job_id), made(job_id, "place")
    sources, repositories, media = (
        made(job_id, "source"),
        made(job_id, "repository"),
        made(job_id, "media"),
    )
    own = {"workspace_id": workspace_id}

    def changed(model, ids: Select) -> Select:
        return select(model.id).filter_by(**own).where(model.id.in_(ids), clock.edited(model))

    new_events = select(Event.id).filter_by(**own).where(clock.later(Event.created_at))
    cited = select(Citation).filter_by(**own).where(clock.later(Citation.updated_at)).subquery()
    # Photos added by hand: not of the import's own media (its missing files attached).
    linked = (
        select(MediaLink)
        .filter_by(**own)
        .where(clock.later(MediaLink.created_at), MediaLink.media_id.not_in(media))
        .subquery()
    )
    portraits = (
        select(Portrait)
        .filter_by(**own)
        .where(clock.later(Portrait.created_at), Portrait.media_id.not_in(media))
        .subquery()
    )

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
    touched["event"] |= await _ids(db, changed(Event, events).where(~clock.later(Event.created_at)))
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
            .where(
                model.place_id.in_(places),
                clock.later(model.created_at),
                model.id.not_in(media) if model is Media else model.id.is_not(None),
            ),
        )
    touched["place"] |= await _ids(
        db,
        select(PlaceParent.parent_id).where(
            PlaceParent.parent_id.in_(places),
            PlaceParent.place_id.not_in(places),
            PlaceParent.place_id.in_(
                select(Place.id).filter_by(**own).where(clock.later(Place.created_at))
            ),
        ),
    )

    touched["source"] |= await _ids(db, changed(Source, sources))
    touched["source"] |= await _ids(
        db,
        select(Citation.source_id)
        .filter_by(**own)
        .where(Citation.source_id.in_(sources), clock.later(Citation.created_at)),
    )
    touched["source"] |= await _ids(
        db, select(linked.c.source_id).where(linked.c.source_id.in_(sources))
    )
    touched["repository"] |= await _ids(db, changed(Repository, repositories))
    touched["repository"] |= await _ids(
        db,
        select(Source.repository_id)
        .filter_by(**own)
        .where(Source.repository_id.in_(repositories), clock.later(Source.created_at)),
    )
    touched["media"] |= await _ids(db, changed(Media, media))
    # Its media shown with someone else's record or portrait.
    for column, targets in (
        (MediaLink.person_id, people),
        (MediaLink.family_id, families),
        (MediaLink.event_id, events),
        (MediaLink.source_id, sources),
    ):
        touched["media"] |= await _ids(
            db,
            select(MediaLink.media_id)
            .filter_by(**own)
            .where(MediaLink.media_id.in_(media), column.is_not(None), column.not_in(targets)),
        )
    touched["media"] |= await _ids(
        db,
        select(Portrait.media_id)
        .filter_by(**own)
        .where(Portrait.media_id.in_(media), Portrait.person_id.not_in(people)),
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
