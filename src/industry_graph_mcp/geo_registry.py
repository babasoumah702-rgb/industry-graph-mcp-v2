"""Nationwide Chinese administrative division registry (provinces, cities, key industrial zones)."""

from __future__ import annotations

import re

# All 34 provincial-level divisions mapped to major cities and industrial/development zones
PROVINCE_CITIES: dict[str, list[str]] = {
    "北京市": ["北京", "海淀区", "朝阳区", "昌平区", "大兴区", "丰台区", "西城区", "东城区", "通州区", "顺义区", "亦庄经开区"],
    "上海市": ["上海", "浦东新区", "徐汇区", "闵行区", "嘉定区", "松江区", "杨浦区", "静安区", "张江科学城", "临港新片区"],
    "天津市": ["天津", "滨海新区", "南开区", "和平区", "西青区", "武清区"],
    "重庆市": ["重庆", "渝北区", "两江新区", "沙坪坝区", "九龙坡区", "重庆高新区"],
    "广东省": [
        "广州", "深圳", "珠海", "佛山", "东莞", "中山", "惠州", "江门", "湛江", "汕头",
        "天河区", "黄埔区",
        "福田区", "罗湖区", "南山区", "盐田区", "宝安区", "龙岗区", "龙华区", "坪山区", "光明区", "大鹏新区",
        "松山湖",
    ],
    "江苏省": ["南京", "无锡", "徐州", "常州", "苏州", "南通", "连云港", "淮安", "盐城", "扬州", "镇江", "泰州", "宿迁", "苏州工业园区", "高新区", "江宁区"],
    "浙江省": ["杭州", "宁波", "温州", "嘉兴", "湖州", "绍兴", "金华", "衢州", "舟山", "台州", "丽水", "滨江区", "余杭区", "西湖区", "萧山区", "钱塘区"],
    "四川省": ["成都", "绵阳", "德阳", "宜宾", "泸州", "南充", "乐山", "成都高新区", "武侯区", "天府新区"],
    "湖北省": ["武汉", "宜昌", "襄阳", "荆州", "黄石", "东湖高新区", "光谷"],
    "湖南省": ["长沙", "株洲", "湘潭", "衡阳", "岳阳", "常德", "岳麓区", "湘江新区"],
    "安徽省": ["合肥", "芜湖", "蚌埠", "马鞍山", "安庆", "滁州", "合肥高新区", "蜀山区"],
    "福建省": ["福州", "厦门", "泉州", "漳州", "莆田", "宁德", "思明区", "湖里区"],
    "山东省": ["济南", "青岛", "烟台", "潍坊", "济宁", "临沂", "威海", "淄博", "崂山区", "历下区"],
    "河南省": ["郑州", "洛阳", "南阳", "新乡", "许昌", "郑州高新区", "郑东新区"],
    "河北省": ["石家庄", "唐山", "保定", "廊坊", "沧州", "邯郸", "雄安新区"],
    "陕西省": ["西安", "宝鸡", "咸阳", "榆林", "汉中", "雁塔区", "西安高新区"],
    "辽宁省": ["沈阳", "大连", "鞍山", "抚顺", "锦州", "浑南区"],
    "吉林省": ["长春", "吉林", "四平", "延边"],
    "黑龙江省": ["哈尔滨", "大庆", "齐齐哈尔", "牡丹江"],
    "江西省": ["南昌", "赣州", "九江", "宜春", "吉安"],
    "山西省": ["太原", "大同", "长治", "运城"],
    "云南省": ["昆明", "曲靖", "玉溪", "大理"],
    "贵州省": ["贵阳", "遵义", "六盘水", "毕节"],
    "广西壮族自治区": ["南宁", "柳州", "桂林", "北海"],
    "海南省": ["海口", "三亚", "儋州", "海南自贸港"],
    "内蒙古自治区": ["呼和浩特", "包头", "鄂尔多斯", "赤峰"],
    "甘肃省": ["兰州", "天水", "酒泉", "庆阳"],
    "新疆维吾尔自治区": ["乌鲁木齐", "克拉玛依", "昌吉", "喀什"],
    "宁夏回族自治区": ["银川", "石嘴山", "吴忠"],
    "青海省": ["西宁", "海东", "海西"],
    "西藏自治区": ["拉萨", "日喀则", "林芝"],
    "香港特别行政区": ["香港"],
    "澳门特别行政区": ["澳门"],
    "台湾省": ["台北", "新竹", "高雄", "台中"],
}

