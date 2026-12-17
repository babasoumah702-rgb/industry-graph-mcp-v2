"""Host-LLM fine-tuning bridge (L3): isolated multi-tenant LoRA/GRPO bundles & cloud FT submission."""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any, Callable

import requests

from industry_graph_mcp.config import data_dir
from industry_graph_mcp.training.trajectory_export import export_trajectories

SUPPORTED_BACKENDS = ("llamafactory_lora", "unsloth_grpo", "openai_ft", "cloud_cn_ft")
_CLOUD_ENDPOINTS: dict[str, str] = {
    "openai_ft": "https://api.openai.com/v1",
    "cloud_cn_ft": "https://ark.cn-beijing.volces.com/api/v3",
}


def _safe_tenant(tenant_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_\-\u4e00-\u9fa5]+", "_", (tenant_id or "default").strip()).strip("_")
    return cleaned or "default"


def _jobs_root(tenant_id: str = "default") -> Path:
    return data_dir() / "training_jobs" / _safe_tenant(tenant_id)


def _convert_sft_to_messages_jsonl(src_sft: Path, dst_jsonl: Path, *, min_rows_hint: int = 10) -> int:
    rows_out: list[str] = []
    if src_sft.exists():
        for ln in src_sft.read_text(encoding="utf-8").splitlines():
            ln = ln.strip()
            if not ln:
                continue
            obj = json.loads(ln)
            msgs = obj.get("messages")
            if isinstance(msgs, list) and len(msgs) >= 2:
                rows_out.append(json.dumps({"messages": msgs}, ensure_ascii=False))
    dst_jsonl.write_text("\n".join(rows_out) + ("\n" if rows_out else ""), encoding="utf-8")
    return len(rows_out)


def _write_llamafactory_files(
    job_dir: Path,
    files: dict[str, str],
    base_model: str,
    lora_rank: int,
    epochs: int,
) -> list[str]:
    generated: list[str] = []
    sft_name = Path(files["sft"]).name if "sft" in files else "retrieval_sft.jsonl"
    dpo_name = Path(files["dpo"]).name if "dpo" in files else "retrieval_dpo.jsonl"

    dataset_info = {
        "industry_graph_sft": {
            "file_name": sft_name,
            "formatting": "sharegpt",
            "columns": {"messages": "conversations"},
            "tags": {"role_tag": "from", "content_tag": "value", "user_tag": "human", "assistant_tag": "gpt", "system_tag": "system"},
        },
        "industry_graph_dpo": {
            "file_name": dpo_name,
            "ranking": True,
            "columns": {"prompt": "prompt", "chosen": "chosen", "rejected": "rejected"},
        },
    }
    p_info = job_dir / "dataset_info.json"
    p_info.write_text(json.dumps(dataset_info, ensure_ascii=False, indent=2), encoding="utf-8")
    generated.append(str(p_info))

    sft_yaml = (
        f"model_name_or_path: {base_model}\n"
        f"stage: sft\n"
        f"do_train: true\n"
        f"finetuning_type: lora\n"
        f"lora_rank: {int(lora_rank)}\n"
        f"lora_alpha: {int(lora_rank) * 2}\n"
        f"lora_target: all\n"
        f"dataset_dir: .\n"
        f"dataset: industry_graph_sft\n"
        f"template: qwen\n"
        f"cutoff_len: 4096\n"
        f"num_train_epochs: {int(epochs)}.0\n"
        f"per_device_train_batch_size: 2\n"
        f"gradient_accumulation_steps: 4\n"
        f"learning_rate: 1.0e-4\n"
        f"bf16: true\n"
        f"output_dir: ./outputs/sft_lora\n"
    )
    p_sft_yaml = job_dir / "sft_lora.yaml"
    p_sft_yaml.write_text(sft_yaml, encoding="utf-8")
    generated.append(str(p_sft_yaml))

    dpo_yaml = (
        f"model_name_or_path: {base_model}\n"
        f"adapter_name_or_path: ./outputs/sft_lora\n"
        f"stage: dpo\n"
        f"do_train: true\n"
        f"finetuning_type: lora\n"
        f"pref_beta: 0.1\n"
        f"dataset_dir: .\n"
        f"dataset: industry_graph_dpo\n"
        f"template: qwen\n"
        f"cutoff_len: 4096\n"
        f"num_train_epochs: 2.0\n"
        f"learning_rate: 5.0e-5\n"
        f"bf16: true\n"
        f"output_dir: ./outputs/dpo_lora\n"
    )
    p_dpo_yaml = job_dir / "dpo_lora.yaml"
    p_dpo_yaml.write_text(dpo_yaml, encoding="utf-8")
    generated.append(str(p_dpo_yaml))

    modelfile = (
        f"FROM {base_model}\n"
        f"ADAPTER ./outputs/dpo_lora\n"
        f"SYSTEM \"你已接入产图智鉴 IndustryGraph-Nexus 微调增强，优先执行 7 通道中小微公网检索规划并严格遵守 Belnap 四值零幻觉口径。\"\n"
    )
    p_mf = job_dir / "ollama_Modelfile"
    p_mf.write_text(modelfile, encoding="utf-8")
    generated.append(str(p_mf))

    p_ps1 = job_dir / "run_train.ps1"
    p_ps1.write_text(
        "# 在私有化 GPU 主机运行（需先安装 llamafactory）\n"
        "llamafactory-cli train sft_lora.yaml\n"
        "llamafactory-cli train dpo_lora.yaml\n"
        "# 可选：导出至 Ollama 热挂载\n"
        "# ollama create industry-graph-host -f ollama_Modelfile\n",
        encoding="utf-8",
    )
    generated.append(str(p_ps1))

    p_sh = job_dir / "run_train.sh"
    p_sh.write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        "llamafactory-cli train sft_lora.yaml\n"
        "llamafactory-cli train dpo_lora.yaml\n",
        encoding="utf-8",
    )
    generated.append(str(p_sh))
    return generated


