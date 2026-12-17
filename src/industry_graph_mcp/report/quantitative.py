"""Quantitative social-science & industrial-economics metrics over corroborated KG scopes."""

from __future__ import annotations

from collections import Counter
import re
from typing import Any

from industry_graph_mcp.schema import normalize_props
from industry_graph_mcp.taxonomy import UNVERIFIED_SCENARIO, classify_application_scenario, normalize_chain_tier


def _calc_hhi(counts: list[int]) -> float:
    """Herfindahl-Hirschman Index on a 0..10000 scale."""
    total = sum(counts)
    if total <= 0:
        return 0.0
    shares = [(c / total) * 100.0 for c in counts if c > 0]
    return round(sum(s * s for s in shares), 2)


def _calc_gini(counts: list[int]) -> float:
    """Empirical Gini coefficient (0 = perfect equality, ~1 = extreme spatial clustering)."""
    vals = sorted(v for v in counts if v >= 0)
    n = len(vals)
    total = sum(vals)
    if n <= 1 or total <= 0:
        return 0.0
    weighted = sum((2 * (i + 1) - n - 1) * v for i, v in enumerate(vals))
    return round(weighted / (n * total), 4)


def _hhi_regime(hhi: float) -> str:
    if hhi >= 2500:
        return "高度集聚型(HHI≥2500)"
    if hhi >= 1500:
        return "中度集聚型(1500≤HHI<2500)"
    return "充分竞争分散型(HHI<1500)"


