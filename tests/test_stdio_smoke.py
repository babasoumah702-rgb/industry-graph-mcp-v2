"""Subprocess smoke tests for stdio MCP frame cleanliness & client config generator."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

ROOT = Path(__file__).resolve().parents[1]


def test_stdio_mcp_subprocess_smoke(tmp_path: Path) -> None:
    env = dict(os.environ)
    env["INDUSTRY_GRAPH_MCP_HOME"] = str(tmp_path / "stdio_home")

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "industry_graph_mcp"],
        env=env,
        cwd=str(ROOT),
    )

    async def _run() -> None:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                init_res = await session.initialize()
                assert init_res.serverInfo.name == "industry-graph-mcp-v2"
                tools_res = await session.list_tools()
                names = {t.name for t in tools_res.tools}
                assert "ping" in names
                assert "web_search" in names
                assert "plan_search_queries" in names
                assert "start_survey_job" in names

    asyncio.run(_run())


def test_print_client_configs_smoke() -> None:
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "print_client_configs.py")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    payload = json.loads(proc.stdout)
    clients = payload["clients"]
    for req in ("codex", "kimi_code", "doubao_desktop", "claude_desktop"):
        assert req in clients
