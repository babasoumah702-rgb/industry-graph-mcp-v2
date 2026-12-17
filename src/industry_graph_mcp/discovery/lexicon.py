"""Long-tail sector lexicon, corpus snowball expansion, and 7-channel SMB query planner."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import asdict, dataclass
from typing import Any

from industry_graph_mcp.geo_registry import PROVINCE_CITIES
from industry_graph_mcp.taxonomy import expansion_keywords_for_industry

SECTOR_LONGTAIL_LEXICONS: dict[str, list[str]] = {
    "低空经济": [
        "无人机", "飞控", "eVTOL", "航拍", "植保无人机", "测绘无人机",
        "无人机培训", "电机电调", "云台", "通航", "航空科技", "无人飞行器",
        "空管", "低空物流", "反制无人机",
    ],
    "人工智能": [
        "大模型", "人工智能", "智能体", "机器视觉", "语音识别", "自然语言",
        "具身智能", "智算中心", "标注数据", "推理芯片", "AI软件", "数字人",
    ],
    "机器人": [
        "工业机器人", "人形机器人", "协作机器人", "机器狗", "减速器",
        "伺服电机", "机械臂", "传感器", "激光雷达", "AGV", "AMR", "特种机器人",
    ],
    "生物医药": [
        "生物医药", "创新药", "医疗器械", "体外诊断", "基因测序", "抗体药物",
        "康复器械", "耗材", "CRO", "CDMO", "合成生物", "手术机器人",
    ],
    "新能源": [
        "锂电池", "光伏组件", "逆变器", "工商业储能", "氢燃料电池", "电解槽",
        "充电桩", "BMS", "变流器", "钠离子电池", "固态电池", "风电设备",
    ],
    "半导体": [
        "芯片设计", "晶圆", "封装测试", "功率器件", "碳化硅", "氮化镓",
        "传感器芯片", "EDA软件", "光刻胶", "半导体设备", "MCU", "射频芯片",
    ],
    "养老": [
        "智慧养老", "康养服务", "适老化改造", "护理床", "康复辅具",
        "居家养老", "医养结合", "长护险", "养老院", "银发经济", "助餐服务",
    ],
    "智能制造": [
        "精密制造", "数控机床", "工业母机", "自动化产线", "注塑模具",
        "激光加工", "机器视觉检测", "工业互联网", "MES系统", "柔性制造",
    ],
    "工业软件": [
        "工业软件", "CAD", "CAE", "MES", "ERP", "数字孪生", "PLM",
        "低代码平台", "云计算", "工业大数据", "物联网平台",
    ],
    "现代农业": [
        "智慧农业", "生物育种", "智能农机", "冷链物流", "设施农业",
        "温室大棚", "农产品加工", "水肥一体化", "植保服务", "畜牧养殖设备",
    ],
    "新材料": [
        "碳纤维", "复合材料", "高分子材料", "陶瓷材料", "特种膜",
        "气凝胶", "铝镁合金", "电子化学品", "光伏胶膜", "聚酰亚胺",
    ],
    "检验检测": [
        "检验检测", "第三方检测", "计量校准", "CMA认证", "CNAS",
        "适航检测", "环境监测", "可靠性测试", "无损检测", "食品检测",
    ],
    "跨境电商": [
        "跨境电商", "独立站", "海外仓", "国际货代", "跨境物流",
        "供应链管理", "外贸综合服务", "保税仓储", "冷链货运",
    ],
}

CITY_DISTRICT_MAP: dict[str, list[str]] = {
    "深圳": ["福田区", "南山区", "宝安区", "龙岗区", "龙华区", "坪山区", "光明区", "罗湖区"],
    "广州": ["天河区", "黄埔区", "番禺区", "海珠区", "南沙区", "白云区"],
    "北京": ["海淀区", "朝阳区", "昌平区", "大兴区", "亦庄经开区", "丰台区", "顺义区"],
    "上海": ["浦东新区", "闵行区", "嘉定区", "松江区", "徐汇区", "张江科学城", "临港新片区"],
    "苏州": ["苏州工业园区", "高新区", "吴中区", "相城区", "昆山", "常熟"],
    "杭州": ["滨江区", "余杭区", "西湖区", "萧山区", "钱塘区"],
    "成都": ["成都高新区", "武侯区", "天府新区", "双流区"],
    "武汉": ["东湖高新区", "光谷", "洪山区", "经开区"],
}

_FRAGMENT_STOPWORDS = {
    "有限", "公司", "股份", "责任", "集团", "科技", "技术", "实业", "发展", "企业",
    "服务", "管理", "咨询", "中心", "中国", "广东", "深圳", "北京", "上海", "广州",
    "江苏", "苏州", "浙江", "杭州", "四川", "成都", "湖北", "武汉", "信息", "电子",
}


@dataclass
class QueryTask:
    channel: str
    template_id: str
    query: str
    engines: list[str]
    priority: float = 1.0
    page: int = 1
    rationale: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def longtail_terms(industry: str) -> list[str]:
    """Return domain long-tail sub-terms covering 13 sectors + fallback expansion."""
    ind = (industry or "").strip()
    if not ind:
        return list(SECTOR_LONGTAIL_LEXICONS["人工智能"])
    for key, terms in SECTOR_LONGTAIL_LEXICONS.items():
        if key in ind or ind in key:
            return list(terms)
    # Match aliases like 具身智能 -> 机器人
    if "具身" in ind:
        return list(SECTOR_LONGTAIL_LEXICONS["机器人"])
    if "芯片" in ind or "集成电路" in ind:
        return list(SECTOR_LONGTAIL_LEXICONS["半导体"])
    if "医疗" in ind or "医药" in ind:
        return list(SECTOR_LONGTAIL_LEXICONS["生物医药"])
    fb = [re.sub(r"[/\s]+.*$", "", t) for t in expansion_keywords_for_industry(ind)]
    return [t for t in ([ind] + fb) if t]


_GEO_STOP_TOKENS = {
    "中国", "广东", "深圳", "北京", "上海", "广州", "江苏", "苏州", "浙江", "杭州",
    "四川", "成都", "湖北", "武汉", "湖南", "长沙", "安徽", "合肥", "福建", "厦门",
    "山东", "青岛", "河南", "郑州", "陕西", "西安", "辽宁", "大连", "重庆", "天津",
}


def _has_geo_or_stopword(frag: str) -> bool:
    if not frag or frag in _FRAGMENT_STOPWORDS:
        return True
    if frag[0] in ("圳", "市", "省", "区", "县"):
        return True
    if frag.endswith(("职业技", "技术开", "发有限")):
        return True
    if any(bad in frag for bad in ("有限", "公司", "广东", "中国")):
        return True
    if any(g in frag for g in _GEO_STOP_TOKENS):
        return True
    return False


def expand_lexicon_from_corpus(
    names: list[str],
    seed_terms: list[str],
    exclude: set[str] | None = None,
    top_k: int = 8,
) -> list[str]:
    """Extract adjacent 2-6 CJK fragments around seed terms inside discovered enterprise names."""
    ex = set(exclude or set()) | _FRAGMENT_STOPWORDS | {s.lower() for s in seed_terms}
    counts: Counter[str] = Counter()
    cleaned_seeds = [s for s in seed_terms if len(s) >= 2]
    for raw_name in names:
        stem = re.sub(r"(?:股份有限公司|有限责任公司|集团有限公司|科技有限公司|技术有限公司|实业有限公司|有限公司|[（(][^）)]*[）)])", "", raw_name)
        for seed in cleaned_seeds:
            idx = stem.find(seed)
            if idx < 0:
                continue
            # Fragment immediately before seed (e.g. '农业无人机' -> '农业'; '智航飞行器' -> '智航')
            left = stem[max(0, idx - 6) : idx]
            right = stem[idx + len(seed) : idx + len(seed) + 6]
            for frag in re.findall(r"[\u4e00-\u9fff]{2,6}", f"{left}\n{right}"):
                if frag.lower() in ex or _has_geo_or_stopword(frag):
                    continue
                counts[frag] += 1
            # Compound fragment Seed + adjacent 2-3 chars (e.g. '航空' + '材料' -> '航空材料')
            m_after = re.match(r"([\u4e00-\u9fff]{2,3})", right)
            if m_after:
                comp = f"{seed}{m_after.group(1)}"
                if comp.lower() not in ex and not _has_geo_or_stopword(comp) and len(comp) <= 6:
                    counts[comp] += 2
            m_before = re.search(r"([\u4e00-\u9fff]{2,3})$", left)
            if m_before and len(seed) <= 4:
                comp = f"{m_before.group(1)}{seed}"
                if comp.lower() not in ex and not _has_geo_or_stopword(comp) and len(comp) <= 6:
                    counts[comp] += 2
    return [term for term, _ in counts.most_common(top_k)]


def _districts_for_geo(geo: dict[str, str]) -> list[str]:
    city = (geo.get("city") or "").rstrip("市")
    prov = geo.get("province", "")
    if city in CITY_DISTRICT_MAP:
        return CITY_DISTRICT_MAP[city]
    if prov and prov in PROVINCE_CITIES:
        return [p for p in PROVINCE_CITIES[prov] if p.endswith(("区", "新区", "园区"))][:6]
    return []


def build_query_plan(
    geo: dict[str, str],
    industry: str,
    budget: int = 40,
    policy_memory: Any = None,
    *,
    extra_terms: list[str] | None = None,
    goal: str = "smb_roster",
) -> list[QueryTask]:
    """Generate a prioritized, UCB1-adjusted 7-channel SMB query plan within `budget`."""
    loc = geo.get("search_prefix") or geo.get("city") or geo.get("province") or "中国"
    city = geo.get("city") or loc
    base_terms = longtail_terms(industry)
    if extra_terms:
        for et in extra_terms:
            if et and et not in base_terms:
                base_terms.append(et)

    raw_tasks: list[QueryTask] = []

    def add(ch: str, tid: str, q: str, engs: list[str], prio: float, rationale: str) -> None:
        raw_tasks.append(
            QueryTask(
                channel=ch,
                template_id=tid,
                query=q.strip(),
                engines=engs,
                priority=prio,
                rationale=rationale,
            )
        )

    # Channel 1: Product long-tail SMB mining (Bing + 360 + DDGS)
    for idx, term in enumerate(base_terms[:10]):
        add(
            "product_longtail",
            f"prod_ltd_{idx % 4}",
            f"{city} {term} 有限公司",
            ["so360", "bing", "ddgs"],
            1.25 - idx * 0.03,
            f"按长尾产品词[{term}]直接召回本地中小企业名称",
        )
        if idx < 4:
            add(
                "product_longtail",
                "prod_sme_kw",
                f"{city} {term} 科技公司 小微企业 名单",
                ["so360", "bing"],
                1.1,
                f"针对[{term}]科技型小微企业长尾词补充检索",
            )

    # District fan-out for major municipalities to break search-result top-10 ceiling
    districts = _districts_for_geo(geo)
    for d in districts[:6]:
        for term in base_terms[:2]:
            add(
                "product_longtail",
                "district_fanout",
                f"{city} {d} {term} 有限公司",
                ["so360", "bing", "ddgs"],
                1.12,
                f"按区县[{d}]下沉打散头部企业集中现象",
            )

    # Channel 2: Credit snippet mining ONLY (strictly read search engine snippets, never scrape blocked portals)
    for idx, term in enumerate(base_terms[:7]):
        add(
            "credit_snippet",
            "snippet_reg_cap",
            f"{city} {term} 有限公司 成立日期 注册资本",
            ["so360", "bing"],
            1.18 - idx * 0.02,
            "仅读取360/Bing工商摘要片段挖掘中小企业成立时间与资本规模线索（不直抓禁抓站点）",
        )
        if idx < 3:
            add(
                "credit_snippet",
                "snippet_sme_flag",
                f"{city} {term} 有限公司 小微企业 参保人数",
                ["so360", "bing"],
                1.08,
                "通过搜索摘要中'小微企业/参保人数'标签识别真实小微企业",
            )

    # Channel 3: Gov rosters & downloadable PDF/XLS (site:/filetype: routed exclusively to DDGS)
    gov_rosters = [
        ("gov_zjtx_pdf", f"site:gov.cn {loc} 专精特新 中小企业 名单 filetype:pdf", "提取工信部门专精特新中小企业PDF公示名录"),
        ("gov_cx_pdf", f"site:gov.cn {loc} 创新型中小企业 名单 公示", "提取创新型中小企业官方公示名单（高小微占比）"),
        ("gov_gx_list", f"site:gov.cn {loc} {industry} 资助 名单 公示", "提取行业扶持/补贴公示企业名单"),
        ("gov_xls", f"site:gov.cn {loc} {base_terms[0]} 企业 名单 filetype:xls", "检索政府网站公开的Excel企业名录表"),
        ("gov_policy", f"site:gov.cn {loc} {industry} 重点企业 政策 规划", "获取区域产业政策与重点示范企业"),
    ]
    for tid, q, rat in gov_rosters:
        add("gov_roster", tid, q, ["ddgs"], 1.22 if goal != "policy" else 1.35, rat)

    # Channel 4: Public procurement & tender winners (small integrators & suppliers)
    for idx, term in enumerate(base_terms[:5]):
        add(
            "tender",
            "tender_winner",
            f"{city} {term} 中标 成交 供应商 有限公司",
            ["ddgs", "bing", "so360"],
            1.02 - idx * 0.02,
            "从政府采购/招投标中标成交公告挖掘活跃中小微供应商",
        )

    # Channel 5: Industry associations & exhibitor rosters
    for tid, q in (
        ("assoc_member", f"{loc} {industry} 协会 会员单位 名录 有限公司"),
        ("expo_roster", f"{loc} {base_terms[0]} 展会 参展商 名录 有限公司"),
        ("park_list", f"{loc} 产业园 {base_terms[0]} 入驻企业 有限公司"),
    ):
        add("association_expo", tid, q, ["ddgs", "bing", "so360"], 1.05, "抓取产业协会、展会展商与园区入驻中小企业名录")

    # Channel 6: Job postings & hiring snippets (real operating micro-firms post jobs on web!)
    for idx, term in enumerate(base_terms[:4]):
        add(
            "jobs",
            "jobs_hiring",
            f"{city} {term} 招聘 有限公司",
            ["bing", "so360", "ddgs"],
            0.96 - idx * 0.02,
            "通过招聘页面片段发现有实际用工与运营活动的中小企业",
        )

    # Channel 7: Patent applicant clues
    for idx, term in enumerate(base_terms[:4]):
        add(
            "patent",
            "patent_applicant",
            f"{term} 专利 申请人 {city} 有限公司",
            ["ddgs", "bing", "so360"],
            0.95 - idx * 0.02,
            "通过专利申请人公开线索发现研发型小微企业",
        )

    # Adjust ordering using learned UCB1 yield scores while preserving channel diversity
    if policy_memory is not None:
        scores = {
            (ch, tid, eng): sc
            for ch, tid, eng, sc in policy_memory.rank_templates(
                {(t.channel, t.template_id, t.engines[0]) for t in raw_tasks}
            )
        }
        for t in raw_tasks:
            sc = scores.get((t.channel, t.template_id, t.engines[0]), 5.0)
            t.priority = round(t.priority + 0.15 * min(sc, 12.0), 4)

    # Round-robin interleave across channels so small budgets never starve any channel
    by_ch: dict[str, list[QueryTask]] = {}
    for t in sorted(raw_tasks, key=lambda x: -x.priority):
        by_ch.setdefault(t.channel, []).append(t)

    planned: list[QueryTask] = []
    seen_q: set[str] = set()
    channel_order = [
        "gov_roster",
        "product_longtail",
        "credit_snippet",
        "association_expo",
        "tender",
        "jobs",
        "patent",
    ]
    if goal == "policy":
        channel_order = ["gov_roster", "association_expo", "tender", "product_longtail", "credit_snippet", "patent", "jobs"]
    elif goal == "due_diligence":
        channel_order = ["credit_snippet", "tender", "gov_roster", "patent", "jobs", "association_expo", "product_longtail"]

    while len(planned) < max(1, budget) and any(by_ch.values()):
        progressed = False
        for ch in channel_order:
            lst = by_ch.get(ch)
            while lst:
                cand = lst.pop(0)
                if cand.query not in seen_q:
                    seen_q.add(cand.query)
                    planned.append(cand)
                    progressed = True
                    break
            if len(planned) >= max(1, budget):
                break
        if not progressed:
            break
    return planned[: max(1, budget)]
