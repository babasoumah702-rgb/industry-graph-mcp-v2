"""Tests for GB 32100 USCC check-digit validator, nationwide geo registry & zero-guess taxonomy."""

from __future__ import annotations

from industry_graph_mcp.geo_registry import extract_district, parse_region_hierarchy
from industry_graph_mcp.taxonomy import UNVERIFIED_CHAIN, UNVERIFIED_SUB, classify_industry_strict, expansion_keywords_for_industry
from industry_graph_mcp.validators import (
    clean_company_name,
    normalize_capital_wan,
    normalize_establish_date,
    normalize_phone,
    validate_uscc,
)


def _make_valid_uscc(prefix17: str) -> str:
    chars = "0123456789ABCDEFGHJKLMNPQRTUWXY"
    cmap = {ch: i for i, ch in enumerate(chars)}
    weights = (1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28)
    s = sum(cmap[prefix17[i]] * weights[i] for i in range(17))
    return prefix17 + chars[(31 - (s % 31)) % 31]


def test_uscc_check_digit_validation() -> None:
    good = _make_valid_uscc("91320594MA1X23456")
    ok, res = validate_uscc(good)
    assert ok and res == good

    # Corrupt last character
    bad = good[:-1] + ("0" if good[-1] != "0" else "1")
    ok_bad, reason = validate_uscc(bad)
    assert not ok_bad and "checksum_mismatch" in reason

    ok_pref, reason_pref = validate_uscc("21320594MA1X23456X")
    assert not ok_pref and reason_pref == "invalid_registry_prefix"


def test_other_validators() -> None:
    assert clean_company_name("12. 《苏州翼飞科技有限公司》") == "苏州翼飞科技有限公司"
    assert normalize_phone("电话：0512-66778899")[0]
    assert not normalize_phone("0000-0000000")[0]
    assert normalize_establish_date("2021年3月5日") == (True, "2021-03-05")
    assert normalize_capital_wan("1.5亿元人民币") == (True, "15000")


def test_nationwide_geo_registry() -> None:
    sz = parse_region_hierarchy("江苏苏州工业园区")
    assert sz["province"] == "江苏省"
    assert sz["city"] == "苏州"
    assert "苏州工业园区" in sz["district"]

    cd = parse_region_hierarchy("四川成都高新区")
    assert cd["province"] == "四川省" and cd["city"] == "成都"

    xj = parse_region_hierarchy("新疆乌鲁木齐")
    assert xj["province"] == "新疆维吾尔自治区" and xj["city"] == "乌鲁木齐"

    assert extract_district("位于深圳市南山区高新南一道") == "南山区"


def test_zero_guess_taxonomy() -> None:
    # Bare company with generic hint must NEVER fabricate "高新技术企业" or default "中游"
    res = classify_industry_strict("示例科技有限公司", {}, industry_hint="科技")
    assert res["sub_industry"] == UNVERIFIED_SUB
    assert res["industry_chain"] == UNVERIFIED_CHAIN

    # Verified core_tech cues classify deterministically
    res2 = classify_industry_strict(
        "苏州云翼航空科技",
        {"core_tech": "主营eVTOL整机及工业无人机研发制造"},
        industry_hint="低空经济",
    )
    assert res2["sub_industry"] == "低空经济与无人机"
    assert res2["industry_chain"] == "中游制造"
    assert len(expansion_keywords_for_industry("低空经济")) >= 4
