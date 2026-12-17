"""云端/本地重渲染 A 首页和事件页（不抓取，只用现有 DB）。"""
from __future__ import annotations

from src.common import db, load_yaml
from src.run import load_follows, load_for_render
from src.render import write_all, write_follow
from src.topics import build_topics
from src.regions import build_regions
from src.localize import attach as attach_localizations, attach_all_titles
from src.official import build_official, build_source_health
from src.domain_headlines import build_domain_headlines
from src.topic_brief import attach_briefs


def main() -> None:
    conn = db()
    events, community = load_for_render(conn, top=25)
    sources = {s["id"]: s for s in (load_yaml("sources.yml") or {}).get("sources", [])}
    follows = load_follows(conn)
    meta = {
        "articles": conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0],
        "events": conn.execute("SELECT COUNT(*) FROM events").fetchone()[0],
        "sources": len(sources),
        "community": len(community),
    }
    topics = build_topics(conn)
    regions = build_regions(conn)
    attach_localizations(conn, topics, regions, max_new=0)
    try:
        attach_all_titles(conn, events, extra=follows, max_new=0)
    except Exception as e:  # noqa: BLE001
        print("attach_all_titles failed:", e)
    attach_briefs(conn, topics, max_new=0)
    print(write_all(events, community, meta, sources, follows, topics, regions,
                    official=build_official(conn), health=build_source_health(conn),
                    domains=build_domain_headlines(conn)))
    for row in conn.execute("SELECT * FROM followed_events").fetchall():
        f = dict(row)
        arts = [dict(r) for r in conn.execute(
            """SELECT a.* FROM followed_articles fa JOIN articles a ON a.id = fa.article_id
               WHERE fa.follow_id = ? ORDER BY a.published""", (f["id"],)).fetchall()]
        write_follow(f, arts, sources)


if __name__ == "__main__":
    main()
