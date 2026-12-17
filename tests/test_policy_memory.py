"""Offline tests for UCB1 SearchPolicyMemory persistence & ranking."""

from __future__ import annotations

from pathlib import Path

from industry_graph_mcp.steering.policy_memory import SearchPolicyMemory


def test_policy_memory_ucb1_and_persistence(tmp_path: Path) -> None:
    p = tmp_path / "policy.json"
    mem = SearchPolicyMemory(path=p)
    mem.update("gov_roster", "gov_zjtx_pdf", "ddgs", results=10, new_candidates=45, verified_T=8, blocked=0)
    mem.update("credit_snippet", "bad_tpl", "bing", results=0, new_candidates=0, verified_T=0, blocked=4)
    mem.save()

    reloaded = SearchPolicyMemory(path=p)
    ranked = reloaded.rank_templates([("credit_snippet", "bad_tpl", "bing"), ("gov_roster", "gov_zjtx_pdf", "ddgs")])
    assert ranked[0][0] == "gov_roster"
    assert ranked[0][3] > ranked[1][3]
    md = reloaded.as_markdown()
    assert "gov_zjtx_pdf" in md
