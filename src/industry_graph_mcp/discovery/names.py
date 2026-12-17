"""Company entity extraction, regional filtering & suffix-fragment alias canonicalization."""

from __future__ import annotations

import re

from industry_graph_mcp.geo_registry import PROVINCE_CITIES
from industry_graph_mcp.validators import clean_company_name

_ENTITY_SUFFIXES = (
    "股份有限公司",
    "有限责任公司",
    "集团有限公司",
    "科技有限公司",
    "技术有限公司",
    "实业有限公司",
    "有限公司",
)
_NAME_RE = re.compile(r"([\u4e00-\u9fffA-Za-z0-9（）()·\-]{2,40}(?:" + "|".join(_ENTITY_SUFFIXES) + r"))")
_PREFIX_STRIP = re.compile(
    r"^(?:.*?(?:包括|涵盖|涉及|如下|名单[:：]?|为您提供|让您对|为您查询|最新简介[-—:：\s]*|公司简介[-—:：\s]*|简介[-—:：\s]*|隶属于|旗下)|"
    r"(?:招标人|中标人|采购人|代理机构|甲方|乙方|项目单位|承担单位|公示单位|申报单位|供应商)(?:为|是)?|"
    r"(?:入选|重点|相关|主要|首批|拟认定|获批)?(?:企业|公司|单位|厂商|机构)?(?:有|为)|"
    r"另有|以及|含有|还有|其中|分别为|分别是|和|与|及|的|等|为|是|由)[:：\s]*"
)
_ASCII_GEO_PREFIX_RE = re.compile(
    r"^[A-Za-z]{2,12}("
    r"(?:中国|深圳|北京|上海|广州|珠海|佛山|东莞|苏州|杭州|成都|武汉|南京|合肥|西安|"
    r"广东|江苏|浙江|四川|湖北|湖南|安徽|福建|山东|河南|河北|陕西|辽宁|吉林|黑龙江|"
    r"江西|山西|云南|贵州|广西|海南|内蒙古|甘肃|新疆|宁夏|青海|西藏|重庆|天津|香港|澳门|台湾)"
    r"[\u4e00-\u9fff].*)$"
)
_GENERIC_STEM_REJECT = {
    "无人机", "飞控", "低空经济", "航空科技", "通用航空", "通航", "航拍", "飞行器",
    "人工智能", "大模型", "机器人", "生物医药", "新能源", "新材料", "半导体", "芯片",
    "养老", "智慧养老", "电子科技", "网络科技", "信息技术", "科技", "实业", "智能",
}
_OTHER_PLACE_TOKENS = {
    tok
    for prov, places in PROVINCE_CITIES.items()
    for tok in ([prov.rstrip("省市自治区特别行政区壮族回族维吾尔")] + [p.rstrip("区县市") for p in places if not p.endswith(("区", "新区", "园区"))])
    if len(tok) >= 2
}

_COMMON_GEO_PREFIXES = sorted(
    {
        p.rstrip("省市自治区特别行政区壮族回族维吾尔")
        for p in PROVINCE_CITIES
    }
    | {
        place
        for places in PROVINCE_CITIES.values()
        for place in places
        if len(place) >= 2 and not place.endswith(("区", "新区", "园区"))
    },
    key=len,
    reverse=True,
)


def _sanitize_extracted_name(raw_name: str) -> str:
    name = clean_company_name(raw_name)
    name = _PREFIX_STRIP.sub("", name).strip()
    for sep in ("—", "|", "｜", "-"):
        if sep in name:
            parts = [p.strip() for p in name.split(sep) if p.strip()]
            if len(parts) >= 2 and len(parts[-1]) >= 6 and any(parts[-1].endswith(s) for s in _ENTITY_SUFFIXES):
                name = parts[-1]
    m_ascii = _ASCII_GEO_PREFIX_RE.match(name)
    if m_ascii:
        name = m_ascii.group(1)
    return _PREFIX_STRIP.sub("", name).strip()


