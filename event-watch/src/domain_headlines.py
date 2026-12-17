"""领域头条：政治 / 经济 / 军事 / 外交 四个独立专区的媒体头条。"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from .common import jaccard, load_yaml, tokens
from .entities import entity_anchors
from .headline_policy import (
    count_keywords, has_feature_keywords, is_soft, military_item_allowed, policy,
)

CATEGORIES = [("politics", "政治"), ("economy", "经济"), ("military", "军事"), ("diplomacy", "外交")]
_TIE_ORDER = ["military", "diplomacy", "economy", "politics"]


def _pick_category(title: str, summary: str) -> str:
    p = policy()
    if is_soft(title, summary) or has_feature_keywords(title, summary):
        return ""
    kws = p.get("domain_keywords") or {}
    if not kws:
        return ""
    # 领域归属以标题为主，避免摘要里的泛词把时装/旅行/地方简讯带进来。
    scores = {cat: count_keywords(title, "", kws.get(cat) or []) for cat, _ in CATEGORIES}
    if max(scores.values(), default=0) <= 0:
        return ""
    if scores.get("military", 0) > 0:
        core = p.get("military_core_keywords") or []
        if count_keywords(title, "", core) <= 0 or not military_item_allowed(title, summary):
            scores["military"] = 0
    if max(scores.values(), default=0) <= 0:
        return ""
    return max(_TIE_ORDER, key=lambda c: (scores.get(c, 0), -_TIE_ORDER.index(c)))


def build_domain_headlines(conn, days: int = 2, limit: int = 8) -> dict[str, list[dict]]:
    p = policy()
    src_cfg = load_yaml("sources.yml") or {}
    src_by_id = {s.get("id"): s for s in (src_cfg.get("sources") or [])}
    official_ids = set((load_yaml("official_sources.yml") or {}).get("sources") or [])
    source_ids = set(p.get("allowed_sources") or []) | set(p.get("military_sources") or []) | official_ids
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    heat = {}
    try:
        for r in conn.execute(
                """SELECT ea.article_id, MAX(e.heat) AS h FROM event_articles ea
                   JOIN events e ON e.id = ea.event_id GROUP BY ea.article_id""").fetchall():
            heat[r["article_id"]] = float(r["h"] or 0)
    except Exception:  # noqa: BLE001
        heat = {}
    rows = conn.execute(
        "SELECT * FROM articles WHERE published >= ? ORDER BY published DESC", (since,)).fetchall()
    out = {cat: [] for cat, _ in CATEGORIES}
    seen = set()
    for r in rows:
        sid = r["source_id"]
        if source_ids and sid not in source_ids:
            continue
        title, summary = r["title"] or "", r["summary"] or ""
        cat = _pick_category(title, summary)
        if not cat:
            continue
        key = re.sub(r"\W+", "", title.lower())[:90]
        if not key or key in seen:
            continue
        seen.add(key)
        src = src_by_id.get(sid, {})
        out.setdefault(cat, []).append({
            "id": r["id"], "title": title, "url": r["url"] or "", "summary": summary,
            "source_id": sid, "source_name": src.get("name") or sid,
            "lang": r["lang"] or "", "published": r["published"] or "",
            "weight": float(src.get("weight") or 0), "_heat": heat.get(r["id"], 0.0),
        })
    for cat in out:
        out[cat].sort(key=lambda x: (round(x["_heat"], 2), x["weight"], x["published"]), reverse=True)
        picked, per_source, stories = [], {}, []
        for it in out[cat]:
            sid = it.get("source_id") or ""
            if per_source.get(sid, 0) >= 2:
                continue
            text = (it.get("title") or "") + " " + (it.get("summary") or "")
            anchors = entity_anchors(text)
            toks = tokens(it.get("title") or "")
            duplicate = False
            for old_anchors, old_toks in stories:
                if len(anchors & old_anchors) >= 2 or jaccard(toks, old_toks) >= 0.35:
                    duplicate = True
                    break
            if duplicate:
                continue
            picked.append(it)
            stories.append((anchors, toks))
            per_source[sid] = per_source.get(sid, 0) + 1
            if len(picked) >= limit:
                break
        out[cat] = picked
    return out
