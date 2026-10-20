"""Files of media and portraits that are going away: their ids are read
before the delete, the files removed after it has committed."""

from __future__ import annotations

from uuid import UUID

import anyio

from app.ports.files import FileStore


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


async def store_then_commit(store: FileStore, workspace_id: UUID, files: dict, commit):
    """Write ``files`` (file id -> variants), then run ``commit``; if it
    fails, remove the files again, so no orphan stays on disk."""

    store.check_free_space()
    written: list[UUID] = []
    try:
        for file_id, contents in files.items():
            await anyio.to_thread.run_sync(store.write, workspace_id, file_id, contents)
            written.append(file_id)
        return await commit()
    except BaseException:
        await remove_stored(store, workspace_id, written)
        raise
