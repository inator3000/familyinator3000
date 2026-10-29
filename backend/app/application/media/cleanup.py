"""Files of media and portraits: new ones are written before the row that
names them commits, and removed again only when it surely did not; those
going away have their ids read before the delete and are removed after it
has committed."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from uuid import UUID

import anyio
from inator_backend_kit.file_storage import CommitCheck, write_all_then_commit
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ports.files import FileStore, Variant
from db.models import Media, Portrait


async def remove_stored(store: FileStore, workspace_id: UUID, file_ids: list[UUID]) -> None:
    """Remove committed-away files from disk, even if the request is cancelled.

    A failure here leaves an unreferenced file (logged by the store), never a
    row without its file.
    """

    if not file_ids:
        return

    def remove_all() -> None:
        for file_id in file_ids:
            store.remove(workspace_id, file_id)

    with anyio.CancelScope(shield=True):
        await anyio.to_thread.run_sync(remove_all)


def commit_check(
    session_factory: Callable[[], AsyncSession],
    model: type[Media | Portrait],
    ids: list[UUID],
) -> CommitCheck:
    """The kit's commit check for a transaction adding the ``model`` rows
    ``ids``: the captured transaction's status on PostgreSQL, else whether
    any of the rows is there (they commit together)."""

    async def row_exists(fresh: AsyncSession) -> bool:
        found = await fresh.scalar(select(model.id).where(model.id.in_(ids)).limit(1))
        return found is not None

    return CommitCheck(session_factory, row_exists)


async def store_then_commit[ResultT](
    store: FileStore,
    workspace_id: UUID,
    files: Mapping[UUID, Mapping[Variant, bytes]],
    commit: Callable[[CommitCheck], Awaitable[ResultT]],
    db: AsyncSession,
    model: type[Media | Portrait],
) -> ResultT:
    """Write ``files`` (file id -> variants), then run ``commit`` (one
    transaction adding the ``model`` rows named by those ids).

    ``commit`` calls ``await check.capture(db)`` just before its COMMIT. If
    it fails, the files are removed only when the transaction surely did not
    commit; a committed or unknown outcome (the acknowledgement lost with the
    connection, a cancellation) keeps them, so a row never names a deleted
    file (the kit's ``write_all_then_commit``; audit 2026-10-27 D-P1-3).
    """

    check = commit_check(lambda: AsyncSession(db.bind), model, list(files))
    return await write_all_then_commit(
        store, workspace_id, files, lambda: commit(check), committed=check
    )
