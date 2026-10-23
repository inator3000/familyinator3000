"""The multipart upload: the one media route that makes several awaited calls.

The route reads its body itself, after authentication and the checks that
need no body (``admit_upload``: the media limit, the disk reserve, then the
read transaction is closed): an anonymous client or a full disk is answered
before a byte of a file is spooled, and no transaction stays open while a
slow client sends them. So it admits, reads, then runs the command: three
calls on purpose, kept in this module apart from the one-call routes of
``media``. The kit caps the body at the ASGI boundary
(``request_body_limit``) a little above the per-file limit, for the
multipart framing: several files in one upload share that limit, so the
frontend sends one file per request (each with its own progress).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.exceptions import RequestValidationError
from inator_backend_kit import read_multipart_form, request_body_limit
from inator_backend_kit.context import OperationContext
from inator_backend_kit.disk_space import INSUFFICIENT_STORAGE
from inator_backend_kit.http_error_responses import application_error_responses
from pydantic import TypeAdapter, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import UploadFile

from app import config
from app.application import errors
from app.application.media import commands
from app.contracts.media import MediaKind, MediaLinkIn, MediaUploadOut, Title
from app.infrastructure.file_store import get_file_store
from app.ports.files import FileLimits, FileStore
from app.transport.dependencies import (
    get_db,
    get_family_context,
    get_file_limits,
    mutation_uow_factory,
)
from app.transport.http_errors import APPLICATION_ERROR_CATALOG

router = APIRouter(tags=["media"])

# The multipart framing and the small text fields around the files.
_MULTIPART_OVERHEAD_BYTES = 1024 * 1024
_UPLOAD_BODY_LIMIT = config.FAMILY_FILE_MAX_BYTES + _MULTIPART_OVERHEAD_BYTES
_TARGET_FIELDS = ("person_id", "event_id", "source_id", "family_id")
_TITLE = TypeAdapter(Title)
_PLACE = TypeAdapter(UUID)

_UPLOAD_ERRORS = application_error_responses(
    APPLICATION_ERROR_CATALOG,
    errors.MEDIA_LIMIT,
    errors.MEDIA_LINK_DUPLICATE,
    errors.FILE_MISSING,
    errors.FILE_TOO_LARGE,
    errors.TOO_MANY_FILES,
    errors.FILE_UNSUPPORTED,
    errors.NOT_MULTIPART,
    errors.PERSON_NOT_FOUND,
    errors.EVENT_NOT_FOUND,
    errors.SOURCE_NOT_FOUND,
    errors.FAMILY_NOT_FOUND,
    errors.PLACE_NOT_FOUND,
    INSUFFICIENT_STORAGE,
)

_UPLOAD_BODY = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file"],
                    "properties": {
                        "file": {
                            "type": "array",
                            "items": {"type": "string", "format": "binary"},
                            "description": "One or several files, each a field named file",
                        },
                        "kind": {"type": "string", "enum": [kind.value for kind in MediaKind]},
                        "title": {
                            "type": "string",
                            "minLength": 1,
                            "maxLength": 500,
                            "description": "For a single file; else each file's name",
                        },
                        **{
                            field: {
                                "type": "string",
                                "format": "uuid",
                                "description": "Link every file to this target",
                            }
                            for field in _TARGET_FIELDS
                        },
                        "place_id": {
                            "type": "string",
                            "format": "uuid",
                            "description": "Every file was taken or made at this place",
                        },
                    },
                }
            }
        },
    }
}


async def _read_upload(
    request: Request, limits: FileLimits
) -> tuple[list[commands.Upload], commands.UploadMeta]:
    """The multipart fields ``file`` (one or several) and the text fields."""

    # Over the route's body limit: the kit's 413, not a malformed form.
    form = await read_multipart_form(
        request,
        malformed=errors.file_missing,
        not_multipart=errors.not_multipart,
        max_files=limits.upload_files_max + 1,
        max_fields=16,
        max_part_size=64 * 1024,
    )
    try:
        files = [value for value in form.getlist("file") if isinstance(value, UploadFile)]
        if not files:
            raise errors.file_missing()
        if len(files) > limits.upload_files_max:
            raise errors.too_many_files(limits.upload_files_max)
        uploads = []
        total = 0
        for index, file in enumerate(files):
            data = await file.read(limits.max_bytes + 1)
            total += len(data)
            if len(data) > limits.max_bytes or total > limits.max_bytes:
                raise errors.file_too_large(limits.max_bytes, index)
            if not data:
                raise errors.unsupported_file(index)
            uploads.append(commands.Upload(file_name=file.filename, data=data))
        fields = {key: value for key, value in form.items() if isinstance(value, str)}
    finally:
        await form.close()
    try:
        kind = MediaKind(fields.get("kind") or MediaKind.PHOTO.value)
        title = _TITLE.validate_python(fields["title"]) if fields.get("title") else None
    except ValidationError as error:
        raise _invalid(error, "title") from error
    except ValueError as error:
        details = [{"type": "enum", "loc": ("body", "kind"), "msg": str(error), "input": None}]
        raise RequestValidationError(details) from error
    try:
        targets = {key: fields[key] for key in _TARGET_FIELDS if fields.get(key)}
        link = MediaLinkIn.model_validate(targets) if targets else None
    except ValidationError as error:
        raise _invalid(error) from error
    try:
        place_id = _PLACE.validate_python(fields["place_id"]) if fields.get("place_id") else None
    except ValidationError as error:
        raise _invalid(error, "place_id") from error
    return uploads, commands.UploadMeta(kind=kind, title=title, link=link, place_id=place_id)


def _invalid(error: ValidationError, *field: str) -> RequestValidationError:
    """A form field's errors, located in the body as a JSON field's are."""

    return RequestValidationError(
        [
            {**item, "loc": ("body", *field, *item["loc"])}
            for item in error.errors(include_url=False)
        ]
    )


@router.post(
    "/media",
    response_model=MediaUploadOut,
    status_code=201,
    responses=_UPLOAD_ERRORS,
    openapi_extra=_UPLOAD_BODY,
)
@request_body_limit(_UPLOAD_BODY_LIMIT)
async def upload_media(
    request: Request,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
    store: FileStore = Depends(get_file_store),
    limits: FileLimits = Depends(get_file_limits),
):
    """Add photos (JPEG, PNG, WebP, AVIF), scans (those or PDF) or documents
    (those, PDF or UTF-8 text), judged by their bytes, never by their name or
    Content-Type. One refused file refuses the upload: ``params.path`` names
    it (``file.<n>``)."""

    await commands.admit_upload(workspace, db, store, limits)
    uploads, meta = await _read_upload(request, limits)
    return await commands.upload_media(
        uploads, meta, workspace, db, mutation_uow_factory(db), store, limits
    )
