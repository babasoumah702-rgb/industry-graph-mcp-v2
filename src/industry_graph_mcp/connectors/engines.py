"""Multi-engine public web search adapters with polite throttling & anti-bot circuit breakers."""

from __future__ import annotations

import os
import random
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote_plus, urlparse

from bs4 import BeautifulSoup

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

CAPTCHA_URL_RE = re.compile(r"(?:captcha|verify|ds_svcp|antispider|wappass\.baidu)", re.I)
CAPTCHA_TEXT_TOKENS = ("验证码", "安全验证", "人机验证")
BLOCKED_HTTP_STATUSES = {403, 412, 429}

ENGINE_MIN_INTERVALS: dict[str, float] = {
    "bing": 0.8,
    "so360": 1.2,
    "ddgs": 1.0,
    "bocha": 0.3,
    "tavily": 0.3,
}


def extract_domain(url: str) -> str:
    try:
        host = (urlparse(url).hostname or "").lower().strip()
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


def detect_block_reason(status_code: int, final_url: str, body_text: str = "") -> str:
    """Return non-empty block reason when HTTP/redirect/body indicates anti-bot gating."""
    if status_code in BLOCKED_HTTP_STATUSES:
        return f"http_{status_code}"
    if final_url and CAPTCHA_URL_RE.search(final_url):
        return "captcha_redirect"
    sample = (body_text or "")[:6000]
    if any(tok in sample for tok in CAPTCHA_TEXT_TOKENS) and len(sample) < 45000:
        # Avoid false positives on large news articles merely mentioning the word 验证码
        if sample.count("验证码") + sample.count("安全验证") + sample.count("人机验证") >= 1 and (
            "请输入" in sample or "点击" in sample or "滑动" in sample or "安全验证" in sample or "人机验证" in sample or len(sample) < 8000
        ):
            return "captcha_challenge"
    return ""


@dataclass
class _GuardEntry:
    open_until: float = 0.0
    reason: str = ""
    fails: int = 0
    last_request: float = 0.0


class EngineGuard:
    """Thread-safe per-engine / per-domain circuit breaker & polite rate limiter."""

    def __init__(self, cooldown_seconds: float = 900.0) -> None:
        self._cooldown = cooldown_seconds
        self._lock = threading.Lock()
        self._entries: dict[str, _GuardEntry] = {}

    def is_open(self, key: str) -> bool:
        if not key:
            return False
        now = time.time()
        with self._lock:
            ent = self._entries.get(key)
            if not ent:
                return False
            if ent.open_until > now:
                return True
            if ent.open_until > 0:
                ent.open_until = 0.0
            return False

    def trip(self, key: str, reason: str) -> None:
        if not key:
            return
        now = time.time()
        with self._lock:
            ent = self._entries.setdefault(key, _GuardEntry())
            ent.fails += 1
            ent.reason = reason
            ent.open_until = now + self._cooldown

    def wait_slot(self, engine: str) -> None:
        min_gap = ENGINE_MIN_INTERVALS.get(engine, 0.5)
        jitter = random.uniform(0.0, 0.4)
        delay = 0.0
        with self._lock:
            ent = self._entries.setdefault(engine, _GuardEntry())
            now = time.monotonic()
            elapsed = now - ent.last_request if ent.last_request > 0 else min_gap
            if elapsed < min_gap:
                delay = (min_gap - elapsed) + jitter
                ent.last_request = now + delay
            else:
                ent.last_request = now
        if delay > 0:
            time.sleep(min(delay, 2.5))

    def snapshot(self) -> dict[str, Any]:
        now = time.time()
        with self._lock:
            out: dict[str, Any] = {}
            for k, ent in sorted(self._entries.items()):
                rem = max(0.0, round(ent.open_until - now, 1))
                out[k] = {
                    "circuit_open": rem > 0,
                    "remaining_sec": rem,
                    "reason": ent.reason,
                    "fails": ent.fails,
                }
            return out


def _clean_cjk_fragment_text(node: Any) -> str:
    """Collapse search-engine highlight tag spacing cleanly without mangling words."""
    raw = node.get_text("", strip=True) if node else ""
    return re.sub(r"\s+", " ", raw).strip()


