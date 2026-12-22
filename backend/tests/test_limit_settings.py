"""A limit in ``.env`` that is no usable number stops the start and names its variable."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).parents[1]
LIMITS = (
    "FAMILY_FILE_MAX_BYTES",
    "FAMILY_MEDIA_MAX",
    "FAMILY_UPLOAD_FILES_MAX",
    "FAMILY_IMPORT_MAX_BYTES",
    "FAMILY_IMPORT_GEDCOM_MAX_BYTES",
    "FAMILY_IMPORT_MAX_ENTRIES",
    "FAMILY_IMPORT_MAX_LINES",
    "FAMILY_IMPORT_MAX_RECORDS",
)


def _start(name: str, value: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", f"from app import config; print(config.{name})"],
        cwd=BACKEND,
        env={**os.environ, name: value},
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize("name", LIMITS)
def test_a_limit_that_is_no_number_is_named(name):
    started = _start(name, "25MB")
    assert started.returncode != 0
    assert started.stderr.splitlines()[-1] == f"RuntimeError: {name} must be an integer, got '25MB'"


@pytest.mark.parametrize("value", ["", "0", "-1"])
def test_a_limit_must_allow_something(value):
    started = _start("FAMILY_FILE_MAX_BYTES", value)
    assert started.returncode != 0
    assert "RuntimeError: FAMILY_FILE_MAX_BYTES must be" in started.stderr.splitlines()[-1]


def test_a_limit_is_read_as_set():
    assert _start("FAMILY_IMPORT_MAX_LINES", " 5000 ").stdout.strip() == "5000"
