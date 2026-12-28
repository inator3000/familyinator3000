"""The GEDCOM upload: the one import route that makes several awaited calls.

It reads its body itself, after authentication and the checks that need no
body (``admit_import``: another import running, a declared length over the
limit, the disk reserve; then the read transaction is closed), streams it
to disk outside any transaction, then reads it for the preview. The kit
caps the body at the ASGI boundary (``request_body_limit``), and
``stream_request_body`` tells it that only a little of the body is in
memory, so other uploads do not wait for an import. What a request reads
back from the file on disk is bounded apart: one preview (``read_slot``) and
the files of one ZIP (``files_slot``) at a time.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from inator_backend_kit import (
    read_multipart_form,
    request_body_limit,
    stream_request_body,
    uuid7,
)
from inator_backend_kit.context import OperationContext
from inator_backend_kit.disk_space import INSUFFICIENT_STORAGE
from inator_backend_kit.http_error_responses import application_error_responses
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import UploadFile

from app import config
from app.application import errors
from app.application.imports import attach, commands
from app.application.media import commands as media_commands
from app.contracts.imports import AttachOut, ImportOut
from app.infrastructure.file_store import get_file_store
from app.infrastructure.import_archives import get_import_archives
from app.ports.files import FileLimits, FileStore
from app.ports.imports import ImportArchives, ImportLimits
from app.transport.dependencies import (
    get_db,
    get_family_context,
    get_file_limits,
    get_import_context,
    get_import_limits,
    mutation_uow_factory,
)
from app.transport.http_errors import APPLICATION_ERROR_CATALOG

router = APIRouter(tags=["imports"])


def _declared_length(request: Request) -> int | None:
    value = request.headers.get("content-length")
    return int(value) if value is not None and value.isdigit() else None


@router.post(
    "/imports/gedcom",
    response_model=ImportOut,
    status_code=201,
    responses=application_error_responses(
        APPLICATION_ERROR_CATALOG,
        errors.IMPORT_IN_PROGRESS,
        errors.IMPORT_TOO_LARGE,
        errors.IMPORT_UNREADABLE,
        INSUFFICIENT_STORAGE,
    ),
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            },
        }
    },
)
@request_body_limit(config.FAMILY_IMPORT_MAX_BYTES)
async def upload_gedcom(
    request: Request,
    name: Annotated[str | None, Query(max_length=255)] = None,
    workspace: OperationContext = Depends(get_import_context),
    db: AsyncSession = Depends(get_db),
    archives: ImportArchives = Depends(get_import_archives),
    limits: ImportLimits = Depends(get_import_limits),
    file_limits: FileLimits = Depends(get_file_limits),
):
    """Upload a GEDCOM file (``.ged``, 5.5.1 or 7.0) or a ZIP holding one with
    its media (``.zip``, ``.gdz``) as the raw body, and get its preview.
    Nothing is written until the import is started."""

    await commands.admit_import(_declared_length(request), workspace, db, archives, limits)
    import_id = uuid7()
    size = await commands.receive_upload(
        stream_request_body(request), import_id, workspace, archives, limits
    )
    return await commands.create_import(
        import_id,
        name,
        size,
        workspace,
        db,
        mutation_uow_factory(db),
        archives,
        limits,
        file_limits,
    )


def _entry_id(value: object) -> UUID | None:
    if not value:
        return None
    try:
        return UUID(str(value))
    except ValueError as error:
        raise errors.missing_media_not_found() from error


_ATTACH_ERRORS = application_error_responses(
    APPLICATION_ERROR_CATALOG,
    errors.MEDIA_LIMIT,
    errors.IMPORT_IN_PROGRESS,
    errors.MISSING_MEDIA_NOT_FOUND,
    errors.FILE_MISSING,
    errors.FILE_TOO_LARGE,
    errors.TOO_MANY_FILES,
    errors.NOT_MULTIPART,
    INSUFFICIENT_STORAGE,
)


@router.post(
    "/missing-media/files",
    response_model=AttachOut,
    responses=_ATTACH_ERRORS,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {
                            "file": {"type": "string", "format": "binary"},
                            "entry_id": {
                                "type": "string",
                                "format": "uuid",
                                "description": "The missing file it is, whatever its name",
                            },
                        },
                    }
                }
            },
        }
    },
)
@request_body_limit(config.FAMILY_FILE_MAX_BYTES + 1024 * 1024)
async def attach_missing_file(
    request: Request,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
    store: FileStore = Depends(get_file_store),
    limits: FileLimits = Depends(get_file_limits),
):
    """Upload one file an import was missing: it becomes the media item of ``entry_id``, or
    of the missing entries with its name, with their links. A name that fits entries with
    different paths is ``undecided``."""

    await media_commands.admit_upload(workspace, db, store, limits)
    form = await read_multipart_form(
        request,
        malformed=errors.file_missing,
        not_multipart=errors.not_multipart,
        max_files=2,
        max_fields=4,
        max_part_size=64 * 1024,
    )
    try:
        files = [value for value in form.getlist("file") if isinstance(value, UploadFile)]
        if not files:
            raise errors.file_missing()
        if len(files) > 1:
            raise errors.too_many_files(1)
        data = await files[0].read(limits.max_bytes + 1)
        if len(data) > limits.max_bytes:
            raise errors.file_too_large(limits.max_bytes, 0)
        name = files[0].filename
        entry_id = _entry_id(form.get("entry_id"))
    finally:
        await form.close()
    return await attach.attach_file(
        name, data, workspace, db, mutation_uow_factory(db), store, limits, entry_id
    )


@router.post(
    "/missing-media/zip",
    response_model=AttachOut,
    responses=application_error_responses(
        APPLICATION_ERROR_CATALOG,
        errors.MEDIA_LIMIT,
        errors.IMPORT_IN_PROGRESS,
        errors.IMPORT_TOO_LARGE,
        errors.IMPORT_UNREADABLE,
        INSUFFICIENT_STORAGE,
    ),
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
@request_body_limit(config.FAMILY_IMPORT_MAX_BYTES)
async def attach_missing_zip(
    request: Request,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
    archives: ImportArchives = Depends(get_import_archives),
    store: FileStore = Depends(get_file_store),
    limits: ImportLimits = Depends(get_import_limits),
    file_limits: FileLimits = Depends(get_file_limits),
):
    """Upload a ZIP with the files an import was missing (the program's
    media folder, or the whole package again): each missing entry is looked
    up in it by its original path."""

    await media_commands.admit_upload(workspace, db, store, file_limits)
    upload_id = uuid7()
    await commands.receive_upload(
        stream_request_body(request), upload_id, workspace, archives, limits
    )
    try:
        return await attach.attach_zip(
            archives.path(workspace.workspace_id, upload_id),
            workspace,
            db,
            mutation_uow_factory(db),
            store,
            file_limits,
            limits.max_entries,
        )
    finally:
        archives.remove(workspace.workspace_id, upload_id)
