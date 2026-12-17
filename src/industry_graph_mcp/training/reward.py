"""Deterministic verifiable reward scorer for RLVR / GRPO query-planning policies."""

from __future__ import annotations

from typing import Iterable


def score_query_plan(
    retrieved_names: Iterable[str],
    reference_set: Iterable[str],
    n_queries: int,
    blocked: int = 0,
    *,
    query_cost: float = 0.02,
    block_penalty: float = 0.15,
) -> float:
    """
    Deterministic retrieval reward in [-1.0, 2.0]:
      R = 0.65 * recall + 0.35 * precision - query_cost * max(0, n_queries) - block_penalty * max(0, blocked)

    Properties tested for monotonicity:
      - Higher recall over `reference_set` strictly increases reward
      - More wasted queries or anti-bot blocks strictly decreases reward
    """
    ret = [str(x).strip() for x in retrieved_names if str(x).strip()]
    ref = {str(x).strip() for x in reference_set if str(x).strip()}
    ret_set = set(ret)

    if not ref:
        recall = 1.0 if ret_set else 0.0
    else:
        recall = len(ret_set & ref) / float(len(ref))

    if not ret_set:
        precision = 0.0
    elif ref:
        precision = len(ret_set & ref) / float(len(ret_set))
    else:
        precision = 0.0

    raw = 0.65 * recall + 0.35 * precision - float(query_cost) * max(0, int(n_queries)) - float(block_penalty) * max(0, int(blocked))
    return round(max(-1.0, min(2.0, raw)), 6)
