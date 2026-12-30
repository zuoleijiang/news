"""区域头条合集：按区域主要媒体轮流取最新头条，让小语种/非热门地区有稳定露出。"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from .common import load_yaml
from .headline_policy import region_item_allowed


_WIRE_PREFIX = re.compile(
    r"^(?:\((?:lead|urgent|update|corrected|rpt|1st ld|2nd ld|3rd ld|4th ld|5th ld)\)|"
    r"\[(?:속보|速報|快讯|快訊)\]\s*)",
    re.I,
)


def _title_key(title: str) -> str:
    """区域头条去重键：去掉 Yonhap 连续更新前缀与韩/日/中文快讯标记。"""
    t = (title or "").strip()
    for _ in range(2):
        t2 = _WIRE_PREFIX.sub("", t).strip()
        if t2 == t:
            break
        t = t2
    return re.sub(r"\W+", "", t.lower())[:90]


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
        rid = rg.get("id") or ""
        src_ids = [s for s in (rg.get("sources") or []) if s in src_by_id]
        queues = {sid: list(by_source.get(sid) or []) for sid in src_ids}
        items, seen, seen_urls = [], set(), set()

        def next_allowed(sid: str):
            """从该源队列取出下一条通过区域硬新闻策略的稿件；被拒稿不占名额。"""
            q = queues.get(sid) or []
            src = src_by_id.get(sid, {})
            min_fetched = str(src.get("region_min_fetched") or "")
            while q:
                a = q.pop(0)
                title = a.get("title") or ""
                key = _title_key(title)
                url_key = (a.get("url") or "").strip().lower()
                if not key or key in seen or (url_key and url_key in seen_urls):
                    continue
                # 切换 RSS 后忽略旧源残留：只认切换后重新抓取入库的稿件。
                if min_fetched and (a.get("fetched") or "") < min_fetched:
                    continue
                item = {
                    "id": a.get("id"),
                    "title": title,
                    "url": a.get("url") or "",
                    "summary": a.get("summary") or "",
                    "source_id": sid,
                    "source_name": src.get("name") or sid,
                    "publisher": src.get("publisher") or sid,
                    "lang": a.get("lang") or "",
                    "published": a.get("published") or "",
                }
                if not region_item_allowed(item, rid):
                    continue
                seen.add(key)
                if url_key:
                    seen_urls.add(url_key)
                return item
            return None

        # 每轮先从每个仍有硬新闻的媒体各取一条，再补下一条；这样软新闻/小稿不会占满候选池，
        # 也不会让更新更频繁的单一媒体挤掉同区域其他媒体。
        # 同一出版方（含多语言子站）本区域最多保留 1 条，优先让不同媒体/国家轮流上榜
        max_per_publisher = 1
        pub_used = defaultdict(int)
        for _round in range(6):
            round_items = []
            for sid in src_ids:
                src = src_by_id.get(sid, {})
                pub = src.get("publisher") or sid
                if pub_used[pub] >= max_per_publisher:
                    continue
                it = next_allowed(sid)
                if it:
                    pub_used[it.get("publisher") or sid] += 1
                    round_items.append(it)
            if not round_items:
                break
            round_items.sort(key=lambda x: x.get("published") or "", reverse=True)
            items.extend(round_items)
            if len(items) >= limit:
                break
        items = items[:limit]
        if not items:
            out.append({
                "id": rid, "name": rg.get("name"), "countries": rg.get("countries") or [],
                "n_sources": 0, "n_langs": 0, "items": [], "empty": True,
            })
            continue
        out.append({
            "id": rid, "name": rg.get("name"), "countries": rg.get("countries") or [],
            "n_sources": len({x.get("publisher") or x["source_id"] for x in items}),
            "n_langs": len({x["lang"] for x in items if x["lang"]}),
            "items": items,
        })
    return out
