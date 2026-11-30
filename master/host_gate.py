"""Marks requests that come from the computer's owner, for chat commands that touch the computer (run, push, open apps).

True for a request from this machine whose Host header also names this machine (so a web page that re-points its own
name at 127.0.0.1 does not count), for a signed-in admin, or with the admin token.
"""

from __future__ import annotations

import hmac
from contextvars import ContextVar
from urllib.parse import urlsplit

from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

import access_control
import config

OPERATOR: ContextVar[bool] = ContextVar("operator_request", default=False)
_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "testserver"})


def is_operator(request: Request) -> bool:
    client = request.client.host if request.client else ""
    header = urlsplit("//" + (request.headers.get("host") or "")).hostname or ""
    if client in access_control.LOCAL_HOSTS and config.LOOPBACK_PRIVILEGE and header in _HOSTS:
        return True
    expected = config.ADMIN_TOKEN
    if expected and hmac.compare_digest(request.headers.get("x-admin-token", "").encode(), expected.encode()):
        return True
    return access_control._session_is_admin(request)


class OperatorMarker:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or "/chat" not in scope.get("path", ""):
            await self.app(scope, receive, send)
            return
        token = OPERATOR.set(is_operator(Request(scope)))
        try:
            await self.app(scope, receive, send)
        finally:
            OPERATOR.reset(token)
