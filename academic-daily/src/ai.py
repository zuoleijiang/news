"""AI 要点生成：批量请求 + 持久化缓存，默认最多 7 次请求（50 条按 8 条/批）。
环境变量：
  AD_LLM_BASE / AD_LLM_KEY / AD_LLM_MODEL
  AD_AI_BATCH_SIZE=8
  AD_AI_MAX_NEW_PER_RUN=50
  AD_AI_MAX_CALLS_PER_RUN=7
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time

import requests

from .common import ROOT, load_env_file, log

load_env_file()

BASE = os.environ.get("AD_LLM_BASE", "https://api.deepseek.com/v1").rstrip("/")
KEY = os.environ.get("AD_LLM_KEY") or os.environ.get("DEEPSEEK_API_KEY") or ""
MODEL = os.environ.get("AD_LLM_MODEL", "deepseek-chat")
PROMPT_VERSION = "academic-daily-v2-batch"
CACHE_PATH = ROOT / "data" / "ai_cache.json"
STATS_PATH = ROOT / "data" / "ai_stats.json"
BATCH_SIZE = max(1, int(os.environ.get("AD_AI_BATCH_SIZE", "25")))
MAX_NEW = max(0, int(os.environ.get("AD_AI_MAX_NEW_PER_RUN", "50")))
MAX_CALLS = max(0, int(os.environ.get("AD_AI_MAX_CALLS_PER_RUN", "2")))

SYS = ("你是结构生物学与冷冻电镜领域的资深研究者，为个人学术日报写要点。"
       "只依据给定摘要，不得补充摘要之外的信息，不得夸大结论。")

TPL = """标题：{title}
来源：{journal}
摘要：{abstract}

只输出 JSON：
{{"takeaway": "一句话：这篇做了什么、结论是什么", "points": ["关键点1", "关键点2", "关键点3"]}}

