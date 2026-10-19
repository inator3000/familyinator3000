"""The suite drops every table on the server it is pointed at.

Each environment variable that points it at PostgreSQL must refuse a database
whose name does not mark it as disposable, before any test runs: a developer
who sets one of them to ``…/postgres`` or the app's own database must get an
error, not an emptied schema.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
NOT_SCRATCH = "postgresql+asyncpg://family:x@127.0.0.1:9/postgres"


@pytest.mark.parametrize(
    ("module", "variable"),
    [
        ("tests.conftest", "DATABASE_URL"),
    ],
)
def test_a_server_database_without_a_test_word_is_refused(module: str, variable: str) -> None:
    env = {**os.environ, "DATABASE_URL": "sqlite+aiosqlite:///:memory:", variable: NOT_SCRATCH}

    result = subprocess.run(
        [sys.executable, "-c", f"import {module}"],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert result.returncode != 0
    assert "Refusing to run the tests on 'postgres'" in result.stderr
