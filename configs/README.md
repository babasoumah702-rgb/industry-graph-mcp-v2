# IndustryGraph-Nexus v2.1 客户端接入总览

本 MCP 采用**本机 `stdio` 优先（零公网端口暴露） + 网页端 Streamable-HTTP 增值扩展**的双轨接入架构。

## 客户端接入与实测状态总表

> 下表中，**协议层已验证** 指已在本机通过 `mcp.client.stdio.stdio_client` + `ClientSession` 真实子进程握手并完成 `initialize` 与 `list_tools`；各独立桌面客户端界面内操作标注为未在该客户端实体中实测。

| 客户端 | 接入方式 | 配置文件位置 / 指南 | 一键添加命令 | 实测状态 |
| :--- | :--- | :--- | :--- | :--- |
| **Codex Desktop / CLI / IDE** | 本机 `stdio` | `~/.codex/config.toml`（指南：[`codex/README.md`](codex/README.md)） | `codex mcp add industry-graph --env INDUSTRY_GRAPH_MCP_HOME=D:\industry-graph-mcp -- c:\Users\LYRX\Desktop\Huawei_ICT_EvoAsset_Workspace\industry_graph_mcp_v2\.venv\Scripts\python.exe -m industry_graph_mcp` | 协议层已验证（未在 Codex App 界面内实测） |
| **Kimi Code CLI** | 本机 `stdio` | `~/.kimi-code/mcp.json`（指南：[`kimi_code/README.md`](kimi_code/README.md)） | `kimi mcp add --transport stdio industry-graph --env INDUSTRY_GRAPH_MCP_HOME=D:\industry-graph-mcp -- c:\Users\LYRX\Desktop\Huawei_ICT_EvoAsset_Workspace\industry_graph_mcp_v2\.venv\Scripts\python.exe -m industry_graph_mcp` | 协议层已验证（未在 Kimi Code CLI 实测） |
| **豆包工作版 / 豆包桌面端** | 本机 `stdio` | 客户端连接器管理导入 [`doubao_desktop/mcp.json`](doubao_desktop/mcp.json)（指南：[`doubao_desktop/README.md`](doubao_desktop/README.md)） | 见指南内 GUI 表单 / JSON 导入步骤 | 协议层已验证（未在豆包客户端内实测） |
| **Kimi 桌面端** | 本机 `stdio` / 备用 Kimi Code | [`kimi_desktop/README.md`](kimi_desktop/README.md) | 视客户端版本入口导入 `mcpServers` JSON | 协议层已验证（未在 Kimi 桌面端实测） |
| **Claude Desktop** | 本机 `stdio` | [`claude_desktop.json`](claude_desktop.json) | 复制至 `%APPDATA%\Claude\claude_desktop_config.json` | 协议层已验证（未在 Claude App 实测） |
| **Cursor** | 本机 `stdio` | [`cursor.mcp.json`](cursor.mcp.json) | 复制至 `.cursor/mcp.json` 或 `~/.cursor/mcp.json` | 协议层已验证（未在 Cursor 实测） |
| **WorkBuddy** | 本机 `stdio` | [`workbuddy.md`](workbuddy.md) | 按指南贴入 MCP 配置与 `SKILL.md` | 协议层已验证（未在 WorkBuddy 实测） |
| **Antigravity** | 本机 `stdio` | [`antigravity_mcp.json`](antigravity_mcp.json) | 添加至 Antigravity MCP 设置 | 协议层已验证（当前会话工作区开发环境） |
| **网页端（ChatGPT 等，增值功能）** | Streamable-HTTP + Bearer | [`web/README.md`](web/README.md) | `python -m industry_graph_mcp serve --transport streamable-http --port 8810` | ASGI 401 鉴权单测通过（未实测远程隧道） |

## 一键生成最新路径配置（安全只读，不修改您本机真实客户端配置）

```powershell
cd c:\Users\LYRX\Desktop\Huawei_ICT_EvoAsset_Workspace\industry_graph_mcp_v2
.\.venv\Scripts\python.exe scripts\print_client_configs.py
```

如需落地渲染后的文件副本以便手动复制，请加上 `--write`（输出至 `configs/generated/`）。
