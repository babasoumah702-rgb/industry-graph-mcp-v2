"""Nationwide multi-sector industry taxonomy (GB/T 4754 + emerging tracks) with zero-guess discipline."""

from __future__ import annotations

from typing import Any

# Each entry: (keywords_tuple, sub_industry_label, chain_hint_if_explicitly_matched)
# NOTE: Only assign `industry_chain` when strong product/upstream/downstream cues exist; never blind-default!
# Order matters: more specific Upstream / Downstream / Support rules MUST precede generic Midstream UAV/EV rules!
INDUSTRY_RULES: list[tuple[tuple[str, ...], str, str]] = [
    (("CMA", "CNAS", "检验检测", "第三方检测", "适航检测", "计量认证"), "检验检测与认证服务", "支撑服务"),
    (("起降场", "低空监管", "空管", "航空物流", "低空配送", "巡检运营", "低空旅游"), "低空运营与基础设施服务", "下游运营服务"),
    (("飞控", "电驱", "航空级高功重比电机", "电调", "碳纤维", "复合材料", "电池包", "传感器", "芯片", "半导体", "晶圆", "IMU"), "关键元器件与核心部件", "上游核心部件"),
    (("无人机", "eVTOL", "飞行汽车", "通航", "空域", "航电"), "低空经济与无人机", "中游制造"),
    (("具身智能", "人形机器人", "工业机器人", "机械臂", "机器狗", "协作家务机器人"), "机器人与具身智能", "中游制造"),
    (("大模型", "人工智能", "深度学习", "多模态", "计算机视觉", "自然语言", "智能体"), "人工智能与算法软件", "中游技术服务"),
    (("养老", "康养", "适老", "护理床", "康复器械", "照护", "长护险", "银发"), "养老与康复服务", "下游运营服务"),
    (("医疗器械", "体外诊断", "基因", "创新药", "生物医药", "制药", "医院"), "生物医药与医疗器械", "中游制造"),
    (("光伏", "储能", "锂电", "氢能", "风电", "新能源", "充电桩"), "新能源与储能", "中游制造"),
    (("工业互联网", "MES", "ERP", "工业软件", "数字孪生", "SaaS", "云计算", "大数据"), "工业软件与数字服务", "中游技术服务"),
    (("智慧农业", "种业", "农机", "冷链物流", "设施农业", "农产品加工"), "现代农业与农产品供应链", "中游制造"),
    (("精密制造", "智能制造", "数控机床", "自动化产线", "防爆", "仪器仪表"), "高端装备与智能制造", "中游制造"),
    (("检验检测", "认证", "计量", "第三方检测", "CMA", "CNAS"), "检验检测与认证服务", "支撑服务"),
    (("文旅", "文创", "非遗", "旅游", "康旅", "数字文博"), "文旅文创服务", "下游运营服务"),
    (("跨境电商", "供应链金融", "数字贸易", "物流", "仓储"), "现代商贸与数字物流", "下游运营服务"),
    (("新材料", "复合材料", "高分子", "碳材料", "稀土"), "先进新材料", "上游核心部件"),
    (("节能环保", "水处理", "固废", "碳核查", "双碳"), "绿色低碳与环保", "支撑服务"),
]

# Discovery lenses adapt dynamically when the user searches broad queries vs specific verticals
SECTOR_DISCOVERY_MAP: dict[str, list[str]] = {
    "低空经济": ["eVTOL 整机", "工业无人机", "飞控航电", "低空起降运营", "低空巡检", "通航制造"],
    "养老": ["智慧养老", "康复辅具", "居家照护", "医养结合", "适老化改造", "养老机构运营"],
    "人工智能": ["大模型", "AI Agent", "机器视觉", "具身智能", "智算中心", "行业软件"],
    "生物医药": ["创新药", "医疗器械", "IVD 体外诊断", "CRO/CDMO", "合成生物"],
    "现代农业": ["智慧农业", "生物育种", "智能农机", "冷链仓储", "地理标志农产品"],
    "新能源": ["锂离子电池", "光伏组件", "工商业储能", "氢燃料电池", "充电运营"],
    "科技": ["人工智能", "专精特新", "高端装备", "半导体", "生物医药", "新能源", "数字经济"],
}

