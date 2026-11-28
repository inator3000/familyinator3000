"""The viewer's time zone for one request, from the ``X-Timezone`` header.

The UI kit's API client names the page's zone on every call (the one chosen in
Settings → Preferences, else the browser's), so "today" (upcoming dates, ages,
years, living, today's place names) is the viewer's calendar date, not the
server's. backend-kit's ``header_time_zone`` reads it: only a zone is taken
from the client, never a date; a missing or unknown one is none (UTC). Workspace
routes then replace it with the account's ``request_time_zone``
(``count_days_in_the_accounts_zone``): a zone chosen in Preferences beats the header.
"""

from __future__ import annotations

from inator_backend_kit import iana_timezone
from inator_backend_kit.preferences import header_time_zone
from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Receive, Scope, Send

from app.application import clock


class ViewerZoneMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        name = header_time_zone(HTTPConnection(scope))
        token = clock.viewer_zone.set(iana_timezone(name) if name is not None else None)
        try:
            await self.app(scope, receive, send)
        finally:
            clock.viewer_zone.reset(token)
