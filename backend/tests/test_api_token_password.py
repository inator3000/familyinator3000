"""Minting an API token does not ask for the current password.

Fleet decision (backend-kit 1.12): an account that signs in through single
sign-on has no password, so `POST /api/tokens` mints from the signed-in
session alone; a stray `currentPassword` (old clients) is ignored.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
import pytest_asyncio

from db.base import Base
from db.session import get_engine, get_session
from tests.app_http import app_request
from tests.invites_support import admins_invite

PASSWORD = "token-owner-password"


@pytest_asyncio.fixture
async def access_token() -> AsyncIterator[str]:
    """A user registered through the API, so they own a workspace."""
    engine = get_engine()
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    async with get_session()() as db:
        invite = await admins_invite(db)

    status, registered, _cookies = await app_request(
        "POST",
        "/api/auth/register",
        payload={
            "username": f"tokens-{uuid4().hex[:12]}",
            "password": PASSWORD,
            "invite_code": invite,
        },
    )
    assert status == 200, registered
    yield registered["access_token"]

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)


async def _create_token(access_token: str, **fields: str) -> tuple[int, dict]:
    status, body, _cookies = await app_request(
        "POST",
        "/api/tokens",
        payload={"name": "home assistant", "expiresIn": "90d", **fields},
        headers={"authorization": f"Bearer {access_token}"},
    )
    return status, body


async def _listed_names(access_token: str) -> list[str]:
    status, tokens, _cookies = await app_request(
        "GET", "/api/tokens", headers={"authorization": f"Bearer {access_token}"}
    )
    assert status == 200
    return [token["name"] for token in tokens]


@pytest.mark.asyncio
async def test_a_token_is_minted_without_the_current_password(access_token: str) -> None:
    status, created = await _create_token(access_token)

    assert status == 200, created
    assert created["name"] == "home assistant"
    assert created["plaintext"].startswith("family_")
    assert await _listed_names(access_token) == ["home assistant"]


@pytest.mark.asyncio
async def test_a_stray_current_password_from_an_old_client_is_ignored(
    access_token: str,
) -> None:
    status, created = await _create_token(access_token, currentPassword="not-the-password")

    assert status == 200, created
    assert await _listed_names(access_token) == ["home assistant"]