UNVERIFIED_SUB = "未核验细分(BOT)"
UNVERIFIED_QUAL = "未核验(BOT)"
UNVERIFIED_CHAIN = "未核验环节(BOT)"
CHAIN_PRIMARY_TIERS: tuple[str, ...] = ("上游", "中游", "下游")
UNVERIFIED_CHAIN_TIER = "待核验环节(BOT)"
UNVERIFIED_SCENARIO = "待核验场景(BOT)"

SCENARIO_RULES: list[tuple[tuple[str, ...], str]] = [
    (("植保", "农用无人机", "农业无人机", "飞防", "农林", "智慧农业", "种业", "农机"), "农林植保"),
    (("航拍", "测绘", "遥感", "倾斜摄影", "地理信息", "GIS", "三维建模", "勘测"), "航拍测绘与地理信息"),
    (("培训", "考证", "CAAC", "AOPA", "ALPA", "驾驶员", "执照", "实训", "教培", "技能培训"), "无人机培训与考证"),
    (("物流", "配送", "快递", "货运", "即时配送", "末端投递", "物料吊运", "运输"), "低空物流与配送"),
    (("eVTOL", "载人", "垂直起降飞行器", "飞行汽车", "城市空中交通", "UAM", "空中出行"), "载人交通与eVTOL出行"),
    (("编队", "演出", "灯光秀", "表演", "文旅", "文创", "低空旅游", "观光"), "编队演出与文旅"),
    (("巡检", "电力巡检", "线路巡检", "管道巡检", "风电巡检", "光伏巡检", "油气巡检"), "工业与能源巡检"),
    (("反制", "反无人机", "应急救援", "消防", "警用", "安防", "侦察", "搜救", "防务"), "应急安防与反制"),
    (("CMA", "CNAS", "检验检测", "第三方检测", "适航检测", "适航审定", "适航认证", "计量"), "检验检测与适航认证"),
    (("飞控", "电调", "电机", "电驱", "云台", "图传", "航电", "导航", "传感器", "电池包", "动力系统", "IMU", "复合材料", "碳纤维", "雷达", "芯片"), "飞控与动力核心配套"),
    (("通航", "通用航空", "空管", "空域", "起降场", "低空监管", "飞行服务", "低空数字", "机场", "航空服务"), "通航飞行与空域服务"),
    (("养老", "康养", "适老", "护理床", "康复器械", "照护", "长护险", "银发"), "智慧养老与居家照护"),
    (("医疗器械", "体外诊断", "基因", "创新药", "生物医药", "制药", "医院", "手术机器人"), "医疗诊断与临床器械"),
    (("数控机床", "自动化产线", "工业机器人", "机械臂", "机器狗", "人形机器人", "智能制造", "精密制造", "模具", "工业母机"), "智能制造与自动化产线"),
    (("光伏", "储能", "锂电", "氢能", "风电", "新能源", "充电桩", "逆变器", "变流器"), "储能与绿色能源"),
    (("大模型", "人工智能", "深度学习", "计算机视觉", "自然语言", "智能体", "SaaS", "工业软件", "MES", "ERP", "数字孪生", "云计算"), "人工智能与行业软件"),
    (("无人机", "无人飞行器", "多旋翼", "固定翼", "直升机", "航空科技", "低空经济", "航空航天"), "无人机制造与系统集成"),
]


def normalize_chain_tier(industry_chain: str) -> str:
    """Fold fine-grained `industry_chain` into primary level-1 tiers (上游/中游/下游) or honest BOT."""
    ch = (industry_chain or "").strip()
    if not ch or "BOT" in ch or "未核验" in ch:
        return UNVERIFIED_CHAIN_TIER
    if "上游" in ch:
        return "上游"
    if "中游" in ch:
        return "中游"
    if "下游" in ch or "支撑" in ch:
        return "下游"
    return UNVERIFIED_CHAIN_TIER


