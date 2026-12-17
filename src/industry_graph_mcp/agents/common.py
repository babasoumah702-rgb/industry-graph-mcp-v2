"""Shared evidence-extraction primitives reused across specialist agents."""

from __future__ import annotations

import re

from industry_graph_mcp.consensus.belnap_verifier import EvidenceClaim, authority_for_source
from industry_graph_mcp.geo_registry import extract_district, parse_region_hierarchy
from industry_graph_mcp.taxonomy import classify_industry_strict
from industry_graph_mcp.validators import (
    normalize_capital_wan,
    normalize_establish_date,
    normalize_phone,
    validate_uscc,
)

_CREDIT_RAW = re.compile(r"(?<![0-9A-Za-z])([0-9A-Z]{18})(?![0-9A-Za-z])")
_LEGAL_RAW = re.compile(r"(?:法定代表人|法人代表|法人)(?:[:：\s]+|[为是][:：\s]*)([\u4e00-\u9fff·]{2,4})(?![\u4e00-\u9fff])")
_LEGAL_BAD_TOKENS = ("企业", "信用", "信息", "查询", "变更", "公司", "地址", "注册", "资本", "成立", "经营", "暂无", "公开", "代表", "关联", "对外")
_DATE_RAW = re.compile(r"(?:成立日期|成立时间|注册日期|成立于)[:：\s]*((?:19|20)\d{2}[年./\-]\d{1,2}(?:[月./\-]\d{1,2}日?)?)")
_CAP_RAW = re.compile(r"(?:注册资本|实缴资本)[:：\s]*([\d.,]+\s*(?:亿|万)?(?:人民币|元)?)")
_ADDR_RAW = re.compile(r"(?:注册地址|住所|办公地址|地址)[:：\s]*([\u4e00-\u9fffA-Za-z0-9\-号楼室层单元园区路街]{6,80})")
_PATENT_RAW = re.compile(r"(?:发明专利|授权专利|有效专利|专利)[累计共约有：\s]*(\d+)\s*[项件]")
_HONOR_RAW = re.compile(r"(专精特新(?:“?小巨人”?|小巨人)?|国家高新技术企业|高新技术企业|独角兽|瞪羚企业|制造业单项冠军|科创板上市|上市公司)")
_RISK_BOILERPLATE_PHRASES = (
    "全国法院失信被执行人名单信息公布与查询",
    "提供全国法院执行信息查询服务",
    "全国信用信息共享平台",
    "信用记录查询",
    "为您查询",
    "信用信息查询",
)
_RISK_PORTAL_URLS = (
    "zxgk.court.gov.cn/shixin/",
    "zxgk.court.gov.cn/",
    "app.gjzwfw.gov.cn/jmopen/webapp/html5/fgwjl",
)
_RISK_FLAGS = (
    ("失信被执行人", "公开线索提及【失信被执行人】记录"),
    ("限制高消费", "公开线索提及【限制高消费】记录"),
    ("被执行人", "公开线索提及【被执行人】记录"),
    ("经营异常", "公开线索提及【经营异常名录】记录"),
    ("行政处罚", "公开线索提及【行政处罚】记录"),
    ("严重违法", "公开线索提及【严重违法失信】记录"),
    ("股权冻结", "公开线索提及【股权冻结】记录"),
    ("吊销", "公开线索提及【吊销】记录"),
)


def _snippet_around(text: str, needle: str, radius: int = 45) -> str:
    idx = (text or "").find(needle)
    if idx < 0:
        return (text or "")[: radius * 2]
    lo = max(0, idx - radius)
    hi = min(len(text), idx + len(needle) + radius)
    return text[lo:hi].replace("\n", " ").strip()


