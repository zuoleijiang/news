"""专题简要分析：基于当前展示标题生成，缓存到 topic_briefs。"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from . import llm
from .common import log


def attach_briefs(conn, topics, max_new: int = 6) -> int:
    try:
        cache = {r["topic_id"]: r["brief"] for r in conn.execute(
            "SELECT topic_id, brief FROM topic_briefs").fetchall()}
    except Exception:  # noqa: BLE001
        cache = {}
    if max_new > 0 and llm.available():
        need = [t for t in topics if t.get("id") not in cache][:max_new]
        if need:
            lines = []
            for i, tp in enumerate(need, 1):
                titles = [x.get("title") or "" for x in (tp.get("top") or [])[:3]]
                lines.append(f"[{i}] 专题：{tp.get('name')}\n标题：\n" + "\n".join(" - " + t for t in titles))
            prompt = ("下面是新闻专题及其当前标题样本。请为每个专题写一段不超过三句话的中文简要分析："
                      "概括主要关注点与可能的发展方向，只基于给出的标题，不得编造事实；"
                      "输出 JSON 数组：[{\"i\":1,\"brief\":\"...\"}]，只输出 JSON。\n\n" + "\n\n".join(lines))
            try:
                arr = llm._parse_json(llm.chat(
                    "你是新闻编辑，负责专题简要分析。只输出 JSON。",
                    prompt, max_tokens=1800, temperature=0.2))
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
                            (tp["id"], brief, getattr(llm, "MODEL", "llm"),
                             datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")))
                        cache[tp["id"]] = brief
                conn.commit()
            except Exception as e:  # noqa: BLE001
                log(f"topic brief failed: {e}")
    n = 0
    for tp in topics:
        b = cache.get(tp.get("id"))
        if b:
            tp["brief"] = b
            n += 1
    return n
