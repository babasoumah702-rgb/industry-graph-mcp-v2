"""Zero-local-table live public-web survey & 4-agent / 2-tier SMB corroboration runner."""

from __future__ import annotations

import argparse
import asyncio
import json
import pathlib
import shutil
import time
from typing import Any

from industry_graph_mcp.agents import MultiAgentOrchestrator
from industry_graph_mcp.connectors import ConnectorRegistry, LocalTabularConnector, OpenWebConnector
from industry_graph_mcp.csv_export import export_scope_csv
from industry_graph_mcp.graph.sqlite_store import SqliteStore
from industry_graph_mcp.report import build_scenario_reports

ROOT = pathlib.Path(__file__).resolve().parents[1]


async def run_live(
    region: str,
    industry: str,
    max_discover: int,
    research_top: int,
    concurrency: int,
    full_scale: bool,
    smb_full: bool,
    out_dir_arg: str,
    query_budget: int,
    deep_top: int,
    max_companies: int,
) -> dict[str, Any]:
    scope = f"{region}_{industry}"
    out_dir = pathlib.Path(out_dir_arg)
    if not out_dir.is_absolute():
        out_dir = ROOT / out_dir
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.monotonic()
    reg = ConnectorRegistry(
        open_web=OpenWebConnector(concurrency=max(10, concurrency * 2), ttl_seconds=3600),
        local_tabular=LocalTabularConnector(),
    )
    orch = MultiAgentOrchestrator(connectors=reg)
    db = SqliteStore(out_dir / "graph_live_sz.db")

    try:
        if smb_full:
            survey_res = await orch.survey_full(
                region,
                industry,
                store=db,
                scope=scope,
                query_budget=query_budget,
                max_companies=max_companies,
                deep_top=deep_top,
                concurrency=concurrency,
                log_dir=out_dir / "runs",
            )
            csv_meta = export_scope_csv(
                db,
                scope,
                include_epistemic=True,
                out_path=out_dir / f"{scope}_公网实采台账.csv",
            )
            rep_meta = build_scenario_reports(
                db,
                scope=scope,
                scenario="all",
                region=region,
                industry=industry,
                out_dir=out_dir,
            )
            total_sec = round(time.monotonic() - t0, 2)
            # Save detailed candidates with evidence snippets for audit reproducibility
            (out_dir / "companies_detail.json").write_text(
                json.dumps(survey_res.get("companies_detail", []), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            payload = {
                "scope": scope,
                "zero_local_table": True,
                "smb_full": True,
                "elapsed_sec": {"total": total_sec},
                "queries_executed": survey_res.get("queries_executed", 0),
                "pages_deep_fetched": survey_res.get("pages_deep_fetched", 0),
                "discovered_count": survey_res.get("discovered_total", 0),
                "excluded_count": survey_res.get("excluded_count", 0),
                "light_verified": survey_res.get("light_verified", 0),
                "deep_verified": survey_res.get("deep_verified", 0),
                "discovered_sample": survey_res.get("companies_all", [])[:25],
                "policy_leads_count": survey_res.get("policy_leads_count", 0),
                "policy_leads_sample": survey_res.get("policy_leads_sample", []),
                "channel_stats": survey_res.get("channel_stats", {}),
                "size_distribution": survey_res.get("size_distribution", {}),
                "relevance_distribution": survey_res.get("relevance_distribution", {}),
                "snowball_terms": survey_res.get("snowball_terms", []),
                "engine_health": survey_res.get("engine_health", {}),
                "overall_state_distribution": survey_res.get("overall_state_distribution", {}),
                "query_log_path": survey_res.get("query_log_path", ""),
                "csv": csv_meta["csv"],
                "reports": rep_meta["reports"],
                "dashboard_html": rep_meta["dashboard_html"],
                "quantitative_summary": rep_meta["quantitative_summary"],
            }
            (out_dir / "summary.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return payload

        if full_scale:
            max_discover = max(max_discover, 250)
            concurrency = max(concurrency, 8)
            fetch_top_pages = 18
            maximize = True
            cap_research = 120 if research_top <= 0 else research_top
        else:
            fetch_top_pages = 8
            maximize = True
            cap_research = research_top if research_top > 0 else 12

        disc = await orch.discover_nationwide(
            region,
            industry,
            max_companies=max_discover,
            maximize=maximize,
            fetch_top_pages=fetch_top_pages,
            regional_only=True,
            mode="classic",
        )
        t_disc = round(time.monotonic() - t0, 2)
        companies_all = [c["name"] for c in disc["companies"]]
        selected = companies_all[:cap_research]

        t1 = time.monotonic()
        batch = await orch.research_batch(
            selected, region=region, industry=industry, scope=scope, store=db, concurrency=concurrency
        )
        t_res = round(time.monotonic() - t1, 2)
        csv_meta = export_scope_csv(
            db,
            scope,
            include_epistemic=True,
            out_path=out_dir / f"{scope}_公网实采台账.csv",
        )
        rep_meta = build_scenario_reports(
            db,
            scope=scope,
            scenario="all",
            region=region,
            industry=industry,
            out_dir=out_dir,
        )
        total_sec = round(time.monotonic() - t0, 2)
        payload = {
            "scope": scope,
            "zero_local_table": True,
            "full_scale": full_scale,
            "elapsed_sec": {"discovery": t_disc, "research_batch": t_res, "total": total_sec},
            "queries_executed": disc["queries_executed"],
            "pages_deep_fetched": disc["pages_deep_fetched"],
            "discovered_count": disc["discovered_count"],
            "discovered_sample": companies_all[:25],
            "policy_leads_count": len(disc["policy_leads"]),
            "policy_leads_sample": disc["policy_leads"][:5],
            "researched": batch,
            "csv": csv_meta["csv"],
            "reports": rep_meta["reports"],
            "dashboard_html": rep_meta["dashboard_html"],
            "quantitative_summary": rep_meta["quantitative_summary"],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return payload
    finally:
        db.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Live open-web multi-agent survey runner")
    parser.add_argument("--region", default="深圳")
    parser.add_argument("--industry", default="低空经济")
    parser.add_argument("--max-discover", type=int, default=40)
    parser.add_argument("--research-top", type=int, default=0)
    parser.add_argument("--concurrency", type=int, default=6)
    parser.add_argument("--full-scale", action="store_true")
    parser.add_argument("--smb-full", action="store_true")
    parser.add_argument("--out-dir", default="demo_outputs_live_sz")
    parser.add_argument("--query-budget", type=int, default=120)
    parser.add_argument("--deep-top", type=int, default=60)
    parser.add_argument("--max-companies", type=int, default=1000)
    args = parser.parse_args()
    asyncio.run(
        run_live(
            args.region,
            args.industry,
            args.max_discover,
            args.research_top,
            args.concurrency,
            args.full_scale,
            args.smb_full,
            args.out_dir,
            args.query_budget,
            args.deep_top,
            args.max_companies,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
