"""Generate the Challenge Cup nationwide showcase (`苏州_低空经济`) with ToG / ToB / Academic outputs."""

from __future__ import annotations

import asyncio
import json
import pathlib
from typing import Any

from industry_graph_mcp.agents import MultiAgentOrchestrator
from industry_graph_mcp.connectors import ConnectorRegistry, LocalTabularConnector
from industry_graph_mcp.connectors.base import ConnectorStatus, DataConnector, PageDocument, SearchHit
from industry_graph_mcp.csv_export import export_scope_csv
from industry_graph_mcp.graph.sqlite_store import SqliteStore
from industry_graph_mcp.report import build_scenario_reports

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "demo_outputs"


def _make_uscc(prefix17: str) -> str:
    chars = "0123456789ABCDEFGHJKLMNPQRTUWXY"
    cmap = {ch: i for i, ch in enumerate(chars)}
    weights = (1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28)
    s = sum(cmap[prefix17[i]] * weights[i] for i in range(17))
    return prefix17 + chars[(31 - (s % 31)) % 31]


# Reproducible multi-source search corpus modeling realistic open-web + gov.cn + judicial hits
_DEMO_SEARCH_FIXTURES: list[tuple[str, str, str, str, str]] = [
    (
        "重点企业",
        "苏州市低空经济高质量发展重点企业清单公示",
        "https://gxj.suzhou.gov.cn/low-altitude/list-2026",
        "首批梳理企业包括苏州翼航无人机科技有限公司、姑苏云翼eVTOL航空科技有限公司、太湖航电飞控芯片有限公司、昆山碳翼新材料科技有限公司、吴江精密电驱科技有限公司、常熟通航起降运营有限公司、相城空中物流服务有限公司、太仓低空检飞检测技术有限公司、张家港鸿图通用航空有限公司、高新未核科技服务有限公司。",
        "gov_registry",
    ),
    (
        "苏州翼航",
        "江苏省市场监管企业信用公示 - 苏州翼航无人机科技有限公司",
        "https://js.gsxt.gov.cn/entity/yihang",
        f"苏州翼航无人机科技有限公司 统一社会信用代码：{_make_uscc('91320594MA1XH0012')} 法定代表人：陈航 成立日期：2020-05-18 注册资本：5000万人民币 注册地址：苏州工业园区星湖街328号 国家高新技术企业、专精特新小巨人。",
        "gov_registry",
    ),
    (
        "苏州翼航",
        "苏州翼航无人机科技有限公司官方网站简介",
        "https://www.yihang-uav.cn/about",
        "法定代表人：陈航 注册资本：8000万 注册地址：苏州工业园区星湖街328号\n主营工业级无人机及eVTOL整机研发制造，获专精特新小巨人认证，累计发明专利34项。",
        "company_official",
    ),
    (
        "苏州翼航",
        "苏州工业园区智慧城市低空巡检采购中标公告",
        "https://www.ccgp-jiangsu.gov.cn/bid/2026091",
        "苏州翼航无人机科技有限公司中标苏州工业园区低空自动巡检系统项目，累计发明专利34项。",
        "gov_registry",
    ),
    (
        "姑苏云翼",
        "苏州吴中区低空产业专报 - 姑苏云翼eVTOL航空科技有限公司",
        "https://wz.suzhou.gov.cn/evtol/2026",
        f"姑苏云翼eVTOL航空科技有限公司 信用代码：{_make_uscc('91320506MA2AB1023')} 法人：林致远 注册资本：12000万 注册地址：苏州市吴中区太湖新城天鹅荡路88号 省级高新技术企业。",
        "gov_registry",
    ),
    (
        "姑苏云翼",
        "姑苏云翼eVTOL产品发布与中标信息",
        "https://yunyi-aero.cn/news",
        "法定代表人：林致远 注册资本：12000万\n专注载人eVTOL飞行汽车整机适航研发与制造，获授权专利19项，中标苏州市跨江低空示范航线试飞采购。",
        "company_official",
    ),
    (
        "太湖航电",
        "苏州市工信局核心部件企业名录 - 太湖航电飞控芯片有限公司",
        "https://gxj.suzhou.gov.cn/chips/taihu",
        f"太湖航电飞控芯片有限公司 信用代码：{_make_uscc('91320505MA2CD2034')} 法人：周明宇 注册资本：3500万 注册地址：苏州高新区竹园路209号 研发无人机飞控芯片与航电传感器。",
        "gov_registry",
    ),
    (
        "太湖航电",
        "太湖航电飞控芯片专利与资质公告",
        "https://taihu-avionics.cn/tech",
        "法人：周明宇 注册资本：3500万 高新技术企业\n核心技术专注高可靠飞控芯片与IMU惯性传感器研发制造，累计有效专利42项。",
        "company_official",
    ),
    (
        "昆山碳翼",
        "昆山高新区碳纤维复材企业公示",
        "https://ks.suzhou.gov.cn/materials/tanyi",
        f"昆山碳翼新材料科技有限公司 信用代码：{_make_uscc('91320583MA2EF3045')} 法人：赵启峰 注册资本：2800万 注册地址：昆山市高新区祖冲之路166号\n研发碳纤维复合材料及无人机轻量化机身结构件。",
        "gov_registry",
    ),
    (
        "昆山碳翼",
        "信用中国司法风险与限制高消费公示",
        "https://www.creditchina.gov.cn/xinyong/tanyi",
        "昆山碳翼新材料科技有限公司因未履行生效法律文书确定义务被法院列为失信被执行人并发布限制高消费令。",
        "judicial_public",
    ),
    (
        "吴江精密电驱",
        "吴江开发区企业名录与年报冲突线索",
        "https://wj.suzhou.gov.cn/reg/dianqu",
        f"吴江精密电驱科技有限公司 信用代码：{_make_uscc('91320509MA2GH4056')} 法人：张立强 注册资本：2000万 注册地址：吴江经济技术开发区中山北路500号",
        "gov_registry",
    ),
    (
        "吴江精密电驱",
        "吴江精密电驱招聘官网信息",
        "https://wj-drive.cn/hr",
        "法人：王志远 注册资本：2000万\n主营航空级高功重比电机与电调核心部件制造。",
        "company_official",
    ),
    (
        "常熟通航起降运营",
        "常熟市低空基础设施公示",
        "https://cs.suzhou.gov.cn/lowalt/vertiport",
        "常熟通航起降运营有限公司承建沙家浜低空起降场与空域服务保障站，中标常熟低空政务巡检运营外包项目。",
        "gov_registry",
    ),
    (
        "相城空中物流",
        "相城区航空物流试点企业公示",
        "https://xc.suzhou.gov.cn/logistics/air",
        f"相城空中物流服务有限公司 信用代码：{_make_uscc('91320507MA2JK5067')} 法人：刘思源 注册资本：1500万\n主营城市即时航空物流与医疗样本低空配送运营。",
        "gov_registry",
    ),
    (
        "太仓低空检飞",
        "太仓检验检测机构名录",
        "https://tc.suzhou.gov.cn/cma/lowalt",
        "太仓低空检飞检测技术有限公司获CMA计量认证与CNAS实验室认可，主营无人机适航第三方检测服务。",
        "gov_registry",
    ),
    (
        "张家港鸿图",
        "信用中国行政处罚摘要",
        "https://www.creditchina.gov.cn/penalty/hongtu",
        "张家港鸿图通用航空有限公司因未按规定报备空域飞行计划受到行政处罚。",
        "judicial_public",
    ),
]


