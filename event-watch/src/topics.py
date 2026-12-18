"""专题热点：按主题关键词把跨来源、跨语言的报道聚合起来（轻量话题层）。"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from .cluster import detect_countries
from .common import load_yaml, log
from .entities import entity_anchors


def _hit(term: str, text: str) -> bool:
    t = term.lower()
    if re.search(r"[a-z0-9]", t) and re.fullmatch(r"[a-z0-9\- ]+", t):
        return re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", text) is not None
    return t in text


def _topic_url(a: dict) -> str:
    return a.get("url") or ""


def topic_catalog(conn) -> list[dict]:
    """配置专题 + 手动创建专题 + 自动发现专题。"""
    cfg = load_yaml("topics.yml") or {}
    out = []
    for tp in cfg.get("topics") or []:
        d = dict(tp)
        d.setdefault("source", "配置")
        out.append(d)
    try:
        for r in conn.execute(
                "SELECT id, name, terms FROM custom_topics WHERE active != 0 ORDER BY id").fetchall():
            try:
                terms = json.loads(r["terms"] or "[]")
            except Exception:  # noqa: BLE001
                terms = []
            out.append({"id": r["id"], "name": r["name"], "terms": terms, "source": "手动创建"})
    except Exception:  # noqa: BLE001
        pass
    try:
        try:
            rows_auto = conn.execute(
                "SELECT id, name, anchors, terms, reason FROM auto_topics ORDER BY id").fetchall()
        except Exception:  # noqa: BLE001
            rows_auto = conn.execute(
                "SELECT id, name, anchors, terms FROM auto_topics ORDER BY id").fetchall()
        for r in rows_auto:
            try:
                anchors = json.loads(r["anchors"] or "[]")
                terms = json.loads(r["terms"] or "[]")
            except Exception:  # noqa: BLE001
                anchors, terms = [], []
            try:
                reason = r["reason"] or ""
            except Exception:  # noqa: BLE001
                reason = ""
            out.append({"id": r["id"], "name": r["name"], "anchors": anchors,
                        "terms": terms, "reason": reason, "source": "自动发现"})
    except Exception:  # noqa: BLE001
        pass
    return out


def build_topics(conn, days: int = 2, limit: int = 10) -> list[dict]:
    cfg = load_yaml("topics.yml") or {}
    src_cfg = load_yaml("sources.yml") or {}
    pub_map = {s["id"]: (s.get("publisher") or s["id"])
               for s in src_cfg.get("sources", [])}
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM articles WHERE published >= ?", (since,)).fetchall()]
    now = datetime.now(timezone.utc)
    try:
        followed_rows = conn.execute(
            "SELECT topic_id, active FROM followed_topics").fetchall()
        followed_ids = {r["topic_id"] for r in followed_rows if (r["active"] or 0) != 0}
        canceled_ids = {r["topic_id"] for r in followed_rows if (r["active"] or 0) == 0}
    except Exception:  # noqa: BLE001
        followed_ids, canceled_ids = set(), set()
    ea_map = defaultdict(set)
    try:
        for r in conn.execute("SELECT article_id, event_id FROM event_articles").fetchall():
            ea_map[r["article_id"]].add(r["event_id"])
    except Exception:  # noqa: BLE001
        pass
    out = []
    for tp in topic_catalog(conn):
        terms = tp.get("terms") or []
        anchors = tp.get("anchors") or []
        matched = []
        for a in rows:
            text = ((a.get("title") or "") + " " + (a.get("summary") or "")).lower()
            if anchors:
                if all(x in entity_anchors(text) for x in anchors):
                    matched.append(a)
            elif any(_hit(t, text) for t in terms):
                matched.append(a)
        if not matched:
            continue
        pubs = {}
        langs = Counter()
        cset = Counter()
        event_ids = set()
        for a in matched:
            event_ids.update(ea_map.get(a.get("id"), set()))
            pub = pub_map.get(a.get("source_id"), a.get("source_id"))
            pubs[pub] = max(pubs.get(pub, 0.0), float(a.get("weight") or 0))
            langs[a.get("lang") or "?"] += 1
            for c in detect_countries((a.get("title") or "") + " " + (a.get("summary") or "")):
                cset[c] += 1
        last_ts = max((a.get("published") or "") for a in matched)
        try:
            age_h = max(0.0, (now - datetime.fromisoformat(last_ts.replace("Z", "+00:00"))).total_seconds() / 3600)
        except Exception:  # noqa: BLE001
            age_h = 0.0
        decay = 0.5 ** (age_h / 48.0)
        heat = sum(pubs.values()) * decay + 0.03 * len(matched) * decay
        # top headlines: 去重标题，按权重/时间挑
        seen, tops = set(), []
        for a in sorted(matched, key=lambda x: (float(x.get("weight") or 0), x.get("published") or ""), reverse=True):
            key = re.sub(r"\W+", "", (a.get("title") or "").lower())[:80]
            if key in seen:
                continue
            seen.add(key)
            tops.append({"title": a.get("title") or "", "url": _topic_url(a),
                         "source_id": a.get("source_id"), "published": a.get("published"),
                         "id": a.get("id"), "lang": a.get("lang") or "",
                         "summary": a.get("summary") or ""})
            if len(tops) >= 3:
                break
        out.append({
            "id": tp.get("id"), "name": tp.get("name"),
            "n_articles": len({re.sub(r'\W+', '', (a.get("title") or '').lower()) for a in matched}),
            "n_sources": len(pubs), "n_langs": len(langs), "heat": round(heat, 2),
            "countries": ",".join(c for c, _ in cset.most_common(4)),
            "top": tops,
            "event_ids": sorted(event_ids),
            "n_events": len(event_ids),
            "followed": tp.get("id") in followed_ids,
            "ever_followed": tp.get("id") in followed_ids or tp.get("id") in canceled_ids,
            "follow_canceled": tp.get("id") in canceled_ids and tp.get("id") not in followed_ids,
            "source": tp.get("source") or "配置",
            "reason": tp.get("reason") or "",
            "articles": sorted(matched, key=lambda x: x.get("published") or "", reverse=True),
        })
    out.sort(key=lambda x: x["heat"], reverse=True)
    return out[:limit]


def refresh_topic_data(conn, topic_id: str, days: int = 2) -> dict:
    """手动更新专题数据：抓取最新新闻、重建事件与自动专题，不改关注状态。"""
    from .fetch import fetch_media
    from .run import persist
    from .cluster import build_events
    from .classify import classify_pending
    from .auto_topics import refresh_auto_topics
    media = fetch_media(days=days, conn=conn)
    persist(media, [], conn)
    events_n = build_events(days=days)
    try:
        classify_pending(conn)
    except Exception as e:  # noqa: BLE001
        log(f"update-topic classify failed: {e}")
    try:
        refresh_auto_topics(conn)
    except Exception as e:  # noqa: BLE001
        log(f"update-topic auto topics failed: {e}")
    return {"ok": True, "fetched": len(media), "events": events_n, "topic_id": topic_id}
