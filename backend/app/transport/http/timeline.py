from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from inator_backend_kit.context import OperationContext
from inator_backend_kit.dependency_error_responses import cursor_error_responses
from inator_backend_kit.http_error_responses import application_error_responses
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.timeline import queries
from app.contracts.events import EventType
from app.contracts.timeline import (
    ORDER_RULE,
    SCOPE_RULE,
    TimelineOrder,
    TimelinePageOut,
    TimelinePeopleOut,
    TimelineScope,
)
from app.domain import dates
from app.transport.dependencies import get_db, get_family_context
from app.transport.http_errors import APPLICATION_ERROR_CATALOG

router = APIRouter(tags=["timeline"])


def _errors(*codes: str) -> dict:
    return application_error_responses(APPLICATION_ERROR_CATALOG, *codes)


@router.get(
    "/timeline",
    response_model=TimelinePageOut,
    responses={
        **_errors(errors.PERSON_NOT_FOUND, errors.PLACE_NOT_FOUND),
        **cursor_error_responses(),
    },
)
async def timeline(
    person_id: UUID | None = Query(default=None, description=SCOPE_RULE),
    scope: TimelineScope = TimelineScope.ANCESTORS,
    types: list[EventType] = Query(default_factory=list, description="Only these event types"),
    place_id: UUID | None = Query(
        default=None, description="Only events at this place or a place inside it (any time)"
    ),
    from_year: int | None = Query(
        default=None,
        ge=dates.MIN_YEAR,
        le=dates.MAX_YEAR,
        description="Dated events that can fall in or after this year",
    ),
    to_year: int | None = Query(
        default=None,
        ge=dates.MIN_YEAR,
        le=dates.MAX_YEAR,
        description="Dated events that can fall in or before this year",
    ),
    order: TimelineOrder = Query(default=TimelineOrder.OLDEST, description=ORDER_RULE),
    limit: int = Query(default=50, ge=1, le=200),
    cursor: str | None = Query(default=None, max_length=2048),
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await queries.timeline(
        person_id=person_id,
        scope=scope,
        types=types,
        place_id=place_id,
        from_year=from_year,
        to_year=to_year,
        order=order,
        limit=limit,
        cursor=cursor,
        workspace=workspace,
        db=db,
    )


@router.get(
    "/timeline/people",
    response_model=TimelinePeopleOut,
    responses={**_errors(errors.PERSON_NOT_FOUND), **cursor_error_responses()},
)
async def timeline_people(
    person_id: UUID | None = Query(default=None, description=SCOPE_RULE),
    scope: TimelineScope = TimelineScope.ANCESTORS,
    limit: int | None = Query(
        default=None, ge=1, le=500, description="A page of this many people (all when none)"
    ),
    cursor: str | None = Query(default=None, max_length=2048),
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """The lifespans of the people in scope, for the timeline's chart."""

    return await queries.lifespans(
        person_id=person_id,
        scope=scope,
        limit=limit,
        cursor=cursor,
        workspace=workspace,
        db=db,
    )
