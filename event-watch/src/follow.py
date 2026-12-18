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
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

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


def _rule_keywords(title: str, titles: list[str]) -> dict:
    """无 LLM 时的关键词兜底：直接用种子标题的实体/词干。"""
    words = []
    for t in [title] + list(titles or []):
        for w in sorted(tokens(t or "")):
            w = str(w).strip().lower()
            if len(w) < 2 or w.isdigit() or w in words:
                continue
            words.append(w)
            if len(words) >= 24:
                break
        if len(words) >= 24:
            break
    return {"rule": words} if words else {}


def _rule_prejudge(a: dict) -> dict | None:
    """规则高置信候选直接接收；其余才交给 LLM（hybrid 模式）。"""
    hits = int(a.get("_hits") or 0)
    sim = float(a.get("_sim") or 0.0)
    if hits >= 4 or sim >= 0.50:
        return {"same": True, "conf": 0.90, "why": "规则高置信"}
    if hits >= 2 and sim >= 0.35:
        return {"same": True, "conf": 0.78, "why": "规则标题+关键词"}
    return None


def _verdict_key(fid: int, f_title: str, seed_titles: list[str], a: dict) -> str:
    return llm.make_key(
        "follow_judge", fid, f_title or "", sorted(seed_titles or []), a.get("id"),
        a.get("title") or "", a.get("summary") or "", llm.MODEL,
        llm.PROMPT_VERSION["follow_judge"])


def _add_verdict(conn, fid: int, a: dict, v: dict, source: str) -> int:
    try:
        conf = float(v.get("conf") or 0)
    except (TypeError, ValueError):
        conf = 0.0
    if not v.get("same") or conf < 0.6:
        return 0
    cur = conn.execute("INSERT OR IGNORE INTO followed_articles VALUES (?,?,?,?,?)",
                       (fid, a["id"], conf, source, _now()))
    return int(cur.rowcount or 0)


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
    if llm.feature_enabled("follow_keywords"):
        try:
            keywords = llm.expand_keywords(ev["title"], titles)
        except Exception as e:  # noqa: BLE001
            log(f"expand_keywords failed: {e}")
    if not keywords:
        keywords = _rule_keywords(ev["title"], titles)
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


def _fetch_latest_news(conn, fid: int, days: int = 3, title: str | None = None) -> int:
    """事件更新时刷新外部来源：抓取已配置媒体源 + Google News 针对事件标题的搜索。"""
    from .common import get, load_yaml, parse_dt, session
    from .fetch import fetch_media, parse_feed
    from .run import persist

    if title is None:
        f = conn.execute("SELECT title FROM followed_events WHERE id = ?", (fid,)).fetchone()
        if not f:
            return 0
        title = f["title"]
    since = datetime.now(timezone.utc) - timedelta(days=days)
    media = []
    try:
        cfg = load_yaml("event_refresh_sources.yml") or {}
        ids = set(cfg.get("sources") or [])
        media = fetch_media(days=days, source_ids=ids, conn=conn)
    except Exception as e:  # noqa: BLE001
        log(f"targeted fetch_media failed: {e}")
    # Google News RSS search：补抓未在我们源列表中的媒体（标题直接作为查询）
    try:
        q = re.sub(r"\s+", " ", title or "").strip()
        if q:
            url = ("https://news.google.com/rss/search?q=" + quote(q)
                   + "&hl=en-US&gl=US&ceid=US:en")
            r = get(session(), url, timeout=(8, 20))
            src_cfg = (load_yaml("sources.yml") or {}).get("sources", [])
            by_name = {}
            for s in src_cfg:
                for k in (s.get("name"), s.get("publisher"), s.get("id")):
                    if k:
                        by_name[str(k).lower()] = s
            for it in parse_feed(r.content, max_items=50):
                dt = parse_dt(it.get("published"))
                if not dt or dt < since:
                    continue
                pub = (it.get("publisher") or "").strip()
                s = by_name.get(pub.lower()) if pub else None
                if s:
                    source_id, lang = s["id"], s.get("lang")
                    country, mtype, weight = s.get("country"), s.get("mtype"), s.get("weight")
                else:
                    text = (it.get("title") or "") + " " + (it.get("summary") or "")
                    if re.search(r"[\u4e00-\u9fff]", text):
                        lang = "zh"
                    elif re.search(r"[\u0400-\u04ff]", text):
                        lang = "ru"
                    elif re.search(r"[\u0600-\u06ff]", text):
                        lang = "ar"
                    else:
                        lang = "en"
                    source_id, country, mtype, weight = "google_news_search", "INT", "聚合", 0.60
                media.append({
                    "source_id": source_id, "title": it["title"], "summary": it["summary"],
                    "url": it["url"], "lang": lang, "country": country, "mtype": mtype,
                    "weight": weight,
                    "published_iso": dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                })
    except Exception as e:  # noqa: BLE001
        log(f"targeted google news failed: {e}")
    if media:
        persist(media, [], conn)
    log(f"targeted fetch follow #{fid}: {len(media)} items")
    return len(media)


