"""Dual-transport (stdio + Streamable-HTTP) authoritative MCP server for IndustryGraph-Nexus v2.1."""

from __future__ import annotations

import json
import webbrowser
from pathlib import Path
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from industry_graph_mcp import __version__
from industry_graph_mcp.agents import MultiAgentOrchestrator
from industry_graph_mcp.config import data_dir, load_config, reports_dir
from industry_graph_mcp.connectors import ConnectorRegistry
from industry_graph_mcp.connectors.document_parser import parse_local_file
from industry_graph_mcp.connectors.open_web import is_no_fetch_domain
from industry_graph_mcp.csv_export import export_scope_csv
from industry_graph_mcp.discovery.lexicon import build_query_plan, longtail_terms
from industry_graph_mcp.discovery.names import _is_regional_candidate, extract_company_names, mask_other_companies
from industry_graph_mcp.discovery.relevance import score_relevance
from industry_graph_mcp.discovery.scale import infer_company_scale
from industry_graph_mcp.geo_registry import parse_region_hierarchy
from industry_graph_mcp.graph.store import get_store
from industry_graph_mcp.report import (
    build_scenario_reports,
    compute_quantitative_metrics,
    fetch_macro_policy_context,
)
from industry_graph_mcp.steering.jobs import JobManager
from industry_graph_mcp.steering.scheduler import AutoRefreshScheduler
from industry_graph_mcp.taxonomy import classify_industry_strict
from industry_graph_mcp.training import (
    list_training_jobs,
    prepare_training_bundle,
    submit_cloud_finetune_job as _submit_cloud_finetune_impl,
)
from industry_graph_mcp.training.trajectory_export import export_trajectories

_PLAYBOOKS_DIR = Path(__file__).resolve().parent / "steering" / "playbooks"


def _read_playbook(filename: str) -> str:
    p = _PLAYBOOKS_DIR / filename
    if p.exists():
        return p.read_text(encoding="utf-8")
    return f"# Missing playbook: {filename}"


