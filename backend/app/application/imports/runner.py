"""The background runs of GEDCOM imports and of their undo.

The worker claims a queued job through the kit's ``LeaseQueue``. An import
writes in chunks (``writer``): each commits with the progress and extends
the lease in that same transaction, so a worker that lost its lease commits
nothing, and the next claim carries on after the last committed chunk. A
cancel is seen at the next chunk: the run stops and removes what it wrote.

Undo deletes, in one transaction, everything the import created (people,
families, events, sources, repositories, places nobody else uses, media,
the missing-media entries), then the media files once that has committed.
Records someone made after the import keep working: a family of their own
loses the imported partner, a source or place they use stays. A person or a
family of the import that someone else's record was merged into stays too,
without the names, events and citations the import gave it (a merge writes
them down as the import's, ``part_id = import_id``, wherever they moved) unless
another live import brought the same.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from uuid import UUID

import anyio
from inator_backend_kit import bind_audit_context
from inator_backend_kit.errors import ApplicationError, InsufficientStorageError
from inator_backend_kit.leases import Lease, LeaseQueue, exponential_backoff
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import store
from app.application.imports import package as packages
from app.application.imports.writer import Cancelled, Writer
from app.application.media.cleanup import remove_stored
from app.domain.gedcom.lines import GedcomError
from app.ports.files import FileLimits, FileStore
from app.ports.imports import ImportArchives, ImportLimits
from db.models import (
    Citation,
    Event,
    EventParticipant,
    Family,
    GedcomImport,
    GedcomRecord,
    Media,
    MediaLink,
    MergedRecord,
    MissingMedia,
    Person,
    PersonName,
    Place,
    PlaceParent,
    Portrait,
    Repository,
    Source,
    utc_now,
)

LOGGER = logging.getLogger(__name__)

LEASE_SECONDS = 300
MAX_ATTEMPTS = 3
# Ids per statement (PostgreSQL takes at most 32 767 parameters).
ID_BATCH = 1000

QUEUE = LeaseQueue(
    GedcomImport,
    lease_seconds=LEASE_SECONDS,
    max_attempts=MAX_ATTEMPTS,
    backoff=exponential_backoff(5.0, 300.0),
)

SessionFactory = Callable[[], AsyncSession]


class LeaseLost(Exception):
    """Another worker holds the job now; this one stops without committing."""


async def run_next(
    session_factory: SessionFactory,
    archives: ImportArchives,
    store_: FileStore,
    file_limits: FileLimits,
    import_limits: ImportLimits,
) -> bool:
    """Claim one queued job and run it to its end; False when none waits."""

    async with session_factory() as db:
        leases = await QUEUE.claim(db, limit=1)
        if not leases:
            await db.rollback()
            return False
        lease = leases[0]
        row = lease.row._mapping
        job_id, workspace_id, job_kind = row["id"], row["workspace_id"], row["job"]
        actor_id = row["updated_by_id"] or row["created_by_id"]
        job = await db.get(GedcomImport, job_id)
        assert job is not None
        job.status = "running" if job_kind == "import" else "undoing"
        await db.commit()
    try:
        if job_kind == "undo":
            await _undo_job(session_factory, lease, job_id, workspace_id, actor_id, store_)
            await anyio.to_thread.run_sync(archives.remove, workspace_id, job_id)
        else:
            lease = await _import_job(
                session_factory,
                lease,
                job_id,
                workspace_id,
                actor_id,
                archives,
                store_,
                file_limits,
                import_limits,
            )
    except LeaseLost:
        LOGGER.warning("An import lost its lease to another worker import_id=%s", job_id)
        return True
    except Exception as error:
        await _failed(session_factory, lease, job_id, error)
        return True
    return True


async def _failed(session_factory: SessionFactory, lease: Lease, job_id: UUID, error: Exception):
    # A file that cannot be read will not read on the next attempt either;
    # anything else (the database, a full disk) may pass.
    permanent = isinstance(error, (ApplicationError, OSError, GedcomError)) and not isinstance(
        error, InsufficientStorageError
    )
    if isinstance(error, (ApplicationError, GedcomError)):
        message = str(getattr(error, "message", None) or error)
    elif isinstance(error, FileNotFoundError):
        message = "The uploaded file is gone; upload it again"
    else:
        message = "The import stopped on an unexpected error"
    LOGGER.warning(
        "An import attempt failed import_id=%s attempt=%s permanent=%s",
        job_id,
        lease.attempts,
        permanent,
        exc_info=not isinstance(error, (ApplicationError, GedcomError)),
    )
    closes = permanent or (lease.attempts or 0) >= MAX_ATTEMPTS
    async with session_factory() as db:
        job = await db.get(GedcomImport, job_id)
        retry_status = "queued"
        final = "failed"
        if job is not None and job.job == "undo":
            # An undo that cannot finish leaves the import as it was.
            final = (job.result or {}).get("undo_from", "done")
            retry_status = "undoing"
        await QUEUE.fail(
            db,
            lease,
            error=message,
            retry=not permanent,
            values={"status": final, "finished_at": utc_now()}
            if closes
            else {"status": retry_status},
        )
        await db.commit()


async def _import_job(
    session_factory: SessionFactory,
    lease: Lease,
    job_id: UUID,
    workspace_id: UUID,
    actor_id: UUID | None,
    archives: ImportArchives,
    store_: FileStore,
    file_limits: FileLimits,
    import_limits: ImportLimits,
) -> Lease:
    async with session_factory() as db:
        job = await db.get(GedcomImport, job_id)
        assert job is not None
        override, done, result = job.encoding, job.done, dict(job.result or {})
        await db.rollback()
    # The parsed file is held until the import ends: so is the slot that
    # bounds how many parsed files one process holds.
    async with packages.read_slot():
        return await _import_run(
            session_factory,
            lease,
            job_id,
            workspace_id,
            actor_id,
            archives,
            store_,
            file_limits,
            import_limits,
            override,
            done,
            result,
        )


async def _import_run(
    session_factory: SessionFactory,
    lease: Lease,
    job_id: UUID,
    workspace_id: UUID,
    actor_id: UUID | None,
    archives: ImportArchives,
    store_: FileStore,
    file_limits: FileLimits,
    import_limits: ImportLimits,
    override: str | None,
    done: int,
    result: dict,
) -> Lease:
    path = archives.path(workspace_id, job_id)
    read = await anyio.to_thread.run_sync(
        packages.read, path, override, packages.limits_from(import_limits)
    )
    state = {"lease": lease, "done": done}

    async def progress(db: AsyncSession, units: int) -> None:
        state["done"] += units
        row = await db.get(GedcomImport, job_id)
        assert row is not None
        await db.refresh(row, ["cancel_requested"])
        if row.cancel_requested:
            raise Cancelled
        row.done = state["done"]
        row.result = dict(writer.result)
        await db.flush()
        extended = await QUEUE.extend(db, state["lease"])
        if extended is None:
            raise LeaseLost
        state["lease"] = extended

    def session() -> AsyncSession:
        db = session_factory()
        if actor_id is not None:
            bind_audit_context(db, actor_id=actor_id, workspace_id=workspace_id)
        return db

    writer = Writer(
        session_factory=session,
        import_id=job_id,
        workspace_id=workspace_id,
        actor_id=actor_id,
        read=read,
        store=store_,
        file_limits=file_limits,
        progress=progress,
        result=result,
    )
    try:
        try:
            await writer.run(done)
            await _finish(session_factory, state["lease"], job_id, writer, read)
        except Cancelled:
            await _undo(
                session_factory,
                job_id,
                workspace_id,
                store_,
                lease=state["lease"],
                values={"status": "cancelled", "done": 0},
            )
            await anyio.to_thread.run_sync(archives.remove, workspace_id, job_id)
            return state["lease"]
    finally:
        read.package.close()
    await anyio.to_thread.run_sync(archives.remove, workspace_id, job_id)
    return state["lease"]


async def _finish(
    session_factory: SessionFactory, lease: Lease, job_id: UUID, writer: Writer, read
) -> None:
    """Close a written import as ``done``, unless a cancel arrived after its
    last chunk: then ``Cancelled`` (and the caller removes what it wrote)."""

    report = read.archive.report
    result = dict(writer.result)
    result["warnings_during_import"] = {
        code: count
        for code, count in report.counts.items()
        if code in ("participant_skipped", "portrait_failed")
    }
    result.pop("media_refused", None)
    async with session_factory() as db:
        job = await db.get(GedcomImport, job_id)
        assert job is not None
        await db.refresh(job, ["cancel_requested"])
        if job.cancel_requested:
            await db.rollback()
            raise Cancelled
        job.result = result
        await db.flush()
        completed = await QUEUE.complete(
            db, lease, values={"status": "done", "finished_at": utc_now()}
        )
        if not completed:
            raise LeaseLost
        await db.commit()


async def _undo_job(
    session_factory: SessionFactory,
    lease: Lease,
    job_id: UUID,
    workspace_id: UUID,
    actor_id: UUID | None,
    store_: FileStore,
) -> None:
    await _undo(
        session_factory,
        job_id,
        workspace_id,
        store_,
        lease=lease,
        values={"status": "undone", "undone_at": utc_now(), "undone_by_id": actor_id},
    )


def _batches(ids: list[UUID]) -> list[list[UUID]]:
    return [ids[start : start + ID_BATCH] for start in range(0, len(ids), ID_BATCH)]


async def _ids(db: AsyncSession, job_id: UUID, kind: str, *, created: bool = False) -> list[UUID]:
    """The records of ``kind`` the import made. Place rows also name places it
    only gave coordinates to; ``created`` keeps the ones it made."""

    rows = await db.execute(
        select(GedcomRecord.record_id, GedcomRecord.data).where(
            GedcomRecord.import_id == job_id, GedcomRecord.kind == kind
        )
    )
    found = [record_id for record_id, data in rows if not created or (data or {}).get("created")]
    return list(dict.fromkeys(found))


async def _survivors(db: AsyncSession, job_id: UUID, kind: str, ids: list[UUID]) -> set[UUID]:
    """Those of the import's people (or families) that a record still in the archive and
    not from this import was merged into since (a member's own, or one of another import
    not undone): they stay."""

    own, found = set(ids), set()
    for batch in _batches(ids):
        rows = (
            await db.execute(
                select(MergedRecord.from_id, MergedRecord.to_id, MergedRecord.imports).where(
                    MergedRecord.kind == kind, MergedRecord.to_id.in_(batch)
                )
            )
        ).all()
        others = {
            UUID(import_id)
            for _from, _to, imports in rows
            for import_id in imports or []
            if UUID(import_id) != job_id
        }
        live = set()
        if others:
            live = set(
                (
                    await db.execute(
                        select(GedcomImport.id).where(
                            GedcomImport.id.in_(others),
                            GedcomImport.status.not_in(("undone", "cancelled")),
                        )
                    )
                ).scalars()
            )
        for from_id, to_id, imports in rows:
            if from_id in own:
                continue
            came_from = {UUID(import_id) for import_id in imports or []} - {job_id}
            if not imports or came_from & live:
                found.add(to_id)
    return found


async def _merged_marks(db: AsyncSession, job_id: UUID, kind: str) -> list[UUID]:
    """Names, events or citations of the import a merge moved (``part_id = import_id``)
    that no other import claims too: the undo removes them wherever they are."""

    marked = list(
        (
            await db.execute(
                select(GedcomRecord.record_id).where(
                    GedcomRecord.import_id == job_id,
                    GedcomRecord.kind == kind,
                    GedcomRecord.part_id == GedcomRecord.import_id,
                )
            )
        ).scalars()
    )
    claimed: set[UUID] = set()
    for batch in _batches(marked):
        claimed.update(
            (
                await db.execute(
                    select(GedcomRecord.record_id).where(
                        GedcomRecord.kind == kind,
                        GedcomRecord.record_id.in_(batch),
                        GedcomRecord.import_id != job_id,
                    )
                )
            ).scalars()
        )
    return [record_id for record_id in marked if record_id not in claimed]


async def _pass_on(
    db: AsyncSession, workspace_id: UUID, job_id: UUID, kind: str, kept: set[UUID]
) -> None:
    """A survivor the undo keeps belongs from now on to the other imports whose people
    (or families) were merged into it: undoing those removes it."""

    for batch in _batches(sorted(kept, key=str)):
        merged = (
            await db.execute(
                select(MergedRecord.from_id, MergedRecord.to_id).where(
                    MergedRecord.kind == kind, MergedRecord.to_id.in_(batch)
                )
            )
        ).all()
        for from_id, to_id in merged:
            owners = set(
                (
                    await db.execute(
                        select(GedcomRecord.import_id).where(
                            GedcomRecord.kind == kind,
                            GedcomRecord.record_id == from_id,
                            GedcomRecord.import_id != job_id,
                        )
                    )
                ).scalars()
            )
            for owner in owners:
                exists = (
                    await db.execute(
                        select(GedcomRecord.id).where(
                            GedcomRecord.kind == kind,
                            GedcomRecord.record_id == to_id,
                            GedcomRecord.part_id == owner,
                        )
                    )
                ).first()
                if exists is None:
                    db.add(
                        GedcomRecord(
                            workspace_id=workspace_id,
                            import_id=owner,
                            kind=kind,
                            record_id=to_id,
                            part_id=owner,
                            data={"merged": True},
                        )
                    )
    await db.flush()


async def _kept_and_gone(db: AsyncSession, job_id: UUID, kind: str) -> tuple[set, list[UUID]]:
    ids = await _ids(db, job_id, kind)
    kept = await _survivors(db, job_id, kind, ids)
    return kept, [record_id for record_id in ids if record_id not in kept]


async def _coordinates(db: AsyncSession, job_id: UUID) -> list[tuple[UUID, float, float]]:
    """Existing places the import gave coordinates to, with the values it set."""

    rows = await db.execute(
        select(GedcomRecord.record_id, GedcomRecord.data).where(
            GedcomRecord.import_id == job_id, GedcomRecord.kind == "place"
        )
    )
    found = []
    for record_id, data in rows:
        value = (data or {}).get("coordinates")
        if value and not data.get("created"):
            found.append((record_id, float(value[0]), float(value[1])))
    return found


async def undo_counts(db: AsyncSession, job_id: UUID) -> dict[str, int]:
    """What undoing the import would delete, as far as it still exists."""

    counts = {}
    kept_people, gone_people = await _kept_and_gone(db, job_id, "person")
    _kept_families, gone_families = await _kept_and_gone(db, job_id, "family")
    for kind, model in (
        ("person", Person),
        ("family", Family),
        ("event", Event),
        ("source", Source),
        ("repository", Repository),
        ("place", Place),
        ("media", Media),
    ):
        if kind == "person":
            ids = gone_people
        elif kind == "family":
            ids = gone_families
        else:
            ids = await _ids(db, job_id, kind, created=kind == "place")
        if kind == "event":
            # A merged event another import brought too stays.
            claimed = set(await _ids_marked(db, job_id, "event")) - set(
                await _merged_marks(db, job_id, "event")
            )
            ids = [record_id for record_id in ids if record_id not in claimed]
        total = 0
        for batch in _batches(ids):
            total += len(
                list((await db.execute(select(model.id).where(model.id.in_(batch)))).scalars())
            )
        counts[kind] = total
    counts["merged"] = len(kept_people)
    names = 0
    gone = set(gone_people)
    for batch in _batches(await _merged_marks(db, job_id, "name")):
        names += sum(
            person_id not in gone
            for person_id in (
                await db.execute(select(PersonName.person_id).where(PersonName.id.in_(batch)))
            ).scalars()
        )
    counts["name"] = names
    counts["missing_media"] = len(
        list(
            (
                await db.execute(select(MissingMedia.id).where(MissingMedia.import_id == job_id))
            ).scalars()
        )
    )
    return counts


async def _ids_marked(db: AsyncSession, job_id: UUID, kind: str) -> list[UUID]:
    # (Of these kinds; a place's coordinates row also has part_id = import_id.)
    rows = await db.execute(
        select(GedcomRecord.record_id).where(
            GedcomRecord.import_id == job_id,
            GedcomRecord.kind == kind,
            GedcomRecord.part_id == GedcomRecord.import_id,
        )
    )
    return list(rows.scalars())


async def _undo_merged(
    db: AsyncSession, workspace_id: UUID, job_id: UUID, kept_people: set[UUID]
) -> None:
    """What the import made that a merge moved goes wherever it is now; the people
    left keep their other names, in order."""

    def opts():
        return {"synchronize_session": False}

    for batch in _batches(await _merged_marks(db, job_id, "event")):
        await db.execute(
            delete(Event).where(Event.workspace_id == workspace_id, Event.id.in_(batch)),
            execution_options=opts(),
        )
    for batch in _batches(await _merged_marks(db, job_id, "citation")):
        await db.execute(
            delete(Citation).where(Citation.workspace_id == workspace_id, Citation.id.in_(batch)),
            execution_options=opts(),
        )
    renamed = set(kept_people)
    for batch in _batches(await _merged_marks(db, job_id, "name")):
        renamed.update(
            (
                await db.execute(select(PersonName.person_id).where(PersonName.id.in_(batch)))
            ).scalars()
        )
        await db.execute(
            delete(PersonName).where(
                PersonName.workspace_id == workspace_id, PersonName.id.in_(batch)
            ),
            execution_options=opts(),
        )
    names = await store.load_names(db, workspace_id, renamed)
    for rows in names.values():
        for position, row in enumerate(rows):
            row.position = position
    await db.flush()
    await store.touch_people(db, workspace_id, renamed)


async def _undo(
    session_factory: SessionFactory,
    job_id: UUID,
    workspace_id: UUID,
    store_: FileStore,
    *,
    lease: Lease,
    values: dict,
) -> None:
    """Delete what the import created and close the job with ``values``, in
    one transaction fenced by the lease; the media files after the commit.

    The lease is extended first: that holds the job's row, so no other
    worker claims it while the deletes run, and a lease already lost stops
    the undo before it deletes anything."""

    async with session_factory() as db:
        extended = await QUEUE.extend(db, lease)
        if extended is None:
            await db.rollback()
            raise LeaseLost
        lease = extended
        await store.lock_archive(db, workspace_id)
        counts = await undo_counts(db, job_id)
        kept_people, people = await _kept_and_gone(db, job_id, "person")
        kept_families, families = await _kept_and_gone(db, job_id, "family")
        events = await _ids(db, job_id, "event")
        sources = await _ids(db, job_id, "source")
        repositories = await _ids(db, job_id, "repository")
        places = await _ids(db, job_id, "place", created=True)
        coordinates = await _coordinates(db, job_id)
        media = await _ids(db, job_id, "media")
        kept: dict[str, int] = {}

        def opts():
            return {"synchronize_session": False}

        # Families: the import's own, then the imported partners leave others'.
        for batch in _batches(families):
            await store.delete_families(db, workspace_id, batch)
        touched: set[UUID] = set()
        for batch in _batches(people):
            for slot in ("partner1_id", "partner2_id"):
                column = getattr(Family, slot)
                found = list(
                    (
                        await db.execute(
                            select(Family.id).where(
                                Family.workspace_id == workspace_id, column.in_(batch)
                            )
                        )
                    ).scalars()
                )
                touched.update(found)
                if found:
                    await db.execute(
                        update(Family)
                        .where(Family.id.in_(found))
                        .values({slot: None, "pair_key": None}),
                        execution_options=opts(),
                    )
        await store.delete_empty_families(db, workspace_id, touched)
        # People: their names, links, citations and portraits go with them;
        # events they were the only principal of go too.
        portrait_ids: list[UUID] = []
        for batch in _batches(people):
            portrait_ids += list(
                (
                    await db.execute(select(Portrait.id).where(Portrait.person_id.in_(batch)))
                ).scalars()
            )
            principal_events = set(
                (
                    await db.execute(
                        select(EventParticipant.event_id).where(
                            EventParticipant.workspace_id == workspace_id,
                            EventParticipant.person_id.in_(batch),
                        )
                    )
                ).scalars()
            )
            await db.execute(
                delete(EventParticipant).where(
                    EventParticipant.workspace_id == workspace_id,
                    EventParticipant.person_id.in_(batch),
                ),
                execution_options=opts(),
            )
            await store.delete_orphan_events(db, workspace_id, principal_events)
            await db.execute(
                delete(Person).where(Person.workspace_id == workspace_id, Person.id.in_(batch)),
                execution_options=opts(),
            )
        for batch in _batches(events):
            await store.delete_orphan_events(db, workspace_id, batch)
        await _undo_merged(db, workspace_id, job_id, kept_people)
        await _pass_on(db, workspace_id, job_id, "person", kept_people)
        await _pass_on(db, workspace_id, job_id, "family", kept_families)
        # Media: every file the import brought.
        for batch in _batches(media):
            portrait_ids += list(
                (
                    await db.execute(select(Portrait.id).where(Portrait.media_id.in_(batch)))
                ).scalars()
            )
            await db.execute(
                delete(Media).where(Media.workspace_id == workspace_id, Media.id.in_(batch)),
                execution_options=opts(),
            )
        # Sources someone still cites, or shows media of their own on (the
        # import's media are gone by now), stay; then repositories nobody's
        # source uses.
        for batch in _batches(sources):
            cited = set(
                (
                    await db.execute(
                        select(Citation.source_id).where(
                            Citation.workspace_id == workspace_id, Citation.source_id.in_(batch)
                        )
                    )
                ).scalars()
            )
            cited.update(
                (
                    await db.execute(
                        select(MediaLink.source_id).where(
                            MediaLink.workspace_id == workspace_id, MediaLink.source_id.in_(batch)
                        )
                    )
                ).scalars()
            )
            kept["sources"] = kept.get("sources", 0) + len(cited)
            gone = [source_id for source_id in batch if source_id not in cited]
            if gone:
                await db.execute(
                    delete(Source).where(Source.workspace_id == workspace_id, Source.id.in_(gone)),
                    execution_options=opts(),
                )
        for batch in _batches(repositories):
            used = set(
                (
                    await db.execute(
                        select(Source.repository_id).where(
                            Source.workspace_id == workspace_id, Source.repository_id.in_(batch)
                        )
                    )
                ).scalars()
            )
            kept["repositories"] = kept.get("repositories", 0) + len(used)
            gone = [repo_id for repo_id in batch if repo_id not in used]
            if gone:
                await db.execute(
                    delete(Repository).where(
                        Repository.workspace_id == workspace_id, Repository.id.in_(gone)
                    ),
                    execution_options=opts(),
                )
        # Places: those nothing else uses, the smallest first.
        remaining = set(places)
        while remaining:
            removable = []
            for batch in _batches(sorted(remaining, key=str)):
                in_use = set()
                for model in (Event, Source, Media):
                    in_use.update(
                        (
                            await db.execute(
                                select(model.place_id).where(
                                    model.workspace_id == workspace_id, model.place_id.in_(batch)
                                )
                            )
                        ).scalars()
                    )
                in_use.update(
                    (
                        await db.execute(
                            select(PlaceParent.parent_id).where(
                                PlaceParent.workspace_id == workspace_id,
                                PlaceParent.parent_id.in_(batch),
                            )
                        )
                    ).scalars()
                )
                removable += [place_id for place_id in batch if place_id not in in_use]
            if not removable:
                break
            for batch in _batches(removable):
                await db.execute(
                    delete(Place).where(Place.workspace_id == workspace_id, Place.id.in_(batch)),
                    execution_options=opts(),
                )
            remaining -= set(removable)
        kept["places"] = len(remaining)
        # Coordinates it gave to places of the archive go, unless changed since.
        for place_id, latitude, longitude in coordinates:
            await db.execute(
                update(Place)
                .where(
                    Place.workspace_id == workspace_id,
                    Place.id == place_id,
                    Place.latitude == latitude,
                    Place.longitude == longitude,
                )
                .values(latitude=None, longitude=None),
                execution_options=opts(),
            )
        await db.execute(
            delete(MissingMedia).where(MissingMedia.import_id == job_id), execution_options=opts()
        )
        await db.execute(
            delete(GedcomRecord).where(GedcomRecord.import_id == job_id), execution_options=opts()
        )
        await store.touch_people(db, workspace_id, [])
        job = await db.get(GedcomImport, job_id)
        assert job is not None
        result = dict(job.result or {})
        result["undo"] = {"deleted": counts, "kept": kept}
        job.result = result
        job.cancel_requested = False
        await db.flush()
        if not await QUEUE.complete(db, lease, values=values):
            await db.rollback()
            raise LeaseLost
        await db.commit()
    await remove_stored(store_, workspace_id, media + portrait_ids)


# An upload or a received part this old with no import that needs it is a
# leftover (a killed process, a commit that never followed).
SWEEP_AFTER_SECONDS = 6 * 3600
_NEEDS_UPLOAD = ("ready", "queued", "running", "failed")


async def sweep_uploads(session_factory: SessionFactory, archives: ImportArchives) -> int:
    """Remove uploads and received parts no import still needs (at worker start)."""

    async with session_factory() as db:
        keep = {
            (workspace_id, import_id)
            for import_id, workspace_id in await db.execute(
                select(GedcomImport.id, GedcomImport.workspace_id).where(
                    GedcomImport.status.in_(_NEEDS_UPLOAD)
                )
            )
        }
        await db.rollback()
    return await anyio.to_thread.run_sync(archives.sweep, keep, SWEEP_AFTER_SECONDS)


__all__ = ["QUEUE", "run_next", "sweep_uploads", "undo_counts"]
