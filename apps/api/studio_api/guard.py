"""Keeps other web sites away from the local server.

Listening on loopback is not enough: any page open in the browser can send requests to it, and
DNS rebinding can even make them look same-origin. Both the Host and the Origin must be loopback.
"""

from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send
from starlette.websockets import WebSocketClose

_LOOPBACK = frozenset({"localhost", "127.0.0.1", "::1"})


class LoopbackOnly:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket") or _is_local(Headers(scope=scope)):
            await self._app(scope, receive, send)
        elif scope["type"] == "websocket":
            await WebSocketClose(code=1008)(scope, receive, send)
        else:
            response = PlainTextResponse("Only local requests are accepted.", status_code=403)
            await response(scope, receive, send)


def _is_local(headers: Headers) -> bool:
    origin = headers.get("origin")
    host_is_local = urlsplit(f"//{headers.get('host', '')}").hostname in _LOOPBACK
    return host_is_local and (origin is None or urlsplit(origin).hostname in _LOOPBACK)
