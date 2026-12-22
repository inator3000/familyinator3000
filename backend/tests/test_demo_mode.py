"""A public demo (``FAMILY_DEMO=1``): the shared account works, what it must
not do is refused with a message, nothing leaves the server, and with the
switch off nothing changes."""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import pytest_asyncio

from app import config
from app.transport.http.demo import next_reset_at
from tests.app_http import app_request, app_request_raw
from tests.family_support import Member, member, name, vital
from tests.media_support import image_bytes, multipart, upload

BACKEND = Path(__file__).resolve().parents[1]

# One request for each rule the demo refuses with: (method, path, payload).
# The guard answers before routing, so a made-up id is enough. The password
# change and revoke-all end the session they are sent with: they go last.
ID = "019f0000-0000-7000-8000-000000000001"
REFUSED = [
    ("POST", "/api/missing-media/files", {}),
    ("POST", "/api/missing-media/zip", {}),
    ("PUT", "/api/auth/avatar", {}),
    ("PUT", f"/api/workspaces/{ID}/avatar", {}),
    ("DELETE", f"/api/workspaces/{ID}/avatar", None),
    ("DELETE", "/api/auth/avatar", None),
    ("POST", "/api/auth/register", {"username": "someone", "password": "secret-123"}),
    ("POST", "/api/auth/password/remove", {}),
    ("POST", "/api/auth/password-reset", {"code": "x", "new_password": "other-pass-1"}),
    ("PATCH", "/api/auth/me", {"email": "someone@example.com"}),
    ("POST", f"/api/auth/identities/{ID}/unlink", {}),
    ("POST", "/api/auth/oidc/authentik/link", {}),
    ("GET", "/api/auth/sessions", None),
    ("POST", "/api/auth/sessions/revoke-others", {}),
    ("DELETE", f"/api/auth/sessions/{ID}", None),
    ("POST", "/api/invites", {}),
    ("DELETE", f"/api/invites/by-id/{ID}", None),
    ("POST", f"/api/workspaces/{ID}/invites", {}),
    ("DELETE", f"/api/workspaces/{ID}/invites/{ID}", None),
    ("POST", "/api/workspace-invites/FAMILY-AAAA-BBBB-CCCC/accept", {}),
    ("PATCH", f"/api/workspaces/{ID}/members/{ID}", {"role": "viewer"}),
    ("DELETE", f"/api/workspaces/{ID}/members/{ID}", None),
    ("POST", "/api/tokens", {"name": "script", "expiresIn": "90d"}),
    ("DELETE", f"/api/workspaces/{ID}", None),
    ("POST", "/api/workspaces", {"name": "Another"}),
    ("PATCH", f"/api/workspaces/{ID}", {"name": "Renamed"}),
    ("GET", "/api/admin/users", None),
    ("PATCH", "/api/admin/settings", {}),
    ("POST", "/api/push/subscribe", {}),
    ("POST", "/api/push/test", {}),
    ("POST", f"/api/push/devices/{ID}/test", {}),
    ("POST", "/api/notifications/ntfy/test", {}),
    ("PUT", "/api/notifications/preferences", {"ntfy": {"url": "https://ntfy.sh/visitor"}}),
    ("PUT", "/api/me/close-family/notices", {"remind_ahead": 7}),
    ("POST", "/api/auth/password", {"current_password": "x", "new_password": "other-pass-1"}),
    ("POST", "/api/auth/revoke-all", {}),
]


@pytest.fixture
def demo_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "FAMILY_DEMO", True)


@pytest_asyncio.fixture
async def visitor(api_database, monkeypatch: pytest.MonkeyPatch) -> Member:
    """An account registered while the demo is off (it takes no new ones),
    then the demo turned on."""

    someone = await member(api_database, "visitor")
    monkeypatch.setattr(config, "FAMILY_DEMO", True)
    return someone


def _refused(status: int, body: dict) -> bool:
    detail = body.get("detail") if isinstance(body, dict) else None
    return status == 403 and isinstance(detail, dict) and detail.get("code") == "demo.disabled"


