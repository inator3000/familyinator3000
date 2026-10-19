"""Swagger UI and ReDoc are served unless the operator turns them off."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]

# The app reads ENABLE_API_DOCS when it is built, at import, so each setting
# needs a fresh interpreter.
_PAGES_PROBE = """
import asyncio
import sys

import dotenv

# "Unset" means unset everywhere: a developer's .env must not bring a
# setting back.
dotenv.load_dotenv = lambda *args, **kwargs: False

from app.main import app


async def get(path):
    messages = []
    requested = False

    async def receive():
        # Like a client that stays connected: the request once, then nothing
        # until the response is done. Starlette's FileResponse (the SPA shell)
        # watches receive() for a disconnect while it sends.
        nonlocal requested
        if not requested:
            requested = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await asyncio.Event().wait()

    async def send(message):
        messages.append(message)

    await app(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "https",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "headers": [(b"host", b"app.example.test")],
            "client": ("test", 1234),
            "server": ("app.example.test", 443),
            "root_path": "",
        },
        receive,
        send,
    )
    start = next(m for m in messages if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    policy = dict(start["headers"]).get(b"content-security-policy", b"")
    print(path, start["status"], b"swagger-ui" in body or b"redoc" in body, b"cdn.jsdelivr.net" in policy)


for path in sys.argv[1:]:
    asyncio.run(get(path))
"""


def _pages(tmp_path: Path, docs_setting: str | None) -> dict[str, tuple[int, bool, bool]]:
    # A built frontend, as in the image: with the docs off, /docs is just
    # another unknown path, which the SPA fallback answers with its shell.
    (tmp_path / "index.html").write_text("<!doctype html><title>family</title>")
    environment = {**os.environ, "STATIC_DIR": str(tmp_path)}
    environment.pop("ENABLE_API_DOCS", None)
    if docs_setting is not None:
        environment["ENABLE_API_DOCS"] = docs_setting
    result = subprocess.run(
        [sys.executable, "-c", _PAGES_PROBE, "/docs", "/redoc", "/openapi.json", "/"],
        cwd=BACKEND_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    pages = {}
    for line in result.stdout.splitlines():
        path, status, is_docs_page, allows_cdn = line.split()
        pages[path] = (int(status), is_docs_page == "True", allows_cdn == "True")
    return pages


@pytest.mark.parametrize("docs_setting", ["0", "false"])
def test_api_docs_pages_are_not_served_when_turned_off(tmp_path, docs_setting) -> None:
    # An operator who closes the pages gets the web app's shell on those
    # paths; the schema itself stays public for the deploy smoke.
    pages = _pages(tmp_path, docs_setting)

    assert pages["/docs"] == (200, False, False)
    assert pages["/redoc"] == (200, False, False)
    assert pages["/openapi.json"][0] == 200


@pytest.mark.parametrize("docs_setting", [None, "1"])
def test_api_docs_pages_are_served_by_default(tmp_path, docs_setting) -> None:
    # The fleet's documented default (Misaka, 2026-10-12): every app serves
    # its API docs unless the operator says otherwise.
    pages = _pages(tmp_path, docs_setting)

    # The pages load Swagger UI and ReDoc from a CDN: only they may.
    assert pages["/docs"] == (200, True, True)
    assert pages["/redoc"] == (200, True, True)
    assert pages["/"][2] is False
    assert pages["/openapi.json"][2] is False
