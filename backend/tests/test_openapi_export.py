from __future__ import annotations

import json
import os
from pathlib import Path

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+asyncpg://test:test@localhost/test",
)
os.environ.setdefault("JWT_SECRET", "test-secret-for-openapi-export-tests")

from app.main import app
from scripts.export_openapi import canonical_openapi, export_openapi


def test_openapi_export_is_canonical_and_repeatable(tmp_path: Path) -> None:
    first_path = tmp_path / "first.json"
    second_path = tmp_path / "second.json"

    export_openapi(first_path)
    export_openapi(second_path)

    first = first_path.read_text(encoding="utf-8")
    assert first == second_path.read_text(encoding="utf-8")
    assert first == canonical_openapi()
    assert first.endswith("\n")
    exported = json.loads(first)
    served = app.openapi()
    # The export always carries the local marker; the served document carries
    # APP_VERSION, which a release job sets while it runs these tests.
    assert exported["info"].pop("version") == "0.0.0+local"
    served = {**served, "info": {k: v for k, v in served["info"].items() if k != "version"}}
    assert exported == served


def test_checked_in_openapi_matches_runtime_contract() -> None:
    checked_in = Path(__file__).resolve().parents[2] / "docs/openapi.json"

    assert checked_in.read_text(encoding="utf-8") == canonical_openapi()
