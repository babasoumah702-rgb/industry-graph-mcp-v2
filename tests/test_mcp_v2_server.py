"""Tests for dual-transport MCP v2 server tool registry and tool execution."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from industry_graph_mcp.mcp_server import create_mcp_server


def test_mcp_server_tools_and_calls(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("INDUSTRY_GRAPH_MCP_HOME", str(tmp_path / "mcp_home"))
    server = create_mcp_server(host="127.0.0.1", port=8899)

    async def _run() -> None:
        tools = await server.list_tools()
        names = {t.name for t in tools}
        for req in (
            "ping",
            "list_connectors_status",
            "discover_companies_nationwide",
            "multi_agent_research_company",
            "multi_agent_research_batch",
            "query_evidence_ledger",
            "graph_quantitative_metrics",
            "generate_scenario_report",
            "import_tabular_file",
            "graph_query",
            "graph_export_csv",
            "open_nexus_dashboard",
            "resolve_china_region",
            "web_search",
            "fetch_document",
            "parse_local_document",
            "plan_search_queries",
            "extract_companies_from_text",
            "start_survey_job",
            "get_job_status",
            "cancel_job",
            "list_jobs",
            "search_engine_health",
            "record_search_feedback",
            "export_retrieval_training_data",
            "configure_auto_refresh",
            "get_auto_refresh_status",
            "trigger_due_refreshes",
            "remove_auto_refresh",
            "generate_industry_insight_report",
            "prepare_host_model_training",
            "submit_cloud_finetune_job",
            "list_host_training_jobs",
        ):
            assert req in names, f"Missing MCP tool: {req}"

        ws_tool = next(t for t in tools if t.name == "web_search")
        assert ws_tool.annotations is not None
        assert ws_tool.annotations.readOnlyHint is True

        prompts = await server.list_prompts()
        prompt_names = {p.name for p in prompts}
        for pn in (
            "smb_roster_survey",
            "enterprise_due_diligence",
            "conflict_arbitration",
            "policy_landscape",
            "academic_sampling_frame",
            "industry_insight_report",
        ):
            assert pn in prompt_names, f"Missing prompt: {pn}"
        got_p = await server.get_prompt("smb_roster_survey", {"region": "深圳", "industry": "低空经济"})
        assert got_p.messages and "深圳" in str(got_p.messages[0].content)

        resources = await server.list_resources()
        res_uris = {str(r.uri) for r in resources}
        for ruri in (
            "igraph://playbook/search",
            "igraph://playbook/smb-discovery",
            "igraph://playbook/due-diligence",
            "igraph://policy/source-compliance",
            "igraph://policy/report-honesty",
            "igraph://policy/learned-yields",
            "igraph://engines/health",
            "igraph://policy/refresh-schedules",
            "igraph://playbook/industry-research-report",
        ):
            assert ruri in res_uris, f"Missing resource: {ruri}"

        templates = await server.list_resource_templates()
        tmpl_uris = {str(t.uriTemplate) for t in templates}
        assert "igraph://lexicon/{industry}" in tmpl_uris
        assert "igraph://scope/{scope}/summary" in tmpl_uris

        read_res = await server.read_resource("igraph://playbook/search")
        assert read_res and "Search Playbook" in str(read_res[0].content)

        _, ping_res = await server.call_tool("ping", {})
        assert ping_res["ok"] is True
        assert ping_res["version"] == "2.1.0"

        _, reg_res = await server.call_tool("resolve_china_region", {"region": "四川成都高新区"})
        assert reg_res["province"] == "四川省"

        # Seed via tabular CSV import tool and run metrics + scenario reports
        csv_file = tmp_path / "sample.csv"
        csv_file.write_text(
            "企业名称,所属区县,核心技术/产品/服务\n示例低空企业,苏州工业园区,主营工业无人机研发\n",
            encoding="utf-8-sig",
        )
        _, imp_res = await server.call_tool(
            "import_tabular_file",
            {"file_path": str(csv_file), "scope": "苏州_低空经济"},
        )
        assert imp_res["imported"] == 1

        _, q_res = await server.call_tool("graph_quantitative_metrics", {"scope": "苏州_低空经济"})
        assert q_res["summary"]["total_companies"] == 1

        _, dash_res = await server.call_tool("open_nexus_dashboard", {"scope": "苏州_低空经济", "launch_browser": False})
        assert Path(dash_res["dashboard_html"]).exists()

        _, ref_res = await server.call_tool("configure_auto_refresh", {"region": "深圳", "industry": "低空经济"})
        assert ref_res["interval_days"] == 15.0
        assert ref_res["preset"] == "half_month"
        _, st_res = await server.call_tool("get_auto_refresh_status", {"scope": "深圳_低空经济"})
        assert st_res["found"] is True
        assert st_res["schedule"]["interval_days"] == 15.0

        _, ins_res = await server.call_tool(
            "generate_industry_insight_report",
            {"scope": "苏州_低空经济", "include_web_macro": False},
        )
        assert Path(ins_res["reports"]["insight"]).exists()
        assert Path(ins_res["insight_pack_json"]).exists()
        assert len(ins_res["executive_takeaways"]) >= 4

        _, prep_res = await server.call_tool(
            "prepare_host_model_training",
            {"scope": "苏州_低空经济", "target_backend": "llamafactory_lora", "tenant_id": "mcp_test"},
        )
        assert prep_res["ok"] is True
        assert Path(prep_res["manifest_path"]).exists()
        _, jobs_res = await server.call_tool("list_host_training_jobs", {"tenant_id": "mcp_test"})
        assert jobs_res["count"] >= 1

    asyncio.run(_run())
