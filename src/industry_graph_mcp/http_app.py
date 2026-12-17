"""ASGI wrapper for Streamable-HTTP MCP transport with optional Bearer token authentication."""

from __future__ import annotations

import json
from typing import Any, Callable


class BearerAuthMiddleware:
    """Pure ASGI middleware enforcing Authorization: Bearer <token> when token is configured."""

    def __init__(self, app: Callable[..., Any], token: str | None) -> None:
        self.app = app
        self.token = (token or "").strip()

    async def __call__(self, scope: dict[str, Any], receive: Callable[..., Any], send: Callable[..., Any]) -> None:
        if scope.get("type") != "http" or not self.token:
            await self.app(scope, receive, send)
            return

        headers = {
            k.decode("latin-1").lower(): v.decode("latin-1")
            for k, v in (scope.get("headers") or [])
        }
        auth = headers.get("authorization", "").strip()
        expected = f"Bearer {self.token}"
        if auth != expected:
            body = json.dumps({"error": "unauthorized", "detail": "Valid Bearer token required"}, ensure_ascii=False).encode("utf-8")
            await send(
                {
                    "type": "http.response.start",
                    "status": 401,
                    "headers": [
                        (b"content-type", b"application/json; charset=utf-8"),
                        (b"content-length", str(len(body)).encode("ascii")),
                        (b"www-authenticate", b"Bearer"),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return

        await self.app(scope, receive, send)


def build_http_app(server: Any, token: str | None = None) -> Any:
    """Wrap FastMCP's `streamable_http_app()` with optional Bearer auth middleware."""
    raw_app = server.streamable_http_app()
    return BearerAuthMiddleware(raw_app, token=token)
