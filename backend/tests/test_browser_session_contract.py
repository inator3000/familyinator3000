from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from inator_backend_kit import browser_session_config_from_env

from db.models import BrowserSession


def test_auth_openapi_is_strict_cookie_only() -> None:
    from app.main import app

    schema = app.openapi()
    assert schema["components"]["securitySchemes"]["BrowserRefreshCookie"] == {
        "type": "apiKey",
        "in": "cookie",
        "name": "familyinator_refresh_token",
    }
    assert set(schema["components"]["schemas"]["AuthAccessTokenOut"]["properties"]) == {
        "access_token"
    }
    assert "_RefreshIn" not in schema["components"]["schemas"]
    assert "requestBody" not in schema["paths"]["/api/auth/refresh"]["post"]
    assert "/api/auth/logout" in schema["paths"]
    assert "/api/auth/revoke-all" in schema["paths"]


def test_browser_session_cookie_family_is_app_scoped() -> None:
    config = browser_session_config_from_env(
        default_public_origin="https://app.example.test",
        cookie_name="familyinator_refresh_token",
        session_model=BrowserSession,
        environ={},
    )

    assert config.cookie_name == "familyinator_refresh_token"
    assert config.family_cookie_name == "familyinator_refresh_token_family"


BACKEND_ROOT = Path(__file__).resolve().parents[1]


def test_app_refuses_to_start_without_public_origin() -> None:
    # Blank rather than absent: load_dotenv() never overrides an existing key,
    # so a developer's .env cannot bring the variable back in the subprocess.
    env = {**os.environ, "BROWSER_SESSION_PUBLIC_ORIGIN": ""}

    result = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        cwd=BACKEND_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    # The refusal (the traceback's last line) names the variable to set.
    assert "BROWSER_SESSION_PUBLIC_ORIGIN" in result.stderr.strip().splitlines()[-1]


def _start(**variables: str) -> subprocess.CompletedProcess[str]:
    """Import the app with these variables (the kit reads them at import)."""

    env = {**os.environ, **variables}
    return subprocess.run(
        [
            sys.executable,
            "-c",
            "import app.main",
        ],
        cwd=BACKEND_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_two_addresses_in_the_public_origin_name_the_other_variable() -> None:
    # What Misaka typed: both LAN addresses in the one variable.
    result = _start(
        BROWSER_SESSION_PUBLIC_ORIGIN="http://192.168.31.101:9100,http://10.12.255.5:9100",
        BROWSER_SESSION_ALLOW_INSECURE="1",
    )

    assert result.returncode != 0
    assert "BROWSER_SESSION_ALLOWED_ORIGINS" in result.stderr.strip().splitlines()[-1]


def test_other_addresses_start_the_app() -> None:
    result = _start(
        BROWSER_SESSION_PUBLIC_ORIGIN="http://192.168.31.101:9100",
        BROWSER_SESSION_ALLOWED_ORIGINS="http://10.12.255.5:9100",
        BROWSER_SESSION_ALLOW_INSECURE="1",
    )

    assert result.returncode == 0, result.stderr


async def _sign_in_from(origin: str) -> tuple[int, dict]:
    from tests.app_http import app_request

    status, body, _cookies = await app_request(
        "POST",
        "/api/auth/login",
        payload={"username": "nobody", "password": "not-a-password"},
        headers={"origin": origin},
    )
    return status, body


@pytest.mark.asyncio
async def test_a_sign_in_from_another_address_is_told_the_app_s_address() -> None:
    # The sign-in page turns this into "This page is open at …, but the
    # app's address is …" with a button to it (ui-kit 3.4.0).
    from tests.app_http import PUBLIC_ORIGIN

    status, body = await _sign_in_from("http://example.invalid")

    assert status == 403
    assert body["detail"]["code"] == "origin_not_allowed"
    assert body["detail"]["params"] == {
        "origin": "http://example.invalid",
        "expected_origin": PUBLIC_ORIGIN,
        "source": "configured",
    }
