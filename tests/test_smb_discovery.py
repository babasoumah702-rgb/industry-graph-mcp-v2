"""Offline tests for 7-channel SMB discovery, canonical alias merge, exclusion & scale inference."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from industry_graph_mcp.connectors.base import ConnectorStatus, DataConnector, PageDocument, SearchHit
from industry_graph_mcp.connectors.local_tabular import LocalTabularConnector
from industry_graph_mcp.discovery.lexicon import expand_lexicon_from_corpus
from industry_graph_mcp.discovery.smb_engine import SmbDiscoveryEngine


class FakeOpenWeb(DataConnector):
    name = "open_web"

    def status(self) -> ConnectorStatus:
        return ConnectorStatus(name="open_web", kind="public_web", configured=True, active=True, description="fake")

    async def search(self, query: str, num: int = 10, **kwargs: Any) -> list[SearchHit]:
        if "专精特新" in query or "site:gov.cn" in query:
            return [
                SearchHit(
                    title="深圳市工信局专精特新名单",
                    url="https://www.sz.gov.cn/zjtx.html",
                    snippet="名单包含：深圳市极光飞控科技有限公司、招商银行股份有限公司",
                    query=query,
                    authority_type="gov_registry",
                    engine="ddgs",
                    domain="sz.gov.cn",
                )
            ]
        if "成立日期" in query:
            return [
                SearchHit(
                    title="极光飞控科技有限公司 - 工商信息",
                    url="https://www.qcc.com/firm/1.html",
                    snippet="极光飞控科技有限公司 成立日期：2023-05-12 注册资本：120万元人民币 小微企业 参保人数 9人",
                    query=query,
                    engine="so360",
                    domain="qcc.com",
                )
            ]
        if "招聘" in query:
            return [
                SearchHit(
                    title="深圳市智航云台电子有限公司招聘",
                    url="https://jobs.example.com/1",
                    snippet="深圳市智航云台电子有限公司 专注无人机云台电机电调研发 员工人数15人",
                    query=query,
                    engine="bing",
                    domain="jobs.example.com",
                )
            ]
        return [
            SearchHit(
                title=f"结果: {query}",
                url="https://example.com/list",
                snippet="深圳星翼植保无人机有限公司 主营植保无人机及飞控系统",
                query=query,
                engine="so360",
                domain="example.com",
            )
        ]

    async def fetch(self, url: str, max_chars: int = 10000) -> PageDocument:
        return PageDocument(url=url, title="", content="", status=200)


class _DummyRegistry:
    def __init__(self) -> None:
        self.open_web = FakeOpenWeb()
        self.local_tabular = LocalTabularConnector()
        self.enterprise_api = FakeOpenWeb()
        self.enterprise_api._active = False  # type: ignore[attr-defined]
        self.enterprise_api.status = lambda: ConnectorStatus("api", "api", False, False, "")  # type: ignore[method-assign]


def test_smb_engine_channels_alias_exclusion_scale_and_snowball(tmp_path: Path) -> None:
    engine = SmbDiscoveryEngine(_DummyRegistry())
    res = asyncio.run(
        engine.run(
            "深圳",
            "低空经济",
            query_budget=25,
            max_companies=100,
            snowball_rounds=1,
            fetch_docs=2,
            log_dir=tmp_path / "logs",
        )
    )

    names = [c["name"] for c in res["companies"]]
    # Alias merged: 深圳市极光飞控科技有限公司 + 极光飞控科技有限公司 -> 1 canonical entry
    jg_matches = [c for c in res["companies"] if "极光飞控" in c["name"]]
    assert len(jg_matches) == 1
    assert jg_matches[0]["size_class"] == "micro"
    assert jg_matches[0]["size_basis"] == "employees"

    # Bank excluded by relevance gate
    bank = [c for c in res["companies"] if "招商银行" in c["name"]]
    assert len(bank) == 1 and bank[0]["relevance"] == "excluded"

    # Multi-channel stats recorded & query_log.jsonl written
    assert len(res["channel_stats"]) >= 4
    assert Path(res["query_log_path"]).exists()

    # Lexicon corpus snowball extraction
    extra = expand_lexicon_from_corpus(
        ["深圳市天巡农业无人机有限公司", "深圳云舟测绘无人机科技有限公司"],
        ["无人机"],
        exclude={"无人机"},
    )
    assert any("农业" in t or "测绘" in t for t in extra)
