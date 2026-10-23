from __future__ import annotations

from collections.abc import Mapping

from inator_backend_kit import (
    AsyncDatabaseRegistry,
    AsyncSessionBundle,
    EngineConfig,
    engine_config_from_env,
)
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

import db.audit  # register workspace/actor audit hooks
import db.revisions  # noqa: F401  # register the archive revision hooks
from app.config import DATABASE_URL, DB_ENGINE_DEFAULTS


def engine_config(environ: Mapping[str, str] | None = None) -> EngineConfig:
    """The application's pool and PostgreSQL timeouts: Familyinator's defaults, ``DB_*`` override."""

    return engine_config_from_env(
        environ,
        defaults=DB_ENGINE_DEFAULTS,
        pool_timeout_seconds=30,
        pool_recycle_seconds=1800,
        pool_pre_ping=True,
        hide_parameters=True,
    )


_database = AsyncDatabaseRegistry(config=engine_config())


def get_database(url: str = DATABASE_URL) -> AsyncSessionBundle:
    return _database.get(url)


def get_engine(url: str = DATABASE_URL) -> AsyncEngine:
    return get_database(url).engine


def get_session(url: str = DATABASE_URL) -> async_sessionmaker[AsyncSession]:
    return get_database(url).session_factory


async def dispose_database() -> None:
    """Release the application-owned pool after the API stops."""

    await _database.dispose()
