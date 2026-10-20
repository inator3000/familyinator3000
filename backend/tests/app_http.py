"""Requests through Familyinator's real ASGI app, as a browser on the public origin sends them."""

from __future__ import annotations

import json
import os
from http.cookies import SimpleCookie
from urllib.parse import urlsplit

import anyio

from app.main import app

# The kit binds its Origin check to this variable at import; talk to the app
# through the same origin rather than a literal the environment may disagree
# with.
PUBLIC_ORIGIN = os.environ["BROWSER_SESSION_PUBLIC_ORIGIN"]
_PUBLIC_URL = urlsplit(PUBLIC_ORIGIN)


async def app_request(
    method: str,
    path: str,
    *,
    payload: dict | None = None,
    headers: dict[str, str] | None = None,
    client_host: str = "test",
) -> tuple[int, dict, dict[str, str]]:
    """``client_host`` is the peer the rate limiters count (the kit allows 30
    sign-ins a minute per client)."""
    body = json.dumps(payload).encode() if payload is not None else None
    status, response_headers, response_body = await app_request_raw(
        method,
        path,
        body=body,
        content_type="application/json" if payload is not None else None,
        headers=headers,
        client_host=client_host,
    )
    cookies: dict[str, str] = {}
    for name, value in response_headers:
        if name.lower() == "set-cookie":
            cookie = SimpleCookie()
            cookie.load(value)
            cookies.update({key: morsel.value for key, morsel in cookie.items()})
    payload_out = json.loads(response_body) if response_body else {}
    return status, payload_out, cookies


async def app_request_raw(
    method: str,
    path: str,
    *,
    body: bytes | None = None,
    content_type: str | None = None,
    headers: dict[str, str] | None = None,
    client_host: str = "test",
) -> tuple[int, list[tuple[str, str]], bytes]:
    """One request with a raw body; the status, the response headers and bytes."""
    body = body or b""
    request_headers = {"host": _PUBLIC_URL.netloc, "origin": PUBLIC_ORIGIN, **(headers or {})}
    if content_type is not None:
        request_headers["content-type"] = content_type
        request_headers["content-length"] = str(len(body))

    path, _, query = path.partition("?")
    messages: list[dict] = []
    request_sent = False
    # The client stays until the whole response arrived (a streamed one too).
    finished = anyio.Event()

    async def receive() -> dict:
        nonlocal request_sent
        if request_sent:
            await finished.wait()
            return {"type": "http.disconnect"}
        request_sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message: dict) -> None:
        messages.append(message)
        if message["type"] == "http.response.body" and not message.get("more_body"):
            finished.set()

    await app(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": method,
            "scheme": _PUBLIC_URL.scheme,
            "path": path,
            "raw_path": path.encode(),
            "query_string": query.encode("latin-1"),
            "headers": [
                (name.lower().encode("latin-1"), value.encode("latin-1"))
                for name, value in request_headers.items()
            ],
            "client": (client_host, 1234),
            "server": (
                _PUBLIC_URL.hostname,
                _PUBLIC_URL.port or (443 if _PUBLIC_URL.scheme == "https" else 80),
            ),
            "root_path": "",
        },
        receive,
        send,
    )

    start = next(message for message in messages if message["type"] == "http.response.start")
    response_body = b"".join(
        message.get("body", b"") for message in messages if message["type"] == "http.response.body"
    )
    response_headers = [
        (name.decode("latin-1"), value.decode("latin-1")) for name, value in start["headers"]
    ]
    return start["status"], response_headers, response_body
