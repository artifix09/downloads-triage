"""The engine API's front door (M7, D50).

Every request passes through `Door` before any endpoint sees it, in this
order, and the first failure answers the request and ends it:

1. a token in the query string: 400, so a token never lands in a URL, a log or
   a history, even beside a good header;
2. a Host header that is not 127.0.0.1:<port>: 403 (DNS rebinding);
3. an Origin that is not one the app was given: 403; no CORS headers are ever
   sent, so a browser page on another origin cannot read an answer;
4. no `Authorization: Bearer <token>`, or the wrong one: 401, compared in
   constant time;
5. a body over BODY_LIMIT: 413, by Content-Length and again while reading.

A refusal is logged with its reason and the request line, never with the
presented token or the query string. The log is the engine's stderr; the API
writes no file (CLAUDE.md: writes live only in the executor).
"""

from __future__ import annotations

import hmac
import json
import logging
import secrets
import socket
from urllib.parse import parse_qsl

LOOPBACK = "127.0.0.1"
BODY_LIMIT = 256 * 1024
TOKEN_BYTES = 32

# Any query parameter by these names is a token in the wrong place.
QUERY_TOKEN_NAMES = frozenset({"token", "access_token", "auth", "authorization", "key"})

log = logging.getLogger("triage.api")


class NotLoopback(ValueError):
    """A bind to anything but 127.0.0.1 (D50 (1))."""


def make_token():
    """32 random bytes, made per launch and kept in memory only (D50 (2))."""
    return secrets.token_urlsafe(TOKEN_BYTES)


def bind_loopback(host=LOOPBACK, port=0):
    """A listening socket on 127.0.0.1, on a port the OS picks.

    The check is on the string before any socket exists, so a wrong address
    can never be bound even for a moment. "localhost" is refused too: it is a
    name, and a name can resolve to something else.
    """
    if host != LOOPBACK:
        raise NotLoopback(f"the engine API binds {LOOPBACK} only, not {host!r}")
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind((LOOPBACK, port))
        sock.listen(16)
    except OSError:
        sock.close()
        raise
    return sock


def _refusal(status, reason):
    body = json.dumps({"error": reason}).encode("utf-8")
    return status, body


class BodyTooLarge(Exception):
    pass


class Door:
    """ASGI middleware: the five checks above, before anything else runs."""

    def __init__(self, app, *, token, port, origins=()):
        if not token or len(token) < 32:
            raise ValueError("the API token is missing or too short")
        self.app = app
        self._expected = f"Bearer {token}".encode("utf-8")
        self._host = f"{LOOPBACK}:{port}".encode("ascii")
        self._origins = frozenset(o.encode("ascii") for o in origins)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":
            # No websockets: nothing in M7 needs one, so nothing may open one.
            await send({"type": "websocket.close", "code": 1008})
            return

        refusal = self._check(scope)
        if refusal is not None:
            status, reason = refusal
            self._log(scope, status, reason)
            await self._answer(send, *_refusal(status, reason))
            return

        try:
            await self.app(scope, self._capped(receive), send)
        except BodyTooLarge:
            self._log(scope, 413, "the body is over the limit")
            await self._answer(send, *_refusal(413, "the body is over the limit"))

    def _check(self, scope):
        query = scope.get("query_string", b"").decode("latin-1")
        if any(name.lower() in QUERY_TOKEN_NAMES for name, _ in parse_qsl(query, True)):
            return 400, "a token in the query string is refused"

        headers = {}
        for name, value in scope.get("headers", []):
            headers.setdefault(name.lower(), []).append(value)

        if headers.get(b"host") != [self._host]:
            return 403, "the Host header is not the engine's loopback address"

        origin = headers.get(b"origin")
        if origin is not None and (len(origin) != 1 or origin[0] not in self._origins):
            return 403, "the Origin is not allowed"

        presented = headers.get(b"authorization", [])
        if len(presented) != 1 or not hmac.compare_digest(presented[0], self._expected):
            return 401, "a missing or wrong token"

        length = headers.get(b"content-length")
        if length is not None:
            try:
                if len(length) != 1 or int(length[0]) > BODY_LIMIT:
                    return 413, "the body is over the limit"
            except ValueError:
                return 400, "a malformed Content-Length"
        return None

    def _capped(self, receive):
        seen = 0

        async def capped():
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > BODY_LIMIT:
                    raise BodyTooLarge()
            return message

        return capped

    @staticmethod
    def _log(scope, status, reason):
        # The method and the path only: never the query string, never a header.
        log.warning("refused %s %s: %s (%d)", scope.get("method", "?"),
                    scope.get("path", "?")[:200], reason, status)

    @staticmethod
    async def _answer(send, status, body):
        await send({
            "type": "http.response.start",
            "status": status,
            "headers": [(b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("ascii"))],
        })
        await send({"type": "http.response.body", "body": body})
