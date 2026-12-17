"""Offline tests for deterministic RLVR reward monotonicity and SFT/DPO/RLVR export."""

from __future__ import annotations

import json
from pathlib import Path

from industry_graph_mcp.graph.sqlite_store import SqliteStore
from industry_graph_mcp.training.reward import score_query_plan
from industry_graph_mcp.training.trainer_bridge import (
    list_training_jobs,
    prepare_training_bundle,
    submit_cloud_finetune_job,
)
from industry_graph_mcp.training.trajectory_export import export_trajectories


def test_reward_monotonicity() -> None:
    ref = ["企业A有限公司", "企业B科技有限公司", "企业C智能有限公司"]
    r_low = score_query_plan(["企业A有限公司"], ref, n_queries=5, blocked=0)
    r_high = score_query_plan(["企业A有限公司", "企业B科技有限公司", "企业C智能有限公司"], ref, n_queries=5, blocked=0)
    r_blocked = score_query_plan(ref, ref, n_queries=5, blocked=2)
    r_wasteful = score_query_plan(ref, ref, n_queries=25, blocked=0)

    assert r_high > r_low
    assert r_high > r_blocked
    assert r_high > r_wasteful


def test_trajectory_export_sft_dpo_rlvr(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("INDUSTRY_GRAPH_MCP_HOME", str(tmp_path / "mcp_home"))
    run_dir = tmp_path / "mcp_home" / "data" / "runs" / "深圳_低空经济" / "r1"
    run_dir.mkdir(parents=True, exist_ok=True)
    log_file = run_dir / "query_log.jsonl"
    log_file.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "region": "深圳",
                        "industry": "低空经济",
                        "channel": "gov_roster",
                        "template_id": "gov_pdf",
                        "query": "site:gov.cn 深圳 专精特新 名单",
                        "engines": ["ddgs"],
                        "hits_count": 10,
                        "new_candidates": 8,
                        "sample_names": ["深圳市飞控科技有限公司"],
                        "blocked": False,
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "region": "深圳",
                        "industry": "低空经济",
                        "channel": "jobs",
                        "template_id": "jobs_1",
                        "query": "深圳 低空 招聘",
                        "engines": ["bing"],
                        "hits_count": 0,
                        "new_candidates": 0,
                        "sample_names": [],
                        "blocked": True,
                    },
                    ensure_ascii=False,
                ),
            ]
        ),
        encoding="utf-8",
    )

    store = SqliteStore(tmp_path / "g.db")
    try:
        store.upsert_node(
            "深圳市飞控科技有限公司",
            labels=["Company"],
            properties={"name": "深圳市飞控科技有限公司", "epistemic_overall": "T", "relevance": "core"},
            scope="深圳_低空经济",
        )
        res = export_trajectories(store=store, scope="深圳_低空经济", fmt="all", out_dir=tmp_path / "train_out")
    finally:
        store.close()

    assert res["counts"]["sft"] == 1
    assert res["counts"]["dpo"] == 1
    assert res["counts"]["rlvr"] == 1
    for p in res["files"].values():
        assert Path(p).exists() and Path(p).stat().st_size > 10


def test_trainer_bridge_all_backends_and_cloud_submission(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("INDUSTRY_GRAPH_MCP_HOME", str(tmp_path / "mcp_home"))
    run_dir = tmp_path / "mcp_home" / "data" / "runs" / "杭州_具身智能" / "r1"
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "query_log.jsonl").write_text(
        json.dumps(
            {
                "region": "杭州",
                "industry": "具身智能",
                "channel": "gov_roster",
                "template_id": "gov_pdf",
                "query": "site:gov.cn 杭州 具身智能 企业",
                "engines": ["ddgs"],
                "hits_count": 8,
                "new_candidates": 5,
                "sample_names": ["杭州示例机器人有限公司"],
                "blocked": False,
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    store = SqliteStore(tmp_path / "tr.db")
    try:
        store.upsert_node(
            "杭州示例机器人有限公司",
            labels=["Company"],
            properties={"name": "杭州示例机器人有限公司", "epistemic_overall": "T", "relevance": "core"},
            scope="杭州_具身智能",
        )
        b_lf = prepare_training_bundle(
            store=store,
            scope="杭州_具身智能",
            target_backend="llamafactory_lora",
            tenant_id="tenant_a",
        )
        assert b_lf["ok"] is True
        assert b_lf["tenant_id"] == "tenant_a"
        assert (Path(b_lf["bundle_dir"]) / "sft_lora.yaml").exists()
        assert (Path(b_lf["bundle_dir"]) / "dataset_info.json").exists()
        assert (Path(b_lf["bundle_dir"]) / "ollama_Modelfile").exists()

        b_grpo = prepare_training_bundle(
            store=store,
            scope="杭州_具身智能",
            target_backend="unsloth_grpo",
            tenant_id="tenant_b",
        )
        assert (Path(b_grpo["bundle_dir"]) / "train_grpo_rlvr.py").exists()

        b_oa = prepare_training_bundle(
            store=store,
            scope="杭州_具身智能",
            target_backend="openai_ft",
            base_model="gpt-4o-mini-2024-07-18",
            tenant_id="tenant_a",
        )
        assert Path(b_oa["files"]["openai_sft_clean"]).exists()

        b_cn = prepare_training_bundle(
            store=store,
            scope="杭州_具身智能",
            target_backend="cloud_cn_ft",
            tenant_id="tenant_a",
        )
        assert Path(b_cn["files"]["cn_cloud_sft"]).exists()
    finally:
        store.close()

    # Multi-tenant isolation
    assert len(list_training_jobs("tenant_a")) == 3
    assert len(list_training_jobs("tenant_b")) == 1

    # Dry-run succeeds without key; real run blocks without explicit consent
    dry_res = submit_cloud_finetune_job(b_oa["bundle_dir"], dry_run=True)
    assert dry_res["ok"] is True and dry_res["dry_run"] is True

    no_consent = submit_cloud_finetune_job(b_oa["bundle_dir"], consent_confirmed=False, dry_run=False)
    assert no_consent["ok"] is False

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-dummy-key")
    calls = []

    class _MockResp:
        def __init__(self, status_code: int, data: dict):
            self.status_code = status_code
            self._data = data
            self.text = json.dumps(data)

        def json(self):
            return self._data

    def _mock_post(url, **kwargs):
        calls.append(url)
        if url.endswith("/files"):
            return _MockResp(200, {"id": "file-abc123"})
        return _MockResp(200, {"id": "ftjob-xyz789", "status": "queued"})

    sub_res = submit_cloud_finetune_job(
        b_oa["bundle_dir"],
        consent_confirmed=True,
        dry_run=False,
        http_post=_mock_post,
    )
    assert sub_res["ok"] is True
    assert sub_res["training_file_id"] == "file-abc123"
    assert sub_res["remote_job"]["id"] == "ftjob-xyz789"
    assert (Path(b_oa["bundle_dir"]) / "cloud_job.json").exists()
    assert len(calls) == 2
