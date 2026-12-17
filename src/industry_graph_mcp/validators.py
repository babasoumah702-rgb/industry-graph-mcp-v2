"""Deterministic field validators — GB 32100-2015 USCC check digit, phones, dates, capital & risk."""

from __future__ import annotations

import re

# GB 32100-2015 character mapping & weights for 18-digit Unified Social Credit Code
_USCC_CHARS = "0123456789ABCDEFGHJKLMNPQRTUWXY"
_USCC_MAP = {ch: idx for idx, ch in enumerate(_USCC_CHARS)}
_USCC_WEIGHTS = (1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28)

_CLEAN_NAME_PREFIX = re.compile(r"^[\ufeff\s]*(?:\d+[\.、\s]+)?")
_DATE_RE = re.compile(r"((?:19|20)\d{2})[年./\-](\d{1,2})(?:[月./\-](\d{1,2})日?)?")
_PHONE_RE = re.compile(r"(?<![0-9A-Za-z])(?:\+?86[-\s]?)?(1[3-9]\d{9}|0\d{2,3}[-\s]?\d{7,8})(?![0-9A-Za-z])")
_USCC_MASK_RE = re.compile(r"(?<![0-9A-Za-z])[159Y][1239]\d{6}[0-9A-Z]{10}(?![0-9A-Za-z])")
_CAP_RE = re.compile(r"([\d,]+(?:\.\d+)?)\s*(亿|万)?")


def clean_company_name(name: str) -> str:
    """Strip BOM, numbering prefixes, and surrounding brackets."""
    text = (name or "").strip()
    text = _CLEAN_NAME_PREFIX.sub("", text).strip()
    return text.strip("《》【】「」\"' ")


def validate_uscc(code: str) -> tuple[bool, str]:
    """Validate an 18-char Unified Social Credit Code under GB 32100-2015 check-digit math."""
    raw = (code or "").strip().upper()
    if len(raw) != 18:
        return False, "length_not_18"
    # Leading registry + org-type codes: 1/5/9/Y and 1/2/3/9
    if raw[0] not in "159Y" or raw[1] not in "1239":
        return False, "invalid_registry_prefix"
    if not raw[2:8].isdigit():
        return False, "invalid_region_digits"
    if any(ch not in _USCC_MAP for ch in raw):
        return False, "invalid_charset"
    total = sum(_USCC_MAP[raw[i]] * _USCC_WEIGHTS[i] for i in range(17))
    check_idx = (31 - (total % 31)) % 31
    expected = _USCC_CHARS[check_idx]
    if raw[17] != expected:
        return False, f"checksum_mismatch(expected={expected},got={raw[17]})"
    return True, raw


def normalize_phone(phone: str) -> tuple[bool, str]:
    """Validate and normalize Chinese mobile or landline numbers (ignoring USCC/IoT ranges)."""
    masked = _USCC_MASK_RE.sub(" ", phone or "")
    raw = re.sub(r"[()（）]+", "", masked)
    for m in _PHONE_RE.finditer(raw):
        val = re.sub(r"\s+", "", m.group(1))
        digits = re.sub(r"\D", "", val)
        if len(digits) == 11 and digits[:3] in ("140", "141", "144", "146", "148"):
            continue
        if len(set(digits[-7:])) <= 2:
            continue
        return True, val
    return False, ""


def normalize_establish_date(date_str: str) -> tuple[bool, str]:
    """Normalize establish date to YYYY-MM-DD (or YYYY-MM) with year bounds check."""
    m = _DATE_RE.search(date_str or "")
    if not m:
        return False, ""
    yr, mo = int(m.group(1)), int(m.group(2))
    dy = int(m.group(3)) if m.group(3) else None
    if not (1949 <= yr <= 2030 and 1 <= mo <= 12):
        return False, ""
    if dy is not None:
        if not (1 <= dy <= 31):
            return False, ""
        return True, f"{yr:04d}-{mo:02d}-{dy:02d}"
    return True, f"{yr:04d}-{mo:02d}"


def normalize_capital_wan(cap_str: str) -> tuple[bool, str]:
    """Parse registered capital into numeric string in 10k RMB (万)."""
    raw = (cap_str or "").replace("人民币", "").strip()
    m = _CAP_RE.search(raw)
    if not m:
        return False, ""
    num = float(m.group(1).replace(",", ""))
    unit = m.group(2) or "万"
    if unit == "亿":
        num *= 10000.0
    if num <= 0 or num > 1e9:
        return False, ""
    return True, f"{num:g}"
