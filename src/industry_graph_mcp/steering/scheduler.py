"""Persistent configurable auto-refresh scheduler (defaults to half-month = 15 days)."""

from __future__ import annotations

import asyncio
import json
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from industry_graph_mcp.config import data_dir

DEFAULT_REFRESH_INTERVAL_DAYS: float = 15.0  # 默认半个月（15 天）自动重新爬取一次
MIN_INTERVAL_HOURS: float = 1.0

REFRESH_PRESETS: dict[str, float] = {
    "weekly": 7.0,
    "half_month": 15.0,
    "biweekly": 15.0,
    "monthly": 30.0,
}

_PRESET_LABELS: dict[str, str] = {
    "weekly": "每周（7天）",
    "half_month": "每半个月（15天·默认）",
    "biweekly": "每双周/半个月（15天）",
    "monthly": "每月（30天）",
    "custom": "自定义周期",
}


def _fmt_ts(ts: float | None) -> str:
    if not ts or ts <= 0:
        return "尚未执行"
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def _format_interval_label(interval_days: float, preset: str, enabled: bool) -> str:
    if not enabled:
        return f"已暂停（原定每 {interval_days:g} 天）"
    if preset in ("half_month", "biweekly") and abs(interval_days - 15.0) < 1e-6:
        return "每 15 天（半个月，默认）"
    if preset in _PRESET_LABELS and preset != "custom":
        return f"每 {interval_days:g} 天（{_PRESET_LABELS[preset]}）"
    if interval_days < 1.0:
        hours = round(interval_days * 24.0, 2)
        return f"每 {hours:g} 小时（自定义）"
    return f"每 {interval_days:g} 天（自定义）"


@dataclass
class RefreshSchedule:
    scope: str
    region: str
    industry: str
    enabled: bool = True
    preset: str = "half_month"
    interval_days: float = DEFAULT_REFRESH_INTERVAL_DAYS
    query_budget: int = 120
    max_companies: int = 1000
    deep_top: int = 60
    concurrency: int = 6
    last_run_at: float | None = None
    next_run_at: float | None = None
    last_status: str = "pending"
    last_job_id: str = ""
    run_count: int = 0
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_display_dict(self, *, is_default: bool = False) -> dict[str, Any]:
        d = self.to_dict()
        d["last_run_str"] = _fmt_ts(self.last_run_at)
        d["next_run_str"] = "已暂停" if not self.enabled else _fmt_ts(self.next_run_at)
        d["interval_label"] = _format_interval_label(self.interval_days, self.preset, self.enabled)
        d["is_default"] = is_default
        return d


