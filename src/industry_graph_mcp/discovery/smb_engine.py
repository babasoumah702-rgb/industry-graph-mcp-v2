"""Multi-channel SMB discovery engine with document parsing, snowballing, and query logging."""

from __future__ import annotations

import asyncio
import json
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from industry_graph_mcp.config import data_dir
from industry_graph_mcp.discovery.lexicon import (
    QueryTask,
    build_query_plan,
    expand_lexicon_from_corpus,
    longtail_terms,
)
from industry_graph_mcp.discovery.names import _is_regional_candidate, canonical_key, extract_company_names, mask_other_companies
from industry_graph_mcp.discovery.relevance import score_relevance
from industry_graph_mcp.discovery.scale import infer_company_scale
from industry_graph_mcp.geo_registry import parse_region_hierarchy


class SmbDiscoveryEngine:
    """Executes 7-channel discovery + PDF/XLS doc harvesting + snowball expansion + JSONL logging."""

    def __init__(self, connectors: Any, policy_memory: Any = None) -> None:
        self.connectors = connectors
        self.policy_memory = policy_memory

    async def _execute_query_task(
        self,
        task: QueryTask,
        sem: asyncio.Semaphore,
        *,
        num: int = 12,
    ) -> tuple[QueryTask, list[Any], bool]:
        async with sem:
            open_web = self.connectors.open_web
            before_open = set()
            if hasattr(open_web, "guard"):
                before_open = {
                    k for k, v in open_web.guard.snapshot().items() if v.get("circuit_open")
                }
            # Respect optional `engines` / `page` kwargs on OpenWebConnector while keeping mock compatibility
            try:
                hits = await open_web.search(task.query, num=num, engines=task.engines, page=task.page)
            except TypeError:
                hits = await open_web.search(task.query, num=num)
            blocked_now = False
            if hasattr(open_web, "guard"):
                after_open = {
                    k for k, v in open_web.guard.snapshot().items() if v.get("circuit_open")
                }
                if after_open - before_open or any(e in after_open for e in task.engines):
                    blocked_now = True
            return task, list(hits or []), blocked_now

    async def run(
        self,
        region: str,
        industry: str,
        *,
        query_budget: int = 120,
        max_companies: int = 1000,
        snowball_rounds: int = 2,
        fetch_docs: int = 20,
        page_depth: int = 2,
        log_dir: Path | None = None,
        progress_cb: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        geo = parse_region_hierarchy(region)
        loc = geo["search_prefix"] or region
        prov = geo.get("province", "")
        seed_terms = longtail_terms(industry)

        safe_scope = f"{region}_{industry}".replace("/", "_").replace("\\", "_")
        run_log_dir = log_dir or (data_dir() / "runs" / safe_scope / time.strftime("%Y%m%d_%H%M%S"))
        run_log_dir.mkdir(parents=True, exist_ok=True)
        query_log_path = run_log_dir / "query_log.jsonl"

        sem = asyncio.Semaphore(6)
        raw_candidates: dict[str, list[dict[str, str]]] = {}
        policies: list[dict[str, str]] = []
        doc_candidates: list[tuple[int, str, str]] = []
        seen_urls: set[str] = set()
        channel_stats: dict[str, dict[str, Any]] = {}
        log_records: list[dict[str, Any]] = []
        all_executed = 0

        def _ensure_ch(ch: str) -> dict[str, Any]:
            return channel_stats.setdefault(ch, {"queries": 0, "hits": 0, "new_companies": 0, "blocked": 0})

        def _ingest_hits(task: QueryTask, hits: list[Any], blocked_now: bool) -> int:
            st = _ensure_ch(task.channel)
            st["queries"] += 1
            st["hits"] += len(hits)
            if blocked_now:
                st["blocked"] += 1

            added_names: list[str] = []
            for h in hits:
                title = str(getattr(h, "title", "") or "")
                url = str(getattr(h, "url", "") or "")
                snippet = str(getattr(h, "snippet", "") or "")
                authority = str(getattr(h, "authority_type", "web_search") or "web_search")
                engine = str(getattr(h, "engine", "") or "")

                if "政策" in task.query or "规划" in task.query or ".gov.cn" in url:
                    if len(policies) < 20 and title and not any(p["url"] == url for p in policies):
                        policies.append({"title": title, "url": url, "snippet": snippet[:220]})

                for cname in extract_company_names(title, snippet, limit=max_companies):
                    existed = cname in raw_candidates
                    raw_candidates.setdefault(cname, []).append(
                        {
                            "channel": task.channel,
                            "template_id": task.template_id,
                            "query": task.query,
                            "url": url,
                            "title": title,
                            "snippet": snippet[:280],
                            "authority": authority,
                            "engine": engine,
                        }
                    )
                    if not existed:
                        added_names.append(cname)

                if url and url not in seen_urls:
                    seen_urls.add(url)
                    low_u = url.lower()
                    score = sum(
                        3 if k in (title + low_u) else 0
                        for k in ("名单", "名录", "专精特新", "创新型", "高新技术", "资助", "协会", "参展", "gov.cn")
                    )
                    if low_u.endswith((".pdf", ".xlsx", ".xls", ".docx")):
                        score += 6
                    if score >= 3:
                        doc_candidates.append((score, url, title))

            st["new_companies"] += len(added_names)
            if self.policy_memory is not None:
                eng_key = task.engines[0] if task.engines else "auto"
                self.policy_memory.update(
                    task.channel,
                    task.template_id,
                    eng_key,
                    results=len(hits),
                    new_candidates=len(added_names),
                    blocked=1 if blocked_now else 0,
                    auto_save=False,
                )
            log_records.append(
                {
                    "region": region,
                    "industry": industry,
                    "channel": task.channel,
                    "template_id": task.template_id,
                    "query": task.query,
                    "engines": task.engines,
                    "page": task.page,
                    "hits_count": len(hits),
                    "new_candidates": len(added_names),
                    "sample_names": added_names[:10],
                    "blocked": blocked_now,
                }
            )
            return len(added_names)

        # Round 1: Initial planned budget split across primary wave (~70%) and snowball/page2 wave (~30%)
        wave1_budget = max(1, int(query_budget * (0.72 if snowball_rounds > 0 and query_budget >= 20 else 1.0)))
        plan1 = build_query_plan(geo, industry, wave1_budget, policy_memory=self.policy_memory, goal="smb_roster")

        # Also check enterprise_api / local_tabular if active
        extra_coros = []
        if self.connectors.enterprise_api.status().active:
            extra_coros.append(self.connectors.enterprise_api.search(f"{loc} {industry}", num=50))
        if self.connectors.local_tabular.status().active:
            extra_coros.append(self.connectors.local_tabular.search(industry, num=max_companies))

        res1 = await asyncio.gather(
            *[self._execute_query_task(t, sem, num=15) for t in plan1],
            return_exceptions=True,
        )
        all_executed += len(plan1)
        for item in res1:
            if isinstance(item, BaseException):
                continue
            task, hits, blocked_now = item
            _ingest_hits(task, hits, blocked_now)

        if extra_coros:
            extra_res = await asyncio.gather(*extra_coros, return_exceptions=True)
            for er in extra_res:
                if isinstance(er, BaseException):
                    continue
                for h in er:
                    t_dummy = QueryTask(channel="local_or_api", template_id="connector", query=h.query, engines=[h.connector])
                    _ingest_hits(t_dummy, [h], False)

        if progress_cb:
            progress_cb({"phase": "wave1_done", "queries_executed": all_executed, "raw_candidates": len(raw_candidates)})

        # Document / Directory fetching (PDFs, XLSX/XLS, gov rosters, association rosters)
        fetched_pages = 0
        if fetch_docs > 0 and doc_candidates:
            doc_candidates.sort(key=lambda t: -t[0])
            top_docs = doc_candidates[:fetch_docs]
            doc_objs = await asyncio.gather(
                *[self.connectors.open_web.fetch(u, max_chars=45000) for _, u, _ in top_docs],
                return_exceptions=True,
            )
            for doc in doc_objs:
                if isinstance(doc, BaseException) or not getattr(doc, "content", ""):
                    continue
                fetched_pages += 1
                txt = f"{doc.title}\n{doc.content}"
                doc_ch = "gov_roster" if ".gov.cn" in (doc.url or "").lower() or getattr(doc, "strategy", "") in ("pdf", "xlsx", "xls") else "association_expo"
                st = _ensure_ch(doc_ch)
                extracted_here = extract_company_names(txt, limit=max_companies)
                doc_banner = (doc.title or "").strip()
                if not doc_banner and doc.content:
                    doc_banner = next((ln.strip()[:80] for ln in doc.content.splitlines() if ln.strip()), doc.url)
                for cname in extracted_here:
                    # Extract local window around this specific company so all-sector PDF headers never bleed sector terms into unrelated companies
                    idx = txt.find(cname)
                    if idx >= 0:
                        lo = max(0, idx - 60)
                        hi = min(len(txt), idx + len(cname) + 80)
                        local_snip = txt[lo:hi].replace("\n", " ").strip()
                        if doc_banner and any(q in doc_banner for q in ("专精特新", "高新技术", "创新型", "名单")):
                            local_snip = f"[{doc_banner[:45]}] {local_snip}"
                    else:
                        local_snip = doc_banner[:140]
                    existed = cname in raw_candidates
                    raw_candidates.setdefault(cname, []).append(
                        {
                            "channel": doc_ch,
                            "template_id": f"doc_{getattr(doc, 'strategy', 'html')}",
                            "query": "doc_fetch",
                            "url": doc.url,
                            "title": doc.title or doc.url,
                            "snippet": local_snip[:260],
                            "authority": "gov_registry" if ".gov.cn" in (doc.url or "").lower() else "web_search",
                            "engine": getattr(doc, "strategy", "fetch"),
                        }
                    )
                    if not existed:
                        st["new_companies"] += 1

        # Snowball + Page-Depth rounds within remaining budget
        snowball_terms_all: list[str] = []
        used_queries = {t.query for t in plan1}
        remaining_budget = max(0, query_budget - all_executed)

        if remaining_budget > 0 and (snowball_rounds > 0 or page_depth > 1):
            round_tasks: list[QueryTask] = []
            # 1) Pagination depth=2 on top product/credit queries for 360 & Bing
            if page_depth >= 2:
                for t in plan1:
                    if t.channel in ("product_longtail", "credit_snippet") and "ddgs" not in t.engines[:1]:
                        round_tasks.append(
                            QueryTask(
                                channel=t.channel,
                                template_id=f"{t.template_id}_p2",
                                query=t.query,
                                engines=[e for e in t.engines if e in ("so360", "bing")] or ["so360", "bing"],
                                page=2,
                                priority=t.priority - 0.1,
                                rationale="第2页翻页深挖长尾中小企业",
                            )
                        )
                        if len(round_tasks) >= max(2, remaining_budget // 2):
                            break

            # 2) Corpus-driven snowball lexicon expansion
            for _rnd in range(max(0, snowball_rounds)):
                new_terms = expand_lexicon_from_corpus(
                    list(raw_candidates.keys()),
                    seed_terms + snowball_terms_all,
                    exclude=set(snowball_terms_all) | set(seed_terms),
                    top_k=6,
                )
                for term in new_terms:
                    snowball_terms_all.append(term)
                    for q_str, ch, engs in (
                        (f"{geo.get('city') or loc} {term} 有限公司", "product_longtail", ["so360", "bing", "ddgs"]),
                        (f"{geo.get('city') or loc} {term} 有限公司 注册资本 成立日期", "credit_snippet", ["so360", "bing"]),
                    ):
                        if q_str not in used_queries:
                            used_queries.add(q_str)
                            round_tasks.append(
                                QueryTask(
                                    channel=ch,
                                    template_id="snowball_term",
                                    query=q_str,
                                    engines=engs,
                                    priority=1.15,
                                    rationale=f"滚雪球扩展词[{term}]",
                                )
                            )
                if not round_tasks:
                    break
                batch_now = round_tasks[:remaining_budget]
                round_tasks = round_tasks[remaining_budget:]
                remaining_budget -= len(batch_now)
                res_snow = await asyncio.gather(
                    *[self._execute_query_task(t, sem, num=15) for t in batch_now],
                    return_exceptions=True,
                )
                all_executed += len(batch_now)
                for item in res_snow:
                    if isinstance(item, BaseException):
                        continue
                    task, hits, blocked_now = item
                    _ingest_hits(task, hits, blocked_now)
                if remaining_budget <= 0:
                    break

            # Execute any remaining page-2 tasks if snowball didn't consume them all
            if remaining_budget > 0 and round_tasks:
                batch_rem = round_tasks[:remaining_budget]
                res_rem = await asyncio.gather(
                    *[self._execute_query_task(t, sem, num=15) for t in batch_rem],
                    return_exceptions=True,
                )
                all_executed += len(batch_rem)
                for item in res_rem:
                    if isinstance(item, BaseException):
                        continue
                    task, hits, blocked_now = item
                    _ingest_hits(task, hits, blocked_now)

        # Persist query_log.jsonl and learned policy memory
        try:
            with query_log_path.open("w", encoding="utf-8") as f:
                for rec in log_records:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except Exception:
            pass
        if self.policy_memory is not None:
            self.policy_memory.save()

        # Merge alias names (e.g. '深圳市X科技有限公司' vs 'X科技有限公司') using canonical_key
        merged: dict[str, tuple[str, list[dict[str, str]]]] = {}
        city_label = geo.get("city") or loc
        for cname, evs in raw_candidates.items():
            ck = canonical_key(cname, city=city_label, prov=prov)
            if ck not in merged:
                merged[ck] = (cname, list(evs))
            else:
                prev_name, prev_evs = merged[ck]
                # Prefer longer explicit city-prefixed legal name
                best_name = cname if len(cname) > len(prev_name) else prev_name
                merged[ck] = (best_name, prev_evs + evs)

        # Regional filtering + Relevance scoring + Scale inference
        enriched_candidates: list[dict[str, Any]] = []
        size_dist: Counter[str] = Counter()
        rel_dist: Counter[str] = Counter()
        combined_terms = list(dict.fromkeys(seed_terms + snowball_terms_all))

        for best_name, evs in merged.values():
            snippets = [f"{e.get('title', '')} {e.get('snippet', '')}" for e in evs]
            if not _is_regional_candidate(best_name, loc, prov, snippets):
                continue
            masked_snippets = [mask_other_companies(s, best_name, city=city_label, prov=prov) for s in snippets]
            rel_label, rel_score, rel_reasons = score_relevance(best_name, masked_snippets, combined_terms, industry)
            scale = infer_company_scale(best_name, masked_snippets)
            channels = list(dict.fromkeys(e.get("channel", "") for e in evs if e.get("channel")))
            rel_dist[rel_label] += 1
            if rel_label != "excluded":
                size_dist[scale["size_class"]] += 1

            enriched_candidates.append(
                {
                    "name": best_name,
                    "channels": channels,
                    "evidence": evs[:5],
                    "evidence_count": len(evs),
                    "relevance": rel_label,
                    "relevance_score": rel_score,
                    "relevance_reasons": rel_reasons,
                    "size_class": scale["size_class"],
                    "size_basis": scale["size_basis"],
                    "status_hint": scale["operating_status"],
                    "capital_wan": scale["capital_wan"],
                    "establish_date": scale["establish_date"],
                    "scale_note": scale["scale_note"],
                    "seed_hits": evs[:3],
                }
            )

        # Sort non-excluded core/related high-evidence enterprises first
        rel_rank = {"core": 0, "related": 1, "excluded": 2}
        enriched_candidates.sort(
            key=lambda c: (rel_rank.get(c["relevance"], 2), -c["relevance_score"], -len(c["channels"]), -c["evidence_count"])
        )
        final_list = enriched_candidates[:max_companies]

        engine_health = self.connectors.open_web.engine_health() if hasattr(self.connectors.open_web, "engine_health") else {}

        return {
            "region_resolved": geo,
            "industry": industry,
            "queries_executed": all_executed,
            "pages_deep_fetched": fetched_pages,
            "discovered_count": len(final_list),
            "companies": final_list,
            "policy_leads": policies,
            "channel_stats": channel_stats,
            "size_distribution": dict(size_dist),
            "relevance_distribution": dict(rel_dist),
            "snowball_terms": snowball_terms_all,
            "engine_health": engine_health,
            "query_log_path": str(query_log_path),
        }
