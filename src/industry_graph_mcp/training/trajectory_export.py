"""Export real discovery query logs + Belnap verified ledgers into SFT / DPO / RLVR datasets."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from industry_graph_mcp.config import data_dir
from industry_graph_mcp.training.reward import score_query_plan


def _load_query_logs(scope: str = "", extra_dirs: list[Path] | None = None) -> list[dict[str, Any]]:
    roots: list[Path] = [data_dir() / "runs"]
    if extra_dirs:
        roots.extend(extra_dirs)
    records: list[dict[str, Any]] = []
    seen_files: set[Path] = set()
    for root in roots:
        if not root.exists():
            continue
        for p in root.rglob("query_log.jsonl"):
            rp = p.resolve()
            if rp in seen_files:
                continue
            seen_files.add(rp)
            if scope and scope not in str(rp) and scope.replace("_", "") not in str(rp):
                # Still inspect lines in case file sits in custom run dir
                pass
            try:
                for ln in rp.read_text(encoding="utf-8").splitlines():
                    ln = ln.strip()
                    if not ln:
                        continue
                    obj = json.loads(ln)
                    if scope:
                        reg = str(obj.get("region") or "")
                        ind = str(obj.get("industry") or "")
                        combined = f"{reg}_{ind}"
                        if scope not in (combined, f"{reg}{ind}") and reg not in scope and ind not in scope:
                            continue
                    records.append(obj)
            except Exception:
                continue
    return records


def _extract_reference_entities(store: Any, scope: str = "") -> list[str]:
    if store is None:
        return []
    nodes = store.query_nodes(label="Company", scope=scope or None, limit=5000)
    refs: list[str] = []
    for n in nodes:
        props = n.get("properties") or {}
        st = str(props.get("epistemic_overall") or "")
        rel = str(props.get("relevance") or "")
        if st == "T" or rel == "core":
            refs.append(str(props.get("name") or n.get("id") or ""))
    return sorted({r for r in refs if r})


def export_trajectories(
    *,
    store: Any = None,
    scope: str = "",
    fmt: str = "all",
    out_dir: str | Path = "",
    runs_dirs: list[Path] | None = None,
) -> dict[str, Any]:
    """
    Convert query_log.jsonl + verified entity ledgers into SFT / DPO / RLVR JSONL training files.
    """
    logs = _load_query_logs(scope=scope, extra_dirs=runs_dirs)
    refs = _extract_reference_entities(store, scope=scope)
    target_dir = Path(out_dir) if out_dir else (data_dir() / "training_data")
    target_dir.mkdir(parents=True, exist_ok=True)

    # Group logs by intent `(region, industry)`
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for rec in logs:
        key = (str(rec.get("region") or "全国"), str(rec.get("industry") or "综合产业"))
        grouped.setdefault(key, []).append(rec)

    want_all = fmt == "all"
    files: dict[str, str] = {}
    counts: dict[str, int] = {"sft": 0, "dpo": 0, "rlvr": 0}
    ts = time.strftime("%Y%m%d_%H%M%S")

    sys_msg = (
        "你是一个严谨的中国产业情报检索规划模型。面对区域与行业调研需求，应优先拆解长尾产品词与区县，"
        "合理使用 site:gov.cn/filetype:pdf 定位政府官方名录并路由至支持引擎，规避反爬站点抓取，追求中小微企业高召回。"
    )

    if want_all or fmt == "sft":
        sft_rows: list[dict[str, Any]] = []
        for (reg, ind), items in grouped.items():
            winners = [
                x for x in sorted(items, key=lambda r: (int(r.get("blocked", False)), -int(r.get("new_candidates", 0))))
                if not x.get("blocked") and int(x.get("new_candidates", 0)) > 0
            ][:12]
            if not winners:
                continue
            plan_json = json.dumps(
                [
                    {
                        "channel": w.get("channel"),
                        "template_id": w.get("template_id"),
                        "query": w.get("query"),
                        "engines": w.get("engines"),
                    }
                    for w in winners
                ],
                ensure_ascii=False,
            )
            user_q = f"请为「{reg} · {ind}」中小微企业全景摸排设计高召回多通道公网检索查询计划。"
            sft_rows.append(
                {
                    "intent": {"region": reg, "industry": ind},
                    "messages": [
                        {"role": "system", "content": sys_msg},
                        {"role": "user", "content": user_q},
                        {"role": "assistant", "content": plan_json},
                    ],
                    # LLaMA-Factory ShareGPT compatibility alias
                    "conversations": [
                        {"from": "system", "value": sys_msg},
                        {"from": "human", "value": user_q},
                        {"from": "gpt", "value": plan_json},
                    ],
                }
            )
        p_sft = target_dir / f"retrieval_sft_{ts}.jsonl"
        p_sft.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in sft_rows) + ("\n" if sft_rows else ""), encoding="utf-8")
        files["sft"] = str(p_sft)
        counts["sft"] = len(sft_rows)

    if want_all or fmt == "dpo":
        dpo_rows: list[dict[str, Any]] = []
        for (reg, ind), items in grouped.items():
            good = [x for x in items if not x.get("blocked") and int(x.get("new_candidates", 0)) >= 1]
            bad = [x for x in items if x.get("blocked") or int(x.get("new_candidates", 0)) == 0]
            good.sort(key=lambda r: -int(r.get("new_candidates", 0)))
            bad.sort(key=lambda r: (0 if r.get("blocked") else 1, int(r.get("hits_count", 0))))
            prompt = f"针对「{reg} · {ind}」公网企业发现任务，给出 1 条高效的搜索引擎检索式与引擎选择（JSON）。"
            for g, b in zip(good[:15], bad[:15]):
                dpo_rows.append(
                    {
                        "prompt": prompt,
                        "chosen": json.dumps(
                            {
                                "channel": g.get("channel"),
                                "query": g.get("query"),
                                "engines": g.get("engines"),
                                "observed_new_candidates": g.get("new_candidates"),
                            },
                            ensure_ascii=False,
                        ),
                        "rejected": json.dumps(
                            {
                                "channel": b.get("channel"),
                                "query": b.get("query"),
                                "engines": b.get("engines"),
                                "observed_new_candidates": b.get("new_candidates"),
                                "blocked": bool(b.get("blocked")),
                            },
                            ensure_ascii=False,
                        ),
                    }
                )
        p_dpo = target_dir / f"retrieval_dpo_{ts}.jsonl"
        p_dpo.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in dpo_rows) + ("\n" if dpo_rows else ""), encoding="utf-8")
        files["dpo"] = str(p_dpo)
        counts["dpo"] = len(dpo_rows)

    if want_all or fmt == "rlvr":
        rlvr_rows: list[dict[str, Any]] = []
        for (reg, ind), items in grouped.items():
            sample_ret = sorted({name for it in items for name in (it.get("sample_names") or [])})
            blocked_cnt = sum(1 for it in items if it.get("blocked"))
            ref_list = refs or sample_ret
            baseline_r = score_query_plan(sample_ret, ref_list, n_queries=len(items), blocked=blocked_cnt)
            rlvr_rows.append(
                {
                    "prompt": f"任务：{reg} · {ind} 产业实体高召回检索规划（预算 <= {max(20, len(items))} 条查询，禁止抓取受限站点）",
                    "region": reg,
                    "industry": ind,
                    "reference_entities": ref_list,
                    "baseline_reward": baseline_r,
                    "reward_spec": {
                        "module": "industry_graph_mcp.training.reward:score_query_plan",
                        "formula": "0.65*recall + 0.35*precision - 0.02*n_queries - 0.15*blocked",
                    },
                }
            )
        p_rlvr = target_dir / f"retrieval_rlvr_{ts}.jsonl"
        p_rlvr.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rlvr_rows) + ("\n" if rlvr_rows else ""), encoding="utf-8")
        files["rlvr"] = str(p_rlvr)
        counts["rlvr"] = len(rlvr_rows)

    return {
        "logs_scanned": len(logs),
        "reference_entities_count": len(refs),
        "groups": [f"{r}_{i}" for r, i in grouped.keys()],
        "counts": counts,
        "files": files,
    }
