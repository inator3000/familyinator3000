"""Uploading a GEDCOM file, reviewing it, starting, cancelling and undoing
its import; reading the import history.

The upload keeps the database and the disk consistent the way media
uploads do: ``admit_import`` answers what it can before the body is read
(another import running, no room on disk, a declared length over the
limit) and closes the read transaction, so none stays open while a large
file arrives; the file is then received to disk and read for its preview
outside any transaction, and only its row commits. If that fails, the file
is removed again. One import (or undo) runs per family archive at a time.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import anyio
from inator_backend_kit import close_clean_read_transaction
from inator_backend_kit.context import OperationContext
from inator_backend_kit.errors import ApplicationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.archive import store
from app.application.archive.summaries import forget_kept
from app.application.imports import package as packages
from app.application.imports.changes import changes_since, changes_since_many, is_untouched
from app.application.imports.preview import actor_names, import_out, measure
from app.application.imports.runner import undo_counts
from app.application.imports.status import active_job, effective_status, is_active
from app.application.media.decode import clean_name
from app.contracts.imports import ImportOut, ImportStartIn
from app.domain.gedcom.encoding import ENCODINGS
from app.domain.gedcom.lines import GedcomError
from app.ports.files import FileLimits
from app.ports.imports import ImportArchives, ImportLimits
from app.ports.persistence import UnitOfWorkFactory
from db.models import GedcomImport, utc_now

LIST_LIMIT = 50
# A failed import may have written part of the file: it can be undone too.
UNDOABLE = ("done", "failed")


def _undoable(job: GedcomImport) -> bool:
    """Finished or failed, or cancelled after a write slipped in: then what it wrote
    so far was kept (``runner._keep_cancelled``)."""

    status = effective_status(job)
    return status in UNDOABLE or (status == "cancelled" and job.done > 0)


async def _imports(db: AsyncSession, workspace_id: UUID, *, for_update: bool = False):
    statement = (
        select(GedcomImport)
        .where(GedcomImport.workspace_id == workspace_id)
        .order_by(GedcomImport.created_at.desc(), GedcomImport.id.desc())
    )
    if for_update:
        statement = statement.with_for_update()
    return list((await db.execute(statement)).scalars())


async def _owned(
    db: AsyncSession, workspace_id: UUID, import_id: UUID, *, for_update: bool = False
) -> GedcomImport:
    statement = select(GedcomImport).where(
        GedcomImport.id == import_id, GedcomImport.workspace_id == workspace_id
    )
    if for_update:
        statement = statement.with_for_update()
    job = (await db.execute(statement)).scalar_one_or_none()
    if job is None:
        raise errors.import_not_found()
    return job


def _can_undo(job: GedcomImport) -> bool:
    status = effective_status(job)
    return status == "done" or (status in ("failed", "cancelled") and job.done > 0)


async def _out(db: AsyncSession, jobs: list[GedcomImport]) -> list[dict]:
    who = await actor_names(
        db, {job.created_by_id for job in jobs} | {job.undone_by_id for job in jobs}
    )
    # Whether each was touched since: one batch for all of them.
    changed = await changes_since_many(db, [job for job in jobs if _can_undo(job)])
    found = []
    for job in jobs:
        out = import_out(job, who)
        out["changed"] = changed.get(job.id)
        found.append(out)
    return found


async def admit_import(
    declared_bytes: int | None,
    workspace: OperationContext,
    db: AsyncSession,
    archives: ImportArchives,
    limits: ImportLimits,
) -> None:
    """Refuse an upload before its body is read: a declared length over the
    limit (413), an import still running (409), no room for it on disk (507)."""

    if declared_bytes is not None and declared_bytes > limits.max_bytes:
        raise errors.import_too_large(limits.max_bytes)
    if any(is_active(job) for job in await _imports(db, workspace.workspace_id)):
        raise errors.import_in_progress()
    archives.check_room(declared_bytes or 0)
    await close_clean_read_transaction(db)


async def receive_upload(
    chunks: AsyncIterator[bytes],
    import_id: UUID,
    workspace: OperationContext,
    archives: ImportArchives,
    limits: ImportLimits,
) -> int:
    """Write the streamed body to the upload's place; its size in bytes.
    Nothing stays on disk when the body is over the limit, the disk runs
    below its reserve or the client goes away."""

    writer = archives.writer(workspace.workspace_id, import_id)
    size = 0
    pending: list[bytes] = []
    pending_bytes = 0
    try:
        async for chunk in chunks:
            size += len(chunk)
            if size > limits.max_bytes:
                raise errors.import_too_large(limits.max_bytes)
            pending.append(chunk)
            pending_bytes += len(chunk)
            if pending_bytes >= 1024 * 1024:
                await anyio.to_thread.run_sync(writer.write, b"".join(pending))
                pending, pending_bytes = [], 0
        if pending:
            await anyio.to_thread.run_sync(writer.write, b"".join(pending))
        await anyio.to_thread.run_sync(writer.commit)
    except BaseException:
        with anyio.CancelScope(shield=True):
            await anyio.to_thread.run_sync(writer.abort)
        raise
    return size


def _unreadable(error: GedcomError) -> ApplicationError:
    return errors.import_unreadable(error.code, str(error), error.line)


def _read(path, override: str | None, limits: ImportLimits) -> packages.Read:
    try:
        return packages.read(path, override, packages.limits_from(limits))
    except GedcomError as error:
        raise _unreadable(error) from error
    except FileNotFoundError as error:
        # Discarded (or undone) while this request read it.
        raise errors.import_not_found() from error
    except (MemoryError, RecursionError) as error:
        raise errors.import_unreadable("too_complex", "The file is too complex to read") from error


async def _preview(
    db: AsyncSession,
    workspace_id: UUID,
    path,
    override: str | None,
    limits: ImportLimits,
    file_limits: FileLimits,
) -> tuple[dict, int]:
    async with packages.read_slot():
        # Room for the file: the archives' kept snapshots are read again when next needed.
        forget_kept()
        read = await anyio.to_thread.run_sync(_read, path, override, limits)
        try:
            preview = await measure(db, workspace_id, read, file_limits.max_bytes)
        except GedcomError as error:
            raise _unreadable(error) from error
        finally:
            read.package.close()
            del read
    preview["encodings"] = list(ENCODINGS)
    return preview, preview.pop("total")


async def create_import(
    import_id: UUID,
    file_name: str | None,
    size_bytes: int,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    archives: ImportArchives,
    limits: ImportLimits,
    file_limits: FileLimits,
) -> ImportOut:
    """Read the received file for its preview and record it as ``ready``;
    earlier uploads that were never imported are discarded."""

    workspace_id = workspace.workspace_id
    discarded: list[UUID] = []
    try:
        preview, total = await _preview(
            db, workspace_id, archives.path(workspace_id, import_id), None, limits, file_limits
        )
        async with uow_factory() as uow:
            jobs = await _imports(db, workspace_id, for_update=True)
            if any(is_active(job) for job in jobs):
                raise errors.import_in_progress()
            for job in jobs:
                if job.status == "ready":
                    discarded.append(job.id)
                    await db.delete(job)
            job = GedcomImport(
                id=import_id,
                workspace_id=workspace_id,
                status="ready",
                job="import",
                file_name=clean_name(file_name, "family.ged"),
                size_bytes=size_bytes,
                preview=preview,
                result={},
                total=total,
                done=0,
            )
            db.add(job)
            await db.flush()
            await db.refresh(job)
            (out,) = await _out(db, [job])
            result = ImportOut.model_validate(out)
            await uow.commit()
    except BaseException:
        with anyio.CancelScope(shield=True):
            await anyio.to_thread.run_sync(archives.remove, workspace_id, import_id)
        raise
    for old_id in discarded:
        await anyio.to_thread.run_sync(archives.remove, workspace_id, old_id)
    return result


async def change_encoding(
    import_id: UUID,
    encoding: str | None,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    archives: ImportArchives,
    limits: ImportLimits,
    file_limits: FileLimits,
) -> ImportOut:
    """Read a previewed file again in another character set (None: detect)."""

    workspace_id = workspace.workspace_id
    job = await _owned(db, workspace_id, import_id)
    if effective_status(job) != "ready":
        raise errors.import_not_startable(effective_status(job))
    await close_clean_read_transaction(db)
    preview, total = await _preview(
        db, workspace_id, archives.path(workspace_id, import_id), encoding, limits, file_limits
    )
    async with uow_factory() as uow:
        job = await _owned(db, workspace_id, import_id, for_update=True)
        if effective_status(job) != "ready":
            raise errors.import_not_startable(effective_status(job))
        job.encoding = encoding
        job.preview = preview
        job.total = total
        await db.flush()
        await db.refresh(job)
        (out,) = await _out(db, [job])
        result = ImportOut.model_validate(out)
        await uow.commit()
        return result


async def start_import(
    import_id: UUID,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    payload: ImportStartIn | None = None,
) -> ImportOut:
    """Queue a previewed import for the background worker, with the claims picked
    where the file's families disagree (kept in the preview's ``relation_conflicts``,
    which the writer reads)."""

    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        jobs = await _imports(db, workspace_id, for_update=True)
        job = next((job for job in jobs if job.id == import_id), None)
        if job is None:
            raise errors.import_not_found()
        if any(is_active(other) for other in jobs):
            raise errors.import_in_progress()
        status = effective_status(job)
        if status != "ready":
            raise errors.import_not_startable(status)
        if payload is not None and payload.relations:
            job.preview = _with_choices(job.preview or {}, payload)
        job.status = "queued"
        job.job = "import"
        job.updated_by_id = workspace.actor_id
        job.available_at = utc_now()
        job.lease_token = None
        job.lease_expires_at = None
        job.attempt_count = 0
        job.last_error = None
        job.finished_at = None
        await db.flush()
        await db.refresh(job)
        (out,) = await _out(db, [job])
        result = ImportOut.model_validate(out)
        await uow.commit()
        return result


def _with_choices(preview: dict, payload: ImportStartIn) -> dict:
    """The preview with each disagreement's ``chosen`` claim as ``payload`` picks it;
    422 for a choice that is not one of a disagreement's claims."""

    rows = [dict(row) for row in preview.get("relation_conflicts", [])]
    by_key = {(row["child"], row["parent"]): row for row in rows}
    for index, choice in enumerate(payload.relations):
        row = by_key.get((choice.child, choice.parent))
        if row is None or choice.relation.value not in row["claims"]:
            raise errors.import_relation_choice(index)
        row["chosen"] = choice.relation.value
    return {**preview, "relation_conflicts": rows}


