"""Verify _NO_FETCH_DOMAINS are strictly never fetched over the network."""

from __future__ import annotations

import asyncio
from pathlib import Path

from industry_graph_mcp.connectors.open_web import OpenWebConnector, is_no_fetch_domain


def test_no_fetch_domains_never_call_requests(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("INDUSTRY_GRAPH_MCP_HOME", str(tmp_path / "home"))

    def forbid_network(*args, **kwargs):
        raise AssertionError("Network must NEVER be called for _NO_FETCH_DOMAINS!")

    monkeypatch.setattr("requests.get", forbid_network)
    monkeypatch.setattr("requests.Session.get", forbid_network)

    conn = OpenWebConnector()
    for url in (
        "https://www.qcc.com/firm/12345.html",
        "https://www.tianyancha.com/company/999",
        "https://aiqicha.baidu.com/company_detail_888",
        "https://www.creditchina.gov.cn/xinyongxinxixiangqing/index.html",
        "https://zxgk.court.gov.cn/shixin/",
    ):
        assert is_no_fetch_domain(url) is True
        doc = asyncio.run(conn.fetch(url))
        assert doc.strategy == "skipped_policy"
        assert doc.status == 0
        assert doc.content == ""
