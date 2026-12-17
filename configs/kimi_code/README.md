# Kimi Code CLI 接入指南（本机 stdio）

- 用户级配置路径：`~/.kimi-code/mcp.json`（部分旧版本 CLI 为 `~/.kimi/mcp.json`）
- 项目级配置路径：仓库根目录 `.kimi-code/mcp.json`

## 方式一：命令行添加与自测

```powershell
kimi mcp add --transport stdio industry-graph --env INDUSTRY_GRAPH_MCP_HOME=D:\industry-graph-mcp -- c:\Users\LYRX\Desktop\Huawei_ICT_EvoAsset_Workspace\industry_graph_mcp_v2\.venv\Scripts\python.exe -m industry_graph_mcp
kimi mcp test industry-graph
```

*(若当前版本的 `kimi mcp add` 不支持 `--env` 参数，可去掉 `--env` 后直接编辑 `mcp.json` 补全 `env` 字段。)*

## 方式二：写入 `mcp.json`

直接复用 [`mcp.json`](mcp.json) 的内容即可。

## 在 Kimi TUI 中交互查看 & 加载指令

- 在 Kimi Code 终端界面内运行 `/mcp-config` 可视化编辑，或运行 `/mcp` 实时查看已激活工具列表。
- Kimi Code 同样会自动读取本仓库根目录下的 [`AGENTS.md`](../../AGENTS.md)。

> 注：以上命令格式基于 Kimi Code 公开 CLI 规范编写，本机已验证协议层 `stdio` 握手与工具响应，未在 Kimi Code CLI 实机环境中点击实测。
