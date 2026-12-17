"""Hierarchical 4-level industry KG builder & tree serializer:
Root (Scope) -> L1 (上游/中游/下游) -> L2 (领域 Domain) -> L3 (应用场景 ApplicationScenario) -> L4 (企业 Company) -> L5 (关联实体).
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from industry_graph_mcp.schema import normalize_props
from industry_graph_mcp.taxonomy import (
    CHAIN_PRIMARY_TIERS,
    UNVERIFIED_CHAIN_TIER,
    UNVERIFIED_SCENARIO,
    UNVERIFIED_SUB,
    classify_application_scenario,
    normalize_chain_tier,
)

_AUX_REL_TYPES = {"LOCATED_IN", "WON_TENDER", "HOLDS_PATENT", "HAS_RISK"}
_AUX_REL_CN = {
    "LOCATED_IN": "所属区县",
    "WON_TENDER": "中标采购",
    "HOLDS_PATENT": "持有专利",
    "HAS_RISK": "司法风险",
}


def attach_company_hierarchy(
    store,
    *,
    scope: str,
    company_name: str,
    props: dict[str, Any],
    region: str = "",
    industry: str = "",
) -> None:
    """Idempotently attach a single Company to Root -> ChainStage -> Domain -> ApplicationScenario."""
    root_id = f"图谱_{scope}"
    store.upsert_node(
        root_id,
        labels=["ScopeRoot"],
        properties={"name": scope, "region": region, "industry": industry, "level": 0},
        scope=scope,
    )
    for idx, tier_name in enumerate(CHAIN_PRIMARY_TIERS, 1):
        tier_id = f"环节_{tier_name}"
        store.upsert_node(
            tier_id,
            labels=["ChainStage"],
            properties={"name": tier_name, "level": 1, "order": idx},
            scope=scope,
        )
        store.add_relation(root_id, tier_id, "HAS_CHAIN_STAGE", {"level": 1}, scope=scope)

    tier = normalize_chain_tier(str(props.get("industry_chain") or ""))
    tier_id = f"环节_{tier}"
    if tier == UNVERIFIED_CHAIN_TIER:
        store.upsert_node(
            tier_id,
            labels=["ChainStage"],
            properties={"name": tier, "level": 1, "order": 9},
            scope=scope,
        )
        store.add_relation(root_id, tier_id, "HAS_CHAIN_STAGE", {"level": 1}, scope=scope)

    domain = str(props.get("sub_industry") or "").strip() or UNVERIFIED_SUB
    dom_id = f"领域_{tier}_{domain}"
    store.upsert_node(
        dom_id,
        labels=["Domain", "Industry"],
        properties={"name": domain, "chain_tier": tier, "level": 2},
        scope=scope,
    )
    store.add_relation(tier_id, dom_id, "HAS_DOMAIN", {"level": 2}, scope=scope)

    scenario = str(props.get("application_scenario") or "").strip()
    if not scenario:
        sc_res = classify_application_scenario(company_name, props, industry_hint=industry)
        scenario = sc_res["application_scenario"] or UNVERIFIED_SCENARIO
    scen_id = f"场景_{tier}_{domain}_{scenario}"
    store.upsert_node(
        scen_id,
        labels=["ApplicationScenario"],
        properties={"name": scenario, "domain": domain, "chain_tier": tier, "level": 3},
        scope=scope,
    )
    store.add_relation(dom_id, scen_id, "HAS_SCENARIO", {"level": 3}, scope=scope)
    store.add_relation(
        scen_id,
        company_name,
        "HAS_COMPANY",
        {"level": 4, "epistemic_state": str(props.get("epistemic_overall") or "BOT")},
        scope=scope,
    )


def ensure_hierarchy_in_store(
    store,
    scope: str,
    region: str = "",
    industry: str = "",
) -> dict[str, Any]:
    """Idempotently populate Root -> ChainStage(上游/中游/下游) -> Domain -> Scenario -> Company edges in store."""
    if not region and "_" in scope:
        region, industry = scope.split("_", 1)

    root_id = f"图谱_{scope}"
    store.upsert_node(
        root_id,
        labels=["ScopeRoot"],
        properties={"name": scope, "region": region, "industry": industry, "level": 0},
        scope=scope,
    )
    for idx, tier_name in enumerate(CHAIN_PRIMARY_TIERS, 1):
        tier_id = f"环节_{tier_name}"
        store.upsert_node(
            tier_id,
            labels=["ChainStage"],
            properties={"name": tier_name, "level": 1, "order": idx},
            scope=scope,
        )
        store.add_relation(root_id, tier_id, "HAS_CHAIN_STAGE", {"level": 1}, scope=scope)

    companies = store.query_nodes(label="Company", scope=scope, limit=100000)
    tier_counts: dict[str, int] = {t: 0 for t in CHAIN_PRIMARY_TIERS}
    tier_counts[UNVERIFIED_CHAIN_TIER] = 0
    scenario_updated = 0

    for c in companies:
        cname = str(c["id"])
        raw_props = dict(c.get("properties") or {})
        norm = normalize_props(raw_props)
        if not str(norm.get("application_scenario") or "").strip():
            sc_meta = classify_application_scenario(cname, norm, industry_hint=industry)
            raw_props["application_scenario"] = sc_meta["application_scenario"]
            raw_props["scenario_reason"] = sc_meta["scenario_reason"]
            store.upsert_node(cname, labels=c.get("labels") or ["Company"], properties=raw_props, scope=scope)
            norm["application_scenario"] = sc_meta["application_scenario"]
            scenario_updated += 1

        tier = normalize_chain_tier(str(norm.get("industry_chain") or ""))
        tier_counts[tier] = tier_counts.get(tier, 0) + 1
        attach_company_hierarchy(
            store,
            scope=scope,
            company_name=cname,
            props=norm,
            region=region,
            industry=industry,
        )

    return {
        "scope": scope,
        "companies_linked": len(companies),
        "scenarios_backfilled": scenario_updated,
        "tier_counts": tier_counts,
    }


def _rollup_metrics(node: dict[str, Any]) -> dict[str, int]:
    """Recursively aggregate company & Belnap counts for collapsible tree pills."""
    if node.get("kind") == "Company":
        st = str(node.get("overall_state") or "BOT")
        stats = {
            "company_count": 1,
            "t_count": 1 if st == "T" else 0,
            "top_count": 1 if st == "TOP" else 0,
            "f_count": 1 if st == "F" else 0,
            "bot_count": 1 if st == "BOT" else 0,
        }
        node.update(stats)
        return stats

    if node.get("kind") == "Entity":
        return {"company_count": 0, "t_count": 0, "top_count": 0, "f_count": 0, "bot_count": 0}

    agg = {"company_count": 0, "t_count": 0, "top_count": 0, "f_count": 0, "bot_count": 0}
    for ch in node.get("children") or []:
        sub = _rollup_metrics(ch)
        for k in agg:
            agg[k] += sub[k]
    node.update(agg)
    return agg


def build_hierarchy_tree(
    graph_data: dict[str, Any],
    scope: str,
    region: str = "",
    industry: str = "",
) -> dict[str, Any]:
    """
    Build clean nested JSON tree directly from `export_graph()` output:
      L0 ScopeRoot -> L1 (上游 / 中游 / 下游 / 待核验环节(BOT)) -> L2 Domain -> L3 ApplicationScenario -> L4 Company -> L5 Linked Entities.
    """
    if not region and "_" in scope:
        region, industry = scope.split("_", 1)

    nodes = graph_data.get("nodes") or []
    edges = graph_data.get("edges") or []
    node_by_id: dict[str, dict[str, Any]] = {str(n["id"]): n for n in nodes}

    # Index level-5 linked entities attached directly to each Company (Region, Tender, Patent, RiskEvent)
    aux_by_company: dict[str, list[dict[str, Any]]] = defaultdict(list)
    seen_aux: dict[str, set[str]] = defaultdict(set)
    for e in edges:
        rel_type = str(e.get("rel_type") or "")
        if rel_type not in _AUX_REL_TYPES:
            continue
        src = str(e.get("source_id") or "")
        tgt = str(e.get("target_id") or "")
        if tgt in seen_aux[src]:
            continue
        tgt_node = node_by_id.get(tgt)
        if not tgt_node:
            continue
        seen_aux[src].add(tgt)
        t_labs = tgt_node.get("labels") or ["Entity"]
        lab = next((l for l in t_labs if l in ("RiskEvent", "Tender", "Patent", "Region")), t_labs[0])
        aux_by_company[src].append(
            {
                "id": f"aux::{src}::{tgt}",
                "raw_id": tgt,
                "name": str((tgt_node.get("properties") or {}).get("name") or tgt),
                "kind": "Entity",
                "entity_type": lab,
                "rel_label": _AUX_REL_CN.get(rel_type, rel_type),
                "level": 5,
                "children": [],
            }
        )

    # Bucket all Company nodes cleanly under (tier -> domain -> scenario)
    buckets: dict[str, dict[str, dict[str, list[dict[str, Any]]]]] = {
        t: defaultdict(lambda: defaultdict(list)) for t in CHAIN_PRIMARY_TIERS
    }
    bot_bucket: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))

    for n in nodes:
        if "Company" not in (n.get("labels") or []):
            continue
        cname = str(n["id"])
        p = normalize_props(n.get("properties") or {})
        tier = normalize_chain_tier(str(p.get("industry_chain") or ""))
        domain = str(p.get("sub_industry") or "").strip() or UNVERIFIED_SUB
        scenario = str(p.get("application_scenario") or "").strip()
        if not scenario:
            scenario = classify_application_scenario(cname, p, industry_hint=industry)["application_scenario"]

        comp_item = {
            "id": cname,
            "raw_id": cname,
            "name": str(p.get("name") or cname),
            "kind": "Company",
            "level": 4,
            "overall_state": str(p.get("epistemic_overall") or "BOT"),
            "confidence": round(float(p.get("confidence_score") or 0.0), 3),
            "district": str(p.get("district") or "BOT"),
            "size_class": str(p.get("size_class") or "unknown"),
            "verification_tier": str(p.get("verification_tier") or "light"),
            "verified_fields": int(p.get("verified_field_count") or 0),
            "children": aux_by_company.get(cname, []),
        }
        if tier in buckets:
            buckets[tier][domain][scenario].append(comp_item)
        else:
            bot_bucket[domain][scenario].append(comp_item)

    def _build_domain_children(dom_map: dict[str, dict[str, list[dict[str, Any]]]], tier_name: str) -> list[dict[str, Any]]:
        dom_nodes: list[dict[str, Any]] = []
        for dom_name, scen_map in dom_map.items():
            scen_nodes: list[dict[str, Any]] = []
            for scen_name, comps in scen_map.items():
                comps_sorted = sorted(
                    comps,
                    key=lambda x: (
                        {"T": 0, "TOP": 1, "F": 2, "BOT": 3}.get(x["overall_state"], 9),
                        -x["verified_fields"],
                        x["name"],
                    ),
                )
                scen_nodes.append(
                    {
                        "id": f"场景_{tier_name}_{dom_name}_{scen_name}",
                        "name": scen_name,
                        "kind": "ApplicationScenario",
                        "level": 3,
                        "children": comps_sorted,
                    }
                )
            scen_nodes.sort(key=lambda s: (-sum(1 for _ in s["children"]), s["name"]))
            dom_nodes.append(
                {
                    "id": f"领域_{tier_name}_{dom_name}",
                    "name": dom_name,
                    "kind": "Domain",
                    "level": 2,
                    "children": scen_nodes,
                }
            )
        dom_nodes.sort(key=lambda d: (-sum(len(s["children"]) for s in d["children"]), d["name"]))
        return dom_nodes

    l1_children: list[dict[str, Any]] = []
    for tier_name in CHAIN_PRIMARY_TIERS:
        l1_children.append(
            {
                "id": f"环节_{tier_name}",
                "name": tier_name,
                "kind": "ChainStage",
                "level": 1,
                "children": _build_domain_children(buckets[tier_name], tier_name),
            }
        )
    if bot_bucket:
        l1_children.append(
            {
                "id": f"环节_{UNVERIFIED_CHAIN_TIER}",
                "name": UNVERIFIED_CHAIN_TIER,
                "kind": "ChainStage",
                "level": 1,
                "children": _build_domain_children(bot_bucket, UNVERIFIED_CHAIN_TIER),
            }
        )

    root: dict[str, Any] = {
        "id": f"图谱_{scope}",
        "name": f"{region} · {industry}" if region and industry else scope,
        "kind": "ScopeRoot",
        "level": 0,
        "children": l1_children,
    }
    _rollup_metrics(root)
    return root
