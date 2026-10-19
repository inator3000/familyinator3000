from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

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
