from inator_backend_kit import run_alembic_env

import db.models  # noqa: F401  # registers every table on Base.metadata
from app.config import DATABASE_URL
from db.base import Base

run_alembic_env(Base.metadata, database_url=DATABASE_URL)
