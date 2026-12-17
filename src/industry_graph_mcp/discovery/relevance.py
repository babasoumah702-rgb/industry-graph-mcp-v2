"""Industry relevance scoring and generic non-sector noise filtering."""

from __future__ import annotations

from typing import Iterable

_EXCLUDED_NON_SECTOR_TOKENS: tuple[str, ...] = (
    "银行", "保险", "证券", "基金", "物业", "房地产", "置业",
    "律师事务所", "会计师事务所", "人力资源", "拍卖", "典当",
    "担保", "小额贷款", "酒店", "餐饮",
)

_MEDIA_NOISE_HINTS: tuple[str, ...] = (
    "传媒有限公司", "广告有限公司", "文化传播有限公司", "会展服务有限公司",
)


def _industry_allows_excluded_words(industry: str) -> set[str]:
    ind = (industry or "").strip()
    allowed: set[str] = set()
    if any(k in ind for k in ("金融", "银行", "保险", "证券", "基金", "投资", "担保", "信贷")):
        allowed.update(("银行", "保险", "证券", "基金", "担保", "小额贷款"))
    if any(k in ind for k in ("地产", "建筑", "物业", "园区", "城投")):
        allowed.update(("物业", "房地产", "置业"))
    if any(k in ind for k in ("法律", "会计", "人力", "咨询", "中介")):
        allowed.update(("律师事务所", "会计师事务所", "人力资源"))
    if any(k in ind for k in ("文旅", "酒店", "餐饮", "消费", "食品")):
        allowed.update(("酒店", "餐饮"))
    return allowed


def score_relevance(
    name: str,
    evidence_texts: Iterable[str],
    terms: Iterable[str],
    industry: str,
) -> tuple[str, float, list[str]]:
    """
    Score enterprise-industry relevance:
    returns (label in {'core','related','excluded'}, score in [0,1], reasons).
    """
    cname = (name or "").strip()
    joined = " ".join(str(t or "") for t in evidence_texts)
    full_blob = f"{cname} {joined}"
    allowed_ex = _industry_allows_excluded_words(industry)

    # 1. Explicit exclusion gate (non-target intermediaries, banks, real estate, hotels)
    for bad in _EXCLUDED_NON_SECTOR_TOKENS:
        if bad in allowed_ex:
            continue
        if bad in cname:
            return "excluded", 0.0, [f"名称含非目标行业词[{bad}]，已自动剔除"]

    for media in _MEDIA_NOISE_HINTS:
        if media in cname and not any(t in cname for t in terms if len(t) >= 2):
            return "excluded", 0.05, [f"名称疑似纯会展/媒体服务机构[{media}]"]

    # 2. Match sector lexicon inside company name and evidence snippets
    norm_terms = [t.strip() for t in terms if len((t or "").strip()) >= 2]
    if industry and industry.strip() not in norm_terms:
        norm_terms.insert(0, industry.strip())

    name_hits = [t for t in norm_terms if t in cname]
    snippet_hits = [t for t in norm_terms if t in joined]
    # Count distinct terms excluding super-generic single industry banner if more specific term exists
    reasons: list[str] = []
    score = 0.2

    if name_hits:
        score += 0.50 + min(0.15, 0.05 * (len(name_hits) - 1))
        reasons.append(f"企业名称直接匹配行业关键词[{','.join(name_hits[:3])}]")

    if snippet_hits:
        score += min(0.35, 0.15 + 0.07 * len(set(snippet_hits)))
        reasons.append(f"多源证据正文提及[{','.join(list(dict.fromkeys(snippet_hits))[:4])}]")

    if any(k in joined for k in ("专精特新", "小巨人", "高新技术企业", "创新型中小企业")):
        score += 0.05
        reasons.append("获政府科技/中小企业资质或公示名单佐证")

    # Reject all-sector government/directory roster entries that have ZERO target-sector keyword match
    if not name_hits and not snippet_hits and industry and industry.strip() not in ("科技", "产业", "全部"):
        return "excluded", 0.05, [f"来自全行业公文/名录但与[{industry}]无任何关键词匹配，已剔除泛噪声"]

    score = round(min(1.0, score), 3)
    if name_hits or (score >= 0.55 and len(set(snippet_hits)) >= 2):
        return "core", score, reasons or ["核心赛道高度吻合"]
    if snippet_hits or industry in full_blob:
        return "related", max(0.35, score), reasons or ["检索上下文关联行业赛道"]
    return "related", 0.25, ["来自分类目录或区县名单，具体主营待进一步核验"]