def parse_so360_html(html: str, num: int = 15, query: str = "") -> list[dict[str, str]]:
    """Parse 360 Search (so.com) organic + company_info mohe + related lead blocks."""
    soup = BeautifulSoup(html or "", "lxml")
    out: list[dict[str, str]] = []

    for li in soup.select("li.res-list")[: max(1, num)]:
        a = li.select_one("h3 a")
        if not a:
            continue
        title = _clean_cjk_fragment_text(a)
        mdurl = str(a.get("data-mdurl") or a.get("data-url") or "").strip()
        href = str(a.get("href") or "").strip()
        if mdurl.startswith("http"):
            final_url = mdurl
            dom = extract_domain(mdurl)
        elif href.startswith("http"):
            final_url = href
            dom = "" if "so.com/link" in href.lower() else extract_domain(href)
        else:
            continue

        desc_node = (
            li.select_one("p.res-desc")
            or li.select_one(".res-comm-con")
            or li.select_one(".mh-desc")
            or li.select_one(".g-figure-caption")
            or li.select_one(".res-rich")
        )
        if desc_node:
            snippet = desc_node.get_text(" ", strip=True)
        else:
            clone = BeautifulSoup(str(li), "lxml")
            for t in clone.select("h3, style, script"):
                t.decompose()
            snippet = clone.get_text(" ", strip=True)
        snippet = re.sub(r"\s+", " ", snippet).strip()

        out.append(
            {
                "title": title,
                "url": final_url,
                "snippet": snippet[:500],
                "engine": "so360",
                "domain": dom,
            }
        )

    # Harvest clean "其他人还搜了" company-suffix leads when available
    rec_links = [
        _clean_cjk_fragment_text(a)
        for a in soup.select("li.res-recommend-tag-cover a")
        if any(suf in (a.get_text() or "") for suf in ("有限公司", "公司", "集团"))
    ]
    if rec_links:
        out.append(
            {
                "title": f"{query or '360'} 相关企业联想扩展",
                "url": f"https://www.so.com/s?q={quote_plus(query or 'company')}&related=1",
                "snippet": "、".join(dict.fromkeys(rec_links)),
                "engine": "so360",
                "domain": "so.com",
            }
        )
    return out


def parse_bing_html(html: str, num: int = 15) -> list[dict[str, str]]:
    """Parse Bing CN (cn.bing.com) SERP HTML into structured search rows."""
    soup = BeautifulSoup(html or "", "lxml")
    out: list[dict[str, str]] = []
    for li in soup.select("li.b_algo")[: max(1, num)]:
        a = li.select_one("h2 a")
        if not a:
            continue
        href = str(a.get("href") or "").strip()
        if not href.startswith("http"):
            continue
        title = _clean_cjk_fragment_text(a)
        cap = li.select_one(".b_caption p") or li.select_one("p")
        snippet = cap.get_text(" ", strip=True) if cap else ""
        snippet = re.sub(r"\s+", " ", snippet).strip()
        out.append(
            {
                "title": title,
                "url": href,
                "snippet": snippet[:500],
                "engine": "bing",
                "domain": extract_domain(href),
            }
        )
    return out


def search_ddgs(query: str, num: int = 10, *, guard: EngineGuard) -> list[dict[str, str]]:
    if guard.is_open("ddgs"):
        return []
    guard.wait_slot("ddgs")
    try:
        from ddgs import DDGS

        with DDGS() as ddgs:
            rows = list(ddgs.text(query, region="cn-zh", max_results=num))
        out: list[dict[str, str]] = []
        for r in rows:
            u = str(r.get("href") or r.get("url") or "").strip()
            if not u:
                continue
            out.append(
                {
                    "title": str(r.get("title") or ""),
                    "url": u,
                    "snippet": str(r.get("body") or r.get("snippet") or ""),
                    "engine": "ddgs",
                    "domain": extract_domain(u),
                }
            )
        return out
    except Exception:
        return []


