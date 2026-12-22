from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from inator_backend_kit.context import OperationContext
from inator_backend_kit.http_error_responses import application_error_responses
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.events import commands, queries
from app.contracts.event_pages import EventPageOut
from app.contracts.events import EventCreate, EventDeletedOut, EventOut, EventPatch, PreferredIn
from app.transport.dependencies import get_db, get_family_context, mutation_uow_factory
from app.transport.http_errors import APPLICATION_ERROR_CATALOG

router = APIRouter(tags=["events"])

_PARTICIPANT_ERRORS = (
    errors.PERSON_NOT_FOUND,
    errors.FAMILY_NOT_FOUND,
    errors.PRINCIPAL_REQUIRED,
    errors.PRINCIPAL_KIND,
    errors.DUPLICATE_PARTICIPANT,
    errors.SOURCE_NOT_FOUND,
    errors.REPOSITORY_NOT_FOUND,
    errors.PLACE_NOT_FOUND,
)


def _errors(*codes: str) -> dict:
    return application_error_responses(APPLICATION_ERROR_CATALOG, *codes)


@router.post(
    "/events",
    response_model=EventOut,
    status_code=201,
    responses=_errors(errors.NOT_THIS_FACTS_CITATION, *_PARTICIPANT_ERRORS),
)
async def create_event(
    payload: EventCreate,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """The first event of a type becomes its principals' preferred one."""

    return await commands.create_event(
        payload=payload, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )


@router.get(
    "/events/{event_id}", response_model=EventPageOut, responses=_errors(errors.EVENT_NOT_FOUND)
)
async def get_event(
    event_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await queries.get_event(event_id=event_id, workspace=workspace, db=db)


@router.patch(
    "/events/{event_id}",
    response_model=EventOut,
    responses=_errors(
        errors.RECORD_CHANGED,
        errors.EVENT_NOT_FOUND,
        errors.CUSTOM_TYPE,
        errors.NOT_THIS_FACTS_CITATION,
        *_PARTICIPANT_ERRORS,
    ),
)
async def update_event(
    event_id: UUID,
    payload: EventPatch,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.update_event(
        event_id=event_id,
        payload=payload,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
    )


@router.delete(
    "/events/{event_id}", response_model=EventDeletedOut, responses=_errors(errors.EVENT_NOT_FOUND)
)
async def delete_event(
    event_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.delete_event(
        event_id=event_id, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )


@router.post(
    "/events/{event_id}/preferred",
    response_model=EventOut,
    responses=_errors(errors.EVENT_NOT_FOUND, errors.NOT_A_PRINCIPAL),
)
async def set_preferred(
    event_id: UUID,
    payload: PreferredIn,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """Make this the principal's preferred event of its type (the one
    lifespans and the tree use); the others of that type stop being it."""

    return await commands.set_preferred(
        event_id=event_id,
        payload=payload,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
    )
