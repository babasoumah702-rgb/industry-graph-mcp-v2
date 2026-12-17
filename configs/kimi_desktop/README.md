# Kimi 桌面端接入说明

> 状态说明：**未在 Kimi 桌面端实测，菜单入口与支持能力以您本机当前安装的客户端版本为准。**

## 情况 A：您安装的 Kimi 桌面端已提供 MCP / 本地工具插件入口

1. 若支持 JSON 导入，请直接复用 [`../kimi_code/mcp.json`](../kimi_code/mcp.json)（与标准 `mcpServers` stdio 格式兼容）。
2. 若仅支持表单手动填写，请填写：
   - Command：`c:\Users\LYRX\Desktop\Huawei_ICT_EvoAsset_Workspace\industry_graph_mcp_v2\.venv\Scripts\python.exe`
   - Args：`-m` 和 `industry_graph_mcp`
   - Env：`INDUSTRY_GRAPH_MCP_HOME=D:\industry-graph-mcp`
3. 同时将 [`../../SKILL.md`](../../SKILL.md) 的操作规则粘贴至桌面端智能体自定义提示词。

## 情况 B：当前 Kimi 桌面端尚不支持挂载本机 stdio MCP

推荐直接使用 **Kimi Code CLI** 接入（详见 [`../kimi_code/README.md`](../kimi_code/README.md)），二者同属 Kimi 模型生态，Kimi Code 对本机 MCP 与 `AGENTS.md` 具有原生完整支持。