def extract_claims_from_blob(
    company_name: str,
    blob: str,
    *,
    agent_id: str,
    source_type: str,
    url: str,
    region: str = "",
    industry: str = "",
) -> list[EvidenceClaim]:
    """Extract strictly validated EvidenceClaims from arbitrary text + source metadata."""
    claims: list[EvidenceClaim] = []
    if not (blob or "").strip():
        return claims

    auth = authority_for_source(source_type, url)

    def add(field_name: str, value: str, token: str = "", polarity: str = "SUPPORT") -> None:
        claims.append(
            EvidenceClaim(
                field_name=field_name,
                value=value,
                agent_id=agent_id,
                source_type=source_type,
                url=url,
                excerpt=_snippet_around(blob, token or value),
                polarity=polarity,  # type: ignore[arg-type]
                authority_weight=auth,
            )
        )

    # 1. Unified Social Credit Code (strict GB 32100-2015 check digit!)
    for m in _CREDIT_RAW.finditer(blob):
        ok, norm_code = validate_uscc(m.group(1))
        if ok:
            add("credit_code", norm_code, m.group(1))
            break

    # 2. Phone (strip any 18-digit USCCs first so middle 11 digits never spoof mobile numbers)
    blob_no_uscc = _CREDIT_RAW.sub(" ", blob)
    ok_p, phone_val = normalize_phone(blob_no_uscc)
    if ok_p:
        add("phone", phone_val)

    # 3. Legal person (consume 为/是, reject boilerplate fragments like 等企业信用信息)
    lm = _LEGAL_RAW.search(blob)
    if lm:
        lp = lm.group(1).strip()
        if lp not in company_name and not any(bad in lp for bad in _LEGAL_BAD_TOKENS):
            add("legal_person", lp, lm.group(0))

    # 4. Establish date
    dm = _DATE_RAW.search(blob)
    if dm:
        ok_d, d_val = normalize_establish_date(dm.group(1))
        if ok_d:
            add("establish_date", d_val, dm.group(0))

    # 5. Registered capital
    cm = _CAP_RAW.search(blob)
    if cm:
        ok_c, cap_val = normalize_capital_wan(cm.group(1))
        if ok_c:
            add("registered_capital_wan", cap_val, cm.group(0))

    # 6. Address & District
    am = _ADDR_RAW.search(blob)
    if am and company_name not in am.group(1):
        addr = am.group(1).strip()
        add("address", addr, am.group(0))
        sm = re.search(r"([\u4e00-\u9fff]{2,12}(?:街道|镇))", addr)
        if sm:
            add("street", sm.group(1), addr)

    reg_meta = parse_region_hierarchy(region)
    dist = extract_district(blob, region_hint=reg_meta.get("city", ""))
    if dist:
        add("district", dist)

    # 7. Patents & Honors
    pm = _PATENT_RAW.search(blob)
    if pm:
        add("patents", f"{pm.group(1)}项", pm.group(0))

    honors = sorted(set(_HONOR_RAW.findall(blob)))
    if honors:
        joined = "、".join(honors)
        add("honors", joined, honors[0])
        add("qualifications", joined, honors[0])

    # 8. Core tech / product line & strict taxonomy (NO default fabrication; skip registry headers & company lists)
    for line in blob.splitlines():
        ln = line.strip()
        if ln.count("有限公司") >= 2 or ln.startswith(("入选企业", "企业名单", "名录")):
            continue
        if any(reg_tok in ln for reg_tok in ("统一社会信用代码", "信用代码：", "注册资本：", "法定代表人：")):
            continue
        cleaned_for_kw = re.sub(r"[\u4e00-\u9fff]{2,15}有限公司", "", ln)
        if 10 <= len(ln) <= 140 and any(k in cleaned_for_kw for k in ("主营", "核心产品", "研发", "制造", "解决方案", "技术", "专注", "致力于", "运营")):
            if company_name[:4] in ln and len(ln) < 16:
                continue
            add("core_tech", ln)
            tax = classify_industry_strict(company_name, {"core_tech": ln}, industry_hint=industry)
            if "BOT" not in tax["sub_industry"]:
                add("sub_industry", tax["sub_industry"], ln)
            if "BOT" not in tax["industry_chain"]:
                add("industry_chain", tax["industry_chain"], ln)
            break

    return claims


def extract_core_brand(company_name: str) -> str:
    s = re.sub(r"^(?:中国|中航|深圳|北京|上海|广州|苏州|杭州|成都|昆山|吴江|常熟|太仓|相城|高新)(?:市|省)?", "", company_name)
    s = re.sub(r"[（(][^）)]*[）)]", "", s)
    s = re.sub(
        r"(?:低空物流|航空|航天|装备|创新|科技开发|智能装备|光电|技术|实业|新材料|电驱|芯片|发展|信息|网络)?(?:股份|责任|集团)?有限公司$",
        "",
        s,
    )
    s = re.sub(r"(?:科技|发展|服务|运营|实业)$", "", s).strip()
    return s if len(s) >= 2 else company_name[:4]


def hit_mentions_company(company_name: str, title: str, content: str) -> bool:
    """Ensure a search hit / fetched page is actually about this company rather than a city/country wiki."""
    brand = extract_core_brand(company_name)
    text = f"{title or ''}\n{content or ''}"
    return (company_name in text) or (len(brand) >= 2 and brand in text)


def extract_risk_claims_from_blob(
    company_name: str,
    blob: str,
    *,
    agent_id: str,
    source_type: str,
    url: str,
) -> tuple[list[EvidenceClaim], list[dict[str, str]]]:
    """Detect explicit negative compliance / judicial risks with strict company+keyword co-occurrence."""
    claims: list[EvidenceClaim] = []
    risk_entities: list[dict[str, str]] = []
    text = (blob or "").strip()
    if not text:
        return claims, risk_entities

    low_url = (url or "").strip().lower().rstrip("/")
    if any(low_url.endswith(p.rstrip("/")) for p in _RISK_PORTAL_URLS):
        return claims, risk_entities
    if any(bp in text for bp in _RISK_BOILERPLATE_PHRASES) and company_name not in text:
        return claims, risk_entities

    brand = extract_core_brand(company_name)
    brand_positions = [m.start() for m in re.finditer(re.escape(brand), text)]
    if not brand_positions:
        return claims, risk_entities

    hits: list[str] = []
    for kw, desc in _RISK_FLAGS:
        for km in re.finditer(re.escape(kw), text):
            if kw == "被执行人" and km.start() >= 2 and text[km.start() - 2 : km.start()] == "失信":
                continue
            # Require actual company core brand within 120 chars of the risk keyword
            if not any(abs(km.start() - bp) <= 120 for bp in brand_positions):
                continue
            snippet = _snippet_around(text, kw, radius=38)
            if any(neg in snippet for neg in (f"无{kw}", f"未见{kw}", f"未发生{kw}", f"0条{kw}")):
                continue
            # Reject directory SEO navigation blurbs listing multiple risk menu tabs together
            if snippet.count("、") >= 2 and any(menu in snippet for menu in ("工商信息", "查询", "开庭公告", "法律文书", "企业信息")):
                continue
            hits.append(kw)
            risk_entities.append({"risk_type": kw, "summary": desc, "url": url, "excerpt": snippet})
            break

    if hits:
        claims.append(
            EvidenceClaim(
                field_name="risk",
                value="、".join(dict.fromkeys(hits)),
                agent_id=agent_id,
                source_type=source_type,
                url=url,
                excerpt="; ".join(r["excerpt"] for r in risk_entities[:2]),
                polarity="RISK_ALERT",
                authority_weight=max(0.88, authority_for_source(source_type, url)),
            )
        )
    return claims, risk_entities
