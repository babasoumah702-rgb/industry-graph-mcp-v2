"""Cached asynchronous multi-engine OpenWeb search & compliant document fetcher."""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from typing import Any, Iterable
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from industry_graph_mcp.config import cache_dir
from industry_graph_mcp.connectors.base import (
    ConnectorStatus,
    DataConnector,
    PageDocument,
    SearchHit,
)
from industry_graph_mcp.connectors.document_parser import parse_bytes
from industry_graph_mcp.connectors.engines import (
    BROWSER_HEADERS,
    EngineGuard,
    configured_api_engines,
    detect_block_reason,
    extract_domain,
    search_bing,
    search_bocha,
    search_ddgs,
    search_so360,
    search_tavily,
)

# Strictly never scrape gated commercial credit / anti-bot portals; snippets only.
_NO_FETCH_DOMAINS: set[str] = {
    "qcc.com",
    "tianyancha.com",
    "aiqicha.baidu.com",
    "xin.baidu.com",
    "qixin.com",
    "gsxt.gov.cn",
    "creditchina.gov.cn",
    "zxgk.court.gov.cn",
    "wenshu.court.gov.cn",
}

_BINARY_EXTS = (".pdf", ".xlsx", ".xlsm", ".xls", ".docx", ".doc")
_MAX_DOC_BYTES = 25 * 1024 * 1024


def is_no_fetch_domain(url: str) -> bool:
    host = (urlparse(url or "").hostname or "").lower().strip()
    if not host:
        return False
    return any(host == d or host.endswith("." + d) for d in _NO_FETCH_DOMAINS)


def _classify_url_authority(url: str) -> str:
    u = (url or "").lower()
    if ".gov.cn" in u or "gsxt.gov.cn" in u or "chinabidding" in u:
        return "gov_registry"
    if "creditchina" in u or "wenshu" in u or "zxgk.court" in u:
        return "judicial_public"
    if any(k in u for k in ("sse.com.cn", "szse.cn", "cninfo.com.cn", "bse.cn")):
        return "exchange_disclosure"
    return "web_search"


def _extract_clean_text(html: str, url: str) -> str:
    try:
        import trafilatura

        txt = trafilatura.extract(html, url=url, include_comments=False, include_tables=True)
        if txt and len(txt) > 180:
            return txt
    except Exception:
        pass
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "nav", "footer", "header", "aside", "iframe", "noscript"]):
        tag.decompose()
    body = soup.find("main") or soup.find("article") or soup.find(id="content") or soup.body
    raw = body.get_text(separator="\n", strip=True) if body else soup.get_text(separator="\n", strip=True)
    return "\n".join(ln.strip() for ln in raw.splitlines() if ln.strip())


def _is_binary_document_response(url: str, content_type: str) -> bool:
    clean_u = (url or "").split("?", 1)[0].lower()
    ct = (content_type or "").lower()
    if clean_u.endswith(_BINARY_EXTS):
        return True
    return any(
        tok in ct
        for tok in (
            "application/pdf",
            "spreadsheetml.sheet",
            "application/vnd.ms-excel",
            "wordprocessingml.document",
            "application/msword",
        )
    )


