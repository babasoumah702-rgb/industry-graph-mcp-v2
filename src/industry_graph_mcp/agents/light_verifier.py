"""Light-tier verification (1 search + discovery evidence -> Belnap corroboration) + deep-tier prioritization."""

from __future__ import annotations

from typing import Any

from industry_graph_mcp.agents.common import (
    extract_claims_from_blob,
    extract_risk_claims_from_blob,
    hit_mentions_company,
)
from industry_graph_mcp.connectors import ConnectorRegistry
from industry_graph_mcp.consensus.belnap_verifier import (
    CompanyConsensusResult,
    EvidenceClaim,
    corroborate_company_claims,
)
from industry_graph_mcp.discovery.names import mask_other_companies
from industry_graph_mcp.discovery.scale import infer_company_scale
from industry_graph_mcp.taxonomy import classify_application_scenario, classify_industry_strict
from industry_graph_mcp.validators import clean_company_name


class LightVerifier:
    """Fast 1-query verification tier enabling full-roster coverage of 300-1000 SMBs."""

    agent_id = "agent_light_verifier"

    async def verify_company(
        self,
        company_name: str,
        *,
        region: str,
        industry: str,
        connectors: ConnectorRegistry,
        candidate_meta: dict[str, Any] | None = None,
    ) -> CompanyConsensusResult:
        cname = clean_company_name(company_name)
        meta = candidate_meta or {}
        claims: list[EvidenceClaim] = []
        blobs: list[str] = []

        # 1. Local table & optional enterprise API direct check (zero external scraping cost)
        for conn_type, conn in (
            ("gov_api", connectors.enterprise_api),
            ("local_master_db", connectors.local_tabular),
        ):
            if not conn.status().active:
                continue
            rec = await conn.lookup_company(cname, region=region)
            if rec:
                src_url = str(rec.get("source_url") or f"{conn.name}://{cname}")
                for fname in (
                    "credit_code",
                    "legal_person",
                    "establish_date",
                    "registered_capital_wan",
                    "district",
                    "street",
                    "address",
                    "phone",
                    "core_tech",
                    "sub_industry",
                    "industry_chain",
                    "qualifications",
                    "honors",
                ):
                    val = str(rec.get(fname) or "").strip()
                    if val:
                        claims.append(
                            EvidenceClaim(
                                field_name=fname,
                                value=val,
                                agent_id=self.agent_id,
                                source_type=conn_type,
                                url=src_url,
                                excerpt=f"{fname}={val}",
                            )
                        )

        # 2. Ingest pre-collected discovery snippets
        for ev in meta.get("evidence") or []:
            title = str(ev.get("title") or "")
            snippet = str(ev.get("snippet") or "")
            url = str(ev.get("url") or "")
            auth_type = str(ev.get("authority") or "web_search")
            blob = f"{title}\n{snippet}"
            blobs.append(blob)
            if hit_mentions_company(cname, title, snippet):
                claims.extend(
                    extract_claims_from_blob(
                        cname,
                        blob,
                        agent_id="discovery_seed",
                        source_type=auth_type,
                        url=url,
                        region=region,
                        industry=industry,
                    )
                )

        # 3. Exactly 1 targeted public search query for registry & business scope
        hits = await connectors.open_web.search(f"{cname} 成立 注册资本 经营范围", num=5)
        for h in hits:
            if not hit_mentions_company(cname, h.title, h.snippet):
                continue
            blob = f"{h.title}\n{h.snippet}"
            blobs.append(blob)
            claims.extend(
                extract_claims_from_blob(
                    cname,
                    blob,
                    agent_id=self.agent_id,
                    source_type=h.authority_type,
                    url=h.url,
                    region=region,
                    industry=industry,
                )
            )
            r_claims, _ = extract_risk_claims_from_blob(
                cname,
                blob,
                agent_id=self.agent_id,
                source_type=h.authority_type,
                url=h.url,
            )
            claims.extend(r_claims)

        consensus = corroborate_company_claims(cname, claims)
        props = consensus.verified_properties
        tax = classify_industry_strict(cname, props, industry_hint=industry)
        if not props.get("sub_industry"):
            props["sub_industry"] = tax["sub_industry"]
        if not props.get("industry_chain"):
            props["industry_chain"] = tax["industry_chain"]
        props["classify_reason"] = tax["classify_reason"]
        sc_meta = classify_application_scenario(cname, props, industry_hint=industry)
        props["application_scenario"] = sc_meta["application_scenario"]
        props["scenario_reason"] = sc_meta["scenario_reason"]

        masked_blobs = [mask_other_companies(b, cname, city=region) for b in blobs]
        scale = infer_company_scale(cname, masked_blobs)
        size_class = scale["size_class"] if scale["size_class"] != "unknown" else str(meta.get("size_class") or "unknown")
        size_basis = scale["size_basis"] if scale["size_basis"] != "none" else str(meta.get("size_basis") or "none")
        op_status = scale["operating_status"] or str(meta.get("status_hint") or "")

        props["verification_tier"] = "light"
        props["discovery_channels"] = ",".join(meta.get("channels") or [])
        props["size_class"] = size_class
        props["size_basis"] = size_basis
        props["relevance"] = str(meta.get("relevance") or "")
        props["operating_status"] = op_status
        return consensus


def pick_deep_candidates(
    items: list[tuple[dict[str, Any], CompanyConsensusResult]],
    deep_top: int = 60,
) -> list[dict[str, Any]]:
    """
    Prioritize candidates for expensive 4-agent deep verification:
    1) relevance: core > related
    2) highest BOT field count (most missing fields worth filling)
    3) micro/small/unknown firms prioritized ahead of well-known large firms
    """
    rel_rank = {"core": 0, "related": 1, "excluded": 9}
    size_rank = {"micro": 0, "small": 1, "unknown": 2, "medium": 3, "large": 4}

    def _score(pair: tuple[dict[str, Any], CompanyConsensusResult]) -> tuple[int, int, int, int]:
        meta, cons = pair
        r = rel_rank.get(str(meta.get("relevance") or "related"), 1)
        bot_count = sum(1 for v in cons.field_verdicts.values() if v.state == "BOT")
        s_val = str(cons.verified_properties.get("size_class") or meta.get("size_class") or "unknown")
        s = size_rank.get(s_val, 2)
        ev_cnt = int(meta.get("evidence_count") or 0)
        return (r, -bot_count, s, -ev_cnt)

    ranked = sorted(items, key=_score)
    return [meta for meta, _ in ranked[: max(0, deep_top)]]
