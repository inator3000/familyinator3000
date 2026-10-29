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

The answer counts the import's records touched, by kind; all zero is untouched. The
import history asks for all its imports at once (``changes_since_many``): the same
statements, however many imports it lists (audit 2 B-P3).
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, and_, or_, select, union
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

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


class _Clocks:
    """Each import's clock, as conditions on the row's import (``job``, a column)."""

    def __init__(self, jobs: list[GedcomImport]) -> None:
        self.clocks = [(job.id, _Clock(job)) for job in jobs]

    def later(self, job, column):
        return or_(*(and_(job == job_id, clock.later(column)) for job_id, clock in self.clocks))

    def edited(self, job, model):
        return or_(*(and_(job == job_id, clock.edited(model)) for job_id, clock in self.clocks))


async def changes_since(db: AsyncSession, job: GedcomImport) -> dict[str, int]:
    """How many of the import's records were changed, added to, merged or made Home
    by anyone else than its run, by kind (``KINDS``)."""

    return (await changes_since_many(db, [job]))[job.id]


async def changes_since_many(
    db: AsyncSession, jobs: list[GedcomImport]
) -> dict[UUID, dict[str, int]]:
    """``changes_since`` of each of the archive's ``jobs``, by import: the same statements
    answer for all of them at once, however many (the import history lists 50)."""

    if not jobs:
        return {}
    workspace_id = jobs[0].workspace_id
    assert all(job.workspace_id == workspace_id for job in jobs)
    ids = [job.id for job in jobs]
    clock = _Clocks(jobs)
    touched: dict[UUID, dict[str, set[UUID]]] = {
        job.id: {kind: set() for kind in KINDS} for job in jobs
    }

    def mine(kind: str):
        """The listed imports' own records of ``kind``: (job_id, id)."""

        return (
            select(GedcomRecord.import_id.label("job_id"), GedcomRecord.record_id.label("id"))
            .where(
                GedcomRecord.import_id.in_(ids),
                GedcomRecord.kind == kind,
                GedcomRecord.part_id == NO_PART,
            )
            .subquery()
        )

    def own(kind: str, job, record):
        """``record`` is one of ``job``'s own records of ``kind``."""

        made_ = aliased(GedcomRecord)
        return (
            select(made_.record_id)
            .where(
                made_.import_id == job,
                made_.kind == kind,
                made_.part_id == NO_PART,
                made_.record_id == record,
            )
            .exists()
        )

    def events():
        """Each import's events (``made_events``): (job_id, id)."""

        own_events, people, families = mine("event"), mine("person"), mine("family")
        by_event, by_person, by_family = (aliased(EventParticipant) for _ in range(3))
        return union(
            select(own_events.c.job_id, by_event.event_id.label("id")).join(
                by_event, by_event.event_id == own_events.c.id
            ),
            select(people.c.job_id, by_person.event_id).join(
                by_person, by_person.person_id == people.c.id
            ),
            select(families.c.job_id, by_family.event_id).join(
                by_family, by_family.family_id == families.c.id
            ),
        ).subquery()

    def own_event(job, record):
        made_ = events()
        return select(made_.c.id).where(made_.c.job_id == job, made_.c.id == record).exists()

    async def add(kind: str, statement) -> None:
        for job_id, record_id in await db.execute(statement):
            if record_id is not None:
                touched[job_id][kind].add(record_id)

    def changed(model, kind: str):
        made_ = mine(kind)
        return (
            select(made_.c.job_id, model.id)
            .join(model, model.id == made_.c.id)
            .where(model.workspace_id == workspace_id, clock.edited(made_.c.job_id, model))
        )

    # -- people: changed, or given an event, a citation, a photo, a partner or a child
    await add("person", changed(Person, "person"))
    people = mine("person")
    await add(
        "person",
        select(people.c.job_id, EventParticipant.person_id)
        .join(EventParticipant, EventParticipant.person_id == people.c.id)
        .join(Event, Event.id == EventParticipant.event_id)
        .where(Event.workspace_id == workspace_id, clock.later(people.c.job_id, Event.created_at)),
    )
    for column in (Citation.person_id, Citation.child_id):
        people = mine("person")
        await add(
            "person",
            select(people.c.job_id, column)
            .join(Citation, column == people.c.id)
            .where(
                Citation.workspace_id == workspace_id,
                clock.later(people.c.job_id, Citation.updated_at),
            ),
        )
    people = mine("person")
    await add(
        "person",
        select(people.c.job_id, PersonName.person_id)
        .join(PersonName, PersonName.person_id == people.c.id)
        .join(Citation, Citation.person_name_id == PersonName.id)
        .where(
            Citation.workspace_id == workspace_id,
            clock.later(people.c.job_id, Citation.updated_at),
        ),
    )
    # Photos added by hand: not of the import's own media (its missing files attached).
    for model in (MediaLink, Portrait):
        people = mine("person")
        await add(
            "person",
            select(people.c.job_id, model.person_id)
            .join(model, model.person_id == people.c.id)
            .where(
                model.workspace_id == workspace_id,
                clock.later(people.c.job_id, model.created_at),
                ~own("media", people.c.job_id, model.media_id),
            ),
        )
    # An import links only its own people: any other family one of them is in was
    # linked by hand (as a partner or a child), and so was anyone else in its families.
    for column in (Family.partner1_id, Family.partner2_id):
        people, families = mine("person"), mine("family")
        await add(
            "person",
            select(people.c.job_id, column)
            .join(Family, column == people.c.id)
            .where(Family.workspace_id == workspace_id, ~own("family", people.c.job_id, Family.id)),
        )
        await add(
            "family",
            select(families.c.job_id, Family.id)
            .join(Family, Family.id == families.c.id)
            .where(
                Family.workspace_id == workspace_id,
                column.is_not(None),
                ~own("person", families.c.job_id, column),
            ),
        )
    people, families = mine("person"), mine("family")
    await add(
        "person",
        select(people.c.job_id, FamilyChild.child_id)
        .join(FamilyChild, FamilyChild.child_id == people.c.id)
        .where(~own("family", people.c.job_id, FamilyChild.family_id)),
    )
    await add(
        "family",
        select(families.c.job_id, FamilyChild.family_id)
        .join(FamilyChild, FamilyChild.family_id == families.c.id)
        .where(~own("person", families.c.job_id, FamilyChild.child_id)),
    )
    people = mine("person")
    await add(
        "home",
        select(people.c.job_id, HomePerson.person_id)
        .join(HomePerson, HomePerson.person_id == people.c.id)
        .where(HomePerson.workspace_id == workspace_id),
    )

    # -- families: changed, or given an event, a citation or a photo
    await add("family", changed(Family, "family"))
    families = mine("family")
    await add(
        "family",
        select(families.c.job_id, EventParticipant.family_id)
        .join(EventParticipant, EventParticipant.family_id == families.c.id)
        .join(Event, Event.id == EventParticipant.event_id)
        .where(
            Event.workspace_id == workspace_id,
            clock.later(families.c.job_id, Event.created_at),
        ),
    )
    families = mine("family")
    await add(
        "family",
        select(families.c.job_id, Citation.family_id)
        .join(Citation, Citation.family_id == families.c.id)
        .where(
            Citation.workspace_id == workspace_id,
            clock.later(families.c.job_id, Citation.updated_at),
        ),
    )
    families = mine("family")
    await add(
        "family",
        select(families.c.job_id, MediaLink.family_id)
        .join(MediaLink, MediaLink.family_id == families.c.id)
        .where(
            MediaLink.workspace_id == workspace_id,
            clock.later(families.c.job_id, MediaLink.created_at),
            ~own("media", families.c.job_id, MediaLink.media_id),
        ),
    )

    # -- the import's own events (an event added later counts on its people above)
    made_events_ = events()
    await add(
        "event",
        select(made_events_.c.job_id, Event.id)
        .join(Event, Event.id == made_events_.c.id)
        .where(
            Event.workspace_id == workspace_id,
            clock.edited(made_events_.c.job_id, Event),
            ~clock.later(made_events_.c.job_id, Event.created_at),
        ),
    )
    made_events_ = events()
    job = made_events_.c.job_id
    await add(
        "event",
        select(job, EventParticipant.event_id)
        .join(EventParticipant, EventParticipant.event_id == made_events_.c.id)
        .join(Event, Event.id == EventParticipant.event_id)
        .where(
            ~clock.later(job, Event.created_at),
            or_(
                EventParticipant.person_id.is_not(None)
                & ~own("person", job, EventParticipant.person_id),
                EventParticipant.family_id.is_not(None)
                & ~own("family", job, EventParticipant.family_id),
            ),
        ),
    )
    for model, when in ((Citation, Citation.updated_at), (MediaLink, MediaLink.created_at)):
        made_events_ = events()
        job = made_events_.c.job_id
        statement = (
            select(job, model.event_id)
            .join(model, model.event_id == made_events_.c.id)
            .join(Event, Event.id == model.event_id)
            .where(
                model.workspace_id == workspace_id,
                clock.later(job, when),
                ~clock.later(job, Event.created_at),
            )
        )
        if model is MediaLink:
            statement = statement.where(~own("media", job, MediaLink.media_id))
        await add("event", statement)

    # -- places: changed, used by a later record, or given a new sub-place
    await add("place", changed(Place, "place"))
    for model in (Event, Source, Media):
        places = mine("place")
        statement = (
            select(places.c.job_id, model.place_id)
            .join(model, model.place_id == places.c.id)
            .where(
                model.workspace_id == workspace_id,
                clock.later(places.c.job_id, model.created_at),
            )
        )
        if model is Media:
            statement = statement.where(~own("media", places.c.job_id, Media.id))
        await add("place", statement)
    places, inner = mine("place"), aliased(Place)
    await add(
        "place",
        select(places.c.job_id, PlaceParent.parent_id)
        .join(PlaceParent, PlaceParent.parent_id == places.c.id)
        .join(inner, inner.id == PlaceParent.place_id)
        .where(
            inner.workspace_id == workspace_id,
            clock.later(places.c.job_id, inner.created_at),
            ~own("place", places.c.job_id, PlaceParent.place_id),
        ),
    )

    # -- sources, repositories, media
    await add("source", changed(Source, "source"))
    sources = mine("source")
    await add(
        "source",
        select(sources.c.job_id, Citation.source_id)
        .join(Citation, Citation.source_id == sources.c.id)
        .where(
            Citation.workspace_id == workspace_id,
            clock.later(sources.c.job_id, Citation.created_at),
        ),
    )
    sources = mine("source")
    await add(
        "source",
        select(sources.c.job_id, MediaLink.source_id)
        .join(MediaLink, MediaLink.source_id == sources.c.id)
        .where(
            MediaLink.workspace_id == workspace_id,
            clock.later(sources.c.job_id, MediaLink.created_at),
            ~own("media", sources.c.job_id, MediaLink.media_id),
        ),
    )
    await add("repository", changed(Repository, "repository"))
    repositories = mine("repository")
    await add(
        "repository",
        select(repositories.c.job_id, Source.repository_id)
        .join(Source, Source.repository_id == repositories.c.id)
        .where(
            Source.workspace_id == workspace_id,
            clock.later(repositories.c.job_id, Source.created_at),
        ),
    )
    await add("media", changed(Media, "media"))
    # Its media shown with someone else's record or portrait.
    for column, kind in (
        (MediaLink.person_id, "person"),
        (MediaLink.family_id, "family"),
        (MediaLink.event_id, "event"),
        (MediaLink.source_id, "source"),
    ):
        media = mine("media")
        target = (
            own_event(media.c.job_id, column)
            if kind == "event"
            else own(kind, media.c.job_id, column)
        )
        await add(
            "media",
            select(media.c.job_id, MediaLink.media_id)
            .join(MediaLink, MediaLink.media_id == media.c.id)
            .where(MediaLink.workspace_id == workspace_id, column.is_not(None), ~target),
        )
    media = mine("media")
    await add(
        "media",
        select(media.c.job_id, Portrait.media_id)
        .join(Portrait, Portrait.media_id == media.c.id)
        .where(
            Portrait.workspace_id == workspace_id,
            ~own("person", media.c.job_id, Portrait.person_id),
        ),
    )

    # Another import's records naming one of its records (it reused a place or gave it
    # coordinates).
    for kind in ("place", "source", "repository", "media"):
        made_, other = mine(kind), aliased(GedcomRecord)
        await add(
            kind,
            select(made_.c.job_id, other.record_id)
            .join(other, other.record_id == made_.c.id)
            .where(
                other.workspace_id == workspace_id,
                other.kind == kind,
                other.import_id != made_.c.job_id,
            ),
        )

    # A merge with one of its people or families (``imports``: what the merged one
    # came from, should its rows have moved to the survivor).
    for from_id, imports in await db.execute(
        select(MergedRecord.from_id, MergedRecord.imports).where(
            MergedRecord.workspace_id == workspace_id
        )
    ):
        for job_id in ids:
            if str(job_id) in (imports or []):
                touched[job_id]["merged"].add(from_id)
    for kind in ("person", "family"):
        made_ = mine(kind)
        await add(
            "merged",
            select(made_.c.job_id, MergedRecord.from_id)
            .join(
                MergedRecord,
                or_(MergedRecord.from_id == made_.c.id, MergedRecord.to_id == made_.c.id),
            )
            .where(MergedRecord.workspace_id == workspace_id),
        )
    return {
        job_id: {kind: len(found) for kind, found in kinds.items()}
        for job_id, kinds in touched.items()
    }


def is_untouched(changes: dict[str, int]) -> bool:
    return not any(changes.values())


__all__ = ["KINDS", "changes_since", "changes_since_many", "is_untouched", "made", "made_events"]
