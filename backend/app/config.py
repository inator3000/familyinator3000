from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.environ["DATABASE_URL"]
STATIC_DIR = os.getenv("STATIC_DIR", "/app/static")
CORS_ORIGINS = [
    origin.strip() for origin in os.getenv("CORS_ORIGINS", "").split(",") if origin.strip()
]


# Familyinator's defaults for the kit's DB_POOL_SIZE, DB_MAX_OVERFLOW,
# DB_STATEMENT_TIMEOUT_SECONDS and DB_IDLE_IN_TRANSACTION_TIMEOUT_SECONDS
# (db/session.py); the environment overrides each. The application's pool
# (Alembic builds its own engine): one household's requests are short, so
# five connections plus five on demand are plenty, half a minute bounds any
# statement and a minute idle inside a transaction leaves room as well.
DB_ENGINE_DEFAULTS = {
    "pool_size": 5,
    "max_overflow": 5,
    "statement_timeout_seconds": 30,
    "idle_in_transaction_session_timeout_seconds": 60,
}
