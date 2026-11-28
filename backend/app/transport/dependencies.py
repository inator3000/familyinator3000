from __future__ import annotations

from functools import lru_cache

from fastapi import Depends, Request
from inator_backend_kit import (
    DependencyErrorResponse,
    SQLAlchemyUnitOfWorkFactory,
    WorkspaceConfig,
    create_backend_dependencies,
    create_workspace_dependency_bundle,
    declare_dependency_error_responses,
    iana_timezone,
    make_workspace_operation_dependency,
)
from inator_backend_kit.context import OperationContext
from inator_backend_kit.preferences import load_preferences, request_time_zone
from sqlalchemy.ext.asyncio import AsyncSession

from app import config
from app.application import clock, errors
from app.application.imports.preview import refuse_while_importing
from app.application.name_forms import rules as name_form_rules
from app.application.places.map import MapTiles
from app.ports.files import FileLimits
from app.ports.imports import ImportLimits
from app.ports.persistence import UnitOfWorkFactory
from db.models import (
    ApiToken,
    BrowserSession,
    User,
    UserPreferences,
    Workspace,
    WorkspaceAvatar,
    WorkspaceMembership,
)
from db.session import get_session

_deps = create_backend_dependencies(
    user_model=User,
    token_model=ApiToken,
    session_factory=get_session(),
    browser_session_model=BrowserSession,
)
SECURITY = _deps.security
get_db = _deps.get_db
get_jwt_user = _deps.get_jwt_user
get_current_user = _deps.get_current_user
get_api_token_user = _deps.get_api_token_user

_workspace_dependencies = create_workspace_dependency_bundle(
    workspace_model=Workspace,
    membership_model=WorkspaceMembership,
    dependencies=_deps,
    personal_workspace_name=lambda _user: "Personal",
    # Each workspace's picture in /auth/me and GET /workspaces (``avatar``).
    workspace_avatar_model=WorkspaceAvatar,
)

jwt_workspace_config: WorkspaceConfig = _workspace_dependencies.jwt_config
get_jwt_workspace = _workspace_dependencies.get_jwt_workspace
get_current_workspace = _workspace_dependencies.get_current_workspace
_provision_workspace = _workspace_dependencies.provision_personal_workspace


async def provision_personal_workspace(user, db: AsyncSession):
    """The kit's personal workspace, with the default name-form rules a new archive starts
    with (an archive that has rules keeps them)."""

    workspace = await _provision_workspace(user, db)
    await name_form_rules.seed_workspace(db, workspace.id)
    return workspace


workspace_me_extra = _workspace_dependencies.workspace_me_extra


READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

# The request policy of the workspace's own routes: every member reads, owners
# and editors write. The import's own controls (upload, start, cancel, undo,
# discard) use it as it is: they stay open while an import runs.
get_import_context = make_workspace_operation_dependency(
    get_current_workspace,
    get_db,
    read_methods=READ_METHODS,
    write_roles={"owner", "editor"},
    close_authorization_transaction=False,
)


async def count_days_in_the_accounts_zone(
    request: Request, db: AsyncSession, workspace: OperationContext
) -> None:
    """The viewer's "today" (app/application/clock.py) once the account is known:
    backend-kit's ``request_time_zone``, i.e. the zone chosen in Preferences, else
    the request's X-Timezone, else the zone the account last reported, else UTC.
    A client without the header (a script with a token) still counts in the
    chosen zone. The contexts whose routes count in days call it
    (``get_family_context``, ``get_member_context``; ``get_import_context``
    routes read no ``clock``); ViewerZoneMiddleware set the header's zone for the
    request and resets the value when it ends."""

    preferences = await load_preferences(db, UserPreferences, workspace.actor_id)
    clock.viewer_zone.set(iana_timezone(request_time_zone(request, preferences)))


async def get_family_context(
    request: Request,
    workspace: OperationContext = Depends(get_import_context),
    db: AsyncSession = Depends(get_db),
) -> OperationContext:
    """Every archive route: while an import or undo of the archive is active the
    archive is read-only (Misaka 20484, audit B-P1-2), so a write answers 409
    ``import.in_progress`` and a Cancel never meets manual work. Reads stay open;
    the import's run writes through its own sessions, not through a request."""

    if request.method.upper() not in READ_METHODS:
        await refuse_while_importing(db, workspace.workspace_id)
    await count_days_in_the_accounts_zone(request, db, workspace)
    return workspace


declare_dependency_error_responses(
    get_family_context,
    DependencyErrorResponse(
        409,
        "An import or undo of the archive is running: the archive is read-only until it ends",
        codes=(errors.IMPORT_IN_PROGRESS,),
        except_methods=READ_METHODS,
    ),
)


# A member's own settings (the home person): every member, viewers too, and open
# while an import runs (they are not the archive's).
_get_member_operation_context = make_workspace_operation_dependency(
    get_current_workspace,
    get_db,
    read_methods=READ_METHODS,
    write_roles={"owner", "editor", "viewer"},
    close_authorization_transaction=False,
)


async def get_member_context(
    request: Request,
    workspace: OperationContext = Depends(_get_member_operation_context),
    db: AsyncSession = Depends(get_db),
) -> OperationContext:
    await count_days_in_the_accounts_zone(request, db, workspace)
    return workspace


def mutation_uow_factory(db: AsyncSession) -> UnitOfWorkFactory:
    """Compose the request session with the shared SQLAlchemy UoW adapter."""

    return SQLAlchemyUnitOfWorkFactory(db)


@lru_cache(maxsize=1)
def get_file_limits() -> FileLimits:
    """The deployment's file limits, read once (a dependency tests may override)."""

    return FileLimits(
        max_bytes=config.FAMILY_FILE_MAX_BYTES,
        media_max=config.FAMILY_MEDIA_MAX,
        upload_files_max=config.FAMILY_UPLOAD_FILES_MAX,
    )


@lru_cache(maxsize=1)
def get_map_tiles() -> MapTiles:
    """The Map page's tile server (MAP_TILE_URL / MAP_TILE_ATTRIBUTION, checked at the
    start by ``config``), read once (tests may override)."""

    return MapTiles(url=config.MAP_TILE_URL, attribution=config.MAP_TILE_ATTRIBUTION)


@lru_cache(maxsize=1)
def get_import_limits() -> ImportLimits:
    """The deployment's GEDCOM import limits, read once (tests may override)."""

    return ImportLimits(
        max_bytes=config.FAMILY_IMPORT_MAX_BYTES,
        max_gedcom_bytes=config.FAMILY_IMPORT_GEDCOM_MAX_BYTES,
        max_entries=config.FAMILY_IMPORT_MAX_ENTRIES,
        max_lines=config.FAMILY_IMPORT_MAX_LINES,
        max_records=config.FAMILY_IMPORT_MAX_RECORDS,
    )