async def _gedcom(someone: Member) -> tuple[int, dict]:
    import json

    body, content_type = multipart([(b"0 HEAD\n1 CHAR UTF-8\n0 TRLR\n", "family.ged")])
    status, _headers, raw = await app_request_raw(
        "POST",
        "/api/imports/gedcom",
        body=body,
        content_type=content_type,
        headers={"authorization": f"Bearer {someone.token}"},
        client_host=someone.host,
    )
    return status, json.loads(raw) if raw else {}


@pytest.mark.asyncio
async def test_with_the_demo_off_nothing_is_refused_and_it_says_so(api_database, stores) -> None:
    status, demo, _cookies = await app_request("GET", "/api/demo")
    assert (status, demo["enabled"]) == (200, False)
    assert demo["username"] is None and demo["next_reset_at"] is None

    alice = await member(api_database, "alice")
    status, photo = await upload(alice, image_bytes(), "photo.png")
    assert status == 201, photo
    status, body = await _gedcom(alice)
    assert not _refused(status, body), body
    for method, path, payload in REFUSED:
        status, body, _cookies = await alice.call(method, path, payload)
        assert not _refused(status, body), (method, path, body)


@pytest.mark.asyncio
async def test_the_demo_refuses_uploads_and_stores_nothing(stores, visitor: Member) -> None:
    alice = visitor
    status, body = await upload(alice, image_bytes(), "photo.png")
    assert _refused(status, body), body
    assert body["detail"]["params"]["feature"] == "uploads"
    assert "Uploads are off" in body["detail"]["message"]
    status, body = await _gedcom(alice)
    assert _refused(status, body), body
    assert (await alice.ok("GET", "/api/media"))["items"] == []
    assert (await alice.ok("GET", "/api/imports"))["items"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize(("method", "path", "payload"), REFUSED)
async def test_the_demo_refuses_what_the_shared_account_must_not_do(
    visitor: Member, method: str, path: str, payload: dict | None
) -> None:
    alice = visitor
    status, body, _cookies = await alice.call(method, path, payload)
    assert _refused(status, body), body
    assert body["detail"]["message"]


@pytest.mark.asyncio
async def test_the_demo_keeps_the_workspace_and_the_password(visitor: Member) -> None:
    alice = visitor
    me = await alice.ok("GET", "/api/auth/me")
    workspace = me["workspaces"][0]["id"]
    status, body, _cookies = await alice.call("DELETE", f"/api/workspaces/{workspace}")
    assert _refused(status, body), body
    status, body, _cookies = await alice.call(
        "POST",
        "/api/auth/password",
        {"current_password": "family-test-password-1", "new_password": "other-pass-1"},
    )
    assert _refused(status, body), body
    status, signed_in, _cookies = await app_request(
        "POST",
        "/api/auth/login",
        payload={"username": me["username"], "password": "family-test-password-1"},
        client_host=alice.host,
    )
    assert status == 200, signed_in
    me = await alice.ok("GET", "/api/auth/me")
    assert [one["id"] for one in me["workspaces"]] == [workspace]


@pytest.mark.asyncio
async def test_everything_else_works_in_the_demo(visitor: Member) -> None:
    alice = visitor
    person = await alice.person(name("Larysa", "Kosach"))
    patched = await alice.ok(
        "PATCH", f"/api/people/{person['id']}", {"names": [name("Lesia", "Kosach")]}
    )
    assert patched["names"][0]["given"] == "Lesia", patched
    listed = await alice.ok("GET", "/api/people")
    assert [one["id"] for one in listed["items"]] == [person["id"]]
    await alice.ok("DELETE", f"/api/people/{person['id']}")
    # Reading the notices and the inbox still works; only their channels are off.
    await alice.ok("GET", "/api/notifications/preferences")
    await alice.ok("GET", "/api/notifications")
    status, body, _cookies = await alice.call("POST", "/api/auth/logout")
    assert not _refused(status, body), body


@pytest.mark.asyncio
async def test_the_demo_says_when_it_resets_and_whom_to_sign_in_as(demo_on: None) -> None:
    status, demo, _cookies = await app_request("GET", "/api/demo")
    assert status == 200 and demo["enabled"] is True
    assert (demo["username"], demo["password"]) == ("demo", "familyinator3000")
    reset = datetime.fromisoformat(demo["next_reset_at"])
    now = datetime.now(UTC)
    assert now < reset <= now + timedelta(minutes=demo["reset_minutes"])
    assert isinstance(demo["credits"], list)


def test_resets_are_counted_from_midnight_utc() -> None:
    at = datetime(2026, 12, 8, 13, 59, 59, tzinfo=UTC)
    assert next_reset_at(at, 60) == datetime(2026, 12, 8, 14, 0, tzinfo=UTC)
    on_the_hour = datetime(2026, 12, 8, 14, 0, tzinfo=UTC)
    assert next_reset_at(on_the_hour, 60) == datetime(2026, 12, 8, 15, 0, tzinfo=UTC)
    assert next_reset_at(on_the_hour, 180) == datetime(2026, 12, 8, 15, 0, tzinfo=UTC)
    late = datetime(2026, 12, 8, 23, 30, tzinfo=UTC)
    assert next_reset_at(late, 60) == datetime(2026, 12, 9, 0, 0, tzinfo=UTC)


_CHANNELS = """
from inator_backend_kit.notifications import DAILY_JOB
from app.infrastructure import notifications
wired = notifications.installation()
print(wired.push is None, wired.ntfy is None, DAILY_JOB in wired.periodic_jobs())
"""


@pytest.mark.parametrize(("demo", "printed"), [("1", "True True True"), ("0", "False False True")])
def test_nothing_leaves_a_demo_server(demo: str, printed: str) -> None:
    """A demo wires neither Web Push nor ntfy, as its process starts; the
    daily look still runs (the bell's dates). An ordinary instance has all."""

    result = subprocess.run(
        [sys.executable, "-c", _CHANNELS],
        cwd=BACKEND,
        env={**os.environ, "FAMILY_DEMO": demo},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.strip().splitlines()[-1] == printed


@pytest.mark.asyncio
async def test_a_demo_tells_close_family_dates_in_the_bell(visitor: Member) -> None:
    """The day's look in a demo's wiring: the date reaches the bell, and
    nothing is queued for a channel that would leave the server."""

    from inator_backend_kit.notifications import DAILY_JOB
    from sqlalchemy import select

    from app.application.notices.close_dates import DAILY
    from app.infrastructure import notifications
    from db.models import NotificationDelivery

    ivan = await visitor.person(
        name("Ivan", "Kovalenko"), birth=vital("5 DEC 1920"), death=vital("5 DEC 1990")
    )
    await visitor.ok("POST", "/api/me/close-family", {"person_ids": [ivan["id"]]})
    wired = notifications.build(demo=True)
    assert (wired.push, wired.ntfy) == (None, None)
    assert DAILY_JOB in wired.periodic_jobs()

    # 09:05 UTC, past the default time of the day's notices.
    await DAILY.run(
        wired.notifier, notifications.sessions(), now=datetime(2026, 12, 5, 9, 5, tzinfo=UTC)
    )
    bell = await visitor.ok("GET", "/api/notifications")
    assert sorted(one["title"] for one in bell["items"]) == [
        "Ivan Kovalenko died 36 years ago",
        "Ivan Kovalenko would be 106",
    ]
    async with notifications.sessions()() as db:
        channels = (await db.scalars(select(NotificationDelivery.channel))).all()
    assert set(channels) <= {"inbox"}, channels


@pytest.mark.parametrize(
    ("variable", "value", "words"),
    [
        ("FAMILY_DEMO", "yes", "FAMILY_DEMO must be 1"),
        ("FAMILY_DEMO_RESET_MINUTES", "50", "must divide a day"),
        ("FAMILY_DEMO_RESET_MINUTES", "0", "must divide a day"),
        ("FAMILY_DEMO_RESET_MINUTES", "hourly", "must divide a day"),
    ],
)
def test_a_demo_setting_that_cannot_be_used_stops_the_app(
    variable: str, value: str, words: str
) -> None:
    result = subprocess.run(
        [sys.executable, "-c", "import app.config"],
        cwd=BACKEND,
        env={**os.environ, variable: value},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode != 0
    assert words in result.stderr
