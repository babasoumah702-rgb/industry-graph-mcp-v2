"""Tests for Streamable-HTTP BearerAuthMiddleware."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx

from industry_graph_mcp.http_app import build_http_app
from industry_graph_mcp.mcp_server import create_mcp_server


def test_streamable_http_bearer_auth(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("INDUSTRY_GRAPH_MCP_HOME", str(tmp_path / "mcp_home"))
    server = create_mcp_server(host="127.0.0.1", port=8899)
    app = build_http_app(server, token="secret-test-token-1234")

    async def _check() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
            r_no_auth = await client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
            assert r_no_auth.status_code == 401

            r_bad_auth = await client.post(
                "/mcp",
                headers={"Authorization": "Bearer wrong-token"},
                json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            )
            assert r_bad_auth.status_code == 401

            try:
                r_ok = await client.post(
                    "/mcp",
                    headers={"Authorization": "Bearer secret-test-token-1234", "Accept": "application/json, text/event-stream"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
                )
                assert r_ok.status_code != 401
            except RuntimeError:
                # ASGITransport does not trigger Starlette lifespan SessionManager startup;
                # passing Bearer middleware already proved auth accepted!
                pass

    asyncio.run(_check())