def search_bing(query: str, num: int = 10, page: int = 1, *, guard: EngineGuard) -> list[dict[str, str]]:
    if guard.is_open("bing"):
        return []
    guard.wait_slot("bing")
    import requests

    try:
        first = max(1, (page - 1) * 10 + 1)
        resp = requests.get(
            "https://cn.bing.com/search",
            params={"q": query, "count": min(20, max(5, num)), "first": first, "mkt": "zh-CN"},
            headers=BROWSER_HEADERS,
            timeout=9,
            allow_redirects=True,
        )
        reason = detect_block_reason(resp.status_code, str(resp.url), resp.text)
        if reason:
            guard.trip("bing", reason)
            return []
        if resp.status_code != 200:
            return []
        return parse_bing_html(resp.text, num=num)
    except Exception:
        return []


def search_so360(query: str, num: int = 10, page: int = 1, *, guard: EngineGuard) -> list[dict[str, str]]:
    if guard.is_open("so360"):
        return []
    guard.wait_slot("so360")
    import requests

    try:
        resp = requests.get(
            "https://www.so.com/s",
            params={"q": query, "pn": max(1, page)},
            headers=BROWSER_HEADERS,
            timeout=10,
            allow_redirects=True,
        )
        reason = detect_block_reason(resp.status_code, str(resp.url), resp.text)
        if reason:
            guard.trip("so360", reason)
            return []
        if resp.status_code != 200:
            return []
        return parse_so360_html(resp.text, num=num, query=query)
    except Exception:
        return []


def search_bocha(query: str, num: int = 10, *, guard: EngineGuard) -> list[dict[str, str]]:
    key = os.environ.get("BOCHA_API_KEY", "").strip()
    if not key or guard.is_open("bocha"):
        return []
    guard.wait_slot("bocha")
    import requests

    try:
        resp = requests.post(
            "https://api.bochaai.com/v1/web-search",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={"query": query, "count": min(20, max(1, num)), "summary": True},
            timeout=10,
        )
        if resp.status_code in BLOCKED_HTTP_STATUSES:
            guard.trip("bocha", f"http_{resp.status_code}")
            return []
        if resp.status_code != 200:
            return []
        payload = resp.json() if resp.text else {}
        items = (((payload.get("data") or {}).get("webPages") or {}).get("value")) or []
        out: list[dict[str, str]] = []
        for it in items:
            if not isinstance(it, dict):
                continue
            u = str(it.get("url") or "").strip()
            if not u:
                continue
            out.append(
                {
                    "title": str(it.get("name") or it.get("title") or ""),
                    "url": u,
                    "snippet": str(it.get("summary") or it.get("snippet") or ""),
                    "engine": "bocha",
                    "domain": extract_domain(u),
                }
            )
        return out[:num]
    except Exception:
        return []


def search_tavily(query: str, num: int = 10, *, guard: EngineGuard) -> list[dict[str, str]]:
    key = os.environ.get("TAVILY_API_KEY", "").strip()
    if not key or guard.is_open("tavily"):
        return []
    guard.wait_slot("tavily")
    import requests

    try:
        resp = requests.post(
            "https://api.tavily.com/search",
            headers={"Content-Type": "application/json"},
            json={"api_key": key, "query": query, "max_results": min(20, max(1, num))},
            timeout=10,
        )
        if resp.status_code in BLOCKED_HTTP_STATUSES:
            guard.trip("tavily", f"http_{resp.status_code}")
            return []
        if resp.status_code != 200:
            return []
        payload = resp.json() if resp.text else {}
        items = payload.get("results") or []
        out: list[dict[str, str]] = []
        for it in items:
            if not isinstance(it, dict):
                continue
            u = str(it.get("url") or "").strip()
            if not u:
                continue
            out.append(
                {
                    "title": str(it.get("title") or ""),
                    "url": u,
                    "snippet": str(it.get("content") or it.get("snippet") or ""),
                    "engine": "tavily",
                    "domain": extract_domain(u),
                }
            )
        return out[:num]
    except Exception:
        return []


def configured_api_engines() -> list[str]:
    out: list[str] = []
    if os.environ.get("BOCHA_API_KEY", "").strip():
        out.append("bocha")
    if os.environ.get("TAVILY_API_KEY", "").strip():
        out.append("tavily")
    return out
