"""The viewer's "today": the calendar date in the time zone of the browser
that asked.

A request names its IANA zone in the ``X-Timezone`` header; the transport
puts it in ``viewer_zone`` for the request (app/transport/timezone.py).
Without one (a missing or unknown zone, jobs, the CLI) today is the UTC date.
"""

from __future__ import annotations

from contextvars import ContextVar
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# The longest IANA name is 32 characters; anything much longer is not one.
ZONE_NAME_MAX = 64

viewer_zone: ContextVar[ZoneInfo | None] = ContextVar("viewer_zone", default=None)


def now() -> datetime:
    """The current instant (the clock tests freeze)."""

    return datetime.now(UTC)


def zone_named(name: str | None) -> ZoneInfo | None:
    """The zone an IANA name names; None for a missing or unknown one."""

    if not name or len(name) > ZONE_NAME_MAX:
        return None
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError, ValueError, OSError:
        return None


def today() -> date:
    """The viewer's calendar date: in their zone, else UTC. A zone whose date
    is more than a day off the UTC date (no real one is) counts as none."""

    instant = now()
    utc_day = instant.date()
    zone = viewer_zone.get()
    if zone is None:
        return utc_day
    local_day = instant.astimezone(zone).date()
    return local_day if abs((local_day - utc_day).days) <= 1 else utc_day
