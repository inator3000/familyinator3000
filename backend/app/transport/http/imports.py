"""GEDCOM imports: the history, one import, its character set, start,
cancel, undo and discard. The upload lives in ``import_uploads``."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Body, Depends
from inator_backend_kit.context import OperationContext
from inator_backend_kit.http_error_responses import application_error_responses
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.imports import commands, missing, waiting
from app.contracts.imports import (
    ImportActivityOut,
    ImportDeletedOut,
    ImportEncodingIn,
    ImportListOut,
    ImportOut,
    ImportStartIn,
    MissingMediaDeletedOut,
    MissingMediaListOut,
    UndecidedChoiceIn,
    UndecidedChosenOut,
    UndecidedMediaOut,
    UndoCountsOut,
)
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


def _errors(*codes: str) -> dict:
    return application_error_responses(APPLICATION_ERROR_CATALOG, *codes)


@router.get("/missing-media", response_model=MissingMediaListOut)
async def list_missing_media(
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """Media files imports pointed to that were not uploaded (the first 200)."""

    return await missing.list_missing(workspace, db)


@router.delete(
    "/missing-media",
    response_model=MissingMediaDeletedOut,
    responses=_errors(errors.IMPORT_IN_PROGRESS),
)
async def delete_all_missing_media(
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """Forget every missing media file: the entries and where they were shown.
    The people, events and sources stay."""

    return await missing.delete_all_missing(workspace, db, mutation_uow_factory(db))


@router.get("/missing-media/undecided", response_model=UndecidedMediaOut)
async def list_undecided_media(
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """Photos uploaded for the missing files, or found in an import's ZIP, whose name fits
    several of them, with the paths each may be and what those were shown with."""

    return await waiting.list_waiting(workspace, db)


@router.post(
    "/missing-media/undecided/{media_id}",
    response_model=UndecidedChosenOut,
    responses=_errors(
        errors.MISSING_MEDIA_NOT_WAITING,
        errors.MISSING_MEDIA_NOT_FOUND,
        errors.IMPORT_IN_PROGRESS,
    ),
)
async def choose_undecided_media(
    media_id: UUID,
    payload: UndecidedChoiceIn,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
    store: FileStore = Depends(get_file_store),
):
    """Say which missing files the photo is: one, several or none of them."""

    return await waiting.choose(
        media_id, payload.entry_ids, workspace, db, mutation_uow_factory(db), store
    )


@router.delete(
    "/missing-media/{entry_id}",
    response_model=MissingMediaDeletedOut,
    responses=_errors(errors.MISSING_MEDIA_NOT_FOUND, errors.IMPORT_IN_PROGRESS),
)
async def delete_missing_media(
    entry_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """Forget one missing media file: the entry and where it was shown."""

    return await missing.delete_missing(entry_id, workspace, db, mutation_uow_factory(db))


@router.get("/imports/active", response_model=ImportActivityOut)
async def import_activity(
    workspace: OperationContext = Depends(get_import_context),
    db: AsyncSession = Depends(get_db),
):
    """Whether an import or undo runs now: meanwhile the archive is read-only and every
    archive write answers 409 ``import.in_progress`` (every page shows it; poll it)."""

    return await commands.import_activity(workspace, db)


@router.get("/imports", response_model=ImportListOut)
async def list_imports(
    workspace: OperationContext = Depends(get_import_context),
    db: AsyncSession = Depends(get_db),
):
    """The import history, newest first: what each brought and who imported it."""

    return await commands.list_imports(workspace, db)


@router.get(
    "/imports/{import_id}", response_model=ImportOut, responses=_errors(errors.IMPORT_NOT_FOUND)
)
async def get_import(
    import_id: UUID,
    workspace: OperationContext = Depends(get_import_context),
    db: AsyncSession = Depends(get_db),
):
    """One import with its preview and its progress (poll it while it runs)."""

    return await commands.get_import(import_id, workspace, db)


@router.post(
    "/imports/{import_id}/encoding",
    response_model=ImportOut,
    responses=_errors(
        errors.IMPORT_NOT_FOUND, errors.IMPORT_NOT_STARTABLE, errors.IMPORT_UNREADABLE
    ),
)
async def change_encoding(
    import_id: UUID,
    payload: ImportEncodingIn,
    workspace: OperationContext = Depends(get_import_context),
    db: AsyncSession = Depends(get_db),
    archives: ImportArchives = Depends(get_import_archives),
    limits: ImportLimits = Depends(get_import_limits),
    file_limits: FileLimits = Depends(get_file_limits),
):
    """Read a previewed file again in another character set."""

    return await commands.change_encoding(
        import_id,
        payload.encoding.value if payload.encoding else None,
        workspace,
        db,
        mutation_uow_factory(db),
        archives,
        limits,
        file_limits,
    )


@router.post(
    "/imports/{import_id}/start",
    response_model=ImportOut,
    responses=_errors(
        errors.IMPORT_NOT_FOUND,
        errors.IMPORT_IN_PROGRESS,
        errors.IMPORT_NOT_STARTABLE,
        errors.IMPORT_RELATION,
    ),
)
async def start_import(
    import_id: UUID,
    payload: ImportStartIn | None = Body(default=None),
    workspace: OperationContext = Depends(get_import_context),
    db: AsyncSession = Depends(get_db),
):
    """Import the previewed file as new records, in the background; ``relations`` picks
    the claim to keep where the preview's ``relation_conflicts`` disagree."""

    return await commands.start_import(import_id, workspace, db, mutation_uow_factory(db), payload)