def _write_unsloth_grpo_files(
    job_dir: Path,
    files: dict[str, str],
    base_model: str,
    lora_rank: int,
    epochs: int,
) -> list[str]:
    generated: list[str] = []
    rlvr_name = Path(files["rlvr"]).name if "rlvr" in files else "retrieval_rlvr.jsonl"
    py_code = f'''"""Unsloth / TRL GRPO training script wired directly to IndustryGraph-Nexus deterministic reward."""

import json
from pathlib import Path
from industry_graph_mcp.training.reward import score_query_plan


def load_rlvr_prompts(path: str = "{rlvr_name}"):
    rows = []
    for ln in Path(path).read_text(encoding="utf-8").splitlines():
        if ln.strip():
            rows.append(json.loads(ln))
    return rows


def retrieval_reward_func(completions, reference_entities=None, **kwargs):
    """Score generated JSON query plans using IndustryGraph-Nexus verifiable RLVR reward."""
    rewards = []
    refs_batch = reference_entities or [[] for _ in completions]
    for text, refs in zip(completions, refs_batch):
        try:
            plan = json.loads(text)
            n_q = len(plan) if isinstance(plan, list) else 1
            names = [str(item.get("query", "")) for item in plan if isinstance(item, dict)]
        except Exception:
            n_q = 20
            names = []
        rewards.append(score_query_plan(names, refs, n_queries=n_q, blocked=0))
    return rewards


def main():
    from datasets import Dataset
    from trl import GRPOConfig, GRPOTrainer
    from unsloth import FastLanguageModel

    rows = load_rlvr_prompts()
    ds = Dataset.from_list([
        {{"prompt": r["prompt"], "reference_entities": r.get("reference_entities", [])}}
        for r in rows
    ])
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name="{base_model}",
        max_seq_length=4096,
        load_in_4bit=True,
    )
    model = FastLanguageModel.get_peft_model(model, r={int(lora_rank)}, lora_alpha={int(lora_rank) * 2})
    cfg = GRPOConfig(
        output_dir="./outputs/grpo_lora",
        num_train_epochs={int(epochs)},
        per_device_train_batch_size=1,
        num_generations=4,
        learning_rate=5e-6,
    )
    trainer = GRPOTrainer(
        model=model,
        processing_class=tokenizer,
        reward_funcs=[retrieval_reward_func],
        args=cfg,
        train_dataset=ds,
    )
    trainer.train()
    model.save_pretrained("./outputs/grpo_lora_final")


if __name__ == "__main__":
    main()
'''
    p_py = job_dir / "train_grpo_rlvr.py"
    p_py.write_text(py_code, encoding="utf-8")
    generated.append(str(p_py))

    p_sh = job_dir / "run_grpo.ps1"
    p_sh.write_text("# 需安装 unsloth、trl、datasets 与 industry-graph-mcp\npython train_grpo_rlvr.py\n", encoding="utf-8")
    generated.append(str(p_sh))
    return generated


