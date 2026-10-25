"""The viewer's "today": the calendar date in the time zone of the browser
that asked.

A request names its IANA zone in the ``X-Timezone`` header; the transport
puts it in ``viewer_zone`` for the request (app/transport/timezone.py).
Without one (a missing or unknown zone, jobs, the CLI) today is the UTC date.
The name is read by backend-kit's ``iana_timezone``: the IANA aliases
(``Europe/Kiev``), and no host-specific file (``localtime``) counts as a zone.

An ambient request value, on purpose and as an exception: the viewer's day
reaches every summary (ages, living, upcoming dates) and every "today" place
name through ``snapshot`` and ``load_places``, so one function here replaces
threading a zone through each query's signature. Nothing written depends on
it: place commands use the day only for the names in their answer (cycle
checks look at every era). Work a request starts keeps the request's zone;
the import worker is started by the lifespan, outside any request, so its
day is UTC. Do not copy this seam for request input that changes data;
pass it in the operation context instead.
"""

from __future__ import annotations

from contextvars import ContextVar
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from inator_backend_kit import InvalidTimezoneError, iana_timezone

viewer_zone: ContextVar[ZoneInfo | None] = ContextVar("viewer_zone", default=None)


def now() -> datetime:
    """The current instant (the clock tests freeze)."""

    return datetime.now(UTC)


def zone_named(name: str | None) -> ZoneInfo | None:
    """The zone an IANA name names; None for a missing or unknown one."""

    if not name:
        return None
    try:
        return iana_timezone(name)
    except InvalidTimezoneError:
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
