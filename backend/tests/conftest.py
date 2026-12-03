import os
import tempfile

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "familyinator-tests-only-secret-not-for-production")
os.environ.setdefault("BROWSER_SESSION_PUBLIC_ORIGIN", "https://app.example.test")
# The app's file store; each test that writes files gets its own (``file_store``).
os.environ.setdefault("FAMILY_FILES_DIR", tempfile.mkdtemp(prefix="family-files-tests-"))
# Each test process encrypts with a keyring of its own, never a deployment's.
os.environ["DATA_ENCRYPTION_KEYRING_FILE"] = os.path.join(
    tempfile.mkdtemp(prefix="family-keyring-tests-"), "keyring.json"
)

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio
from inator_backend_kit import AsyncSessionBundle
from inator_backend_kit.secret_storage import initialize_keyring_file
from sqlalchemy import make_url

from app.secret_storage import STORAGE_FORMAT
from db.session import get_engine
from tests.databases import (
    database_bundle,
    refuse_non_scratch_database,
    store_sqlite_timestamps_like_postgresql,
)

pytest_plugins = ["inator_backend_kit.testing"]

refuse_non_scratch_database(os.environ["DATABASE_URL"])
initialize_keyring_file(Path(os.environ["DATA_ENCRYPTION_KEYRING_FILE"]), STORAGE_FORMAT)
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


# -- GEDCOM import: a file store and upload directory per test, one owner ------


@pytest.fixture
def stores(tmp_path, monkeypatch):
    from inator_backend_kit import DiskSpaceGuard

    from app import config
    from app.infrastructure.file_store import DiskFileStore, get_file_store
    from app.infrastructure.import_archives import DiskImportArchives, get_import_archives
    from app.main import app
    from app.transport.dependencies import get_file_limits, get_import_limits
    from tests.gedcom_support import FILE_LIMITS, LIMITS

    store = DiskFileStore(tmp_path / "family-files", DiskSpaceGuard(tmp_path, 0))
    archives = DiskImportArchives(tmp_path / "family-files" / ".imports", store.guard)
    app.dependency_overrides[get_file_store] = lambda: store
    app.dependency_overrides[get_import_archives] = lambda: archives
    # A workspace delete takes the folders through the providers themselves: they
    # point at this test's directory too.
    monkeypatch.setattr(config, "FAMILY_FILES_DIR", str(store.root))
    get_file_store.cache_clear()
    get_import_archives.cache_clear()
    app.dependency_overrides[get_import_limits] = lambda: LIMITS
    app.dependency_overrides[get_file_limits] = lambda: FILE_LIMITS
    try:
        yield store, archives
    finally:
        for dependency in (get_file_store, get_import_archives, get_import_limits, get_file_limits):
            app.dependency_overrides.pop(dependency, None)
        get_file_store.cache_clear()
        get_import_archives.cache_clear()


@pytest_asyncio.fixture
async def owner(api_database):
    from tests.family_support import member

    return await member(api_database, "importer")
