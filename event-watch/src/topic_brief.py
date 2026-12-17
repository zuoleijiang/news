"""专题简要分析：基于当前展示标题生成，缓存到 topic_briefs。"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from . import llm
from .common import log


def attach_briefs(conn, topics, max_new: int = 0) -> int:
    try:
        cache = {r["topic_id"]: {"brief": r["brief"], "model": r["model"]} for r in conn.execute(
            "SELECT topic_id, brief, model FROM topic_briefs").fetchall()}
    except Exception:  # noqa: BLE001
        cache = {}
    current_model = getattr(llm, "MODEL", "llm") + "|v2"
    if max_new > 0 and llm.feature_enabled("topic_brief"):
        need = [t for t in topics if t.get("id") not in cache
                or cache.get(t.get("id"), {}).get("model") != current_model][:max_new]
        if need:
            lines = []
            for i, tp in enumerate(need, 1):
                titles = [x.get("title") or "" for x in (tp.get("top") or [])[:3]]
                lines.append(f"[{i}] 专题：{tp.get('name')}\n标题：\n" + "\n".join(" - " + t for t in titles))
            prompt = ("下面是新闻专题及其当前标题样本。请为每个专题写一段不超过三句话的中文简要分析："
                      "只围绕专题名称的核心主题，优先概括多个标题共同出现的主体和动作；"
                      "不要把只在个别标题中顺带出现的人名、地区或相邻事件当成分析重点；"
                      "若标题之间主题不一致，只概括共同主题，不要扩展；"
                      "只基于给出的标题，不得编造事实或预测；"
                      "输出 JSON 数组：[{\"i\":1,\"brief\":\"...\"}]，只输出 JSON。\n\n" + "\n\n".join(lines))
            try:
                arr = llm._parse_json(llm.chat(
                    "你是新闻编辑，负责专题简要分析。只输出 JSON。",
                    prompt, max_tokens=1800, temperature=0.2, feature="topic_brief"))
                if isinstance(arr, list):
                    for x in arr:
                        if not isinstance(x, dict):
                            continue
                        try:
                            i = int(x.get("i"))
                        except Exception:  # noqa: BLE001
                            continue
                        if not 1 <= i <= len(need):
                            continue
                        brief = re.sub(r"\s+", " ", str(x.get("brief") or "")).strip()[:360]
                        if not brief:
                            continue
                        tp = need[i - 1]
                        conn.execute(
                            "INSERT OR REPLACE INTO topic_briefs(topic_id, brief, model, ts) VALUES (?,?,?,?)",
                            (tp["id"], brief, current_model,
                             datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")))
                        cache[tp["id"]] = {"brief": brief, "model": current_model}
                conn.commit()
            except Exception as e:  # noqa: BLE001
                log(f"topic brief failed: {e}")
    n = 0
    for tp in topics:
        c = cache.get(tp.get("id")) or {}
        b = c.get("brief") if isinstance(c, dict) else ""
        if b:
            tp["brief"] = b
            n += 1
    return n
