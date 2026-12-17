"""全球头条标题的中文翻译缓存（服务端，不使用 AI）。"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

import requests

CACHE_PATH = Path(__file__).resolve().parents[1] / "data" / "global_title_cache.json"
_CACHE = {}
_FAILS = 0
_DISABLED = False


def _load():
    global _CACHE
    try:
        d = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        _CACHE = d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        _CACHE = {}


def _save():
    try:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(_CACHE, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(CACHE_PATH)
    except Exception:  # noqa: BLE001
        pass


def _bad(z):
    return (not z) or bool(re.search(r"INVALID SOURCE|QUOTA|MYMEMORY WARNING|NO QUERY SPECIFIED|LANGUAGE PAIR|'AUTO'", str(z), re.I))


def _translate(title: str):
    global _FAILS, _DISABLED
    if not title or len(title) < 4 or re.search(r"[\u4e00-\u9fff]", title):
        return ""
    key = hashlib.sha1(title.encode("utf-8")).hexdigest()
    if key in _CACHE:
        return _CACHE[key]
    if _DISABLED:
        return ""
    try:
        r = requests.get("https://api.mymemory.translated.net/get",
                         params={"q": title[:450], "langpair": "autodetect|zh-CN"},
                         timeout=15)
        j = r.json()
        z = j.get("responseData", {}).get("translatedText") if isinstance(j, dict) else ""
        if _bad(z) or (isinstance(j, dict) and j.get("quotaFinished")):
            raise RuntimeError("translation error/quota")
        _CACHE[key] = z
        _FAILS = 0
        return z
    except Exception:  # noqa: BLE001
        _FAILS += 1
        if _FAILS >= 5:
            _DISABLED = True
        time.sleep(0.3)
        return ""


def attach_global_titles(official, regions, extra_items=None, max_new: int = 120) -> None:
    _load()
    changed = False
    before = len(_CACHE)
    def put(it, field):
        nonlocal changed, before
        title = it.get("title") or ""
        zh = it.get(field) or it.get("zh_t") or it.get("zh_title") or ""
        if not zh:
            zh = _translate(title)
        if zh:
            it[field] = zh
            it["zh_title"] = zh
            it["zh_t"] = zh
        if len(_CACHE) > before:
            changed = True
            before = len(_CACHE)
        return
    for it in official or []:
        put(it, "zh_t")
    for rg in regions or []:
        for it in rg.get("items") or []:
            put(it, "zh_title")
    for it in extra_items or []:
        put(it, "zh_t")
    if changed:
        _save()
