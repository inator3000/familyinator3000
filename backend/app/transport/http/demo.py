"""A public demo (``FAMILY_DEMO=1``, docs/administration/public-demo.md).

``GET /api/demo`` says whether this instance is one, and then when its data
is next reset, the shared account the sign-in page offers and where the
demo's data comes from. ``DemoGuard`` refuses, while the demo is on, what a
shared account open to anyone must not do: uploads (photos and scans, files
for missing media, GEDCOM imports, pictures), changes to the account itself
and its sign-ins, invites and members, API tokens, deleting a workspace, the
instance's administration and every notice that would leave the server (Web
Push, ntfy; the daily digest is pushed, so it goes nowhere). Everything else works as it does
anywhere: a visitor may add, edit and delete people, families, events,
places and sources; the next reset puts the seed back. The server is the
guard; the app's controls only say so in advance.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app import config
from app.contracts.demo import DemoCreditOut, DemoOut

router = APIRouter()

# The answer's code; ``params.feature`` names which part of the app is off.
DEMO_DISABLED = "demo.disabled"

MESSAGES = {
    "uploads": "Uploads are off in this demo: no photos, scans, GEDCOM files or pictures.",
    "account": "The demo's shared account can't be changed: no new accounts, passwords, emails, "
    "pictures or sign-in settings.",
    "sharing": "Invites and members are off in this demo.",
    "tokens": "API tokens are off in this demo.",
    "workspace_delete": "Workspaces can't be deleted in this demo; its data is reset on a schedule.",
    "workspaces": "Workspaces can't be added or renamed in this demo: everyone shares them.",
    "admin": "The instance's administration is off in this demo.",
    "outgoing": "Notifications don't leave this demo: no push, ntfy or daily digest; "
    "notices stay in the bell.",
}

_ID = r"[^/]+"
# (methods, path pattern, feature). Paths are matched whole, as routed.
_RULES: tuple[tuple[frozenset[str], re.Pattern[str], str], ...] = tuple(
    (frozenset(methods.split()), re.compile(pattern), feature)
    for methods, pattern, feature in (
        ("POST", r"/api/media", "uploads"),
        ("POST", r"/api/missing-media/(files|zip)", "uploads"),
        ("POST", r"/api/imports/gedcom", "uploads"),
        ("PUT", r"/api/auth/avatar", "uploads"),
        ("PUT DELETE", rf"/api/workspaces/{_ID}/avatar", "uploads"),
        ("DELETE", r"/api/auth/avatar", "account"),
        ("POST", r"/api/auth/register", "account"),
        ("POST", r"/api/auth/password(/remove)?", "account"),
        ("POST", r"/api/auth/password-reset", "account"),
        ("PATCH", r"/api/auth/me", "account"),
        ("POST", rf"/api/auth/identities/{_ID}/unlink", "account"),
        ("POST", rf"/api/auth/oidc/{_ID}/link", "account"),
        # The account is everyone's: one visitor neither sees nor ends the
        # others' sign-ins (their own sign-out still works).
        ("GET", r"/api/auth/sessions", "account"),
        ("POST", r"/api/auth/(revoke-all|sessions/revoke-others)", "account"),
        ("DELETE", rf"/api/auth/sessions/{_ID}", "account"),
        ("POST DELETE", r"/api/invites(/.*)?", "sharing"),
        ("POST DELETE", rf"/api/workspaces/{_ID}/invites(/{_ID})?", "sharing"),
        ("POST", rf"/api/workspace-invites/{_ID}/accept", "sharing"),
        ("PATCH DELETE", rf"/api/workspaces/{_ID}/members/{_ID}", "sharing"),
        ("POST", r"/api/tokens", "tokens"),
        ("DELETE", rf"/api/workspaces/{_ID}", "workspace_delete"),
        ("POST", r"/api/workspaces", "workspaces"),
        ("PATCH", rf"/api/workspaces/{_ID}", "workspaces"),
        ("GET HEAD POST PUT PATCH DELETE", r"/api/admin(/.*)?", "admin"),
        ("POST", r"/api/push/(subscribe|test)", "outgoing"),
        ("POST", rf"/api/push/devices/{_ID}/test", "outgoing"),
        ("POST", r"/api/notifications/ntfy/test", "outgoing"),
        # The channels, the ntfy topic and the day's time: a visitor's ntfy
        # topic would stay on the shared account for the next one to see.
        ("PUT", r"/api/notifications/preferences", "outgoing"),
        ("PUT", r"/api/me/close-family/notices", "outgoing"),
    )
)


# Set in the ASGI scope of the reset's own requests (``loading``), which run in its process:
# it names the demo's workspaces through the app. No request over HTTP can carry it.
_LOADING = "familyinator.demo.loading"


def loading(app: ASGIApp) -> ASGIApp:
    """``app`` for the reset to load the demo's data through: it may do what a visitor
    may not."""

    async def call(scope: Scope, receive: Receive, send: Send) -> None:
        await app({**scope, _LOADING: True}, receive, send)

    return call


def refused_feature(method: str, path: str) -> str | None:
    """The demo's off feature a request would use, ``None`` when it may run."""

    for methods, pattern, feature in _RULES:
        if method in methods and pattern.fullmatch(path):
            return feature
    return None


