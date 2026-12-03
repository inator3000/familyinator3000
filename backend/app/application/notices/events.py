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
            "With the age they turn.",
            defaults=_EACH_DATE,
        ),
        NotificationEvent(
            WEDDING_ANNIVERSARY,
            "Wedding anniversaries",
            "With the years since the wedding.",
            defaults=_EACH_DATE,
        ),
        NotificationEvent(
            DEATH_ANNIVERSARY,
            "Death anniversaries",
            "With the years since they died.",
            defaults=_EACH_DATE,
        ),
        NotificationEvent(
            DIGEST,
            "Daily digest",
            "One message a day per archive: today's dates and the ones coming up.",
            defaults={Channel.INBOX: False, Channel.PUSH: True},
        ),
    ]
)
