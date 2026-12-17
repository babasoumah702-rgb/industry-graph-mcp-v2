"""Tests for quantitative HHI/Gini metrics, 3-scenario reports, PNG charts & HTML dashboard."""

from __future__ import annotations

from pathlib import Path

from industry_graph_mcp.consensus import EvidenceClaim, corroborate_company_claims
from industry_graph_mcp.graph.sqlite_store import SqliteStore
from industry_graph_mcp.report import build_scenario_reports, compute_quantitative_metrics


def _seed_store(db: SqliteStore, scope: str) -> None:
    samples = [
        ("公司A", "T", "苏州工业园区", "低空经济与无人机", "中游制造", ""),
        ("公司B", "T", "苏州工业园区", "关键元器件与核心部件", "上游核心部件", ""),
        ("公司C", "TOP", "高新区", "低空运营与基础设施服务", "下游运营服务", ""),
        ("公司D", "F", "高新区", "关键元器件与核心部件", "上游核心部件", "失信被执行人"),
        ("公司E", "BOT", "", "未核验细分(BOT)", "未核验环节(BOT)", ""),
    ]
    for name, st, dist, sub, chain, risk in samples:
        claims = [EvidenceClaim(field_name="sub_industry", value=sub, agent_id="agent_1", source_type="gov_registry" if st != "BOT" else "web_search")]
        if dist:
            claims.append(EvidenceClaim(field_name="district", value=dist, agent_id="agent_1", source_type="gov_registry"))
        claims.append(EvidenceClaim(field_name="industry_chain", value=chain, agent_id="agent_1", source_type="gov_registry"))
        if st == "T":
            claims.append(EvidenceClaim(field_name="sub_industry", value=sub, agent_id="agent_2", source_type="company_official"))
            claims.append(EvidenceClaim(field_name="legal_person", value=f"{name}法人", agent_id="agent_1", source_type="gov_registry"))
            claims.append(EvidenceClaim(field_name="legal_person", value=f"{name}法人", agent_id="agent_2", source_type="company_official"))
        if st == "TOP":
            claims.append(EvidenceClaim(field_name="registered_capital_wan", value="5000", agent_id="agent_1", source_type="gov_registry"))
            claims.append(EvidenceClaim(field_name="registered_capital_wan", value="9000", agent_id="agent_2", source_type="company_official"))
        if risk:
            claims.append(EvidenceClaim(field_name="risk", value=risk, agent_id="agent_risk", source_type="judicial_public", polarity="RISK_ALERT"))
        res = corroborate_company_claims(name, claims)
        db.upsert_node(name, labels=["Company"], properties=res.verified_properties, scope=scope)
        db.record_consensus_ledger(scope, res)
        if dist:
            db.add_relation(name, f"区域_{dist}", "LOCATED_IN", scope=scope)


def test_quantitative_and_three_scenario_outputs(tmp_path: Path) -> None:
    db = SqliteStore(tmp_path / "quant.db")
    try:
        scope = "苏州_低空经济"
        _seed_store(db, scope)
        q = compute_quantitative_metrics(db, scope)
        assert q["summary"]["total_companies"] == 5
        assert q["concentration"]["sub_industry_hhi"] > 0
        assert 0.0 <= q["concentration"]["spatial_gini"] <= 1.0
        assert len(q["conflict_alerts"]) == 1
        assert len(q["risk_alerts"]) == 1
        assert "application_scenario" in q["distributions"]
        assert "founding_cohorts" in q["distributions"]
        assert "size_class" in q["distributions"]
        assert len(q.get("district_profiles") or []) >= 1

        out = build_scenario_reports(db, scope=scope, scenario="all", out_dir=tmp_path / "reports")
        assert set(out["reports"].keys()) == {"tog", "tob", "academic", "insight"}
        for p in out["reports"].values():
            assert Path(p).exists() and len(Path(p).read_text(encoding="utf-8")) > 400
        insight_md = Path(out["reports"]["insight"]).read_text(encoding="utf-8")
        for sec_hdr in ("第零章", "第一章", "第二章", "第三章", "第四章", "第五章", "第六章", "第七章", "第八章"):
            assert sec_hdr in insight_md
        pack_path = Path(out["insight_pack_json"])
        assert pack_path.exists()
        assert "scenario_and_lifecycle" in out["charts"]
        assert Path(out["charts"]["scenario_and_lifecycle"]).name == "fig4_scenario_and_lifecycle.png"
        for cp in out["charts"].values():
            assert Path(cp).exists() and Path(cp).stat().st_size > 10000
        dash = Path(out["dashboard_html"])
        assert dash.exists()
        html_txt = dash.read_text(encoding="utf-8")
        assert "/*__EMBEDDED_PAYLOAD__*/" not in html_txt
        assert "公司C" in html_txt and "ToG" in html_txt and "ToB" in html_txt
        assert "📑 产业深度研报" in html_txt and "openInsightModal" in html_txt
    finally:
        db.close()
