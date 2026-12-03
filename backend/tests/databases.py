"""Guards and dialect fixes for the database the test run selects."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from inator_backend_kit import AsyncSessionBundle, create_async_session_bundle
from sqlalchemy import make_url
from sqlalchemy.dialects.sqlite import DATETIME as SQLITE_DATETIME
from sqlalchemy.ext.asyncio import AsyncEngine

from db.base import Base


def refuse_non_scratch_database(database_url: str) -> None:
    """The suite drops and recreates every table: on a server database it
    runs only on one whose name says it is disposable (a ``test`` word, as in
    ``family_test`` or ``familyfix_suite_test``)."""

    url = make_url(database_url)
    if url.get_backend_name() == "sqlite":
        return
    if "test" not in (url.database or "").split("_"):
        raise RuntimeError(
            f"Refusing to run the tests on {url.database!r}: they drop every table. "
            "Use a scratch database with a 'test' word in its name, e.g. family_test"
        )


@asynccontextmanager
async def fresh_database() -> AsyncIterator[AsyncSessionBundle]:
    """A test's own engine on DATABASE_URL, with an empty schema.

    The kit's engine turns SQLite foreign keys on for every connection, so the
    composite tenant keys are enforced as on PostgreSQL. With DATABASE_URL on
    a scratch PostgreSQL database the same tests run against it.
    """

    bundle = create_async_session_bundle(os.environ["DATABASE_URL"])
    try:
        async with empty_schema(bundle.engine):
            yield bundle
    finally:
        await bundle.dispose()


@asynccontextmanager
async def database_bundle(database_url: str) -> AsyncIterator[AsyncSessionBundle]:
    """An empty schema on ``database_url`` that every route of the app uses
    for the length of the block, through its database dependency."""

    from app.infrastructure import notifications
    from app.main import app
    from app.transport.dependencies import get_db
    from db.session import get_session

    bundle = create_async_session_bundle(database_url)

    async def _db():
        async with bundle.session_factory() as session:
            yield session

    try:
        async with empty_schema(bundle.engine):
            app.dependency_overrides[get_db] = _db
            # The push store's sessions too (app/infrastructure/notifications.py).
            notifications.sessions = lambda: bundle.session_factory
            try:
                yield bundle
            finally:
                app.dependency_overrides.pop(get_db, None)
                notifications.sessions = get_session
    finally:
        await bundle.dispose()


@asynccontextmanager
async def database_bundle_on(database_url: str) -> AsyncIterator[AsyncSessionBundle]:
    """The app's routes on the schema already at ``database_url`` (a migration
    test's database), for the length of the block; the rows stay."""

    from app.infrastructure import notifications
    from app.main import app
    from app.transport.dependencies import get_db
    from db.session import get_session

    bundle = create_async_session_bundle(database_url)

    async def _db():
        async with bundle.session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _db
    notifications.sessions = lambda: bundle.session_factory
    try:
        yield bundle
    finally:
        app.dependency_overrides.pop(get_db, None)
        notifications.sessions = get_session
        await bundle.dispose()


@asynccontextmanager
async def empty_schema(engine: AsyncEngine) -> AsyncIterator[None]:
    """Familyinator's tables, empty, on ``engine`` for the length of the block."""

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    try:
        yield
    finally:
        # An in-memory SQLite database goes with its pool. Dropping its
        # tables would also run SQLite's implicit DELETE and fire the
        # ON DELETE actions of the rows still in them.
        if engine.dialect.name != "sqlite":
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.drop_all)


def store_sqlite_timestamps_like_postgresql() -> None:
    """Give SQLite's ``DateTime(timezone=True)`` PostgreSQL's ``timestamptz`` behaviour.

    SQLite keeps no offset: it writes an aware value's wall time and reads a
    naive one back. Production is PostgreSQL, which stores the instant and
    reads it back aware, and the code is written for that: on SQLite an
    aware value cannot be compared with a naive one read back (a 500). So the
    test engines write every aware value in UTC and read it back as UTC.
    """

    if getattr(SQLITE_DATETIME, "_family_tests_store_utc", False):
        return
    plain_bind = SQLITE_DATETIME.bind_processor
    plain_result = SQLITE_DATETIME.result_processor

    def bind_processor(self, dialect):
        process = plain_bind(self, dialect)
        if not self.timezone or process is None:
            return process

        def to_utc(value):
            if isinstance(value, datetime) and value.tzinfo is not None:
                value = value.astimezone(UTC)
            return process(value)

        return to_utc

    def result_processor(self, dialect, coltype):
        process = plain_result(self, dialect, coltype)
        if not self.timezone or process is None:
            return process

        def as_utc(value):
            value = process(value)
            return value.replace(tzinfo=UTC) if value is not None else None

        return as_utc

    SQLITE_DATETIME.bind_processor = bind_processor
    SQLITE_DATETIME.result_processor = result_processor
    SQLITE_DATETIME._family_tests_store_utc = True
