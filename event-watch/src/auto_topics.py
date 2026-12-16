"""自动发现候选专题：高频实体对/实体（排除已有关键词专题已覆盖的实体）。"""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from itertools import combinations

from .common import load_yaml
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


def refresh_auto_topics(conn, days: int = 2, limit: int = 4) -> list[dict]:
    cfg = load_yaml("topics.yml") or {}
    covered = set()
    for tp in cfg.get("topics") or []:
        for term in tp.get("terms") or []:
            covered |= entity_anchors(str(term))
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = conn.execute(
        "SELECT title, summary FROM articles WHERE published >= ?", (since,)).fetchall()
    counts, pair_counts = Counter(), Counter()
    for r in rows:
        ans = entity_anchors((r["title"] or "") + " " + (r["summary"] or ""))
        for a in ans:
            counts[a] += 1
        for pair in combinations(sorted(ans), 2):
            pair_counts[pair] += 1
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
    for score, n, anchors in candidates:
        if len(out) >= limit:
            break
        aid = "auto-" + "-".join(anchors)
        name = "自动发现：" + " × ".join(_label(a) for a in anchors)
        out.append({"id": aid, "name": name, "anchors": anchors, "terms": [], "score": score})
    if len(out) < limit:
        for a, n in counts.most_common():
            if len(out) >= limit or a in covered or n < 5:
                continue
            if any(a in x["anchors"] for x in out):
                continue
            out.append({"id": "auto-" + a, "name": "自动发现：" + _label(a),
                        "anchors": [a], "terms": [], "score": n})
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        conn.execute("DELETE FROM auto_topics")
        for x in out:
            conn.execute(
                "INSERT INTO auto_topics(id,name,anchors,terms,updated) VALUES(?,?,?,?,?)",
                (x["id"], x["name"], json.dumps(x["anchors"], ensure_ascii=False),
                 json.dumps(x.get("terms") or [], ensure_ascii=False), now))
        conn.commit()
    except Exception:  # noqa: BLE001
        pass
    return out
