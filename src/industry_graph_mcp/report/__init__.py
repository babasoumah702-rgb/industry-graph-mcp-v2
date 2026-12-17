"""Quantitative analytics, 300-DPI empirical charts, scenario & institutional industry insight reports."""

from industry_graph_mcp.report.industry_insight import (
    build_insight_pack,
    fetch_macro_policy_context,
    render_industry_insight_md,
)
from industry_graph_mcp.report.quantitative import compute_quantitative_metrics
from industry_graph_mcp.report.scenario_reports import build_scenario_reports

__all__ = [
    "build_insight_pack",
    "build_scenario_reports",
    "compute_quantitative_metrics",
    "fetch_macro_policy_context",
    "render_industry_insight_md",
]
