"""Media: the gallery, a media item, its links, portraits and authenticated
file reads. The multipart upload lives in ``media_uploads``.

File reads carry the API's credentials like every other route (the frontend
fetches them as blobs), are scoped to the caller's workspace (another
workspace's media is a plain 404), and are labelled with the type their bytes
proved at upload, never HTML or SVG, with ``nosniff`` and a sandboxing CSP.
A browser may keep a copy but asks again each time (``no-cache``): a request
that still holds a valid session and the current ``ETag`` gets a bodiless 304,
so a signed-out browser never shows a cached photo without the API's say.
"""

from __future__ import annotations

import hashlib
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from inator_backend_kit.context import OperationContext
from inator_backend_kit.dependency_error_responses import cursor_error_responses
from inator_backend_kit.disk_space import INSUFFICIENT_STORAGE
from inator_backend_kit.http_error_responses import application_error_responses
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.media import commands, queries
from app.application.media.decode import IMAGE_TYPES, PDF_TYPE, TEXT_TYPE, VARIANT_TYPE
from app.contracts.media import (
    MediaDeletedOut,
    MediaKind,
    MediaLinkIn,
    MediaLinkPatch,
    MediaOut,
    MediaPageOut,
    MediaPatch,
    MediaSort,
    PortraitDeletedOut,
    PortraitIn,
    PortraitOut,
)
from app.domain import dates
from app.infrastructure.file_store import get_file_store
from app.ports.files import FileStore, Variant
from app.transport.dependencies import get_db, get_family_context, mutation_uow_factory
from app.transport.http_errors import APPLICATION_ERROR_CATALOG

router = APIRouter(tags=["media"])


def _errors(*codes: str) -> dict:
    return application_error_responses(APPLICATION_ERROR_CATALOG, *codes)


def _binary_response(*media_types: str) -> dict:
    return {
        200: {
            "description": "The stored bytes",
            "content": {
                media_type: {"schema": {"type": "string", "format": "binary"}}
                for media_type in media_types
            },
        },
        304: {"description": "Not modified: ``If-None-Match`` names the current ``ETag``"},
    }


def _content_disposition(disposition: str, name: str) -> str:
    fallback = (
        "".join(
            char if char.isascii() and (char.isalnum() or char in " ._-()") else "_"
            for char in name
        ).strip()
        or "file"
    )
    return f"{disposition}; filename=\"{fallback}\"; filename*=UTF-8''{quote(name, safe='')}"


def _etag(stored: queries.StoredFile, disposition: str) -> str:
    digest = hashlib.sha256(stored.data)
    for part in (stored.content_type, stored.file_name, disposition):
        digest.update(b"\x00" + part.encode("utf-8"))
    return f'"{digest.hexdigest()[:32]}"'


def _matches(request: Request, etag: str) -> bool:
    """Whether ``If-None-Match`` names this version (weak or strong, or ``*``)."""

    header = request.headers.get("if-none-match")
    if not header:
        return False
    tags = [tag.strip() for tag in header.split(",")]
    return "*" in tags or any(tag.removeprefix("W/") == etag for tag in tags)