def classify_application_scenario(
    name: str,
    props: dict[str, Any] | None = None,
    industry_hint: str = "",
) -> dict[str, str]:
    """Evidence-strict application scenario classification; falls back to BOT when no keywords match."""
    p = props or {}
    existing = str(p.get("application_scenario") or "").strip()
    if existing and "BOT" not in existing and "待核验" not in existing:
        return {"application_scenario": existing, "scenario_reason": f"沿用已标注场景[{existing}]"}

    core_txt = " ".join(
        str(p.get(k) or "") for k in ("core_tech", "patents", "qualifications", "honors", "note")
    )
    evidence_text = f"{core_txt} {name}".strip()
    for kws, label in SCENARIO_RULES:
        hit = next((kw for kw in kws if kw in evidence_text), None)
        if hit:
            src_kind = "主营/专利/资质正文" if hit in core_txt else "企业名称关键词"
            return {
                "application_scenario": label,
                "scenario_reason": f"依据{src_kind}[{hit}]识别场景",
            }

    return {
        "application_scenario": UNVERIFIED_SCENARIO,
        "scenario_reason": f"无明确应用场景关键词佐证（行业提示:{industry_hint or '无'}），诚实维持BOT",
    }


def classify_industry_strict(
    name: str, props: dict[str, Any] | None = None, industry_hint: str = ""
) -> dict[str, str]:
    """
    Evidence-based sub-industry & chain classification.
    NEVER fabricates "高新技术企业" or forces an unverified "中游" fallback.
    """
    props = props or {}
    sub = str(props.get("sub_industry") or "").strip()
    chain = str(props.get("industry_chain") or "").strip()
    reason_parts: list[str] = []

    if sub and sub not in ("未标注细分", "科技", "产业"):
        reason_parts.append(f"沿用显式细分[{sub}]")
    else:
        evidence_text = " ".join(
            str(props.get(k) or "")
            for k in ("core_tech", "patents", "qualifications", "note")
        ) + f" {name}"
        matched_sub = ""
        matched_chain = ""
        for kws, label, ch in INDUSTRY_RULES:
            hit = next((kw for kw in kws if kw in evidence_text), None)
            if hit:
                matched_sub = label
                # Only assign chain from textual product/service evidence, not bare company name guess alone unless name has strong suffix
                if str(props.get("core_tech") or "").strip():
                    matched_chain = ch
                    reason_parts.append(f"依据主营/技术关键词[{hit}]归类")
                else:
                    reason_parts.append(f"仅企业名称含[{hit}]，产业链待补充主营业务核验")
                break
        if matched_sub:
            sub = matched_sub
            if not chain and matched_chain:
                chain = matched_chain
        elif industry_hint and industry_hint not in ("科技", "产业", "全部"):
            sub = f"{industry_hint}(待细分核验)"
            reason_parts.append("仅来自检索批次标签，细分待核验")
        else:
            sub = UNVERIFIED_SUB
            reason_parts.append("无有效主营/技术证据，标为BOT")

    if not chain:
        chain = UNVERIFIED_CHAIN

    return {
        "sub_industry": sub,
        "industry_chain": chain,
        "classify_reason": "；".join(reason_parts) if reason_parts else "已核验归类",
    }


def expansion_keywords_for_industry(industry: str) -> list[str]:
    """Return adaptive discovery query lenses for any user-specified industry."""
    ind = (industry or "").strip()
    if not ind:
        return SECTOR_DISCOVERY_MAP["科技"]
    for key, lenses in SECTOR_DISCOVERY_MAP.items():
        if key in ind or ind in key:
            return lenses
    return [f"{ind} 整机/核心企业", f"{ind} 上游部件", f"{ind} 下游应用", f"{ind} 专精特新", f"{ind} 招投标中标"]
