"""Keeps other web sites away from the local server.

Listening on loopback is not enough: any page open in the browser can send requests to it, and
DNS rebinding can even make them look same-origin. Both the Host and the Origin must be loopback.
Pictures and links carry no Origin, but browsers say that they come from another site.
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
        if scope["type"] not in ("http", "websocket") or _is_allowed(scope):
            await self._app(scope, receive, send)
        elif scope["type"] == "websocket":
            await WebSocketClose(code=1008)(scope, receive, send)
        else:
            response = PlainTextResponse("Only local requests are accepted.", status_code=403)
            await response(scope, receive, send)


def _is_allowed(scope: Scope) -> bool:
    headers = Headers(scope=scope)
    origin = headers.get("origin")
    if not _is_loopback(f"http://{headers.get('host', '')}"):
        return False
    if origin is not None and not _is_loopback(origin):
        return False
    # The pages stay reachable, so that a link to the studio works from anywhere.
    is_api = scope["path"].startswith("/api/")
    return not (is_api and headers.get("sec-fetch-site") == "cross-site")


def _is_loopback(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        # Not an address at all, such as an IPv6 one without its closing bracket.
        return False
    return parts.scheme in ("http", "https") and parts.hostname in _LOOPBACK