def extract_company_names(*texts: str, limit: int = 500) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for m in _NAME_RE.finditer("\n".join(t for t in texts if t)):
        name = _sanitize_extracted_name(m.group(1))
        if not name or name[0] in "(（-·":
            continue
        if len(name) < 6 or len(name) > 40 or name.endswith(("名单", "目录", "公告")):
            continue
        stem = re.sub(r"(?:[（(][^）)]*[）)]|股份|责任|集团|科技|技术|实业|有限|公司)", "", name).strip()
        cjk_cnt = sum(1 for c in stem if "\u4e00" <= c <= "\u9fff")
        if cjk_cnt < 2 and not re.fullmatch(r"[A-Za-z0-9·]{2,12}", stem):
            continue
        if stem.strip() in _GENERIC_STEM_REJECT:
            continue
        if name not in seen:
            seen.add(name)
            out.append(name)
            if len(out) >= limit:
                break
    return out


def mask_other_companies(text: str, target_name: str, city: str = "", prov: str = "") -> str:
    """Mask every company entity in `text` EXCEPT `target_name` (and its canonical aliases)."""
    if not text:
        return ""
    target_key = canonical_key(target_name, city=city, prov=prov)
    out = text
    # Mask longer extracted names first to prevent leaving prefix/suffix fragments behind
    candidates: list[tuple[str, str]] = []
    for m in _NAME_RE.finditer(text):
        raw_match = m.group(1)
        cleaned = _sanitize_extracted_name(raw_match)
        cand_key = canonical_key(cleaned or raw_match, city=city, prov=prov)
        if cand_key == target_key:
            continue
        candidates.append((raw_match, cleaned))
    # Sort longest string first for clean replacement
    seen_strs: set[str] = set()
    for raw_s, clean_s in sorted(candidates, key=lambda pair: -len(pair[0])):
        for s in (raw_s, clean_s):
            if s and len(s) >= 6 and s not in seen_strs:
                if canonical_key(s, city=city, prov=prov) != target_key:
                    out = out.replace(s, " ")
                seen_strs.add(s)
    return out


def canonical_key(name: str, city: str = "", prov: str = "") -> str:
    """Normalize company name for alias deduplication (e.g. '深圳市X科技有限公司' == 'X科技有限公司')."""
    s = clean_company_name(name)
    s = s.replace("（", "(").replace("）", ")").replace(" ", "")
    prefixes: list[str] = []
    for raw in (city, prov):
        c = (raw or "").strip()
        if not c:
            continue
        prefixes.append(c)
        short = c.rstrip("省市自治区特别行政区壮族回族维吾尔")
        if short:
            prefixes.extend([f"{short}市", f"{short}省", short])
    # Also try standard municipal prefixes when city/prov omitted
    for gp in _COMMON_GEO_PREFIXES[:40]:
        prefixes.extend([f"{gp}市", f"{gp}省"])
    prefixes = sorted({p for p in prefixes if len(p) >= 2}, key=len, reverse=True)
    for pref in prefixes:
        if s.startswith(pref) and len(s) - len(pref) >= 6:
            s = s[len(pref) :]
            break
    # Also fold "(深圳)" inside name when target city is known
    if city:
        c_short = city.rstrip("市")
        if len(c_short) >= 2:
            s = s.replace(f"({c_short})", "")
    return s


def _is_regional_candidate(company_name: str, target_city: str, target_prov: str, evidence_blobs: list[str]) -> bool:
    """Keep target-region companies and brand companies; filter explicit out-of-province partner entities."""
    short_city = (target_city or "").rstrip("市")
    short_prov = (target_prov or "").rstrip("省市自治区特别行政区壮族回族维吾尔")
    if short_city and short_city in company_name:
        return True
    if short_prov and short_prov in company_name:
        return True
    for place in _OTHER_PLACE_TOKENS:
        if place in (short_city, short_prov, "中国", "中航"):
            continue
        if company_name.startswith(place):
            return False
    joined = " ".join(evidence_blobs)
    return not short_city or (short_city in joined)
