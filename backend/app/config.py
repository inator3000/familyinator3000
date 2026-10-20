from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.environ["DATABASE_URL"]
STATIC_DIR = os.getenv("STATIC_DIR", "/app/static")
CORS_ORIGINS = [
    origin.strip() for origin in os.getenv("CORS_ORIGINS", "").split(",") if origin.strip()
]

# Photos and scans. The directory is the Compose bind mount
# (``FAMILY_FILES_HOST_DIR`` on the host); paths below it come from generated
# ids only. The free-space reserve is the kit's ``DISK_RESERVE_BYTES``.
MiB = 1024 * 1024
FAMILY_FILES_DIR = os.getenv("FAMILY_FILES_DIR", "/app/family-files")
FAMILY_FILE_MAX_BYTES = int(os.getenv("FAMILY_FILE_MAX_BYTES", str(25 * MiB)))
FAMILY_MEDIA_MAX = int(os.getenv("FAMILY_MEDIA_MAX", "20000"))
FAMILY_UPLOAD_FILES_MAX = int(os.getenv("FAMILY_UPLOAD_FILES_MAX", "10"))

# GEDCOM imports: the upload (a .ged, or a ZIP with its media) waits under
# FAMILY_FILES_DIR/.imports until its import ends. The GEDCOM text, the ZIP's
# entries and the file's lines and records are bounded on their own.
FAMILY_IMPORT_MAX_BYTES = int(os.getenv("FAMILY_IMPORT_MAX_BYTES", str(1024 * MiB)))
FAMILY_IMPORT_GEDCOM_MAX_BYTES = int(os.getenv("FAMILY_IMPORT_GEDCOM_MAX_BYTES", str(64 * MiB)))
FAMILY_IMPORT_MAX_ENTRIES = int(os.getenv("FAMILY_IMPORT_MAX_ENTRIES", "20000"))
FAMILY_IMPORT_MAX_LINES = int(os.getenv("FAMILY_IMPORT_MAX_LINES", "2000000"))
FAMILY_IMPORT_MAX_RECORDS = int(os.getenv("FAMILY_IMPORT_MAX_RECORDS", "200000"))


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
