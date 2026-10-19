"""A signed-in browser session changes its password through Familyinator's own app."""

from __future__ import annotations

from uuid import uuid4

import pytest
from inator_backend_kit import hash_password

from db.base import Base
from db.models import User
from db.session import get_engine, get_session
from tests.app_http import app_request


def _cookie_header(cookies: dict[str, str]) -> str:
    return "; ".join(f"{name}={value}" for name, value in cookies.items())


async def _login(username: str, password: str) -> tuple[int, str | None, dict[str, str]]:
    status, payload, cookies = await app_request(
        "POST", "/api/auth/login", payload={"username": username, "password": password}
    )
    return status, payload.get("access_token"), cookies


@pytest.mark.asyncio
async def test_browser_session_changes_its_password() -> None:
    engine = get_engine()
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)

    username = f"password-{uuid4().hex[:12]}"
    old_password = "old-browser-password"
    new_password = "new-browser-password"
    async with get_session()() as db:
        db.add(
            User(
                username=username,
                email=f"{username}@example.test",
                password_hash=hash_password(old_password),
            )
        )
        await db.commit()

    # Two devices of the same user: this tab changes the password, the other
    # one must be signed out by it.
    status, this_tab, this_tab_cookies = await _login(username, old_password)
    assert status == 200
    status, other_device, other_device_cookies = await _login(username, old_password)
    assert status == 200

    status, refused, _cookies = await app_request(
        "POST",
        "/api/auth/password",
        payload={"current_password": "not-the-password", "new_password": new_password},
        headers={"authorization": f"Bearer {this_tab}"},
    )
    assert status == 400
    assert refused["detail"]["code"] == "current_password_invalid"

    status, _payload, _cookies = await app_request(
        "POST",
        "/api/auth/password",
        payload={"current_password": old_password, "new_password": new_password},
        headers={"authorization": f"Bearer {this_tab}"},
    )
    assert status == 204

    status, _token, _cookies = await _login(username, old_password)
    assert status == 401
    status, _token, _cookies = await _login(username, new_password)
    assert status == 200

    # The tab that changed it stays signed in and keeps refreshing.
    status, _me, _cookies = await app_request(
        "GET", "/api/auth/me", headers={"authorization": f"Bearer {this_tab}"}
    )
    assert status == 200
    status, _refreshed, _cookies = await app_request(
        "POST", "/api/auth/refresh", headers={"cookie": _cookie_header(this_tab_cookies)}
    )
    assert status == 200

    # The other device is signed out: its access token and its refresh cookie.
    status, _me, _cookies = await app_request(
        "GET", "/api/auth/me", headers={"authorization": f"Bearer {other_device}"}
    )
    assert status == 401
    status, _refreshed, _cookies = await app_request(
        "POST", "/api/auth/refresh", headers={"cookie": _cookie_header(other_device_cookies)}
    )
    assert status == 401

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
