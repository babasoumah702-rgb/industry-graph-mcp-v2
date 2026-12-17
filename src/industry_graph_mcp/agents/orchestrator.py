"""Multi-Agent Discovery & Belnap Four-Valued Cross-Verification Orchestrator."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Callable

from industry_graph_mcp.agents.light_verifier import LightVerifier, pick_deep_candidates
from industry_graph_mcp.agents.specialists import (
    AgentOutput,
    BusinessProductAgent,
    PolicyTenderPatentAgent,
    RegistryGovAgent,
    RiskComplianceAgent,
)
from industry_graph_mcp.connectors import ConnectorRegistry
from industry_graph_mcp.consensus.belnap_verifier import (
    CompanyConsensusResult,
    EvidenceClaim,
    corroborate_company_claims,
)
from industry_graph_mcp.discovery.names import (
    _NAME_RE,
    _is_regional_candidate,
    extract_company_names,
)
from industry_graph_mcp.discovery.smb_engine import SmbDiscoveryEngine
from industry_graph_mcp.geo_registry import PROVINCE_CITIES, parse_region_hierarchy
from industry_graph_mcp.graph.tree_builder import attach_company_hierarchy
from industry_graph_mcp.steering.policy_memory import SearchPolicyMemory
from industry_graph_mcp.taxonomy import (
    classify_application_scenario,
    classify_industry_strict,
    expansion_keywords_for_industry,
)
from industry_graph_mcp.validators import clean_company_name


class MultiAgentOrchestrator:
    """Coordinates SMB multi-channel discovery + LightVerifier + 4-agent deep corroboration."""

    def __init__(
        self,
        connectors: ConnectorRegistry | None = None,
        policy_memory: SearchPolicyMemory | None = None,
    ) -> None:
        self.connectors = connectors or ConnectorRegistry()
        self.policy_memory = policy_memory or SearchPolicyMemory()
        self.light_verifier = LightVerifier()
        self.agents = [
            RegistryGovAgent(),
            BusinessProductAgent(),
            PolicyTenderPatentAgent(),
            RiskComplianceAgent(),
        ]

    async def _discover_classic(
        self,
        region: str,
        industry: str,
        max_companies: int = 300,
        *,
        maximize: bool = True,
        fetch_top_pages: int = 18,
        regional_only: bool = True,
    ) -> dict[str, Any]:
        geo = parse_region_hierarchy(region)
        loc = geo["search_prefix"] or region
        prov = geo.get("province", "")
        lenses = expansion_keywords_for_industry(industry)

        queries = [
            f"{loc} {industry} 重点企业 名单",
            f"{loc} {industry} 专精特新 企业",
            f"{loc} {industry} 产业协会 会员 企业",
            f"{loc} {industry} 产业链 企业 名录 site:gov.cn",
            f"{loc} {industry} 政策 规划 意见 site:gov.cn",
            f"{loc} {industry} 招标 中标 企业",
            f"{loc} {industry} 榜单 领军 企业",
        ] + [f"{loc} {lens} 企业 名单" for lens in lenses[: (6 if maximize else 3)]]

        if maximize and prov and prov in PROVINCE_CITIES:
            city_districts = [p for p in PROVINCE_CITIES[prov] if p.endswith(("区", "新区", "园区"))]
            if geo.get("city") in ("深圳", "广州", "北京", "上海", "苏州", "杭州", "成都", "武汉"):
                for d in city_districts[:8]:
                    queries.append(f"{loc} {d} {industry} 企业")

        tasks = [self.connectors.open_web.search(q, num=12) for q in queries]
        if self.connectors.enterprise_api.status().active:
            tasks.append(self.connectors.enterprise_api.search(f"{loc} {industry}", num=50))
        if self.connectors.local_tabular.status().active:
            tasks.append(self.connectors.local_tabular.search(industry, num=max_companies))

        results = await asyncio.gather(*tasks, return_exceptions=True)

        candidates: dict[str, list[dict[str, str]]] = {}
        policies: list[dict[str, str]] = []
        page_urls: list[tuple[int, str, str]] = []
        seen_urls: set[str] = set()

        for res in results:
            if isinstance(res, BaseException):
                continue
            for hit in res:
                if "政策" in hit.query or "规划" in hit.query or ".gov.cn" in hit.url:
                    if len(policies) < 15 and hit.title:
                        policies.append({"title": hit.title, "url": hit.url, "snippet": hit.snippet[:200]})
                for cname in extract_company_names(hit.title, hit.snippet, limit=max_companies):
                    candidates.setdefault(cname, []).append(
                        {"query": hit.query, "url": hit.url, "title": hit.title, "snippet": hit.snippet[:200], "authority": hit.authority_type}
                    )
                if hit.url and hit.url not in seen_urls and not hit.url.lower().endswith((".pdf", ".doc", ".docx", ".xls", ".xlsx")):
                    seen_urls.add(hit.url)
                    score = sum(
                        2 if k in (hit.title + hit.url) else 0
                        for k in ("名单", "名录", "企业", "会员", "百强", "专精特新", "gov.cn", "协会", "榜单")
                    )
                    page_urls.append((score, hit.url, hit.title))

        fetched_pages = 0
        if fetch_top_pages > 0 and page_urls:
            page_urls.sort(key=lambda t: -t[0])
            top_urls = [u for _, u, _ in page_urls[:fetch_top_pages]]
            docs = await asyncio.gather(
                *[self.connectors.open_web.fetch(u, max_chars=25000) for u in top_urls],
                return_exceptions=True,
            )
            for doc in docs:
                if isinstance(doc, BaseException) or not getattr(doc, "content", ""):
                    continue
                fetched_pages += 1
                page_txt = f"{doc.title}\n{doc.content}"
                for cname in extract_company_names(page_txt, limit=max_companies):
                    candidates.setdefault(cname, []).append(
                        {"query": "deep_page_fetch", "url": doc.url, "title": doc.title or doc.url, "snippet": page_txt[:220], "authority": "web_search"}
                    )

        if regional_only:
            filtered = {
                cname: evs
                for cname, evs in candidates.items()
                if _is_regional_candidate(cname, loc, prov, [e.get("title", "") + e.get("snippet", "") for e in evs])
            }
            if filtered:
                candidates = filtered

        ordered = sorted(candidates.keys(), key=lambda k: -len(candidates[k]))[:max_companies]
        return {
            "region_resolved": geo,
            "industry": industry,
            "queries_executed": len(queries),
            "pages_deep_fetched": fetched_pages,
            "discovered_count": len(ordered),
            "companies": [{"name": c, "seed_hits": candidates[c][:3]} for c in ordered],
            "policy_leads": policies,
        }

    async def discover_nationwide(
        self,
        region: str,
        industry: str,
        max_companies: int = 300,
        *,
        maximize: bool = True,
        fetch_top_pages: int = 18,
        regional_only: bool = True,
        mode: str = "smb",
        query_budget: int = 60,
        snowball_rounds: int = 2,
        log_dir: Path | None = None,
    ) -> dict[str, Any]:
        """Discover enterprise candidates & sector policies (`smb` 7-channel engine or `classic`)."""
        if mode == "classic":
            return await self._discover_classic(
                region,
                industry,
                max_companies=max_companies,
                maximize=maximize,
                fetch_top_pages=fetch_top_pages,
                regional_only=regional_only,
            )
        engine = SmbDiscoveryEngine(self.connectors, policy_memory=self.policy_memory)
        return await engine.run(
            region,
            industry,
            query_budget=query_budget if maximize else max(14, query_budget // 2),
            max_companies=max_companies,
            snowball_rounds=snowball_rounds if maximize else 0,
            fetch_docs=fetch_top_pages,
            page_depth=2 if maximize else 1,
            log_dir=log_dir,
        )

    async def research_company(
        self,
        company_name: str,
        *,
        region: str = "",
        industry: str = "",
        base_props: dict[str, Any] | None = None,
        store=None,
        scope: str = "default",
        verification_tier: str = "deep",
        candidate_meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Run all 4 specialist agents in parallel, arbitrate via Belnap, and persist KG + evidence."""
        cname = clean_company_name(company_name)
        outputs: list[AgentOutput] = await asyncio.gather(
            *[
                ag.collect(cname, region=region, industry=industry, connectors=self.connectors)
                for ag in self.agents
            ]
        )

        all_claims: list[EvidenceClaim] = []
        extra_entities: list[dict[str, Any]] = []
        extra_relations: list[dict[str, Any]] = []
        agent_stats: dict[str, Any] = {}

        for out in outputs:
            all_claims.extend(out.claims)
            extra_entities.extend(out.entities)
            extra_relations.extend(out.relations)
            agent_stats[out.agent_id] = {
                "claims": len(out.claims),
                "entities": len(out.entities),
                "notes": out.notes,
            }

        consensus: CompanyConsensusResult = corroborate_company_claims(cname, all_claims, base_props=base_props)
        props = consensus.verified_properties
        tax = classify_industry_strict(cname, props, industry_hint=industry)
        if not props.get("sub_industry"):
            props["sub_industry"] = tax["sub_industry"]
        if not props.get("industry_chain"):
            props["industry_chain"] = tax["industry_chain"]
        props["classify_reason"] = tax["classify_reason"]
        sc_meta = classify_application_scenario(cname, props, industry_hint=industry)
        if not props.get("application_scenario"):
            props["application_scenario"] = sc_meta["application_scenario"]
        props["scenario_reason"] = sc_meta["scenario_reason"]

        meta = candidate_meta or {}
        props["verification_tier"] = verification_tier
        if meta.get("channels") and not props.get("discovery_channels"):
            props["discovery_channels"] = ",".join(meta["channels"])
        if meta.get("size_class") and not props.get("size_class"):
            props["size_class"] = meta["size_class"]
        if meta.get("size_basis") and not props.get("size_basis"):
            props["size_basis"] = meta["size_basis"]
        if meta.get("relevance") and not props.get("relevance"):
            props["relevance"] = meta["relevance"]
        if meta.get("status_hint") and not props.get("operating_status"):
            props["operating_status"] = meta["status_hint"]

        if store is not None:
            self._persist_consensus(
                store=store,
                scope=scope,
                region=region,
                industry=industry,
                consensus=consensus,
                extra_entities=extra_entities,
                extra_relations=extra_relations,
            )

        if self.policy_memory is not None and consensus.overall_state == "T" and meta.get("evidence"):
            ev0 = meta["evidence"][0]
            self.policy_memory.update(
                str(ev0.get("channel") or "deep"),
                str(ev0.get("template_id") or "deep_corroborate"),
                str(ev0.get("engine") or "auto"),
                verified_T=1,
                tries_delta=0,
                auto_save=False,
            )

        return {
            "consensus": consensus.to_dict(),
            "agent_stats": agent_stats,
            "extra_entities": len(extra_entities),
            "extra_relations": len(extra_relations),
        }

    def _persist_consensus(
        self,
        *,
        store,
        scope: str,
        region: str,
        industry: str = "",
        consensus: CompanyConsensusResult,
        extra_entities: list[dict[str, Any]],
        extra_relations: list[dict[str, Any]],
    ) -> None:
        cname = consensus.company_name
        props = consensus.verified_properties
        store.upsert_node(cname, labels=["Company"], properties=props, scope=scope)
        attach_company_hierarchy(
            store,
            scope=scope,
            company_name=cname,
            props=props,
            region=region,
            industry=industry,
        )

        dist = str(props.get("district") or "").strip()
        reg_label = dist or parse_region_hierarchy(region).get("city", "")
        if reg_label:
            reg_id = f"区域_{reg_label}"
            store.upsert_node(reg_id, labels=["Region"], properties={"name": reg_label}, scope=scope)
            store.add_relation(
                cname,
                reg_id,
                "LOCATED_IN",
                {"epistemic_state": consensus.field_verdicts["district"].state},
                scope=scope,
            )

        sub = str(props.get("sub_industry") or "")
        if sub and "BOT" not in sub and "待细分核验" not in sub:
            sub_id = f"赛道_{sub}"
            store.upsert_node(sub_id, labels=["Industry"], properties={"name": sub}, scope=scope)
            store.add_relation(
                cname,
                sub_id,
                "IN_SUB_INDUSTRY",
                {"chain": props.get("industry_chain", ""), "epistemic_state": consensus.field_verdicts["sub_industry"].state},
                scope=scope,
            )

        for ent in extra_entities:
            store.upsert_node(ent["id"], labels=ent["labels"], properties=ent["properties"], scope=scope)
        for rel in extra_relations:
            store.add_relation(
                rel["source_id"],
                rel["target_id"],
                rel["rel_type"],
                rel.get("properties") or {},
                scope=scope,
            )

        if hasattr(store, "record_consensus_ledger"):
            store.record_consensus_ledger(scope=scope, consensus=consensus)

    async def research_batch(
        self,
        company_names: list[str],
        *,
        region: str,
        industry: str,
        scope: str,
        store,
        concurrency: int = 4,
        meta_by_name: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Run bounded parallel multi-agent corroboration across many enterprises."""
        sem = asyncio.Semaphore(max(1, concurrency))
        results: list[dict[str, Any]] = []
        meta_map = meta_by_name or {}

        async def _one(name: str) -> None:
            async with sem:
                res = await self.research_company(
                    name,
                    region=region,
                    industry=industry,
                    store=store,
                    scope=scope,
                    verification_tier="deep",
                    candidate_meta=meta_map.get(name),
                )
                results.append(res)

        await asyncio.gather(*[_one(n) for n in company_names])
        state_hist = {"T": 0, "F": 0, "BOT": 0, "TOP": 0}
        for r in results:
            st = r["consensus"]["overall_state"]
            state_hist[st] = state_hist.get(st, 0) + 1
        return {
            "scope": scope,
            "processed": len(results),
            "overall_state_distribution": state_hist,
        }

    async def survey_full(
        self,
        region: str,
        industry: str,
        *,
        store,
        scope: str,
        query_budget: int = 120,
        max_companies: int = 1000,
        deep_top: int = 60,
        concurrency: int = 6,
        log_dir: Path | None = None,
        progress_cb: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Two-tier panoramic pipeline: 7-channel SMB discovery -> LightVerifier on all -> 4-Agent Deep on top-K."""
        disc = await self.discover_nationwide(
            region,
            industry,
            max_companies=max_companies,
            maximize=True,
            fetch_top_pages=20,
            regional_only=True,
            mode="smb",
            query_budget=query_budget,
            snowball_rounds=2,
            log_dir=log_dir,
        )
        all_candidates: list[dict[str, Any]] = disc.get("companies") or []
        active_candidates = [c for c in all_candidates if c.get("relevance") != "excluded"]
        excluded_count = len(all_candidates) - len(active_candidates)

        if progress_cb:
            progress_cb({"phase": "light_verification", "active": len(active_candidates), "excluded": excluded_count})

        sem = asyncio.Semaphore(max(1, concurrency))
        light_pairs: list[tuple[dict[str, Any], CompanyConsensusResult]] = []

        async def _verify_light(meta: dict[str, Any]) -> None:
            async with sem:
                cons = await self.light_verifier.verify_company(
                    meta["name"],
                    region=region,
                    industry=industry,
                    connectors=self.connectors,
                    candidate_meta=meta,
                )
                light_pairs.append((meta, cons))

        await asyncio.gather(*[_verify_light(c) for c in active_candidates])

        # Persist all light-verified firms
        for _meta, cons in light_pairs:
            self._persist_consensus(
                store=store,
                scope=scope,
                region=region,
                industry=industry,
                consensus=cons,
                extra_entities=[],
                extra_relations=[],
            )

        # Select top deep_top candidates prioritizing core + missing BOT + micro/small firms
        deep_metas = pick_deep_candidates(light_pairs, deep_top=deep_top)
        deep_names = [m["name"] for m in deep_metas]
        meta_by_name = {m["name"]: m for m in deep_metas}

        if progress_cb:
            progress_cb({"phase": "deep_verification", "deep_count": len(deep_names)})

        deep_batch = await self.research_batch(
            deep_names,
            region=region,
            industry=industry,
            scope=scope,
            store=store,
            concurrency=max(1, min(6, concurrency)),
            meta_by_name=meta_by_name,
        )
        if self.policy_memory is not None:
            self.policy_memory.save()

        # Recompute final overall epistemic state distribution in store
        state_hist = {"T": 0, "F": 0, "BOT": 0, "TOP": 0}
        final_nodes = store.query_nodes(label="Company", scope=scope, limit=5000)
        for n in final_nodes:
            st = str((n.get("properties") or {}).get("epistemic_overall") or "BOT")
            state_hist[st] = state_hist.get(st, 0) + 1

        engine_health = self.connectors.open_web.engine_health() if hasattr(self.connectors.open_web, "engine_health") else {}

        return {
            "scope": scope,
            "queries_executed": disc.get("queries_executed", 0),
            "pages_deep_fetched": disc.get("pages_deep_fetched", 0),
            "discovered_total": len(all_candidates),
            "excluded_count": excluded_count,
            "light_verified": len(light_pairs),
            "deep_verified": deep_batch.get("processed", 0),
            "deep_sample": deep_names[:15],
            "overall_state_distribution": state_hist,
            "channel_stats": disc.get("channel_stats", {}),
            "size_distribution": disc.get("size_distribution", {}),
            "relevance_distribution": disc.get("relevance_distribution", {}),
            "snowball_terms": disc.get("snowball_terms", []),
            "policy_leads_count": len(disc.get("policy_leads", [])),
            "policy_leads_sample": disc.get("policy_leads", [])[:5],
            "engine_health": engine_health,
            "query_log_path": disc.get("query_log_path", ""),
            "companies_all": [c["name"] for c in active_candidates],
            "companies_detail": active_candidates,
        }


__all__ = [
    "MultiAgentOrchestrator",
    "_NAME_RE",
    "_is_regional_candidate",
    "extract_company_names",
]
