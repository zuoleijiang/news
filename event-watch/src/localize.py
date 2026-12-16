"""小语种标题的中文译文/三句内摘要，按文章 ID 缓存，限制每日新增。"""
from __future__ import annotations

from datetime import datetime, timezone

from . import llm
from .common import log


def _small_lang(lang: str) -> bool:
    return bool(lang) and lang not in ("zh", "en")


def _three_sentences(text: str, limit: int = 240) -> str:
    import re
    s = re.sub(r"\s+", " ", (text or "").strip())
    if not s:
        return ""
    parts = re.split(r"(?<=[。！？!?])\s*", s)
    return "".join(parts[:3])[:limit]


def _collect(topics, regions):
    items = {}
    order = []

    def take(it):
        aid = it.get("id")
        if not aid:
            return
        if aid not in items:
            items[aid] = {"id": aid, "title": it.get("title") or "",
                          "summary": it.get("summary") or "",
                          "lang": it.get("lang") or ""}
            order.append(aid)

    for rg in regions or []:
        for it in rg.get("items") or []:
            take(it)
    for tp in topics or []:
        for it in tp.get("top") or []:
            take(it)
    return items, order


def attach(conn, topics, regions, max_new: int = 20) -> int:
    """给 topics/regions 的展示条目附加 zh_title/zh_summary（缓存优先）。"""
    items, order = _collect(topics, regions)
    try:
        cache = {r["article_id"]: dict(r) for r in conn.execute(
            "SELECT article_id, zh_title, zh_summary FROM translations").fetchall()}
    except Exception:  # noqa: BLE001
        cache = {}

    if max_new > 0 and llm.available():
        need = [items[i] for i in order if i not in cache and _small_lang(items[i]["lang"])][:max_new]
        if need:
            lines = []
            for i, it in enumerate(need, 1):
                lines.append(f"[{i}] ({it['lang']}) {it['title']}\n摘要：{(it['summary'] or '')[:300]}")
            prompt = ("下面是小语种新闻标题（附简短摘要）。请为每条输出：\n"
                      "1) zh_title：中文标题译文，保留专名，不添加原文没有的信息；\n"
                      "2) zh_summary：不超过三句话的中文摘要，只基于标题/摘要，禁止编造。\n"
                      "输出 JSON 数组：[{\"i\": 序号, \"zh_title\": \"...\", \"zh_summary\": \"...\"}]，只输出 JSON。\n\n"
                      + "\n".join(lines))
            try:
                arr = llm._parse_json(llm.chat(
                    "你是新闻编译编辑，负责小语种标题的中文翻译与三句内摘要。只输出 JSON。",
                    prompt, max_tokens=2200, temperature=0.1))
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
                        it = need[i - 1]
                        zh_t = str(x.get("zh_title") or "").strip()[:160]
                        zh_s = _three_sentences(str(x.get("zh_summary") or ""))
                        if not zh_t:
                            continue
                        conn.execute(
                            "INSERT OR REPLACE INTO translations(article_id, zh_title, zh_summary, model, ts) VALUES (?,?,?,?,?)",
                            (it["id"], zh_t, zh_s, getattr(llm, "MODEL", "llm"),
                             datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")))
                        cache[it["id"]] = {"article_id": it["id"], "zh_title": zh_t, "zh_summary": zh_s}
                conn.commit()
            except Exception as e:  # noqa: BLE001
                log(f"localize failed: {e}")

    n = 0
    for rg in regions or []:
        for it in rg.get("items") or []:
            c = cache.get(it.get("id"))
            if c:
                it["zh_title"] = c.get("zh_title") or ""
                it["zh_summary"] = c.get("zh_summary") or ""
                n += 1
    for tp in topics or []:
        for it in tp.get("top") or []:
            c = cache.get(it.get("id"))
            if c:
                it["zh_title"] = c.get("zh_title") or ""
                it["zh_summary"] = c.get("zh_summary") or ""
                n += 1
    return n