def update_event(conn, event_id: str, days: int = 2) -> dict:
    """独立更新事件：抓取最新报道并重建事件簇，不创建或修改关注状态。"""
    ev = conn.execute("SELECT id, title FROM events WHERE id = ?", (event_id,)).fetchone()
    if not ev:
        return {"ok": False, "error": "事件不存在"}
    fetched = _fetch_latest_news(conn, 0, days=min(max(days, 1), 2), title=ev["title"])
    from .cluster import build_events
    from .classify import classify_pending
    events_n = build_events(days=min(max(days, 1), 2))
    try:
        classify_pending(conn)
    except Exception as e:  # noqa: BLE001
        log(f"update-event classify failed: {e}")
    return {"ok": True, "fetched": fetched, "events": events_n, "event_id": event_id}


def refresh(conn, fid: int, days: int = 7, max_cand: int = 30, batch: int = 8,
            fetch_latest: bool = False) -> int:
    f = conn.execute("SELECT * FROM followed_events WHERE id = ?", (fid,)).fetchone()
    if not f:
        print(f"关注事件不存在: {fid}")
        return 0
    if f["active"] == 0:
        print(f"关注事件 #{fid} 已取消关注，保留历史，不再刷新。")
        return 0
    if fetch_latest:
        _fetch_latest_news(conn, fid, days=max(1, min(days, 2)))
    followed = {r["article_id"] for r in conn.execute(
        "SELECT article_id FROM followed_articles WHERE follow_id = ?", (fid,))}
    seed_rows = [dict(r) for r in conn.execute(
        """SELECT a.* FROM followed_articles fa JOIN articles a ON a.id = fa.article_id
           WHERE fa.follow_id = ? ORDER BY a.published""", (fid,)).fetchall()]
    seed_titles = _anchor_titles(f["title"], [a["title"] for a in seed_rows])

    keywords = json.loads(f["keywords"] or "{}")
    if not keywords:
        if llm.feature_enabled("follow_keywords"):
            try:
                keywords = llm.expand_keywords(f["title"], seed_titles)
            except Exception as e:  # noqa: BLE001
                log(f"expand_keywords failed: {e}")
        if not keywords:
            keywords = _rule_keywords(f["title"], seed_titles)
        conn.execute("UPDATE followed_events SET keywords = ? WHERE id = ?",
                     (json.dumps(keywords, ensure_ascii=False), fid))
        conn.commit()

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
    if cands:
        conn.commit()
        mode = llm.follow_mode()
        decisions = []
        pending = []
        for a in cands:
            if mode != "full":
                rv = _rule_prejudge(a)
                if rv:
                    decisions.append((a, rv, "rule"))
                    continue
            ckey = _verdict_key(fid, f["title"], seed_titles, a)
            cached = llm.cache_get("follow_judge", ckey)
            if isinstance(cached, dict) and "same" in cached:
                decisions.append((a, cached, "llm"))
            else:
                pending.append((a, ckey))

        for a, v, src in decisions:
            added += _add_verdict(conn, fid, a, v, src)
        conn.commit()

        if pending and llm.feature_enabled("follow_judge"):
            try:
                max_batches = max(0, int(os.environ.get("EW_LLM_JUDGE_MAX_PER_FOLLOW", "2")))
            except (TypeError, ValueError):
                max_batches = 2
            batches = 0
            for start in range(0, len(pending), batch):
                if batches >= max_batches or llm.budget_left() <= 0:
                    break
                chunk_pending = pending[start:start + batch]
                chunk = [a for a, _ in chunk_pending]
                try:
                    verdicts = llm.judge_candidates(f["title"], seed_titles, chunk)
                except (llm.LLMDisabled, llm.BudgetExceeded) as e:
                    log(f"judge stopped: {e}")
                    break
                except Exception as e:  # noqa: BLE001
                    log(f"judge failed: {e}")
                    batches += 1
                    continue
                batches += 1
                payloads = []
                for v in verdicts:
                    try:
                        idx = int(v.get("i")) - 1
                    except (TypeError, ValueError):
                        continue
                    if not (0 <= idx < len(chunk_pending)):
                        continue
                    a, ckey = chunk_pending[idx]
                    payloads.append((a, ckey, {
                        "same": bool(v.get("same")), "conf": float(v.get("conf") or 0),
                        "why": str(v.get("why") or "")[:200],
                    }))
                # 先写独立缓存连接，再写主连接并提交，避免两个连接同时持有写锁。
                for a, ckey, payload in payloads:
                    llm.cache_set("follow_judge", ckey, payload, model=llm.MODEL,
                                  prompt_version=llm.PROMPT_VERSION["follow_judge"], ttl_days=14)
                for a, ckey, payload in payloads:
                    added += _add_verdict(conn, fid, a, payload, "llm")
                conn.commit()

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
