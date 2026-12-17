# 豆包桌面端 / 豆包工作版接入指南（本机 stdio）

> 状态说明：本配置按豆包桌面端 / Agent 连接器通用 `mcpServers` 规范整理，**尚未在豆包桌面端实体软件内实测**；不同客户端版本菜单名称可能存在差异，请以客户端实际设置面板为准。

## 方法一：界面表单「手动添加」本地命令

打开「设置 → 连接器 / MCP 插件管理 → 手动添加 → 本地命令（stdio）」，逐项填入：

- **名称 (Name)**：`industry-graph`
- **传输方式 (Transport)**：`stdio`（本地命令）
- **命令 (Command)**：`c:\Users\LYRX\Desktop\Huawei_ICT_EvoAsset_Workspace\industry_graph_mcp_v2\.venv\Scripts\python.exe`
- **参数 (Arguments)**（若客户端要求逐行填写，请分两行填入）：
  1. `-m`
  2. `industry_graph_mcp`
- **环境变量 (Environment Variables)**：
  - `INDUSTRY_GRAPH_MCP_HOME` = `D:\industry-graph-mcp`

## 方法二：导入 JSON 配置

若面板支持直接编辑或导入 JSON，请使用 [`mcp.json`](mcp.json) 的完整结构（包含 `"disabled": false`）。

## 生效与 Skill 引导建议

1. 保存并确认启用后，**必须完全退出并重启豆包桌面端 / 豆包工作版**以拉起本机 `stdio` 子进程。
2. 将 [`SKILL.md`](../../SKILL.md) 中的“标准工作流与诚实原则”段落粘贴到智能体“自定义指令 / 系统设定”中，即可引导豆包模型先调用 `plan_search_queries` 与 `web_search`。
