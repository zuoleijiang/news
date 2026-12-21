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
        auto_event_id = ""
        if tp.get("source") == "自动发现" and str(tp.get("id") or "").startswith("auto-"):
            auto_event_id = str(tp.get("id"))[5:]
            matched = [a for a in rows if auto_event_id in ea_map.get(a.get("id"), set())]
        else:
            for a in rows:
                text = ((a.get("title") or "") + " " + (a.get("summary") or "")).lower()
                if anchors:
                    if all(x in entity_anchors(text) for x in anchors):
                        matched.append(a)
                elif any(_hit(t, text) for t in terms):
                    matched.append(a)
        if not matched:
            if tp.get("source") != "手动创建":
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
        last_ts = max(((a.get("published") or "") for a in matched), default="")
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
            "last_ts": last_ts,
            "articles": sorted(matched, key=lambda x: x.get("published") or "", reverse=True),
        })
    out.sort(key=lambda x: x["heat"], reverse=True)
    # 手动创建和正在关注的专题始终保留，不被热度 Top N 截断
    priority = [x for x in out if x.get("source") == "手动创建" or x.get("followed")]
    pids = {x.get("id") for x in priority}
    rest = [x for x in out if x.get("id") not in pids]
    return priority + rest[:max(0, limit - len(priority))]


def suggest_topic_terms(conn, name: str, seed_terms: list[str] | None = None) -> list[str]:
    """为手动专题生成中英文关键词/别名候选；LLM 不可用时退回名称和基础别名。"""
    seed_terms = [str(t).strip() for t in (seed_terms or []) if str(t).strip()]
    out: list[str] = []

    def add(x):
        x = str(x or "").strip().strip("'\"")
        if x and len(x) <= 80 and x not in out:
            out.append(x)

    for t in seed_terms:
        add(t)
    base = re.sub(r"(事件|专题|话题|议题)$", "", name or "").strip()
    if base:
        add(base)
    # 中文名可补充原样名称；英文名补充常见大小写形式由匹配器统一处理
    if name:
        add(name)
    titles = []
    try:
        since = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows = conn.execute(
            "SELECT title FROM articles WHERE published >= ? ORDER BY published DESC LIMIT 200",
            (since,)).fetchall()
        keys = [x.lower() for x in ([name, base] + seed_terms) if x and len(x) >= 2]
        for r in rows:
            title = r["title"] or ""
            low = title.lower()
            if any(k in low for k in keys):
                titles.append(title)
            if len(titles) >= 12:
                break
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import llm
        if llm.feature_enabled("other"):
            prompt = (
                "根据专题名称和样例报道，生成用于中英文新闻检索的关键词/别名。"
                "只输出 JSON 数组，5 到 10 个字符串；包含中文名、英文名、人名/机构/事件常见写法，不要句子。\n"
                f"专题名称：{name}\n样例报道：\n" + "\n".join(titles or ["（暂无）"])
            )
            txt = llm.chat("你是新闻检索编辑。只输出 JSON 数组。", prompt,
                           max_tokens=350, temperature=0.2, feature="other")
            parsed = llm._parse_json(txt)
            if isinstance(parsed, dict):
                parsed = parsed.get("terms") or parsed.get("keywords") or []
            if isinstance(parsed, list):
                for x in parsed:
                    if isinstance(x, str):
                        add(x)
    except Exception as e:  # noqa: BLE001
        log(f"suggest_topic_terms LLM fallback: {e}")
    return out[:12]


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
