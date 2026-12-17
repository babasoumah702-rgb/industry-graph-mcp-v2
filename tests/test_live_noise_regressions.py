"""Regression tests covering all 6 real-internet noise & false-positive bugs."""

from __future__ import annotations

from industry_graph_mcp.agents.common import extract_claims_from_blob, extract_risk_claims_from_blob, hit_mentions_company
from industry_graph_mcp.agents.orchestrator import _is_regional_candidate, extract_company_names
from industry_graph_mcp.consensus.belnap_verifier import EvidenceClaim, resolve_field_claims
from industry_graph_mcp.geo_registry import extract_district
from industry_graph_mcp.validators import normalize_phone


def test_uscc_middle_digits_never_spoof_phone() -> None:
    # 91440300319549708P contains 14403003195 at index 1..12
    blob = "深圳市高巨创新科技开发有限公司 统一社会信用代码：91440300319549708P 成立于2014-10-25"
    claims = extract_claims_from_blob(
        "深圳市高巨创新科技开发有限公司",
        blob,
        agent_id="agent_registry_gov",
        source_type="web_search",
        url="https://aiqicha.baidu.com/123",
        region="深圳",
        industry="低空经济",
    )
    phones = [c.value for c in claims if c.field_name == "phone"]
    assert phones == []
    assert normalize_phone("统一社会信用代码：91440300319549708P") == (False, "")
    assert normalize_phone("联系电话：0755-83051495") == (True, "0755-83051495")


def test_legal_person_strips_wei_and_rejects_boilerplate() -> None:
    blob1 = "深圳市天鹰装备科技有限公司，法定代表人为谢建立，注册资本413.456万元。"
    c1 = extract_claims_from_blob("深圳市天鹰装备科技有限公司", blob1, agent_id="a1", source_type="web_search", url="https://baike.baidu.com/1")
    assert [c.value for c in c1 if c.field_name == "legal_person"] == ["谢建立"]

    blob2 = "法定代表人：等企业信用信息查询"
    c2 = extract_claims_from_blob("深圳市智莱科技股份有限公司", blob2, agent_id="a1", source_type="web_search", url="https://qcc.com/1")
    assert [c.value for c in c2 if c.field_name == "legal_person"] == []


def test_risk_agent_never_false_positives_on_court_homepage() -> None:
    claims, ents = extract_risk_claims_from_blob(
        "丰翼科技(深圳)有限公司",
        "全国法院失信被执行人名单信息公布与查询 全国法院失信被执行人信息公布与查询使用",
        agent_id="agent_risk_compliance",
        source_type="judicial_public",
        url="https://zxgk.court.gov.cn/shixin/",
    )
    assert claims == [] and ents == []

    # Rejects directory menu SEO blurb listing all risk types together
    claims2, _ = extract_risk_claims_from_blob(
        "丰翼科技(深圳)有限公司",
        "天眼查为您提供丰翼科技(深圳)有限公司的工商信息、开庭公告、失信被执行人、行政处罚、经营异常查询。",
        agent_id="agent_risk_compliance",
        source_type="web_search",
        url="https://www.tianyancha.com/company/123",
    )
    assert claims2 == []

    # True nearby negative alert MUST still fire
    claims3, ents3 = extract_risk_claims_from_blob(
        "丰翼科技(深圳)有限公司",
        "公示通报：丰翼科技(深圳)有限公司因未履行生效判决义务被列入失信被执行人名单。",
        agent_id="agent_risk_compliance",
        source_type="judicial_public",
        url="https://creditchina.gov.cn/case/999",
    )
    assert len(claims3) == 1 and claims3[0].polarity == "RISK_ALERT" and len(ents3) == 1


def test_district_blacklist_and_city_prefix_stripping() -> None:
    assert extract_district("产品出口全球120个国家和地区") == ""
    assert extract_district("省级行政区 华东地区 中国的经济特区") == ""
    assert extract_district("注册地位于深圳市龙华区福城街道", region_hint="深圳") == "龙华区"


def test_wiki_city_country_guard() -> None:
    assert not hit_mentions_company("深圳市高巨创新科技开发有限公司", "深圳市_百度百科", "深圳是中国经济特区，下辖大鹏新区等10个区")
    assert not hit_mentions_company("中国农业银行股份有限公司", "中华人民共和国_百度百科", "1949-10-01 成立")
    assert hit_mentions_company("深圳市高巨创新科技开发有限公司", "高巨创新-爱企查", "高巨创新成立于2014年")


def test_company_name_cleanup_and_regional_filter() -> None:
    names = extract_company_names("(深圳)有限公司、招标人为航天工程咨询（北京）有限公司、丰翼科技(深圳)有限公司")
    assert "(深圳)有限公司" not in names
    assert "丰翼科技(深圳)有限公司" in names
    assert "航天工程咨询（北京）有限公司" in names
    assert not _is_regional_candidate("威海广泰空港设备股份有限公司", "深圳", "广东省", ["威海广泰参加深圳低空展"])
    assert _is_regional_candidate("丰翼科技(深圳)有限公司", "深圳", "广东省", ["丰翼科技深圳无人机"])


def test_provisional_sub_industry_refinement_and_cross_domain_t() -> None:
    v_sub = resolve_field_claims(
        "sub_industry",
        [
            EvidenceClaim("sub_industry", "低空经济(待细分核验)", "a1", "web_search", "https://a.com/1"),
            EvidenceClaim("sub_industry", "低空经济与无人机", "a2", "web_search", "https://b.com/2"),
        ],
    )
    assert v_sub.state == "BOT" or v_sub.canonical_value == "低空经济与无人机"
    assert v_sub.state != "TOP"

    v_domain = resolve_field_claims(
        "legal_person",
        [
            EvidenceClaim("legal_person", "高建民", "agent_registry_gov", "web_search", "https://aiqicha.baidu.com/1"),
            EvidenceClaim("legal_person", "高建民", "agent_registry_gov", "web_search", "https://baike.baidu.com/2"),
        ],
    )
    assert v_domain.state == "T" and "独立域名" in v_domain.reason
