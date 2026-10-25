"""The viewer's time zone for one request, from the ``X-Timezone`` header.

The browser sends its IANA zone (``Intl.DateTimeFormat().resolvedOptions()
.timeZone``) on every API call, so "today" (upcoming dates, ages, years, living,
today's place names) is the viewer's calendar date, not the server's. Only a
zone is taken from the client, never a date; a missing or unknown one is UTC.
"""

from __future__ import annotations

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from app.application import clock

HEADER = "X-Timezone"


class ViewerZoneMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        token = clock.viewer_zone.set(clock.zone_named(Headers(scope=scope).get(HEADER)))
        try:
            await self.app(scope, receive, send)
        finally:
            clock.viewer_zone.reset(token)
