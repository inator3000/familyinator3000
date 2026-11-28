"""Settings → Instance, hashed invites, account pictures and single sign-on in Familyinator.

What Familyinator wires from backend-kit, seen from outside, on SQLite and
PostgreSQL: only an admin reaches the admin routes; a disabled account is
refused until enabled, and the API token it had stays refused; no account is
deleted (an archive keeps who wrote what); an invite reads
FAMILY-XXXX-XXXX-XXXX, is answered whole only by the POST that makes it and
the table keeps its hash; a code issued before the upgrade still admits once
hashed; a revoked invite admits nobody; an account's picture is set, seen by
those who share a workspace with it (and the admin) and removed; single
sign-on stays off while OIDC_ISSUER and OIDC_CLIENT_ID are unset; the
bootstrap code opens only an instance without accounts.
"""

from __future__ import annotations

import json
from dataclasses import replace
from uuid import UUID, uuid4

import pytest
from inator_backend_kit import AsyncSessionBundle, hash_plaintext_invite_codes
from sqlalchemy import select, update

from db.models import ApiToken, BrowserSession, InviteCode, OidcIdentity, User
from tests.app_http import app_request, app_request_raw
from tests.family_support import PASSWORD, Member
from tests.invites_support import admins_invite
from tests.media_support import download, image_bytes, multipart

pytestmark = pytest.mark.asyncio


async def _register(username: str, code: str, host: str) -> tuple[int, dict]:
    status, body, _cookies = await app_request(
        "POST",
        "/api/auth/register",
        payload={"username": username, "password": PASSWORD, "invite_code": code},
        client_host=host,
    )
    return status, body


async def _sign_in(username: str, host: str) -> tuple[int, dict]:
    status, body, _cookies = await app_request(
        "POST",
        "/api/auth/login",
        payload={"username": username, "password": PASSWORD},
        client_host=host,
    )
    return status, body


async def account(
    database: AsyncSessionBundle, label: str, *, admin: bool = False
) -> tuple[Member, UUID, str]:
    """An account registered through the API with an admin's invite; made an
    admin in the database when ``admin``. Its member, id and username."""

    async with database.session_factory() as db:
        code = await admins_invite(db)
    username = f"{label}-{uuid4().hex[:8]}"
    host = f"{label}-{uuid4().hex[:6]}"
    status, body = await _register(username, code, host)
    assert status == 200, body
    async with database.session_factory() as db:
        user_id = await db.scalar(select(User.id).where(User.username == username))
        if admin:
            await db.execute(update(User).where(User.id == user_id).values(is_admin=True))
            await db.commit()
    return Member(token=body["access_token"], host=host), user_id, username


def _error(body: dict) -> str | None:
    detail = body.get("detail") if isinstance(body, dict) else None
    return detail.get("code") if isinstance(detail, dict) else None


async def test_only_an_admin_reaches_the_admin_routes(api_database):
    admin, _admin_id, admin_name = await account(api_database, "admin", admin=True)
    someone, target, someone_name = await account(api_database, "someone")

    users = await admin.ok("GET", "/api/admin/users")
    assert {admin_name, someone_name} <= {row["username"] for row in users}
    for method, path, body in (
        ("GET", "/api/admin/users", None),
        ("GET", "/api/admin/settings", None),
        ("PATCH", "/api/admin/settings", {"registration_mode": "open"}),
        ("PATCH", f"/api/admin/users/{target}", {"is_admin": True}),
        ("POST", f"/api/admin/users/{target}/disable", None),
        ("POST", f"/api/admin/users/{target}/enable", None),
        ("DELETE", f"/api/admin/users/{target}", None),
        ("POST", f"/api/admin/users/{target}/password-reset", None),
        ("GET", "/api/admin/sso", None),
        ("POST", "/api/admin/sso/test", None),
    ):
        status, code, _params = await someone.refused(method, path, body)
        assert (status, code) == (403, "admin_required"), (method, path)
    assert (await someone.ok("GET", "/api/auth/me"))["is_admin"] is False
    # Nothing the refused calls asked for happened.
    settings = await admin.ok("GET", "/api/admin/settings")
    assert settings["registration_mode"] == "invite"
    async with api_database.session_factory() as db:
        row = await db.get(User, target)
        assert (row.is_admin, row.disabled_at, row.password_reset_hash) == (False, None, None)


