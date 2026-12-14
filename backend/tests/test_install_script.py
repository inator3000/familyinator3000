"""install.sh, the self-hoster's setup script, is inator-backend-kit's
template with install.toml's values (the kit tests the script itself). Here:
the committed copy is up to date, and run from this repository without
questions or a start it writes an install of this app: its own Compose
files, and a database URL the bundled PostgreSQL accepts.

The suite inside the backend image has no repository root, so there the
module is skipped.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from inator_backend_kit.installer import check

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "install.sh"

pytestmark = pytest.mark.skipif(
    not (REPO_ROOT / "install.toml").is_file(),
    reason="no repository root (the backend image)",
)


def test_install_sh_is_the_kit_template_with_this_app_s_values() -> None:
    assert check(REPO_ROOT / "install.toml") == []


def _env(target: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in (target / ".env").read_text().splitlines():
        if line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key] = value.strip("'\"")
    return values


def test_a_bundled_install_from_this_repository(tmp_path: Path) -> None:
    target = tmp_path / "familyinator"
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("FAMILY_", "COMPOSE_"))
    }
    result = subprocess.run(
        ["sh", str(SCRIPT), "--yes", "--no-start", "--dir", str(target)]
        + ["--url", "https://family.example.com"],
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
        start_new_session=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    assert stat.S_IMODE((target / ".env").stat().st_mode) == 0o600
    written = _env(target)
    assert written["APP_IMAGE"] == "ghcr.io/inator3000/familyinator3000:1.0.0"
    assert written["APP_PORT"] == "9100"
    assert written["FAMILY_FILES_HOST_DIR"] == "./family-files"
    for name in written["COMPOSE_FILE"].split(":"):
        assert (target / name).read_bytes() == (REPO_ROOT / name).read_bytes()
    url = urlsplit(written["DATABASE_URL"])
    assert (url.hostname, url.password) == ("db", written["POSTGRES_PASSWORD"])
    # Nothing .env.example leaves blank for the operator stays blank.
    assert [key for key, value in written.items() if not value] == []

    # Compose accepts the two files with this .env, where it is installed.
    if shutil.which("docker") is None:
        return
    probe = subprocess.run(["docker", "compose", "version"], capture_output=True, check=False)
    if probe.returncode != 0:
        return
    config = subprocess.run(
        ["docker", "compose", "config", "--services"],
        cwd=target,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert config.returncode == 0, config.stderr
    assert set(config.stdout.split()) == {"app", "db"}
