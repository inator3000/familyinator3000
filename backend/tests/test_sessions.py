"""Settings → Security → Sessions through Familyinator's own app: each sign-in
is listed with the browser and address it came from and how it signed in,
signing one out ends it at once, and nobody signs out another account's.

Every test runs on a SQLite file and, with ``INATOR_TEST_POSTGRES_URL``, on
its own PostgreSQL database.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from db.models import InviteCode
from tests.app_http import app_request
from tests.family_support import PASSWORD

pytestmark = pytest.mark.asyncio

FIREFOX = "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0"
IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
)


async def _account(database, label: str) -> str:
    invite = f"invite-{uuid4().hex}"
    async with database.session_factory() as db:
        db.add(InviteCode(code=invite))
        await db.commit()
    username = f"{label}-{uuid4().hex[:8]}"
    status, body, _cookies = await app_request(
        "POST",
        "/api/auth/register",
        payload={"username": username, "password": PASSWORD, "invite_code": invite},
        client_host=f"{label}-register",
    )
    assert status == 200, body
    return username


async def _login(username: str, *, agent: str, host: str) -> str:
    status, payload, _cookies = await app_request(
        "POST",
        "/api/auth/login",
        payload={"username": username, "password": PASSWORD},
        headers={"user-agent": agent},
        client_host=host,
    )
    assert status == 200, payload
    return payload["access_token"]


def _bearer(token: str) -> dict[str, str]:
    return {"authorization": f"Bearer {token}"}


async def test_each_sign_in_is_listed_with_its_browser_address_and_method(api_database) -> None:
    alice = await _account(api_database, "alice")
    laptop = await _login(alice, agent=FIREFOX, host="203.0.113.7")
    phone = await _login(alice, agent=IPHONE, host="198.51.100.4")

    status, sessions, _cookies = await app_request(
        "GET", "/api/auth/sessions", headers=_bearer(laptop)
    )

    assert status == 200
    signed_in = [one for one in sessions if one["ip_address"] in ("203.0.113.7", "198.51.100.4")]
    assert [
        (
            one["current"],
            one["browser"],
            one["os"],
            one["device"],
            one["ip_address"],
            one["auth_method"],
        )
        for one in signed_in
    ] == [
        (True, "Firefox", "Linux", "desktop", "203.0.113.7", "password"),
        (False, "Safari", "iOS", "mobile", "198.51.100.4", "password"),
    ]

    status, _ok, _cookies = await app_request(
        "DELETE", f"/api/auth/sessions/{signed_in[1]['id']}", headers=_bearer(laptop)
    )
    assert status == 200
    assert (await app_request("GET", "/api/auth/me", headers=_bearer(phone)))[0] == 401
    assert (await app_request("GET", "/api/auth/me", headers=_bearer(laptop)))[0] == 200


async def test_one_account_cannot_sign_out_anothers_session(api_database) -> None:
    alice = await _account(api_database, "alice")
    bob = await _account(api_database, "bob")
    alice_laptop = await _login(alice, agent=FIREFOX, host="203.0.113.7")
    bob_phone = await _login(bob, agent=IPHONE, host="198.51.100.4")
    _status, bobs, _cookies = await app_request(
        "GET", "/api/auth/sessions", headers=_bearer(bob_phone)
    )
    _status, alices, _cookies = await app_request(
        "GET", "/api/auth/sessions", headers=_bearer(alice_laptop)
    )
    assert {one["id"] for one in bobs}.isdisjoint(one["id"] for one in alices)

    status, _body, _cookies = await app_request(
        "DELETE", f"/api/auth/sessions/{bobs[0]['id']}", headers=_bearer(alice_laptop)
    )

    assert status == 404
    assert (await app_request("GET", "/api/auth/me", headers=_bearer(bob_phone)))[0] == 200