async def cancel_import(
    import_id: UUID, workspace: OperationContext, db: AsyncSession, uow_factory: UnitOfWorkFactory
) -> ImportOut:
    """Ask a queued or running import to stop; it removes what it wrote."""

    async with uow_factory() as uow:
        job = await _owned(db, workspace.workspace_id, import_id, for_update=True)
        status = effective_status(job)
        if job.job != "import" or status not in ("queued", "running"):
            raise errors.import_not_running(status)
        job.cancel_requested = True
        await db.flush()
        await db.refresh(job)
        (out,) = await _out(db, [job])
        result = ImportOut.model_validate(out)
        await uow.commit()
        return result


async def undo_preview(import_id: UUID, workspace: OperationContext, db: AsyncSession) -> dict:
    """What undoing the import would delete now."""

    job = await _owned(db, workspace.workspace_id, import_id)
    if not _undoable(job):
        raise errors.import_not_undoable(effective_status(job))
    changed = await changes_since(db, job)
    available = is_untouched(changed)
    return {
        "available": available,
        "reason": None if available else errors.IMPORT_CHANGED,
        "changed": changed,
        **await undo_counts(db, import_id),
    }


async def undo_import(
    import_id: UUID, workspace: OperationContext, db: AsyncSession, uow_factory: UnitOfWorkFactory
) -> ImportOut:
    """Queue the undo of a finished import for the background worker."""

    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        jobs = await _imports(db, workspace_id, for_update=True)
        job = next((job for job in jobs if job.id == import_id), None)
        if job is None:
            raise errors.import_not_found()
        if any(is_active(other) for other in jobs):
            raise errors.import_in_progress()
        status = effective_status(job)
        if not _undoable(job):
            raise errors.import_not_undoable(status)
        # Nothing it made may change between this check and the commit.
        await store.lock_archive(db, workspace_id)
        changed = await changes_since(db, job)
        if not is_untouched(changed):
            raise errors.import_changed(changed)
        job.result = {**(job.result or {}), "undo_from": status}
        job.status = "undoing"
        job.job = "undo"
        job.updated_by_id = workspace.actor_id
        job.available_at = utc_now()
        job.lease_token = None
        job.lease_expires_at = None
        job.attempt_count = 0
        job.last_error = None
        await db.flush()
        await db.refresh(job)
        (out,) = await _out(db, [job])
        result = ImportOut.model_validate(out)
        await uow.commit()
        return result


