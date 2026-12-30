"""用户点击触发的按需 AI 分析：事件页与专题页（摘要 + 逻辑树）。"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from . import llm


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _save_tree(conn, target_type: str, target_id: str, nodes: list[dict]) -> None:
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS analysis_trees(
            target_type TEXT NOT NULL, target_id TEXT NOT NULL, tree TEXT, ts TEXT,
            PRIMARY KEY(target_type, target_id))""")
        conn.execute("INSERT OR REPLACE INTO analysis_trees(target_type,target_id,tree,ts) VALUES (?,?,?,?)",
                     (target_type, target_id, json.dumps(nodes, ensure_ascii=False), _now()))
    except Exception:  # noqa: BLE001
        pass


def _fallback_nodes(evidence: list[dict]) -> list[dict]:
    """LLM 未返回可用 JSON 时，用证据条目生成可溯源的日期节点。"""
    seen, nodes = set(), []
    for e in sorted(evidence, key=lambda x: x.get("date") or ""):
        key = re.sub(r"\W+", "", (e.get("title") or "").lower())[:70]
        if not key or key in seen:
            continue
        seen.add(key)
        nodes.append({"date": e.get("date") or "", "title": e.get("title") or "",
                      "summary": e.get("summary") or "", "evidence": [e]})
    return nodes[-8:]


def _normalize_nodes(raw_nodes, evidence: list[dict]) -> list[dict]:
    by_label = {e["label"]: e for e in evidence if e.get("label")}
    nodes = []
    for n in (raw_nodes or [])[:10]:
        if not isinstance(n, dict):
            continue
        title = re.sub(r"\s+", " ", str(n.get("title") or "")).strip()[:120]
        summary = re.sub(r"\s+", " ", str(n.get("summary") or "")).strip()[:360]
        date = str(n.get("date") or "").strip()[:10]
        refs = n.get("evidence") or []
        if isinstance(refs, str):
            refs = [refs]
        evs = []
        for ref in refs:
            m = re.search(r"[Ee](\d+)", str(ref))
            if m and ("E" + m.group(1)) in by_label:
                evs.append(by_label["E" + m.group(1)])
        if not title and not summary:
            continue
        if not evs:
            # Match by date/title tokens; never present a node without a source link.
            for e in evidence:
                if date and e.get("date") == date:
                    evs.append(e)
                    break
        if evs and not date:
            date = evs[0].get("date") or ""
        nodes.append({"date": date, "title": title or evs[0].get("title", ""),
                      "summary": summary, "evidence": evs})
    nodes.sort(key=lambda x: x.get("date") or "")
    return nodes or _fallback_nodes(evidence)


def _ask_structured(system: str, prompt: str) -> tuple[str, list]:
    """Return (brief_text, raw_nodes) from a JSON response, with plain-text fallback."""
    text = llm.chat(system, prompt, max_tokens=1400, temperature=0.2, feature="other")
    text = (text or "").strip()
    try:
        obj = llm._parse_json(text)
    except Exception:  # noqa: BLE001
        obj = None
    if isinstance(obj, dict):
        brief = re.sub(r"\s+", " ", str(obj.get("brief") or "")).strip()
        nodes = obj.get("nodes") if isinstance(obj.get("nodes"), list) else []
        return brief or text[:1600], nodes
    if isinstance(obj, list):
        return text[:1600], obj
    return text[:1600], []


