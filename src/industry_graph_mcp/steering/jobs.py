"""Async background job manager with JSON disk persistence for panoramic survey_full tasks."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

from industry_graph_mcp.config import data_dir
from industry_graph_mcp.csv_export import export_scope_csv
from industry_graph_mcp.graph.store import get_store
from industry_graph_mcp.report import build_scenario_reports, fetch_macro_policy_context


@dataclass
class JobRecord:
    job_id: str
    region: str
    industry: str
    scope: str
    status: str = "queued"  # queued | running | completed | failed | cancelled
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    progress: dict[str, Any] = field(default_factory=dict)
    result: dict[str, Any] | None = None
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class JobManager:
    """Runs survey_full asynchronously via asyncio.create_task and persists job state to disk."""

    def __init__(
        self,
        orchestrator: Any,
        jobs_root: Path | None = None,
        scheduler: Any = None,
    ) -> None:
        self.orchestrator = orchestrator
        self.scheduler = scheduler
        self._root = jobs_root or (data_dir() / "jobs")
        self._root.mkdir(parents=True, exist_ok=True)
        self._records: dict[str, JobRecord] = {}
        self._tasks: dict[str, asyncio.Task[Any]] = {}
        self._load_existing()

    def _job_path(self, job_id: str) -> Path:
        return self._root / f"{job_id}.json"

    def _load_existing(self) -> None:
        for p in sorted(self._root.glob("*.json")):
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
                rec = JobRecord(**raw)
                # Recover stale active status after server restart cleanly
                if rec.status in ("queued", "running"):
                    rec.status = "interrupted"
                self._records[rec.job_id] = rec
            except Exception:
                continue

    def _persist(self, rec: JobRecord) -> None:
        rec.updated_at = time.time()
        try:
            self._root.mkdir(parents=True, exist_ok=True)
            self._job_path(rec.job_id).write_text(
                json.dumps(rec.to_dict(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def start(
        self,
        region: str,
        industry: str,
        *,
        scope: str = "",
        query_budget: int = 120,
        max_companies: int = 1000,
        deep_top: int = 60,
        concurrency: int = 6,
        coro_factory: Callable[[JobRecord, Callable[[dict[str, Any]], None]], Any] | None = None,
    ) -> dict[str, Any]:
        """Launch a survey_full background task and return its job descriptor immediately."""
        job_id = uuid.uuid4().hex[:12]
        eff_scope = scope.strip() or f"{region}_{industry}"
        rec = JobRecord(
            job_id=job_id,
            region=region,
            industry=industry,
            scope=eff_scope,
            status="queued",
            progress={"phase": "queued", "query_budget": query_budget, "deep_top": deep_top},
        )
        self._records[job_id] = rec
        self._persist(rec)

        def _on_progress(prog: dict[str, Any]) -> None:
            rec.progress = prog
            self._persist(rec)

        async def _runner() -> None:
            rec.status = "running"
            self._persist(rec)
            try:
                if coro_factory is not None:
                    res = await coro_factory(rec, _on_progress)
                else:
                    store = get_store()
                    try:
                        res = await self.orchestrator.survey_full(
                            region,
                            industry,
                            store=store,
                            scope=eff_scope,
                            query_budget=query_budget,
                            max_companies=max_companies,
                            deep_top=deep_top,
                            concurrency=concurrency,
                            progress_cb=_on_progress,
                        )
                        csv_meta = export_scope_csv(store, eff_scope, include_epistemic=True)
                        macro_ctx: list[dict[str, Any]] = []
                        try:
                            conns = getattr(self.orchestrator, "connectors", None)
                            if conns is not None:
                                macro_ctx = await fetch_macro_policy_context(conns, region, industry, max_queries=2)
                        except Exception:
                            macro_ctx = []
                        rep_meta = build_scenario_reports(
                            store,
                            scope=eff_scope,
                            scenario="all",
                            region=region,
                            industry=industry,
                            macro_context=macro_ctx,
                        )
                        res = {
                            **{k: v for k, v in res.items() if k != "companies_detail"},
                            "csv": csv_meta["csv"],
                            "reports": rep_meta["reports"],
                            "insight_report": rep_meta["reports"].get("insight", ""),
                            "executive_takeaways": rep_meta.get("executive_takeaways", []),
                            "dashboard_html": rep_meta["dashboard_html"],
                        }
                    finally:
                        store.close()
                rec.result = res
                rec.status = "completed"
                rec.progress = {"phase": "completed", "discovered_total": res.get("discovered_total", 0)}
                if self.scheduler is not None:
                    try:
                        self.scheduler.mark_completed(
                            eff_scope,
                            region=region,
                            industry=industry,
                            job_id=job_id,
                            status="completed",
                        )
                    except Exception:
                        pass
            except asyncio.CancelledError:
                rec.status = "cancelled"
                rec.progress = {"phase": "cancelled"}
            except Exception as exc:
                rec.status = "failed"
                rec.error = f"{type(exc).__name__}: {exc}"
            finally:
                self._persist(rec)

        task = asyncio.create_task(_runner())
        self._tasks[job_id] = task
        return rec.to_dict()

    def get(self, job_id: str) -> dict[str, Any] | None:
        rec = self._records.get(job_id)
        if rec is None:
            p = self._job_path(job_id)
            if p.exists():
                try:
                    rec = JobRecord(**json.loads(p.read_text(encoding="utf-8")))
                    self._records[job_id] = rec
                except Exception:
                    return None
        return rec.to_dict() if rec else None

    def cancel(self, job_id: str) -> dict[str, Any]:
        rec = self._records.get(job_id)
        if rec is None:
            return {"ok": False, "error": f"Unknown job_id: {job_id}"}
        task = self._tasks.get(job_id)
        if task and not task.done():
            task.cancel()
            rec.status = "cancelled"
            self._persist(rec)
            return {"ok": True, "job_id": job_id, "status": "cancelled"}
        return {"ok": False, "job_id": job_id, "status": rec.status, "error": "Task not running"}

    def list(self, limit: int = 30) -> list[dict[str, Any]]:
        recs = sorted(self._records.values(), key=lambda r: -r.created_at)[:limit]
        out: list[dict[str, Any]] = []
        for r in recs:
            d = r.to_dict()
            if d.get("result") and isinstance(d["result"], dict):
                # Keep list payload compact
                compact_res = {k: v for k, v in d["result"].items() if k not in ("companies_all", "companies_detail")}
                d["result"] = compact_res
            out.append(d)
        return out
