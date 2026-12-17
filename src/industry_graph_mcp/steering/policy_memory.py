"""UCB1 online-learning search policy memory persisted across MCP sessions."""

from __future__ import annotations

import json
import math
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable

from industry_graph_mcp.config import data_dir


@dataclass
class PolicyArm:
    channel: str
    template_id: str
    engine: str
    tries: int = 0
    results: int = 0
    new_candidates: int = 0
    verified_T: int = 0
    blocked: int = 0
    last_used: float = 0.0

    def mean_reward(self) -> float:
        if self.tries <= 0:
            return 2.0
        score = self.new_candidates + 2.0 * self.verified_T - 2.0 * self.blocked
        return score / float(self.tries)


class SearchPolicyMemory:
    """Tracks per-(channel, template_id, engine) retrieval yield & ranks future query plans via UCB1."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (data_dir() / "search_policy.json")
        self._lock = threading.Lock()
        self._arms: dict[str, PolicyArm] = {}
        self.load()

    @staticmethod
    def _key(channel: str, template_id: str, engine: str) -> str:
        return f"{channel}||{template_id}||{engine}"

    def load(self) -> None:
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            arms = raw.get("arms") or {}
            with self._lock:
                self._arms = {
                    k: PolicyArm(**v) for k, v in arms.items() if isinstance(v, dict)
                }
        except Exception:
            pass

    def save(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._lock:
                payload = {
                    "updated_at": time.time(),
                    "arms": {k: asdict(v) for k, v in self._arms.items()},
                }
            self._path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def update(
        self,
        channel: str,
        template_id: str,
        engine: str,
        *,
        results: int = 0,
        new_candidates: int = 0,
        verified_T: int = 0,
        blocked: int = 0,
        tries_delta: int = 1,
        auto_save: bool = True,
    ) -> PolicyArm:
        k = self._key(channel, template_id, engine)
        with self._lock:
            arm = self._arms.get(k)
            if arm is None:
                arm = PolicyArm(channel=channel, template_id=template_id, engine=engine)
                self._arms[k] = arm
            arm.tries += tries_delta
            arm.results += max(0, int(results))
            arm.new_candidates += max(0, int(new_candidates))
            arm.verified_T += max(0, int(verified_T))
            arm.blocked += max(0, int(blocked))
            arm.last_used = time.time()
        if auto_save:
            self.save()
        return arm

    def ucb1_score(self, channel: str, template_id: str, engine: str, c: float = 1.4) -> float:
        with self._lock:
            total_tries = max(1, sum(a.tries for a in self._arms.values()))
            arm = self._arms.get(self._key(channel, template_id, engine))
            if arm is None or arm.tries <= 0:
                return 10.0 + c * math.sqrt(math.log(total_tries + 1.0))
            return arm.mean_reward() + c * math.sqrt(math.log(total_tries + 1.0) / float(arm.tries))

    def rank_templates(
        self,
        candidates: Iterable[tuple[str, str, str]],
        c: float = 1.4,
    ) -> list[tuple[str, str, str, float]]:
        scored = [
            (ch, tid, eng, round(self.ucb1_score(ch, tid, eng, c=c), 4))
            for ch, tid, eng in candidates
        ]
        scored.sort(key=lambda t: -t[3])
        return scored

    def as_markdown(self) -> str:
        with self._lock:
            arms = sorted(self._arms.values(), key=lambda a: (-a.mean_reward(), -a.tries))
        if not arms:
            return "# 检索策略在线收益记忆 (Search Policy Memory)\n\n暂无历史检索记录，系统将先按均衡 7 通道探索预算分配。"
        lines = [
            "# 检索策略在线收益记忆 (UCB1 Learned Yields)",
            "",
            "| 通道 (Channel) | 模板 (Template) | 引擎 | 尝试次数 | 命中条数 | 新增实体 | 核验T数 | 熔断 | 平均收益 |",
            "| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
        for a in arms[:40]:
            lines.append(
                f"| `{a.channel}` | `{a.template_id}` | `{a.engine}` | {a.tries} | {a.results} | "
                f"{a.new_candidates} | {a.verified_T} | {a.blocked} | {a.mean_reward():.2f} |"
            )
        return "\n".join(lines)
