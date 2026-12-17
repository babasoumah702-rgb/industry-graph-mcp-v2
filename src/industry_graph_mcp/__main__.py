"""CLI entrypoint supporting clean stdio MCP, Streamable-HTTP (with Bearer guard), status & refresh."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys

from industry_graph_mcp import __version__


def _handle_refresh_cli(args: argparse.Namespace) -> int:
    from industry_graph_mcp.agents import MultiAgentOrchestrator
    from industry_graph_mcp.connectors import ConnectorRegistry
    from industry_graph_mcp.steering.scheduler import AutoRefreshScheduler

    sched = AutoRefreshScheduler()
    if args.set:
        if not args.region or not args.industry:
            print("错误: 使用 --set 时必须同时提供 --region 和 --industry", file=sys.stderr)
            return 2
        res = sched.configure(
            args.region,
            args.industry,
            scope=args.scope,
            preset=args.preset or None,
            interval_days=args.days,
            interval_hours=args.hours,
            enabled=not args.disable,
            query_budget=args.query_budget,
            deep_top=args.deep_top,
        )
        print(json.dumps({"ok": True, "schedule": res}, ensure_ascii=False, indent=2))
        return 0

    if args.remove:
        print(json.dumps(sched.remove_schedule(args.remove), ensure_ascii=False, indent=2))
        return 0

    if args.run_due or args.force_scope:
        orch = MultiAgentOrchestrator(connectors=ConnectorRegistry())
        sched.orchestrator = orch
        out = asyncio.run(sched.run_due_once(force_scope=args.force_scope or ""))
        print(json.dumps({"triggered": len(out), "results": out}, ensure_ascii=False, indent=2))
        return 0

    if args.daemon:
        orch = MultiAgentOrchestrator(connectors=ConnectorRegistry())
        sched.orchestrator = orch

        async def _daemon() -> None:
            print(
                f"[auto-refresh daemon] 已启动，默认半个月(15天)及自定义计划将每 {args.poll_seconds}s 巡检一次...",
                file=sys.stderr,
            )
            while True:
                res = await sched.run_due_once()
                if res:
                    print(f"[auto-refresh daemon] 触发重爬: {len(res)} 项", file=sys.stderr)
                await asyncio.sleep(max(10.0, float(args.poll_seconds)))

        try:
            asyncio.run(_daemon())
        except KeyboardInterrupt:
            pass
        return 0

    print(
        json.dumps(
            {"default_interval_days": 15.0, "schedules": sched.list_schedules()},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="产图智鉴 IndustryGraph-Nexus v2.1 MCP")
    parser.add_argument("--transport", choices=("stdio", "streamable-http"), default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8810)
    parser.add_argument("--token-env", default="IGRAPH_HTTP_TOKEN")
    sub = parser.add_subparsers(dest="cmd")

    p_serve = sub.add_parser("serve", help="Run MCP server (stdio or streamable-http)")
    p_serve.add_argument("--transport", choices=("stdio", "streamable-http"), default="stdio")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8810)
    p_serve.add_argument("--token-env", default="IGRAPH_HTTP_TOKEN")
    p_serve.add_argument("--enable-auto-refresh", action="store_true", help="Enable background due check during HTTP serve")

    sub.add_parser("status", help="Show version & active connectors")

    p_ref = sub.add_parser("refresh", help="Configure or trigger scheduled auto re-crawl (default 15 days)")
    p_ref.add_argument("--list", action="store_true", help="List configured schedules")
    p_ref.add_argument("--set", action="store_true", help="Create or update a refresh schedule")
    p_ref.add_argument("--region", default="", help="Region name (required with --set)")
    p_ref.add_argument("--industry", default="", help="Industry name (required with --set)")
    p_ref.add_argument("--scope", default="", help="Optional scope override")
    p_ref.add_argument("--preset", default="", help="weekly | half_month | monthly")
    p_ref.add_argument("--days", type=float, default=None, help="Custom interval days (defaults to 15.0 = half month)")
    p_ref.add_argument("--hours", type=float, default=None, help="Custom interval hours (>= 1.0)")
    p_ref.add_argument("--disable", action="store_true", help="Pause auto-refresh for this scope")
    p_ref.add_argument("--query-budget", type=int, default=120)
    p_ref.add_argument("--deep-top", type=int, default=60)
    p_ref.add_argument("--remove", default="", help="Remove schedule for given scope")
    p_ref.add_argument("--run-due", action="store_true", help="Run all due schedules now")
    p_ref.add_argument("--force-scope", default="", help="Force run schedule for a scope now")
    p_ref.add_argument("--daemon", action="store_true", help="Keep running background scheduler loop")
    p_ref.add_argument("--poll-seconds", type=float, default=300.0)

    p_tr = sub.add_parser("train", help="Prepare or list tenant-isolated host-LLM fine-tuning bundles (L3)")
    p_tr.add_argument("--prepare", action="store_true", help="Generate runnable SFT/DPO/RLVR fine-tuning bundle")
    p_tr.add_argument("--list", action="store_true", help="List existing fine-tuning bundles for tenant")
    p_tr.add_argument("--scope", default="", help="Optional scope filter")
    p_tr.add_argument("--backend", default="llamafactory_lora", help="llamafactory_lora | unsloth_grpo | openai_ft | cloud_cn_ft")
    p_tr.add_argument("--base-model", default="Qwen/Qwen2.5-7B-Instruct")
    p_tr.add_argument("--tenant", default="default", help="Multi-tenant isolation id")
    p_tr.add_argument("--lora-rank", type=int, default=16)
    p_tr.add_argument("--epochs", type=int, default=3)

    args = parser.parse_args()
    if args.cmd == "status":
        from industry_graph_mcp.connectors import ConnectorRegistry

        print(
            json.dumps(
                {"version": __version__, "connectors": ConnectorRegistry().status_all()},
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    if args.cmd == "refresh":
        raise SystemExit(_handle_refresh_cli(args))

    if args.cmd == "train":
        from industry_graph_mcp.graph.store import get_store
        from industry_graph_mcp.training import list_training_jobs, prepare_training_bundle

        if args.prepare:
            store = get_store()
            try:
                res = prepare_training_bundle(
                    store=store,
                    scope=args.scope,
                    target_backend=args.backend,
                    base_model=args.base_model,
                    tenant_id=args.tenant,
                    lora_rank=args.lora_rank,
                    epochs=args.epochs,
                )
            finally:
                store.close()
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return
        print(json.dumps({"tenant_id": args.tenant, "jobs": list_training_jobs(args.tenant)}, ensure_ascii=False, indent=2))
        return

    from industry_graph_mcp.mcp_server import create_mcp_server

    server = create_mcp_server(host=args.host, port=args.port)
    if args.transport == "streamable-http":
        token = os.environ.get(args.token_env, "").strip()
        if args.host not in ("127.0.0.1", "localhost", "::1") and not token:
            print(
                f"[SECURITY ERROR] Refusing to bind streamable-http on non-loopback host '{args.host}' "
                f"without a Bearer token in environment variable {args.token_env}.",
                file=sys.stderr,
            )
            raise SystemExit(2)
        import uvicorn

        from industry_graph_mcp.http_app import build_http_app

        app = build_http_app(server, token=token or None)
        uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
        return

    server.run(transport="stdio")


if __name__ == "__main__":
    main()
