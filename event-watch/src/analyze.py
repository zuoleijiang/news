"""关注事件的 AI 分析（六段式，事实与社区严格分开，带引用校验）。

用法：python -m src.analyze <follow_id>
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone

from . import llm
from .cluster import _overlap
from .common import db, jaccard, load_yaml, log, tokens
from .render import write_follow

SEC = ["confirmed_facts", "differences", "unverified", "timeline", "public_opinion", "gaps"]

PROMPT = """事件：{title}

证据条目（媒体/机构报道，编号 E1...）：
{evidence}

社区讨论条目（仅用于“舆论概览”，不得作为事实证据）：
{community}

请输出一个 JSON 对象，字段如下：
{{
 "confirmed_facts": [{{"text": "...", "evidence": ["E1","E2"]}}],
 "differences": [{{"text": "谁说了什么/各方表述差异", "evidence": ["E1"]}}],
 "unverified": [{{"text": "单一来源或未经证实的说法", "evidence": ["E1"]}}],
 "timeline": [{{"date": "YYYY-MM-DD", "text": "...", "evidence": ["E1"]}}],
 "public_opinion": {{"summary": "只能根据社区条目概括", "evidence": ["C1"]}},
 "gaps": ["还缺什么信息 / 需要验证什么"]
}}

规则：
- 只围绕事件标题所指的核心主体和核心动作分析；只使用与之直接相关的证据；
- 不要把报道中顺带提及的第三方、背景人物或相邻事件写进 confirmed_facts/differences/timeline；
  除非该证据直接说明其与核心事件发生了行动或影响关系；无法确认关系时放入 gaps 或 unverified；
