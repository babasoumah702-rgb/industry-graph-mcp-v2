"""Small & micro enterprise (SMB) multi-channel discovery, deduplication, relevance & scale inference."""

from __future__ import annotations

from industry_graph_mcp.discovery.lexicon import (
    QueryTask,
    build_query_plan,
    expand_lexicon_from_corpus,
    longtail_terms,
)
from industry_graph_mcp.discovery.names import (
    _is_regional_candidate,
    canonical_key,
    extract_company_names,
)
from industry_graph_mcp.discovery.relevance import score_relevance
from industry_graph_mcp.discovery.scale import infer_company_scale
from industry_graph_mcp.discovery.smb_engine import SmbDiscoveryEngine

__all__ = [
    "QueryTask",
    "SmbDiscoveryEngine",
    "_is_regional_candidate",
    "build_query_plan",
    "canonical_key",
    "expand_lexicon_from_corpus",
    "extract_company_names",
    "infer_company_scale",
    "longtail_terms",
    "score_relevance",
]
