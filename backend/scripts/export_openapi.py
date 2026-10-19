from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

from inator_backend_kit.openapi_export import (
    export_openapi as _export_openapi,
)
from inator_backend_kit.openapi_export import (
    openapi_export_main,
    serialize_openapi,
)

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+asyncpg://openapi:openapi@127.0.0.1:1/openapi",
)
os.environ.setdefault("JWT_SECRET", "openapi-export-placeholder-not-for-runtime-use")
os.environ.setdefault("BROWSER_SESSION_PUBLIC_ORIGIN", "https://app.example.test")

from app.main import app

PRODUCT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = PRODUCT_ROOT / "docs" / "openapi.json"


def canonical_openapi() -> str:
    return serialize_openapi(app.openapi())


def export_openapi(output: Path) -> None:
    _export_openapi(app.openapi, output)


def main(argv: Sequence[str] | None = None) -> int:
    return openapi_export_main(app.openapi, default_output=DEFAULT_OUTPUT, argv=argv)


if __name__ == "__main__":
    raise SystemExit(main())
