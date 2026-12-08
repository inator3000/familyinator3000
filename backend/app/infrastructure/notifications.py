"""This server's notifications, wired by backend-kit: Familyinator's events
(``app.application.notices.events``) on its tables, the inbox always, Web
Push always, and ntfy always, to each account's own topic once it sets one
(Settings → Notifications); a public demo (``FAMILY_DEMO=1``) has the inbox
only (the daily digest, push only, goes nowhere there). The installation's VAPID key is
``WEB_PUSH_VAPID_KEY_FILE`` (``/app/data-secrets/web-push-vapid.key`` in
Compose), made once by the entrypoint; ``WEB_PUSH_VAPID_PRIVATE_KEY`` wins
when set. An account's ntfy access token is stored encrypted with the
keyring beside it (``app.secret_storage``).

ntfy topic URLs reach public addresses only unless the operator opens a LAN
for a self-hosted ntfy (backend-kit's ``ntfy_sender_from_env``):

- ``NTFY_ALLOWED_NETWORKS``: CIDRs accepted besides public addresses; plain
  http is allowed only to an IP address in them. Loopback only when listed
  (``127.0.0.0/8``, ``::1``); cloud metadata endpoints never.
- ``NTFY_BLOCKED_NETWORKS``: refused whatever else says.

The Close family dates come through backend-kit's daily notices
(``close_dates.DAILY``), whose look is one of ``periodic_jobs()``, with the
delivery worker and the daily prune. A message's link opens the app at
``BROWSER_SESSION_PUBLIC_ORIGIN``. Everything is built once, on first use
(``transport/http`` imports the routers at start), so a bad setting stops
the start."""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache

from inator_backend_kit.notifications import (
    InstallationNotifications,
    NotificationTables,
    Notifier,
    notifications_for_installation,
    ntfy_sender_from_env,
)
from inator_backend_kit.push import InstallationPush, push_for_installation
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import config
from app.application.notices.close_dates import DAILY
from app.application.notices.events import EVENTS
from db.models import (
    Notification,
    NotificationDelivery,
    NotificationPreference,
    NotificationSettings,
    PushSubscription,
    UserPreferences,
)
from db.session import get_session

TABLES = NotificationTables(
    Notification, NotificationDelivery, NotificationPreference, NotificationSettings
)

# Where the push store and the kit's workers open their sessions: the app's
# database. Looked up on each use, so the tests' database_bundle can point it
# at a test's own database, as it points the routes' get_db.
sessions: Callable[[], async_sessionmaker[AsyncSession]] = get_session


def _session() -> AsyncSession:
    return sessions()()


@lru_cache
def push() -> InstallationPush:
    return push_for_installation(_session, PushSubscription)


def build(*, demo: bool) -> InstallationNotifications:
    """The installation's notifications; ``demo`` (a public demo,
    ``FAMILY_DEMO=1``) keeps them in the inbox: no Web Push, no ntfy, so the
    daily digest (push only) goes nowhere while each date still reaches the bell."""

    return notifications_for_installation(
        EVENTS,
        TABLES,
        _session,
        push=None if demo else push(),
        # A bad NTFY_* entry stops the start, naming the variable.
        ntfy=False if demo else ntfy_sender_from_env(),
        # Quiet hours and the dates a notice names on each account's Preferences.
        preferences_model=UserPreferences,
        # The day's Close family dates (the kit's daily-notices job).
        daily=DAILY,
    )


@lru_cache
def installation() -> InstallationNotifications:
    return build(demo=config.FAMILY_DEMO)


def notifier() -> Notifier:
    return installation().notifier