def create_mcp_server(host: str = "127.0.0.1", port: int = 8810) -> FastMCP:
    mcp = FastMCP(
        "industry-graph-mcp-v2",
        host=host,
        port=port,
        instructions=(
            "产图智鉴 IndustryGraph-Nexus v2.1（跨客户端高权威公网产业检索与多智能体图谱 MCP）。\n"
            "【标准操作手册】\n"
            "1. 检索前：先读取资源 `igraph://playbook/search` 或调用 `plan_search_queries` 获取结合历史 UCB1 收益的 7 通道计划。\n"
            "2. 分通道检索：使用 `web_search`（含 `site:`/`filetype:` 仅走 ddgs；宽泛长尾与工商摘要并发 so360+bing+ddgs）或调用 `discover_companies_nationwide`。\n"
            "3. 大规模调研（>40 查询或需全量中小微发现）：严禁长时间阻塞同步工具，请调用 `start_survey_job` 异步执行并用 `get_job_status` 查询进度。\n"
            "4. 合规与防绕过：凡返回 `no_fetch=true` 的商业征信或高防域名只可读取搜索摘要，禁止强抓正文；遇 403/412/429/验证码已自动熔断，需通过 `search_engine_health` 如实检查并报告。\n"
            "5. 文本抽取与核验：用 `extract_companies_from_text` 解析长正文/名录；用 `multi_agent_research_company` / `multi_agent_research_batch` 写入 Belnap {T,F,BOT,TOP} 证据账本，并自动挂载四级本体（一级 上游/中游/下游 → 二级 细分领域 → 三级 应用场景 → 四级 企业 → 关联实体）。\n"
            "6. 全流程收官与自动周期更新：调用 `generate_industry_insight_report`（或 `generate_scenario_report`）输出《产业深度洞察研报》、`industry_insight_pack.json`、4 张高清图及多社区星团看板；用 `configure_auto_refresh` 设置重爬周期（默认半个月/15天）；单源标 `BOT`、冲突标 `TOP`、规模/相关度标明“推断”，最后用 `record_search_feedback` 回写奖惩。"
        ),
    )

    registry = ConnectorRegistry()
    orchestrator = MultiAgentOrchestrator(connectors=registry)
    scheduler = AutoRefreshScheduler(orchestrator=orchestrator)
    job_manager = JobManager(orchestrator=orchestrator, scheduler=scheduler)
    scheduler.job_manager = job_manager

    _RO = ToolAnnotations(readOnlyHint=True, openWorldHint=False, idempotentHint=True, destructiveHint=False)
    _NET_RO = ToolAnnotations(readOnlyHint=True, openWorldHint=True, idempotentHint=False, destructiveHint=False)
    _WRITE = ToolAnnotations(readOnlyHint=False, openWorldHint=True, idempotentHint=False, destructiveHint=False)
    _LOCAL_W = ToolAnnotations(readOnlyHint=False, openWorldHint=False, idempotentHint=True, destructiveHint=False)

    # ------------------------------------------------------------------ #
    # Core & Legacy-Preserved Tools (13 original names preserved 100%)   #
    # ------------------------------------------------------------------ #

    @mcp.tool(title="健康检查与系统状态", annotations=_RO)
    def ping() -> dict[str, Any]:
        """Health check: version, graph backend, active connectors, and storage paths."""
        cfg = load_config()
        store = get_store()
        try:
            st = store.stats()
        finally:
            store.close()
        return {
            "ok": True,
            "version": __version__,
            "graph_backend": cfg.graph_backend,
            "stats": st,
            "connectors": registry.status_all(),
            "engine_health": registry.open_web.engine_health() if hasattr(registry.open_web, "engine_health") else {},
            "data_dir": str(data_dir()),
            "reports_dir": str(reports_dir()),
        }

    @mcp.tool(title="连接器状态清单", annotations=_RO)
    def list_connectors_status() -> list[dict[str, Any]]:
        """List active public search engines, local-table, and optional API connectors."""
        return registry.status_all()

    @mcp.tool(title="全国全行业企业发现", annotations=_NET_RO)
    async def discover_companies_nationwide(
        region: Annotated[str, Field(description="中国任意省、市或区县名称，例如 '深圳'、'江苏苏州工业园区'")],
        industry: Annotated[str, Field(description="目标产业/细分赛道，例如 '低空经济'、'养老'、'具身智能'")],
        max_companies: Annotated[int, Field(description="最大返回候选数量上限")] = 300,
        maximize: Annotated[bool, Field(description="是否开启多通道与区县下沉最大化召回")] = True,
        fetch_top_pages: Annotated[int, Field(description="深抓政府名录/协会名录页或PDF/XLS上限")] = 14,
        regional_only: Annotated[bool, Field(description="是否严格过滤非目标地区企业")] = True,
        mode: Annotated[str, Field(description="'smb'(默认7通道中小微高召回引擎) 或 'classic'(经典精简版)")] = "smb",
        query_budget: Annotated[int, Field(description="最大公网查询预算；大规模全量摸排请改用 start_survey_job")] = 40,
    ) -> dict[str, Any]:
        """Search & discover enterprise/policy leads (use `start_survey_job` for large budgets > 60)."""
        return await orchestrator.discover_nationwide(
            region=region,
            industry=industry,
            max_companies=max_companies,
            maximize=maximize,
            fetch_top_pages=fetch_top_pages,
            regional_only=regional_only,
            mode=mode,
            query_budget=query_budget,
        )

    @mcp.tool(title="单企四智能体深度背调", annotations=_WRITE)
    async def multi_agent_research_company(
        company_name: Annotated[str, Field(description="目标企业全称")],
        scope: Annotated[str, Field(description="图谱作用域标签，如 '深圳_低空经济'")] = "default",
        region: Annotated[str, Field(description="所属地域提示")] = "",
        industry: Annotated[str, Field(description="所属行业提示")] = "",
    ) -> dict[str, Any]:
        """Run 4 parallel agents (registry, business, tender/patent, risk) & persist Belnap ledger."""
        store = get_store()
        try:
            res = await orchestrator.research_company(
                company_name, region=region, industry=industry, store=store, scope=scope
            )
            res["csv"] = export_scope_csv(store, scope)
            return res
        finally:
            store.close()

    @mcp.tool(title="批量四智能体异步核验", annotations=_WRITE)
    async def multi_agent_research_batch(
        companies_json: Annotated[str, Field(description="JSON 字符串数组，例如 '[\"企业A\",\"企业B\"]'")],
        scope: Annotated[str, Field(description="图谱作用域标签")] = "default",
        region: Annotated[str, Field(description="所属地域提示")] = "",
        industry: Annotated[str, Field(description="所属行业提示")] = "",
        concurrency: Annotated[int, Field(description="异步并发上限（建议 4-6）")] = 4,
    ) -> dict[str, Any]:
        """Asynchronously corroborate a JSON list of company names with rate-limited concurrency."""
        names = [str(x).strip() for x in json.loads(companies_json or "[]") if str(x).strip()]
        if not region and "_" in scope:
            region, industry = scope.split("_", 1)
        store = get_store()
        try:
            res = await orchestrator.research_batch(
                names, region=region, industry=industry, scope=scope, store=store, concurrency=concurrency
            )
            res["csv"] = export_scope_csv(store, scope)
            return res
        finally:
            store.close()

    @mcp.tool(title="查询 Belnap 证据账本", annotations=_RO)
    def query_evidence_ledger(
        scope: Annotated[str, Field(description="图谱作用域")] = "",
        entity_id: Annotated[str, Field(description="精确企业全称，留空则查全库")] = "",
    ) -> dict[str, Any]:
        """Inspect field-level Belnap verdicts, competing TOP values, excerpts, and source URLs."""
        store = get_store()
        try:
            entries = store.query_evidence(entity_id=entity_id, scope=scope) if hasattr(store, "query_evidence") else []
            return {"count": len(entries), "entries": entries}
        finally:
            store.close()

    @mcp.tool(title="产业图谱定量指标计算", annotations=_RO)
    def graph_quantitative_metrics(
        scope: Annotated[str, Field(description="图谱作用域")]
    ) -> dict[str, Any]:
        """Compute HHI, CR3, spatial Gini, value-chain balance, and Belnap epistemic ratios."""
        store = get_store()
        try:
            return compute_quantitative_metrics(store, scope)
        finally:
            store.close()

    @mcp.tool(title="生成三端专报与产业洞察研报", annotations=_LOCAL_W)
    def generate_scenario_report(
        scope: Annotated[str, Field(description="图谱作用域")],
        scenario: Annotated[str, Field(description="tog | tob | academic | insight | all")] = "all",
        region: Annotated[str, Field(description="地域名称")] = "",
        industry: Annotated[str, Field(description="行业名称")] = "",
    ) -> dict[str, Any]:
        """Generate ToG / ToB / Academic / Industry Insight Markdown reports, PNG charts, and interactive HTML dashboard."""
        sc = scenario if scenario in ("tog", "tob", "academic", "insight", "all") else "all"
        store = get_store()
        try:
            return build_scenario_reports(store, scope=scope, scenario=sc, region=region, industry=industry)  # type: ignore[arg-type]
        finally:
            store.close()

    @mcp.tool(title="生成机构级产业深度洞察研报（全流程收官）", annotations=_WRITE)
    async def generate_industry_insight_report(
        scope: Annotated[str, Field(description="图谱作用域，如 '深圳_低空经济'")],
        region: Annotated[str, Field(description="地域名称（留空则从 scope 拆分）")] = "",
        industry: Annotated[str, Field(description="行业名称（留空则从 scope 拆分）")] = "",
        include_web_macro: Annotated[bool, Field(description="是否并发公网检索最新 .gov.cn 政策与智库研报摘要补充背景")] = True,
    ) -> dict[str, Any]:
        """Synthesize full 9-chapter Industry Insight Report + structured insight pack + 4 charts + HTML dashboard."""
        eff_region = region.strip()
        eff_industry = industry.strip()
        if (not eff_region or not eff_industry) and "_" in scope:
            p1, p2 = scope.split("_", 1)
            eff_region = eff_region or p1
            eff_industry = eff_industry or p2
        eff_region = eff_region or scope
        eff_industry = eff_industry or "产业"

        macro_ctx: list[dict[str, Any]] = []
        if include_web_macro:
            try:
                macro_ctx = await fetch_macro_policy_context(registry, eff_region, eff_industry, max_queries=3)
            except Exception:
                macro_ctx = []

        store = get_store()
        try:
            return build_scenario_reports(
                store,
                scope=scope,
                scenario="all",
                region=eff_region,
                industry=eff_industry,
                macro_context=macro_ctx,
            )
        finally:
            store.close()

    @mcp.tool(title="导入本地结构化底表", annotations=_LOCAL_W)
    def import_tabular_file(
        file_path: Annotated[str, Field(description="CSV/XLSX 本地文件路径")],
        scope: Annotated[str, Field(description="目标作用域")] = "default",
        name_column: Annotated[str, Field(description="企业名称列名")] = "企业名称",
    ) -> dict[str, Any]:
        """Load any user CSV/XLSX table into local connector & graph without fabricating missing fields."""
        rows = registry.local_tabular.load_file(file_path, name_column=name_column)
        store = get_store()
        try:
            for r in rows:
                tax = classify_industry_strict(r["name"], r)
                props = {**r, **{k: v for k, v in tax.items() if not r.get(k)}}
                store.upsert_node(r["name"], labels=["Company"], properties=props, scope=scope)
            return {"imported": len(rows), "scope": scope, "csv": export_scope_csv(store, scope)}
        finally:
            store.close()

    @mcp.tool(title="查询异构产业图谱节点", annotations=_RO)
    def graph_query(
        label: Annotated[str, Field(description="节点标签: Company | Industry | Region | Tender | Patent | RiskEvent")] = "",
        scope: Annotated[str, Field(description="图谱作用域")] = "",
        where_json: Annotated[str, Field(description="属性精确匹配 JSON")] = "{}",
        limit: Annotated[int, Field(description="返回条数上限")] = 50,
    ) -> dict[str, Any]:
        """Query heterogeneous graph nodes (Company, Industry, Region, Tender, Patent, RiskEvent)."""
        store = get_store()
        try:
            nodes = store.query_nodes(
                label=label or None,
                scope=scope or None,
                where=json.loads(where_json or "{}") or None,
                limit=limit,
            )
            return {"count": len(nodes), "nodes": nodes}
        finally:
            store.close()

    @mcp.tool(title="导出标准化企业台账 CSV", annotations=_LOCAL_W)
    def graph_export_csv(
        scope: Annotated[str, Field(description="图谱作用域")],
        include_epistemic: Annotated[bool, Field(description="是否附加四值态、规模推断与核验层级审计列")] = True,
    ) -> dict[str, Any]:
        """Export standardized 20-column Chinese CSV (plus Belnap epistemic & SMB audit columns)."""
        store = get_store()
        try:
            return export_scope_csv(store, scope, include_epistemic=include_epistemic)
        finally:
            store.close()

    @mcp.tool(title="生成/打开交互式产业驾驶舱", annotations=_LOCAL_W)
    def open_nexus_dashboard(
        scope: Annotated[str, Field(description="图谱作用域")],
        launch_browser: Annotated[bool, Field(description="是否尝试在本机浏览器打开 HTML")] = False,
    ) -> dict[str, Any]:
        """Build standalone ToG/ToB/Academic interactive HTML dashboard (optional browser open)."""
        store = get_store()
        try:
            res = build_scenario_reports(store, scope=scope, scenario="all")
        finally:
            store.close()
        if launch_browser:
            webbrowser.open(Path(res["dashboard_html"]).as_uri())
        return {"dashboard_html": res["dashboard_html"], "scope": scope}

    @mcp.tool(title="中国行政区划解析", annotations=_RO)
    def resolve_china_region(
        region: Annotated[str, Field(description="待解析的中国地名字符串")]
    ) -> dict[str, str]:
        """Resolve any Chinese province, city, or industrial park query into structured hierarchy."""
        return parse_region_hierarchy(region)

    # ------------------------------------------------------------------ #
    # New Search-Empowerment, Job-Control & Host-Steering MCP Tools      #
    # ------------------------------------------------------------------ #

    @mcp.tool(title="多引擎受控公网搜索", annotations=_NET_RO)
    async def web_search(
        query: Annotated[str, Field(description="检索关键词；包含 site: 或 filetype: 时会自动路由至 ddgs")],
        engines: Annotated[str, Field(description="auto | ddgs | bing | so360 | 逗号分隔引擎列表")] = "auto",
        num: Annotated[int, Field(description="每路引擎返回条数上限")] = 10,
        page: Annotated[int, Field(description="页码（>=1，主要用于 bing/so360 深度翻页）")] = 1,
    ) -> dict[str, Any]:
        """Search DDGS/Bing/360 with circuit-breaking, no_fetch markers, and host followup hints."""
        hits = await registry.open_web.search(query, num=num, engines=engines, page=page)
        rows = []
        extracted_preview: list[str] = []
        for h in hits:
            no_fetch = is_no_fetch_domain(h.url)
            for cname in extract_company_names(h.title, h.snippet, limit=20):
                if cname not in extracted_preview:
                    extracted_preview.append(cname)
            rows.append(
                {
                    "title": h.title,
                    "url": h.url,
                    "snippet": h.snippet,
                    "engine": h.engine,
                    "domain": h.domain,
                    "authority_type": h.authority_type,
                    "no_fetch": no_fetch,
                }
            )
        hints: list[str] = []
        if not rows:
            hints.append("本轮无命中：请检查 `search_engine_health` 是否熔断，或改用更细分的长尾产品词/去除过于严苛的限定词。")
        if "site:" in query.lower() and engines not in ("auto", "ddgs"):
            hints.append("提示：Bing 会忽略 site: 运算符，建议对 site:/filetype: 查询保持 engines='ddgs' 或 'auto'。")
        if any(r["no_fetch"] for r in rows):
            hints.append("提示：结果含 no_fetch=true 的商业征信域名，仅可利用标题与摘要，严禁对其调用 fetch_document。")
        if len(extracted_preview) >= 3:
            hints.append(f"本轮摘要已直接提取 {len(extracted_preview)} 家候选企业，可对核心新品词滚雪球或用 page=2 深挖。")
        return {
            "query": query,
            "engines_requested": engines,
            "page": page,
            "count": len(rows),
            "hits": rows,
            "extracted_company_preview": extracted_preview[:15],
            "followup_hints": hints,
        }

    @mcp.tool(title="合规文档与网页抓取", annotations=_NET_RO)
    async def fetch_document(
        url: Annotated[str, Field(description="目标网页、PDF、XLSX、XLS 或 DOCX 的 URL")],
        max_chars: Annotated[int, Field(description="最大返回字符数")] = 12000,
    ) -> dict[str, Any]:
        """Fetch & parse public HTML/PDF/XLSX/XLS/DOCX while obeying _NO_FETCH_DOMAINS and anti-bot guards."""
        doc = await registry.open_web.fetch(url, max_chars=max_chars)
        return {
            "url": doc.url,
            "title": doc.title,
            "status": doc.status,
            "strategy": doc.strategy,
            "error": doc.error,
            "content": doc.content,
            "char_count": len(doc.content or ""),
        }

    @mcp.tool(title="本地文档（PDF/Excel/Word）解析", annotations=_RO)
    def parse_local_document(
        path: Annotated[str, Field(description="本地 PDF / XLSX / XLS / DOCX / CSV / TXT 文件绝对路径")]
    ) -> dict[str, Any]:
        """Parse local PDF, Excel (.xlsx/.xls), Word (.docx), or CSV/TXT text & tables."""
        return parse_local_file(path)

    @mcp.tool(title="7通道检索规划器（融合UCB1收益）", annotations=_RO)
    def plan_search_queries(
        region: Annotated[str, Field(description="目标省市或园区")],
        industry: Annotated[str, Field(description="目标行业/赛道")],
        goal: Annotated[str, Field(description="smb_roster | due_diligence | policy")] = "smb_roster",
        budget: Annotated[int, Field(description="期望输出的查询条数预算")] = 40,
    ) -> dict[str, Any]:
        """Build a 7-channel SMB query plan informed by SearchPolicyMemory yields & operator rules."""
        geo = parse_region_hierarchy(region)
        g = goal if goal in ("smb_roster", "due_diligence", "policy") else "smb_roster"
        tasks = build_query_plan(geo, industry, budget=budget, policy_memory=orchestrator.policy_memory, goal=g)
        return {
            "region_resolved": geo,
            "industry": industry,
            "goal": g,
            "planned_count": len(tasks),
            "queries": [t.to_dict() for t in tasks],
        }

    @mcp.tool(title="正文企业实体、相关度与规模抽取", annotations=_RO)
    def extract_companies_from_text(
        text: Annotated[str, Field(description="网页正文、公示PDF文本或新闻长段落")],
        region: Annotated[str, Field(description="用于过滤外省杂质的地域名称，可留空")] = "",
        industry: Annotated[str, Field(description="用于相关度打分的行业名称，可留空")] = "",
    ) -> dict[str, Any]:
        """Extract normalized Chinese company names, relevance scores, and inferred scale cues."""
        geo = parse_region_hierarchy(region)
        loc = geo.get("search_prefix") or region
        prov = geo.get("province", "")
        names = extract_company_names(text, limit=500)
        terms = longtail_terms(industry) if industry else []
        out: list[dict[str, Any]] = []
        for cname in names:
            if loc and not _is_regional_candidate(cname, loc, prov, [text]):
                continue
            idx = text.find(cname)
            win = text[max(0, idx - 60) : idx + len(cname) + 80] if idx >= 0 else text
            masked_win = mask_other_companies(win, cname, city=loc, prov=prov)
            rel, sc, reasons = score_relevance(cname, [masked_win], terms, industry)
            scale = infer_company_scale(cname, [masked_win])
            out.append(
                {
                    "name": cname,
                    "relevance": rel,
                    "relevance_score": sc,
                    "relevance_reasons": reasons,
                    **scale,
                }
            )
        return {"count": len(out), "companies": out}

    @mcp.tool(title="启动异步全景调研后台任务", annotations=_WRITE)
    async def start_survey_job(
        region: Annotated[str, Field(description="中国任意省市区县")],
        industry: Annotated[str, Field(description="目标产业/细分赛道")],
        scope: Annotated[str, Field(description="输出作用域，留空则自动按 '<region>_<industry>' 命名")] = "",
        query_budget: Annotated[int, Field(description="7通道总查询预算（推荐 80-150）")] = 120,
        max_companies: Annotated[int, Field(description="发现实体上限")] = 1000,
        deep_top: Annotated[int, Field(description="挑选执行4智能体深度采集的优先实体数")] = 60,
        concurrency: Annotated[int, Field(description="并发数")] = 6,
    ) -> dict[str, Any]:
        """Launch long-running `survey_full` in background without blocking MCP tool calls."""
        return job_manager.start(
            region,
            industry,
            scope=scope,
            query_budget=query_budget,
            max_companies=max_companies,
            deep_top=deep_top,
            concurrency=concurrency,
        )

    @mcp.tool(title="查询后台调研任务进度", annotations=_RO)
    def get_job_status(
        job_id: Annotated[str, Field(description="`start_survey_job` 返回的任务 ID")]
    ) -> dict[str, Any]:
        """Inspect background survey progress, partial counts, outputs, or error details."""
        res = job_manager.get(job_id)
        if res is None:
            return {"ok": False, "error": f"Job not found: {job_id}"}
        return {"ok": True, **res}

    @mcp.tool(title="取消运行中的调研任务", annotations=_LOCAL_W)
    def cancel_job(
        job_id: Annotated[str, Field(description="待取消的后台任务 ID")]
    ) -> dict[str, Any]:
        """Cancel a queued or running background survey job."""
        return job_manager.cancel(job_id)

    @mcp.tool(title="列出历史与当前调研任务", annotations=_RO)
    def list_jobs(
        limit: Annotated[int, Field(description="返回最近任务数量上限")] = 20,
    ) -> dict[str, Any]:
        """List recent background survey jobs and their statuses."""
        items = job_manager.list(limit=limit)
        return {"count": len(items), "jobs": items}

    @mcp.tool(title="搜索引擎与域名熔断健康度", annotations=_RO)
    def search_engine_health() -> dict[str, Any]:
        """Inspect live EngineGuard circuit-breaker states across engines and domains."""
        return {
            "engines_and_domains": registry.open_web.engine_health()
            if hasattr(registry.open_web, "engine_health")
            else {}
        }

    @mcp.tool(title="回写检索策略反馈（UCB1在线学习）", annotations=_LOCAL_W)
    def record_search_feedback(
        query: Annotated[str, Field(description="执行的查询串")],
        channel: Annotated[str, Field(description="通道名，例如 product_longtail / gov_roster / tender")],
        useful: Annotated[bool, Field(description="本次查询是否对任务有实际贡献")],
        new_entities: Annotated[int, Field(description="本次新发现的真实有效实体数量")] = 0,
        note: Annotated[str, Field(description="主模型补充观察或失败原因")] = "",
        template_id: Annotated[str, Field(description="模板标识")] = "host_feedback",
        engine: Annotated[str, Field(description="所用搜索引擎")] = "auto",
    ) -> dict[str, Any]:
        """Feedback loop updating SearchPolicyMemory so future query plans adapt via UCB1."""
        arm = orchestrator.policy_memory.update(
            channel=channel or "general",
            template_id=template_id or "host_feedback",
            engine=engine or "auto",
            results=1 if useful else 0,
            new_candidates=max(0, int(new_entities)) if useful else 0,
            verified_T=1 if (useful and new_entities >= 3) else 0,
            blocked=0 if useful else 1,
            auto_save=True,
        )
        return {
            "ok": True,
            "query": query,
            "note": note,
            "updated_arm": {
                "channel": arm.channel,
                "template_id": arm.template_id,
                "engine": arm.engine,
                "tries": arm.tries,
                "new_candidates": arm.new_candidates,
                "mean_reward": round(arm.mean_reward(), 4),
            },
        }

    @mcp.tool(title="导出主模型检索微调轨迹数据集", annotations=_LOCAL_W)
    def export_retrieval_training_data(
        scope: Annotated[str, Field(description="筛选特定作用域，留空则导出全量可用轨迹")] = "",
        fmt: Annotated[str, Field(description="sft | dpo | rlvr | all")] = "all",
        out_dir: Annotated[str, Field(description="输出目录，留空则写至 data_dir()/training_data")] = "",
    ) -> dict[str, Any]:
        """Export real search query logs + Belnap verified entities into SFT/DPO/RLVR JSONL files."""
        chosen_fmt = fmt if fmt in ("sft", "dpo", "rlvr", "all") else "all"
        store = get_store()
        try:
            return export_trajectories(store=store, scope=scope, fmt=chosen_fmt, out_dir=out_dir)
        finally:
            store.close()

    @mcp.tool(title="生成宿主模型微调训练包（支持LoRA/GRPO/云端微调）", annotations=_LOCAL_W)
    def prepare_host_model_training(
        scope: Annotated[str, Field(description="筛选特定作用域轨迹，留空导出全库可用轨迹")] = "",
        target_backend: Annotated[
            str,
            Field(description="llamafactory_lora | unsloth_grpo | openai_ft | cloud_cn_ft"),
        ] = "llamafactory_lora",
        base_model: Annotated[str, Field(description="目标基座模型标识，如 Qwen/Qwen2.5-7B-Instruct 或 gpt-4o-mini-2024-07-18")] = "Qwen/Qwen2.5-7B-Instruct",
        tenant_id: Annotated[str, Field(description="多租户数据隔离标识，确保每家客户仅训自有数据")] = "default",
        lora_rank: Annotated[int, Field(description="LoRA 秩大小（常用 8/16/32）")] = 16,
        epochs: Annotated[int, Field(description="训练轮次")] = 3,
    ) -> dict[str, Any]:
        """Build a tenant-isolated runnable SFT/DPO/RLVR fine-tuning bundle for private or cloud host LLMs."""
        store = get_store()
        try:
            return prepare_training_bundle(
                store=store,
                scope=scope,
                target_backend=target_backend,
                base_model=base_model,
                tenant_id=tenant_id,
                lora_rank=lora_rank,
                epochs=epochs,
            )
        finally:
            store.close()

    @mcp.tool(title="提交云端微调作业（需显式授权与API Key）", annotations=_WRITE)
    def submit_cloud_finetune_job(
        bundle_dir: Annotated[str, Field(description="`prepare_host_model_training` 返回的 bundle_dir")],
        provider: Annotated[str, Field(description="openai_ft | cloud_cn_ft")] = "openai_ft",
        base_model: Annotated[str, Field(description="目标云端微调基座模型 ID")] = "gpt-4o-mini-2024-07-18",
        api_key_env: Annotated[str, Field(description="存放微调 API Key 的环境变量名")] = "OPENAI_API_KEY",
        base_url: Annotated[str, Field(description="可选自定义兼容 OpenAI Fine-Tuning API 基础地址")] = "",
        consent_confirmed: Annotated[bool, Field(description="客户是否显式授权上传自有轨迹至云端平台")] = False,
        dry_run: Annotated[bool, Field(description="True=仅做格式安全预检不发起真实扣费提交；False=正式提交")] = True,
    ) -> dict[str, Any]:
        """Validate or submit a fine-tuning bundle to an OpenAI-compatible Fine-Tuning API."""
        return _submit_cloud_finetune_impl(
            bundle_dir=bundle_dir,
            provider=provider,
            base_model=base_model,
            api_key_env=api_key_env,
            base_url=base_url,
            consent_confirmed=consent_confirmed,
            dry_run=dry_run,
        )

    @mcp.tool(title="查询宿主模型微调训练包历史记录", annotations=_RO)
    def list_host_training_jobs(
        tenant_id: Annotated[str, Field(description="租户隔离标识")] = "default",
        limit: Annotated[int, Field(description="返回条数上限")] = 20,
    ) -> dict[str, Any]:
        """List prepared fine-tuning bundles and cloud submission statuses for a tenant."""
        items = list_training_jobs(tenant_id=tenant_id, limit=limit)
        return {"tenant_id": tenant_id, "count": len(items), "jobs": items}

    @mcp.tool(title="设置或修改自动重爬周期（默认半个月/15天）", annotations=_LOCAL_W)
    def configure_auto_refresh(
        region: Annotated[str, Field(description="目标省市区县，如 '深圳'")],
        industry: Annotated[str, Field(description="目标行业，如 '低空经济'")],
        scope: Annotated[str, Field(description="作用域标签，留空自动按 '<region>_<industry>'")] = "",
        preset: Annotated[str, Field(description="可选预设: weekly(7天) | half_month(15天默认) | monthly(30天)")] = "",
        interval_days: Annotated[float | None, Field(description="自定义周期（天），未填且无 preset 时默认 15 天(半个月)")] = None,
        interval_hours: Annotated[float | None, Field(description="自定义周期（小时），优先于天数（需 >= 1 小时）")] = None,
        enabled: Annotated[bool, Field(description="是否启用自动重爬（False 表示暂停）")] = True,
        query_budget: Annotated[int, Field(description="每次重爬的查询预算")] = 120,
        deep_top: Annotated[int, Field(description="每次重爬执行4智能体深度核验的企业数上限")] = 60,
    ) -> dict[str, Any]:
        """Configure periodic auto-crawl schedule (defaults to 15 days / half-month when omitted)."""
        return scheduler.configure(
            region,
            industry,
            scope=scope,
            preset=preset or None,
            interval_days=interval_days,
            interval_hours=interval_hours,
            enabled=enabled,
            query_budget=query_budget,
            deep_top=deep_top,
        )

    @mcp.tool(title="查看自动重爬计划与下次更新时间", annotations=_RO)
    def get_auto_refresh_status(
        scope: Annotated[str, Field(description="指定作用域，留空则列出全部已配置自动更新计划")] = ""
    ) -> dict[str, Any]:
        """Inspect active auto-refresh crawl schedules, intervals, last run, and next run time."""
        if scope.strip():
            found = scheduler.get_schedule(scope.strip())
            if found is None:
                return {"found": False, "default_preview": scheduler.get_or_default_display(scope.strip())}
            return {"found": True, "schedule": found}
        items = scheduler.list_schedules()
        return {"count": len(items), "default_interval_days": 15.0, "schedules": items}

    @mcp.tool(title="立即检查或手动触发到期自动重爬", annotations=_WRITE)
    async def trigger_due_refreshes(
        force_scope: Annotated[str, Field(description="若指定则忽略到期时间立即触发该作用域重爬")] = ""
    ) -> dict[str, Any]:
        """Run all due auto-refresh schedules (or force-run a specific scope) via JobManager."""
        triggered = await scheduler.run_due_once(force_scope=force_scope.strip())
        return {"triggered_count": len(triggered), "triggered": triggered}

    @mcp.tool(title="移除自动重爬计划", annotations=_LOCAL_W)
    def remove_auto_refresh(
        scope: Annotated[str, Field(description="待移除的图谱作用域")]
    ) -> dict[str, Any]:
        """Remove a configured auto-refresh schedule."""
        return scheduler.remove_schedule(scope)

    # ------------------------------------------------------------------ #
    # Authoritative MCP Resources (Playbooks, Policies, Yields, Scopes)  #
    # ------------------------------------------------------------------ #

    @mcp.resource("igraph://playbook/search", title="主模型联网检索策略手册", mime_type="text/markdown")
    def res_search_playbook() -> str:
        return _read_playbook("search_playbook.md")

    @mcp.resource("igraph://playbook/smb-discovery", title="中小微企业高召回发现规范", mime_type="text/markdown")
    def res_smb_discovery() -> str:
        return _read_playbook("smb_discovery.md")

    @mcp.resource("igraph://playbook/due-diligence", title="单企深度背调规范", mime_type="text/markdown")
    def res_due_diligence() -> str:
        return _read_playbook("due_diligence.md")

    @mcp.resource("igraph://policy/source-compliance", title="公开信源合规与反爬断路规范", mime_type="text/markdown")
    def res_source_compliance() -> str:
        return _read_playbook("source_compliance.md")

    @mcp.resource("igraph://policy/report-honesty", title="调研报告与样本局限诚实规范", mime_type="text/markdown")
    def res_report_honesty() -> str:
        return _read_playbook("report_honesty.md")

    @mcp.resource("igraph://playbook/industry-research-report", title="机构级产业深度洞察研报撰写规范", mime_type="text/markdown")
    def res_industry_research_report() -> str:
        return _read_playbook("industry_research_report.md")

    @mcp.resource("igraph://policy/learned-yields", title="UCB1 检索策略历史收益表", mime_type="text/markdown")
    def res_learned_yields() -> str:
        return orchestrator.policy_memory.as_markdown()

    @mcp.resource("igraph://engines/health", title="公网引擎与域名熔断快照", mime_type="application/json")
    def res_engines_health() -> str:
        snap = registry.open_web.engine_health() if hasattr(registry.open_web, "engine_health") else {}
        return json.dumps(snap, ensure_ascii=False, indent=2)

    @mcp.resource("igraph://policy/refresh-schedules", title="自动重爬周期计划表", mime_type="application/json")
    def res_refresh_schedules() -> str:
        return json.dumps(
            {"default_interval_days": 15.0, "schedules": scheduler.list_schedules()},
            ensure_ascii=False,
            indent=2,
        )

    @mcp.resource("igraph://lexicon/{industry}", title="行业长尾拓展词库", mime_type="application/json")
    def res_industry_lexicon(industry: str) -> str:
        return json.dumps({"industry": industry, "longtail_terms": longtail_terms(industry)}, ensure_ascii=False, indent=2)

    @mcp.resource("igraph://scope/{scope}/summary", title="作用域图谱定量摘要", mime_type="application/json")
    def res_scope_summary(scope: str) -> str:
        store = get_store()
        try:
            q = compute_quantitative_metrics(store, scope)
            return json.dumps(q, ensure_ascii=False, indent=2)
        finally:
            store.close()

    # ------------------------------------------------------------------ #
    # Host-Steering Workflow Prompts (5 authoritative playbooks)         #
    # ------------------------------------------------------------------ #

    @mcp.prompt(title="中小微企业全量摸排工作流")
    def smb_roster_survey(region: str, industry: str) -> str:
        """Steer host LLM to execute 7-channel SMB discovery, Light/Deep verification & honest reporting."""
        return (
            f"请作为资深产业调研研究员，针对「{region} · {industry}」执行中小微企业全覆盖摸排：\n"
            "1. 先调用 `search_engine_health()` 与 `plan_search_queries(region, industry, goal='smb_roster', budget=80)` 查看引擎可用性与 7 通道计划（可同时读取 `igraph://playbook/smb-discovery`）。\n"
            "2. 若追求快速预览（≤40 条查询），调用 `discover_companies_nationwide(region, industry, mode='smb', query_budget=40)`；若追求全量深度摸排，立即调用 `start_survey_job(region, industry, query_budget=120, deep_top=60)` 并用 `get_job_status` 跟踪。\n"
            "3. 合规守则：绝不调用 `fetch_document` 抓取 qcc.com / tianyancha.com / aiqicha.baidu.com / creditchina.gov.cn；遇 412/429/验证码熔断立即跳过并如实记录。\n"
            "4. 停止准则：若手动增补检索连续两轮边际新增在地实企 < 5%，立即停止扩张，转入 `graph_quantitative_metrics` 与 `generate_scenario_report`。\n"
            "5. 输出规范：严格按 Belnap 四值汇报（区分为 T/F/BOT/TOP），明确标注规模（micro/small/medium/large/unknown）与行业相关度为“推断”并附 size_basis；最后调用 `record_search_feedback`。"
        )

    @mcp.prompt(title="单家企业多源交叉尽调工作流")
    def enterprise_due_diligence(company_name: str, region: str = "") -> str:
        """Steer host LLM through 4-agent company due diligence + Belnap TOP conflict inspection."""
        return (
            f"请对「{company_name}」（地域参考：{region or '未指定'}）执行严格的多源交叉尽调：\n"
            f"1. 读取 `igraph://playbook/due-diligence` 与 `igraph://policy/source-compliance`。\n"
            f"2. 调用 `multi_agent_research_company(company_name='{company_name}', region='{region}', scope='dd_{company_name[:12]}')` 启动四智能体采集并校验 GB 32100 信用代码。\n"
            "3. 若关键字段仍为 `BOT`，可围绕官网、中标公告与专利申请人补充 2–3 次 `web_search`（严禁抓取禁抓域名详情页）。\n"
            "4. 调用 `query_evidence_ledger` 审查每条字段的 Belnap 态：凡标 `TOP` 的矛盾声明必须同时列出各方原文与 URL；凡标 `F` 的风险必须核对实体共现摘录。"
        )

    @mcp.prompt(title="多源冲突（TOP）人工辅助裁决")
    def conflict_arbitration(scope: str) -> str:
        """Guide host LLM to inspect and arbitrate Belnap TOP contradictions with cited sources."""
        return (
            f"请针对作用域 `{scope}` 执行 Belnap `TOP` 冲突裁决：\n"
            f"1. 调用 `query_evidence_ledger(scope='{scope}')` 筛选所有 verdict=='TOP' 的记录。\n"
            "2. 对每条冲突，比对冲突双方的 `authority_type`（gov_registry > exchange_disclosure > company_official > web_search）与时间先后；不得擅自抹平差异。\n"
            "3. 必要时以具体企业+冲突字段发起 1 次针对性 `web_search` 核对官方公告原文。\n"
            "4. 输出《多源冲突仲裁清单》：保留双方原始摘录、URL、建议采信源及理由；如无法确认则维持 TOP 待人工现场核定。"
        )

    @mcp.prompt(title="区域产业政策与补贴梳理")
    def policy_landscape(region: str, industry: str) -> str:
        """Guide host LLM to map .gov.cn policies, subsidies, and recipient companies."""
        return (
            f"请梳理「{region} · {industry}」官方政策与补贴资助名单：\n"
            "1. 调用 `plan_search_queries(region, industry, goal='policy', budget=25)`。\n"
            "2. 使用 `web_search` 执行带 `site:gov.cn` 与 `filetype:pdf` 的查询（保持 engines='ddgs'，因 Bing 忽略 site:）。\n"
            "3. 对高价值政务文件 URL 调用 `fetch_document`（支持直接下载并解析百页以内 PDF/XLS/DOCX）。\n"
            "4. 调用 `extract_companies_from_text` 提取受资助中小微企业名单，并列出政策标题、发布日期线索、原文摘要与直达 URL。"
        )

    @mcp.prompt(title="学术/社科实证抽样框构建")
    def academic_sampling_frame(region: str, industry: str) -> str:
        """Steer academic researchers on reproducible sampling, HHI/Gini metrics & coverage bias disclosure."""
        return (
            f"请为社科/经管实证研究构建「{region} · {industry}」可复现抽样框：\n"
            "1. 阅读 `igraph://policy/report-honesty` 确保满足学术可复现底线。\n"
            "2. 调用 `start_survey_job` 运行 7 通道发现与双层核验，保存 `query_log.jsonl` 与全量 SQLite 账本。\n"
            "3. 调用 `graph_quantitative_metrics` 计算 HHI、CR3、空间基尼系数及四值可信分布，调用 `generate_scenario_report(scenario='academic')`。\n"
            "4. 必须如实报告：总样本规模、Light vs Deep 核验比例、核心 vs 相关比例、被熔断域名与搜索引擎限制造成的覆盖偏差（Coverage Bias）。"
        )

    @mcp.prompt(title="机构级产业深度洞察研报生成")
    def industry_insight_report(region: str, industry: str, audience: str = "comprehensive") -> str:
        """Guide host LLM to produce a CICC/McKinsey/iResearch/CCID-grade Industry Insight Report grounded in Belnap 4-value evidence."""
        scope_guess = f"{region}_{industry}"
        return (
            f"请为「{region} · {industry}」（受众视角：{audience}）输出机构级《产业深度洞察研报》：\n"
            "1. 先读取资源 `igraph://playbook/industry-research-report` 与 `igraph://policy/report-honesty`。\n"
            f"2. 调用 `generate_industry_insight_report(scope='{scope_guess}', region='{region}', industry='{industry}', include_web_macro=True)`，"
            "获取 `executive_takeaways`、`industry_insight_pack.json`、`REPORT_Industry_Insight_产业深度研报.md` 与 4 张实证图表路径。\n"
            "3. 基于生成的 `industry_insight_pack.json` 进行深层洞察二次升华：\n"
            "   - 开篇给出 4–5 条金字塔核心结论（必须引用 HHI、CR3、空间 Gini、上/中/下游占比与 BOT 比例）；\n"
            "   - 梳理宏观政策（仅引用实采 `.gov.cn` 与公开报告链接）、生命周期阶段、应用场景矩阵、区县集群功能分工；\n"
            "   - 围绕「驱动因 → 传导机制 → 本库实证 → 破局抓手」拆解痛点，并推演 2025–2026 趋势与分角色行动清单；\n"
            "4. 严格遵循零幻觉红线：不得编造未出现在账本或检索结果里的 TAM/CAGR 金额、企业资质或统计数字；并提示可在看板点击 `📑 产业深度研报` 查阅。"
        )

    return mcp


mcp = create_mcp_server()
