"""The viewer's "today": the calendar date in the viewer's time zone.

The transport puts the zone in ``viewer_zone`` for the request: the one the
``X-Timezone`` header names (the UI kit's client sends it; app/transport/
timezone.py, backend-kit's ``header_time_zone``), and on workspace routes,
once the account is known, backend-kit's ``request_time_zone`` (the zone chosen
in Preferences, else the header's, else the one the account last reported;
``count_days_in_the_accounts_zone`` in app/transport/dependencies.py). Without one (jobs, the CLI) today is the UTC date.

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

viewer_zone: ContextVar[ZoneInfo | None] = ContextVar("viewer_zone", default=None)


def now() -> datetime:
    """The current instant (the clock tests freeze)."""

    return datetime.now(UTC)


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
