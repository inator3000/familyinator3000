from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from inator_backend_kit.context import OperationContext
from inator_backend_kit.http_error_responses import application_error_responses
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.families import commands, queries
from app.contracts.families import (
    ChildAdd,
    ChildPatch,
    ChildRemovedOut,
    FamilyCreate,
    FamilyDeletedOut,
    FamilyOut,
    FamilyPatch,
)
from app.transport.dependencies import get_db, get_family_context, mutation_uow_factory
from app.transport.http.people import GRAPH_ERRORS
from app.transport.http_errors import APPLICATION_ERROR_CATALOG

router = APIRouter(tags=["families"])


def _errors(*codes: str) -> dict:
    return application_error_responses(APPLICATION_ERROR_CATALOG, *codes)


@router.post(
    "/families",
    response_model=FamilyOut,
    status_code=201,
    responses=_errors(
        errors.PERSON_NOT_FOUND, errors.DUPLICATE_PAIR, errors.FAMILY_EMPTY, *GRAPH_ERRORS
    ),
)
async def create_family(
    payload: FamilyCreate,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """409 ``family.duplicate_pair`` (with ``params.family_id``) when the two
    partners already have a family."""

    return await commands.create_family(
        payload=payload, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )


@router.get(
    "/families/{family_id}", response_model=FamilyOut, responses=_errors(errors.FAMILY_NOT_FOUND)
)
async def get_family(
    family_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await queries.get_family(family_id=family_id, workspace=workspace, db=db)


@router.patch(
    "/families/{family_id}",
    response_model=FamilyOut,
    responses=_errors(
        errors.RECORD_CHANGED,
        errors.FAMILY_NOT_FOUND,
        errors.PERSON_NOT_FOUND,
        errors.DUPLICATE_PAIR,
        errors.FAMILY_EMPTY,
        *GRAPH_ERRORS,
    ),
)
async def update_family(
    family_id: UUID,
    payload: FamilyPatch,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.update_family(
        family_id=family_id,
        payload=payload,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
    )


@router.delete(
    "/families/{family_id}",
    response_model=FamilyDeletedOut,
    responses=_errors(errors.FAMILY_NOT_FOUND),
)
async def delete_family(
    family_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """The union, its child links and its events go; the people stay."""

    return await commands.delete_family(
        family_id=family_id, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )


@router.post(
    "/families/{family_id}/children",
    response_model=FamilyOut,
    status_code=201,
    responses=_errors(errors.FAMILY_NOT_FOUND, errors.PERSON_NOT_FOUND, *GRAPH_ERRORS),
)
async def add_child(
    family_id: UUID,
    payload: ChildAdd,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.add_child(
        family_id=family_id,
        payload=payload,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
    )


@router.patch(
    "/families/{family_id}/children/{person_id}",
    response_model=FamilyOut,
    responses=_errors(
        errors.RECORD_CHANGED, errors.FAMILY_NOT_FOUND, errors.CHILD_NOT_FOUND, *GRAPH_ERRORS
    ),
)
async def update_child(
    family_id: UUID,
    person_id: UUID,
    payload: ChildPatch,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.update_child(
        family_id=family_id,
        person_id=person_id,
        payload=payload,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
    )


@router.delete(
    "/families/{family_id}/children/{person_id}",
    response_model=ChildRemovedOut,
    responses=_errors(errors.FAMILY_NOT_FOUND, errors.CHILD_NOT_FOUND),
)
async def remove_child(
    family_id: UUID,
    person_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """A family left with no partner and no child is deleted."""

    return await commands.remove_child(
        family_id=family_id,
        person_id=person_id,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
    )
