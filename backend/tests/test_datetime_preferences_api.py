"""Date and time preferences in Familyinator: how an account wants dates and
times written (Settings → Preferences) is kept on the server, on its
``/auth/me`` beside its workspaces, changed by ``PATCH /auth/preferences``,
its own and nobody else's, and never through an API token.

Every test runs on a SQLite file and, with ``INATOR_TEST_POSTGRES_URL``, on
its own PostgreSQL database.
"""

from __future__ import annotations

import pytest

from tests.family_support import Member, member

pytestmark = pytest.mark.asyncio

AUTO = {
    "date_format": "auto",
    "clock": "auto",
    "week_start": "auto",
    "time_zone": None,
    "detected_time_zone": None,
    "detected_locale": None,
}


async def test_a_new_account_is_on_auto_and_keeps_its_workspaces_on_me(api_database) -> None:
    alice = await member(api_database, "alice")
    me = await alice.ok("GET", "/api/auth/me")
    assert me["preferences"] == AUTO
    assert me["workspaces"] and me["default_workspace_id"]


async def test_a_change_is_that_accounts_own_and_a_null_zone_is_the_browsers_again(
    api_database,
) -> None:
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")

    answer = await alice.ok(
        "PATCH",
        "/api/auth/preferences",
        {"date_format": "dotted", "clock": "24h", "week_start": "mon", "time_zone": "Europe/Kyiv"},
    )

    assert answer == {
        **AUTO,
        "date_format": "dotted",
        "clock": "24h",
        "week_start": "mon",
        "time_zone": "Europe/Kyiv",
    }
    assert (await alice.ok("GET", "/api/auth/me"))["preferences"] == answer
    assert (await bob.ok("GET", "/api/auth/me"))["preferences"] == AUTO
    await alice.ok("PATCH", "/api/auth/preferences", {"time_zone": None})
    assert (await alice.ok("GET", "/api/auth/me"))["preferences"]["time_zone"] is None


@pytest.mark.parametrize(
    "body", [{"date_format": "american"}, {"time_zone": "Mars/Base"}, {"colour": "red"}]
)
async def test_a_value_outside_the_choices_is_refused_and_nothing_changes(
    api_database, body
) -> None:
    alice = await member(api_database, "alice")
    status, _body, _cookies = await alice.call("PATCH", "/api/auth/preferences", body)
    assert status == 422
    assert (await alice.ok("GET", "/api/auth/me"))["preferences"] == AUTO


async def test_an_api_token_cannot_change_them(api_database) -> None:
    alice = await member(api_database, "alice")
    token = await alice.ok("POST", "/api/tokens", {"name": "script"})
    script = Member(token=token["plaintext"], host=alice.host)

    status, _body, _cookies = await script.call("PATCH", "/api/auth/preferences", {"clock": "12h"})

    assert status in (401, 403)
    assert (await alice.ok("GET", "/api/auth/me"))["preferences"] == AUTO
