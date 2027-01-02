"""The archive as GEDCOM 7.0 or 5.5.1, with or without its media files."""

from __future__ import annotations

from enum import StrEnum
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from inator_backend_kit.context import OperationContext
from inator_backend_kit.http_error_responses import application_error_responses
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.exports.files import GEDCOM_TYPE, GEDZIP_TYPE, ZIP_TYPE, export_gedcom
from app.application.exports.left_out import photos_left_out
from app.contracts.exports import PhotosLeftOutOut
from app.infrastructure.file_store import get_file_store
from app.ports.files import FileStore
from app.transport.dependencies import get_db, get_family_context
from app.transport.http_errors import APPLICATION_ERROR_CATALOG

router = APIRouter(tags=["export"])


class GedcomVersion(StrEnum):
    v7 = "7.0"
    v551 = "5.5.1"


@router.get("/export/photos-left-out", response_model=PhotosLeftOutOut)
async def list_photos_left_out(
    after: UUID | None = Query(default=None, description="``next`` of the page before"),
    keep_locations: bool = Query(default=False, description="Check only file availability"),
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
    store: FileStore = Depends(get_file_store),
):
    """Files left out because the original is unavailable or (unless ``keep_locations``)
    the location cannot be removed safely. Ask until ``next`` is empty."""

    return await photos_left_out(after, workspace, db, store, keep_locations)


@router.get(
    "/export/gedcom",
    response_class=StreamingResponse,
    responses={
        200: {
            "description": "The GEDCOM file, or a ZIP of it with the media files",
            "content": {
                media_type: {"schema": {"type": "string", "format": "binary"}}
                for media_type in (GEDCOM_TYPE, GEDZIP_TYPE, ZIP_TYPE)
            },
        },
        **application_error_responses(APPLICATION_ERROR_CATALOG, errors.EXPORT_BUSY),
    },
)
async def export_gedcom_file(
    version: GedcomVersion = Query(
        default=GedcomVersion.v7, description="7.0, or 5.5.1 (UTF-8) for older programs"
    ),
    with_media: bool = Query(
        default=False,
        description="A ZIP with the photos and scans: GEDZIP (.gdz) for 7.0, .zip for 5.5.1",
    ),
    keep_locations: bool = Query(
        default=False,
        description=(
            "With the media: keep where each photo was taken (EXIF GPS, XMP location) in the "
            "copies the ZIP packs. Off: the copies lose it; the archive's originals never change. "
            "A photo it cannot be taken out of safely stays out of the ZIP, and the ZIP's "
            "comment names it (``GET /export/photos-left-out`` says so before); the comment also says which way the export went."
        ),
    ),
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
    store: FileStore = Depends(get_file_store),
):
    """The whole archive: people, names, families, events, places as of each
    event's date, sources, citations, media links, and every line an import
    kept, with pointers that stay the same from one export to the next."""

    found = await export_gedcom(version.value, with_media, workspace, db, store, keep_locations)
    return StreamingResponse(
        found.chunks,
        media_type=found.media_type,
        headers={
            "Content-Disposition": (
                f'attachment; filename="{found.file_name}"; '
                f"filename*=UTF-8''{quote(found.file_name, safe='')}"
            ),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )
