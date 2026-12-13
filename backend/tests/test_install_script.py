"""install.sh, the self-hoster's setup script, run without questions and
without starting anything (``--yes --no-start``): what it writes is what
Compose and the app will read.

It needs only ``sh``; the ``docker compose config`` checks run where Docker
is installed. The suite inside the backend image has no repository root, so
there the module is skipped.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "install.sh"

pytestmark = pytest.mark.skipif(
    not (REPO_ROOT / "docker-compose.yml").is_file(),
    reason="no repository root (the backend image)",
)

# What docs/install/docker-compose.md says an install must set.
REQUIRED = (
    "APP_IMAGE",
    "DATABASE_URL",
    "JWT_SECRET",
    "BOOTSTRAP_CODE",
    "BROWSER_SESSION_PUBLIC_ORIGIN",
)
SECRETS = ("JWT_SECRET", "BOOTSTRAP_CODE", "POSTGRES_PASSWORD")


def _clean_env(**extra: str) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("FAMILY_") and not key.startswith("COMPOSE_")
    }
    env.update(extra)
    return env


def _run(
    target: Path, *args: str, env: dict[str, str] | None = None, check: bool = True
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["sh", str(SCRIPT), "--yes", "--no-start", "--dir", str(target), *args],
        env=env or _clean_env(),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
        # No controlling terminal, as in CI: nothing may be asked.
        start_new_session=True,
        check=False,
    )
    if check:
        assert result.returncode == 0, result.stderr
    return result


def _env(target: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in (target / ".env").read_text().splitlines():
        if line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        values[key] = value
    return values


def _compose_config(target: Path) -> dict | None:
    if shutil.which("docker") is None:
        return None
    probe = subprocess.run(["docker", "compose", "version"], capture_output=True, check=False)
    if probe.returncode != 0:
        return None
    result = subprocess.run(
        ["docker", "compose", "config", "--format", "json"],
        cwd=target,
        env=_clean_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _value(config_value: str) -> str:
    """A value as the container gets it: `compose config` prints each $ as $$."""
    return config_value.replace("$$", "$")


def test_bundled_database_install(tmp_path: Path) -> None:
    target = tmp_path / "family"
    result = _run(target, "--url", "https://family.example.com/")

    env_file = target / ".env"
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600
    env = _env(target)
    for key in REQUIRED:
        assert env.get(key), key
    # Nothing .env.example leaves blank for the operator stays blank.
    assert [key for key, value in env.items() if not value] == []
    assert env["BROWSER_SESSION_PUBLIC_ORIGIN"] == "https://family.example.com"
    assert env["APP_BIND_ADDRESS"] == "127.0.0.1"
    assert "BROWSER_SESSION_ALLOW_INSECURE" not in env
    assert len(bytes.fromhex(env["JWT_SECRET"])) >= 32
    assert len(env["BOOTSTRAP_CODE"]) >= 16
    assert env["APP_IMAGE"].startswith("ghcr.io/inator3000/familyinator3000:")

    # The app reaches the PostgreSQL Compose starts beside it, with its password.
    compose_files = env["COMPOSE_FILE"].split(":")
    assert all((target / name).is_file() for name in compose_files)
    db_file = next(name for name in compose_files if name != "docker-compose.yml")
    db_compose = (target / db_file).read_text()
    url = urlsplit(env["DATABASE_URL"])
    assert url.scheme == "postgresql+asyncpg"
    assert url.hostname == "db"
    assert url.password == env["POSTGRES_PASSWORD"]
    assert re.search(rf"POSTGRES_USER: {re.escape(url.username)}\n", db_compose)
    assert re.search(rf"POSTGRES_DB: {re.escape(url.path[1:])}\n", db_compose)

    # The compose file is the repository's own.
    assert (target / "docker-compose.yml").read_bytes() == (
        REPO_ROOT / "docker-compose.yml"
    ).read_bytes()

    output = result.stdout + result.stderr
    for key in SECRETS:
        assert env[key] not in output, key

    config = _compose_config(target)
    if config is not None:
        assert "db" in config["services"]
        app = config["services"]["app"]
        assert "db" in app["depends_on"]
        assert _value(app["environment"]["DATABASE_URL"]) == env["DATABASE_URL"]
        db_environment = config["services"]["db"]["environment"]
        assert _value(db_environment["POSTGRES_PASSWORD"]) == env["POSTGRES_PASSWORD"]
        assert app["ports"][0]["host_ip"] == "127.0.0.1"
        assert app["ports"][0]["published"] == "9100"


def test_external_database_install(tmp_path: Path) -> None:
    target = tmp_path / "family"
    _run(
        target,
        "--url",
        "https://family.example.com",
        "--database",
        "external",
        env=_clean_env(FAMILY_DATABASE_URL="postgresql://fam:pa$$word@pg.lan:5432/fam"),
    )

    env = _env(target)
    assert env["DATABASE_URL"] == "postgresql+asyncpg://fam:pa$$word@pg.lan:5432/fam"
    assert "COMPOSE_FILE" not in env
    assert "POSTGRES_PASSWORD" not in env
    assert not (target / "docker-compose.postgres.yml").exists()

    config = _compose_config(target)
    if config is not None:
        assert set(config["services"]) == {"app"}
        app_environment = config["services"]["app"]["environment"]
        assert _value(app_environment["DATABASE_URL"]) == env["DATABASE_URL"]


def test_every_install_has_its_own_secrets(tmp_path: Path) -> None:
    _run(tmp_path / "one", "--url", "https://family.example.com")
    _run(tmp_path / "two", "--url", "https://family.example.com")

    one, two = _env(tmp_path / "one"), _env(tmp_path / "two")
    for key in SECRETS:
        assert one[key] != two[key], key


def test_a_rerun_keeps_the_secrets_and_changes_only_what_it_is_given(
    tmp_path: Path,
) -> None:
    target = tmp_path / "family"
    _run(target, "--url", "https://family.example.com")
    before = _env(target)

    _run(target, "--port", "9200")

    after = _env(target)
    assert after["APP_PORT"] == "9200"
    assert {key: value for key, value in after.items() if key != "APP_PORT"} == {
        key: value for key, value in before.items() if key != "APP_PORT"
    }
    assert stat.S_IMODE((target / ".env").stat().st_mode) == 0o600


def test_a_rerun_refuses_to_change_the_bundled_database(tmp_path: Path) -> None:
    target = tmp_path / "family"
    _run(target, "--url", "https://family.example.com")
    before = (target / ".env").read_text()

    switched = _run(target, "--database", "external", check=False)
    new_password = _run(
        target,
        check=False,
        env=_clean_env(FAMILY_DATABASE_URL="postgresql://familyinator:x@db/familyinator"),
    )

    assert switched.returncode != 0
    assert new_password.returncode != 0
    assert (target / ".env").read_text() == before


def test_a_lan_address_without_https(tmp_path: Path) -> None:
    target = tmp_path / "family"
    _run(target, "--url", "http://192.168.1.20:9300")

    env = _env(target)
    assert env["BROWSER_SESSION_PUBLIC_ORIGIN"] == "http://192.168.1.20:9300"
    assert env["BROWSER_SESSION_ALLOW_INSECURE"] == "1"
    assert env["APP_BIND_ADDRESS"] == "0.0.0.0"
    assert env["APP_PORT"] == "9300"

    # The published port follows the address it served.
    _run(target, "--url", "http://192.168.1.20:9400")

    assert _env(target)["APP_PORT"] == "9400"

    _run(target, "--url", "https://family.example.com")

    env = _env(target)
    assert "BROWSER_SESSION_ALLOW_INSECURE" not in env
    assert env["APP_PORT"] == "9400"


def test_other_addresses_are_written_for_the_app_and_can_be_cleared(tmp_path: Path) -> None:
    target = tmp_path / "family"
    _run(
        target,
        "--url",
        "http://192.168.31.101:9100",
        "--other-urls",
        " http://10.12.255.5:9100/ ,, http://family.local:9100, http://[::1]:9100",
    )

    env = _env(target)
    assert env["BROWSER_SESSION_PUBLIC_ORIGIN"] == "http://192.168.31.101:9100"
    assert env["BROWSER_SESSION_ALLOWED_ORIGINS"] == (
        "http://10.12.255.5:9100,http://family.local:9100,http://[::1]:9100"
    )
    assert env["BROWSER_SESSION_ALLOW_INSECURE"] == "1"
    config = _compose_config(target)
    if config is not None:
        app_environment = config["services"]["app"]["environment"]
        assert app_environment["BROWSER_SESSION_ALLOWED_ORIGINS"] == (
            "http://10.12.255.5:9100,http://family.local:9100,http://[::1]:9100"
        )

    # A re-run keeps them unless told otherwise; - clears them.
    _run(target, "--port", "9200")
    assert _env(target)["BROWSER_SESSION_ALLOWED_ORIGINS"] == (
        "http://10.12.255.5:9100,http://family.local:9100,http://[::1]:9100"
    )
    _run(target, "--other-urls", "-")
    assert "BROWSER_SESSION_ALLOWED_ORIGINS" not in _env(target)


def test_without_other_addresses_nothing_is_written(tmp_path: Path) -> None:
    target = tmp_path / "family"
    _run(target, "--url", "https://family.example.com")

    assert "BROWSER_SESSION_ALLOWED_ORIGINS" not in _env(target)


@pytest.mark.parametrize(
    ("url", "others"),
    [
        # An https address's cookies are never sent to a plain-HTTP one.
        ("https://family.example.com", "http://192.168.1.20:9100"),
        ("http://192.168.1.20:9100", "http://10.0.0.5:9100/family"),
        ("http://192.168.1.20:9100", "family.local"),
        # The app refuses a public plain-HTTP origin at start, and takes
        # 127.1 or 10.0.0.256 for a public name.
        ("http://192.168.1.20:9100", "http://family.example.com:9100"),
        ("http://192.168.1.20:9100", "http://1.1.1.1:9100"),
        ("http://192.168.1.20:9100", "http://2130706433:9100"),
        ("http://192.168.1.20:9100", "http://127.1:9100"),
        ("http://192.168.1.20:9100", "http://10.0.0.256:9100"),
        ("http://192.168.1.20:9100", "http://10.0.0.1.5:9100"),
        ("http://192.168.1.20:9100", "http://10.0.0.05:9100"),
        # IPv6: only loopback is offered.
        ("http://192.168.1.20:9100", "http://[fd00::1]:9100"),
        ("http://192.168.1.20:9100", "http://[fd00:::1]:9100"),
    ],
)
def test_other_addresses_that_cannot_work_are_refused(
    tmp_path: Path, url: str, others: str
) -> None:
    target = tmp_path / "family"
    result = _run(target, "--url", url, "--other-urls", others, check=False)

    assert result.returncode != 0
    assert "address" in result.stderr
    assert not (target / ".env").exists()


def test_switching_to_https_refuses_kept_http_other_addresses(tmp_path: Path) -> None:
    target = tmp_path / "family"
    _run(target, "--url", "http://192.168.1.20:9100", "--other-urls", "http://10.0.0.5:9100")
    before = (target / ".env").read_text()

    result = _run(target, "--url", "https://family.example.com", check=False)

    assert result.returncode != 0
    assert "--other-urls -" in result.stderr
    assert (target / ".env").read_text() == before


def _stub(directory: Path, name: str, output: str | None) -> None:
    script = directory / name
    script.write_text("#!/bin/sh\n" + (f"printf '%s\\n' '{output}'\n" if output else "exit 1\n"))
    script.chmod(0o755)


@pytest.mark.parametrize(
    ("route", "addresses", "default"),
    [
        # A server on a public address, with Docker's bridges beside it: the
        # app refuses a public plain-HTTP origin, so there is no default.
        ("1.1.1.1 via 203.0.113.1 dev eth0 src 203.0.113.5", "203.0.113.5 172.17.0.1", None),
        # A VPS with a provider network beside its public address: the route
        # out is public, so still no default.
        (
            "1.1.1.1 via 203.0.113.1 dev eth0 src 203.0.113.5",
            "203.0.113.5 10.0.0.7 172.17.0.1",
            None,
        ),
        (
            "1.1.1.1 via 192.168.1.1 dev eth0 src 192.168.1.20",
            "192.168.1.20 172.17.0.1",
            "192.168.1.20",
        ),
        # Without ip: hostname -I, Docker's 172.16.0.0/12 pools left out.
        (None, "172.17.0.1 10.0.0.7", "10.0.0.7"),
    ],
)
def test_the_default_address_is_a_private_one(
    tmp_path: Path, route: str | None, addresses: str, default: str | None
) -> None:
    stubs = tmp_path / "bin"
    stubs.mkdir()
    _stub(stubs, "ip", route)
    _stub(stubs, "hostname", addresses)
    env = _clean_env(PATH=f"{stubs}{os.pathsep}{os.environ['PATH']}")
    target = tmp_path / "family"

    result = _run(target, env=env, check=False)

    if default is None:
        assert result.returncode != 0
        assert "--url" in result.stderr
        assert not (target / ".env").exists()
    else:
        assert result.returncode == 0, result.stderr
        written = _env(target)
        assert written["BROWSER_SESSION_PUBLIC_ORIGIN"] == f"http://{default}:9100"
        assert written["APP_BIND_ADDRESS"] == "0.0.0.0"


def test_without_a_terminal_it_asks_nothing_and_stops(tmp_path: Path) -> None:
    result = subprocess.run(
        ["sh", str(SCRIPT), "--no-start", "--dir", str(tmp_path / "family")],
        env=_clean_env(),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
        start_new_session=True,
        check=False,
    )

    assert result.returncode != 0
    assert "--yes" in result.stderr
    assert not (tmp_path / "family" / ".env").exists()


# A docker that answers what install.sh asks while it starts the app. It
# records every command line; the account command's stdin goes to a file, and
# its answer (exit status, then the line it prints) comes from ACCOUNT_REPLY.
FAKE_DOCKER = r"""#!/bin/sh
printf '%s\n' "$*" >> "$DOCKER_LOG"
case "$*" in
"compose version --short") echo 2.40.3 ;;
"compose version" | info | "compose config --quiet" | "compose up -d") ;;
"compose ps -q app") echo f00d ;;
inspect*) echo healthy ;;
"compose exec"*" list")
	[ -z "$ACCOUNTS" ] || printf '%s\n' "$ACCOUNTS"
	;;
"compose exec"*)
	cat > "$ACCOUNT_STDIN"
	status=${ACCOUNT_REPLY%%:*}
	echo "${ACCOUNT_REPLY#*:}"
	exit "$status"
	;;
*) ;;
esac
"""
ADMIN_PASSWORD = "unicorn tram 1999"


def _start_with_fake_docker(
    tmp_path: Path, reply: str, accounts: str = ""
) -> tuple[subprocess.CompletedProcess[str], Path, str]:
    stubs = tmp_path / "bin"
    stubs.mkdir()
    (stubs / "docker").write_text(FAKE_DOCKER)
    (stubs / "docker").chmod(0o755)
    log, stdin = tmp_path / "docker.log", tmp_path / "account.stdin"
    env = _clean_env(
        PATH=f"{stubs}{os.pathsep}{os.environ['PATH']}",
        DOCKER_LOG=str(log),
        ACCOUNT_STDIN=str(stdin),
        ACCOUNT_REPLY=reply,
        ACCOUNTS=accounts,
        FAMILY_ADMIN_PASSWORD=ADMIN_PASSWORD,
    )
    target = tmp_path / "family"
    result = subprocess.run(
        [
            "sh",
            str(SCRIPT),
            "--yes",
            "--dir",
            str(target),
            "--admin",
            "anna",
            "--url",
            "https://family.example.org",
        ],
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
        start_new_session=True,
        check=False,
    )
    return result, target, log.read_text()


def test_the_first_account_s_password_goes_to_the_container_on_stdin_only(
    tmp_path: Path,
) -> None:
    result, target, command_lines = _start_with_fake_docker(
        tmp_path, "0:Created the account 'anna', an admin."
    )

    assert result.returncode == 0, result.stderr
    assert ADMIN_PASSWORD not in command_lines
    assert (tmp_path / "account.stdin").read_text() == f"{ADMIN_PASSWORD}\n"
    assert "Created the account 'anna', an admin." in result.stdout
    assert ADMIN_PASSWORD not in result.stdout + result.stderr
    # Once the account exists the setup code opens nothing: it leaves .env.
    assert "BOOTSTRAP_CODE" not in _env(target)


def test_a_refused_first_account_stops_and_keeps_the_setup_code(tmp_path: Path) -> None:
    result, target, _command_lines = _start_with_fake_docker(
        tmp_path,
        "5:accounts: The password must be at least 6 characters and at most 72 UTF-8 bytes",
    )

    assert result.returncode != 0
    assert "The password must be at least 6 characters" in result.stderr
    assert _env(target)["BOOTSTRAP_CODE"]


def test_an_install_with_accounts_gets_no_new_admin_and_loses_the_setup_code(
    tmp_path: Path,
) -> None:
    # The code is still in .env, but someone registered on the web page.
    result, target, command_lines = _start_with_fake_docker(
        tmp_path,
        "0:Created the account 'anna', an admin.",
        accounts="misaka\tadmin\t2026-12-08 22:00",
    )

    assert result.returncode == 0, result.stderr
    assert " create " not in command_lines
    assert not (tmp_path / "account.stdin").exists()
    assert "already has accounts" in result.stdout
    assert "BOOTSTRAP_CODE" not in _env(target)
