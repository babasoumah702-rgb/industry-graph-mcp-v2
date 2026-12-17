"""Offline tests for EngineGuard circuit breaking, HTML fixtures (360/Bing), and operator routing."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

from industry_graph_mcp.connectors.engines import (
    EngineGuard,
    parse_bing_html,
    parse_so360_html,
    search_bing,
    search_so360,
)
from industry_graph_mcp.connectors.open_web import OpenWebConnector

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_engine_guard_trips_on_captcha_and_412(monkeypatch) -> None:
    guard = EngineGuard(cooldown_seconds=900.0)
    monkeypatch.setattr("industry_graph_mcp.connectors.engines.ENGINE_MIN_INTERVALS", {"bing": 0.0, "so360": 0.0, "ddgs": 0.0})

    def fake_captcha_get(*args, **kwargs):
        return SimpleNamespace(status_code=200, url="https://www.baidu.com/pages/ds_svcp.html", text="安全验证")

    monkeypatch.setattr("requests.get", fake_captcha_get)
    rows = search_bing("测试查询", guard=guard)
    assert rows == []
    assert guard.is_open("bing") is True
    assert guard.snapshot()["bing"]["reason"] == "captcha_redirect"

    def fake_412_get(*args, **kwargs):
        return SimpleNamespace(status_code=412, url="https://www.so.com/s?q=test", text="")

    monkeypatch.setattr("requests.get", fake_412_get)
    rows_360 = search_so360("测试查询", guard=guard)
    assert rows_360 == []
    assert guard.is_open("so360") is True
    assert guard.snapshot()["so360"]["reason"] == "http_412"


def test_parse_real_so360_and_bing_fixtures() -> None:
    so_html = (FIXTURES / "so360_sample.html").read_text(encoding="utf-8")
    rows_360 = parse_so360_html(so_html, num=10, query="深圳 无人机 有限公司")
    assert len(rows_360) >= 3
    assert all(r["engine"] == "so360" for r in rows_360)
    assert any("恒利无人机" in r["title"] and r["url"].startswith("https://shuidi.cn/") for r in rows_360)

    bing_html = (FIXTURES / "bing_sample.html").read_text(encoding="utf-8")
    rows_bing = parse_bing_html(bing_html, num=10)
    assert len(rows_bing) == 4
    assert all(r["engine"] == "bing" for r in rows_bing)
    assert rows_bing[0]["domain"] == "baike.baidu.com"


def test_site_and_filetype_route_only_ddgs(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("INDUSTRY_GRAPH_MCP_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("BOCHA_API_KEY", raising=False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)

    called: list[str] = []

    def fake_ddgs(q, num, *, guard):
        called.append("ddgs")
        return [{"title": "公示名单", "url": "https://www.sz.gov.cn/a.pdf", "snippet": "深圳市某某企业有限公司", "engine": "ddgs", "domain": "sz.gov.cn"}]

    def fail_if_called(*args, **kwargs):
        raise AssertionError("Bing and 360 must NOT be invoked for site:/filetype: queries!")

    monkeypatch.setattr("industry_graph_mcp.connectors.open_web.search_ddgs", fake_ddgs)
    monkeypatch.setattr("industry_graph_mcp.connectors.open_web.search_bing", fail_if_called)
    monkeypatch.setattr("industry_graph_mcp.connectors.open_web.search_so360", fail_if_called)

    conn = OpenWebConnector()
    hits = asyncio.run(conn.search("site:gov.cn 深圳 专精特新 名单 filetype:pdf"))
    assert called == ["ddgs"]
    assert len(hits) == 1
    assert hits[0].engine == "ddgs"
