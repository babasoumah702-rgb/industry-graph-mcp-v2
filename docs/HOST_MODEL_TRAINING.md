# 主模型检索与核验能力强化方案（引导 + 在线学习 + 离线 SFT/DPO/GRPO 配方）

本系统同时面向两类主模型场景：**闭源商业桌面端/CLI 模型**（如 Codex / Claude / 豆包工作版 / Kimi）与**可自托管微调的开源权重模型**（如 Qwen2.5 / Qwen3 / Llama-3.1 系列）。

> **重要能力边界声明**：对于 Claude、OpenAI Codex、豆包、Kimi 等云端闭源模型，我们**无法也没有权限对其权重做梯度微调**。对它们，系统通过 **MCP 协议原生引导层 + 在线策略记忆反馈** 实现零权重改动的能力增强；而真实的 **SFT / DPO / RLVR（GRPO）权重训练管线** 则面向可自托管微调的开源权重检索规划器或主模型。

---

## 一、三层递进式强化机制

| 层级 | 作用机制 | 适用对象 | 实现模块 |
| :--- | :--- | :--- | :--- |
| **Layer 1：MCP 协议原生引导（In-Protocol Steering）** | 规范化的 `instructions`、5 个工作流 `@mcp.prompt()`、7 项动态 `@mcp.resource()`、带 `ToolAnnotations` 与 `followup_hints` 的工具设计 | 所有支持 MCP 的闭源与开源宿主模型 | [`mcp_server.py`](../src/industry_graph_mcp/mcp_server.py), [`steering/playbooks/`](../src/industry_graph_mcp/steering/playbooks/) |
| **Layer 2：在线 UCB1 Bandit 策略记忆** | 按 `(channel, template_id, engine)` 统计历史尝试、命中数、新增中小微实体、后续核验 `T` 数与熔断次数，以 UCB1 置信上界动态重排查询计划，并支持 `record_search_feedback` 回写 | 所有持续调用 `plan_search_queries` 与 `survey_full` 的宿主模型 | [`steering/policy_memory.py`](../src/industry_graph_mcp/steering/policy_memory.py) |
| **Layer 3：离线 SFT / DPO / RLVR 轨迹导出与可验证奖励** | 将真实 `query_log.jsonl` 与 Belnap 核验 `T`/`core` 结果导出为标准训练集，并提供确定性规则奖励函数 `score_query_plan` | 开源权重路由器 / Agent 主模型（本地 LoRA / GRPO 训练） | [`training/trajectory_export.py`](../src/industry_graph_mcp/training/trajectory_export.py), [`training/reward.py`](../src/industry_graph_mcp/training/reward.py) |

---

## 二、真实轨迹导出用法

在完成任意省市 × 行业的实证调研后，直接在 MCP 客户端或 Python 中调用：

```python
export_retrieval_training_data(scope="深圳_低空经济", fmt="all")
```

将在 `INDUSTRY_GRAPH_MCP_HOME/training_data/` 生成 3 份 JSONL 数据集：
1. **`retrieval_sft_*.jsonl`**：同时兼容 TRL `messages` 格式与 LLaMA-Factory ShareGPT `conversations` 格式——输入调研目标，输出零熔断且真实新增中小微实体的高产出 7 通道查询计划 JSON。
2. **`retrieval_dpo_*.jsonl`**：同一 `(region, industry)` 意图下，将高召回有效查询作为 `chosen`，将零新增或触发反爬熔断的查询作为 `rejected`。
3. **`retrieval_rlvr_*.jsonl`**：包含 `prompt`、经 Belnap 核验为 `T` 或 `core` 的黄金实体集合 `reference_entities`，以及直接指向可验证奖励函数的 `reward_spec`。

---

## 三、开源主模型离线 LoRA + GRPO 训练参考配方（未在本会话执行）

若团队后续计划把开源模型（例如 `Qwen/Qwen2.5-7B-Instruct`）微调为专属“产业检索与查询规划主模型”：

1. **阶段 A（冷启动 SFT）**：用积累 ≥ 300 组跨行业 `retrieval_sft_*.jsonl` 在 LLaMA-Factory 或 TRL `SFTTrainer` 上训练 2–3 epoch LoRA，让模型稳定输出 7 通道 JSON 计划并记住 `site:` 路由规则。
2. **阶段 B（DPO 去噪对齐）**：用 `retrieval_dpo_*.jsonl` 抑制无效宽泛查询与易熔断查询模板。
3. **阶段 C（GRPO / RLVR 强化搜索能力）**：使用 TRL `GRPOTrainer`（参考 DeepSeek-R1 式可验证奖励范式），在沙盒内执行或重放候选检索式，直接调用确定性奖励函数：

```python
from industry_graph_mcp.training.reward import score_query_plan

# R = 0.65 * recall + 0.35 * precision - 0.02 * n_queries - 0.15 * blocked
reward = score_query_plan(
    retrieved_names=predicted_entities,
    reference_set=row["reference_entities"],
    n_queries=len(predicted_queries),
    blocked=blocked_count,
)
```

该奖励函数**完全确定性、无黑盒裁判偏差**：召回越高得分越高，冗余浪费查询或触发反爬熔断严格扣分。
