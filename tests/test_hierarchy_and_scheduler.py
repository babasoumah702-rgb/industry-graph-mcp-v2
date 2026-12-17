"""Offline tests for 4-level hierarchy tree builder, scenario classification & 15-day auto-refresh scheduler."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from industry_graph_mcp.graph.sqlite_store import SqliteStore
from industry_graph_mcp.graph.tree_builder import build_hierarchy_tree, ensure_hierarchy_in_store
from industry_graph_mcp.steering.scheduler import DEFAULT_REFRESH_INTERVAL_DAYS, AutoRefreshScheduler
from industry_graph_mcp.taxonomy import (
    UNVERIFIED_CHAIN_TIER,
    UNVERIFIED_SCENARIO,
    classify_application_scenario,
    normalize_chain_tier,
)


def test_normalize_chain_tier_and_application_scenario() -> None:
    assert normalize_chain_tier("上游核心部件") == "上游"
    assert normalize_chain_tier("中游制造") == "中游"
    assert normalize_chain_tier("下游运营服务") == "下游"
    assert normalize_chain_tier("支撑服务") == "下游"
    assert normalize_chain_tier("未核验环节(BOT)") == UNVERIFIED_CHAIN_TIER
    assert normalize_chain_tier("") == UNVERIFIED_CHAIN_TIER

    s1 = classify_application_scenario("深圳飞防科技公司", {"core_tech": "主营植保无人机与农业飞防服务"})
    assert s1["application_scenario"] == "农林植保"

    s2 = classify_application_scenario("深圳测绘企业", {"core_tech": "无人机倾斜摄影航拍与地理信息建模"})
    assert s2["application_scenario"] == "航拍测绘与地理信息"

    s3 = classify_application_scenario("深圳飞控科技有限公司", {"core_tech": "研发高精度飞控与电调模块"})
    assert s3["application_scenario"] == "飞控与动力核心配套"

    s_unknown = classify_application_scenario("深圳市通用实业有限公司", {})
    assert s_unknown["application_scenario"] == UNVERIFIED_SCENARIO


def test_four_level_hierarchy_builder_and_counts(tmp_path: Path) -> None:
    store = SqliteStore(tmp_path / "tree.db")
    try:
        scope = "深圳_低空经济"
        store.upsert_node(
            "深圳智航飞控有限公司",
            labels=["Company"],
            properties={
                "name": "深圳智航飞控有限公司",
                "industry_chain": "上游核心部件",
                "sub_industry": "关键元器件与核心部件",
                "core_tech": "研发飞控与导航芯片",
                "epistemic_overall": "T",
                "district": "南山区",
                "verified_field_count": 6,
            },
            scope=scope,
        )
        store.upsert_node(
            "区域_南山区",
            labels=["Region"],
            properties={"name": "南山区"},
            scope=scope,
        )
        store.add_relation("深圳智航飞控有限公司", "区域_南山区", "LOCATED_IN", {}, scope=scope)

        store.upsert_node(
            "深圳顺丰低空物流有限公司",
            labels=["Company"],
            properties={
                "name": "深圳顺丰低空物流有限公司",
                "industry_chain": "下游运营服务",
                "sub_industry": "低空运营与基础设施服务",
                "core_tech": "开展城市无人机即时物流配送",
                "epistemic_overall": "TOP",
            },
            scope=scope,
        )
        store.upsert_node(
            "专利_物流航线",
            labels=["Patent"],
            properties={"name": "低空物流配送航线调度专利"},
            scope=scope,
        )
        store.add_relation("深圳顺丰低空物流有限公司", "专利_物流航线", "HOLDS_PATENT", {}, scope=scope)

        store.upsert_node(
            "深圳未知实业有限公司",
            labels=["Company"],
            properties={
                "name": "深圳未知实业有限公司",
                "industry_chain": "未核验环节(BOT)",
                "sub_industry": "低空经济(待细分核验)",
                "epistemic_overall": "BOT",
            },
            scope=scope,
        )

        meta = ensure_hierarchy_in_store(store, scope=scope, region="深圳", industry="低空经济")
        assert meta["companies_linked"] == 3
        assert meta["scenarios_backfilled"] == 3

        g = store.export_graph(scope)
        tree = build_hierarchy_tree(g, scope=scope, region="深圳", industry="低空经济")
        assert tree["level"] == 0
        assert tree["company_count"] == 3
        assert tree["t_count"] == 1
        assert tree["top_count"] == 1
        assert tree["bot_count"] == 1

        l1_names = [c["name"] for c in tree["children"]]
        # Must explicitly start with 上游, 中游, 下游 (even though 中游 has 0 firms), plus BOT tier
        assert l1_names[:3] == ["上游", "中游", "下游"]
        assert UNVERIFIED_CHAIN_TIER in l1_names

        up_node = tree["children"][0]
        assert up_node["company_count"] == 1
        dom_node = up_node["children"][0]
        assert dom_node["kind"] == "Domain"
        scen_node = dom_node["children"][0]
        assert scen_node["kind"] == "ApplicationScenario"
        assert scen_node["name"] == "飞控与动力核心配套"
        comp_node = scen_node["children"][0]
        assert comp_node["kind"] == "Company"
        assert comp_node["name"] == "深圳智航飞控有限公司"
        assert any(e["kind"] == "Entity" and e["entity_type"] == "Region" for e in comp_node["children"])
    finally:
        store.close()


def test_auto_refresh_scheduler_default_half_month_and_custom(tmp_path: Path) -> None:
    sched_path = tmp_path / "refresh_schedules.json"
    sched = AutoRefreshScheduler(path=sched_path)

    # Default omitted interval MUST equal 15.0 days (half month)
    t0 = 1_700_000_000.0
    d1 = sched.configure("深圳", "低空经济", now=t0)
    assert DEFAULT_REFRESH_INTERVAL_DAYS == 15.0
    assert d1["interval_days"] == 15.0
    assert d1["preset"] == "half_month"
    assert d1["enabled"] is True
    assert d1["next_run_at"] == pytest.approx(t0 + 15.0 * 86400.0)
    assert "半个月" in d1["interval_label"]

    # Presets & custom intervals
    d_w = sched.configure("苏州", "机器人", preset="weekly", now=t0)
    assert d_w["interval_days"] == 7.0
    d_m = sched.configure("成都", "航空", preset="monthly", now=t0)
    assert d_m["interval_days"] == 30.0
    d_c = sched.configure("杭州", "人工智能", interval_days=10.5, now=t0)
    assert d_c["interval_days"] == 10.5
    assert d_c["preset"] == "custom"
    d_h = sched.configure("合肥", "新能源", interval_hours=12, now=t0)
    assert d_h["interval_days"] == 0.5

    # Reject invalid zero / negative / sub-hour inputs
    with pytest.raises(ValueError):
        sched.configure("北京", "芯片", interval_days=0)
    with pytest.raises(ValueError):
        sched.configure("北京", "芯片", interval_days=-3)
    with pytest.raises(ValueError):
        sched.configure("北京", "芯片", interval_hours=0.2)

    # Time progression check
    assert [r.scope for r in sched.due_schedules(now=t0 + 6 * 3600)] == []
    due_12h = [r.scope for r in sched.due_schedules(now=t0 + 12 * 3600 + 10)]
    assert due_12h == ["合肥_新能源"]

    # Reload persistence + run_due_once roll-forward
    sched2 = AutoRefreshScheduler(path=sched_path)
    out = asyncio.run(sched2.run_due_once(now=t0 + 12 * 3600 + 10))
    assert len(out) == 1 and out[0]["scope"] == "合肥_新能源"
    updated = sched2.get_schedule("合肥_新能源")
    assert updated is not None and updated["run_count"] == 1
    assert updated["next_run_at"] == pytest.approx((t0 + 12 * 3600 + 10) + 0.5 * 86400.0)


def test_build_hierarchy_tree_legacy_fallback_without_stored_tree() -> None:
    legacy_graph = {
        "nodes": [
            {
                "id": "深圳某通用公司",
                "labels": ["Company"],
                "properties": {"name": "深圳某通用公司", "sub_industry": "未核验细分(BOT)", "epistemic_overall": "BOT"},
            }
        ],
        "edges": [],
        "evidence_ledger": [],
    }
    tree = build_hierarchy_tree(legacy_graph, scope="深圳_测试", region="深圳", industry="测试")
    assert [c["name"] for c in tree["children"][:3]] == ["上游", "中游", "下游"]
    assert tree["company_count"] == 1
    assert tree["bot_count"] == 1


def test_refresh_cli_set_default_and_list(monkeypatch, tmp_path: Path) -> None:
    import json
    import os
    import subprocess
    import sys

    env = dict(os.environ)
    env["INDUSTRY_GRAPH_MCP_HOME"] = str(tmp_path / "cli_home")
    root = Path(__file__).resolve().parents[1]

    p_set = subprocess.run(
        [sys.executable, "-m", "industry_graph_mcp", "refresh", "--set", "--region", "苏州", "--industry", "低空经济"],
        env=env,
        cwd=str(root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    set_data = json.loads(p_set.stdout)
    assert set_data["ok"] is True
    assert set_data["schedule"]["interval_days"] == 15.0

    p_list = subprocess.run(
        [sys.executable, "-m", "industry_graph_mcp", "refresh", "--list"],
        env=env,
        cwd=str(root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    list_data = json.loads(p_list.stdout)
    assert list_data["default_interval_days"] == 15.0
    assert len(list_data["schedules"]) == 1


def test_dashboard_uses_directed_tree_graph_not_mindmap_cards(tmp_path: Path) -> None:
    from industry_graph_mcp.report import build_scenario_reports

    store = SqliteStore(tmp_path / "dash.db")
    try:
        store.upsert_node(
            "深圳测试飞控有限公司",
            labels=["Company"],
            properties={
                "name": "深圳测试飞控有限公司",
                "industry_chain": "上游核心部件",
                "sub_industry": "关键元器件与核心部件",
                "core_tech": "研发高精度飞控系统",
                "epistemic_overall": "T",
            },
            scope="深圳_低空经济",
        )
        rep = build_scenario_reports(store, scope="深圳_低空经济", scenario="all", region="深圳", industry="低空经济", out_dir=tmp_path / "out")
        html = Path(rep["dashboard_html"]).read_text(encoding="utf-8")
        assert "runForceLayout" in html
        assert "#58d1a8" in html
        assert 'circle class="core"' in html
        assert "shared::" in html
        assert 'rect class="box"' not in html
        assert Path(rep["charts"]["kg_snapshot"]).exists()
    finally:
        store.close()


