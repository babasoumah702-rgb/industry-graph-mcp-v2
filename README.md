# 产图智鉴 · IndustryGraph-Nexus v2.1

面向 **ToG 政务与街道/民政精准调研**、**ToB 企业商业背调与供应链风控**、**高校哲科/经管/社科实验室实证研究** 的**跨客户端高权威公网产业检索与多智能体图谱 MCP**。

本系统**不依赖企查查 / 天眼查 API**，聚焦于合规公开互联网条件下的**全国全行业中小微企业高召回发现**、**Belnap `{T, F, BOT, TOP}` 四值防伪交叉印证**，并提供完整的 **MCP 原生宿主模型引导 + UCB1 在线策略记忆 + 离线 SFT/DPO/RLVR 检索轨迹训练数据管线**。

---

## 核心特性（v2.1 独立版）

1. **三引擎中小微 7 通道高召回架构**：
   - `ddgs`（专责 `site:gov.cn` / `filetype:pdf|xls` 政务名录）+ `so360`（360 搜索企业工商摘要与联想词）+ `bing`（长尾产品词），内置 `EngineGuard` 900 秒反爬断路器与 `_NO_FETCH_DOMAINS` 合规禁抓规则（绝不绕过验证码/412/429）；
   - 7 通道轮换（产品长尾 + 区县下沉、工商摘要、政务 PDF/XLS、招投标、协会展会、招聘、专利申请人）+ 语料滚雪球扩词 + 别名合并 + 行业相关度排除噪声 + 规模/状态证据推断；
   - **Light → Deep 分层核验**：先以 1 次查询低成本全覆盖发现候选，再按 `core > related`、缺口优先与中小微优先挑选 Top-K 执行 4 智能体并发深核验。
2. **Belnap 四值证据账本与确定性防伪**：
   - `evidence_ledger` 逐字段留痕断言值、来源权重、摘录与 URL；GB 32100-2015 第 18 位校验位防伪；单源诚实保留 `BOT`、风险实证标 `F`、多源冲突标 `TOP` 并保留双方原文。
3. **多社区星团可视化、9 章产业洞察研报与 15 天自动保鲜**：
   - 四级产业本体（`ScopeRoot → 上/中/下游 → 细分领域 → 应用场景 → 企业 → 共享实体`），以纯白底多社区星团力导向图谱呈现，内嵌浅色交互看板（[nexus_dashboard.html](demo_outputs_live_sz_smb/nexus_dashboard.html)）；
   - 收官自动产出 9 章机构级《产业深度洞察研报》（[REPORT_Industry_Insight_产业深度研报.md](demo_outputs_live_sz_smb/REPORT_Industry_Insight_产业深度研报.md)）与 4 张高清实证图；支持默认 **15 天（半个月）可配置自动重爬**。
4. **宿主模型检索与核验能力强化（三层闭环：33 Tools · 11 Resources · 6 Prompts）**：
   - **L1 协议原生与 UCB1 在线进化**：6 套 `@mcp.prompt()` 工作流、11 项 `@mcp.resource()` 策略与收益手册、`SearchPolicyMemory` 在线更新；
   - **L2/L3 轨迹导出与一键训练桥接**：`export_retrieval_training_data` + `prepare_host_model_training` / `submit_cloud_finetune_job`，按 `tenant_id` 隔离生成 `LLaMA-Factory LoRA`、`Unsloth GRPO` 与云端微调工程包（详见 [`PRODUCT_SPEC_产品全流程说明文档.md`](PRODUCT_SPEC_产品全流程说明文档.md)）。
5. **跨客户端开箱即用（本地 `stdio` 优先 + 网页端 Streamable-HTTP 增值）**：
   - 提供 Codex Desktop/CLI、Kimi Code、豆包桌面端/工作版、Claude Desktop、Cursor、WorkBuddy、Antigravity 全套即用配置包（详见 [`configs/README.md`](configs/README.md)）；
   - 另附带可选 Bearer 鉴权的 Streamable-HTTP 服务模式，可用于 ChatGPT 网页端等远程连接场景。

---

## 快速安装与验证

```powershell
cd industry_graph_mcp_v2
.venv\Scripts\pip.exe install -e ".[dev]"
.venv\Scripts\pytest.exe tests -v
```

生成全部本地客户端即用配置片段：

```powershell
.venv\Scripts\python.exe scripts\print_client_configs.py --write
```

---

## 核心文档导航

- **新人 10 分钟入组上手指南**：[`docs/ONBOARDING_新人上手指南.md`](docs/ONBOARDING_新人上手指南.md)
- **完整产品全流程说明与商业技术白皮书**：[`PRODUCT_SPEC_产品全流程说明文档.md`](PRODUCT_SPEC_产品全流程说明文档.md)
- 公网检索与反爬断路架构：[`docs/SEARCH_ARCHITECTURE.md`](docs/SEARCH_ARCHITECTURE.md)
- 主模型三层训练与引导配方：[`docs/HOST_MODEL_TRAINING.md`](docs/HOST_MODEL_TRAINING.md)
- 各客户端接入指南与实测矩阵：[`configs/README.md`](configs/README.md)
- 挑战杯三端场景映射说明：[`docs/CHALLENGE_CUP_ARCHITECTURE.md`](docs/CHALLENGE_CUP_ARCHITECTURE.md)
