# Codex Desktop / Codex CLI / IDE 插件接入指南（本机 stdio）

Codex 桌面应用、Codex CLI 与 IDE 扩展共用同一套 `config.toml` 配置机制：

- 全局配置文件：`~/.codex/config.toml`（Windows 下通常为 `C:\Users\<用户名>\.codex\config.toml`）
- 项目级配置文件：仓库根目录 `.codex/config.toml`

## 方式一：命令行一键添加（推荐）

```powershell
codex mcp add industry-graph --env INDUSTRY_GRAPH_MCP_HOME=D:\industry-graph-mcp -- c:\Users\LYRX\Desktop\Huawei_ICT_EvoAsset_Workspace\industry_graph_mcp_v2\.venv\Scripts\python.exe -m industry_graph_mcp
```

## 方式二：手动粘贴 `config.toml` 片段

将 [`config.toml.snippet`](config.toml.snippet) 追加到 `~/.codex/config.toml`：

```toml
[mcp_servers.industry-graph]
command = "c:\\Users\\LYRX\\Desktop\\Huawei_ICT_EvoAsset_Workspace\\industry_graph_mcp_v2\\.venv\\Scripts\\python.exe"
args = ["-m", "industry_graph_mcp"]
env = { INDUSTRY_GRAPH_MCP_HOME = "D:\\industry-graph-mcp" }
startup_timeout_sec = 30
tool_timeout_sec = 300
enabled = true
```

## 加载 Skill 与项目指令

1. Codex 会自动读取仓库根目录下的 [`AGENTS.md`](../../AGENTS.md)。
2. 将根目录 [`SKILL.md`](../../SKILL.md) 复制到用户技能目录，即可在任意工作区以 Skill 方式呼出：

```powershell
New-Item -ItemType Directory -Force "$HOME\.codex\skills\industry-graph-nexus"
Copy-Item "c:\Users\LYRX\Desktop\Huawei_ICT_EvoAsset_Workspace\industry_graph_mcp_v2\SKILL.md" "$HOME\.codex\skills\industry-graph-nexus\SKILL.md"
```
