"""Render ready-to-use MCP configuration snippets & CLI commands for major desktop/CLI clients."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def default_python_executable() -> str:
    venv_py = ROOT / ".venv" / "Scripts" / "python.exe"
    if venv_py.exists():
        return str(venv_py)
    return sys.executable


def default_mcp_home() -> str:
    env_home = os.environ.get("INDUSTRY_GRAPH_MCP_HOME", "").strip()
    if env_home:
        return env_home
    if Path("D:\\").exists():
        return r"D:\industry-graph-mcp"
    return str(Path.home() / "industry-graph-mcp")


def build_client_configs(python_exe: str | None = None, mcp_home: str | None = None) -> dict[str, Any]:
    py = python_exe or default_python_executable()
    home = mcp_home or default_mcp_home()
    py_toml = py.replace("\\", "\\\\")
    home_toml = home.replace("\\", "\\\\")

    std_entry = {
        "command": py,
        "args": ["-m", "industry_graph_mcp"],
        "env": {"INDUSTRY_GRAPH_MCP_HOME": home},
    }

    return {
        "python_executable": py,
        "INDUSTRY_GRAPH_MCP_HOME": home,
        "clients": {
            "codex": {
                "config_file": "~/.codex/config.toml",
                "cli_command": f'codex mcp add industry-graph --env INDUSTRY_GRAPH_MCP_HOME="{home}" -- "{py}" -m industry_graph_mcp',
                "toml_snippet": (
                    "[mcp_servers.industry-graph]\n"
                    f'command = "{py_toml}"\n'
                    'args = ["-m", "industry_graph_mcp"]\n'
                    f'env = {{ INDUSTRY_GRAPH_MCP_HOME = "{home_toml}" }}\n'
                    "startup_timeout_sec = 30\n"
                    "tool_timeout_sec = 300\n"
                    "enabled = true\n"
                ),
            },
            "kimi_code": {
                "config_file": "~/.kimi-code/mcp.json",
                "cli_command": f'kimi mcp add --transport stdio industry-graph -- "{py}" -m industry_graph_mcp',
                "json_snippet": {"mcpServers": {"industry-graph": {**std_entry, "transport": "stdio"}}},
            },
            "doubao_desktop": {
                "config_file": "桌面端连接器 / MCP 插件管理手动导入",
                "json_snippet": {"mcpServers": {"industry-graph": {**std_entry, "disabled": False}}},
            },
            "kimi_desktop": {
                "config_file": "桌面端插件入口（若无入口请使用 Kimi Code）",
                "json_snippet": {"mcpServers": {"industry-graph": {**std_entry, "transport": "stdio"}}},
            },
            "claude_desktop": {
                "config_file": "%APPDATA%\\Claude\\claude_desktop_config.json",
                "json_snippet": {"mcpServers": {"industry-graph": std_entry}},
            },
            "cursor": {
                "config_file": "~/.cursor/mcp.json",
                "json_snippet": {"mcpServers": {"industry-graph": std_entry}},
            },
            "workbuddy": {
                "config_file": "WorkBuddy MCP 配置面板",
                "json_snippet": {"mcpServers": {"industry-graph": std_entry}},
            },
            "antigravity": {
                "config_file": "Antigravity MCP Servers 配置",
                "json_snippet": {"mcpServers": {"industry-graph": std_entry}},
            },
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Print or write ready-to-use MCP client configs (never edits user ~/.codex or Claude configs).")
    parser.add_argument("--python", default="", help="Override python executable path")
    parser.add_argument("--home", default="", help="Override INDUSTRY_GRAPH_MCP_HOME")
    parser.add_argument("--write", action="store_true", help="Write rendered snippets into --write-dir")
    parser.add_argument("--write-dir", default=str(ROOT / "configs" / "generated"), help="Target directory when --write is used")
    args = parser.parse_args()

    payload = build_client_configs(python_exe=args.python or None, mcp_home=args.home or None)
    if args.write:
        out_dir = Path(args.write_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "all_clients.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        (out_dir / "codex_config.toml.snippet").write_text(payload["clients"]["codex"]["toml_snippet"], encoding="utf-8")
        for cname in ("kimi_code", "doubao_desktop", "claude_desktop", "cursor", "antigravity"):
            (out_dir / f"{cname}_mcp.json").write_text(
                json.dumps(payload["clients"][cname]["json_snippet"], ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        payload["written_to"] = str(out_dir)

    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
