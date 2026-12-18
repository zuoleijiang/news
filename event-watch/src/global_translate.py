"""全球头条标题的中文翻译缓存（服务端，不使用 AI）。

翻译链路：Google Translate 公共接口（主）→ MyMemory（备用），
所有网络调用共享全局限速，并在每次成功后立即落盘缓存。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

import requests

CACHE_PATH = Path(__file__).resolve().parents[1] / "data" / "global_title_cache.json"
_CACHE = {}
_FAILS = 0
_DISABLED = False
_LAST_CALL = 0.0

# 每次渲染最多新增多少条翻译（可被环境变量覆盖）。缓存命中不占额度。
MAX_NEW_DEFAULT = int(os.environ.get("EW_TRANSLATE_MAX_NEW", "24"))
MIN_INTERVAL = float(os.environ.get("EW_TRANSLATE_INTERVAL", "1.2"))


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
    return (not z) or bool(re.search(r"INVALID SOURCE|QUOTA|MYMEMORY WARNING|NO QUERY SPECIFIED|LANGUAGE PAIR|'AUTO'|Too Many Requests", str(z), re.I))


def _skip_title(title: str) -> bool:
    if not title or len(title) < 4:
        return True
    # 纯中文/日文汉字标题无需翻译；含假名或谚文的标题仍翻译。
    has_han = bool(re.search(r"[\u4e00-\u9fff]", title))
    has_kana = bool(re.search(r"[\u3040-\u30ff]", title))
    has_hangul = bool(re.search(r"[\uac00-\ud7af]", title))
    return has_han and not has_kana and not has_hangul


def _guess_lang(text: str) -> str:
    if re.search(r"[\u3040-\u30ff]", text):
        return "ja"
    if re.search(r"[\uac00-\ud7af]", text):
        return "ko"
    if re.search(r"[\u0600-\u06ff]", text):
        return "ar"
    if re.search(r"[\u0590-\u05ff]", text):
        return "he"
    if re.search(r"[\u0400-\u04ff]", text):
        return "ru"
    if re.search(r"[\u0e00-\u0e7f]", text):
        return "th"
    if re.search(r"[\u0900-\u097f]", text):
        return "hi"
    if re.search(r"[\u4e00-\u9fff]", text):
        return "zh-CN"
    return "en"


def _pace():
    global _LAST_CALL
    wait = MIN_INTERVAL - (time.monotonic() - _LAST_CALL)
    if wait > 0:
        time.sleep(wait)
    _LAST_CALL = time.monotonic()


def _google(title: str) -> str:
    _pace()
    r = requests.get(
        "https://translate.googleapis.com/translate_a/single",
        params={"client": "gtx", "sl": "auto", "tl": "zh-CN", "dt": "t", "q": title[:450]},
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=12,
    )
    r.raise_for_status()
    data = r.json()
    segs = data[0] if isinstance(data, list) and data else []
    z = "".join(s[0] for s in segs if isinstance(s, list) and s and isinstance(s[0], str)).strip()
    if _bad(z):
        raise RuntimeError("google translation error")
    return z


def _mymemory(title: str) -> str:
    _pace()
    src = _guess_lang(title)
    r = requests.get(
        "https://api.mymemory.translated.net/get",
        params={"q": title[:450], "langpair": f"{src}|zh-CN"},
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=12,
    )
    j = r.json()
    z = j.get("responseData", {}).get("translatedText") if isinstance(j, dict) else ""
    if _bad(z) or (isinstance(j, dict) and j.get("quotaFinished")):
        raise RuntimeError("mymemory translation error/quota")
    return z


def _translate(title: str):
    global _FAILS, _DISABLED
    if _skip_title(title):
        return ""
    key = hashlib.sha1(title.encode("utf-8")).hexdigest()
    if key in _CACHE:
        return _CACHE[key]
    if _DISABLED:
        return ""
    for fn in (_google, _mymemory):
        try:
            z = fn(title)
            _CACHE[key] = z
            _save()
            _FAILS = 0
            return z
        except Exception:  # noqa: BLE001
            continue
    _FAILS += 1
    if _FAILS >= 5:
        _DISABLED = True
    return ""


def attach_global_titles(official, regions, extra_items=None, max_new: int | None = None) -> None:
    """给官方/区域/领域头条补齐中文翻译。

    只在服务端缓存缺失时请求；本次最多新增 max_new 条，且请求之间强制
    间隔 MIN_INTERVAL 秒，避免一次渲染瞬时提交大量翻译请求。
    """
    global _CACHE
    _load()
    max_new = MAX_NEW_DEFAULT if max_new is None else int(max_new)
    new_count = 0
    changed = False

    def put(it, field):
        nonlocal changed, new_count
        title = it.get("title") or ""
        zh = it.get(field) or it.get("zh_t") or it.get("zh_title") or ""
        if not zh and title and not _skip_title(title):
            key = hashlib.sha1(title.encode("utf-8")).hexdigest()
            if key in _CACHE:
                zh = _CACHE[key]
            elif not _DISABLED and new_count < max_new:
                zh = _translate(title)
                if zh:
                    new_count += 1
                    changed = True
        if zh:
            it[field] = zh
            it["zh_title"] = zh
            it["zh_t"] = zh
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
