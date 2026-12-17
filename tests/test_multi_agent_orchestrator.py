"""End-to-end tests for 4-agent async orchestrator + heterogeneous KG + evidence ledger."""

from __future__ import annotations

import asyncio
from pathlib import Path

from industry_graph_mcp.agents import MultiAgentOrchestrator
from industry_graph_mcp.connectors import ConnectorRegistry, LocalTabularConnector
from industry_graph_mcp.connectors.base import ConnectorStatus, DataConnector, PageDocument, SearchHit
from industry_graph_mcp.graph.sqlite_store import SqliteStore


class _MockOpenWeb(DataConnector):
    name = "mock_open_web"

    def status(self) -> ConnectorStatus:
        return ConnectorStatus(name=self.name, kind="mock", configured=True, active=True, description="mock web")

    async def search(self, query: str, num: int = 10) -> list[SearchHit]:
        if "苏州翼航" in query and "中标" in query:
            return [
                SearchHit(
                    title="苏州翼航无人机中标政务巡检采购公告",
                    url="https://chinabidding.gov.cn/bid/101",
                    snippet="苏州翼航无人机科技有限公司中标苏州工业园区巡检系统，累计发明专利28项，专精特新中小企业。",
                    query=query,
                    authority_type="gov_registry",
                )
            ]
        if "姑苏飞控" in query and ("失信" in query or "信用" in query):
            return [
                SearchHit(
                    title="信用中国风险公示",
                    url="https://creditchina.gov.cn/risk/202",
                    snippet="姑苏飞控芯片有限公司因未按期履约被列入失信被执行人名单。",
                    query=query,
                    authority_type="judicial_public",
                )
            ]
        if "苏州翼航" in query and "注册资本" in query:
            return [
                SearchHit(
                    title="企业登记公示",
                    url="https://js.gsxt.gov.cn/yh",
                    snippet="苏州翼航无人机科技有限公司 法定代表人：陈航 成立日期：2020-05-18 注册资本：5000万人民币 注册地址：苏州工业园区星湖街328号",
                    query=query,
                    authority_type="gov_registry",
                )
            ]
        if "苏州翼航" in query and "官网" in query:
            return [
                SearchHit(
                    title="苏州翼航无人机官网",
                    url="https://yihang.example.cn/about",
                    snippet="法人：陈航 注册资本：8000万\n主营工业无人机及eVTOL整机研发制造，苏州工业园区星湖街328号。",
                    query=query,
                    authority_type="company_official",
                )
            ]
        if "重点企业" in query or "产业链" in query or "专精特新" in query:
            return [
                SearchHit(
                    title="苏州低空经济重点企业名录",
                    url="https://suzhou.gov.cn/lowalt-list",
                    snippet="入选企业包括苏州翼航无人机科技有限公司、姑苏飞控芯片有限公司、江南通航运营服务有限公司。",
                    query=query,
                    authority_type="gov_registry",
                )
            ]
        return []

    async def fetch(self, url: str, max_chars: int = 10000) -> PageDocument:
        return PageDocument(url=url, title="", content="", status=200)


def test_multi_agent_discovery_and_corroboration(tmp_path: Path) -> None:
    async def _run() -> None:
        tab = LocalTabularConnector()
        tab.load_csv_text(
            "企业名称,核心技术/产品/服务,所属区县\n"
            "苏州翼航无人机科技有限公司,主营工业无人机与eVTOL整机研发制造,苏州工业园区\n"
            "姑苏飞控芯片有限公司,主营无人机飞控芯片与传感器研发,高新区\n"
        )
        reg = ConnectorRegistry(open_web=_MockOpenWeb(), local_tabular=tab)
        orch = MultiAgentOrchestrator(connectors=reg)

        disc = await orch.discover_nationwide("江苏苏州", "低空经济", max_companies=20)
        names = [c["name"] for c in disc["companies"]]
        assert "苏州翼航无人机科技有限公司" in names
        assert "姑苏飞控芯片有限公司" in names

        db = SqliteStore(tmp_path / "test_v2.db")
        try:
            batch = await orch.research_batch(names, region="苏州", industry="低空经济", scope="苏州_低空经济", store=db)
            assert batch["processed"] == len(names)

            # 苏州翼航 has conflicting capital (5000 gov vs 8000 official) -> TOP, plus Tender WON_TENDER edge
            yh_ledger = db.query_evidence("苏州翼航无人机科技有限公司", scope="苏州_低空经济")
            cap_row = next(r for r in yh_ledger if r["field_name"] == "registered_capital_wan")
            assert cap_row["epistemic_state"] == "TOP"
            assert len(cap_row["competing_values"]) >= 2

            tenders = db.query_relations(source_id="苏州翼航无人机科技有限公司", rel_type="WON_TENDER", scope="苏州_低空经济")
            assert len(tenders) >= 1

            # 姑苏飞控 has court enforcement -> F + HAS_RISK edge
            gs_node = db.get_node("姑苏飞控芯片有限公司", scope="苏州_低空经济")
            assert gs_node and gs_node["properties"]["epistemic_overall"] == "F"
            risks = db.query_relations(source_id="姑苏飞控芯片有限公司", rel_type="HAS_RISK", scope="苏州_低空经济")
            assert len(risks) >= 1

            # 江南通航 had no core_tech evidence -> stays BOT
            jn_node = db.get_node("江南通航运营服务有限公司", scope="苏州_低空经济")
            assert jn_node and jn_node["properties"]["epistemic_overall"] == "BOT"
        finally:
            db.close()

    asyncio.run(_run())
