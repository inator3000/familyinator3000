from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from inator_backend_kit.context import OperationContext
from inator_backend_kit.dependency_error_responses import cursor_error_responses
from inator_backend_kit.http_error_responses import application_error_responses
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.tree import name_settings, queries, upcoming
from app.contracts.tree import (
    TREE_MODE_DESCRIPTION,
    DashboardOut,
    HomePersonIn,
    HomePersonOut,
    NameSettingsOut,
    NameSettingsPatch,
    RelationLanguage,
    TreeOut,
    TreePathOut,
    TreeScope,
    TreeSettingsOut,
    TreeSettingsPatch,
    UpcomingPageOut,
    UpcomingSettingsOut,
    UpcomingSettingsPatch,
    UpcomingType,
)
from app.domain.graph import MAX_WINDOW
from app.transport.dependencies import (
    get_db,
    get_family_context,
    get_member_context,
    mutation_uow_factory,
)
from app.transport.http_errors import APPLICATION_ERROR_CATALOG

router = APIRouter(tags=["tree"])


def _errors(*codes: str) -> dict:
    return application_error_responses(APPLICATION_ERROR_CATALOG, *codes)


@router.get("/tree", response_model=TreeOut, responses=_errors(errors.PERSON_NOT_FOUND))
async def get_tree(
    focus: UUID | None = Query(
        default=None,
        description="The person in the middle; the home person, else the most recently edited",
    ),
    up: int | None = Query(
        default=None,
        ge=0,
        le=MAX_WINDOW,
        description="Generations of ancestors; your tree setting when omitted (all of them by"
        " default)",
    ),
    down: int | None = Query(
        default=None,
        ge=0,
        le=MAX_WINDOW,
        description="Generations of descendants; your tree setting when omitted (all of them by"
        " default)",
    ),
    mode: TreeScope | None = Query(
        default=None,
        description=f"Which relatives; your tree setting when omitted. {TREE_MODE_DESCRIPTION}",
    ),
    relation_language: RelationLanguage | None = Query(
        default=None,
        description="The language of the relation names (`kinship.name`); your tree setting"
        " when omitted",
    ),
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """A bounded subgraph around the focus, not a layout."""

    return await queries.tree(
        focus=focus,
        up=up,
        down=down,
        mode=mode,
        relation_language=relation_language,
        workspace=workspace,
        db=db,
    )


@router.get("/tree/path", response_model=TreePathOut, responses=_errors(errors.PERSON_NOT_FOUND))
async def get_tree_path(
    start: UUID = Query(alias="from", description="The person the relationship is named from"),
    end: UUID = Query(alias="to", description="The person whose relationship is named"),
    relation_language: RelationLanguage | None = Query(
        default=None,
        description="The language of the relation names (`kinship.name`); your tree setting"
        " when omitted",
    ),
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """How `to` is related to `from` and the chain that name describes: through the nearest
    common ancestor for a blood relative, through the marriage for an in-law. Empty when they
    are not connected; 404 when either is not a person of this archive."""

    return await queries.path(
        start=start, end=end, relation_language=relation_language, workspace=workspace, db=db
    )


@router.get("/me/tree-settings", response_model=TreeSettingsOut)
async def get_tree_settings(
    workspace: OperationContext = Depends(get_member_context),
    db: AsyncSession = Depends(get_db),
):
    """Your tree view in this archive; the defaults until you change one."""

    return await queries.get_tree_settings(workspace=workspace, db=db)


@router.patch("/me/tree-settings", response_model=TreeSettingsOut)
async def update_tree_settings(
    payload: TreeSettingsPatch,
    workspace: OperationContext = Depends(get_member_context),
    db: AsyncSession = Depends(get_db),
):
    """Change your tree view; it follows you to every device. Viewers can set theirs.

    The fields: `mode`, `newer_on_top`, `family_sides`, `ancestors`, `descendants`, the
    cards' `card_fields` (the whole list), `avatar_size` and `card_style`, `minimap` and
    `generation_labels`. Only the fields sent change."""

    return await queries.update_tree_settings(
        payload=payload, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )


@router.get("/me/home-person", response_model=HomePersonOut)
async def get_home_person(
    workspace: OperationContext = Depends(get_member_context),
    db: AsyncSession = Depends(get_db),
):
    return await queries.get_home_person(workspace=workspace, db=db)


@router.put(
    "/me/home-person", response_model=HomePersonOut, responses=_errors(errors.PERSON_NOT_FOUND)
)
async def set_home_person(
    payload: HomePersonIn,
    workspace: OperationContext = Depends(get_member_context),
    db: AsyncSession = Depends(get_db),
):
    """Your own place in the tree (the default focus); viewers can set theirs."""

    return await queries.set_home_person(
        payload=payload, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )


@router.delete("/me/home-person", response_model=HomePersonOut)
async def clear_home_person(
    workspace: OperationContext = Depends(get_member_context),
    db: AsyncSession = Depends(get_db),
):
    return await queries.clear_home_person(
        workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )


@router.get("/dashboard", response_model=DashboardOut)
async def get_dashboard(
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await queries.dashboard(workspace=workspace, db=db)


@router.get("/upcoming", response_model=UpcomingPageOut, responses=cursor_error_responses())
async def get_upcoming(
    days: int = Query(
        default=14, ge=1, le=366, description="Today and the days after it: 7 is a week"
    ),
    types: list[UpcomingType] = Query(
        default_factory=list,
        description="Only the dates of these events (all that are on when none)",
    ),
    limit: int | None = Query(
        default=None, ge=1, le=200, description="A page of this many dates (all when none)"
    ),
    cursor: str | None = Query(default=None, max_length=2048),
    close: bool = Query(
        default=False,
        description="Only the dates of the caller's own Close family: a wedding when either "
        "partner is in it",
    ),
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await upcoming.upcoming(
        days=days,
        types=[kind.value for kind in types],
        limit=limit,
        cursor=cursor,
        close=close,
        workspace=workspace,
        db=db,
    )


@router.get("/upcoming-settings", response_model=UpcomingSettingsOut)
async def get_upcoming_settings(
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """The archive's Upcoming dates switches; every member reads them."""

    return await upcoming.get_settings(workspace=workspace, db=db)


@router.patch("/upcoming-settings", response_model=UpcomingSettingsOut)
async def update_upcoming_settings(
    payload: UpcomingSettingsPatch,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """Set the switches the payload names for the whole archive (owners and editors)."""

    return await upcoming.set_settings(
        payload=payload, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )


@router.get("/name-settings", response_model=NameSettingsOut)
async def get_name_settings(
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """The archive's Names switches; every member reads them."""

    return await name_settings.get_settings(workspace=workspace, db=db)


@router.patch("/name-settings", response_model=NameSettingsOut)
async def update_name_settings(
    payload: NameSettingsPatch,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """Set the switches the payload names for the whole archive (owners and editors)."""

    return await name_settings.set_settings(
        payload=payload, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )
