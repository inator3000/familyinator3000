"""The access log names the request, never a searched name or a code in its address."""

from __future__ import annotations

import logging

import pytest

import app.main  # noqa: F401  # installs the policy, as uvicorn's import does


@pytest.mark.parametrize(
    ("target", "logged"),
    [
        ("/api/search?q=Kovalenko", "/api/search"),
        ("/api/auth/oidc/sso/callback?code=SECRET&state=SECRET", "/api/auth/oidc/sso/callback"),
        ("/api/workspace-invites/SECRET/accept", "/api/workspace-invites/{code}/accept"),
        ("/join/SECRET", "/join/{code}"),
        ("/reset-password?code=SECRET", "/reset-password"),
        ("/register?invite=SECRET", "/register"),
    ],
)
def test_a_request_line_keeps_the_page_and_drops_the_secret(
    caplog: pytest.LogCaptureFixture, target: str, logged: str
) -> None:
    logger = logging.getLogger("uvicorn.access")
    with caplog.at_level(logging.INFO, logger=logger.name):
        # As uvicorn logs a request.
        logger.info('%s - "%s %s HTTP/%s" %d', "10.0.0.5:4242", "GET", target, "1.1", 200)

    assert caplog.records[-1].getMessage() == f'10.0.0.5:4242 - "GET {logged} HTTP/1.1" 200'
