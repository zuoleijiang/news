"""云端/本地重渲染 A 首页和事件页（不抓取，只用现有 DB）。"""
from __future__ import annotations

from src.common import db, load_yaml
from src.run import load_follows, load_for_render
from src.render import write_all
from src.topics import build_topics
from src.regions import build_regions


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
    print(write_all(events, community, meta, sources, follows, build_topics(conn), build_regions(conn)))


if __name__ == "__main__":
    main()