def prepare_training_bundle(
    *,
    store: Any = None,
    scope: str = "",
    target_backend: str = "llamafactory_lora",
    base_model: str = "Qwen/Qwen2.5-7B-Instruct",
    tenant_id: str = "default",
    lora_rank: int = 16,
    epochs: int = 3,
    runs_dirs: list[Path] | None = None,
    out_dir: str | Path = "",
) -> dict[str, Any]:
    """Export tenant-isolated SFT/DPO/RLVR datasets and materialize runnable fine-tuning scripts/configs."""
    backend = target_backend if target_backend in SUPPORTED_BACKENDS else "llamafactory_lora"
    safe_tenant = _safe_tenant(tenant_id)
    job_id = f"ft_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    job_dir = Path(out_dir) if out_dir else (_jobs_root(safe_tenant) / job_id)
    job_dir.mkdir(parents=True, exist_ok=True)

    traj = export_trajectories(
        store=store,
        scope=scope,
        fmt="all",
        out_dir=job_dir,
        runs_dirs=runs_dirs,
    )
    files = dict(traj.get("files") or {})
    counts = dict(traj.get("counts") or {})
    generated_configs: list[str] = []

    if backend == "llamafactory_lora":
        generated_configs.extend(_write_llamafactory_files(job_dir, files, base_model, lora_rank, epochs))
    elif backend == "unsloth_grpo":
        generated_configs.extend(_write_unsloth_grpo_files(job_dir, files, base_model, lora_rank, epochs))
    elif backend == "openai_ft":
        clean_path = job_dir / "openai_sft_clean.jsonl"
        clean_n = _convert_sft_to_messages_jsonl(Path(files.get("sft", "")), clean_path)
        preview = {
            "provider": "openai_ft",
            "training_file": str(clean_path),
            "model": base_model,
            "hyperparameters": {"n_epochs": int(epochs)},
            "suffix": f"igraph-{safe_tenant[:12]}",
            "validated_rows": clean_n,
        }
        p_prev = job_dir / "cloud_payload_preview.json"
        p_prev.write_text(json.dumps(preview, ensure_ascii=False, indent=2), encoding="utf-8")
        files["openai_sft_clean"] = str(clean_path)
        generated_configs.extend([str(clean_path), str(p_prev)])
    elif backend == "cloud_cn_ft":
        clean_path = job_dir / "cn_cloud_sft.jsonl"
        clean_n = _convert_sft_to_messages_jsonl(Path(files.get("sft", "")), clean_path)
        preview = {
            "provider": "cloud_cn_ft",
            "compatible_platforms": ["火山方舟(豆包企业微调)", "阿里云百炼(通义千问微调)"],
            "training_file": str(clean_path),
            "base_model": base_model,
            "epochs": int(epochs),
            "lora_rank": int(lora_rank),
            "validated_rows": clean_n,
            "note": "上传 cn_cloud_sft.jsonl 至对应云平台 SFT 数据集管理或配置兼容 OpenAI Fine-Tuning API Endpoint 提交。",
        }
        p_prev = job_dir / "cloud_cn_manifest.json"
        p_prev.write_text(json.dumps(preview, ensure_ascii=False, indent=2), encoding="utf-8")
        files["cn_cloud_sft"] = str(clean_path)
        generated_configs.extend([str(clean_path), str(p_prev)])

    total_rows = sum(int(v) for v in counts.values())
    warnings: list[str] = []
    if total_rows < 10:
        warnings.append(f"当前有效训练样本总条数较少（{total_rows} 条）；建议先积累 ≥ 20 次跨行业调研轨迹后再启动权重级训练。")

    manifest = {
        "ok": True,
        "job_id": job_id,
        "tenant_id": safe_tenant,
        "scope": scope or "ALL",
        "target_backend": backend,
        "base_model": base_model,
        "lora_rank": int(lora_rank),
        "epochs": int(epochs),
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "bundle_dir": str(job_dir),
        "counts": counts,
        "files": files,
        "generated_configs": generated_configs,
        "warnings": warnings,
        "isolation_policy": "tenant_isolated_only",
        "status": "bundle_ready",
    }
    p_man = job_dir / "manifest.json"
    p_man.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest["manifest_path"] = str(p_man)
    return manifest


