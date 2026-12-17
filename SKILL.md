---
name: industry-graph-nexus
description: >
  Cross-client Chinese nationwide multi-agent industry knowledge graph MCP (v2.1).
  Focused on zero-QCC/TYC-API SMB high-recall web discovery, Belnap {T,F,BOT,TOP}
  corroboration, anti-bot compliance, online UCB1 policy memory & RLVR trajectory export.
---

# 产图智鉴 · IndustryGraph-Nexus v2.1 Skill

## 核心定位
不依赖企查查/天眼查 API，面向 ToG 政务调研、ToB 商业尽调、学术社科实证的高权威公网检索与产业图谱 MCP。

## 标准工作流（请宿主模型严格遵循）

1. **读策略并查健康度**：调用 `search_engine_health()` 与 `plan_search_queries(region, industry, goal, budget)`；按需读取 `igraph://playbook/search` 与 `igraph://policy/learned-yields`。
2. **执行检索与发现**：
   - 手动精细检索：`web_search(query, engines, page)` —— 凡含 `site:` / `filetype:` 仅用 `ddgs`（Bing 会忽略 `site:`）；宽泛中小微长尾与工商摘要并发 `auto`（360 + Bing + DDGS）；文档直采使用 `fetch_document` / `parse_local_document`。
   - 全量全景调研：`start_survey_job(region, industry, query_budget=120, deep_top=60)` 后台执行 7 通道发现 → 全量 Light 轻核验 → 优先 Deep 4-Agent 深核验，用 `get_job_status` 跟踪。
3. **抽取、核验与仲裁**：`extract_companies_from_text`、`multi_agent_research_company`、`query_evidence_ledger`。
4. **定量分析与全流程收官研报**：`graph_quantitative_metrics`、`generate_industry_insight_report` / `generate_scenario_report`（输出 9 章机构级《产业深度洞察研报》`REPORT_Industry_Insight_产业深度研报.md`、`industry_insight_pack.json`、ToG/ToB/学术三端专报、4 张高清图表及支持点击「📑 产业深度研报」阅读的多社区星团交互看板）、`graph_export_csv`、`open_nexus_dashboard`。
5. **自动周期重爬与宿主模型训练飞轮**：`configure_auto_refresh` / `get_auto_refresh_status` / `trigger_due_refreshes` / `remove_auto_refresh`（用户未指定天数时**默认 15 天/半个月自动重新爬取一次**）；`record_search_feedback(...)` 更新 UCB1 策略（L1 免训练在线进化）；`export_retrieval_training_data` + `prepare_host_model_training` / `submit_cloud_finetune_job` / `list_host_training_jobs` 生成并提交多租户隔离的 LoRA / GRPO / 云端微调工程包（L2/L3 权重级强化）。

## Prompt 与 Resource 清单

- **Workflow Prompts (`@mcp.prompt`)**：`smb_roster_survey`、`enterprise_due_diligence`、`conflict_arbitration`、`policy_landscape`、`academic_sampling_frame`、`industry_insight_report`
- **Resources (`@mcp.resource`)**：`igraph://playbook/search`、`igraph://playbook/smb-discovery`、`igraph://playbook/due-diligence`、`igraph://playbook/industry-research-report`、`igraph://policy/source-compliance`、`igraph://policy/report-honesty`、`igraph://policy/learned-yields`、`igraph://policy/refresh-schedules`、`igraph://engines/health`、`igraph://lexicon/{industry}`、`igraph://scope/{scope}/summary`

## 诚实性与合规铁律

- **禁止强抓受限域名**：`no_fetch=true` 的站点（qcc、tianyancha、aiqicha、creditchina、gsxt、court）绝不直抓正文，仅可读搜索引擎摘要。
- **绝不绕过验证码/412/429**：遇反爬立即熔断 900 秒并如实披露。
- **Belnap 四值不注水**：单源标 `BOT`；双源/权威一致标 `T`；风险实证标 `F`；冲突标 `TOP` 并保留原文与 URL；企业规模与相关度标注为“推断”。

## 各主流客户端加载本 Skill 的方式

- **Codex Desktop / CLI**：复制到 `~/.codex/skills/industry-graph-nexus/SKILL.md`，项目内会自动结合 `AGENTS.md` 生效。
- **Antigravity / Cursor**：放入 `.agents/skills/industry-graph-nexus/SKILL.md` 或工作区 Rules。
- **Claude Desktop / Kimi Code**：作为项目知识库文件或 Prompt 附件引入（Kimi Code 亦直接读取 `AGENTS.md`）。
- **豆包工作版 / Kimi 桌面端**：将上述「标准工作流与诚实原则」粘贴至桌面端智能体的自定义系统指令。
