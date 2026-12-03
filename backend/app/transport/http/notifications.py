"""backend-kit's notification routes: the bell's inbox, its unread count, read
state, and Settings → Notifications' choices per event and channel, quiet
hours and the time of the day's notices.

They are the whole account's, so they take a signed-in session
(``get_jwt_user``), never an API token, which is minted for one archive."""

from __future__ import annotations

from app.infrastructure import notifications
from app.transport.dependencies import get_db, get_jwt_user

router = notifications.installation().router(get_db, get_jwt_user)