async def delete_import(
    import_id: UUID,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    archives: ImportArchives,
) -> dict:
    """Discard an upload that was never imported (ready, failed or
    cancelled) with its file; finished imports stay in the history."""

    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        job = await _owned(db, workspace_id, import_id, for_update=True)
        status = effective_status(job)
        if is_active(job):
            raise errors.import_in_progress()
        if status not in ("ready", "failed", "cancelled"):
            raise errors.import_not_startable(status)
        if status in ("failed", "cancelled") and job.done > 0:
            # Part of it was written: undo it rather than forget it.
            raise errors.import_not_startable(status)
        await db.delete(job)
        await db.flush()
        await uow.commit()
    await anyio.to_thread.run_sync(archives.remove, workspace_id, import_id)
    return {"ok": True}


async def import_activity(workspace: OperationContext, db: AsyncSession) -> dict:
    """The archive's active import or undo, for the read-only notice of every page."""

    job = await active_job(db, workspace.workspace_id)
    if job is None:
        return {"active": False, "job": None, "import_id": None, "done": 0, "total": 0}
    return {
        "active": True,
        "job": job.job,
        "import_id": job.id,
        "done": job.done,
        "total": job.total,
    }


async def get_import(import_id: UUID, workspace: OperationContext, db: AsyncSession) -> dict:
    job = await _owned(db, workspace.workspace_id, import_id)
    (result,) = await _out(db, [job])
    return result


async def list_imports(workspace: OperationContext, db: AsyncSession) -> dict:
    jobs = (await _imports(db, workspace.workspace_id))[:LIST_LIMIT]
    return {"items": await _out(db, jobs)}


__all__ = [
    "admit_import",
    "cancel_import",
    "change_encoding",
    "create_import",
    "delete_import",
    "get_import",
    "import_activity",
    "list_imports",
    "receive_upload",
    "start_import",
    "undo_import",
    "undo_preview",
]
