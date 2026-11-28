"""An invite's lifetime is the server's (backend-kit 2.0).

Every new invite lasts ``INVITE_TTL_DAYS`` (7 when unset, which is how
Familyinator runs); ``POST /api/invites`` takes only ``note``, and a client that
still sends a lifetime is refused (422) instead of having it ignored.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import pytest_asyncio

from db.base import Base
from db.session import get_engine, get_session
from tests.app_http import app_request
from tests.invites_support import admins_invite, everyone_creates_invites

PASSWORD = "invite-owner-password"


@pytest_asyncio.fixture
async def access_token() -> AsyncIterator[str]:
    """A user registered through the API, so they own a workspace."""
    engine = get_engine()
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    async with get_session()() as db:
        invite = await admins_invite(db)
        # An install that had accounts before 0026: everyone still invites.
        await everyone_creates_invites(db)

    status, registered, _cookies = await app_request(
        "POST",
        "/api/auth/register",
        payload={
            "username": f"invites-{uuid4().hex[:12]}",
            "password": PASSWORD,
            "invite_code": invite,
        },
    )
    assert status == 200, registered
    yield registered["access_token"]

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)


async def _create_invite(access_token: str, body: dict) -> tuple[int, dict]:
    status, payload, _cookies = await app_request(
        "POST",
        "/api/invites",
        payload=body,
        headers={"authorization": f"Bearer {access_token}"},
    )
    return status, payload


@pytest.mark.asyncio
async def test_a_new_invite_lasts_the_servers_seven_days(access_token: str) -> None:
    before = datetime.now(UTC)
    status, created = await _create_invite(access_token, {"note": "for mum"})
    after = datetime.now(UTC)

    assert status == 200, created
    expires = datetime.fromisoformat(created["expires"])
    assert before + timedelta(days=7) - timedelta(seconds=1) <= expires
    assert expires <= after + timedelta(days=7) + timedelta(seconds=1)


@pytest.mark.asyncio
async def test_a_client_lifetime_is_refused(access_token: str) -> None:
    status, refused = await _create_invite(access_token, {"note": "for mum", "expiresIn": "30d"})

    assert status == 422, refused
