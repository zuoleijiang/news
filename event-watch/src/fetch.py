"""抓取层：媒体 RSS/Atom + Hacker News（社区）。"""
from __future__ import annotations

import concurrent.futures as cf
import re
from datetime import datetime, timedelta, timezone

from lxml import etree

from .common import fingerprint, get, iso, load_yaml, log, parse_dt, session


def _clean(s) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = re.sub(r"&[a-z]+;", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _local(el, name: str) -> str:
    for c in el:
        tag = c.tag.split("}")[-1].lower()
        if tag == name and (c.text or "").strip():
            return (c.text or "").strip()
    return ""


def parse_feed(content: bytes, max_items: int = 80) -> list[dict]:
    """兼容 RSS 2.0、RSS 1.0(RDF)、Atom（按 local-name 取，避开命名空间差异）。"""
    out = []
    parser = etree.XMLParser(recover=True, huge_tree=True, resolve_entities=False)
    try:
        root = etree.fromstring(content, parser)
    except Exception:  # noqa: BLE001
        return out
    items = root.xpath('//*[local-name()="item" or local-name()="entry"]')[:max_items]
    for e in items:
        title = _clean(_local(e, "title"))
        link = _local(e, "link")
        if not link:
            for c in e:
                if c.tag.split("}")[-1].lower() == "link":
                    link = (c.get("href") or "").strip()
                    if link:
                        break
        desc = _clean(_local(e, "description") or _local(e, "summary")
                      or _local(e, "content") or _local(e, "encoded"))
        pub = (_local(e, "pubdate") or _local(e, "published")
               or _local(e, "updated") or _local(e, "date"))
        if not title:
            continue
        out.append({"title": title[:300], "url": link, "summary": desc[:400], "published": pub,
                    "publisher": _clean(_local(e, "source"))})
    return out


def fetch_media(days: int = 2, source_ids: set | None = None) -> list[dict]:
    cfg = load_yaml("sources.yml") or {}
    sources = cfg.get("sources") or []
    if source_ids:
        sources = [s for s in sources if s.get("id") in source_ids]
    since = datetime.now(timezone.utc) - timedelta(days=days)

    def one(src):
        try:
            r = get(session(), src["url"], timeout=(10, 25))
            items = parse_feed(r.content)
        except Exception as e:  # noqa: BLE001
            log(f"feed fail {src['id']}: {e}")
            return []
        res = []
        for it in items:
            dt = parse_dt(it["published"])
            if dt is None:
                # 无日期或无法解析日期的条目（常见于长期未更新的静态 RSS）直接丢弃，避免旧闻被当作今天
                continue
            if dt < since:
                continue
            it.update({"source_id": src["id"], "lang": src["lang"], "country": src["country"],
                       "mtype": src["mtype"], "weight": src["weight"], "published_iso": iso(dt)})
            res.append(it)
        return res

    all_items = []
    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        for r in ex.map(one, sources):
            all_items.extend(r)
    log(f"media fetched: {len(all_items)} from {len(sources)} sources")
    return all_items


def fetch_community() -> list[dict]:
    cfg = load_yaml("sources.yml") or {}
    s = session()
    out = []
    for c in cfg.get("community") or []:
        try:
            r = get(s, c["url"])
            hits = r.json().get("hits", [])
        except Exception as e:  # noqa: BLE001
            log(f"community fail {c['id']}: {e}")
            continue
        for h in hits:
            title = (h.get("title") or "").strip()
            if not title:
                continue
            out.append({"id": str(h.get("objectID")), "title": title, "url": h.get("url") or "",
                        "points": int(h.get("points") or 0), "comments": int(h.get("num_comments") or 0),
                        "created": h.get("created_at") or "", "source": c["name"]})
    log(f"community fetched: {len(out)}")
    return out
