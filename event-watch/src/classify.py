"""LLM 领域分类 + 细分标签：批量调用 + 缓存（按事件 id）。"""
from __future__ import annotations

import json

from . import llm
from .common import log


def classify_pending(conn, batch_size: int = 40, limit: int | None = None) -> dict:
    rows = [dict(r) for r in conn.execute("SELECT id,title FROM events ORDER BY heat DESC").fetchall()]
    cached = {r["key"]: dict(r) for r in conn.execute("SELECT * FROM domain_cache").fetchall()}
    applied, todo = 0, []
    for r in rows:
        c = cached.get(r["id"])
        if c:
            conn.execute("UPDATE events SET domain=?, tags=? WHERE id=?",
                         (c["domain"], c["tags"], r["id"]))
            applied += 1
        else:
            todo.append(r)
    stats = {"total": len(rows), "cached": applied, "classified": 0, "todo": len(todo)}
    if not todo or not llm.available():
        conn.commit()
        return stats
    if limit:
        todo = todo[:limit]
    for i in range(0, len(todo), batch_size):
        chunk = todo[i:i + batch_size]
        try:
            res = llm.classify_events(chunk)
        except Exception as e:  # noqa: BLE001
            log(f"classify batch failed: {e}")
            continue
        for eid, v in res.items():
            tags = json.dumps(v["tags"], ensure_ascii=False)
            conn.execute("INSERT OR REPLACE INTO domain_cache(key,domain,tags,ts) VALUES(?,?,?,datetime('now'))",
                         (eid, v["domain"], tags))
            conn.execute("UPDATE events SET domain=?, tags=? WHERE id=?",
                         (v["domain"], tags, eid))
            stats["classified"] += 1
        conn.commit()
    return stats
