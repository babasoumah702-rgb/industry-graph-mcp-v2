"""Regression tests for neighbor masking, dirty prefix sanitization, scale spacing, and lexicon noise."""

from __future__ import annotations

from industry_graph_mcp.discovery.lexicon import expand_lexicon_from_corpus, longtail_terms
from industry_graph_mcp.discovery.names import extract_company_names, mask_other_companies
from industry_graph_mcp.discovery.relevance import score_relevance
from industry_graph_mcp.discovery.scale import infer_company_scale


def test_neighbor_masking_excludes_adjacent_pdf_and_faq_noise() -> None:
    pdf_window = "549 深圳市阿拉丁无人机有限公司 550 深圳市小红包科技有限公司 551 深圳市斯维尔科技股份有限公司"
    masked_pdf = mask_other_companies(pdf_window, "深圳市小红包科技有限公司", city="深圳", prov="广东省")
    rel, _, _ = score_relevance("深圳市小红包科技有限公司", [masked_pdf], longtail_terms("低空经济"), "低空经济")
    assert rel == "excluded"

    faq_blob = "深圳市大疆创新科技有限公司是小微企业吗、深圳市洲明科技股份有限公司是小微企业吗"
    masked_faq = mask_other_companies(faq_blob, "深圳市洲明科技股份有限公司", city="深圳", prov="广东省")
    rel_zm, _, _ = score_relevance("深圳市洲明科技股份有限公司", [masked_faq], longtail_terms("低空经济"), "低空经济")
    assert rel_zm == "excluded"
    scale_zm = infer_company_scale("深圳市洲明科技股份有限公司", [masked_faq])
    assert scale_zm["size_class"] != "micro"


def test_dirty_prefix_cleanup_and_tcl_preservation() -> None:
    assert extract_company_names("CFUAS深圳凌悦航空科技有限公司") == ["深圳凌悦航空科技有限公司"]
    assert extract_company_names("公司简介-深圳市高巨创新科技开发有限公司") == ["深圳市高巨创新科技开发有限公司"]
    assert extract_company_names("全球鹰无人机飞行培训基地隶属于全球鹰（深圳）无人机有限公司") == [
        "全球鹰（深圳）无人机有限公司"
    ]
    assert extract_company_names("TCL科技集团股份有限公司") == ["TCL科技集团股份有限公司"]


def test_scale_spacing_tolerance_and_snowball_stop() -> None:
    sc = infer_company_scale("紫创光科(深圳)无人机技术有限公司", ["是一家 小微 企业 … 参保 人数为4人"])
    assert sc["size_class"] == "micro"
    assert sc["size_basis"] == "employees"

    extra = expand_lexicon_from_corpus(
        ["深圳市无人机职业技术学院有限公司", "深圳市航拍科技有限公司"],
        ["无人机", "航拍"],
        exclude={"无人机", "航拍"},
    )
    assert all(not t.startswith(("圳", "市", "省", "区", "县")) for t in extra)
    assert all(not t.endswith("职业技") for t in extra)
