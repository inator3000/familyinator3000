from __future__ import annotations

from functools import lru_cache

from inator_backend_kit import (
    SQLAlchemyUnitOfWorkFactory,
    WorkspaceConfig,
    create_backend_dependencies,
    create_workspace_dependency_bundle,
    make_workspace_operation_dependency,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app import config
from app.application.name_forms import rules as name_form_rules
from app.application.places.map import MapTiles
from app.ports.files import FileLimits
from app.ports.imports import ImportLimits
from app.ports.persistence import UnitOfWorkFactory
from db.models import ApiToken, BrowserSession, User, Workspace, WorkspaceMembership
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


# The request policy of the workspace's own routes: every member reads, owners
# and editors write.
get_family_context = make_workspace_operation_dependency(
    get_current_workspace,
    get_db,
    read_methods={"GET", "HEAD", "OPTIONS"},
    write_roles={"owner", "editor"},
    close_authorization_transaction=False,
)


# A member's own settings (the home person): every member, viewers too.
get_member_context = make_workspace_operation_dependency(
    get_current_workspace,
    get_db,
    read_methods={"GET", "HEAD", "OPTIONS"},
    write_roles={"owner", "editor", "viewer"},
    close_authorization_transaction=False,
)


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
