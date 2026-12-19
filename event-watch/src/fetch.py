"""抓取层：媒体 RSS/Atom + Hacker News（社区）。"""
from __future__ import annotations

import concurrent.futures as cf
import os
import re
import requests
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


def fetch_media(days: int = 2, source_ids: set | None = None, conn=None) -> list[dict]:
    cfg = load_yaml("sources.yml") or {}
    sources = cfg.get("sources") or []
    if source_ids:
        sources = [s for s in sources if s.get("id") in source_ids]
    since = datetime.now(timezone.utc) - timedelta(days=days)
    health = {}

    def one(src):
        try:
            r = get(session(), src["url"], timeout=(10, 25))
            items = parse_feed(r.content)
        except Exception as e:  # noqa: BLE001
            log(f"feed fail {src['id']}: {e}")
            health[src["id"]] = ("error", 0, str(e)[:300])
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
        health[src["id"]] = ("ok" if res else "empty", len(res), "")
        return res

    all_items = []
    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        for r in ex.map(one, sources):
            all_items.extend(r)
    if conn is not None:
        now = iso(datetime.now(timezone.utc))
        for sid, (status, n, err) in health.items():
            if status in ("ok", "empty"):
                conn.execute(
                    """INSERT INTO source_health(source_id,last_attempt,last_success,status,n_items,error)
                       VALUES(?,?,?,?,?,?)
                       ON CONFLICT(source_id) DO UPDATE SET
                         last_attempt=excluded.last_attempt, last_success=excluded.last_success,
                         status=excluded.status, n_items=excluded.n_items, error=''""",
                    (sid, now, now, status, n, ""))
            else:
                conn.execute(
                    """INSERT INTO source_health(source_id,last_attempt,last_success,status,n_items,error)
                       VALUES(?,?,NULL,?,?,?)
                       ON CONFLICT(source_id) DO UPDATE SET
                         last_attempt=excluded.last_attempt, status=excluded.status,
                         n_items=excluded.n_items, error=excluded.error""",
                    (sid, now, "error", n, err))
        conn.commit()
    log(f"media fetched: {len(all_items)} from {len(sources)} sources")
    return all_items


