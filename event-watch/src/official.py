"""中文官方来源轨与来源健康摘要（按板块选头条，避免单一来源刷屏）。"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher

from .common import load_yaml
from .headline_policy import official_item_allowed

OFFICIAL_SECTIONS = [
    ("时政", ["习近平", "李强", "政治局", "国务院", "外交部", "人大", "政协", "党中央",
              "中央委员会", "主席", "总理", "会见", "会谈", "出席", "讲话", "考察", "会议", "政策", "领导人"]),
    ("国际", ["国际", "外交", "联合国", "美国", "俄罗斯", "乌克兰", "特朗普", "普京", "韩国",
              "日本", "欧洲", "中东", "东盟", "非洲", "拉美", "全球", "外长", "峰会", "二十国集团",
              "法国", "德国", "英国", "加拿大", "印度", "巴西", "澳大利亚", "意大利", "西班牙"]),
    ("经济", ["经济", "金融", "贸易", "投资", "消费", "贷款", "财政", "货币", "央行", "市场",
              "企业", "制造", "就业", "gdp", "海关", "进出口", "物价", "产业"]),
    ("科技", ["科技", "人工智能", "ai", "航天", "卫星", "芯片", "半导体", "互联网", "数字",
              "科研", "创新", "生物", "医药", "新材料", "算力", "机器人"]),
    ("社会", ["社会", "民生", "教育", "医疗", "养老", "住房", "交通", "天气", "气象", "预警",
              "暴雪", "寒潮", "灾害", "安全", "警方", "法院", "治理", "乡村", "城市", "环保",
              "生态", "事故"]),
    ("文化体育", ["文化", "非遗", "申遗", "体育", "电影", "旅游", "文旅", "文学", "艺术", "文物",
                  "博物馆", "演出", "赛事", "奥运", "足球", "篮球", "遗产", "微短剧"]),
    ("军事", ["军事", "国防", "海军", "空军", "导弹", "演训", "军演", "边防", "部队", "军队",
              "武器", "军机", "军舰"]),
]
SECTION_QUOTA = {label: (4 if label == "时政" else (2 if label == "军事" else 1))
                 for label, _ in OFFICIAL_SECTIONS}


def _norm_title(title: str) -> str:
    return re.sub(r"\W+", "", (title or "").lower())[:120]


def _similar_title(title: str, used: list[str]) -> bool:
    nt = _norm_title(title)
    if not nt:
        return True
    for u in used:
        if SequenceMatcher(None, nt, u).ratio() >= 0.8:
            return True
    return False


def _outlet_key(name: str) -> str:
    n = (name or "").strip()
    for base in ("中国新闻网", "新华网", "人民网", "CGTN", "Global Times", "中国日报"):
        if n.startswith(base):
            return base
    return n


def _section_score(text: str, words: list[str]) -> int:
    low = text.lower()
    score = 0
    for kw in words:
        k = kw.lower()
        if k == "ai":
            if re.search(r"\bai\b", low):
                score += 1
        elif k in low:
            score += 1
    return score


def _section_of(title: str, summary: str) -> str:
    # 标题优先；标题没有任何关键词时才看摘要，避免摘要里的泛词把栏目带偏
    for text in (title or "", summary or ""):
        scored = [(label, _section_score(text, kws)) for label, kws in OFFICIAL_SECTIONS]
        best = max(scored, key=lambda x: x[1])
        if best[1] > 0:
            return best[0]
    return ""


def _split_google_title(title: str, fallback: str) -> tuple[str, str]:
    """Google News 标题通常以 ' - 媒体名' 结尾，拆出实际媒体名以丰富来源显示。"""
    m = re.search(r"\s[-–—]\s*([^-–—]{2,24})\s*$", title or "")
    if m:
        outlet = m.group(1).strip()
        if outlet:
            return (title[:m.start()].rstrip(), outlet)
    return title, fallback


def build_official(conn, days: int = 2, limit: int = 10) -> list[dict]:
    try:
        ids = set((load_yaml("official_sources.yml") or {}).get("sources") or [])
    except Exception:  # noqa: BLE001
        ids = set()
    if not ids:
        return []
    try:
        src_cfg = {s["id"]: s for s in ((load_yaml("sources.yml") or {}).get("sources") or [])}
    except Exception:  # noqa: BLE001
        src_cfg = {}
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = conn.execute(
        "SELECT * FROM articles WHERE published >= ? ORDER BY published DESC", (since,)).fetchall()
    heat_map = {}
    try:
        for hr in conn.execute(
                """SELECT ea.article_id, MAX(e.heat) AS h, MAX(e.n_sources) AS ns
                   FROM event_articles ea JOIN events e ON e.id = ea.event_id
                   GROUP BY ea.article_id""").fetchall():
            heat_map[hr["article_id"]] = (float(hr["h"] or 0), int(hr["ns"] or 0))
    except Exception:  # noqa: BLE001
        heat_map = {}
    candidates, seen, seen_urls = [], set(), set()
    for r in rows:
        sid = r["source_id"]
        if sid not in ids:
            continue
        s = src_cfg.get(sid, {})
        title = r["title"] or ""
        source_name = s.get("name") or sid
        if sid.startswith("google_news_cn"):
            title, source_name = _split_google_title(title, source_name)
        key = re.sub(r"\W+", "", title.lower())[:90]
        url_key = (r["url"] or "").strip().lower()
        if not key or key in seen or (url_key and url_key in seen_urls):
            continue
        sec = _section_of(title, r["summary"] or "")
        heat, n_sources = heat_map.get(r["id"], (0.0, 0))
        if not sec or not official_item_allowed(sid, sec, title, r["summary"] or "",
                                                 heat=heat, n_sources=n_sources):
            continue
        seen.add(key)
        if url_key:
            seen_urls.add(url_key)
        candidates.append({
            "id": r["id"], "source_id": sid, "source_name": source_name,
            "title": title, "url": r["url"] or "", "published": r["published"] or "",
            "summary": r["summary"] or "",
            "lang": r["lang"] or "", "aggregate": sid.startswith("google_news_cn"),
            "section": sec,
        })

    chosen, used_keys, used_urls, chosen_titles = [], set(), set(), []
    used_outlets_all = set()
    for sec, _ in OFFICIAL_SECTIONS:
        quota = SECTION_QUOTA.get(sec, 1)
        pool = [c for c in candidates if c.get("section") == sec]
        sec_outlets = set()
        while len([x for x in chosen if x.get("section") == sec]) < quota:
            avail = [c for c in pool
                     if re.sub(r"\W+", "", c["title"].lower())[:90] not in used_keys
                     and (not c["url"] or c["url"].strip().lower() not in used_urls)
                     and not _similar_title(c["title"], chosen_titles)]
            if not avail:
                break
            # 尽量使用尚未出现的媒体；同优先级保留最新时间（上面已按时间排序）
            avail.sort(key=lambda c: (_outlet_key(c["source_name"]) in sec_outlets,
                                      _outlet_key(c["source_name"]) in used_outlets_all))
            c = avail[0]
            key = re.sub(r"\W+", "", c["title"].lower())[:90]
            outlet = _outlet_key(c["source_name"])
            used_keys.add(key)
            chosen_titles.append(_norm_title(c["title"]))
            if c["url"]:
                used_urls.add(c["url"].strip().lower())
            used_outlets_all.add(outlet)
            sec_outlets.add(outlet)
            chosen.append(c)
            if len(chosen) >= limit:
                break
        if len(chosen) >= limit:
            break
    return chosen[:limit]


def build_source_health(conn, limit: int = 20) -> dict:
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM source_health ORDER BY CASE status WHEN 'ok' THEN 0 ELSE 1 END, source_id").fetchall()]
    except Exception:  # noqa: BLE001
        rows = []
    try:
        src_cfg = {s["id"]: s.get("name") or s["id"] for s in ((load_yaml("sources.yml") or {}).get("sources") or [])}
    except Exception:  # noqa: BLE001
        src_cfg = {}
    for r in rows:
        r["source_name"] = src_cfg.get(r.get("source_id"), r.get("source_id"))
    total = len(rows)
    ok = sum(1 for r in rows if r.get("status") == "ok")
    errors = [r for r in rows if r.get("status") not in ("ok", "empty")][:limit]
    empty = [r for r in rows if r.get("status") == "empty"][:limit]
    return {"total": total, "ok": ok, "errors": errors, "empty": empty}
