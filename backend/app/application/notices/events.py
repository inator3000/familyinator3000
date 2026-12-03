"""The notifications Familyinator sends (backend-kit's ``EventRegistry``).

Settings → Notifications lists them in this order. As Thinginator's maintenance does, the
in-app list gets each date and a device gets one digest a day: each kind is in the app and
not pushed until the member asks, the digest is pushed and not in the app.
"""

from __future__ import annotations

from inator_backend_kit.notifications import Channel, EventRegistry, NotificationEvent

BIRTHDAY = "dates.birthday"
WEDDING_ANNIVERSARY = "dates.wedding_anniversary"
DEATH_ANNIVERSARY = "dates.death_anniversary"
DIGEST = "dates.digest"

_EACH_DATE = {Channel.INBOX: True, Channel.PUSH: False}

EVENTS = EventRegistry(
    [
        NotificationEvent(
            BIRTHDAY,
            "Birthdays",
            "A birthday in your Close family, on its day and Remind ahead's.",
            defaults=_EACH_DATE,
        ),
        NotificationEvent(
            WEDDING_ANNIVERSARY,
            "Wedding anniversaries",
            "A wedding anniversary in your Close family, on its day and Remind ahead's.",
            defaults=_EACH_DATE,
        ),
        NotificationEvent(
            DEATH_ANNIVERSARY,
            "Death anniversaries",
            "A death anniversary in your Close family, on its day and Remind ahead's.",
            defaults=_EACH_DATE,
        ),
        NotificationEvent(
            DIGEST,
            "Daily digest",
            "Once a day per archive: your Close family's dates today and ahead.",
            defaults={Channel.INBOX: False, Channel.PUSH: True},
        ),
    ]
)