def next_reset_at(now: datetime, minutes: int) -> datetime:
    """The next reset after ``now``: every ``minutes`` from midnight UTC."""

    midnight = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    elapsed = (now - midnight) // timedelta(minutes=minutes) + 1
    return midnight + elapsed * timedelta(minutes=minutes)


# Where the seed (scripts/demo/seed.json) comes from: Wikidata, CC0 1.0
# (scripts/demo/NOTICE). Not owed under CC0, given anyway.
DATA_CREDIT = DemoCreditOut(
    what="Family data", label="Wikidata (CC0)", url="https://www.wikidata.org/"
)


# The portraits (scripts.demo_photos): public-domain and CC0 files only, each
# photo's own credit (author, licence, source page) in its description.
PORTRAITS_CREDIT = DemoCreditOut(
    what="Portraits",
    label="Wikimedia Commons (public domain, CC0)",
    url="https://commons.wikimedia.org/",
)


def demo_credits() -> list[DemoCreditOut]:
    """Where the demo's data comes from, and its portraits when the last reset
    added any (it leaves ``.portraits-added`` in ``FAMILY_DEMO_PHOTOS_DIR``)."""

    photos = config.FAMILY_DEMO_PHOTOS_DIR
    portraits = photos is not None and (Path(photos) / ".portraits-added").is_file()
    return [DATA_CREDIT, PORTRAITS_CREDIT] if portraits else [DATA_CREDIT]


class DemoGuard:
    """Refuses with 403 ``demo.disabled`` what the demo turns off; passes
    everything through while ``FAMILY_DEMO`` is off."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if config.FAMILY_DEMO and scope["type"] == "http" and not scope.get(_LOADING):
            feature = refused_feature(scope["method"], scope["path"].rstrip("/") or "/")
            if feature is not None:
                detail = {
                    "code": DEMO_DISABLED,
                    "message": MESSAGES[feature],
                    "params": {"feature": feature},
                }
                await JSONResponse({"detail": detail}, status_code=403)(scope, receive, send)
                return
        await self.app(scope, receive, send)


@router.get("/demo", response_model=DemoOut)
async def demo() -> DemoOut:
    """Public: the sign-in page reads it before anyone signs in."""

    if not config.FAMILY_DEMO:
        return DemoOut(enabled=False)
    minutes = config.FAMILY_DEMO_RESET_MINUTES
    return DemoOut(
        enabled=True,
        reset_minutes=minutes,
        next_reset_at=next_reset_at(datetime.now(UTC), minutes),
        username=config.FAMILY_DEMO_USERNAME,
        password=config.FAMILY_DEMO_PASSWORD,
        credits=demo_credits(),
    )
