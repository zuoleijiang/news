"""用户点击触发的按需 AI 分析：事件页与专题页。"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from . import llm


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def analyze_event(conn, event_id: str) -> dict:
    event_id = (event_id or "").strip()
    ev = conn.execute("SELECT id,title,countries,domain,community_heat FROM events WHERE id=?", (event_id,)).fetchone()
    if ev is None:
        return {"ok": False, "error": "未找到该事件。"}
    try:
        arts = conn.execute(
            """SELECT a.title,a.summary,a.source_id,a.published FROM event_articles ea
               JOIN articles a ON a.id=ea.article_id WHERE ea.event_id=?
               ORDER BY a.published DESC LIMIT 24""", (event_id,)).fetchall()
    except Exception:  # noqa: BLE001
        arts = []
    lines = []
    for i, a in enumerate(arts, 1):
        lines.append(f"E{i}: {a['title'] or ''} | {a['summary'] or ''} | 来源 {a['source_id'] or '?'} | {a['published'] or ''}")
    if not lines:
        lines = [f"E1: {ev['title']}"]
    prompt = (
        f"事件标题：{ev['title']}\n\n报道证据（只能据此分析，不得编造）：\n" + "\n".join(lines) +
        "\n\n请用中文写一段不超过 280 字的简要分析，包含：1）事件核心事实；2）各方说法或差异（如有）；"
        "3）尚待验证的信息。只基于以上证据，不要补充证据外内容，不要预测。直接输出分析正文。"
    )
    try:
        text = llm.chat("你是严谨的新闻事件分析编辑，只输出中文分析正文。", prompt,
                        max_tokens=800, temperature=0.2, feature="other")
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)}
    text = re.sub(r"\s+", " ", (text or "").strip())[:1600]
    if not text:
        return {"ok": False, "error": "AI 返回为空。"}
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS event_analyses(
            event_id TEXT PRIMARY KEY, analysis TEXT, ts TEXT)""")
        conn.execute("INSERT OR REPLACE INTO event_analyses(event_id,analysis,ts) VALUES (?,?,?)",
                     (event_id, text, _now()))
        conn.commit()
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"保存失败：{e}"}
    return {"ok": True, "text": text}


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
    titles = []
    for it in (tp.get("top") or [])[:5]:
        if it.get("title"):
            titles.append(str(it["title"]))
    for ev in (tp.get("event_ids") or [])[:8]:
        row = conn.execute("SELECT title FROM events WHERE id=?", (ev,)).fetchone()
        if row and row["title"] and row["title"] not in titles:
            titles.append(row["title"])
    if not titles:
        titles = [str(tp.get("name") or "")]
    prompt = (
        f"专题名称：{tp.get('name')}\n\n当前相关报道/事件标题样本：\n" + "\n".join("- " + t for t in titles[:8]) +
        "\n\n请用中文写一段不超过 260 字的专题简要分析：概括这些标题共同反映的主题与最新动向，"
        "如标题之间主题不一致，只概括共同主题；不要编造事实、不要预测，不要加入样本中不存在的人名或事件。直接输出分析正文。"
    )
    try:
        text = llm.chat("你是严谨的新闻专题分析编辑，只输出中文分析正文。", prompt,
                        max_tokens=800, temperature=0.2, feature="other")
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)}
    text = re.sub(r"\s+", " ", (text or "").strip())[:1200]
    if not text:
        return {"ok": False, "error": "AI 返回为空。"}
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS topic_briefs(
            topic_id TEXT PRIMARY KEY, brief TEXT, model TEXT, ts TEXT)""")
        model = getattr(llm, "MODEL", "llm") + "|v2"
        conn.execute("INSERT OR REPLACE INTO topic_briefs(topic_id,brief,model,ts) VALUES (?,?,?,?)",
                     (topic_id, text, model, _now()))
        conn.commit()
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"保存失败：{e}"}
    return {"ok": True, "text": text}
