"""Four independent specialized collection agents running asynchronously."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from industry_graph_mcp.agents.common import extract_claims_from_blob, extract_risk_claims_from_blob, hit_mentions_company
from industry_graph_mcp.connectors import ConnectorRegistry
from industry_graph_mcp.connectors.open_web import is_no_fetch_domain
from industry_graph_mcp.consensus.belnap_verifier import EvidenceClaim


@dataclass
class AgentOutput:
    agent_id: str
    claims: list[EvidenceClaim] = field(default_factory=list)
    entities: list[dict[str, Any]] = field(default_factory=list)
    relations: list[dict[str, Any]] = field(default_factory=list)
    notes: str = ""


class RegistryGovAgent:
    """Agent 1: Corroborates legal registry identity, USCC, legal person, capital, and address."""

    agent_id = "agent_registry_gov"

    async def collect(
        self,
        company_name: str,
        *,
        region: str,
        industry: str,
        connectors: ConnectorRegistry,
    ) -> AgentOutput:
        claims: list[EvidenceClaim] = []
        # 1. Check structured Enterprise API or Local Master Table first
        for conn_type, conn in (
            ("gov_api", connectors.enterprise_api),
            ("local_master_db", connectors.local_tabular),
        ):
            rec = await conn.lookup_company(company_name, region=region)
            if rec:
                src_url = str(rec.get("source_url") or f"{conn.name}://{company_name}")
                for fname in (
                    "credit_code",
                    "legal_person",
                    "establish_date",
                    "registered_capital_wan",
                    "district",
                    "street",
                    "address",
                    "phone",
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

        # 2. Public registry search
        hits = await connectors.open_web.search(f"{company_name} 统一社会信用代码 法定代表人 注册资本", num=5)
        matched_hits = [h for h in hits if hit_mentions_company(company_name, h.title, h.snippet)]
        for h in matched_hits[:4]:
            blob = f"{h.title}\n{h.snippet}"
            claims.extend(
                extract_claims_from_blob(
                    company_name,
                    blob,
                    agent_id=self.agent_id,
                    source_type=h.authority_type,
                    url=h.url,
                    region=region,
                    industry=industry,
                )
            )
        fetchable_reg = next((h for h in matched_hits if h.url and not is_no_fetch_domain(h.url)), None)
        if fetchable_reg is not None:
            doc = await connectors.open_web.fetch(fetchable_reg.url, max_chars=5000)
            if doc.content and hit_mentions_company(company_name, doc.title, doc.content):
                claims.extend(
                    extract_claims_from_blob(
                        company_name,
                        f"{doc.title}\n{doc.content}",
                        agent_id=self.agent_id,
                        source_type=fetchable_reg.authority_type,
                        url=doc.url,
                        region=region,
                        industry=industry,
                    )
                )
        return AgentOutput(agent_id=self.agent_id, claims=claims, notes=f"hits={len(hits)}")


class BusinessProductAgent:
    """Agent 2: Independent agent verifying core products, value-chain position, and qualifications."""

    agent_id = "agent_business_product"

    async def collect(
        self,
        company_name: str,
        *,
        region: str,
        industry: str,
        connectors: ConnectorRegistry,
    ) -> AgentOutput:
        claims: list[EvidenceClaim] = []
        # Cross-check local table business metadata if present
        rec = await connectors.local_tabular.lookup_company(company_name, region=region)
        if rec:
            for fname in ("core_tech", "sub_industry", "industry_chain", "qualifications", "registered_capital_wan", "legal_person"):
                val = str(rec.get(fname) or "").strip()
                if val:
                    claims.append(
                        EvidenceClaim(
                            field_name=fname,
                            value=val,
                            agent_id=self.agent_id,
                            source_type="local_master_db",
                            url=f"local://master_table/{company_name}",
                            excerpt=val[:120],
                        )
                    )

        hits = await connectors.open_web.search(f"{company_name} 官网 主营产品 核心技术 专精特新", num=5)
        matched_hits = [h for h in hits if hit_mentions_company(company_name, h.title, h.snippet)]
        for h in matched_hits[:4]:
            blob = f"{h.title}\n{h.snippet}"
            stype = "company_official" if "官网" in (h.title or "") else h.authority_type
            claims.extend(
                extract_claims_from_blob(
                    company_name,
                    blob,
                    agent_id=self.agent_id,
                    source_type=stype,
                    url=h.url,
                    region=region,
                    industry=industry,
                )
            )
        fetchable_biz = next((h for h in matched_hits if h.url and not is_no_fetch_domain(h.url)), None)
        if fetchable_biz is not None:
            doc = await connectors.open_web.fetch(fetchable_biz.url, max_chars=5000)
            if doc.content and hit_mentions_company(company_name, doc.title, doc.content):
                claims.extend(
                    extract_claims_from_blob(
                        company_name,
                        f"{doc.title}\n{doc.content}",
                        agent_id=self.agent_id,
                        source_type="company_official",
                        url=doc.url,
                        region=region,
                        industry=industry,
                    )
                )
        return AgentOutput(agent_id=self.agent_id, claims=claims, notes=f"hits={len(hits)}")


class PolicyTenderPatentAgent:
    """Agent 3: Collects tenders, patents, honors, and policy mentions as heterogeneous graph edges."""

    agent_id = "agent_policy_tender_patent"

    async def collect(
        self,
        company_name: str,
        *,
        region: str,
        industry: str,
        connectors: ConnectorRegistry,
    ) -> AgentOutput:
        claims: list[EvidenceClaim] = []
        entities: list[dict[str, Any]] = []
        relations: list[dict[str, Any]] = []

        rec = await connectors.local_tabular.lookup_company(company_name, region=region)
        if rec:
            for fname in ("patents", "honors"):
                val = str(rec.get(fname) or "").strip()
                if val:
                    claims.append(
                        EvidenceClaim(
                            field_name=fname,
                            value=val,
                            agent_id=self.agent_id,
                            source_type="local_master_db",
                            url=f"local://master_table/{company_name}",
                            excerpt=val,
                        )
                    )

        t_hits = await connectors.open_web.search(f"{company_name} 中标 专利 补贴", num=5)
        for h in [x for x in t_hits if hit_mentions_company(company_name, x.title, x.snippet)][:4]:
            blob = f"{h.title}\n{h.snippet}"
            claims.extend(
                extract_claims_from_blob(
                    company_name,
                    blob,
                    agent_id=self.agent_id,
                    source_type=h.authority_type,
                    url=h.url,
                    region=region,
                    industry=industry,
                )
            )
            if any(k in blob for k in ("中标", "采购", "招标")):
                tid = f"招标_{(h.title or company_name)[:28]}"
                entities.append(
                    {"id": tid, "labels": ["Tender"], "properties": {"name": h.title[:80], "url": h.url, "snippet": h.snippet[:180]}}
                )
                relations.append({"source_id": company_name, "target_id": tid, "rel_type": "WON_TENDER", "properties": {"url": h.url}})
            elif "专利" in blob:
                pid = f"专利_{company_name[:18]}"
                entities.append(
                    {"id": pid, "labels": ["Patent"], "properties": {"name": f"{company_name}专利线索", "url": h.url, "snippet": h.snippet[:180]}}
                )
                relations.append({"source_id": company_name, "target_id": pid, "rel_type": "HOLDS_PATENT", "properties": {"url": h.url}})

        return AgentOutput(
            agent_id=self.agent_id,
            claims=claims,
            entities=entities,
            relations=relations,
            notes=f"hits={len(t_hits)}",
        )


class RiskComplianceAgent:
    """Agent 4: Explicitly checks judicial, enforcement, credit-blacklist & administrative penalty cues."""

    agent_id = "agent_risk_compliance"

    async def collect(
        self,
        company_name: str,
        *,
        region: str,
        industry: str,
        connectors: ConnectorRegistry,
    ) -> AgentOutput:
        claims: list[EvidenceClaim] = []
        entities: list[dict[str, Any]] = []
        relations: list[dict[str, Any]] = []

        rec = await connectors.local_tabular.lookup_company(company_name, region=region)
        if rec and str(rec.get("risk") or "").strip():
            r_txt = str(rec["risk"]).strip()
            has_neg = any(k in r_txt for k in ("失信", "执行", "限制", "冻结", "处罚", "异常", "涉诉"))
            claims.append(
                EvidenceClaim(
                    field_name="risk",
                    value=r_txt,
                    agent_id=self.agent_id,
                    source_type="local_master_db",
                    url=f"local://master_table/{company_name}",
                    excerpt=r_txt,
                    polarity="RISK_ALERT" if has_neg else "SUPPORT",
                )
            )
            if has_neg:
                rid = f"风险_{company_name[:18]}_{r_txt[:12]}"
                entities.append({"id": rid, "labels": ["RiskEvent"], "properties": {"name": r_txt, "source": "local_master_db"}})
                relations.append({"source_id": company_name, "target_id": rid, "rel_type": "HAS_RISK", "properties": {"severity": "high"}})

        r_hits = await connectors.open_web.search(
            f"{company_name} 失信被执行人 OR 行政处罚 OR 经营异常 site:creditchina.gov.cn OR 信用", num=5
        )
        for h in r_hits[:4]:
            blob = f"{h.title}\n{h.snippet}"
            rc, r_ents = extract_risk_claims_from_blob(
                company_name,
                blob,
                agent_id=self.agent_id,
                source_type="judicial_public" if "creditchina" in h.url or "court" in h.url else h.authority_type,
                url=h.url,
            )
            claims.extend(rc)
            for re_ent in r_ents:
                rid = f"风险_{company_name[:16]}_{re_ent['risk_type']}"
                entities.append(
                    {"id": rid, "labels": ["RiskEvent"], "properties": {"name": re_ent["risk_type"], **re_ent}}
                )
                relations.append(
                    {"source_id": company_name, "target_id": rid, "rel_type": "HAS_RISK", "properties": {"url": h.url}}
                )

        return AgentOutput(
            agent_id=self.agent_id,
            claims=claims,
            entities=entities,
            relations=relations,
            notes=f"risk_hits={len(r_hits)}",
        )