# Build reverse lookup index: short token -> (province, normalized_city_or_district)
_CITY_INDEX: dict[str, str] = {}
_DISTRICT_TOKENS: list[str] = []

for _prov, _places in PROVINCE_CITIES.items():
    _prov_short = _prov.rstrip("省市自治区特别行政区壮族回族维吾尔")
    _CITY_INDEX[_prov_short] = _prov
    _CITY_INDEX[_prov] = _prov
    for _p in _places:
        if any(_p.endswith(s) for s in ("区", "县", "市", "新区", "园区", "科学城", "新片区", "自贸港")) or _p in ("光谷", "松山湖"):
            _DISTRICT_TOKENS.append(_p)
        else:
            _CITY_INDEX[_p] = _prov

_DISTRICT_REGEX = re.compile(
    r"("
    + "|".join(re.escape(t) for t in sorted(_DISTRICT_TOKENS, key=len, reverse=True))
    + r"|[\u4e00-\u9fff]{2,5}(?:区|县|工业园区|高新区|经开区|开发区|示范区))"
)


def parse_region_hierarchy(region: str) -> dict[str, str]:
    """Resolve an arbitrary Chinese province / city / district query into canonical location metadata."""
    clean = (region or "").strip()
    if not clean:
        return {"raw": "", "province": "", "city": "", "district": "", "search_prefix": ""}
    prov = ""
    city = ""
    district = ""

    # 1. Extract explicit district/zone if present
    dm = _DISTRICT_REGEX.search(clean)
    if dm:
        cand = dm.group(1)
        if cand not in _CITY_INDEX and cand.rstrip("省市") not in _CITY_INDEX:
            district = cand

    # 2. Match province and city tokens independently (so "江苏苏州工业园区" yields both 江苏省 and 苏州)
    for tok, p_name in sorted(_CITY_INDEX.items(), key=lambda kv: -len(kv[0])):
        if not tok or tok not in clean:
            continue
        if not prov:
            prov = p_name
        if not city:
            if tok not in p_name:
                city = tok
            elif p_name.endswith("市") and p_name.rstrip("市") in clean:
                city = p_name.rstrip("市")
        if prov and city:
            break

    prefix = city or prov or clean
    return {
        "raw": clean,
        "province": prov,
        "city": city or clean,
        "district": district,
        "search_prefix": prefix,
    }


_DISTRICT_BLACKLIST = {
    "地区", "社区", "园区", "市区", "全区", "城区", "国家和地区", "个国家和地区",
    "大湾区", "长三角", "珠三角", "示范区", "自贸区", "保税区", "核心区",
    "功能区", "试验区", "居民区", "开发区", "老城区", "新城区",
}


_NON_ADMIN_SUFFIXES = (
    "地区", "特区", "片区", "街区", "景区", "行政区", "自治区", "合作区",
    "小区", "城区", "郊区", "山区", "盲区", "误区", "禁区", "专区",
)


def extract_district(text: str, region_hint: str = "") -> str:
    """Extract canonical district / industrial zone from address or snippet without city-prefix drift."""
    blob = text or ""
    for tok in sorted(_DISTRICT_TOKENS, key=len, reverse=True):
        if tok in blob:
            return tok
    m = re.search(r"([\u4e00-\u9fff]{2,6}(?:工业园区|高新区|经开区|新区|区|县))", blob)
    if m:
        cand = m.group(1)
        if (
            cand in _DISTRICT_BLACKLIST
            or cand.endswith(_NON_ADMIN_SUFFIXES)
            or any(b in cand for b in ("国家", "湾区", "区域", "中国的", "公司", "中标"))
            or cand == region_hint
        ):
            return ""
        # Strip leading city/province prefix + optional "市" (e.g. "深圳市龙华区" -> "龙华区")
        if not cand.endswith(("工业园区", "高新区", "经开区")):
            for city_tok in sorted(_CITY_INDEX.keys(), key=len, reverse=True):
                if len(city_tok) >= 2 and cand.startswith(city_tok):
                    rest = cand[len(city_tok):].lstrip("市")
                    if len(rest) >= 2:
                        cand = rest
                    break
        if cand in _DISTRICT_BLACKLIST or not cand or cand == "市":
            return ""
        return cand
    return ""
