"""Minting an API token through Familyinator's own app needs the current password."""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
import pytest_asyncio

from db.base import Base
from db.models import InviteCode
from db.session import get_engine, get_session
from tests.app_http import app_request

PASSWORD = "token-owner-password"


@pytest_asyncio.fixture
async def access_token() -> AsyncIterator[str]:
    """A user registered through the API, so they own a workspace."""
    engine = get_engine()
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    invite = f"invite-{uuid4().hex}"
    async with get_session()() as db:
        db.add(InviteCode(code=invite))
        await db.commit()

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
async def test_a_token_without_the_current_password_is_refused(access_token: str) -> None:
    status, body = await _create_token(access_token)

    assert status == 422
    assert ["body", "currentPassword"] in [error["loc"] for error in body["detail"]]
    assert await _listed_names(access_token) == []


@pytest.mark.asyncio
async def test_a_token_with_a_wrong_password_is_refused_and_not_stored(
    access_token: str,
) -> None:
    status, body = await _create_token(access_token, currentPassword="not-the-password")

    assert status == 400
    assert body["detail"]["code"] == "current_password_invalid"
    assert await _listed_names(access_token) == []


@pytest.mark.asyncio
async def test_the_current_password_mints_a_listed_token(access_token: str) -> None:
    status, created = await _create_token(access_token, currentPassword=PASSWORD)

    assert status == 200, created
    assert created["name"] == "home assistant"
    assert created["plaintext"].startswith("family_")
    assert await _listed_names(access_token) == ["home assistant"]
