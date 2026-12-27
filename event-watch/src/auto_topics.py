"""自动发现候选专题：高频实体对/实体（排除已有关键词专题已覆盖的实体）。"""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from itertools import combinations

from .common import load_yaml, log
from .entities import entity_anchors

ANCHOR_ZH = {
    "g20": "G20", "g7": "G7", "nato": "北约", "un": "联合国",
    "trump": "特朗普", "putin": "普京", "xi": "习近平",
    "zelensky": "泽连斯基", "netanyahu": "内塔尼亚胡", "macron": "马克龙",
    "starmer": "斯塔默", "meloni": "梅洛尼",
    "israel": "以色列", "iran": "伊朗", "gaza": "加沙", "hamas": "哈马斯",
    "hezbollah": "真主党", "lebanon": "黎巴嫩", "syria": "叙利亚",
    "yemen": "也门", "houthi": "胡塞", "saudi": "沙特",
    "ukraine": "乌克兰", "russia": "俄罗斯", "hormuz": "霍尔木兹", "red_sea": "红海",
}


def _label(anchor: str) -> str:
    return ANCHOR_ZH.get(anchor, anchor)


def _refresh_from_events(conn, days: int = 2, limit: int = 6) -> list[dict]:
    """以事件簇为单位生成自动专题：要求多源/社区热度、话题标题、去重和人工专题优先。"""
    cfg = load_yaml("topics.yml") or {}
    manual_terms = []
    for tp in cfg.get("topics") or []:
        ts = [str(x).strip().lower() for x in (tp.get("terms") or []) if str(x).strip()]
        if ts:
            manual_terms.append(ts)
    # 记录自动专题首次发现时间，连续活跃满 7 天后自动停用并移入历史专题
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS auto_topic_seen(
            topic_id TEXT PRIMARY KEY, first_seen TEXT NOT NULL, last_seen TEXT)""")
    except Exception:  # noqa: BLE001
        pass
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        rows = [dict(r) for r in conn.execute(
            """SELECT id,title,n_sources,n_articles,heat,community_heat,last_ts,domain
               FROM events WHERE last_ts >= ? AND (n_sources >= 3 OR (n_sources >= 2 AND community_heat >= 50))
               ORDER BY (heat + 0.05 * COALESCE(community_heat,0)) DESC LIMIT 80""", (since,)).fetchall()]
    except Exception:  # noqa: BLE001
        rows = []
    kept = []
    from difflib import SequenceMatcher
    for r in rows:
        title = (r.get("title") or "").strip()
        if not title or not r.get("id"):
            continue
        low = title.lower()
        if any(term in low for terms in manual_terms for term in terms):
            continue
        # 自动专题必须由多源事件驱动；社区很强但只有两个来源的事件才允许进入
        if (r.get("n_sources") or 0) < 3 and (r.get("community_heat") or 0) < 50:
            continue
        # 标题相似自动专题去重
        dup = False
        for prev in kept:
            if SequenceMatcher(None, title.lower(), (prev.get("_title") or "").lower()).ratio() >= 0.62:
                dup = True
                break
        if dup:
            continue
        r["_title"] = title
        kept.append(r)
        if len(kept) >= limit:
            break
    out = []
    for r in kept:
        title = (r.get("_title") or r.get("title") or "").strip()
        ns = int(r.get("n_sources") or 0); na = int(r.get("n_articles") or 0)
        ch = float(r.get("community_heat") or 0)
        reason = f"{ns} 个独立出版方 · {na} 篇报道" + (f" · 社区讨论 {ch:.0f}" if ch > 0 else "")
        display_name = title
        if title and not any("\u4e00" <= c <= "\u9fff" for c in title):
            try:
                from .global_translate import _translate as _title_zh
                translated = _title_zh(title)
                if translated:
                    display_name = translated
            except Exception:  # noqa: BLE001
                pass
        out.append({"id": "auto-" + str(r["id"]), "name": display_name[:120], "anchors": [], "terms": [],
                    "score": float(r.get("heat") or 0) + 0.05 * ch, "reason": reason})
    now_dt = datetime.now(timezone.utc)
    now = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    active = []
    try:
        try:
            conn.execute("ALTER TABLE auto_topics ADD COLUMN reason TEXT")
        except Exception:
            pass
        seen = {}
        try:
            seen = {r["topic_id"]: dict(r) for r in conn.execute(
                "SELECT topic_id, first_seen, last_seen FROM auto_topic_seen").fetchall()}
        except Exception:  # noqa: BLE001
            seen = {}
        for x in out:
            tid = x["id"]
            first_dt = now_dt
            prev = seen.get(tid)
            if prev:
                try:
                    first_dt = datetime.fromisoformat(prev["first_seen"].replace("Z", "+00:00"))
                    # 首次发现时间在主题生命周期内保持不变：满 7 天即自动停用
                except Exception:  # noqa: BLE001
                    first_dt = now_dt
            first_s = first_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            if now_dt - first_dt >= timedelta(days=7):
                try:
                    conn.execute(
                        """INSERT OR IGNORE INTO disabled_topics(topic_id,name,source,disabled_at)
                           VALUES(?,?,?,?)""",
                        (tid, x["name"], "自动发现", now))
                except Exception:  # noqa: BLE001
                    pass
                log(f"auto topic expired after 7 days: {tid} {x['name']}")
                continue
            conn.execute(
                """INSERT INTO auto_topic_seen(topic_id, first_seen, last_seen) VALUES(?,?,?)
                   ON CONFLICT(topic_id) DO UPDATE SET last_seen=excluded.last_seen""",
                (tid, first_s, now))
            active.append(x)
        conn.execute("DELETE FROM auto_topics")
        for x in active:
            conn.execute("INSERT INTO auto_topics(id,name,anchors,terms,reason,updated) VALUES(?,?,?,?,?,?)",
                         (x["id"], x["name"], "[]", "[]", x.get("reason") or "", now))
        conn.commit()
    except Exception as e:  # noqa: BLE001
        try:
            from .common import log as _log
            _log(f"auto topic expiry handling failed: {e}")
        except Exception:
            pass
    return active


def refresh_auto_topics(conn, days: int = 2, limit: int = 6) -> list[dict]:
    return _refresh_from_events(conn, days=days, limit=min(limit, 6))
    cfg = load_yaml("topics.yml") or {}
    covered = set()
    cfg_ids = set()
    for tp in cfg.get("topics") or []:
        cfg_ids.add(str(tp.get("id") or ""))
        for term in tp.get("terms") or []:
            covered |= entity_anchors(str(term))
    # 已有“乌克兰战争与停火”人工专题时，俄/普/北约相关候选不再单独生成自动专题，避免单一地区刷屏
    if "ukraine" in cfg_ids:
        covered |= {"russia", "putin", "nato"}
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = conn.execute(
        "SELECT title, summary FROM articles WHERE published >= ?", (since,)).fetchall()
    row_ans = [(r, (r["title"] or "") + " " + (r["summary"] or ""),
                entity_anchors((r["title"] or "") + " " + (r["summary"] or ""))) for r in rows]
    counts, pair_counts = Counter(), Counter()
    for r, text, ans in row_ans:
        for a in ans:
            counts[a] += 1
        for pair in combinations(sorted(ans), 2):
            pair_counts[pair] += 1
    manual_terms = []
    for tp in cfg.get("topics") or []:
        ts = [str(x).strip().lower() for x in (tp.get("terms") or []) if str(x).strip()]
        if ts:
            manual_terms.append(ts)

    def covered_by_manual(text: str) -> bool:
        low = (text or "").lower()
        return any(term in low for terms in manual_terms for term in terms)

    def mostly_in_manual(anchors: list[str]) -> bool:
        matched = [text for _, text, ans in row_ans if all(a in ans for a in anchors)]
        if not matched:
            return False
        hits = sum(1 for text in matched if covered_by_manual(text))
        return hits >= 2 and hits / len(matched) >= 0.30

    candidates = []
    for pair, n in pair_counts.items():
        if n < 3:
            continue
        if any(a in covered for a in pair):
            continue
        score = n + 0.3 * sum(min(counts[a], 50) for a in pair)
        candidates.append((score, n, list(pair)))
    candidates.sort(key=lambda x: x[0], reverse=True)
    out = []
    used_anchors = set()
    for score, n, anchors in candidates:
        if len(out) >= limit:
            break
        # 同一轮自动发现中不重复使用同一实体，避免一个地区占据全部候选
        if any(a in covered or a in used_anchors for a in anchors):
            continue
        if mostly_in_manual(anchors):
            continue
        aid = "auto-" + "-".join(anchors)
        name = "自动发现：" + " × ".join(_label(a) for a in anchors)
        out.append({"id": aid, "name": name, "anchors": anchors, "terms": [], "score": score, "reason": ""})
        used_anchors.update(anchors)
    if len(out) < limit:
        for a, n in counts.most_common():
            if len(out) >= limit or a in covered or a in used_anchors or n < 5:
                continue
            if mostly_in_manual([a]):
                continue
            out.append({"id": "auto-" + a, "name": "自动发现：" + _label(a),
                        "anchors": [a], "terms": [], "score": n, "reason": ""})
            used_anchors.add(a)

    # 规则名兜底；LLM 命名只在显式开启时执行，并按 anchors + 标题样本缓存。
    if out:
        try:
            from . import llm
            if llm.feature_enabled("auto_topic"):
                inputs = []
                for x in out:
                    samples = []
                    for r in rows:
                        ans = entity_anchors((r["title"] or "") + " " + (r["summary"] or ""))
                        if all(a in ans for a in x["anchors"]):
                            if r["title"] and r["title"] not in samples:
                                samples.append(r["title"])
                            if len(samples) >= 3:
                                break
                    inputs.append((x, samples))
                cache_key = llm.make_key(
                    "auto_topic",
                    [{"anchors": x["anchors"], "samples": samples} for x, samples in inputs],
                    llm.MODEL, llm.PROMPT_VERSION["auto_topic"])
                arr = llm.cache_get("auto_topic", cache_key)
                if arr is None:
                    lines = []
                    for i, (x, samples) in enumerate(inputs, 1):
                        lines.append(f"[{i}] 实体：{'、'.join(_label(a) for a in x['anchors'])}\n"
                                     "标题样本：" + " | ".join(samples))
                    prompt = ("下面是自动发现的新闻候选专题（由高频共同出现的实体生成）。"
                              "请为每个候选给出更自然、简洁的中文专题名（不超过 14 字，不要使用 ×、+、/ 等机械拼接），"
                              "并写一句不超过 40 字的关注理由（只基于标题样本，不要编造）。"
                              "输出 JSON 数组：[{\"i\":1,\"name\":\"...\",\"reason\":\"...\"}]，只输出 JSON。\n\n"
                              + "\n\n".join(lines))
                    arr = llm._parse_json(llm.chat(
                        "你是新闻编辑，负责给新闻专题起自然、简短的中文名。只输出 JSON。",
                        prompt, max_tokens=1500, temperature=0.2, feature="auto_topic"))
                    if isinstance(arr, list):
                        llm.cache_set("auto_topic", cache_key, arr, model=llm.MODEL,
                                      prompt_version=llm.PROMPT_VERSION["auto_topic"], ttl_days=30)
                if isinstance(arr, list):
                    for item in arr:
                        if not isinstance(item, dict):
                            continue
                        try:
                            i = int(item.get("i"))
                        except Exception:  # noqa: BLE001
                            continue
                        if not 1 <= i <= len(out):
                            continue
                        nm = str(item.get("name") or "").strip()[:24]
                        rsn = str(item.get("reason") or "").strip()[:80]
                        if nm:
                            out[i - 1]["name"] = nm
                        if rsn:
                            out[i - 1]["reason"] = rsn
        except Exception as e:  # noqa: BLE001
            from .common import log
            log(f"auto topic naming failed: {e}")

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        try:
            conn.execute("ALTER TABLE auto_topics ADD COLUMN reason TEXT")
        except Exception:  # noqa: BLE001
            pass
        conn.execute("DELETE FROM auto_topics")
        for x in out:
            conn.execute(
                "INSERT INTO auto_topics(id,name,anchors,terms,reason,updated) VALUES(?,?,?,?,?,?)",
                (x["id"], x["name"], json.dumps(x["anchors"], ensure_ascii=False),
                 json.dumps(x.get("terms") or [], ensure_ascii=False), x.get("reason") or "", now))
        conn.commit()
    except Exception:  # noqa: BLE001
        pass
    return out
