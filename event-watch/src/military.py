"""军事与安全头条：权威军事来源 + 硬军事新闻筛选。"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from .common import load_yaml
from .headline_policy import military_item_allowed


def build_military(conn, days: int = 2, limit: int = 12) -> list[dict]:
    cfg = load_yaml("global_headlines.yml") or {}
    ids = set(cfg.get("military_sources") or [])
    src_cfg = load_yaml("sources.yml") or {}
    src_by_id = {s.get("id"): s for s in (src_cfg.get("sources") or [])}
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
    items, seen = [], set()
    for r in rows:
        sid = r["source_id"]
        if ids and sid not in ids:
            continue
        title, summary = r["title"] or "", r["summary"] or ""
        if not military_item_allowed(title, summary):
            continue
        key = re.sub(r"\W+", "", title.lower())[:90]
        if not key or key in seen:
            continue
        seen.add(key)
        src = src_by_id.get(sid, {})
        items.append({
            "id": r["id"], "title": title, "url": r["url"] or "", "summary": summary,
            "source_id": sid, "source_name": src.get("name") or sid,
            "lang": r["lang"] or "", "published": r["published"] or "",
            "weight": float(src.get("weight") or 0),
            "_heat": heat.get(r["id"], 0.0),
        })
    items.sort(key=lambda x: (round(x["_heat"], 2), x["weight"], x["published"]), reverse=True)
    return items[:limit]