- confirmed_facts 只写被至少两个独立来源或明确官方机构（标 T1）支持的事实；evidence 只能用 E 编号，且至少 1 个有效编号；
- differences 写各方表述不同之处并标明谁说了什么，evidence 用 E 编号；
- unverified 写单一来源、未经证实或相互冲突的说法，evidence 用 E 编号；
- timeline 按日期排序，日期从证据的日期取，evidence 用 E 编号；
- public_opinion 只能依据社区条目（C 编号）；没有社区条目时写“无社区样本”，evidence 为空数组；
- gaps 写信息缺口与待验证点；
- 所有编号必须来自上面给的列表，不得编造；每条 fact/difference/unverified/timeline 必须带 evidence；
- 全部用中文；只输出 JSON。"""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def collect_evidence(conn, fid: int, sources: dict):
    rows = [dict(r) for r in conn.execute(
        """SELECT a.* FROM followed_articles fa JOIN articles a ON a.id = fa.article_id
           WHERE fa.follow_id = ? ORDER BY a.published""", (fid,)).fetchall()]
    ev, tier = [], {}
    for i, a in enumerate(rows, 1):
        eid = f"E{i}"
        src = sources.get(a["source_id"], {})
        mt = src.get("mtype") or a.get("mtype") or ""
        t = "T1" if ("官方机构" in mt or "机构" in mt) else "T2"
        tier[eid] = t
        ev.append({
            "id": eid, "article_id": a["id"], "title": a["title"],
            "source": src.get("name") or a["source_id"], "date": (a["published"] or "")[:10],
            "lang": a.get("lang", ""), "tier": t,
            "summary": (a.get("summary") or "")[:420],
            "url": a.get("url", ""),
        })

    # 社区条目：按标题相似度匹配本事件报道
    comm = [dict(r) for r in conn.execute("SELECT * FROM community").fetchall()]
    art_toks = [tokens(a["title"]) for a in rows]
    matched = []
    if art_toks and comm:
        for c in comm:
            ct = tokens(c["title"])
            if not ct:
                continue
            best = max((0.5 * jaccard(ct, t) + 0.5 * _overlap(ct, t) for t in art_toks), default=0)
            shared = max((len(ct & t) for t in art_toks), default=0)
            if best >= 0.5 or (best >= 0.35 and shared >= 3):
                matched.append(c)
    matched.sort(key=lambda c: (c.get("points") or 0) + 2 * (c.get("comments") or 0), reverse=True)
    community = []
    for i, c in enumerate(matched[:8], 1):
        community.append({"id": f"C{i}", "title": c["title"], "url": c.get("url") or "",
                          "points": c.get("points") or 0, "comments": c.get("comments") or 0})
    return ev, tier, community, rows


def _clean_ids(ids, allowed):
    out = []
    for x in ids or []:
        if isinstance(x, str) and x in allowed and x not in out:
            out.append(x)
    return out


def _analysis_signature(fid: int, f: dict, ev: list[dict], community: list[dict]) -> str:
    return llm.make_key(
        "analyze", fid, f.get("title") or "",
        [(e.get("article_id"), e.get("title") or "", e.get("summary") or "") for e in ev],
        [(c.get("id"), c.get("title") or "") for c in community],
        llm.MODEL, llm.PROMPT_VERSION["analyze"])


def analyze_follow(conn, fid: int, sources: dict | None = None) -> dict:
    f = conn.execute("SELECT * FROM followed_events WHERE id = ?", (fid,)).fetchone()
    if not f:
        print(f"关注事件不存在: {fid}")
        return {}
    f = dict(f)
    if sources is None:
        sources = {s["id"]: s for s in (load_yaml("sources.yml") or {}).get("sources", [])}
    ev, tier, community, rows = collect_evidence(conn, fid, sources)
    if not ev:
        print("没有可分析的报道。")
        return {}

    sig = _analysis_signature(fid, f, ev, community)
    existing = None
    if f.get("analysis"):
        try:
            parsed = json.loads(f["analysis"])
            if isinstance(parsed, dict):
                existing = parsed
        except Exception:  # noqa: BLE001
            existing = None
    if f.get("analysis_sig") == sig and existing:
        print("分析输入未变化，复用缓存。")
        return existing
    if not llm.feature_enabled("analyze"):
        print("A 分析 LLM 已关闭，保留旧分析。")
        return existing or {}

    ev_text = "\n".join(
        f"[{e['id']}]（{e['tier']}，{e['source']}，{e['date']}）{e['title']}\n    {e['summary']}"
        for e in ev)
    comm_text = "\n".join(
        f"[{c['id']}] {c['title']}（{c['points']} 分，{c['comments']} 条评论）" for c in community
    ) or "（无）"
    prompt = PROMPT.format(title=f["title"], evidence=ev_text, community=comm_text)

    txt = ""
    try:
        txt = llm.chat("你是严格的新闻事实分析编辑。只根据给定证据作答，只输出 JSON。", prompt,
                       max_tokens=2500, temperature=0.1, feature="analyze")
    except Exception as e:  # noqa: BLE001
        from .common import log
        log(f"analyze LLM failed fid={fid}: {e}")
        print(f"LLM 分析暂不可用，保留旧分析：{e}")
        return existing or {}
    try:
        raw = llm._parse_json(txt)
    except Exception as e:  # noqa: BLE001
        print("LLM 输出不是合法 JSON:", str(e)[:120])
        return existing or {}
    if not isinstance(raw, dict):
        print("LLM 输出不是 JSON 对象")
        return existing or {}

    eids = {e["id"] for e in ev}
    cids = {c["id"] for c in community}
    dropped = 0
    validated = {"confirmed_facts": [], "differences": [], "unverified": [],
                 "timeline": [], "public_opinion": {"summary": "", "evidence": []}, "gaps": []}

    for item in raw.get("confirmed_facts") or []:
        if not isinstance(item, dict):
            continue
        evd = _clean_ids(item.get("evidence"), eids)
        text = str(item.get("text") or "").strip()
        if not text or not evd:
            dropped += 1
            continue
        if len(evd) >= 2 or any(tier.get(x) == "T1" for x in evd):
            validated["confirmed_facts"].append({"text": text, "evidence": evd})
        else:
            validated["unverified"].append({"text": text + "（仅单一来源，未达确证门槛）", "evidence": evd})

    for section in ("differences", "unverified", "timeline"):
        for item in raw.get(section) or []:
            if not isinstance(item, dict):
                continue
            evd = _clean_ids(item.get("evidence"), eids)
            text = str(item.get("text") or "").strip()
            if not text or not evd:
                dropped += 1
                continue
            rec = {"text": text, "evidence": evd}
            if section == "timeline":
                rec["date"] = str(item.get("date") or "")[:10]
            validated[section].append(rec)

    validated["timeline"].sort(key=lambda x: x.get("date") or "", reverse=True)

    po = raw.get("public_opinion") or {}
    if isinstance(po, dict):
        validated["public_opinion"] = {
            "summary": str(po.get("summary") or "")[:600],
            "evidence": _clean_ids(po.get("evidence"), cids),
        }

    gaps = raw.get("gaps") or []
    if isinstance(gaps, list):
        validated["gaps"] = [str(g).strip()[:300] for g in gaps if str(g).strip()][:8]

    payload = {
        "generated": _now(),
        "evidence_count": len(ev),
        "community_count": len(community),
        "dropped_assertions": dropped,
        "analysis": validated,
        "community": community,
    }
    conn.execute("UPDATE followed_events SET analysis = ?, last_analysis = ?, analysis_sig = ? WHERE id = ?",
                 (json.dumps(payload, ensure_ascii=False), payload["generated"], sig, fid))
    conn.commit()

    # 重渲染关注页
    articles = [dict(r) for r in conn.execute(
        """SELECT a.* FROM followed_articles fa JOIN articles a ON a.id = fa.article_id
           WHERE fa.follow_id = ? ORDER BY a.published""", (fid,)).fetchall()]
    write_follow(dict(conn.execute("SELECT * FROM followed_events WHERE id=?", (fid,)).fetchone()),
                 articles, sources)
    print(f"分析完成：证据 {len(ev)} 条，社区 {len(community)} 条，校验丢弃 {dropped} 条断言")
    print("LLM 用量：", dict(llm.USAGE))
    return payload


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m src.analyze", description="关注事件 AI 分析")
    ap.add_argument("id", type=int)
    args = ap.parse_args(argv)
    conn = db()
    analyze_follow(conn, args.id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
