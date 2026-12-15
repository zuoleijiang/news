"""关注事件：手动添加、跨语种召回、LLM 边界判定、渲染。

用法：
  python -m src.follow add <event_id>
  python -m src.follow list
  python -m src.follow refresh <id> [--days 7]
  python -m src.follow remove <id>
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone

from . import llm
from .cluster import detect_countries
from .common import db, jaccard, log, tokens
from .render import write_follow


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_CJK = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")


def _hit(word: str, text: str) -> bool:
    w = (word or "").strip().lower()
    if not w:
        return False
    if _CJK.search(w):
        return w in text
    return re.search(r"(?<![\w])" + re.escape(w) + r"(?![\w])", text) is not None


def _anchor_titles(title: str, titles: list[str], k: int = 3) -> list[str]:
    """只取与事件标题最相似的几条作为锚点，避免被自动聚类里的噪声成员带偏。"""
    base = tokens(title)
    others = []
    for t in titles:
        if not t or t == title:
            continue
        sim = jaccard(base, tokens(t))
        if sim >= 0.15:
            others.append((sim, t))
    others.sort(reverse=True)
    out = [title]
    for _, t in others[:k]:
        if t not in out:
            out.append(t)
    return out


def add(conn, event_id: str) -> int | None:
    ev = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
    if not ev:
        print(f"事件不存在: {event_id}")
        return None
    row = conn.execute("SELECT id, active FROM followed_events WHERE seed_event_id = ?", (event_id,)).fetchone()
    if row:
        if row["active"] == 0:
            conn.execute("UPDATE followed_events SET active = 1 WHERE id = ?", (row["id"],))
            conn.commit()
            _render(conn, row["id"])
            print(f"已重新关注：id={row['id']}")
        else:
            print(f"已关注：id={row['id']}")
        return row["id"]
    arts = [dict(r) for r in conn.execute(
        """SELECT a.* FROM event_articles ea JOIN articles a ON a.id = ea.article_id
           WHERE ea.event_id = ? ORDER BY a.published""", (event_id,)).fetchall()]
    titles = _anchor_titles(ev["title"], [a["title"] for a in arts])
    keywords = {}
    if llm.available():
        try:
            keywords = llm.expand_keywords(ev["title"], titles)
        except Exception as e:  # noqa: BLE001
            log(f"expand_keywords failed: {e}")
    cur = conn.execute(
        """INSERT INTO followed_events(title, seed_event_id, keywords, seed_articles, created, last_refresh)
           VALUES (?,?,?,?,?,?)""",
        (ev["title"], event_id, json.dumps(keywords, ensure_ascii=False),
         json.dumps([a["id"] for a in arts]), _now(), _now()))
    fid = cur.lastrowid
    for a in arts:
        conn.execute("INSERT OR REPLACE INTO followed_articles VALUES (?,?,?,?,?)",
                     (fid, a["id"], 1.0, "seed", _now()))
    conn.commit()
    _render(conn, fid)
    n_kw = sum(len(v) for v in keywords.values())
    print(f"已关注 #{fid}：{ev['title']}（种子 {len(arts)} 篇，扩展关键词 {n_kw} 个，语言 {len(keywords)}）")
    return fid


def refresh(conn, fid: int, days: int = 7, max_cand: int = 30, batch: int = 8) -> int:
    f = conn.execute("SELECT * FROM followed_events WHERE id = ?", (fid,)).fetchone()
    if not f:
        print(f"关注事件不存在: {fid}")
        return 0
    if f["active"] == 0:
        print(f"关注事件 #{fid} 已取消关注，保留历史，不再刷新。")
        return 0
    followed = {r["article_id"] for r in conn.execute(
        "SELECT article_id FROM followed_articles WHERE follow_id = ?", (fid,))}
    seed_rows = [dict(r) for r in conn.execute(
        """SELECT a.* FROM followed_articles fa JOIN articles a ON a.id = fa.article_id
           WHERE fa.follow_id = ? ORDER BY a.published""", (fid,)).fetchall()]
    seed_titles = _anchor_titles(f["title"], [a["title"] for a in seed_rows])

    keywords = json.loads(f["keywords"] or "{}")
    if not keywords and llm.available():
        try:
            keywords = llm.expand_keywords(f["title"], seed_titles)
            conn.execute("UPDATE followed_events SET keywords = ? WHERE id = ?",
                         (json.dumps(keywords, ensure_ascii=False), fid))
            conn.commit()
        except Exception as e:  # noqa: BLE001
            log(f"expand_keywords failed: {e}")

    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM articles WHERE published >= ?", (since,)).fetchall()]

    seed_tok = [tokens(t) for t in seed_titles]
    scored = []
    for a in rows:
        if a["id"] in followed:
            continue
        text = ((a["title"] or "") + " " + (a["summary"] or "")).lower()
        hits, hit_langs = 0, set()
        for lang, words in keywords.items():
            for w in words:
                if _hit(w, text):
                    hits += 1
                    hit_langs.add(lang)
        t = tokens(a["title"])
        sim = max((jaccard(t, s) for s in seed_tok), default=0.0)
        if not (hits >= 2 or sim >= 0.25):
            continue
        score = hits * 1.0 + sim * 2.0 + float(a.get("weight") or 0) * 0.5
        a["_hits"] = hits
        a["_langs"] = hit_langs
        a["_sim"] = sim
        a["_score"] = score
        scored.append(a)

    scored.sort(key=lambda x: x["_score"], reverse=True)
    cands = scored[:max_cand]
    added = 0
    if cands and llm.available():
        for i in range(0, len(cands), batch):
            chunk = cands[i:i + batch]
            try:
                verdicts = llm.judge_candidates(f["title"], seed_titles, chunk)
            except Exception as e:  # noqa: BLE001
                log(f"judge failed: {e}")
                continue
            for v in verdicts:
                idx = v["i"] - 1
                if not (0 <= idx < len(chunk)):
                    continue
                if v["same"] and v["conf"] >= 0.6:
                    a = chunk[idx]
                    conn.execute("INSERT OR IGNORE INTO followed_articles VALUES (?,?,?,?,?)",
                                 (fid, a["id"], float(v["conf"]), "llm", _now()))
                    added += 1
    conn.execute("UPDATE followed_events SET last_refresh = ? WHERE id = ?", (_now(), fid))
    conn.commit()
    _render(conn, fid)
    print(f"refresh #{fid}：候选 {len(cands)}，新增 {added}，累计 "
          f"{conn.execute('SELECT COUNT(*) FROM followed_articles WHERE follow_id=?', (fid,)).fetchone()[0]} 篇")
    if llm.USAGE.get("calls"):
        print("LLM 用量：", dict(llm.USAGE))
    return added


def remove(conn, fid: int) -> None:
    """取消关注：保留历史报道/分析，只更新 active=0，不再刷新与新增内容。"""
    conn.execute("UPDATE followed_events SET active = 0, unfollowed_at = ? WHERE id = ?", (_now(), fid))
    conn.commit()
    _render(conn, fid)
    print(f"已取消关注 #{fid}（历史保留，不再新增）")


def lst(conn) -> None:
    rows = conn.execute(
        """SELECT f.*, (SELECT COUNT(*) FROM followed_articles fa WHERE fa.follow_id = f.id) AS n
           FROM followed_events f ORDER BY f.id""").fetchall()
    if not rows:
        print("还没有关注事件。")
        return
    for r in rows:
        print(f"#{r['id']}  {r['title'][:80]}  | 报道 {r['n']} | 刷新 {r['last_refresh']}")


def _render(conn, fid: int) -> None:
    from .common import load_yaml
    f = dict(conn.execute("SELECT * FROM followed_events WHERE id = ?", (fid,)).fetchone())
    arts = [dict(r) for r in conn.execute(
        """SELECT a.* FROM followed_articles fa JOIN articles a ON a.id = fa.article_id
           WHERE fa.follow_id = ? ORDER BY a.published""", (fid,)).fetchall()]
    sources = {s["id"]: s for s in (load_yaml("sources.yml") or {}).get("sources", [])}
    write_follow(f, arts, sources)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m src.follow", description="关注事件")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add"); a.add_argument("event_id")
    sub.add_parser("list")
    r = sub.add_parser("refresh"); r.add_argument("id", type=int); r.add_argument("--days", type=int, default=7)
    d = sub.add_parser("remove"); d.add_argument("id", type=int)
    an = sub.add_parser("analyze"); an.add_argument("id", type=int)
    args = ap.parse_args(argv)
    conn = db()
    if args.cmd == "add":
        add(conn, args.event_id)
    elif args.cmd == "list":
        lst(conn)
    elif args.cmd == "refresh":
        refresh(conn, args.id, days=args.days)
    elif args.cmd == "remove":
        remove(conn, args.id)
    elif args.cmd == "analyze":
        from .analyze import analyze_follow
        analyze_follow(conn, args.id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