def submit_cloud_finetune_job(
    bundle_dir: str | Path,
    *,
    provider: str = "openai_ft",
    base_model: str = "gpt-4o-mini-2024-07-18",
    api_key_env: str = "OPENAI_API_KEY",
    base_url: str = "",
    consent_confirmed: bool = False,
    dry_run: bool = True,
    http_post: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Submit a prepared training bundle to an OpenAI-compatible Fine-Tuning API (with explicit consent & dry_run guard)."""
    bdir = Path(bundle_dir)
    if not bdir.exists():
        return {"ok": False, "error": f"Training bundle directory not found: {bdir}"}

    train_file = next(
        (bdir / fn for fn in ("openai_sft_clean.jsonl", "cn_cloud_sft.jsonl") if (bdir / fn).exists()),
        None,
    )
    if train_file is None:
        sft_candidates = sorted(bdir.glob("retrieval_sft*.jsonl"))
        if sft_candidates:
            train_file = bdir / "cloud_submit_sft.jsonl"
            _convert_sft_to_messages_jsonl(sft_candidates[0], train_file)

    if train_file is None or not train_file.exists():
        return {"ok": False, "error": "No SFT JSONL dataset found inside bundle directory."}

    row_count = sum(1 for ln in train_file.read_text(encoding="utf-8").splitlines() if ln.strip())
    endpoint_root = (base_url or _CLOUD_ENDPOINTS.get(provider) or _CLOUD_ENDPOINTS["openai_ft"]).rstrip("/")
    preview = {
        "provider": provider,
        "endpoint_root": endpoint_root,
        "training_file": str(train_file),
        "row_count": row_count,
        "base_model": base_model,
        "api_key_env": api_key_env,
    }
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "status": "validated_dry_run",
            "message": "已完成云端微调载荷校验（dry_run=True 未发起真实扣费上传）；确认授权后可设 consent_confirmed=True, dry_run=False 提交。",
            "preview": preview,
        }

    if not consent_confirmed:
        return {
            "ok": False,
            "error": "拒绝提交：云端微调必须经客户显式授权（consent_confirmed=True），以防止未经授权外传企业调研轨迹。",
            "preview": preview,
        }

    api_key = os.environ.get(api_key_env, "").strip()
    if not api_key:
        return {
            "ok": False,
            "error": f"Missing API key in environment variable: {api_key_env}",
            "preview": preview,
        }
    if row_count <= 0:
        return {"ok": False, "error": "Training file has 0 valid message rows.", "preview": preview}

    post_fn = http_post or requests.post
    headers = {"Authorization": f"Bearer {api_key}"}

    with train_file.open("rb") as fh:
        up_resp = post_fn(
            f"{endpoint_root}/files",
            headers=headers,
            data={"purpose": "fine-tune"},
            files={"file": (train_file.name, fh, "application/jsonl")},
            timeout=60,
        )
    if getattr(up_resp, "status_code", 0) >= 400:
        return {"ok": False, "error": f"File upload failed: HTTP {up_resp.status_code}", "detail": getattr(up_resp, "text", "")[:300]}
    file_id = (up_resp.json() or {}).get("id")
    if not file_id:
        return {"ok": False, "error": "Cloud API returned empty training file id."}

    job_resp = post_fn(
        f"{endpoint_root}/fine_tuning/jobs",
        headers={**headers, "Content-Type": "application/json"},
        json={"training_file": file_id, "model": base_model, "suffix": f"igraph-{bdir.name[:12]}"},
        timeout=60,
    )
    if getattr(job_resp, "status_code", 0) >= 400:
        return {"ok": False, "error": f"Fine-tune job creation failed: HTTP {job_resp.status_code}", "detail": getattr(job_resp, "text", "")[:300]}

    job_data = job_resp.json() or {}
    rec = {
        "ok": True,
        "dry_run": False,
        "submitted_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "provider": provider,
        "endpoint_root": endpoint_root,
        "training_file_id": file_id,
        "remote_job": job_data,
    }
    (bdir / "cloud_job.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    return rec


def list_training_jobs(tenant_id: str = "default", limit: int = 20) -> list[dict[str, Any]]:
    """List tenant-isolated fine-tuning bundles and cloud submission states."""
    root = _jobs_root(tenant_id)
    if not root.exists():
        return []
    out: list[dict[str, Any]] = []
    for mf in sorted(root.glob("*/manifest.json"), reverse=True)[: max(1, int(limit))]:
        try:
            obj = json.loads(mf.read_text(encoding="utf-8"))
            cloud_p = mf.parent / "cloud_job.json"
            if cloud_p.exists():
                obj["cloud_submission"] = json.loads(cloud_p.read_text(encoding="utf-8"))
            out.append(obj)
        except Exception:
            continue
    return out
