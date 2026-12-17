"""Offline tests for async JobManager lifecycle (start, progress, persist, cancel)."""

from __future__ import annotations

import asyncio
from pathlib import Path

from industry_graph_mcp.steering.jobs import JobManager


def test_job_manager_complete_and_cancel(tmp_path: Path) -> None:
    async def _run() -> None:
        jm = JobManager(orchestrator=None, jobs_root=tmp_path / "jobs")

        async def ok_coro(rec, on_progress):
            on_progress({"phase": "working", "pct": 50})
            await asyncio.sleep(0.02)
            return {"discovered_total": 42}

        started = jm.start("深圳", "低空经济", coro_factory=ok_coro)
        jid = started["job_id"]
        assert (tmp_path / "jobs" / f"{jid}.json").exists()
        await asyncio.sleep(0.08)
        done = jm.get(jid)
        assert done is not None and done["status"] == "completed"
        assert done["result"]["discovered_total"] == 42

        async def slow_coro(rec, on_progress):
            await asyncio.sleep(5.0)
            return {}

        j2 = jm.start("苏州", "具身智能", coro_factory=slow_coro)
        jid2 = j2["job_id"]
        await asyncio.sleep(0.02)
        c_res = jm.cancel(jid2)
        assert c_res["ok"] is True
        await asyncio.sleep(0.02)
        assert jm.get(jid2)["status"] == "cancelled"
        assert len(jm.list()) >= 2

    asyncio.run(_run())