def fetch_community() -> list[dict]:
    """聚合社区讨论：HN + Lobsters + Reddit + Mastodon + Lemmy。

    原始 points/comments 保留用于展示；discussion_score 按来源内对数归一化到 0–100，
    避免不同平台原始分数直接相加造成偏差。
    """
    cfg = load_yaml("sources.yml") or {}
    commcfg = load_yaml("community_sources.yml") or {}
    reddit_cfg = commcfg.get("reddit") or {}
    reddit_subs = (reddit_cfg.get("subreddits") or ["worldnews", "news", "geopolitics", "technology"]) if reddit_cfg.get("enabled", True) else []
    reddit_limit = int(reddit_cfg.get("limit", 20))
    masto_hosts = (commcfg.get("mastodon") or {}).get("instances") or ["mastodon.social", "fosstodon.org"]
    masto_limit = int((commcfg.get("mastodon") or {}).get("limit", 20))
    lemmy_instances = (commcfg.get("lemmy") or {}).get("instances") or ["lemmy.world"]
    lemmy_limit = int((commcfg.get("lemmy") or {}).get("limit", 30))
    s = session()
    out = []
    def add(item):
        title = (item.get("title") or "").strip()
        if len(title) < 8 or re.search(r"\b(giveaway|promo code|hiring|we'?re hiring|advertisement|sponsored|nsfw|onlyfans)\b", title, re.I):
            return
        item["title"] = title
        item.setdefault("source_id", "")
        item.setdefault("lang", "")
        item.setdefault("discussion_score", 0)
        out.append(item)

    for c in cfg.get("community") or []:
        try:
            r = get(s, c["url"], timeout=(5, 15))
            hits = r.json().get("hits", [])
        except Exception as e:  # noqa: BLE001
            log(f"community fail {c['id']}: {e}")
            continue
        for h in hits:
            title = (h.get("title") or "").strip()
            if not title:
                continue
            add({"id": str(h.get("objectID")), "title": title, "url": h.get("url") or "",
                 "points": int(h.get("points") or 0), "comments": int(h.get("num_comments") or 0),
                 "created": h.get("created_at") or "", "source": c["name"],
                 "source_id": c.get("id") or "hn", "lang": c.get("lang") or "en"})

    # Lobsters
    try:
        r = get(s, "https://lobste.rs/hottest.json", tries=1, timeout=(5, 12))
        for h in (r.json() or [])[:40]:
            title = (h.get("title") or "").strip()
            if not title:
                continue
            sid = str(h.get("short_id") or h.get("short_id_url") or h.get("url") or title)
            add({"id": "lob_" + sid, "title": title,
                 "url": h.get("url") or h.get("short_id_url") or "",
                 "points": int(h.get("score") or 0), "comments": int(h.get("comment_count") or 0),
                 "created": h.get("created_at") or "", "source": "Lobsters",
                 "source_id": "lobsters", "lang": "en"})
    except Exception as e:  # noqa: BLE001
        log(f"community lobsters fail: {e}")

    # Reddit：优先 OAuth client_credentials；未配置时回退公开 JSON（可能 403）
    reddit_token = ""
    rid, rsec = os.environ.get("REDDIT_CLIENT_ID"), os.environ.get("REDDIT_CLIENT_SECRET")
    if rid and rsec:
        try:
            tr = requests.post("https://www.reddit.com/api/v1/access_token", auth=(rid, rsec),
                               data={"grant_type": "client_credentials"},
                               headers={"User-Agent": "event-watch/1.0"}, timeout=15)
            reddit_token = (tr.json() or {}).get("access_token") or ""
        except Exception as e:  # noqa: BLE001
            log(f"community reddit oauth fail: {e}")
    for sub in reddit_subs:
        try:
            if reddit_token:
                r = requests.get(f"https://oauth.reddit.com/r/{sub}/hot?limit={reddit_limit}&raw_json=1",
                                 headers={"Authorization": f"bearer {reddit_token}", "User-Agent": "event-watch/1.0"},
                                 timeout=15)
            else:
                r = get(s, f"https://www.reddit.com/r/{sub}/hot.json?limit={reddit_limit}&raw_json=1", tries=1, timeout=(5, 15))
            if r.status_code == 429:
                log(f"community reddit/{sub} rate limited")
                continue
            children = ((r.json() or {}).get("data") or {}).get("children") or []
            for ch in children[:reddit_limit]:
                d = ch.get("data") or {}
                title = (d.get("title") or "").strip()
                if not title or d.get("stickied"):
                    continue
                created = datetime.fromtimestamp(float(d.get("created_utc") or 0), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                link = d.get("url") or ""
                if not link or link.startswith("/"): link = "https://www.reddit.com" + (d.get("permalink") or "")
                add({"id": "reddit_" + str(d.get("id") or fingerprint(title)), "title": title,
                     "url": link, "points": int(d.get("score") or 0), "comments": int(d.get("num_comments") or 0),
                     "created": created, "source": f"Reddit r/{sub}", "source_id": "reddit", "lang": "en"})
        except Exception as e:  # noqa: BLE001
            log(f"community reddit/{sub} fail: {e}")

    # Mastodon：公共时间线（多实例，HTML 转纯文本）
    import html as _html
    for host in masto_hosts:
        try:
            r = get(s, f"https://{host}/api/v1/timelines/public?limit={masto_limit}", tries=1, timeout=(5, 15))
            for st in (r.json() or [])[:masto_limit]:
                title = _clean(_html.unescape(st.get("content") or ""))
                if not title:
                    continue
                title = title[:220]
                acct = (st.get("account") or {}).get("acct") or host
                add({"id": f"masto_{host}_{st.get('id')}", "title": title,
                     "url": st.get("url") or st.get("uri") or "",
                     "points": int(st.get("favourites_count") or 0) + int(st.get("reblogs_count") or 0),
                     "comments": int(st.get("replies_count") or 0), "created": st.get("created_at") or "",
                     "source": f"Mastodon @{acct}", "source_id": "mastodon",
                     "lang": st.get("language") or ""})
        except Exception as e:  # noqa: BLE001
            log(f"community mastodon/{host} fail: {e}")

    # Lemmy：公共帖子列表（配置化实例）
    for instance in lemmy_instances:
        try:
            r = get(s, f"https://{instance}/api/v3/post/list?sort=Hot&limit={lemmy_limit}", tries=1, timeout=(5, 15))
            data = r.json() or {}
            posts = data.get("posts") if isinstance(data, dict) else data
            for p in (posts or [])[:lemmy_limit]:
                post = p.get("post") or p
                counts = p.get("counts") or {}
                title = (post.get("name") or post.get("title") or "").strip()
                if not title:
                    continue
                community = (p.get("community") or {}).get("name") or ""
                link = post.get("url") or post.get("ap_id") or ""
                add({"id": "lemmy_" + str(post.get("id") or fingerprint(title)), "title": title,
                     "url": link, "points": int(counts.get("score") or post.get("score") or 0),
                     "comments": int(counts.get("comments") or 0), "created": post.get("published") or "",
                     "source": f"Lemmy {community}".strip(), "source_id": "lemmy", "lang": "en"})
        except Exception as e:  # noqa: BLE001
            log(f"community lemmy/{instance} fail: {e}")

    # Bluesky：公共搜索 API
    try:
        from urllib.parse import quote as _q
        bs_cfg = commcfg.get("bluesky") or {}
        bs_queries = (bs_cfg.get("queries") or ["news", "worldnews", "technology"]) if bs_cfg.get("enabled", True) else []
        bs_limit = int((commcfg.get("bluesky") or {}).get("limit", 20))
        for q in bs_queries:
            try:
                r = get(s, f"https://public.api.bsky.app/xrpc/app.bsky.feed.searchPosts?q={_q(q)}&limit={bs_limit}&sort=top", tries=1, timeout=(5, 15))
                for p in (r.json() or {}).get("posts", [])[:bs_limit]:
                    rec = p.get("record") or {}
                    text = re.sub(r"\s+", " ", rec.get("text") or "").strip()
                    if not text:
                        continue
                    author = (p.get("author") or {}).get("handle") or ""
                    uri = p.get("uri") or ""
                    url = p.get("url") or (f"https://bsky.app/profile/{author}/post/{uri.rsplit('/', 1)[-1]}" if author and uri else "")
                    if not url:
                        continue
                    langs = rec.get("langs") or []
                    add({"id": "bsky_" + str(uri.rsplit('/', 1)[-1] or fingerprint(text)), "title": text[:220],
                         "url": url, "points": int(p.get("likeCount") or 0) + int(p.get("repostCount") or 0),
                         "comments": int(p.get("replyCount") or 0), "created": rec.get("createdAt") or "",
                         "source": f"Bluesky @{author}" if author else "Bluesky", "source_id": "bluesky",
                         "lang": langs[0] if langs else ""})
            except Exception as e:  # noqa: BLE001
                log(f"community bluesky/{q} fail: {e}")
    except Exception as e:  # noqa: BLE001
        log(f"community bluesky fail: {e}")

    # V2EX：中文技术与产品社区
    try:
        r = get(s, "https://www.v2ex.com/api/topics/hot.json", tries=1, timeout=(5, 15))
        for t in (r.json() or [])[:30]:
            title = (t.get("title") or "").strip()
            if not title:
                continue
            created = datetime.fromtimestamp(float(t.get("created") or 0), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            add({"id": "v2ex_" + str(t.get("id") or fingerprint(title)), "title": title,
                 "url": t.get("url") or "", "points": 0, "comments": int(t.get("replies") or 0),
                 "created": created, "source": "V2EX", "source_id": "v2ex", "lang": "zh"})
    except Exception as e:  # noqa: BLE001
        log(f"community v2ex fail: {e}")

    # dev.to：开发者社区
    if (commcfg.get("devto") or {}).get("enabled", True):
        try:
            dev_limit = int((commcfg.get("devto") or {}).get("limit", 20))
            r = get(s, f"https://dev.to/api/articles?top=1&per_page={dev_limit}", tries=1, timeout=(5, 15))
            for a in (r.json() or [])[:dev_limit]:
                title = (a.get("title") or "").strip()
                url = a.get("url") or a.get("canonical_url") or ""
                if not title or not url:
                    continue
                add({"id": "devto_" + str(a.get("id") or fingerprint(title)), "title": title,
                     "url": url, "points": int(a.get("positive_reactions_count") or a.get("public_reactions_count") or 0),
                     "comments": int(a.get("comments_count") or 0), "created": a.get("published_at") or "",
                     "source": "dev.to", "source_id": "devto", "lang": "en"})
        except Exception as e:  # noqa: BLE001
            log(f"community devto fail: {e}")

    # 来源内归一化：同一平台内按 log1p(raw) / log1p(max_raw) 映射到 0–100
    import math
    by_src = {}
    for x in out:
        raw = float(x.get("points") or 0) + 2.0 * float(x.get("comments") or 0)
        x["_raw"] = raw
        by_src.setdefault(x.get("source_id"), []).append(x)
    for sid, rows in by_src.items():
        mx = max((r["_raw"] for r in rows), default=0.0)
        for r in rows:
            r["discussion_score"] = round(100.0 * math.log1p(r["_raw"]) / math.log1p(mx), 2) if mx > 0 else 0.0
            r.pop("_raw", None)
    # 同一平台内同标题只留一条
    seen = set()
    uniq = []
    for x in out:
        key = (x.get("source_id"), re.sub(r"\W+", "", x.get("title", "").lower())[:80])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(x)
    log(f"community fetched: {len(uniq)} from {len({x.get('source_id') for x in uniq})} sources")
    return uniq