def compute_quantitative_metrics(store, scope: str) -> dict[str, Any]:
    """Compute academic-grade quantitative statistics from the heterogeneous graph & evidence ledger."""
    nodes = store.query_nodes(scope=scope, limit=100000)
    edges = store.query_relations(scope=scope, limit=200000)
    evidence = store.query_evidence(scope=scope) if hasattr(store, "query_evidence") else []

    companies = [n for n in nodes if "Company" in (n.get("labels") or [])]
    other_entities = Counter()
    for n in nodes:
        for lab in n.get("labels") or []:
            if lab != "Company":
                other_entities[lab] += 1

    epistemic_dist: Counter[str] = Counter({"T": 0, "F": 0, "BOT": 0, "TOP": 0})
    sub_dist: Counter[str] = Counter()
    sub_verified_dist: Counter[str] = Counter()
    chain_dist: Counter[str] = Counter()
    scenario_dist: Counter[str] = Counter()
    size_dist: Counter[str] = Counter()
    cohort_dist: Counter[str] = Counter()
    tier_dist: Counter[str] = Counter()
    district_dist: Counter[str] = Counter()
    district_verified_dist: Counter[str] = Counter()
    district_chain_map: dict[str, Counter[str]] = {}
    district_scen_map: dict[str, Counter[str]] = {}
    district_rep_map: dict[str, list[str]] = {}
    risk_companies: list[dict[str, Any]] = []
    conflict_companies: list[dict[str, Any]] = []
    confidence_vals: list[float] = []

    company_rows: list[dict[str, Any]] = []
    for c in companies:
        props = normalize_props(c.get("properties") or {})
        name = str(props.get("name") or c["id"])
        ov = str(props.get("epistemic_overall") or "BOT")
        epistemic_dist[ov] += 1
        conf = float(props.get("confidence_score") or 0.0)
        confidence_vals.append(conf)

        sub = str(props.get("sub_industry") or "未核验细分(BOT)")
        sub_dist[sub] += 1
        if "BOT" not in sub and "待细分核验" not in sub:
            sub_verified_dist[sub] += 1

        ch = str(props.get("industry_chain") or "未核验环节(BOT)")
        chain_dist[ch] += 1

        scen = str(props.get("application_scenario") or "").strip()
        if not scen:
            scen = classify_application_scenario(name, props).get("application_scenario", UNVERIFIED_SCENARIO)
        scenario_dist[scen or UNVERIFIED_SCENARIO] += 1

        sz = str(props.get("size_class") or "unknown").strip() or "unknown"
        size_dist[sz] += 1

        v_tier = str(props.get("verification_tier") or "unknown").strip() or "unknown"
        tier_dist[v_tier] += 1

        est = str(props.get("establish_date") or "").strip()
        ym = re.search(r"(19\d{2}|20[0-3]\d)", est)
        if ym:
            yr = int(ym.group(1))
            if yr <= 2015:
                cohort_dist["≤2015年(老牌底座)"] += 1
            elif yr <= 2019:
                cohort_dist["2016-2019年(早期布局)"] += 1
            elif yr <= 2022:
                cohort_dist["2020-2022年(扩容期)"] += 1
            else:
                cohort_dist["2023年+(新锐涌现)"] += 1
        else:
            cohort_dist["成立年份待核(BOT)"] += 1

        dist = str(props.get("district") or "").strip()
        if dist:
            district_dist[dist] += 1
            district_verified_dist[dist] += 1
            district_chain_map.setdefault(dist, Counter())[normalize_chain_tier(ch)] += 1
            district_scen_map.setdefault(dist, Counter())[scen or UNVERIFIED_SCENARIO] += 1
            reps = district_rep_map.setdefault(dist, [])
            if len(reps) < 5:
                reps.append(name)
        else:
            district_dist["未核验区县(BOT)"] += 1

        if ov == "F" or (props.get("risk") and any(k in str(props.get("risk")) for k in ("失信", "执行", "处罚", "异常", "限制", "冻结"))):
            risk_companies.append({"name": name, "risk": props.get("risk", ""), "district": dist or "BOT"})
        if ov == "TOP" or int(props.get("conflict_count") or 0) > 0:
            conflict_companies.append({"name": name, "conflicts": int(props.get("conflict_count") or 0), "district": dist or "BOT"})

        company_rows.append(
            {
                "name": name,
                "overall_state": ov,
                "confidence": conf,
                "district": dist or "BOT",
                "sub_industry": sub,
                "industry_chain": ch,
                "application_scenario": scen or UNVERIFIED_SCENARIO,
                "size_class": sz,
                "establish_date": est,
                "core_tech": str(props.get("core_tech") or ""),
                "qualifications": str(props.get("qualifications") or ""),
                "patents": str(props.get("patents") or ""),
                "honors": str(props.get("honors") or ""),
                "verification_tier": v_tier,
                "relevance": str(props.get("relevance") or ""),
                "registered_capital_wan": props.get("registered_capital_wan", ""),
                "legal_person": props.get("legal_person", ""),
                "credit_code": props.get("credit_code", ""),
                "risk": props.get("risk", ""),
                "verified_fields": int(props.get("verified_field_count") or 0),
                "conflict_fields": int(props.get("conflict_count") or 0),
            }
        )

    n_comp = max(1, len(companies))
    sub_counts = list(sub_verified_dist.values())
    sub_hhi = _calc_hhi(sub_counts)
    dist_counts = list(district_verified_dist.values())
    spatial_hhi = _calc_hhi(dist_counts)
    spatial_gini = _calc_gini(dist_counts)

    sorted_dist = sorted(dist_counts, reverse=True)
    cr3_spatial = round(sum(sorted_dist[:3]) / max(1, sum(sorted_dist)) * 100.0, 2) if sorted_dist else 0.0
    sorted_sub = sorted(sub_counts, reverse=True)
    cr3_sub = round(sum(sorted_sub[:3]) / max(1, sum(sorted_sub)) * 100.0, 2) if sorted_sub else 0.0

    # Supply chain structural shares (excluding unverified BOT)
    upstream = sum(v for k, v in chain_dist.items() if "上游" in k)
    midstream = sum(v for k, v in chain_dist.items() if "中游" in k)
    downstream = sum(v for k, v in chain_dist.items() if "下游" in k)
    support = sum(v for k, v in chain_dist.items() if "支撑" in k)
    chain_bot = sum(v for k, v in chain_dist.items() if "BOT" in k or "未核验" in k)
    verified_chain_total = max(1, upstream + midstream + downstream + support)

    # Field-level ledger metrics
    field_state_matrix: dict[str, Counter[str]] = {}
    for ev in evidence:
        fn = ev["field_name"]
        st = ev["epistemic_state"]
        field_state_matrix.setdefault(fn, Counter({"T": 0, "F": 0, "BOT": 0, "TOP": 0}))[st] += 1

    edge_types = Counter(e.get("rel_type") or "RELATED" for e in edges)

    verified_dist_total = max(1, sum(district_verified_dist.values()))
    district_profiles = []
    for dname, dcnt in district_verified_dist.most_common(8):
        dom_chain = (district_chain_map.get(dname) or Counter()).most_common(1)
        dom_scen = [
            k for k, _ in (district_scen_map.get(dname) or Counter()).most_common(3) if "BOT" not in k
        ]
        district_profiles.append(
            {
                "district": dname,
                "count": dcnt,
                "share_pct": round(dcnt / verified_dist_total * 100.0, 2),
                "dominant_chain": dom_chain[0][0] if dom_chain else "待核验环节(BOT)",
                "top_scenarios": dom_scen[:2] or ["待核验场景(BOT)"],
                "representatives": district_rep_map.get(dname, [])[:3],
            }
        )

    return {
        "scope": scope,
        "summary": {
            "total_companies": len(companies),
            "total_nodes": len(nodes),
            "total_edges": len(edges),
            "evidence_entries": len(evidence),
            "mean_confidence": round(sum(confidence_vals) / n_comp, 3) if companies else 0.0,
            "verified_t_ratio_pct": round(epistemic_dist["T"] / n_comp * 100.0, 2),
            "unknown_bot_ratio_pct": round(epistemic_dist["BOT"] / n_comp * 100.0, 2),
            "conflict_top_ratio_pct": round(epistemic_dist["TOP"] / n_comp * 100.0, 2),
            "risk_f_ratio_pct": round(epistemic_dist["F"] / n_comp * 100.0, 2),
        },
        "concentration": {
            "sub_industry_hhi": sub_hhi,
            "sub_industry_regime": _hhi_regime(sub_hhi),
            "sub_industry_cr3_pct": cr3_sub,
            "spatial_district_hhi": spatial_hhi,
            "spatial_gini": spatial_gini,
            "spatial_cr3_pct": cr3_spatial,
        },
        "supply_chain": {
            "upstream": upstream,
            "midstream": midstream,
            "downstream": downstream,
            "support": support,
            "unverified_bot": chain_bot,
            "upstream_share_pct": round(upstream / verified_chain_total * 100.0, 2),
            "midstream_share_pct": round(midstream / verified_chain_total * 100.0, 2),
            "downstream_share_pct": round(downstream / verified_chain_total * 100.0, 2),
            "bottleneck_hint": (
                "上游核心部件占比偏低（存在强链补链缺口）"
                if (upstream / verified_chain_total) < 0.25
                else "上中下游分布相对均衡"
            ),
        },
        "distributions": {
            "epistemic_overall": dict(epistemic_dist),
            "sub_industry": sub_dist.most_common(15),
            "district": district_dist.most_common(15),
            "chain": chain_dist.most_common(10),
            "application_scenario": scenario_dist.most_common(16),
            "size_class": size_dist.most_common(8),
            "founding_cohorts": list(cohort_dist.items()),
            "verification_tiers": dict(tier_dist),
            "entity_types": other_entities.most_common(10),
            "edge_types": edge_types.most_common(15),
        },
        "district_profiles": district_profiles,
        "field_ledger_summary": {k: dict(v) for k, v in sorted(field_state_matrix.items())},
        "risk_alerts": risk_companies,
        "conflict_alerts": conflict_companies,
        "companies_ranked": sorted(company_rows, key=lambda x: (-x["verified_fields"], -x["confidence"], x["name"])),
    }
