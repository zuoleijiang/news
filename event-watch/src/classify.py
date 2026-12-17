"""规则优先的事件领域分类 + 可选 LLM 标签增强（内容键缓存）。"""
from __future__ import annotations

import json
import os

from . import llm
from .common import log


def _content_key(row: dict) -> str:
    members = sorted(x for x in (row.get("member_ids") or "").split(",") if x)
    return llm.make_key(
        "classify", row.get("title") or "", members, row.get("rule_domain") or "",
        llm.MODEL, llm.PROMPT_VERSION["classify"])


def classify_pending(conn, batch_size: int = 40, limit: int | None = None) -> dict:
    rows = [dict(r) for r in conn.execute(
        """SELECT e.id, e.title, e.domain,
                  (SELECT group_concat(ea.article_id, ',') FROM event_articles ea
                   WHERE ea.event_id = e.id) AS member_ids
           FROM events e ORDER BY e.heat DESC""").fetchall()]
    cached = {r["key"]: dict(r) for r in conn.execute("SELECT * FROM domain_cache").fetchall()}

    apply_cached = []
    todo, content_hits = [], []
    rule_kept = 0
    for r in rows:
        c = cached.get(r["id"])
        if c:
            apply_cached.append((r["id"], c["domain"], c["tags"]))
            continue
        r = dict(r)
        r["rule_domain"] = r.get("domain") or "society"
        ckey = _content_key(r)
        r["_cache_key"] = ckey
        payload = llm.cache_get("classify", ckey)
        if isinstance(payload, dict) and payload.get("domain"):
            content_hits.append((r["id"], ckey, payload))
        else:
            todo.append(r)

    # 先把只读缓存决定写回，再进入可能产生 LLM 调用的阶段，避免长时间持有写事务。
    for eid, domain, tags in apply_cached:
        conn.execute("UPDATE events SET domain=?, tags=? WHERE id=?", (domain, tags, eid))
    for eid, ckey, payload in content_hits:
        domain = str(payload.get("domain") or "society")
        tags = json.dumps(payload.get("tags") or [], ensure_ascii=False)
        conn.execute("INSERT OR REPLACE INTO domain_cache(key,domain,tags,ts) VALUES(?,?,?,datetime('now'))",
                     (eid, domain, tags))
        conn.execute("UPDATE events SET domain=?, tags=? WHERE id=?", (domain, tags, eid))
    conn.commit()

    stats = {
        "total": len(rows), "cached": len(apply_cached) + len(content_hits),
        "classified": 0, "rule_kept": 0, "todo": len(todo),
    }
    if not todo:
        return stats
    if not llm.feature_enabled("classify"):
        stats["rule_kept"] = len(todo)
        return stats

    try:
        max_batches = max(0, int(os.environ.get("EW_LLM_CLASSIFY_MAX_BATCHES", "4")))
    except (TypeError, ValueError):
        max_batches = 4
    todo_total = len(todo)
    if limit:
        todo = todo[:limit]

    batches = 0
    for i in range(0, len(todo), batch_size):
        if batches >= max_batches or llm.budget_left() <= 0:
            break
        chunk = todo[i:i + batch_size]
        try:
            res = llm.classify_events(chunk)
        except (llm.LLMDisabled, llm.BudgetExceeded) as e:
            log(f"classify stopped: {e}")
            break
        except Exception as e:  # noqa: BLE001
            log(f"classify batch failed: {e}")
            batches += 1
            continue
        batches += 1
        by_id = {r["id"]: r for r in chunk}
        results = []
        for eid, v in res.items():
            if eid not in by_id:
                continue
            results.append((by_id[eid], v))
        # 先写通用缓存（独立连接），再写主连接，最后提交，避免跨连接写锁。
        for row, v in results:
            llm.cache_set("classify", row["_cache_key"],
                          {"domain": v["domain"], "tags": v.get("tags") or []},
                          model=llm.MODEL, prompt_version=llm.PROMPT_VERSION["classify"], ttl_days=30)
        for row, v in results:
            eid = row["id"]
            tags = json.dumps(v.get("tags") or [], ensure_ascii=False)
            conn.execute("INSERT OR REPLACE INTO domain_cache(key,domain,tags,ts) VALUES(?,?,?,datetime('now'))",
                         (eid, v["domain"], tags))
            conn.execute("UPDATE events SET domain=?, tags=? WHERE id=?", (v["domain"], tags, eid))
            stats["classified"] += 1
        conn.commit()

    stats["rule_kept"] = max(0, todo_total - stats["classified"])
    return stats
