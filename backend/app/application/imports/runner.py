"""The background runs of GEDCOM imports and of their undo.

The worker claims a queued job through the kit's ``LeaseQueue``. An import
writes in chunks (``writer``): each commits with the progress and extends
the lease in that same transaction, so a worker that lost its lease commits
nothing, and the next claim carries on after the last committed chunk. A
cancel is seen at the next chunk: the run stops and removes what it wrote.

Undo deletes, in one transaction, everything the import created (people,
families, events, sources, repositories, places nobody else uses, media,
the missing-media entries), then the media files once that has committed.
An import is undone only while nobody has touched what it made
(``changes``): the request checks that, and the run checks it again under the
archive lock before it deletes anything. A cancel removes what a running
import wrote so far. The archive is read-only while an import runs (every
archive write answers 409), so nobody touches what it wrote; should a write
have slipped in anyway, the cancel checks the same way as undo and, touched,
keeps what was written (``cancelled`` with ``done`` > 0, ``result["cancel"]``).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from uuid import UUID

import anyio
from inator_backend_kit import bind_audit_context
from inator_backend_kit.errors import ApplicationError, InsufficientStorageError
from inator_backend_kit.leases import Lease, LeaseQueue, exponential_backoff
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import store
from app.application.archive.summaries import forget_kept
from app.application.imports import changes
from app.application.imports import package as packages
from app.application.imports.changes import made_events
from app.application.imports.preview import relation_choices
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
    FamilyChild,
    GedcomImport,
    GedcomRecord,
    Media,
    MediaLink,
    MissingMedia,
    Person,
    PersonName,
    Place,
    PlaceName,
    PlaceParent,
    Portrait,
    Repository,
    Source,
    utc_now,
)

LOGGER = logging.getLogger(__name__)

# How long an import stays claimed when the server stops in the middle of it: the archive
# is read-only until then and the import goes on. Every chunk claims it anew.
LEASE_SECONDS = 60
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
    # A file that cannot be read will not read on the next attempt either; anything else
    # (the database, the disk or its connection) may pass.
    permanent = isinstance(error, (ApplicationError, GedcomError)) and not isinstance(
        error, InsufficientStorageError
    )
    if isinstance(error, (ApplicationError, GedcomError)):
        message = str(getattr(error, "message", None) or error)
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
        final = {"status": "failed", "finished_at": utc_now()}
        if job is not None and job.job == "undo":
            # An undo that cannot finish leaves the import as it was, with the time it
            # finished (undo looks at what changed since).
            final = {"status": (job.result or {}).get("undo_from", "done")}
            retry_status = "undoing"
        await QUEUE.fail(
            db,
            lease,
            error=message,
            retry=not permanent,
            values=final if closes else {"status": retry_status},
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
        choices = relation_choices(job.preview)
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
            choices,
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
    choices: dict[tuple[str, str], str],
) -> Lease:
    path = archives.path(workspace_id, job_id)
    forget_kept()  # room for the file, as in its preview
    try:
        read = await anyio.to_thread.run_sync(
            packages.read, path, override, packages.limits_from(import_limits)
        )
    except FileNotFoundError as error:
        raise GedcomError("gone", "The uploaded file is gone; upload it again") from error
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
        relation_choices=choices,
        analyze=lambda: _analyze(session_factory),
    )
    try:
        try:
            await writer.run(done)
            await _analyze(session_factory)
            await _finish(session_factory, state["lease"], job_id, writer, read)
        except Cancelled:
            await _analyze(session_factory)
            await _undo(
                session_factory,
                job_id,
                workspace_id,
                store_,
                lease=state["lease"],
                actor_id=actor_id,
                values={"status": "cancelled", "done": 0},
            )
            await anyio.to_thread.run_sync(archives.remove, workspace_id, job_id)
            return state["lease"]
    finally:
        read.package.close()
    await anyio.to_thread.run_sync(archives.remove, workspace_id, job_id)
    return state["lease"]


# What an import writes and ``changes`` and the undo read again.
_WRITTEN = (
    Citation, Event, EventParticipant, Family, FamilyChild, GedcomRecord, Media, MediaLink,
    MissingMedia, Person, PersonName, Place, PlaceName, PlaceParent, Portrait, Repository, Source,
)  # fmt: skip


async def _analyze(session_factory: SessionFactory) -> None:
    """Have PostgreSQL count the rows just written before anyone asks about them. Until it
    has (autovacuum comes a minute later or so), it plans the check whether an import is
    untouched as if the tables were empty, and with a large file that passes the
    statement timeout. During a large import too: each new row's references are checked by
    such a plan. Only a help: a failure is logged."""

    try:
        async with session_factory() as db:
            if db.get_bind().dialect.name != "postgresql":
                return
            for model in _WRITTEN:
                await db.execute(text(f"ANALYZE {model.__tablename__}"))
                await db.commit()
    except Exception:
        LOGGER.warning("Could not analyze the imported tables", exc_info=True)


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
        actor_id=actor_id,
        values={"status": "undone", "undone_at": utc_now(), "undone_by_id": actor_id},
    )


def _batches(ids: list[UUID]) -> list[list[UUID]]:
    return [ids[start : start + ID_BATCH] for start in range(0, len(ids), ID_BATCH)]


async def _ids(db: AsyncSession, job_id: UUID, kind: str, *, created: bool = False) -> list[UUID]:
    """The records of ``kind`` the import made: its own rows (``changes.made``), not the
    lines of something merged into one of them nor the places it only gave coordinates
    to; ``created`` keeps the places marked created."""

    rows = await db.execute(
        select(GedcomRecord.record_id, GedcomRecord.data).where(
            GedcomRecord.import_id == job_id,
            GedcomRecord.kind == kind,
            GedcomRecord.part_id == changes.NO_PART,
        )
    )
    found = [record_id for record_id, data in rows if not created or (data or {}).get("created")]
    return list(dict.fromkeys(found))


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
    for kind, model in (
        ("person", Person),
        ("family", Family),
        ("event", Event),
        ("source", Source),
        ("repository", Repository),
        ("place", Place),
        ("media", Media),
    ):
        ids = made_events(job_id) if kind == "event" else changes.made(job_id, kind)
        counts[kind] = (
            await db.execute(select(func.count(model.id)).where(model.id.in_(ids)))
        ).scalar_one()
    counts["missing_media"] = (
        await db.execute(
            select(func.count(MissingMedia.id)).where(MissingMedia.import_id == job_id)
        )
    ).scalar_one()
    return counts


async def _refuse_undo(
    db: AsyncSession, lease: Lease, job: GedcomImport, found: dict[str, int]
) -> None:
    """Close a queued undo of an import touched since: it stays as it was."""

    job.result = {**(job.result or {}), "undo": {"refused": found}}
    await db.flush()
    if not await QUEUE.complete(
        db, lease, values={"status": (job.result or {}).get("undo_from", "done")}
    ):
        await db.rollback()
        raise LeaseLost
    await db.commit()


async def _keep_cancelled(
    db: AsyncSession, lease: Lease, job: GedcomImport, found: dict[str, int]
) -> None:
    """Close a cancelled import someone touched meanwhile: it stops where it was, and what
    it wrote so far stays (``done`` says how far; undo it later, once untouched)."""

    job.result = {**(job.result or {}), "cancel": {"kept": found}}
    job.cancel_requested = False
    await db.flush()
    if not await QUEUE.complete(db, lease, values={"status": "cancelled"}):
        await db.rollback()
        raise LeaseLost
    await db.commit()


async def _undo(
    session_factory: SessionFactory,
    job_id: UUID,
    workspace_id: UUID,
    store_: FileStore,
    *,
    lease: Lease,
    actor_id: UUID | None,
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
        job = await db.get(GedcomImport, job_id)
        assert job is not None
        found = await changes.changes_since(db, job)
        if job.job != "undo":
            # A cancel: a Home person is a member's own setting (open while the import
            # runs), not work on the archive; it goes with the person.
            found["home"] = 0
        if not changes.is_untouched(found):
            if job.job == "undo":
                # Touched after the request was let through: the import stays.
                await _refuse_undo(db, lease, job, found)
            else:
                # A cancel: the archive is read-only while the import runs, so this is a
                # write that slipped in just before it; what it touched is never deleted.
                await _keep_cancelled(db, lease, job, found)
            return
        counts = await undo_counts(db, job_id)
        people = await _ids(db, job_id, "person")
        families = await _ids(db, job_id, "family")
        events = await _ids(db, job_id, "event")
        sources = await _ids(db, job_id, "source")
        repositories = await _ids(db, job_id, "repository")
        places = await _ids(db, job_id, "place", created=True)
        coordinates = await _coordinates(db, job_id)
        media = await _ids(db, job_id, "media")
        kept: dict[str, int] = {}
        await _undo_families(db, workspace_id, families, people)
        portrait_ids = await _undo_people(db, workspace_id, people)
        for batch in _batches(events):
            await store.delete_orphan_events(db, workspace_id, batch)
        portrait_ids += await _undo_media(db, workspace_id, media)
        await _undo_sources(db, workspace_id, sources, kept)
        await _undo_repositories(db, workspace_id, repositories, kept)
        kept["places"] = await _undo_places(db, workspace_id, places)
        await _undo_coordinates(db, workspace_id, coordinates, actor_id)
        await db.execute(
            delete(MissingMedia).where(MissingMedia.import_id == job_id), execution_options=_opts()
        )
        await db.execute(
            delete(GedcomRecord).where(GedcomRecord.import_id == job_id), execution_options=_opts()
        )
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


# -- the undo's steps, in the order ``_undo`` runs them (one transaction) ---------------


def _opts():
    return {"synchronize_session": False}


async def _undo_families(
    db: AsyncSession, workspace_id: UUID, families: list[UUID], people: list[UUID]
) -> None:
    """Families: the import's own, then the imported partners leave others'."""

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
                    execution_options=_opts(),
                )
    await store.delete_empty_families(db, workspace_id, touched)


async def _undo_people(db: AsyncSession, workspace_id: UUID, people: list[UUID]) -> list[UUID]:
    """People: their names, links, citations and portraits go with them; events they
    were the only principal of go too. The ids of their portraits (files to remove)."""

    portrait_ids: list[UUID] = []
    for batch in _batches(people):
        portrait_ids += list(
            (await db.execute(select(Portrait.id).where(Portrait.person_id.in_(batch)))).scalars()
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
            execution_options=_opts(),
        )
        await store.delete_orphan_events(db, workspace_id, principal_events)
        await db.execute(
            delete(Person).where(Person.workspace_id == workspace_id, Person.id.in_(batch)),
            execution_options=_opts(),
        )
    return portrait_ids


async def _undo_media(db: AsyncSession, workspace_id: UUID, media: list[UUID]) -> list[UUID]:
    """Media: every file the import brought. The ids of the portraits cut from them."""

    portrait_ids: list[UUID] = []
    for batch in _batches(media):
        portrait_ids += list(
            (await db.execute(select(Portrait.id).where(Portrait.media_id.in_(batch)))).scalars()
        )
        await db.execute(
            delete(Media).where(Media.workspace_id == workspace_id, Media.id.in_(batch)),
            execution_options=_opts(),
        )
    return portrait_ids


async def _undo_sources(
    db: AsyncSession, workspace_id: UUID, sources: list[UUID], kept: dict[str, int]
) -> None:
    """Sources someone still cites, or shows media of their own on (the import's media
    are gone by now), stay, counted in ``kept``."""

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
                execution_options=_opts(),
            )


async def _undo_repositories(
    db: AsyncSession, workspace_id: UUID, repositories: list[UUID], kept: dict[str, int]
) -> None:
    """Repositories nobody's source uses go; the others stay, counted in ``kept``."""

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
                execution_options=_opts(),
            )


async def _undo_places(db: AsyncSession, workspace_id: UUID, places: list[UUID]) -> int:
    """Places: those nothing else uses, the smallest first. How many stay."""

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
                execution_options=_opts(),
            )
        remaining -= set(removable)
    return len(remaining)


async def _undo_coordinates(
    db: AsyncSession,
    workspace_id: UUID,
    coordinates: list[tuple[UUID, float, float]],
    actor_id: UUID | None,
) -> None:
    """Coordinates the import gave to places of the archive go, unless changed since."""

    for place_id, latitude, longitude in coordinates:
        await db.execute(
            update(Place)
            .where(
                Place.workspace_id == workspace_id,
                Place.id == place_id,
                Place.latitude == latitude,
                Place.longitude == longitude,
            )
            .values(
                latitude=None,
                longitude=None,
                updated_at=Place.updated_at,
                edited_at=utc_now(),
                edited_by_id=actor_id,
            ),
            execution_options=_opts(),
        )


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
