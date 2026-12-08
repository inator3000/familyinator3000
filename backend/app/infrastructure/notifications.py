"""This server's notifications, wired by backend-kit: Familyinator's events
(``app.application.notices.events``) on its tables, the inbox always, Web
Push always, and ntfy always, to each account's own topic once it sets one
(Settings → Notifications); a public demo (``FAMILY_DEMO=1``) has the inbox
only, without the daily Close family digest. The installation's VAPID key is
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


@lru_cache
def installation() -> InstallationNotifications:
    return notifications_for_installation(
        EVENTS,
        TABLES,
        _session,
        # A public demo (FAMILY_DEMO=1) delivers to the inbox only: nothing
        # leaves the server, and no daily digest is put together either.
        push=None if config.FAMILY_DEMO else push(),
        # A bad NTFY_* entry stops the start, naming the variable.
        ntfy=False if config.FAMILY_DEMO else ntfy_sender_from_env(),
        # Quiet hours and the dates a notice names on each account's Preferences.
        preferences_model=UserPreferences,
        # The day's Close family dates (the kit's daily-notices job).
        daily=None if config.FAMILY_DEMO else DAILY,
    )


def notifier() -> Notifier:
    return installation().notifier
