"""区域头条合集：按区域主要媒体轮流取最新头条，让小语种/非热门地区有稳定露出。"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from .common import load_yaml
from .headline_policy import region_item_allowed


def build_regions(conn, days: int = 2, limit: int = 6) -> list[dict]:
    cfg = load_yaml("regions.yml") or {}
    src_cfg = load_yaml("sources.yml") or {}
    src_by_id = {s["id"]: s for s in src_cfg.get("sources", [])}
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM articles WHERE published >= ? ORDER BY published DESC", (since,)).fetchall()]
    by_source = defaultdict(list)
    for a in rows:
        by_source[a.get("source_id")].append(a)

    out = []
    for rg in cfg.get("regions") or []:
        src_ids = [s for s in (rg.get("sources") or []) if s in src_by_id]
        queues = {sid: list(by_source.get(sid) or []) for sid in src_ids}
        items, seen, seen_urls = [], set(), set()
        collect_limit = max(limit * 4, 24)
        # 先保证每个有内容的主要媒体各出一条，再补第二条，避免单一高产源刷屏；
        # 多收集一些候选，过滤软新闻后再截到 limit。
        for _round in range(6):
            for sid in src_ids:
                q = queues.get(sid) or []
                while q:
                    a = q.pop(0)
                    key = re.sub(r"\W+", "", (a.get("title") or "").lower())[:90]
                    url_key = (a.get("url") or "").strip().lower()
                    if not key or key in seen or (url_key and url_key in seen_urls):
                        continue
                    seen.add(key)
                    if url_key:
                        seen_urls.add(url_key)
                    src = src_by_id.get(sid, {})
                    items.append({
                        "id": a.get("id"),
                        "title": a.get("title") or "",
                        "url": a.get("url") or "",
                        "summary": a.get("summary") or "",
                        "source_id": sid,
                        "source_name": src.get("name") or sid,
                        "lang": a.get("lang") or "",
                        "published": a.get("published") or "",
                    })
                    break
                if len(items) >= collect_limit:
                    break
            if len(items) >= collect_limit:
                break
        if not items:
            out.append({
                "id": rg.get("id"), "name": rg.get("name"),
                "n_sources": 0, "n_langs": 0, "items": [], "empty": True,
            })
            continue
        items.sort(key=lambda x: x.get("published") or "", reverse=True)
        items = [it for it in items if region_item_allowed(it, rg.get("id") or "")]
        if not items:
            out.append({
                "id": rg.get("id"), "name": rg.get("name"),
                "n_sources": 0, "n_langs": 0, "items": [], "empty": True,
            })
            continue
        items = items[:limit]
        out.append({
            "id": rg.get("id"), "name": rg.get("name"),
            "n_sources": len({x["source_id"] for x in items}),
            "n_langs": len({x["lang"] for x in items if x["lang"]}),
            "items": items,
        })
    return out
