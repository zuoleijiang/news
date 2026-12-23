"""全球头条选题策略：国家级/区域重要来源 + 硬新闻过滤。"""
from __future__ import annotations

import re

from .common import load_yaml

_POLICY = None


def policy() -> dict:
    global _POLICY
    if _POLICY is None:
        try:
            d = load_yaml("global_headlines.yml") or {}
            _POLICY = d if isinstance(d, dict) else {}
        except Exception:  # noqa: BLE001
            _POLICY = {}
    return _POLICY


def _hit(text: str, words: list[str]) -> bool:
    low = (text or "").lower()
    for w in words or []:
        wl = str(w or "").strip().lower()
        if not wl:
            continue
        if re.search(r"[a-z0-9]", wl):
            if re.search(r"(?<![a-z0-9])" + re.escape(wl) + r"(?![a-z0-9])", low):
                return True
        elif re.search(r"[\u0400-\u04ff]", wl) and " " not in wl and "-" not in wl:
            # 俄语等西里尔词干只要求“词首匹配”，避免短词干命中单词中间：
            # 例如 газ（天然气）不应命中 магазины（商店）。
            if re.search(r"(?<!\w)" + re.escape(wl), low):
                return True
        elif wl in low:
            return True
    return False


def is_soft(title: str, summary: str = "") -> bool:
    return _hit((title or "") + " " + (summary or ""), policy().get("soft_keywords") or [])


def has_feature_keywords(title: str, summary: str = "") -> bool:
    return _hit((title or "") + " " + (summary or ""),
                policy().get("military_feature_keywords") or [])


def count_keywords(title: str, summary: str, words: list[str]) -> int:
    text = (title or "") + " " + (summary or "")
    return sum(1 for w in words or [] if _hit(text, [w]))


def is_hard(title: str, summary: str = "") -> bool:
    return _hit((title or "") + " " + (summary or ""), policy().get("hard_keywords") or [])


def region_item_allowed(item: dict, region_id: str) -> bool:
    p = policy()
    allowed = set(p.get("allowed_sources") or [])
    if allowed and item.get("source_id") not in allowed:
        return False
    title, summary = item.get("title") or "", item.get("summary") or ""
    if is_soft(title, summary):
        return False
    if region_id in set(p.get("limited_regions") or []):
        return True
    return is_hard(title, summary)


def is_national_official(title: str, summary: str = "", heat: float = 0, n_sources: int = 0) -> bool:
    p = policy()
    text = (title or "") + " " + (summary or "")
    if any(str(x) in text for x in (p.get("official_national_indicators") or [])):
        return True
    local = any(str(x) in text for x in (p.get("official_local_terms") or []))
    if not local:
        local = any(str(x) in text for x in (p.get("official_province_names") or []))
    if not local:
        return True
    try:
        threshold = float(p.get("official_local_exception_heat", 3.0))
    except (TypeError, ValueError):
        threshold = 3.0
    try:
        src_threshold = int(p.get("official_local_exception_sources", 4))
    except (TypeError, ValueError):
        src_threshold = 4
    return float(heat or 0) >= threshold or int(n_sources or 0) >= src_threshold


def military_item_allowed(title: str, summary: str = "") -> bool:
    p = policy()
    text = (title or "") + " " + (summary or "")
    if is_soft(title, summary):
        return False
    if _hit(text, p.get("military_feature_keywords") or []):
        return False
    return _hit(text, p.get("military_keywords") or [])


def official_item_allowed(source_id: str, section: str, title: str, summary: str = "",
                          *, heat: float = 0, n_sources: int = 0) -> bool:
    p = policy()
    allowed_sections = set(p.get("official_allowed_sections") or [])
    if allowed_sections and section not in allowed_sections:
        return False
    if source_id in set(p.get("official_excluded_sources") or []):
        return False
    if not is_national_official(title, summary, heat, n_sources):
        return False
    if is_soft(title, summary):
        return False
    if section == "军事" and not military_item_allowed(title, summary):
        return False
    return True
