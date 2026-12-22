"""Which photos an export «without locations» leaves out, and why, before it starts.

The answer needs every photo's bytes, so it comes in pages of about ``BUDGET`` seconds: the
dialog asks until there is no next one and shows how far it is. An original never changes
under its id, so what was found is remembered for the next export of this process.
"""

from __future__ import annotations

import time
from uuid import UUID

import anyio
from inator_backend_kit import close_clean_read_transaction
from inator_backend_kit.context import OperationContext
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.exports import locations
from app.application.exports.files import PHOTO_TYPES
from app.application.media.presenters import picture_urls
from app.ports.files import FileStore, Variant
from db.models import Media

BUDGET = 1.5
# Photos of one page at most: with every answer remembered a page takes no time.
PAGE = 1000
_REMEMBERED = 200_000
_reasons: dict[UUID, str | None] = {}


def _check(
    store: FileStore, workspace_id: UUID, photos: list[tuple[UUID, str]]
) -> list[tuple[UUID, str | None]]:
    """The reason of each photo, or none, for as many as fit the time (at least one)."""

    found: list[tuple[UUID, str | None]] = []
    until = time.monotonic() + BUDGET
    for media_id, content_type in photos:
        if media_id not in _reasons:
            if found and time.monotonic() > until:
                break
            data = store.read(workspace_id, media_id, Variant.ORIGINAL)
            reason = None if data is None else locations.take_out(data, content_type)[1]
            if len(_reasons) >= _REMEMBERED:
                _reasons.clear()
            if data is not None:
                _reasons[media_id] = reason
            found.append((media_id, reason))
        else:
            found.append((media_id, _reasons[media_id]))
    return found


async def photos_left_out(
    after: UUID | None, workspace: OperationContext, db: AsyncSession, store: FileStore
) -> dict:
    """The next photos checked, in the order of their ids after ``after``."""

    workspace_id = workspace.workspace_id
    mine = (Media.workspace_id == workspace_id, Media.content_type.in_(PHOTO_TYPES))
    total = await db.scalar(select(func.count()).select_from(Media).where(*mine)) or 0
    statement = select(Media.id, Media.content_type).where(*mine).order_by(Media.id).limit(PAGE)
    if after is not None:
        statement = statement.where(Media.id > after)
    photos = [(media_id, content_type) for media_id, content_type in await db.execute(statement)]
    await close_clean_read_transaction(db)
    if not photos:
        return {"photos": [], "checked": 0, "total": total, "next": None}
    found = await anyio.to_thread.run_sync(_check, store, workspace_id, photos)
    reasons = {media_id: reason for media_id, reason in found if reason is not None}
    rows = (
        (
            await db.execute(
                select(Media)
                .where(Media.workspace_id == workspace_id, Media.id.in_(reasons))
                .order_by(Media.id)
            )
        ).scalars()
        if reasons
        else ()
    )
    done = len(found) == len(photos) < PAGE
    return {
        "photos": [
            {
                "id": photo.id,
                "title": photo.title,
                "file_name": photo.file_name,
                "content_type": photo.content_type,
                **picture_urls(photo),
                "reason": reasons[photo.id],
            }
            for photo in rows
        ],
        "checked": len(found),
        "total": total,
        "next": None if done else found[-1][0],
    }


__all__ = ["photos_left_out"]
