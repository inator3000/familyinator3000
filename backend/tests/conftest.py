import os

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "familyinator-tests-only-secret-not-for-production")
os.environ.setdefault("BROWSER_SESSION_PUBLIC_ORIGIN", "https://app.example.test")

from collections.abc import AsyncIterator

import pytest_asyncio

from db.session import get_engine
from tests.databases import (
    refuse_non_scratch_database,
    store_sqlite_timestamps_like_postgresql,
)

pytest_plugins = ["inator_backend_kit.testing"]

refuse_non_scratch_database(os.environ["DATABASE_URL"])
store_sqlite_timestamps_like_postgresql()


@pytest_asyncio.fixture(autouse=True)
async def _app_pool_per_test() -> AsyncIterator[None]:
    # Every test runs on its own event loop. A pooled connection opened on an
    # earlier test's loop fails on the next one ("Event loop is closed"), so
    # the app's engine starts each test with an empty pool. The engine object
    # stays: the app's dependencies hold its session factory.
    yield
    await get_engine().dispose()