class OpenWebConnector(DataConnector):
    """Rate-limited async multi-engine search (DDGS + Bing + 360 + optional APIs) & doc parser."""

    name = "open_web"

    def __init__(self, concurrency: int = 10, ttl_seconds: int = 3600 * 12):
        self._sem = asyncio.Semaphore(max(1, concurrency))
        self._ttl = ttl_seconds
        self._cache_root = cache_dir() / "open_web"
        self._cache_root.mkdir(parents=True, exist_ok=True)
        self.guard = EngineGuard(cooldown_seconds=900.0)

    def status(self) -> ConnectorStatus:
        return ConnectorStatus(
            name=self.name,
            kind="public_web",
            configured=True,
            active=True,
            description="免费三引擎聚合检索（DDGS + Bing CN + 360 搜索，含反爬熔断与 PDF/XLS/DOCX 解析 + 磁盘缓存）",
            required_env=[],
        )

    def engine_health(self) -> dict[str, Any]:
        return self.guard.snapshot()

    def _cache_get(self, key: str) -> Any | None:
        p = self._cache_root / f"{hashlib.sha256(key.encode('utf-8')).hexdigest()[:24]}.json"
        if not p.exists():
            return None
        try:
            payload = json.loads(p.read_text(encoding="utf-8"))
            if time.time() - payload.get("ts", 0) <= self._ttl:
                return payload.get("data")
        except Exception:
            return None
        return None

    def _cache_set(self, key: str, data: Any) -> None:
        p = self._cache_root / f"{hashlib.sha256(key.encode('utf-8')).hexdigest()[:24]}.json"
        try:
            p.write_text(json.dumps({"ts": time.time(), "data": data}, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def _resolve_engines(self, query: str, engines: str | Iterable[str] | None) -> list[str]:
        if engines is None or engines == "auto":
            low = (query or "").lower()
            base = ["ddgs"] if ("site:" in low or "filetype:" in low) else ["ddgs", "bing", "so360"]
            for api_eng in configured_api_engines():
                if api_eng not in base:
                    base.append(api_eng)
            return base
        if isinstance(engines, str):
            return [e.strip().lower() for e in engines.split(",") if e.strip()]
        return [str(e).strip().lower() for e in engines if str(e).strip()]

    async def _run_engine(self, eng: str, query: str, num: int, page: int) -> list[dict[str, str]]:
        async with self._sem:
            if eng == "ddgs":
                return await asyncio.to_thread(search_ddgs, query, num, guard=self.guard)
            if eng == "bing":
                return await asyncio.to_thread(search_bing, query, num, page, guard=self.guard)
            if eng == "so360":
                return await asyncio.to_thread(search_so360, query, num, page, guard=self.guard)
            if eng == "bocha":
                return await asyncio.to_thread(search_bocha, query, num, guard=self.guard)
            if eng == "tavily":
                return await asyncio.to_thread(search_tavily, query, num, guard=self.guard)
            return []

    async def search(
        self,
        query: str,
        num: int = 10,
        *,
        engines: str | Iterable[str] | None = None,
        page: int = 1,
    ) -> list[SearchHit]:
        active_engines = self._resolve_engines(query, engines)
        ckey = f"search_v3::{','.join(active_engines)}::{page}::{num}::{query}"
        cached = self._cache_get(ckey)
        if cached is not None:
            out_cached: list[SearchHit] = []
            for h in cached:
                out_cached.append(
                    SearchHit(
                        title=h.get("title", ""),
                        url=h.get("url", ""),
                        snippet=h.get("snippet", ""),
                        query=h.get("query", query),
                        connector=h.get("connector", self.name),
                        authority_type=h.get("authority_type", "web_search"),
                        engine=h.get("engine", ""),
                        domain=h.get("domain", extract_domain(h.get("url", ""))),
                    )
                )
            return out_cached

        batches = await asyncio.gather(*[self._run_engine(eng, query, num, page) for eng in active_engines])
        hits: list[SearchHit] = []
        seen_urls: set[str] = set()
        for rows in batches:
            for r in rows:
                url = str(r.get("url") or "").strip()
                norm_u = url.rstrip("/").lower()
                if url and norm_u in seen_urls:
                    continue
                if norm_u:
                    seen_urls.add(norm_u)
                hits.append(
                    SearchHit(
                        title=str(r.get("title") or ""),
                        url=url,
                        snippet=str(r.get("snippet") or ""),
                        query=query,
                        connector=self.name,
                        authority_type=_classify_url_authority(url),
                        engine=str(r.get("engine") or ""),
                        domain=str(r.get("domain") or extract_domain(url)),
                    )
                )
        if hits:
            self._cache_set(ckey, [h.to_dict() for h in hits])
        return hits

    def _fetch_sync(self, url: str, timeout: int, max_chars: int) -> PageDocument:
        if is_no_fetch_domain(url):
            return PageDocument(url=url, title="", content="", status=0, strategy="skipped_policy", error="no_fetch_domain")

        dom = extract_domain(url)
        if dom and self.guard.is_open(dom):
            return PageDocument(url=url, title="", content="", status=0, strategy="blocked", error="circuit_open")

        import requests

        try:
            sess = requests.Session()
            sess.headers.update(BROWSER_HEADERS)
            resp = sess.get(url, timeout=timeout, allow_redirects=True, stream=True)
            ct = str(resp.headers.get("Content-Type") or "").lower()
            final_url = str(resp.url or url)

            # Strict block / 4xx / captcha trip — NEVER route through jina!
            if 400 <= resp.status_code < 500:
                reason = detect_block_reason(resp.status_code, final_url) or f"http_{resp.status_code}"
                if dom:
                    self.guard.trip(dom, reason)
                return PageDocument(url=url, title="", content="", status=resp.status_code, strategy="blocked", error=reason)

            # Read bounded payload up to 25MB
            chunks: list[bytes] = []
            total = 0
            for chunk in resp.iter_content(chunk_size=65536):
                if not chunk:
                    continue
                chunks.append(chunk)
                total += len(chunk)
                if total >= _MAX_DOC_BYTES:
                    break
            raw_bytes = b"".join(chunks)

            # Binary gov/association documents (.pdf/.xlsx/.xls/.docx)
            if _is_binary_document_response(final_url, ct):
                parsed = parse_bytes(raw_bytes, url=final_url, content_type=ct)
                txt = (parsed.get("text") or "").strip()
                if txt:
                    return PageDocument(
                        url=url,
                        title=str(parsed.get("title") or ""),
                        content=txt[:max_chars],
                        status=resp.status_code,
                        strategy=str(parsed.get("kind") or "doc"),
                        error=str(parsed.get("error") or ""),
                    )
                return PageDocument(
                    url=url,
                    title="",
                    content="",
                    status=resp.status_code,
                    strategy=str(parsed.get("kind") or "doc"),
                    error=str(parsed.get("error") or "empty_binary_doc"),
                )

            if resp.status_code >= 500:
                return PageDocument(url=url, title="", content="", status=resp.status_code, strategy="failed", error=f"http_{resp.status_code}")

            enc = resp.apparent_encoding or resp.encoding or "utf-8"
            html = raw_bytes.decode(enc, errors="ignore")
            reason = detect_block_reason(resp.status_code, final_url, html)
            if reason:
                if dom:
                    self.guard.trip(dom, reason)
                return PageDocument(url=url, title="", content="", status=resp.status_code, strategy="blocked", error=reason)

            soup = BeautifulSoup(html, "lxml")
            title = soup.title.string.strip() if soup.title and soup.title.string else ""
            text = _extract_clean_text(html, url)
            if len(text) >= 40:
                return PageDocument(url=url, title=title, content=text[:max_chars], status=resp.status_code, strategy="direct")

            # ONLY allow r.jina.ai when HTTP 200 succeeded without captcha, solely because body was empty/JS shell
            if resp.status_code == 200:
                try:
                    jresp = requests.get(
                        f"https://r.jina.ai/{url}",
                        headers={"User-Agent": BROWSER_HEADERS["User-Agent"], "X-Return-Format": "markdown"},
                        timeout=timeout,
                    )
                    if jresp.status_code == 200 and jresp.text.strip():
                        return PageDocument(
                            url=url,
                            title=title,
                            content=jresp.text.strip()[:max_chars],
                            status=200,
                            strategy="jina",
                        )
                except Exception as exc:
                    return PageDocument(url=url, title=title, content="", status=resp.status_code, strategy="failed", error=str(exc))

            return PageDocument(url=url, title=title, content="", status=resp.status_code, strategy="failed", error="empty_content")
        except Exception as exc:
            return PageDocument(url=url, title="", content="", status=0, strategy="failed", error=str(exc))

    async def fetch(self, url: str, max_chars: int = 10000) -> PageDocument:
        if is_no_fetch_domain(url):
            return PageDocument(url=url, title="", content="", status=0, strategy="skipped_policy", error="no_fetch_domain")
        ckey = f"fetch_v2::{max_chars}::{url}"
        cached = self._cache_get(ckey)
        if cached is not None:
            return PageDocument(**cached)
        async with self._sem:
            doc = await asyncio.to_thread(self._fetch_sync, url, 15, max_chars)
        if doc.content:
            self._cache_set(ckey, doc.__dict__)
        return doc