def analyze_event(conn, event_id: str) -> dict:
    event_id = (event_id or "").strip()
    ev = conn.execute("SELECT id,title,countries,domain,community_heat FROM events WHERE id=?", (event_id,)).fetchone()
    if ev is None:
        return {"ok": False, "error": "未找到该事件。"}
    try:
        arts = conn.execute(
            """SELECT a.title,a.summary,a.source_id,a.published,a.url FROM event_articles ea
               JOIN articles a ON a.id=ea.article_id WHERE ea.event_id=?
               ORDER BY a.published DESC LIMIT 24""", (event_id,)).fetchall()
    except Exception:  # noqa: BLE001
        arts = []
    evidence = []
    for i, a in enumerate(arts, 1):
        evidence.append({"label": f"E{i}", "title": a["title"] or "", "summary": a["summary"] or "",
                         "source": a["source_id"] or "", "date": (a["published"] or "")[:10],
                         "url": a["url"] or ""})
    if not evidence:
        evidence = [{"label": "E1", "title": ev["title"], "summary": "", "source": "",
                     "date": _now()[:10], "url": ""}]
    ev_text = "\n".join(
        f"{e['label']} | {e['date']} | {e['source']} | {e['title']} | {(e['summary'] or '')[:180]} | {e['url']}"
        for e in evidence)
    prompt = (
        f"事件标题：{ev['title']}\n\n证据条目（只能据此分析，不得编造）：\n{ev_text}\n\n"
        "请输出 JSON 对象，字段：\n"
        '{"brief":"不超过220字的中文事件摘要，说明事实、分歧和待验证点",'
        '"nodes":[{"date":"YYYY-MM-DD","title":"重要进展节点标题","summary":"该节点摘要", "evidence":["E1"]}]}\n'
        "nodes 写 3-6 个重要节点，按日期从早到晚排列；只能使用给定 E 编号，必须带 evidence；只输出 JSON。"
    )
    try:
        text, raw_nodes = _ask_structured("你是严谨的新闻事件分析编辑，只输出 JSON。", prompt)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)}
    if not text:
        return {"ok": False, "error": "AI 返回为空。"}
    nodes = _normalize_nodes(raw_nodes, evidence)
    # Store both brief and independently traceable logic tree.
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS event_analyses(
            event_id TEXT PRIMARY KEY, analysis TEXT, ts TEXT)""")
        conn.execute("INSERT OR REPLACE INTO event_analyses(event_id,analysis,ts) VALUES (?,?,?)",
                     (event_id, text[:1600], _now()))
        _save_tree(conn, "event", event_id, nodes)
        conn.commit()
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"保存失败：{e}"}
    return {"ok": True, "text": text, "nodes": nodes}


def analyze_topic(conn, topic_id: str) -> dict:
    topic_id = (topic_id or "").strip()
    try:
        from .topics import build_topics
        topics = build_topics(conn, days=2, limit=80)
    except Exception:  # noqa: BLE001
        topics = []
    tp = next((x for x in topics if str(x.get("id")) == topic_id), None)
    if tp is None:
        return {"ok": False, "error": "未找到该专题或专题当前没有可分析内容。"}
    evidence = []
    for i, it in enumerate((tp.get("top") or [])[:5], 1):
        if it.get("title"):
            evidence.append({"label": f"E{i}", "title": it.get("title") or "",
                             "summary": (it.get("summary") or "")[:180],
                             "source": it.get("source_id") or "", "date": (it.get("published") or "")[:10],
                             "url": it.get("url") or ""})
    for eid in (tp.get("event_ids") or [])[:8]:
        row = conn.execute("SELECT id,title,first_ts,last_ts,heat FROM events WHERE id=?", (eid,)).fetchone()
        if row and row["title"]:
            evidence.append({"label": f"E{len(evidence)+1}", "title": row["title"],
                             "summary": f"专题相关事件，热度 {float(row['heat'] or 0):.2f}",
                             "source": "事件聚合", "date": (row["last_ts"] or row["first_ts"] or "")[:10],
                             "url": f"https://zuoleijiang.github.io/news/a/events/{eid}.html"})
    if not evidence:
        evidence = [{"label": "E1", "title": tp.get("name") or "", "summary": "", "source": "",
                     "date": _now()[:10], "url": ""}]
    ev_text = "\n".join(
        f"{e['label']} | {e['date']} | {e['title']} | {(e['summary'] or '')[:160]} | {e['url']}" for e in evidence)
    prompt = (
        f"专题名称：{tp.get('name')}\n\n专题证据（仅据此分析，不得编造）：\n{ev_text}\n\n"
        "请输出 JSON 对象，字段：\n"
        '{"brief":"不超过220字的中文专题摘要，概括共同主题和最新动向",'
        '"nodes":[{"date":"YYYY-MM-DD","title":"重要进展节点标题","summary":"节点摘要","evidence":["E1"]}]}\n'
        "nodes 写 3-6 个重要节点，按日期从早到晚排列；只能使用给定 E 编号，必须带 evidence；只输出 JSON。"
    )
    try:
        text, raw_nodes = _ask_structured("你是严谨的新闻专题分析编辑，只输出 JSON。", prompt)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)}
    if not text:
        return {"ok": False, "error": "AI 返回为空。"}
    nodes = _normalize_nodes(raw_nodes, evidence)
    text = text[:1200]
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS topic_briefs(
            topic_id TEXT PRIMARY KEY, brief TEXT, model TEXT, ts TEXT)""")
        model = getattr(llm, "MODEL", "llm") + "|v2"
        conn.execute("INSERT OR REPLACE INTO topic_briefs(topic_id,brief,model,ts) VALUES (?,?,?,?)",
                     (topic_id, text, model, _now()))
        _save_tree(conn, "topic", topic_id, nodes)
        conn.commit()
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"保存失败：{e}"}
    return {"ok": True, "text": text, "nodes": nodes}
