"""Company scale, operating status, and capital inference (strictly evidence-backed, labeled as inferred)."""

from __future__ import annotations

import re
from typing import Any, Iterable

from industry_graph_mcp.validators import normalize_capital_wan, normalize_establish_date

_EMP_PATTERNS = (
    re.compile(r"(?:参保人数|员工人数|人员规模|职工人数|从业人员)[:：\s为]*约?(\d{1,6})(?:\s*[-~至]\s*(\d{1,6}))?\s*人?"),
    re.compile(r"(\d{1,5})\s*[-~至]\s*(\d{1,5})\s*人"),
)
_MICRO_WORDS = ("小微企业", "微型企业", "初创企业")
_LISTED_WORDS = ("科创板上市", "创业板上市", "主板上市", "A股上市", "股票代码", "上市企业")
_STATUS_WORDS = ("吊销", "注销", "迁出", "停业", "存续", "在业")
_CAP_RE = re.compile(r"(?:注册资本|实缴资本)[:：\s]*([\d.,]+\s*(?:亿|万)?(?:美元|人民币|元)?)")
_DATE_RE = re.compile(r"(?:成立日期|成立时间|成立于)[:：\s]*((?:19|20)\d{2}[年./\-]\d{1,2}(?:[月./\-]\d{1,2}日?)?)")


def infer_company_scale(name: str, evidence_texts: Iterable[str]) -> dict[str, str]:
    """
    Infer enterprise scale ({micro, small, medium, large, unknown}) with explicit `size_basis`.
    Never fabricates defaults when no capital/employee/listed evidence exists.
    """
    raw_blob = "\n".join(str(t or "") for t in evidence_texts)
    blob = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff\d])", "", raw_blob)
    capital_wan = ""
    cm = _CAP_RE.search(blob)
    if cm:
        ok, cval = normalize_capital_wan(cm.group(1))
        if ok:
            capital_wan = cval

    est_date = ""
    dm = _DATE_RE.search(blob)
    if dm:
        ok_d, dval = normalize_establish_date(dm.group(1))
        if ok_d:
            est_date = dval

    status_hint = ""
    for st in _STATUS_WORDS:
        if st in blob:
            status_hint = st
            break

    # 1. Explicit headcount / insured employees
    emp_n: int | None = None
    emp_raw = ""
    for pat in _EMP_PATTERNS:
        em = pat.search(blob)
        if em:
            lo = int(em.group(1))
            hi = int(em.group(2)) if em.lastindex and em.group(2) else lo
            emp_n = hi
            emp_raw = em.group(0)
            break

    if emp_n is not None:
        if emp_n < 20:
            sc = "micro"
        elif emp_n < 100:
            sc = "small"
        elif emp_n < 500:
            sc = "medium"
        else:
            sc = "large"
        return {
            "size_class": sc,
            "size_basis": "employees",
            "capital_wan": capital_wan,
            "establish_date": est_date,
            "operating_status": status_hint,
            "scale_note": f"推断（基于人员规模线索: {emp_raw}）",
        }

    # 2. Explicit SME/micro snippet marker or listed firm marker (ignore FAQ interrogatives like '是小微企业吗')
    blob_no_faq = re.sub(r"是不是小微企业|是小微企业吗|小微企业吗", "", blob)
    if any(w in blob for w in _LISTED_WORDS) or "股份有限公司" in name and capital_wan and float(capital_wan) >= 5000:
        return {
            "size_class": "large",
            "size_basis": "listed_hint",
            "capital_wan": capital_wan,
            "establish_date": est_date,
            "operating_status": status_hint,
            "scale_note": "推断（基于上市/大型股份公司公开披露线索）",
        }

    if any(w in blob_no_faq for w in _MICRO_WORDS):
        return {
            "size_class": "micro",
            "size_basis": "employees",
            "capital_wan": capital_wan,
            "establish_date": est_date,
            "operating_status": status_hint,
            "scale_note": "推断（搜索摘要显式标注为小微企业）",
        }

    # 3. Registered capital heuristic
    if capital_wan:
        try:
            cap = float(capital_wan)
        except ValueError:
            cap = -1.0
        if cap >= 0:
            if cap <= 200:
                sc = "micro"
            elif cap <= 2000:
                sc = "small"
            elif cap <= 10000:
                sc = "medium"
            else:
                sc = "large"
            return {
                "size_class": sc,
                "size_basis": "capital_heuristic",
                "capital_wan": capital_wan,
                "establish_date": est_date,
                "operating_status": status_hint,
                "scale_note": f"推断（按注册资本约{capital_wan}万元估算，实际规模待参保数据核验）",
            }

    return {
        "size_class": "unknown",
        "size_basis": "none",
        "capital_wan": "",
        "establish_date": est_date,
        "operating_status": status_hint,
        "scale_note": "未取得人员或注册资本线索（unknown）",
    }
