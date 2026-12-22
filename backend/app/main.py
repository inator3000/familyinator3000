import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from inator_backend_kit import (
    SupervisedWorkers,
    bootstrap_from_env,
    browser_session_config_from_env,
    create_auth_bundle,
    inator_spa_delivery,
    setup_inator_app,
)
from inator_backend_kit.access_log import AccessLogPolicy
from inator_backend_kit.avatars import avatar_me_extra
from inator_backend_kit.dependency_error_responses import (
    DATABASE_BUSY_RESPONSE,
    declare_dependency_error_responses,
)
from inator_backend_kit.http_errors import install_application_error_handler
from inator_backend_kit.oidc import oidc_config_from_env
from inator_backend_kit.preferences import preferences_me_extra

from app import config
from app.application.imports import runner as import_runner
from app.application.media import gps as media_gps
from app.infrastructure import notifications
from app.infrastructure.file_store import get_file_store
from app.infrastructure.import_archives import get_import_archives
from app.transport.dependencies import (
    _deps,
    get_db,
    get_file_limits,
    get_import_limits,
    get_jwt_workspace,
    provision_personal_workspace,
    workspace_me_extra,
)
from app.transport.http.demo import DemoGuard
from app.transport.http.router import router as api_router
from app.transport.http_errors import APPLICATION_ERROR_CATALOG
from app.transport.timezone import ViewerZoneMiddleware
from db.models import (
    ApiToken,
    BrowserSession,
    InviteCode,
    KitSetting,
    OidcIdentity,
    PushSubscription,
    User,
    UserAvatar,
    UserPreferences,
)
from db.session import dispose_database, get_session

# Seconds between two looks for a queued import while none waits.
IMPORT_POLL_SECONDS = 2.0
workers = SupervisedWorkers()


async def import_worker() -> None:
    """Run queued imports and undos one after another (one process, one worker),
    after removing uploads a killed process left behind."""

    try:
        await import_runner.sweep_uploads(get_session(), get_import_archives())
    except Exception:
        logging.getLogger(__name__).warning("Could not sweep import uploads", exc_info=True)
    while True:
        ran = await import_runner.run_next(
            get_session(),
            get_import_archives(),
            get_file_store(),
            get_file_limits(),
            get_import_limits(),
        )
        if not ran:
            await asyncio.sleep(IMPORT_POLL_SECONDS)


async def photo_location_worker() -> None:
    """Read the GPS of the photos stored before the archive kept it, once,
    then idle (a supervised worker that returned would be restarted). A
    failure is logged and retried at the next start."""

    try:
        await media_gps.backfill(get_session(), get_file_store())
    except Exception:
        logging.getLogger(__name__).warning("Could not read photo locations", exc_info=True)
    await asyncio.Event().wait()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # Compose mounts the directory; a local run gets it created. A failure
    # here is left to /api/ready, which checks the directory's free space.
    try:
        get_file_store().ensure_root()
    except OSError:
        pass
    wired = notifications.installation()
    # The kit's notification-delivery (every 10 s), notification-prune (daily)
    # and daily-notices (every 5 min: the Close family dates of the day).
    await workers.start(
        {
            "imports": import_worker,
            "photo-locations": photo_location_worker,
            **wired.periodic_jobs(),
        }
    )
    try:
        yield
    finally:
        await workers.stop()
        # Closes the push and ntfy senders' clients.
        await wired.aclose()
        await dispose_database()


app = FastAPI(
    title="familyinator3000",
    lifespan=lifespan,
)
application_error_handler = install_application_error_handler(
    app,
    catalog=APPLICATION_ERROR_CATALOG,
)
app.include_router(api_router)
# "Today" is the viewer's date in X-Timezone: the zone chosen in Settings →
# Preferences, else the browser's (the client sends one); UTC without it.
app.add_middleware(ViewerZoneMiddleware)
# Statements are bounded unless DB_STATEMENT_TIMEOUT_SECONDS=0: one the database
# cancels answers 503 database_busy with Retry-After, on any route that opens a
# session. The kit answers it; this lists it in the OpenAPI document.
declare_dependency_error_responses(get_db, DATABASE_BUSY_RESPONSE)

# Single sign-on (backend-kit ``oidc``): off until OIDC_ISSUER and
# OIDC_CLIENT_ID are set (.env.example "Single sign-on"). A value that cannot
# be used stops the app at startup with the variable's name.
sso = oidc_config_from_env(OidcIdentity)

auth = create_auth_bundle(
    user_model=User,
    invite_model=InviteCode,
    token_model=ApiToken,
    dependencies=_deps,
    token_prefix="family_",
    profile_fields=("avatar_url", "locale", "email"),
    after_register_fn=provision_personal_workspace,
    # The workspaces, the account's picture (``avatar``) and how it wants
    # dates and times written (``preferences``).
    me_extra_fn=preferences_me_extra(
        UserPreferences, avatar_me_extra(UserAvatar, workspace_me_extra)
    ),
    get_current_workspace=get_jwt_workspace,
    # Invite codes are kept as their SHA-256 and last four characters; a new
    # one reads FAMILY-XXXX-XXXX-XXXX and is shown once, when it is made.
    invite_code_prefix="FAMILY",
    # The instance admin's accounts and settings (Settings → Instance: Users,
    # Registration). Family deletes no accounts (no delete_user_fn): an
    # archive keeps who wrote what; an admin disables an account instead.
    setting_model=KitSetting,
    # Each account row carries its picture (Settings → Instance → Users).
    avatar_model=UserAvatar,
    # The first account registers with BOOTSTRAP_CODE and is the admin. With
    # no account and no code the app refuses to start; once accounts exist
    # the variable is ignored.
    bootstrap=bootstrap_from_env(),
    browser_session=browser_session_config_from_env(
        cookie_name="familyinator_refresh_token",
        session_model=BrowserSession,
    ),
    oidc=sso,
    # Disabling an account, "sign out everywhere" and a password reset forget
    # its devices' Web Push subscriptions.
    push_subscription_model=PushSubscription,
)
# A public demo's refusals (FAMILY_DEMO=1; app/transport/http/demo.py), added
# before the kit's middleware so its answers carry the kit's headers too.
app.add_middleware(DemoGuard)
setup_inator_app(
    app,
    auth=auth,
    get_db=get_db,
    invite_model=InviteCode,
    log_prefix="[familyinator3000]",
    static_dir=config.STATIC_DIR,
    cors_origins=config.CORS_ORIGINS,
    delivery=inator_spa_delivery(),
    # 503 while the file store's filesystem is below DISK_RESERVE_BYTES.
    readiness_checks=(get_file_store().guard.readiness_check, workers.readiness_check),
    # A line per request, without searched names and without invite, reset and
    # single sign-on codes.
    access_log=AccessLogPolicy(),
)
