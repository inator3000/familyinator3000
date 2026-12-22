"""ntfy, each account's own topic: offered in Settings → Notifications, the
access token stored as a keyring envelope and never answered, and the Close
family dates reaching the topic once the account ticks ntfy for them.

Every test runs on a SQLite file and, with ``INATOR_TEST_POSTGRES_URL``, on
its own PostgreSQL database.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from urllib.parse import urlsplit

import pytest
import sqlalchemy as sa
from inator_backend_kit.notifications import Channel, DeliveryWorker, Notifier

from app.application.notices.close_dates import DAILY
from app.application.notices.events import BIRTHDAY, DIGEST, EVENTS
from app.infrastructure.notifications import TABLES
from app.secret_storage import ENVELOPE_PREFIX, get_keyring
from db.models import UserPreferences
from tests.family_support import member, name, vital

pytestmark = pytest.mark.asyncio

PREFERENCES = "/api/notifications/preferences"
TOPIC = "https://ntfy.sh/olena-0123456789abcdefghij"
TOKEN = "tk_olena_0123456789"
PURPOSE = "notification_settings.ntfy_token"
# No account here names a time zone, so it counts in UTC: past the default time, 09:00.
SAT_5_DEC = datetime(2026, 12, 5, 9, 5, tzinfo=UTC)


class FakeNtfy:
    """The ntfy servers' half: what each account's topic was sent."""

    def __init__(self) -> None:
        self.published: list[dict] = []

    async def send(self, target, title, body="", *, url=None):
        self.published.append(
            {"topic": target.url, "token": target.token, "title": title, "body": body, "url": url}
        )
        return type("Result", (), {"status": "sent", "error": None})()


async def _stored_token(database) -> str | None:
    async with database.session_factory() as session:
        return (
            await session.execute(sa.text("SELECT ntfy_token FROM notification_settings"))
        ).scalar_one()


async def _deliver(database, ntfy: FakeNtfy) -> None:
    """The day's look, then one round of the delivery worker, at ``SAT_5_DEC``."""

    notifier = Notifier(
        EVENTS,
        TABLES,
        available=(Channel.INBOX, Channel.PUSH, Channel.NTFY),
        clock=lambda: SAT_5_DEC,
        preferences_model=UserPreferences,
    )
    await DAILY.run(notifier, database.session_factory, now=SAT_5_DEC)
    await DeliveryWorker(notifier, database.session_factory, ntfy=ntfy).run_once(SAT_5_DEC)


async def test_ntfy_is_offered_to_every_account(api_database) -> None:
    alice = await member(api_database, "alice")

    prefs = await alice.ok("GET", PREFERENCES)

    assert prefs["ntfy"] == {"url": None, "token_set": False}
    assert {c["key"]: c["available"] for c in prefs["channels"]}["ntfy"] is True


async def test_a_saved_token_is_stored_encrypted_and_never_answered(api_database) -> None:
    alice = await member(api_database, "alice")

    saved = await alice.ok("PUT", PREFERENCES, {"ntfy": {"url": TOPIC, "token": TOKEN}})

    assert saved["ntfy"] == {"url": TOPIC, "token_set": True}
    stored = await _stored_token(api_database)
    assert stored is not None and stored.startswith(ENVELOPE_PREFIX)
    assert TOKEN not in stored
    assert get_keyring().decrypt(stored, PURPOSE) == TOKEN
    assert TOKEN not in json.dumps(saved)
    assert TOKEN not in json.dumps(await alice.ok("GET", PREFERENCES))


async def test_the_days_dates_and_the_digest_reach_the_accounts_topic(api_database) -> None:
    alice = await member(api_database, "alice")
    olena = await alice.person(name("Olena", "Kovalenko"), birth=vital("5 DEC 1988"))
    await alice.ok("POST", "/api/me/close-family", {"person_ids": [olena["id"]]})
    await alice.ok(
        "PUT",
        PREFERENCES,
        {
            "events": {BIRTHDAY: {"ntfy": True}, DIGEST: {"ntfy": True}},
            "ntfy": {"url": TOPIC, "token": TOKEN},
        },
    )
    ntfy = FakeNtfy()

    await _deliver(api_database, ntfy)

    [birthday] = [p for p in ntfy.published if p["title"] == "Olena Kovalenko turns 38"]
    [digest] = [p for p in ntfy.published if p["title"].startswith("Close family · ")]
    assert len(ntfy.published) == 2
    assert birthday["body"] == "Today"
    assert digest["body"] == "Today: Olena Kovalenko turns 38"
    assert {(p["topic"], p["token"]) for p in ntfy.published} == {(TOPIC, TOKEN)}
    paths = {urlsplit(p["url"]).path for p in ntfy.published}
    assert paths == {f"/people/{olena['id']}", "/timeline"}


async def test_an_account_without_a_topic_gets_no_ntfy(api_database) -> None:
    alice = await member(api_database, "alice")
    olena = await alice.person(name("Olena", "Kovalenko"), birth=vital("5 DEC 1988"))
    await alice.ok("POST", "/api/me/close-family", {"person_ids": [olena["id"]]})
    await alice.ok(
        "PUT", PREFERENCES, {"events": {BIRTHDAY: {"ntfy": True}, DIGEST: {"ntfy": True}}}
    )
    ntfy = FakeNtfy()

    await _deliver(api_database, ntfy)

    assert ntfy.published == []