class AutoRefreshScheduler:
    """Manages persistent auto-crawl schedules across scopes with default 15-day cadence."""

    def __init__(
        self,
        orchestrator: Any = None,
        job_manager: Any = None,
        path: Path | None = None,
    ) -> None:
        self.orchestrator = orchestrator
        self.job_manager = job_manager
        self._path = path or (data_dir() / "refresh_schedules.json")
        self._lock = threading.Lock()
        self._schedules: dict[str, RefreshSchedule] = {}
        self._bg_task: asyncio.Task[Any] | None = None
        self.load()

    def load(self) -> None:
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            items = raw.get("schedules") or {}
            known = {f.name for f in RefreshSchedule.__dataclass_fields__.values()}  # type: ignore[attr-defined]
            with self._lock:
                self._schedules = {
                    k: RefreshSchedule(**{fk: fv for fk, fv in v.items() if fk in known})
                    for k, v in items.items()
                    if isinstance(v, dict)
                }
        except Exception:
            pass

    def save(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._lock:
                payload = {
                    "updated_at": time.time(),
                    "default_interval_days": DEFAULT_REFRESH_INTERVAL_DAYS,
                    "schedules": {k: v.to_dict() for k, v in self._schedules.items()},
                }
            self._path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    @staticmethod
    def resolve_interval(
        *,
        preset: str | None = None,
        interval_days: float | None = None,
        interval_hours: float | None = None,
    ) -> tuple[float, str]:
        p = (preset or "").strip().lower()
        if interval_hours is not None:
            hrs = float(interval_hours)
            if hrs < MIN_INTERVAL_HOURS:
                raise ValueError(f"interval_hours 必须 >= {MIN_INTERVAL_HOURS} 小时，收到 {hrs}")
            return round(hrs / 24.0, 6), "custom"

        if interval_days is not None:
            days = float(interval_days)
            if days <= 0 or days * 24.0 < MIN_INTERVAL_HOURS:
                raise ValueError(f"interval_days 必须 >= {MIN_INTERVAL_HOURS / 24.0:.4f} 天（即至少 1 小时），收到 {days}")
            matched_preset = next((k for k, v in REFRESH_PRESETS.items() if abs(v - days) < 1e-6), "custom")
            return round(days, 4), (p if p in REFRESH_PRESETS else matched_preset)

        if p:
            if p not in REFRESH_PRESETS:
                raise ValueError(f"不支持的预设 '{preset}'，可选: {', '.join(REFRESH_PRESETS.keys())}")
            return REFRESH_PRESETS[p], p

        return DEFAULT_REFRESH_INTERVAL_DAYS, "half_month"

    def configure(
        self,
        region: str,
        industry: str,
        *,
        scope: str = "",
        preset: str | None = None,
        interval_days: float | None = None,
        interval_hours: float | None = None,
        enabled: bool = True,
        query_budget: int = 120,
        max_companies: int = 1000,
        deep_top: int = 60,
        concurrency: int = 6,
        now: float | None = None,
    ) -> dict[str, Any]:
        eff_scope = (scope or "").strip() or f"{region}_{industry}"
        eff_days, eff_preset = self.resolve_interval(
            preset=preset,
            interval_days=interval_days,
            interval_hours=interval_hours,
        )
        ts_now = now if now is not None else time.time()
        with self._lock:
            existing = self._schedules.get(eff_scope)
            if existing is None:
                rec = RefreshSchedule(
                    scope=eff_scope,
                    region=region,
                    industry=industry,
                    enabled=enabled,
                    preset=eff_preset,
                    interval_days=eff_days,
                    query_budget=query_budget,
                    max_companies=max_companies,
                    deep_top=deep_top,
                    concurrency=concurrency,
                    last_run_at=None,
                    next_run_at=(ts_now + eff_days * 86400.0) if enabled else None,
                    created_at=ts_now,
                    updated_at=ts_now,
                )
            else:
                rec = existing
                if region:
                    rec.region = region
                if industry:
                    rec.industry = industry
                rec.enabled = enabled
                rec.preset = eff_preset
                rec.interval_days = eff_days
                rec.query_budget = query_budget
                rec.max_companies = max_companies
                rec.deep_top = deep_top
                rec.concurrency = concurrency
                anchor = rec.last_run_at or ts_now
                rec.next_run_at = (anchor + eff_days * 86400.0) if enabled else None
                rec.updated_at = ts_now
            self._schedules[eff_scope] = rec
        self.save()
        return rec.to_display_dict(is_default=False)

    def mark_completed(
        self,
        scope: str,
        *,
        region: str = "",
        industry: str = "",
        job_id: str = "",
        status: str = "completed",
        now: float | None = None,
    ) -> dict[str, Any]:
        ts_now = now if now is not None else time.time()
        with self._lock:
            rec = self._schedules.get(scope)
            if rec is None:
                if not region and "_" in scope:
                    region, industry = scope.split("_", 1)
                rec = RefreshSchedule(
                    scope=scope,
                    region=region or scope,
                    industry=industry or "产业",
                    enabled=True,
                    preset="half_month",
                    interval_days=DEFAULT_REFRESH_INTERVAL_DAYS,
                    created_at=ts_now,
                )
            rec.last_run_at = ts_now
            rec.last_status = status
            rec.last_job_id = job_id
            rec.run_count += 1
            rec.next_run_at = (ts_now + rec.interval_days * 86400.0) if rec.enabled else None
            rec.updated_at = ts_now
            self._schedules[scope] = rec
        self.save()
        return rec.to_display_dict(is_default=False)

    def get_schedule(self, scope: str) -> dict[str, Any] | None:
        self.load()
        with self._lock:
            rec = self._schedules.get(scope)
            return rec.to_display_dict(is_default=False) if rec else None

    def get_or_default_display(self, scope: str, region: str = "", industry: str = "") -> dict[str, Any]:
        found = self.get_schedule(scope)
        if found is not None:
            return found
        if not region and "_" in scope:
            region, industry = scope.split("_", 1)
        now = time.time()
        stub = RefreshSchedule(
            scope=scope,
            region=region or scope,
            industry=industry or "产业",
            enabled=True,
            preset="half_month",
            interval_days=DEFAULT_REFRESH_INTERVAL_DAYS,
            last_run_at=now,
            next_run_at=now + DEFAULT_REFRESH_INTERVAL_DAYS * 86400.0,
        )
        return stub.to_display_dict(is_default=True)

    def list_schedules(self) -> list[dict[str, Any]]:
        self.load()
        with self._lock:
            recs = sorted(self._schedules.values(), key=lambda r: (not r.enabled, r.next_run_at or 1e18))
            return [r.to_display_dict(is_default=False) for r in recs]

    def remove_schedule(self, scope: str) -> dict[str, Any]:
        with self._lock:
            existed = self._schedules.pop(scope, None) is not None
        if existed:
            self.save()
        return {"ok": existed, "scope": scope}

    def due_schedules(self, now: float | None = None) -> list[RefreshSchedule]:
        self.load()
        ts_now = now if now is not None else time.time()
        with self._lock:
            out = [
                r
                for r in self._schedules.values()
                if r.enabled and (r.next_run_at is None or r.next_run_at <= ts_now)
            ]
        return out

    async def run_due_once(self, *, now: float | None = None, force_scope: str = "") -> list[dict[str, Any]]:
        """Execute all due refresh schedules (or `force_scope`), updating timestamps cleanly."""
        ts_now = now if now is not None else time.time()
        if force_scope:
            with self._lock:
                rec = self._schedules.get(force_scope)
            targets = [rec] if rec is not None else []
        else:
            targets = self.due_schedules(now=ts_now)

        results: list[dict[str, Any]] = []
        for rec in targets:
            try:
                if self.job_manager is not None:
                    started = self.job_manager.start(
                        rec.region,
                        rec.industry,
                        scope=rec.scope,
                        query_budget=rec.query_budget,
                        max_companies=rec.max_companies,
                        deep_top=rec.deep_top,
                        concurrency=rec.concurrency,
                    )
                    # Roll next_run_at immediately so repeated polls do not double-trigger
                    updated = self.mark_completed(
                        rec.scope,
                        region=rec.region,
                        industry=rec.industry,
                        job_id=started["job_id"],
                        status="dispatched",
                        now=ts_now,
                    )
                    results.append({"scope": rec.scope, "mode": "background_job", "job_id": started["job_id"], "schedule": updated})
                elif self.orchestrator is not None:
                    from industry_graph_mcp.csv_export import export_scope_csv
                    from industry_graph_mcp.graph.store import get_store
                    from industry_graph_mcp.report import build_scenario_reports

                    store = get_store()
                    try:
                        survey_res = await self.orchestrator.survey_full(
                            rec.region,
                            rec.industry,
                            store=store,
                            scope=rec.scope,
                            query_budget=rec.query_budget,
                            max_companies=rec.max_companies,
                            deep_top=rec.deep_top,
                            concurrency=rec.concurrency,
                        )
                        export_scope_csv(store, rec.scope, include_epistemic=True)
                        build_scenario_reports(store, scope=rec.scope, scenario="all", region=rec.region, industry=rec.industry)
                    finally:
                        store.close()
                    updated = self.mark_completed(
                        rec.scope,
                        region=rec.region,
                        industry=rec.industry,
                        status="completed",
                        now=ts_now,
                    )
                    results.append(
                        {
                            "scope": rec.scope,
                            "mode": "inline_sync",
                            "discovered_total": survey_res.get("discovered_total", 0),
                            "schedule": updated,
                        }
                    )
                else:
                    updated = self.mark_completed(
                        rec.scope,
                        region=rec.region,
                        industry=rec.industry,
                        status="no_runner",
                        now=ts_now,
                    )
                    results.append({"scope": rec.scope, "mode": "dry", "schedule": updated})
            except Exception as exc:
                results.append({"scope": rec.scope, "status": "failed", "error": f"{type(exc).__name__}: {exc}"})
        return results

    def start_background_loop(self, poll_seconds: float = 300.0) -> None:
        if self._bg_task is not None and not self._bg_task.done():
            return

        async def _loop() -> None:
            while True:
                try:
                    await self.run_due_once()
                except Exception as exc:
                    print(f"[auto-refresh] loop error: {exc}", file=sys.stderr)
                await asyncio.sleep(max(10.0, float(poll_seconds)))

        self._bg_task = asyncio.create_task(_loop())

    def stop_background_loop(self) -> None:
        if self._bg_task is not None and not self._bg_task.done():
            self._bg_task.cancel()
        self._bg_task = None