def _file_response(
    request: Request, stored: queries.StoredFile, disposition: str = "inline"
) -> Response:
    etag = _etag(stored, disposition)
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    if _matches(request, etag):
        return Response(status_code=304, headers=headers)
    return Response(
        content=stored.data,
        media_type=stored.content_type,
        headers={
            **headers,
            "Content-Disposition": _content_disposition(disposition, stored.file_name),
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


_TARGET_ERRORS = (
    errors.PERSON_NOT_FOUND,
    errors.EVENT_NOT_FOUND,
    errors.SOURCE_NOT_FOUND,
    errors.FAMILY_NOT_FOUND,
)


@router.get("/media", response_model=MediaPageOut, responses=cursor_error_responses())
async def list_media(
    q: str | None = Query(
        default=None,
        max_length=200,
        description="Words in the title, description or file name, any case, accents and script",
    ),
    kind: MediaKind | None = None,
    person_id: UUID | None = Query(default=None, description="Linked to this person"),
    event_id: UUID | None = None,
    source_id: UUID | None = None,
    family_id: UUID | None = None,
    place_id: UUID | None = Query(default=None, description="Taken or made at this place"),
    place_inside: bool = Query(
        default=False, description="With place_id: also at the places that lie or lay in it"
    ),
    year_from: int | None = Query(
        default=None,
        ge=dates.MIN_YEAR,
        le=dates.MAX_YEAR,
        description="Dated in or after (by the year the date sorts in)",
    ),
    year_to: int | None = Query(default=None, ge=dates.MIN_YEAR, le=dates.MAX_YEAR),
    unlinked: bool = Query(default=False, description="Only media linked to nothing"),
    sort: MediaSort = Query(
        default=MediaSort.DATE, description="date: oldest first, undated last; recent: newest"
    ),
    limit: int = Query(default=60, ge=1, le=200),
    cursor: str | None = Query(default=None, max_length=2048),
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await queries.list_media(
        q=q,
        kind=kind,
        person_id=person_id,
        event_id=event_id,
        source_id=source_id,
        family_id=family_id,
        place_id=place_id,
        place_inside=place_inside,
        year_from=year_from,
        year_to=year_to,
        unlinked=unlinked,
        sort=sort,
        limit=limit,
        cursor=cursor,
        workspace=workspace,
        db=db,
    )


@router.get("/media/{media_id}", response_model=MediaOut, responses=_errors(errors.MEDIA_NOT_FOUND))
async def get_media(
    media_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await queries.get_media(media_id=media_id, workspace=workspace, db=db)


@router.patch(
    "/media/{media_id}",
    response_model=MediaOut,
    responses=_errors(errors.MEDIA_NOT_FOUND, errors.PLACE_NOT_FOUND, errors.MEDIA_KIND_MISMATCH),
)
async def update_media(
    media_id: UUID,
    payload: MediaPatch,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.update_media(media_id, payload, workspace, db, mutation_uow_factory(db))


@router.delete(
    "/media/{media_id}",
    response_model=MediaDeletedOut,
    responses=_errors(errors.MEDIA_NOT_FOUND),
)
async def delete_media(
    media_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
    store: FileStore = Depends(get_file_store),
):
    """With its links, its files and the portraits cut from it."""

    return await commands.delete_media(media_id, workspace, db, mutation_uow_factory(db), store)


@router.post(
    "/media/{media_id}/links",
    response_model=MediaOut,
    status_code=201,
    responses=_errors(
        errors.MEDIA_NOT_FOUND,
        *_TARGET_ERRORS,
        errors.MEDIA_LINK_DUPLICATE,
        errors.REGION_NEEDS_IMAGE,
    ),
)
async def add_link(
    media_id: UUID,
    payload: MediaLinkIn,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """Show the media with a person, event, source or family."""

    return await commands.add_link(media_id, payload, workspace, db, mutation_uow_factory(db))


@router.patch(
    "/media/{media_id}/links/{link_id}",
    response_model=MediaOut,
    responses=_errors(
        errors.MEDIA_NOT_FOUND,
        errors.MEDIA_LINK_NOT_FOUND,
        errors.REGION_NEEDS_IMAGE,
        errors.REGION_NEEDS_PERSON,
    ),
)
async def update_link(
    media_id: UUID,
    link_id: UUID,
    payload: MediaLinkPatch,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """Move it among its target's media, or set where the person is on it."""

    return await commands.update_link(
        media_id, link_id, payload, workspace, db, mutation_uow_factory(db)
    )


@router.delete(
    "/media/{media_id}/links/{link_id}",
    response_model=MediaOut,
    responses=_errors(errors.MEDIA_NOT_FOUND, errors.MEDIA_LINK_NOT_FOUND),
)
async def delete_link(
    media_id: UUID,
    link_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
    store: FileStore = Depends(get_file_store),
):
    """The media stays; a portrait the person had from it goes."""

    return await commands.delete_link(
        media_id, link_id, workspace, db, mutation_uow_factory(db), store
    )


@router.get(
    "/media/{media_id}/file",
    response_class=Response,
    responses={
        **_binary_response(*sorted(IMAGE_TYPES), PDF_TYPE, TEXT_TYPE),
        **_errors(errors.MEDIA_NOT_FOUND, errors.MEDIA_FILE_NOT_FOUND),
    },
)
async def media_file(
    request: Request,
    media_id: UUID,
    download: bool = Query(default=False, description="Content-Disposition: attachment"),
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
    store: FileStore = Depends(get_file_store),
):
    """The file exactly as uploaded (with its metadata)."""

    stored = await queries.read_file(media_id, Variant.ORIGINAL, workspace, db, store)
    return _file_response(request, stored, "attachment" if download else "inline")


@router.get(
    "/media/{media_id}/thumbnail",
    response_class=Response,
    responses={
        **_binary_response(VARIANT_TYPE),
        **_errors(errors.MEDIA_NOT_FOUND, errors.MEDIA_FILE_NOT_FOUND),
    },
)
async def media_thumbnail(
    request: Request,
    media_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
    store: FileStore = Depends(get_file_store),
):
    """480 px, upright, without metadata; an image's only (404 for a PDF)."""

    return _file_response(
        request, await queries.read_file(media_id, Variant.THUMBNAIL, workspace, db, store)
    )


@router.get(
    "/media/{media_id}/preview",
    response_class=Response,
    responses={
        **_binary_response(VARIANT_TYPE),
        **_errors(errors.MEDIA_NOT_FOUND, errors.MEDIA_FILE_NOT_FOUND),
    },
)
async def media_preview(
    request: Request,
    media_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
    store: FileStore = Depends(get_file_store),
):
    """1600 px for the viewer, upright, without metadata."""

    return _file_response(
        request, await queries.read_file(media_id, Variant.PREVIEW, workspace, db, store)
    )


@router.get(
    "/portraits/{portrait_id}",
    response_class=Response,
    responses={**_binary_response(VARIANT_TYPE), **_errors(errors.PORTRAIT_NOT_FOUND)},
)
async def portrait_file(
    request: Request,
    portrait_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
    store: FileStore = Depends(get_file_store),
):
    """A person's 256 px square (its url is a person summary's ``portrait_url``)."""

    return _file_response(request, await queries.read_portrait(portrait_id, workspace, db, store))


@router.put(
    "/people/{person_id}/portrait",
    response_model=PortraitOut,
    responses=_errors(
        errors.PERSON_NOT_FOUND,
        errors.MEDIA_NOT_FOUND,
        errors.MEDIA_FILE_NOT_FOUND,
        errors.PORTRAIT_NOT_LINKED,
        errors.PORTRAIT_NOT_IMAGE,
        errors.PORTRAIT_NOT_SQUARE,
        errors.PORTRAIT_TOO_SMALL,
        errors.FILE_UNSUPPORTED,
        INSUFFICIENT_STORAGE,
    ),
)
async def set_portrait(
    person_id: UUID,
    payload: PortraitIn,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
    store: FileStore = Depends(get_file_store),
):
    """Cut a square from a photo linked to the person; it replaces the old one."""

    return await commands.set_portrait(
        person_id, payload, workspace, db, mutation_uow_factory(db), store
    )


@router.delete(
    "/people/{person_id}/portrait",
    response_model=PortraitDeletedOut,
    responses=_errors(errors.PERSON_NOT_FOUND, errors.PORTRAIT_NOT_FOUND),
)
async def delete_portrait(
    person_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
    store: FileStore = Depends(get_file_store),
):
    """Back to the placeholder; the photo and its link stay."""

    return await commands.delete_portrait(person_id, workspace, db, mutation_uow_factory(db), store)