约束：中文；takeaway ≤60 字；每个 point ≤40 字；不要翻译标题；摘要没写的内容不要编。"""


def available() -> bool:
    return bool(KEY)


def _norm(v) -> str:
    return re.sub(r"\s+", " ", (v or "").strip())


def _cache_key(rec: dict) -> str:
    raw = json.dumps({
        "model": MODEL,
        "prompt_version": PROMPT_VERSION,
        "doi": _norm(rec.get("doi")).lower(),
        "title": _norm(rec.get("title")).lower(),
        "abstract": _norm(rec.get("abstract"))[:3000].lower(),
    }, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _stable_key(rec: dict) -> str:
    ident = _norm(rec.get("doi")).lower() or _norm(rec.get("title")).lower()
    raw = json.dumps({"model": MODEL, "prompt_version": PROMPT_VERSION, "ident": ident},
                     ensure_ascii=False, sort_keys=True)
    return "stable:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _load_cache() -> dict:
    try:
        d = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _save_cache(cache: dict) -> None:
    try:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, CACHE_PATH)
    except Exception as e:  # noqa: BLE001
        log(f"ai cache save failed: {e}")


def _prune_cache(cache: dict, max_entries: int = 5000, max_age_days: int = 180) -> dict:
    """保留近期缓存，避免缓存文件无限增长。"""
    cutoff = time.time() - max_age_days * 86400
    kept = {}
    for k, v in cache.items():
        ts = str((v or {}).get("ts") or "")
        # 没有时间戳的旧缓存保留，交给 max_entries 限制
        if ts:
            try:
                if time.mktime(time.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S")) < cutoff:
                    continue
            except Exception:  # noqa: BLE001
                pass
        kept[k] = v
    if len(kept) > max_entries:
        ordered = sorted(kept.items(), key=lambda kv: str((kv[1] or {}).get("ts") or ""), reverse=True)
        kept = dict(ordered[:max_entries])
    return kept


def _save_stats(stats: dict) -> None:
    try:
        STATS_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATS_PATH.write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        log(f"ai stats save failed: {e}")


def _chat(system: str, user: str, max_tokens: int = 2000, timeout: int = 90) -> str:
    r = requests.post(f"{BASE}/chat/completions",
                      headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"},
                      json={"model": MODEL,
                            "messages": [{"role": "system", "content": system},
                                         {"role": "user", "content": user}],
                            "temperature": 0.2, "max_tokens": max_tokens},
                      timeout=timeout)
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
    return r.json()["choices"][0]["message"]["content"]


def _extract_json(txt: str):
    if not txt:
        return None
    m = re.search(r"\[.*\]", txt, re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except Exception:  # noqa: BLE001
            pass
    for pat in (r"\{.*\}",):
        m = re.search(pat, txt, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:  # noqa: BLE001
                pass
    return None


def _batch_prompt(chunk: list[dict]) -> str:
    lines = []
    for i, rec in enumerate(chunk, 1):
        lines.append(f"[{i}] 标题：{rec.get('title', '')}\n来源：{rec.get('journal', '')}\n"
                     f"摘要：{(rec.get('abstract') or '')[:1800]}")
    return ("以下是多篇论文，请分别生成中文要点。只依据摘要，不得编造。\n"
            "只输出 JSON 数组：[{\"i\":1,\"takeaway\":\"一句话\",\"points\":[\"关键点1\",\"关键点2\",\"关键点3\"]}, ...]。\n"
            "中文；takeaway ≤60字；points 最多3条、每条≤40字；不要翻译标题；摘要没有的内容不要编。\n\n"
            + "\n\n".join(lines))


def digest_one(rec: dict, timeout: int = 60) -> dict | None:
    if not KEY:
        return None
    prompt = TPL.format(title=rec.get("title", ""), journal=rec.get("journal", ""),
                        abstract=(rec.get("abstract") or "")[:3000])
    txt = _chat(SYS, prompt, max_tokens=400, timeout=timeout)
    data = _extract_json(txt)
    if not isinstance(data, dict):
        raise RuntimeError("no json in response")
    points = [str(p).strip()[:80] for p in (data.get("points") or []) if str(p).strip()][:3]
    return {"takeaway": str(data.get("takeaway", "")).strip()[:160], "points": points}


def _apply(rec: dict, got: dict) -> None:
    if got and got.get("takeaway"):
        rec["takeaway"] = str(got.get("takeaway")).strip()[:160]
        rec["points"] = [str(p).strip()[:80] for p in (got.get("points") or []) if str(p).strip()][:3]


def enrich(items: list, limit: int = 12, sleep: float = 0.3, max_consecutive_failures: int = 2) -> int:
    """缓存优先 + 批量请求；返回已有/新生成 takeaway 的条目数。"""
    if not KEY or MAX_NEW == 0 or MAX_CALLS == 0:
        return 0
    cap = min(len(items), max(0, limit), MAX_NEW)
    cache = _load_cache()
    cache = _prune_cache(cache)
    ok = 0
    hits = 0
    pending = []
    for rec in items[:cap]:
        abstract = _norm(rec.get("abstract"))
        if len(abstract) < 40:
            rec["ai_error"] = "abstract too short"
            continue
        key = _cache_key(rec)
        skey = _stable_key(rec)
        got = cache.get(key) or cache.get(skey) or {}
        if got.get("takeaway"):
            _apply(rec, got)
            ok += 1
            hits += 1
            if not cache.get(skey):
                cache[skey] = got
        else:
            pending.append((rec, key, skey))
    calls = 0
    failures = 0
    log(f"ai enrich: selected={len(items)} cap={cap} cache_hits={hits} pending={len(pending)} batch={BATCH_SIZE} max_calls={MAX_CALLS}")
    for start in range(0, len(pending), BATCH_SIZE):
        if calls >= MAX_CALLS:
            for rec, _, _ in pending[start:]:
                rec["ai_error"] = "AI call budget reached"
            break
        chunk = pending[start:start + BATCH_SIZE]
        try:
            txt = _chat(SYS, _batch_prompt([r for r, _, _ in chunk]),
                        max_tokens=max(1800, 220 * len(chunk)), timeout=120)
            arr = _extract_json(txt)
            if isinstance(arr, dict):
                arr = arr.get("items") or arr.get("results") or []
            if not isinstance(arr, list):
                raise RuntimeError("no json array in batch response")
            got_any = False
            now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            for x in arr:
                if not isinstance(x, dict):
                    continue
                try:
                    i = int(x.get("i"))
                except Exception:  # noqa: BLE001
                    continue
                if not 1 <= i <= len(chunk):
                    continue
                rec, key, skey = chunk[i - 1]
                got = {"takeaway": str(x.get("takeaway", "")).strip()[:160],
                       "points": [str(p).strip()[:80] for p in (x.get("points") or []) if str(p).strip()][:3]}
                if not got["takeaway"]:
                    continue
                _apply(rec, got)
                entry = {"takeaway": got["takeaway"], "points": got["points"],
                         "model": MODEL, "prompt_version": PROMPT_VERSION, "ts": now}
                cache[key] = entry
                if skey != key:
                    cache[skey] = entry
                ok += 1
                got_any = True
            calls += 1
            if got_any:
                failures = 0
                _save_cache(cache)
            else:
                failures += 1
        except Exception as e:  # noqa: BLE001
            calls += 1
            failures += 1
            log(f"ai batch failed: {e}")
            for rec, _, _ in chunk:
                rec["ai_error"] = str(e)[:120]
        if failures >= max_consecutive_failures:
            for rec, _, _ in pending[start + BATCH_SIZE:]:
                rec["ai_error"] = "AI circuit open after consecutive failures"
            break
        if sleep:
            time.sleep(sleep)
    _save_cache(cache)
    _save_stats({
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "selected": len(items), "cap": cap, "cache_hits": hits,
        "pending": len(pending), "api_calls": calls, "ok": ok,
        "batch_size": BATCH_SIZE, "max_calls": MAX_CALLS,
        "cache_entries": len(cache),
    })
    log(f"ai enrich done: ok={ok} cache_hits={hits} api_calls={calls} pending={len(pending)} cache_entries={len(cache)}")
    return ok