@router.post(
    "/imports/{import_id}/cancel",
    response_model=ImportOut,
    responses=_errors(errors.IMPORT_NOT_FOUND, errors.IMPORT_NOT_RUNNING),
)
async def cancel_import(
    import_id: UUID,
    workspace: OperationContext = Depends(get_import_context),
    db: AsyncSession = Depends(get_db),
):
    """Stop a running import; what it wrote so far is removed."""

    return await commands.cancel_import(import_id, workspace, db, mutation_uow_factory(db))


@router.get(
    "/imports/{import_id}/undo",
    response_model=UndoCountsOut,
    responses=_errors(errors.IMPORT_NOT_FOUND, errors.IMPORT_NOT_UNDOABLE),
)
async def undo_preview(
    import_id: UUID,
    workspace: OperationContext = Depends(get_import_context),
    db: AsyncSession = Depends(get_db),
):
    """What undoing the import would delete (for the confirmation)."""

    return await commands.undo_preview(import_id, workspace, db)


@router.post(
    "/imports/{import_id}/undo",
    response_model=ImportOut,
    responses=_errors(
        errors.IMPORT_NOT_FOUND,
        errors.IMPORT_IN_PROGRESS,
        errors.IMPORT_NOT_UNDOABLE,
        errors.IMPORT_CHANGED,
    ),
)
async def undo_import(
    import_id: UUID,
    workspace: OperationContext = Depends(get_import_context),
    db: AsyncSession = Depends(get_db),
):
    """Delete everything the import created, in the background; 409 ``import.changed``
    once any of it was touched since."""

    return await commands.undo_import(import_id, workspace, db, mutation_uow_factory(db))


@router.delete(
    "/imports/{import_id}",
    response_model=ImportDeletedOut,
    responses=_errors(
        errors.IMPORT_NOT_FOUND, errors.IMPORT_IN_PROGRESS, errors.IMPORT_NOT_STARTABLE
    ),
)
async def delete_import(
    import_id: UUID,
    workspace: OperationContext = Depends(get_import_context),
    db: AsyncSession = Depends(get_db),
    archives: ImportArchives = Depends(get_import_archives),
):
    """Discard an upload that was never imported, with its file."""

    return await commands.delete_import(
        import_id, workspace, db, mutation_uow_factory(db), archives
    )
