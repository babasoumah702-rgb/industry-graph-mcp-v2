# IndustryGraph-Nexus v2.1 · Agent 协同指令（AGENTS.md）

本仓库为跨客户端开源产业情报检索与 Belnap 四值交叉印证 MCP（**不依赖企查查/天眼查 API**）。凡接入本仓库的 Codex / Kimi Code / Antigravity / Claude / WorkBuddy / 豆包 Agent，请严格遵守下列工作流与诚实规范：

## 一、推荐工具调用流水线

1. **先规划、检查健康度**：
   - 开始区域 × 行业检索前，调用 `search_engine_health()` 与 `plan_search_queries(region, industry, goal, budget)`。
   - 遇到不熟悉的规范时读取 `igraph://playbook/search` 或 `igraph://playbook/smb-discovery`。
2. **分场景执行检索**：
   - **快速线索摸排 / 交互式追问**：用 `web_search`（`site:`/`filetype:` 必须走 `ddgs`，其余长尾与摘要默认 `auto` 三引擎并发）或 `discover_companies_nationwide(mode="smb", query_budget=40)`。
   - **全量中小微企业摸排与建库（ToG 调研 / 社科抽样）**：立即调用 `start_survey_job(...)` 启动后台全景任务，通过 `get_job_status` 跟踪进度，避免同步超时。
   - **单企深度尽调**：调用 `multi_agent_research_company` + `query_evidence_ledger`。
3. **多社区星团图谱、产业深度洞察研报与自动周期重爬**：
   - 使用 `graph_quantitative_metrics` + `generate_industry_insight_report`（或 `generate_scenario_report`）收官输出 **9 章机构级《产业深度洞察研报》**（`REPORT_Industry_Insight_产业深度研报.md` + `industry_insight_pack.json`）、三端专报、4 张高清图表及 **多社区星团力导向交互看板**（支持四级层级展开及研报阅读弹窗）。
   - 使用 `configure_auto_refresh(region, industry, ...)` 管理自动重爬周期（不传间隔时默认 **15 天 / 半个月**），支持用户自选预设或自定义天数。
   - 任务收尾时调用 `record_search_feedback` 回写有效/无效模板，供 `SearchPolicyMemory` 在线 UCB1 迭代；若客户需要私有/授权模型权重强化，调用 `prepare_host_model_training` 生成多租户隔离的 LoRA / GRPO / 云端微调包。

## 二、绝对红线与诚实原则

- **严禁绕过反爬**：禁止抓取 `no_fetch=true` 的商业征信或高防域名（qcc / tianyancha / aiqicha / creditchina / court 等）；遇到 `EngineGuard` 熔断必须停止对应信源并如实汇报。
- **零捏造原则**：Belnap `{T, F, BOT, TOP}` 必须原样保留；未核验字段留空计为 `BOT`；相互矛盾的信源记 `TOP` 并附双方原文与 URL；企业规模（`micro/small/medium/large/unknown`）与相关度（`core/related`）标注为“推断”并附依据。
- **代码洁癖**：本地命令行工具严禁向 `stdout` 打印调试信息，避免破坏 `stdio` MCP 帧。

## 三、不同客户端如何加载本技能包

- **Codex Desktop / CLI**：自动读取仓库根目录本文件 `AGENTS.md`；将 `SKILL.md` 复制到 `~/.codex/skills/industry-graph-nexus/SKILL.md` 即可作为 Codex Skill 调用。MCP 配置见 [`configs/codex/README.md`](configs/codex/README.md)。
- **Kimi Code CLI**：自动读取项目根目录 `AGENTS.md`；MCP 配置写入 `~/.kimi-code/mcp.json` 或运行 `kimi mcp add`（见 [`configs/kimi_code/README.md`](configs/kimi_code/README.md)）。
- **Claude Desktop / Cursor / Antigravity**：将 [`SKILL.md`](SKILL.md) 加入对话上下文或 Agent Skills 目录，配置见 `configs/` 对应文件。
- **豆包工作版 / 豆包桌面端 / Kimi 桌面端**：通过 MCP 插件面板添加 `stdio` 服务，并将 `SKILL.md` 的「标准工作流与诚实原则」粘贴到客户端的“自定义指令 / 系统提示词 / 角色设定”中。
