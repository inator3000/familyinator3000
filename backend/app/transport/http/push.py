"""backend-kit's Web Push routes (the public key, subscribe, unsubscribe, a
test message, the account's devices): the daily digest's channel. The key
pair is the installation's (``WEB_PUSH_VAPID_KEY_FILE``)."""

from __future__ import annotations

from app.infrastructure import notifications
from app.transport.dependencies import get_current_user

router = notifications.push().router(
    get_current_user,
    test_title="Notifications are on",
    test_body="Familyinator will tell this device your close family's dates.",
)
