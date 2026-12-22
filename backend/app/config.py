from __future__ import annotations

import os
import re
from urllib.parse import urlsplit

from dotenv import load_dotenv
from inator_backend_kit.env import env_int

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
FAMILY_FILE_MAX_BYTES = env_int("FAMILY_FILE_MAX_BYTES", 25 * MiB, minimum=1)
FAMILY_MEDIA_MAX = env_int("FAMILY_MEDIA_MAX", 20_000, minimum=1)
FAMILY_UPLOAD_FILES_MAX = env_int("FAMILY_UPLOAD_FILES_MAX", 10, minimum=1)

# The Map page's raster tiles. OpenStreetMap's standard tiles by default (its tile
# usage policy: this exact URL, its credit always visible); a self-hoster may point
# them at their own tile server or a commercial one. The browser loads them, so the
# URL must be https (the app's CSP allows images from https: only) with a host, and
# hold {z}, {x} and {y}; {s} and {r} are allowed too and no other field: one
# Leaflet cannot fill (a provider's unreplaced {token}) stops the map from
# drawing, so anything else refuses the start. A key in it reaches every
# member's browser.
MAP_TILE_URL = (
    os.getenv("MAP_TILE_URL", "").strip() or "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
)
MAP_TILE_ATTRIBUTION = (
    os.getenv("MAP_TILE_ATTRIBUTION", "").strip() or "© OpenStreetMap contributors"
)
MAP_TILE_FIELDS = {"{s}": "a", "{z}": "1", "{x}": "1", "{y}": "1", "{r}": ""}


def _tile_url_problem(url: str) -> str | None:
    """Why Leaflet's map cannot use ``url`` as its tile template, or ``None``."""

    filled = url
    for field, sample in MAP_TILE_FIELDS.items():
        filled = filled.replace(field, sample)
    unknown = re.findall(r"\{[^{}]*\}?|\}", filled)
    if unknown:
        return f"it holds {unknown[0]!r}; only {{s}} {{z}} {{x}} {{y}} {{r}} are allowed"
    missing = [field for field in ("{z}", "{x}", "{y}") if field not in url]
    if missing:
        return f"{', '.join(missing)} missing"
    try:
        parts = urlsplit(filled)
        parts.port  # noqa: B018 - a malformed port raises here
    except ValueError as error:
        return f"it is not a URL ({error})"
    if parts.scheme != "https":
        return "it is not https:// (the app's Content Security Policy loads https: images only)"
    if parts.username is not None or parts.password is not None:
        return "it holds a user name or password (browsers refuse them in image URLs)"
    try:
        # A Cyrillic host (тайли.укр) is checked in its xn-- form, as browsers load it.
        host = (parts.hostname or "").encode("idna").decode("ascii")
    except UnicodeError:
        host = ""
    if not host or not re.fullmatch(r"[a-z0-9._-]+|[0-9a-f:.]+", host):
        return "it names no host"
    return None


if (_problem := _tile_url_problem(MAP_TILE_URL)) is not None:
    raise RuntimeError(
        f"MAP_TILE_URL is unusable: {_problem}. It must be an https:// URL template with a"
        " host and {z}, {x} and {y} ({s} and {r} work too, no other field), e.g."
        " https://tile.openstreetmap.org/{z}/{x}/{y}.png"
    )

# GEDCOM imports: the upload (a .ged, or a ZIP with its media) waits under
# FAMILY_FILES_DIR/.imports until its import ends. The GEDCOM text, the ZIP's
# entries and the file's lines and records are bounded on their own.
FAMILY_IMPORT_MAX_BYTES = env_int("FAMILY_IMPORT_MAX_BYTES", 1024 * MiB, minimum=1)
FAMILY_IMPORT_GEDCOM_MAX_BYTES = env_int("FAMILY_IMPORT_GEDCOM_MAX_BYTES", 64 * MiB, minimum=1)
FAMILY_IMPORT_MAX_ENTRIES = env_int("FAMILY_IMPORT_MAX_ENTRIES", 20_000, minimum=1)
FAMILY_IMPORT_MAX_LINES = env_int("FAMILY_IMPORT_MAX_LINES", 1_000_000, minimum=1)
FAMILY_IMPORT_MAX_RECORDS = env_int("FAMILY_IMPORT_MAX_RECORDS", 200_000, minimum=1)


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

# A public demo (docs/administration/public-demo.md): off unless FAMILY_DEMO=1. On,
# the server refuses uploads (photos, scans, GEDCOM files, pictures), the shared
# account's own settings (password, email, sign-ins), invites and members, API
# tokens, deleting a workspace and the instance's administration; nothing
# leaves the server (no Web Push, no ntfy: the bell only).
# Every page says the data is reset every FAMILY_DEMO_RESET_MINUTES (60),
# counted from midnight UTC, which is when the operator's scheduler runs
# ``scripts.demo_reset``.
_DEMO = os.getenv("FAMILY_DEMO", "")
if _DEMO not in ("", "0", "1"):
    raise RuntimeError(f"FAMILY_DEMO must be 1 (a public demo) or 0, not {_DEMO!r}")
FAMILY_DEMO = _DEMO == "1"
_RESET_MINUTES = os.getenv("FAMILY_DEMO_RESET_MINUTES", "").strip() or "60"
try:
    FAMILY_DEMO_RESET_MINUTES = int(_RESET_MINUTES)
except ValueError:
    FAMILY_DEMO_RESET_MINUTES = 0
if not 0 < FAMILY_DEMO_RESET_MINUTES <= 1440 or 1440 % FAMILY_DEMO_RESET_MINUTES:
    raise RuntimeError(
        f"FAMILY_DEMO_RESET_MINUTES must divide a day (60, 30, 120, …): {_RESET_MINUTES} does not"
    )
# The demo's portraits, fetched once by ``scripts.demo_photos`` (a persistent
# directory of the host's, a Compose mount); unset, the demo has none.
FAMILY_DEMO_PHOTOS_DIR = os.getenv("FAMILY_DEMO_PHOTOS_DIR", "").strip() or None
# The shared account the demo's sign-in page offers. Public on purpose.
FAMILY_DEMO_USERNAME = "demo"
FAMILY_DEMO_PASSWORD = "familyinator3000"