class _ShowcaseConnector(DataConnector):
    name = "showcase_multi_source"

    def status(self) -> ConnectorStatus:
        return ConnectorStatus(name=self.name, kind="demo_multisource", configured=True, active=True, description="Multi-source demonstration feed")

    async def search(self, query: str, num: int = 10) -> list[SearchHit]:
        hits: list[SearchHit] = []
        for trigger, title, url, snip, auth in _DEMO_SEARCH_FIXTURES:
            if trigger in query or ("重点企业" in trigger and any(k in query for k in ("重点企业", "专精特新", "产业链", "低空经济"))):
                hits.append(SearchHit(title=title, url=url, snippet=snip, query=query, connector=self.name, authority_type=auth))
        return hits[:num]

    async def fetch(self, url: str, max_chars: int = 10000) -> PageDocument:
        return PageDocument(url=url, title="", content="", status=200)


async def run_showcase() -> dict[str, Any]:
    if OUT_DIR.exists():
        import shutil
        shutil.rmtree(OUT_DIR)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    tab = LocalTabularConnector()
    tab.load_csv_text(
        "企业名称,所属区县,产业链,核心技术/产品/服务,法定代表人,注册资本(万)\n"
        "苏州翼航无人机科技有限公司,苏州工业园区,中游制造,主营工业级无人机及eVTOL整机研发制造,陈航,5000\n"
        "姑苏云翼eVTOL航空科技有限公司,吴中区,中游制造,专注载人eVTOL飞行汽车整机适航研发与制造,林致远,12000\n"
        "太湖航电飞控芯片有限公司,高新区,上游核心部件,核心技术专注高可靠飞控芯片与IMU惯性传感器研发制造,周明宇,3500\n"
        "吴江精密电驱科技有限公司,吴江区,上游核心部件,主营航空级高功重比电机与电调核心部件制造,张立强,2000\n"
        "常熟通航起降运营有限公司,常熟市,下游运营服务,承建沙家浜低空起降场与空域服务保障站,,\n"
        "相城空中物流服务有限公司,相城区,下游运营服务,主营城市即时航空物流与医疗样本低空配送运营,刘思源,1500\n"
        "太仓低空检飞检测技术有限公司,太仓市,支撑服务,主营无人机适航第三方检测服务,,\n"
    )
    reg = ConnectorRegistry(open_web=_ShowcaseConnector(), local_tabular=tab)
    orch = MultiAgentOrchestrator(connectors=reg)

    scope = "苏州_低空经济"
    disc = await orch.discover_nationwide("江苏苏州", "低空经济", max_companies=50)
    names = [c["name"] for c in disc["companies"]]
    if "高新未核科技服务有限公司" not in names:
        names.append("高新未核科技服务有限公司")

    db = SqliteStore(OUT_DIR / "graph_v2_demo.db")
    try:
        batch = await orch.research_batch(names, region="苏州", industry="低空经济", scope=scope, store=db, concurrency=4)
        csv_meta = export_scope_csv(db, scope, include_epistemic=True, out_path=OUT_DIR / "苏州_低空经济_四值标准台账.csv")
        rep_meta = build_scenario_reports(db, scope=scope, scenario="all", region="苏州", industry="低空经济", out_dir=OUT_DIR)
    finally:
        db.close()

    summary = {
        "discovered": disc["discovered_count"],
        "batch": batch,
        "csv": csv_meta["csv"],
        "reports": rep_meta["reports"],
        "dashboard_html": rep_meta["dashboard_html"],
        "charts": rep_meta["charts"],
        "quantitative_summary": rep_meta["quantitative_summary"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


if __name__ == "__main__":
    asyncio.run(run_showcase())
