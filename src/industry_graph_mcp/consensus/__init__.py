"""Belnap four-valued epistemic consensus for multi-agent evidence corroboration."""

from industry_graph_mcp.consensus.belnap_verifier import (
    BelnapState,
    CompanyConsensusResult,
    EvidenceClaim,
    FieldVerdict,
    corroborate_company_claims,
    resolve_field_claims,
)

__all__ = [
    "BelnapState",
    "CompanyConsensusResult",
    "EvidenceClaim",
    "FieldVerdict",
    "corroborate_company_claims",
    "resolve_field_claims",
]