async def test_a_disabled_account_is_refused_until_enabled_and_its_token_stays_refused(
    api_database,
):
    admin, _admin_id, _name = await account(api_database, "admin", admin=True)
    someone, target, username = await account(api_database, "someone")
    minted = await someone.ok("POST", "/api/tokens", {"name": "home assistant", "expiresIn": "90d"})

    async def with_token() -> int:
        """``GET /api/tokens/whoami`` with the API token alone (``X-API-Token``)."""
        status, _body, _cookies = await app_request(
            "GET",
            "/api/tokens/whoami",
            headers={"x-api-token": minted["plaintext"]},
            client_host=someone.host,
        )
        return status

    await someone.ok("GET", "/api/people")
    assert await with_token() == 200

    disabled = await admin.ok("POST", f"/api/admin/users/{target}/disable")
    assert disabled["disabled"] is True
    assert (await someone.call("GET", "/api/people"))[0] == 401
    assert await with_token() == 401
    status, body = await _sign_in(username, someone.host)
    assert (status, _error(body)) == (403, "account_disabled")

    await admin.ok("POST", f"/api/admin/users/{target}/enable")
    status, body = await _sign_in(username, someone.host)
    assert status == 200, body
    await replace(someone, token=body["access_token"]).ok("GET", "/api/people")
    # The token it had when disabled was revoked with it: a new one is minted.
    assert await with_token() == 401


async def test_an_admin_deletes_no_account(api_database):
    admin, _admin_id, _name = await account(api_database, "admin", admin=True)
    _someone, target, _username = await account(api_database, "someone")

    users = await admin.ok("GET", "/api/admin/users")
    assert next(row for row in users if row["id"] == str(target))["can_delete"] is False
    status, _code, _params = await admin.refused("DELETE", f"/api/admin/users/{target}")
    assert status in (403, 404, 405, 409)
    async with api_database.session_factory() as db:
        assert await db.get(User, target) is not None


async def test_an_invite_reads_family_is_answered_once_and_the_table_keeps_its_hash(
    api_database,
):
    admin, _admin_id, _name = await account(api_database, "admin", admin=True)

    created = await admin.ok("POST", "/api/invites", {"note": "for a cousin"})
    code = created["code"]
    assert code.startswith("FAMILY-") and len(code) == len("FAMILY-XXXX-XXXX-XXXX"), code
    listed = await admin.ok("GET", "/api/invites")
    assert listed and all(row["code"] is None for row in listed), listed
    assert next(row for row in listed if row["id"] == created["id"])["hint"] == code[-4:]
    async with api_database.session_factory() as db:
        stored = (await db.scalars(select(InviteCode.code))).all()
    assert code not in stored and all(len(value) == 64 for value in stored)

    # Typed in lower case and without dashes, it still admits once.
    status, body = await _register(f"cousin-{uuid4().hex[:6]}", code.lower().replace("-", ""), "c")
    assert status == 200, body
    status, _body = await _register(f"cousin-{uuid4().hex[:6]}", code, "c2")
    assert status >= 400


async def test_a_code_issued_before_the_upgrade_still_admits_once_hashed(api_database):
    # 0026_instance_admin hashes every plaintext code in place with the kit's
    # hash_plaintext_invite_codes; a code handed out before it (WI-… from the
    # older kit) keeps working, once.
    await account(api_database, "admin", admin=True)
    old = "WI-AB12-CD34-EF56"
    async with api_database.session_factory() as db:
        db.add(InviteCode(code=old))
        await db.commit()
    async with api_database.session_factory() as db:
        await db.run_sync(
            lambda session: hash_plaintext_invite_codes(session.connection(), prefix="FAMILY")
        )
        await db.commit()
    async with api_database.session_factory() as db:
        stored = (await db.scalars(select(InviteCode.code))).all()
    assert old not in stored

    status, body = await _register(f"veteran-{uuid4().hex[:6]}", old, "v")
    assert status == 200, body
    assert (await _register(f"veteran-{uuid4().hex[:6]}", old, "v2"))[0] >= 400


async def test_an_invite_revoked_by_id_no_longer_admits(api_database):
    admin, _admin_id, _name = await account(api_database, "admin", admin=True)
    created = await admin.ok("POST", "/api/invites", {})

    await admin.ok("DELETE", f"/api/invites/by-id/{created['id']}")
    late = f"late-{uuid4().hex[:6]}"
    assert (await _register(late, created["code"], "l"))[0] >= 400
    async with api_database.session_factory() as db:
        assert await db.scalar(select(User.id).where(User.username == late)) is None


