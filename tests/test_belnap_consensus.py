"""Tests for Belnap four-valued {T, F, BOT, TOP} cross-agent consensus."""

from __future__ import annotations

from industry_graph_mcp.consensus import EvidenceClaim, corroborate_company_claims, resolve_field_claims


def test_single_weak_source_stays_bot() -> None:
    v = resolve_field_claims(
        "registered_capital_wan",
        [
            EvidenceClaim(
                field_name="registered_capital_wan",
                value="5000",
                agent_id="agent_business_product",
                source_type="web_search",
                url="https://example.com/snippet",
            )
        ],
    )
    assert v.state == "BOT"
    assert v.canonical_value == "5000"


def test_dual_independent_agents_corroborate_to_true() -> None:
    v = resolve_field_claims(
        "registered_capital_wan",
        [
            EvidenceClaim(
                field_name="registered_capital_wan",
                value="5000",
                agent_id="agent_registry_gov",
                source_type="web_search",
                url="https://example.com/a",
            ),
            EvidenceClaim(
                field_name="registered_capital_wan",
                value="5000.00",
                agent_id="agent_business_product",
                source_type="company_official",
                url="https://company.cn/about",
            ),
        ],
    )
    assert v.state == "T"
    assert v.confidence > 0.70


def test_conflicting_sources_trigger_top_and_preserve_both() -> None:
    claims = [
        EvidenceClaim(
            field_name="registered_capital_wan",
            value="5000",
            agent_id="agent_registry_gov",
            source_type="gov_registry",
            url="https://suzhou.gov.cn/reg",
            excerpt="登记注册资本5000万元",
        ),
        EvidenceClaim(
            field_name="registered_capital_wan",
            value="12000",
            agent_id="agent_business_product",
            source_type="company_official",
            url="https://company.cn/intro",
            excerpt="官网宣称注册资本1.2亿元",
        ),
        EvidenceClaim(
            field_name="risk",
            value="失信被执行人",
            agent_id="agent_risk_compliance",
            source_type="judicial_public",
            url="https://creditchina.gov.cn/case1",
            polarity="RISK_ALERT",
        ),
    ]
    res = corroborate_company_claims("矛盾测试公司", claims)
    assert res.field_verdicts["registered_capital_wan"].state == "TOP"
    assert len(res.field_verdicts["registered_capital_wan"].competing_values) == 2
    assert res.field_verdicts["risk"].state == "F"
    # High-risk veto F takes safety precedence over TOP conflict at overall dossier level
    assert res.overall_state == "F"
