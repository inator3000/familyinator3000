import os
import tempfile

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "familyinator-tests-only-secret-not-for-production")
os.environ.setdefault("BROWSER_SESSION_PUBLIC_ORIGIN", "https://app.example.test")
# The app's file store; each test that writes files gets its own (``file_store``).
os.environ.setdefault("FAMILY_FILES_DIR", tempfile.mkdtemp(prefix="family-files-tests-"))

from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from inator_backend_kit import AsyncSessionBundle
from sqlalchemy import make_url

from db.session import get_engine
from tests.databases import (
    database_bundle,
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


@pytest.fixture(params=["sqlite", "postgresql"])
def api_database_url(request, tmp_path) -> str:
    """Where ``api_database`` builds its schema: a SQLite file, then the kit's
    per-test PostgreSQL database (skipped without ``INATOR_TEST_POSTGRES_URL``).
    Sync, because the kit creates and drops that database with ``asyncio.run``."""

    if request.param == "postgresql":
        url = make_url(request.getfixturevalue("postgres_database"))
        return url.set(drivername="postgresql+asyncpg").render_as_string(hide_password=False)
    return f"sqlite+aiosqlite:///{tmp_path / 'family.db'}"


@pytest_asyncio.fixture
async def api_database(api_database_url: str) -> AsyncIterator[AsyncSessionBundle]:
    """An empty schema the app's routes run on for this test, SQLite and PostgreSQL."""

    async with database_bundle(api_database_url) as bundle:
        yield bundle
