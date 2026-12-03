"""The account's notification and Web Push routes: a signed-in session only (an API token is
minted for one archive), and a member who leaves an archive, or is removed, keeps nothing
it told them."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy import select

from db.models import Notification
from tests.app_http import app_request
from tests.family_support import Member, member, name, vital
from tests.test_close_family_notices import close, join, look, me

pytestmark = pytest.mark.asyncio

SAT_5_DEC = datetime(2026, 12, 5, 7, 5, tzinfo=UTC)
SUBSCRIPTION = {
    "endpoint": "https://fcm.googleapis.com/fcm/send/script-controlled",
    "keys": {"p256dh": "B" * 87, "auth": "A" * 22},
}


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        ("GET", "/api/push/devices", None),
        ("POST", "/api/push/subscribe", SUBSCRIPTION),
        ("GET", "/api/notifications", None),
        ("GET", "/api/notifications/preferences", None),
    ],
)
async def test_an_archive_token_cannot_reach_the_accounts_notifications(
    api_database, method, path, payload
):
    alice = await member(api_database, "alice")
    minted = await alice.ok("POST", "/api/tokens", {"name": "script"})

    status, _body, _cookies = await app_request(
        method,
        path,
        payload=payload,
        headers={"x-api-token": minted["plaintext"]},
        client_host=alice.host,
    )

    assert status == 401
    assert (await alice.ok("GET", "/api/push/devices")) == []


async def archives_told(api_database, who: Member) -> dict[str, int]:
    user_id = UUID((await me(who))["id"])
    async with api_database.session_factory() as db:
        rows = await db.execute(
            select(Notification.workspace_id).where(Notification.user_id == user_id)
        )
        found: dict[str, int] = {}
        for (workspace_id,) in rows:
            found[str(workspace_id)] = found.get(str(workspace_id), 0) + 1
        return found


@pytest.mark.parametrize("who_ends_it", ["leaves", "is removed"])
async def test_a_member_who_leaves_an_archive_keeps_nothing_it_told_them(api_database, who_ends_it):
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    own = (await me(bob))["default_workspace_id"]
    bob_in_alices = await join(api_database, alice, bob)
    alices = bob_in_alices.workspace
    bob = replace(bob, workspace=own)
    stepan = await alice.person(name("Stepan", "Hrytsenko"), birth=vital("5 DEC 1950"))
    olena = await bob.person(name("Olena", "Kovalenko"), birth=vital("5 DEC 1988"))
    await close(bob_in_alices, stepan)
    await close(bob, olena)
    await look(api_database, SAT_5_DEC)
    assert await archives_told(api_database, bob) == {alices: 2, own: 2}

    bob_id = (await me(bob))["id"]
    ender = bob if who_ends_it == "leaves" else alice
    await ender.ok("DELETE", f"/api/workspaces/{alices}/members/{bob_id}")

    assert await archives_told(api_database, bob) == {own: 2}
