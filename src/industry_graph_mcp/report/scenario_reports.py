"""Scenario-oriented Markdown + Interactive HTML Dashboard generator for ToG / ToB / Academic."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from industry_graph_mcp.config import reports_dir
from industry_graph_mcp.graph.tree_builder import build_hierarchy_tree, ensure_hierarchy_in_store
from industry_graph_mcp.report.charts import render_v2_charts
from industry_graph_mcp.report.industry_insight import build_insight_pack, render_industry_insight_md
from industry_graph_mcp.report.quantitative import compute_quantitative_metrics
from industry_graph_mcp.steering.scheduler import AutoRefreshScheduler

ScenarioType = Literal["tog", "tob", "academic", "insight", "all"]


def _img_link(rel_path: str, caption: str) -> str:
    return f"![{caption}]({rel_path})\n\n*{caption}*\n"


def _render_company_table(rows: list[dict[str, Any]], limit: int = 20) -> str:
    header = "| 序号 | 企业名称 | 四值状态 | 置信度 | 区县 | 细分赛道 | 产业链 | 风险提示 |\n| :---: | :--- | :---: | :---: | :--- | :--- | :--- | :--- |"
    lines = [header]
    for i, r in enumerate(rows[:limit], 1):
        lines.append(
            f"| {i} | {r['name']} | `{r['overall_state']}` | {r['confidence']:.2f} | {r['district']} | {r['sub_industry']} | {r['industry_chain']} | {r['risk'] or '—'} |"
        )
    return "\n".join(lines)


def _render_conflict_section(quant: dict[str, Any], evidence: list[dict[str, Any]]) -> list[str]:
    top_items = [ev for ev in evidence if ev["epistemic_state"] == "TOP"]
    if not top_items:
        return ["- 本轮交叉印证暂未发现字段级 `TOP` 冲突项。"]
    out = ["| 企业名称 | 冲突字段 | 多源竞争值与原文依据 |", "| :--- | :--- | :--- |"]
    for ev in top_items[:12]:
        seen_vals: list[str] = []
        comp_parts: list[str] = []
        for c in ev.get("competing_values", []):
            val = str(c.get("value") or "")
            if val in seen_vals:
                continue
            seen_vals.append(val)
            comp_parts.append(f"`{c.get('agent')}` 报 `{val}` ({c.get('source_type')})")
            if len(comp_parts) >= 3:
                break
        comp_txt = " vs ".join(comp_parts)
        out.append(f"| {ev['entity_id']} | `{ev['field_name']}` | {comp_txt or ev['canonical_value']} |")
    return out


def _render_tog_md(scope: str, region: str, industry: str, quant: dict[str, Any], evidence: list[dict[str, Any]]) -> str:
    s = quant["summary"]
    c = quant["concentration"]
    sc = quant["supply_chain"]
    lines = [
        f"# 【ToG 政务调研专报】{region} · {industry}产业家底摸排、强链补链缺口与合规分级评估",
        "",
        f"> **调研标识**：`{scope}` | **生成时间**：{datetime.now().strftime('%Y-%m-%d %H:%M')} | **方法**：4 智能体异步采集 + Belnap 四值交叉印证（绝不盲猜补全）",
        "",
        "## 一、政务决策执行摘要",
        f"- **实证规模**：共纳管 **{s['total_companies']} 家**样本企业、构建 **{s['total_nodes']} 个异构节点 / {s['total_edges']} 条关系边**、沉淀 **{s['evidence_entries']} 条字段级证据链**。",
        f"- **四值可信分布**：强印证 `T` **{s['verified_t_ratio_pct']}%** | 待核验 `BOT` **{s['unknown_bot_ratio_pct']}%** | 多源冲突 `TOP` **{s['conflict_top_ratio_pct']}%** | 风险预警 `F` **{s['risk_f_ratio_pct']}%**。",
        f"- **产业链结构诊断**：上游 **{sc['upstream']} 家 ({sc['upstream_share_pct']}%)**、中游 **{sc['midstream']} 家 ({sc['midstream_share_pct']}%)**、下游 **{sc['downstream']} 家 ({sc['downstream_share_pct']}%)**、未核验 `BOT` **{sc['unverified_bot']} 家**——**{sc['bottleneck_hint']}**。",
        f"- **空间集聚特征**：已核验区县 HHI = **{c['spatial_district_hhi']}**，空间基尼系数 = **{c['spatial_gini']}**，前三大区县占已核验企业 **{c['spatial_cr3_pct']}%**。",
        "",
        "## 二、区域产业结构与强链补链缺口分析",
        _img_link("assets/fig1_industry_and_chain.png", "图 1 细分赛道分布与产业链环节结构（含未核验BOT独立统计）"),
        _img_link("assets/fig2_belnap_and_spatial.png", "图 2 Belnap 四值交叉印证分布与区县空间集聚"),
        "",
        "## 三、企业合规分级与重点排查清单（高危熔断 & 冲突复核）",
        _render_company_table(quant["companies_ranked"], limit=20),
        "",
        "### 需要街道/民政/市场监管人工核验的多源冲突项 (`TOP`)",
        *_render_conflict_section(quant, evidence),
        "",
        "## 四、政务精准施策建议（面向街道办 / 民政局 / 工信招商）",
        "1. **对 `T` 类合规骨干企业**：纳入白名单梯度培育库，围绕其上游缺口精准定向招商补链；",
        "2. **对 `TOP` 多源冲突主体**：由街道/经发部门调取工商年报原件完成单点核实后再予政策兑现；",
        "3. **对 `F` 类风险主体**：在政府采购、养老运营补贴与入园评审环节触发一票预警或限期整改；",
        "4. **对 `BOT` 待核验主体**：严禁当作“已核验高新技术企业”统计上报，优先通过政务接口补全台账。",
        "",
    ]
    return "\n".join(lines)


def _render_tob_md(scope: str, region: str, industry: str, quant: dict[str, Any], evidence: list[dict[str, Any]]) -> str:
    s = quant["summary"]
    c = quant["concentration"]
    lines = [
        f"# 【ToB / OBC 商业情报专报】{region} · {industry}赛道竞争格局、供应链背调与风控排雷",
        "",
        f"> **Scope**：`{scope}` | **样本**：`{s['total_companies']}` 家企业（均值可信度 `{s['mean_confidence']}`）",
        "",
        "## 一、赛道竞争烈度与市场结构",
        f"- **赛道集中度**：细分领域 `HHI = {c['sub_industry_hhi']}`（**{c['sub_industry_regime']}**），头部前三赛道集中度 `CR3 = {c['sub_industry_cr3_pct']}%`。",
        f"- **异构情报图谱**：已关联招投标/专利/风险等外部实体 **{sum(v for _, v in quant['distributions']['entity_types'])} 个**，助力挖掘隐性合作商与风险传导路径。",
        "",
        _img_link("assets/fig3_heterogeneous_kg.png", "图 1 区域产业链—招投标—专利—风险异构图谱快照"),
        "",
        "## 二、供应链准入分层（优质标的 vs 红旗避坑）",
        f"- **优先接洽标的 (`T`)**：共 **{quant['distributions']['epistemic_overall'].get('T', 0)} 家**经双源以上独立印证企业；",
        f"- **重点排雷对象 (`F`)**：共 **{len(quant['risk_alerts'])} 家**存在司法失信/行政处罚等明确预警线索；",
        f"- **尽调冲突待核 (`TOP`)**：共 **{len(quant['conflict_alerts'])} 家**多源工商关键字段不一致，签约前需向对方索取最新加盖公章执照核验。",
        "",
        _render_company_table(quant["companies_ranked"], limit=20),
        "",
        "### 字段级冲突预警明细 (`TOP`)",
        *_render_conflict_section(quant, evidence),
        "",
    ]
    return "\n".join(lines)


def _render_academic_md(scope: str, region: str, industry: str, quant: dict[str, Any], evidence: list[dict[str, Any]]) -> str:
    s = quant["summary"]
    c = quant["concentration"]
    sc = quant["supply_chain"]
    lines = [
        f"# 【哲科 / 社科实证调查报告】基于多智能体交叉印证的「{region}·{industry}」产业生态与数据治理实证研究",
        "",
        "## 一、研究背景与核心科学问题",
        f"针对区域社会经济调研中“公开网页碎片失真、人工台账口径不统一、传统单源爬虫易产生闭合世界幻觉”等方法论痛点，本研究以 **{region}·{industry}** 为实证场景（`scope={scope}`），检验多智能体并行交叉印证与 Belnap 四值逻辑在提升社科定量调研信效度中的实际效能。",
        "",
        "## 二、研究方法与四值逻辑框架",
        "1. **四元独立智能体分工**：由政务工商智能体、产业产品智能体、政策专利招投标智能体与司法合规智能体异步并行检索；",
        "2. **Belnap 四值 `{T, F, BOT, TOP}` 仲裁机制**：仅当双独立信源一致或权威 `gov/API` 确认时赋真 `T`；单源弱证据严格维持未知 `BOT`；相互矛盾证据并存时保留原文记为 `TOP`，杜绝“未查到当作合规/中游”的统计污染；",
        "3. **定量测度指标**：采用赫芬达尔-赫希曼指数（HHI）、空间基尼系数（Gini）与产业链结构份额测算生态结构。",
        "",
        "## 三、实证定量结果分析",
        "| 核心测度指标 | 实测数值 | 方法学解读 |",
        "| :--- | :---: | :--- |",
        f"| 纳管主体规模 / 证据条目 | `{s['total_companies']}` 家 / `{s['evidence_entries']}` 条 | 全字段留痕溯源 |",
        f"| 强印证率 (`T`) / 未知隔离率 (`BOT`) | `{s['verified_t_ratio_pct']}%` / `{s['unknown_bot_ratio_pct']}%` | 严格区分未核验样本 |",
        f"| 冲突发现率 (`TOP`) / 风险预警率 (`F`) | `{s['conflict_top_ratio_pct']}%` / `{s['risk_f_ratio_pct']}%` | 自动暴露信源分歧 |",
        f"| 细分产业 HHI / CR3 | `{c['sub_industry_hhi']}` / `{c['sub_industry_cr3_pct']}%` | {c['sub_industry_regime']} |",
        f"| 空间基尼系数 (`Gini`) / CR3 | `{c['spatial_gini']}` / `{c['spatial_cr3_pct']}%` | 区县集聚特征测度 |",
        f"| 上/中/下游 verified 占比 | `{sc['upstream_share_pct']}% / {sc['midstream_share_pct']}% / {sc['downstream_share_pct']}%` | {sc['bottleneck_hint']} |",
        "",
        _img_link("assets/fig1_industry_and_chain.png", "图 1 实证样本细分分布与产业链结构"),
        _img_link("assets/fig2_belnap_and_spatial.png", "图 2 四值可信度审计分布与空间基尼测度"),
        _img_link("assets/fig3_heterogeneous_kg.png", "图 3 多实体异构知识图谱拓扑结构"),
        "",
        "## 四、冲突样本分析与方法学边界声明",
        *_render_conflict_section(quant, evidence),
        "",
        "> **研究口径与学术诚信声明**：公开互联网检索样本**不等同于**国家工商全量登记库，未配置商业征信接口前部分企业注册资本与风险记录仍呈 `BOT`（未知），本系统拒绝填充经验默认值，所有图表均诚实反映样本可信边界。",
        "",
    ]
    return "\n".join(lines)


def _render_dashboard_html(
    scope: str,
    region: str,
    industry: str,
    graph_data: dict[str, Any],
    quant: dict[str, Any],
    hierarchy_tree: dict[str, Any],
    refresh_schedule: dict[str, Any],
    insight_pack: dict[str, Any] | None = None,
) -> str:
    tpl_path = Path(__file__).resolve().parents[1] / "graph" / "viewer" / "nexus_dashboard.html"
    tpl = tpl_path.read_text(encoding="utf-8")
    payload = {
        "meta": {
            "scope": scope,
            "region": region,
            "industry": industry,
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "refresh_schedule": refresh_schedule,
        },
        "quantitative": quant,
        "graph": graph_data,
        "tree": hierarchy_tree,
        "insight": insight_pack,
    }
    json_str = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    return tpl.replace("/*__EMBEDDED_PAYLOAD__*/null", json_str)


def build_scenario_reports(
    store,
    scope: str,
    scenario: ScenarioType = "all",
    region: str = "",
    industry: str = "",
    out_dir: Path | None = None,
    macro_context: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build ToG / ToB / Academic / Industry Insight Markdown reports, PNG charts & HTML dashboard."""
    if not region and "_" in scope:
        region, industry = scope.split("_", 1)
    region = region or scope
    industry = industry or "产业"

    if out_dir is None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_dir = reports_dir() / scope / f"{stamp}_nexus_v2"
    out_dir.mkdir(parents=True, exist_ok=True)
    assets_dir = out_dir / "assets"

    ensure_hierarchy_in_store(store, scope, region=region, industry=industry)
    quant = compute_quantitative_metrics(store, scope)
    graph_data = store.export_graph(scope)
    hierarchy_tree = build_hierarchy_tree(graph_data, scope=scope, region=region, industry=industry)
    graph_data["hierarchy_tree"] = hierarchy_tree
    refresh_sched = AutoRefreshScheduler().get_or_default_display(scope, region=region, industry=industry)
    evidence = graph_data.get("evidence_ledger") or []
    charts = render_v2_charts(store, scope, quant, assets_dir)
    insight_pack = build_insight_pack(
        scope=scope,
        region=region,
        industry=industry,
        quant=quant,
        graph_data=graph_data,
        hierarchy_tree=hierarchy_tree,
        refresh_schedule=refresh_sched,
        macro_context=macro_context,
    )

    written: dict[str, str] = {}
    targets = ["tog", "tob", "academic", "insight"] if scenario == "all" else [scenario]
    if "tog" in targets:
        p = out_dir / "REPORT_ToG_政务调研版.md"
        p.write_text(_render_tog_md(scope, region, industry, quant, evidence), encoding="utf-8")
        written["tog"] = str(p)
    if "tob" in targets:
        p = out_dir / "REPORT_ToB_商业背调版.md"
        p.write_text(_render_tob_md(scope, region, industry, quant, evidence), encoding="utf-8")
        written["tob"] = str(p)
    if "academic" in targets:
        p = out_dir / "REPORT_Academic_哲科实证版.md"
        p.write_text(_render_academic_md(scope, region, industry, quant, evidence), encoding="utf-8")
        written["academic"] = str(p)
    if "insight" in targets:
        p = out_dir / "REPORT_Industry_Insight_产业深度研报.md"
        p.write_text(render_industry_insight_md(insight_pack), encoding="utf-8")
        written["insight"] = str(p)

    # Save JSON data & standalone interactive dashboard HTML
    (out_dir / "graph_data.json").write_text(json.dumps(graph_data, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "quantitative_metrics.json").write_text(json.dumps(quant, ensure_ascii=False, indent=2), encoding="utf-8")
    insight_json_path = out_dir / "industry_insight_pack.json"
    insight_json_path.write_text(json.dumps(insight_pack, ensure_ascii=False, indent=2), encoding="utf-8")
    dash_path = out_dir / "nexus_dashboard.html"
    dash_path.write_text(
        _render_dashboard_html(scope, region, industry, graph_data, quant, hierarchy_tree, refresh_sched, insight_pack),
        encoding="utf-8",
    )

    return {
        "out_dir": str(out_dir),
        "reports": written,
        "insight_pack_json": str(insight_json_path),
        "executive_takeaways": insight_pack.get("executive_takeaways", []),
        "dashboard_html": str(dash_path),
        "charts": {k: str(v) for k, v in charts.items()},
        "quantitative_summary": quant["summary"],
        "refresh_schedule": refresh_sched,
    }
