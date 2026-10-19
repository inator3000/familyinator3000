"""A statement cut by ``DB_STATEMENT_TIMEOUT_SECONDS`` is a retryable 503, not a 500.

Familyinator bounds every statement (``db/session.py``). Since backend-kit 0.26.1 a
statement PostgreSQL cancels for its timeout answers 503 ``database_busy``
with ``Retry-After``, and the OpenAPI document lists that 503 on every route
that runs the session dependency, so a generated client knows to retry.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
import pytest_asyncio
from inator_backend_kit import AsyncDatabaseRegistry, EngineConfig, hash_password
from inator_backend_kit.testing import asgi_client
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.main import app
from app.transport.dependencies import get_db, provision_personal_workspace
from db.base import Base
from db.models import User
from tests.app_http import PUBLIC_ORIGIN

PASSWORD = "busy-password-1"


@pytest_asyncio.fixture
async def one_second_postgresql(postgres_database: str) -> AsyncIterator[AsyncSession]:
    """The app on a PostgreSQL database whose statements give up after a second."""

    url = make_url(postgres_database).set(drivername="postgresql+asyncpg")
    registry = AsyncDatabaseRegistry(config=EngineConfig(statement_timeout_seconds=1))
    database = registry.get(url.render_as_string(hide_password=False))
    async with database.engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async def _db() -> AsyncIterator[AsyncSession]:
        async with database.session_factory() as db:
            yield db

    app.dependency_overrides[get_db] = _db
    try:
        async with database.session_factory() as db:
            yield db
    finally:
        app.dependency_overrides.pop(get_db, None)
        await registry.dispose()


@pytest.mark.asyncio
async def test_postgresql_statement_over_the_timeout_answers_503_with_retry_after(
    one_second_postgresql: AsyncSession,
):
    db = one_second_postgresql
    username = f"busy-{uuid4().hex[:12]}"
    user = User(
        username=username, email=f"{username}@example.test", password_hash=hash_password(PASSWORD)
    )
    db.add(user)
    await db.flush()
    await provision_personal_workspace(user, db)
    await db.commit()
    async with asgi_client(app, origin=PUBLIC_ORIGIN) as client:
        login = await client.post(
            "/api/auth/login", json={"username": username, "password": PASSWORD}
        )
        assert login.status_code == 200, login.text
        auth = {"authorization": f"Bearer {login.json()['access_token']}"}

        # Another transaction holds the workspaces table, as a long migration
        # or bulk write would: the list query queues behind it until its
        # timeout.
        await db.execute(text("LOCK TABLE workspaces IN ACCESS EXCLUSIVE MODE"))
        try:
            busy = await asyncio.wait_for(client.get("/api/workspaces", headers=auth), timeout=30)
        finally:
            await db.rollback()

        assert busy.status_code == 503, busy.text
        assert busy.json()["detail"]["code"] == "database_busy"
        assert int(busy.headers["retry-after"]) > 0
        assert (await client.get("/api/workspaces", headers=auth)).status_code == 200


def test_openapi_lists_the_database_busy_503_on_routes_that_read_the_database():
    operation = app.openapi()["paths"]["/api/workspaces"]["get"]
    busy = operation["responses"]["503"]
    assert "Retry-After" in busy["headers"]
    schema = busy["content"]["application/json"]["schema"]
    assert "database_busy" in str(schema)
