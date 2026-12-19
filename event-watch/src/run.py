"""项目 A 入口：抓取 -> 入库 -> 聚类 -> 渲染。"""
from __future__ import annotations

import argparse
import sys
import traceback

from .classify import classify_pending
from .cluster import build_events
from .common import db, fingerprint, load_yaml, log
from .fetch import fetch_community, fetch_media
from .render import write_all
from .topics import build_topics
from .regions import build_regions
from .localize import attach as attach_localizations, attach_all_titles
from .official import build_official, build_source_health
from .domain_headlines import build_domain_headlines
from .auto_topics import refresh_auto_topics
from .topic_brief import attach_briefs


def load_follows(conn) -> list[dict]:
    rows = conn.execute(
        """SELECT f.id, f.title, f.last_refresh,
                  (SELECT COUNT(*) FROM followed_articles fa WHERE fa.follow_id = f.id) AS n_articles,
                  (SELECT COUNT(DISTINCT a.lang) FROM followed_articles fa JOIN articles a
                     ON a.id = fa.article_id WHERE fa.follow_id = f.id) AS n_langs,
                  (SELECT COUNT(DISTINCT a.source_id) FROM followed_articles fa JOIN articles a
                     ON a.id = fa.article_id WHERE fa.follow_id = f.id) AS n_sources
           FROM followed_events f WHERE f.active != 0 ORDER BY f.id""").fetchall()
    return [dict(r) for r in rows]


def persist(media: list[dict], community: list[dict], conn) -> None:
    for m in media:
        aid = fingerprint((m["source_id"] or "") + "|" + (m.get("url") or m["title"]))
        conn.execute("""INSERT OR REPLACE INTO articles
            (id,source_id,title,summary,url,published,fetched,lang,country,mtype,weight)
            VALUES (?,?,?,?,?,?,datetime('now'),?,?,?,?)""",
            (aid, m["source_id"], m["title"], m.get("summary", ""), m.get("url", ""),
             m["published_iso"], m["lang"], m["country"], m["mtype"], m["weight"]))
    for c in community:
        conn.execute("""INSERT OR REPLACE INTO community
            (id,title,url,points,comments,created,source,source_id,lang,discussion_score)
            VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (c["id"], c["title"], c["url"], c["points"], c["comments"], c["created"], c["source"],
             c.get("source_id") or "", c.get("lang") or "", float(c.get("discussion_score") or 0)))
    conn.commit()


def load_for_render(conn, top: int = 25):
    seen = {}
    queries = []
    for d in ("politics", "tech", "society"):
        queries.append(("SELECT * FROM events WHERE domain=? AND n_sources>=2 ORDER BY heat DESC LIMIT ?", (d, 40)))
        queries.append(("SELECT * FROM events WHERE domain=? AND n_sources<2 ORDER BY first_ts DESC LIMIT ?", (d, 80)))
        queries.append(("SELECT * FROM events WHERE domain=? AND community_heat>0 ORDER BY community_heat DESC LIMIT ?", (d, 15)))
    for sql, params in queries:
        for r in conn.execute(sql, params).fetchall():
            seen[r["id"]] = dict(r)
    # 关注/历史关注事件即使不在当前热点榜，也要生成/刷新其事件页
    try:
        for fr in conn.execute("SELECT seed_event_id FROM followed_events").fetchall():
            r = conn.execute("SELECT * FROM events WHERE id = ?", (fr["seed_event_id"],)).fetchone()
            if r:
                seen[r["id"]] = dict(r)
    except Exception:  # noqa: BLE001
        pass
    events = []
    for d in seen.values():
        d["members"] = [dict(r) for r in conn.execute(
            """SELECT a.* FROM event_articles ea JOIN articles a ON a.id = ea.article_id
               WHERE ea.event_id = ? ORDER BY a.published""", (d["id"],)).fetchall()]
        events.append(d)
    events.sort(key=lambda e: (e["n_sources"] >= 2, e.get("heat") or 0), reverse=True)
    community = [dict(r) for r in conn.execute(
        "SELECT * FROM community ORDER BY points DESC LIMIT 200").fetchall()]
    return events, community


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="项目 A 事件观察台 P0")
    ap.add_argument("--days", type=int, default=2)
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--refresh-follows", action="store_true",
                    help="刷新关注事件（每个事件每日最多自动一次）")
    args = ap.parse_args(argv)

    conn = db()
    media = fetch_media(days=args.days, conn=conn)
    community = fetch_community()
    persist(media, community, conn)
    n_events = build_events(days=args.days)
    cstats = classify_pending(conn)
    log(f"classify: {cstats}")

    if args.refresh_follows:
        from . import follow
        today_utc = __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).strftime("%Y-%m-%d")
        rows = conn.execute("SELECT id, last_refresh FROM followed_events").fetchall()
        for r in rows:
            if not (r["last_refresh"] or "").startswith(today_utc):
                try:
                    follow.refresh(conn, r["id"], days=args.days + 5)
                except Exception as e:  # noqa: BLE001
                    log(f"follow refresh failed {r['id']}: {e}")

    events, community_rows = load_for_render(conn, top=args.top)
    sources = {s["id"]: s for s in (load_yaml("sources.yml") or {}).get("sources", [])}
    follows = load_follows(conn)
    try:
        attach_all_titles(conn, events, extra=follows, max_new=0)
    except Exception as e:  # noqa: BLE001
        log(f"attach_all_titles failed: {e}")
    meta = {"articles": conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0],
            "events": n_events, "sources": len(sources), "community": len(community_rows)}
    refresh_auto_topics(conn)
    topics = build_topics(conn)
    regions = build_regions(conn)
    attach_localizations(conn, topics, regions, max_new=0)
    attach_briefs(conn, topics, max_new=0)
    official = build_official(conn)
    domains = build_domain_headlines(conn)
    health = build_source_health(conn)
    path = write_all(events, community_rows, meta, sources, follows, topics, regions,
                     official=official, health=health, domains=domains)
    log(f"done: {meta}")
    print(f"抓取 {len(media)} 篇 · 事件 {n_events} · 列表页 {path}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        raise SystemExit(1)