async def _put_picture(m: Member) -> tuple[int, dict]:
    body, content_type = multipart(
        [(image_bytes(size=(256, 256)), "me.png")],
        {"crop_x": "0", "crop_y": "0", "crop_w": "1", "crop_h": "1"},
        content_type="image/png",
    )
    status, _headers, out = await app_request_raw(
        "PUT",
        "/api/auth/avatar",
        body=body,
        content_type=content_type,
        headers={"authorization": f"Bearer {m.token}"},
        client_host=m.host,
    )
    return status, json.loads(out) if out else {}


async def test_an_account_picture_is_seen_by_who_shares_a_workspace_and_removed(api_database):
    owner, _owner_id, owner_name = await account(api_database, "owner")
    stranger, _id, _name = await account(api_database, "stranger")
    admin, _id, _name = await account(api_database, "admin", admin=True)
    cousin, _id, _name = await account(api_database, "cousin")
    shared = (await owner.ok("POST", "/api/workspaces", {"name": "Kovalenko archive"}))["id"]
    invite = await owner.ok("POST", f"/api/workspaces/{shared}/invites", {"role": "viewer"})
    await cousin.ok("POST", f"/api/workspace-invites/{invite['code']}/accept")

    status, body = await _put_picture(owner)
    assert status == 200, body
    url = (await owner.ok("GET", "/api/auth/me"))["avatar"]
    assert url and url.startswith("/api/avatars/"), url
    status, headers, _picture = await download(owner, url)
    assert (status, headers["content-type"]) == (200, "image/webp")
    for viewer, expected in ((cousin, 200), (admin, 200), (stranger, 404)):
        assert (await download(viewer, url))[0] == expected, viewer.host
    members = (await owner.ok("GET", f"/api/workspaces/{shared}"))["members"]
    assert next(row for row in members if row["username"] == owner_name)["avatar"] == url

    await owner.ok("DELETE", "/api/auth/avatar")
    assert (await owner.ok("GET", "/api/auth/me"))["avatar"] is None
    assert (await download(owner, url))[0] == 404


async def test_single_sign_on_is_off_until_its_environment_is_set(api_database):
    status, options, _cookies = await app_request("GET", "/api/auth/sign-in-options")
    assert status == 200 and options["providers"] == [], options

    status, headers, _body = await app_request_raw("GET", "/api/auth/oidc/sso/start")
    location = {name.lower(): value for name, value in headers}["location"]
    assert status == 303 and "sso_error=not_configured" in location, location
    status, headers, _body = await app_request_raw(
        "GET", "/api/auth/oidc/sso/callback?code=forged&state=forged"
    )
    named = [(name.lower(), value) for name, value in headers]
    assert status == 303 and "sso_error" in dict(named)["location"]
    assert not any(
        name == "set-cookie" and "familyinator_refresh_token=" in value and "Max-Age=0" not in value
        for name, value in named
    )
    async with api_database.session_factory() as db:
        assert (await db.scalars(select(OidcIdentity.id))).all() == []
        assert (await db.scalars(select(BrowserSession.id))).all() == []
        assert (await db.scalars(select(User.id))).all() == []


async def test_the_bootstrap_code_opens_only_an_instance_without_accounts(api_database):
    # No BOOTSTRAP_CODE in this environment: nothing admits the first account,
    # and once an account exists sign-up asks for an invite, not the code.
    status, registration, _cookies = await app_request("GET", "/api/auth/registration")
    assert registration == {"mode": "bootstrap", "invite_code_prefix": "FAMILY"}
    status, body = await _register("first-account", "anything-long-1", "b")
    assert (status, _error(body)) == (400, "bootstrap_code_invalid"), body
    async with api_database.session_factory() as db:
        assert (await db.scalars(select(User.id))).all() == []
        assert (await db.scalars(select(ApiToken.id))).all() == []

    await account(api_database, "admin", admin=True)
    status, body = await _register("first-account", "anything-long-1", "b")
    assert status == 400 and _error(body) != "bootstrap_code_invalid", body
    status, registration, _cookies = await app_request("GET", "/api/auth/registration")
    assert registration == {"mode": "invite", "invite_code_prefix": "FAMILY"}
