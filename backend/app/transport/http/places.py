from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from inator_backend_kit.context import OperationContext
from inator_backend_kit.dependency_error_responses import cursor_error_responses
from inator_backend_kit.http_error_responses import application_error_responses
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.places import commands, queries
from app.contracts.place_refs import PlaceType
from app.contracts.places import (
    PlaceCoordinates,
    PlaceCreate,
    PlaceDeletedOut,
    PlaceEventPageOut,
    PlaceMergedOut,
    PlaceMergeIn,
    PlaceOut,
    PlacePageOut,
    PlacePatch,
    PlacePeoplePageOut,
    PlacePeoplePart,
    PlaceSort,
)
from app.transport.dependencies import get_db, get_family_context, mutation_uow_factory
from app.transport.http_errors import APPLICATION_ERROR_CATALOG

router = APIRouter(tags=["places"])


def _errors(*codes: str) -> dict:
    return application_error_responses(APPLICATION_ERROR_CATALOG, *codes)


@router.get("/places", response_model=PlacePageOut, responses=cursor_error_responses())
async def list_places(
    q: str | None = Query(
        default=None,
        max_length=200,
        description="Words found in any of a place's names, of any time, any case, accents "
        "and script",
    ),
    type: PlaceType | None = None,
    coordinates: PlaceCoordinates | None = Query(
        default=None,
        description="with / without its own latitude and longitude (the Map's «N places have no"
        " coordinates»)",
    ),
    sort: PlaceSort = Query(
        default=PlaceSort.NAME,
        description="name (today's); people: most people with an event here (or inside) first",
    ),
    limit: int = Query(default=50, ge=1, le=200),
    cursor: str | None = Query(default=None, max_length=2048),
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await queries.list_places(
        q=q,
        type=type,
        coordinates=coordinates,
        sort=sort,
        limit=limit,
        cursor=cursor,
        workspace=workspace,
        db=db,
    )


@router.post(
    "/places",
    response_model=PlaceOut,
    status_code=201,
    responses=_errors(errors.PLACE_NOT_FOUND, errors.PLACE_CYCLE),
)
async def create_place(
    payload: PlaceCreate,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.create_place(
        payload=payload, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )


@router.get(
    "/places/{place_id}", response_model=PlaceOut, responses=_errors(errors.PLACE_NOT_FOUND)
)
async def get_place(
    place_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await queries.get_place(place_id=place_id, workspace=workspace, db=db)


@router.get(
    "/places/{place_id}/events",
    response_model=PlaceEventPageOut,
    responses={**_errors(errors.PLACE_NOT_FOUND), **cursor_error_responses()},
)
async def list_place_events(
    place_id: UUID,
    limit: int = Query(default=50, ge=1, le=200),
    cursor: str | None = Query(default=None, max_length=2048),
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await queries.place_events(place_id, cursor, limit, workspace, db)


@router.get(
    "/places/{place_id}/people",
    response_model=PlacePeoplePageOut,
    responses={**_errors(errors.PLACE_NOT_FOUND), **cursor_error_responses()},
)
async def list_place_people(
    place_id: UUID,
    part: PlacePeoplePart = Query(
        default=PlacePeoplePart.ALL,
        description="all: everyone with an event here; born, married, died: those with that one",
    ),
    limit: int = Query(default=50, ge=1, le=200),
    cursor: str | None = Query(default=None, max_length=2048),
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await queries.place_people(place_id, part, cursor, limit, workspace, db)


@router.patch(
    "/places/{place_id}",
    response_model=PlaceOut,
    responses=_errors(errors.RECORD_CHANGED, errors.PLACE_NOT_FOUND, errors.PLACE_CYCLE),
)
async def update_place(
    place_id: UUID,
    payload: PlacePatch,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.update_place(
        place_id=place_id,
        payload=payload,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
    )


@router.delete(
    "/places/{place_id}",
    response_model=PlaceDeletedOut,
    responses=_errors(errors.PLACE_NOT_FOUND, errors.PLACE_IN_USE),
)
async def delete_place(
    place_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """A place in use (events, sources, places inside it) is 409; merge it instead."""

    return await commands.delete_place(
        place_id=place_id, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )


MERGE_ERRORS = (errors.PLACE_NOT_FOUND, errors.PLACE_MERGE_SELF, errors.PLACE_CYCLE)


@router.post(
    "/places/{place_id}/merge-preview",
    response_model=PlaceMergedOut,
    responses=_errors(*MERGE_ERRORS),
)
async def preview_place_merge(
    place_id: UUID,
    payload: PlaceMergeIn,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """What merging the place into ``into`` would do, changing nothing: the place that stays
    as it would be and what moves. Refused like the merge itself."""

    return await commands.merge_places(
        place_id=place_id,
        payload=payload,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
        preview=True,
    )


@router.post(
    "/places/{place_id}/merge",
    response_model=PlaceMergedOut,
    responses=_errors(*MERGE_ERRORS),
)
async def merge_place(
    place_id: UUID,
    payload: PlaceMergeIn,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """Moves the place's names, jurisdictions, places inside it, events, sources and photos
    to ``into`` and adds its note to that place's, then deletes it; answers with ``into``.
    ``into`` keeps its type and its coordinates, and takes the merged place's coordinates
    only if it has none. The merged place's id then reads as ``into`` (``GET /places/{id}``).
    Cannot be undone."""

    return await commands.merge_places(
        place_id=place_id,
        payload=payload,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
    )
