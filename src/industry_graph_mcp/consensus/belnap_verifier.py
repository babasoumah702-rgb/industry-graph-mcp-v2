"""Belnap four-valued logic ({T, F, BOT, TOP}) consensus arbiter across multi-agent claims."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal
from urllib.parse import urlparse

BelnapState = Literal["T", "F", "BOT", "TOP"]

# Source authority tiers (0.0 .. 1.0)
SOURCE_AUTHORITY: dict[str, float] = {
    "gov_registry": 0.95,      # gov.cn / national credit publicity / market supervision
    "gov_api": 0.96,           # official government open API
    "commercial_api": 0.94,    # Qichacha / Tianyancha paid enterprise API
    "judicial_public": 0.92,   # court / enforcement / credit China
    "local_master_db": 0.85,   # user-supplied audited CSV/XLSX master table
    "exchange_disclosure": 0.90,  # listed company / NEEQ filings
    "news_media": 0.65,        # mainstream financial media
    "company_official": 0.72,  # enterprise official homepage
    "web_search": 0.55,        # general search snippet
    "heuristic": 0.30,         # deterministic rule hint (cannot promote to T alone)
}


def authority_for_source(source_type: str, url: str = "") -> float:
    base = SOURCE_AUTHORITY.get(source_type, 0.50)
    u = (url or "").lower()
    if ".gov.cn" in u or "creditchina" in u or "gsxt.gov.cn" in u or "chinabidding" in u:
        return max(base, 0.92)
    return base


_ADDITIVE_LIST_FIELDS = {"honors", "qualifications"}
_ELABORATIVE_TEXT_FIELDS = {"core_tech", "address"}


def _norm_compare_value(field_name: str, val: str) -> str:
    txt = re.sub(r"[\s。；;，,！!？?]+$", "", re.sub(r"\s+", "", (val or "").strip())).lower()
    if field_name == "registered_capital_wan":
        try:
            return f"{float(txt):.4f}"
        except ValueError:
            return txt
    if field_name == "establish_date":
        return txt[:7] if len(txt) >= 7 else txt
    if field_name == "phone":
        return re.sub(r"\D", "", txt)
    if field_name in _ELABORATIVE_TEXT_FIELDS:
        # Normalize elaborative sentences to core descriptor token when identical after trailing-punct trim
        return txt
    return txt


def _cluster_additive_or_elaborative(field_name: str, supports: list[EvidenceClaim]) -> tuple[bool, str]:
    """Merge additive set fields (honors/qualifications) or descriptive core_tech without false TOP."""
    if field_name in _ADDITIVE_LIST_FIELDS:
        tokens: list[str] = []
        for c in supports:
            for part in re.split(r"[、,，;；]+", c.value):
                p = part.strip().strip("”\"'")
                if p and p not in tokens:
                    tokens.append(p)
        return True, "、".join(tokens)
    if field_name == "core_tech":
        # Prefer informative product/tech description over boilerplate marketing slogans
        ranked = sorted(
            supports,
            key=lambda c: (
                0 if any(k in c.value for k in ("主营", "核心技术", "研发", "制造", "解决方案", "产品")) else 1,
                -len(c.value),
            ),
        )
        return True, ranked[0].value
    if field_name in _ELABORATIVE_TEXT_FIELDS:
        cleaned = [(_norm_compare_value(field_name, c.value), c.value) for c in supports]
        longest_norm, longest_raw = max(cleaned, key=lambda t: len(t[0]))
        compatible = all(
            (n in longest_norm) or (len(set(n) & set(longest_norm)) / max(1, min(len(n), len(longest_norm))) >= 0.45)
            for n, _ in cleaned
        )
        if compatible:
            return True, longest_raw
    return False, ""


@dataclass
class EvidenceClaim:
    """Single atomic field assertion produced by one specialized collection agent."""

    field_name: str
    value: str
    agent_id: str
    source_type: str
    url: str = ""
    excerpt: str = ""
    polarity: Literal["SUPPORT", "REFUTE", "RISK_ALERT"] = "SUPPORT"
    authority_weight: float | None = None
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )

    def resolved_weight(self) -> float:
        if self.authority_weight is not None:
            return float(self.authority_weight)
        return authority_for_source(self.source_type, self.url)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["authority_weight"] = round(self.resolved_weight(), 3)
        return d


@dataclass
class FieldVerdict:
    """Four-valued epistemic verdict for a single company attribute."""

    field_name: str
    state: BelnapState
    canonical_value: str
    confidence: float
    reason: str
    supporting_agents: list[str] = field(default_factory=list)
    competing_values: list[dict[str, Any]] = field(default_factory=list)
    claims: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CompanyConsensusResult:
    """Aggregated four-valued dossier for one enterprise across all agents."""

    company_name: str
    overall_state: BelnapState
    confidence_score: float
    verified_properties: dict[str, Any]
    field_verdicts: dict[str, FieldVerdict]
    epistemic_counts: dict[BelnapState, int]
    all_claims: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "company_name": self.company_name,
            "overall_state": self.overall_state,
            "confidence_score": self.confidence_score,
            "verified_properties": self.verified_properties,
            "epistemic_counts": self.epistemic_counts,
            "field_verdicts": {k: v.to_dict() for k, v in self.field_verdicts.items()},
            "all_claims": self.all_claims,
        }


def resolve_field_claims(field_name: str, claims: list[EvidenceClaim]) -> FieldVerdict:
    """Arbitrate competing or corroborating EvidenceClaims into Belnap {T, F, BOT, TOP}."""
    non_empty = [c for c in claims if (c.value or "").strip()]
    if not non_empty:
        return FieldVerdict(
            field_name=field_name,
            state="BOT",
            canonical_value="",
            confidence=0.0,
            reason="无有效来源证据，保持未知态(BOT)",
        )

    serialized = [c.to_dict() for c in non_empty]

    # 1. Explicit refutation or verified high-risk alert
    refutes = [c for c in non_empty if c.polarity in ("REFUTE", "RISK_ALERT")]
    supports = [c for c in non_empty if c.polarity == "SUPPORT"]
    if refutes and not supports:
        best_r = max(refutes, key=lambda c: c.resolved_weight())
        return FieldVerdict(
            field_name=field_name,
            state="F",
            canonical_value=best_r.value,
            confidence=round(best_r.resolved_weight(), 3),
            reason=f"由[{best_r.agent_id}]给出否定/高危风险实证({best_r.source_type})",
            supporting_agents=sorted({c.agent_id for c in refutes}),
            claims=serialized,
        )
    if refutes and supports:
        comp = [{"value": c.value, "agent": c.agent_id, "source": c.source_type, "url": c.url} for c in non_empty]
        return FieldVerdict(
            field_name=field_name,
            state="TOP",
            canonical_value=f"[冲突待核]{supports[0].value} vs {refutes[0].value}",
            confidence=0.5,
            reason="支持证据与否决/风险告警同时存在，触发TOP人工复核",
            supporting_agents=sorted({c.agent_id for c in non_empty}),
            competing_values=comp,
            claims=serialized,
        )

    # For sub_industry, let concrete taxonomy labels refine provisional "(待细分核验)" / "BOT" placeholders cleanly
    if field_name == "sub_industry":
        specific = [c for c in supports if "待细分核验" not in c.value and "BOT" not in c.value]
        if specific:
            supports = specific

    # 2. Group supporting claims by normalized value
    buckets: dict[str, list[EvidenceClaim]] = defaultdict(list)
    for c in supports:
        norm = _norm_compare_value(field_name, c.value)
        buckets[norm].append(c)

    # Additive set / elaborative text handling avoids false TOP on subset honors or sentence phrasing
    merged_ok, merged_val = _cluster_additive_or_elaborative(field_name, supports)
    if merged_ok:
        credible_buckets = {_norm_compare_value(field_name, merged_val): supports}
        buckets = {_norm_compare_value(field_name, merged_val): supports}
    else:
        # Multiple distinct normalized values from non-heuristic sources -> Belnap TOP conflict!
        credible_buckets = {
            k: v for k, v in buckets.items() if any(c.source_type != "heuristic" for c in v)
        }
    if len(credible_buckets) > 1:
        comp = []
        ranked_vals = []
        for norm_val, group in credible_buckets.items():
            best = max(group, key=lambda x: x.resolved_weight())
            ranked_vals.append((sum(x.resolved_weight() for x in group), best))
            for c in group:
                comp.append(
                    {
                        "value": c.value,
                        "agent": c.agent_id,
                        "source_type": c.source_type,
                        "authority": round(c.resolved_weight(), 3),
                        "url": c.url,
                        "excerpt": c.excerpt[:160],
                    }
                )
        ranked_vals.sort(key=lambda t: -t[0])
        top_val = ranked_vals[0][1].value
        conflict_preview = " / ".join(dict.fromkeys(x["value"] for x in comp))
        return FieldVerdict(
            field_name=field_name,
            state="TOP",
            canonical_value=f"[多源冲突:{conflict_preview}]",
            confidence=round(ranked_vals[0][1].resolved_weight() * 0.6, 3),
            reason=f"多智能体在[{field_name}]出现不兼容证据，保留双方原文待仲裁 (主选:{top_val})",
            supporting_agents=sorted({c.agent_id for c in supports}),
            competing_values=comp,
            claims=serialized,
        )

    # 3. Single consistent value cluster -> decide T vs BOT based on cross-agent/cross-domain corroboration or high authority
    best_group = max(buckets.values(), key=lambda g: len({x.agent_id for x in g}) + max(x.resolved_weight() for x in g))
    distinct_agents = sorted({c.agent_id for c in best_group})
    distinct_domains = {
        (urlparse(c.url).netloc.lower() if c.url and not c.url.startswith("local://") else "local")
        for c in best_group
        if c.url
    }
    max_auth = max(c.resolved_weight() for c in best_group)
    has_non_heuristic = any(c.source_type != "heuristic" for c in best_group)
    best_claim = max(best_group, key=lambda c: c.resolved_weight())

    corroborated = (
        (len(distinct_agents) >= 2 or len(distinct_domains) >= 2) and has_non_heuristic
    ) or max_auth >= 0.85

    if corroborated:
        conf = min(0.99, round(max_auth + (0.06 if (len(distinct_agents) >= 2 or len(distinct_domains) >= 2) else 0.0), 3))
        if len(distinct_domains) >= 2:
            reason = f"{len(distinct_domains)}个独立域名信源交叉印证"
        elif len(distinct_agents) >= 2:
            reason = f"{len(distinct_agents)}个独立智能体交叉印证"
        else:
            reason = f"权威信源({best_claim.source_type})直接确认"
        return FieldVerdict(
            field_name=field_name,
            state="T",
            canonical_value=merged_val if merged_ok else best_claim.value,
            confidence=conf,
            reason=reason,
            supporting_agents=distinct_agents,
            claims=serialized,
        )

    # Single weak web snippet or heuristic alone remains BOT (provisional, unverified)
    return FieldVerdict(
        field_name=field_name,
        state="BOT",
        canonical_value=best_claim.value,
        confidence=round(max_auth * 0.65, 3),
        reason=f"仅单源弱证据({best_claim.source_type})，缺乏第二独立信源印证，记为待核验(BOT)",
        supporting_agents=distinct_agents,
        claims=serialized,
    )


def corroborate_company_claims(
    company_name: str,
    claims: list[EvidenceClaim],
    base_props: dict[str, Any] | None = None,
) -> CompanyConsensusResult:
    """Aggregate all agent claims for a company into a four-valued dossier."""
    by_field: dict[str, list[EvidenceClaim]] = defaultdict(list)
    for c in claims:
        by_field[c.field_name].append(c)

    verdicts: dict[str, FieldVerdict] = {}
    counts: dict[BelnapState, int] = {"T": 0, "F": 0, "BOT": 0, "TOP": 0}
    props: dict[str, Any] = dict(base_props or {})
    props["name"] = company_name

    tracked_fields = sorted(
        set(by_field.keys())
        | {
            "credit_code",
            "legal_person",
            "establish_date",
            "registered_capital_wan",
            "district",
            "address",
            "core_tech",
            "industry_chain",
            "sub_industry",
            "risk",
        }
    )

    for fname in tracked_fields:
        v = resolve_field_claims(fname, by_field.get(fname, []))
        verdicts[fname] = v
        counts[v.state] += 1
        if v.canonical_value:
            props[fname] = v.canonical_value

    # Determine company-level Belnap overall epistemic status (Safety precedence: F > TOP > T > BOT)
    risk_v = verdicts.get("risk")
    id_verified = (
        verdicts.get("credit_code", FieldVerdict("", "BOT", "", 0, "")).state == "T"
        or verdicts.get("legal_person", FieldVerdict("", "BOT", "", 0, "")).state == "T"
        or verdicts.get("sub_industry", FieldVerdict("", "BOT", "", 0, "")).state == "T"
    )
    if (risk_v and risk_v.state == "F") or counts["F"] > 0:
        overall: BelnapState = "F"
    elif counts["TOP"] > 0:
        overall = "TOP"
    elif counts["T"] >= 3 and id_verified:
        overall = "T"
    else:
        overall = "BOT"

    confs = [v.confidence for v in verdicts.values() if v.canonical_value]
    avg_conf = round(sum(confs) / len(confs), 3) if confs else 0.0

    props["epistemic_overall"] = overall
    props["confidence_score"] = avg_conf
    props["conflict_count"] = counts["TOP"]
    props["verified_field_count"] = counts["T"]
    props["filter_tag"] = f"belnap_{overall}"
    urls = sorted({c.url for c in claims if c.url})
    if urls:
        props["source"] = "; ".join(urls[:4])

    return CompanyConsensusResult(
        company_name=company_name,
        overall_state=overall,
        confidence_score=avg_conf,
        verified_properties=props,
        field_verdicts=verdicts,
        epistemic_counts=counts,
        all_claims=[c.to_dict() for c in claims],
    )
