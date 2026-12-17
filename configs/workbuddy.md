# WorkBuddy / 桌面 Agent 接入指南（本机 stdio）

> 状态说明：本配置沿用标准 `stdio` MCP 协议格式，协议层已验证；**未在 WorkBuddy 实体客户端内点击实测**。

1. 在 WorkBuddy 的 MCP 配置面板中添加如下服务定义：

```json
{
  "mcpServers": {
    "industry-graph": {
      "command": "c:\\Users\\LYRX\\Desktop\\Huawei_ICT_EvoAsset_Workspace\\industry_graph_mcp_v2\\.venv\\Scripts\\python.exe",
      "args": ["-m", "industry_graph_mcp"],
      "env": {
        "INDUSTRY_GRAPH_MCP_HOME": "D:\\industry-graph-mcp"
      }
    }
  }
}
```

2. 将仓库根目录 [`../SKILL.md`](../SKILL.md) 加入 WorkBuddy Agent 技能/自定义系统指令，使宿主模型在执行产业调研前先调用 `plan_search_queries` 与 `search_engine_health`。
