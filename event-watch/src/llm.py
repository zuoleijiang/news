"""LLM 封装：开关、预算、缓存、调用日志与三类基础调用。

所有 A 项目的付费 LLM 请求都必须经过这里。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone

import requests

from .common import load_env_file, log

load_env_file()


def _load_llm_config() -> dict:
    try:
        from .common import load_yaml
        d = load_yaml("llm.yml") or {}
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001 - 旧环境可以完全没有配置文件
        return {}


LLM_CONFIG = _load_llm_config()

BASE = os.environ.get("AD_LLM_BASE", "https://api.deepseek.com/v1").rstrip("/")
KEY = os.environ.get("AD_LLM_KEY") or os.environ.get("DEEPSEEK_API_KEY") or ""
MODEL = os.environ.get("AD_LLM_MODEL", "deepseek-chat")

LANGS = ["en", "zh", "ru", "ar", "es", "fr", "tr", "ja", "ko", "de", "pt", "hi", "fa"]

USAGE = {"prompt_tokens": 0, "completion_tokens": 0, "calls": 0, "cache_hits": 0}

PROMPT_VERSION = {
    "classify": "classify_v1",
    "auto_topic": "auto_topic_v1",
    "follow_keywords": "follow_keywords_v1",
    "follow_judge": "follow_judge_v1",
    "analyze": "analyze_v1",
    "title_translate": "title_translate_v1",
    "topic_brief": "topic_brief_v2",
}


class LLMError(RuntimeError):
    pass


class LLMDisabled(LLMError):
    pass


class BudgetExceeded(LLMError):
    pass


def _truthy(value) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _mode(env_name: str, cfg_key: str, default: str) -> str:
    value = os.environ.get(env_name)
    if value is None or not str(value).strip():
        value = LLM_CONFIG.get(cfg_key)
    if value is None or not str(value).strip():
        value = default
    return str(value).strip().lower()


def master_enabled() -> bool:
    """总开关：环境变量优先，其次 config/llm.yml；都没有则关闭。"""
    value = os.environ.get("EW_LLM_MASTER")
    if value is None or not str(value).strip():
        value = LLM_CONFIG.get("master", "0")
    return _truthy(value)


def follow_mode() -> str:
    return _mode("EW_LLM_FOLLOW_MODE", "follow_mode", "hybrid")


def feature_enabled(feature: str) -> bool:
    """按功能开关判断是否允许实际发起 LLM 请求。"""
    if not master_enabled() or not KEY:
        return False
    if feature == "classify":
        return _mode("EW_LLM_CLASSIFY_MODE", "classify_mode", "rules") == "llm"
    if feature == "auto_topic":
        return _mode("EW_LLM_AUTO_TOPIC_MODE", "auto_topic_mode", "rule") == "llm"
    if feature in {"follow_keywords", "follow_judge"}:
        return follow_mode() in {"hybrid", "full"}
    if feature == "analyze":
        return _mode("EW_LLM_ANALYZE_MODE", "analyze_mode", "on_change") in {"on_change", "always"}
    if feature == "topic_brief":
        return _mode("EW_LLM_TOPIC_BRIEF_MODE", "topic_brief_mode", "off") in {"on_change", "llm"}
    if feature == "title_translate":
        return _mode("EW_LLM_TITLE_MODE", "title_mode", "cache_only") == "llm"
    if feature == "other":
        return True
    return False


def available() -> bool:
    """兼容旧调用：仅表示存在 key 且总开关打开。"""
    return bool(KEY) and master_enabled()


def call_limit() -> int:
    value = os.environ.get("EW_LLM_MAX_CALLS_PER_RUN")
    if value is None or not str(value).strip():
        value = LLM_CONFIG.get("max_calls_per_run", 12)
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 12


def budget_left() -> int:
    return max(0, call_limit() - int(USAGE.get("calls") or 0))


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _expires_iso(days: int | None) -> str | None:
    if not days or days <= 0:
        return None
    return (datetime.now(timezone.utc) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _connect():
    # 延迟导入：测试可替换 common.DB_PATH，且避免 import 期数据库初始化。
    from . import common

    return common.db()


def _record(feature: str, status: str, prompt_tokens: int = 0, completion_tokens: int = 0,
            duration_ms: int = 0, cache_hit: int = 0, detail: str = "") -> None:
    try:
        conn = _connect()
        conn.execute(
            "INSERT INTO llm_call_log(feature,model,status,prompt_tokens,completion_tokens,"
            "duration_ms,cache_hit,detail,ts) VALUES(?,?,?,?,?,?,?,?,datetime('now'))",
            (feature, MODEL, status, int(prompt_tokens or 0), int(completion_tokens or 0),
             int(duration_ms or 0), int(cache_hit or 0), str(detail or "")[:240]))
        conn.commit()
        conn.close()
    except Exception:  # noqa: BLE001 - 审计日志不能影响主流程
        pass


def log_cache_hit(feature: str, cache_key: str) -> None:
    USAGE["cache_hits"] = int(USAGE.get("cache_hits") or 0) + 1
    _record(feature, "cache_hit", cache_hit=1, detail=cache_key)


def make_key(*parts) -> str:
    raw = json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def cache_get(feature: str, key: str):
    try:
        conn = _connect()
        row = conn.execute(
            "SELECT payload, expires FROM llm_cache WHERE feature=? AND cache_key=?",
            (feature, key)).fetchone()
        if not row:
            conn.close()
            return None
        expires = row["expires"]
        if expires and expires < _now_iso():
            conn.execute("DELETE FROM llm_cache WHERE feature=? AND cache_key=?", (feature, key))
            conn.commit()
            conn.close()
            return None
        conn.close()
        payload = json.loads(row["payload"])
        log_cache_hit(feature, key)
        return payload
    except Exception:  # noqa: BLE001
        return None


def cache_set(feature: str, key: str, payload, *, model: str | None = None,
              prompt_version: str = "v1", ttl_days: int | None = 30) -> bool:
    try:
        conn = _connect()
        conn.execute(
            "INSERT OR REPLACE INTO llm_cache(feature,cache_key,payload,model,prompt_version,created,expires) "
            "VALUES(?,?,?,?,?,datetime('now'),?)",
            (feature, key, json.dumps(payload, ensure_ascii=False), model or MODEL,
             prompt_version, _expires_iso(ttl_days)))
        conn.commit()
        conn.close()
        return True
    except Exception as e:  # noqa: BLE001
        log(f"llm cache set failed: {e}")
        return False


def chat(system: str, user: str, *, max_tokens: int = 1500, temperature: float = 0.2,
         timeout: int = 120, feature: str = "other") -> str:
    if feature == "other":
        if not master_enabled() or not KEY:
            raise LLMDisabled("A LLM 已关闭")
    elif not feature_enabled(feature):
        raise LLMDisabled(f"feature disabled: {feature}")
    if not KEY:
        raise RuntimeError("no AD_LLM_KEY")
    if USAGE.get("calls", 0) >= call_limit():
        raise BudgetExceeded(f"LLM budget reached ({call_limit()} calls/run)")

    started = time.time()
    try:
        r = requests.post(
            f"{BASE}/chat/completions",
            headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"},
            json={"model": MODEL, "temperature": temperature, "max_tokens": max_tokens,
                  "messages": [{"role": "system", "content": system},
                               {"role": "user", "content": user}]},
            timeout=timeout)
    except Exception as e:
        _record(feature, "error", duration_ms=int((time.time() - started) * 1000), detail=str(e))
        raise
    if r.status_code >= 400:
        _record(feature, f"http_{r.status_code}", duration_ms=int((time.time() - started) * 1000),
                detail=r.text[:200])
        raise RuntimeError(f"LLM HTTP {r.status_code}: {r.text[:200]}")
    try:
        d = r.json()
    except Exception as e:
        _record(feature, "bad_json", duration_ms=int((time.time() - started) * 1000), detail=str(e))
        raise
    u = d.get("usage") or {}
    pt = int(u.get("prompt_tokens") or 0)
    ct = int(u.get("completion_tokens") or 0)
    USAGE["prompt_tokens"] += pt
    USAGE["completion_tokens"] += ct
    USAGE["calls"] += 1
    _record(feature, "ok", pt, ct, int((time.time() - started) * 1000))
    return d["choices"][0]["message"]["content"]


def _parse_json(text: str):
    m = re.search(r"\{.*\}|\[.*\]", text, re.S)
    if not m:
        raise ValueError("no json in response")
    return json.loads(m.group(0))


def expand_keywords(title: str, seed_titles: list[str]) -> dict:
    """把事件标题扩展为多语言检索关键词。"""
    langs = ", ".join(LANGS)
    user = f"""事件标题：{title}
同组报道标题（参考）：
{chr(10).join('- ' + t for t in seed_titles[:5])}

请为跨语言检索生成关键词，输出 JSON 对象，键为语言代码（{langs}），值为该语言的关键词数组（4-8 个）。
要求：
- 包含实体名（人名、地名、组织名）在目标语言中的常见写法，以及 1-3 个核心动作/主题词；
- 关键词要短（1-4 个词），便于在新闻标题和摘要中匹配；
- 不要输出解释，只输出 JSON。"""
    txt = chat("你是新闻检索专家，擅长跨语言关键词扩展。只输出 JSON。", user,
               max_tokens=1500, feature="follow_keywords")
    d = _parse_json(txt)
    if not isinstance(d, dict):
        raise ValueError("keywords not dict")
    out = {}
    for k, v in d.items():
        if isinstance(v, list):
            words = [str(w).strip() for w in v if str(w).strip()]
            if words:
                out[str(k)] = words[:10]
    return out


DOMAIN_TAXONOMY = {
    "politics": ["外交", "军事与冲突", "选举与政党", "政策与政府", "经济与贸易", "司法与治理", "领导人活动"],
    "tech": ["人工智能", "半导体与芯片", "软件与互联网", "消费电子", "生物医药", "航天",
             "航空航天", "航空", "防务科技", "网络安全", "机器人与自动驾驶", "能源技术", "通信", "材料与化学", "基础科学"],
    "society": ["灾害与事故", "治安与司法", "民生与健康", "文化娱乐", "体育", "教育",
                "环境与气候", "社会运动"],
}


def classify_events(items: list[dict]) -> dict:
    """items: [{id,title}]。返回 {id: {domain, tags}}。"""
    if not items:
        return {}
    lines = "\n".join(f"[{i}] {it.get('title', '')[:160]}" for i, it in enumerate(items, 1))
    tax = "\n".join(f"- {d}：{'、'.join(v)}" for d, v in DOMAIN_TAXONOMY.items())
    user = f"""把下面每条新闻事件归入三个主类之一，并给 1-3 个细分标签。

主类与可选标签（标签必须从对应主类的列表里选）：
{tax}

事件：
{lines}

判定规则：
- 以事件的核心主体和核心动作来定，不要只看出现的区域名；
- 产品发布、技术突破、科研成果、产业动态 → tech；但纯医学/健康新闻按主类归 society 或 tech 时看是否是科研/产业；
- 航展、装备展、航空航天或防务产品发布/技术展示 → tech（可用“航空航天”“航空”“防务科技”标签）；若核心是战争、军演、军事威慑或外交谈判 → politics；
- 战争、外交、选举、政府政策、国际关系 → politics；
- 灾害、犯罪、民生、文化、体育、事故 → society。

输出 JSON 数组，每条 {{"i": 序号, "domain": "politics|tech|society", "tags": ["标签1","标签2"]}}。只输出 JSON。"""
    txt = chat("你是新闻编辑，负责给事件分类并打细分标签。只输出 JSON。", user,
               max_tokens=2500, temperature=0.1, feature="classify")
    arr = _parse_json(txt)
    if not isinstance(arr, list):
        raise ValueError("classify not list")
    out = {}
    for x in arr:
        if not isinstance(x, dict):
            continue
        try:
            i = int(x.get("i"))
        except Exception:  # noqa: BLE001
            continue
        if not (1 <= i <= len(items)):
            continue
        d = str(x.get("domain") or "").strip()
        if d not in DOMAIN_TAXONOMY:
            continue
        tags = []
        for t in (x.get("tags") or []):
            t = str(t).strip()
            if t and t not in tags:
                tags.append(t)
        valid = [t for t in tags if t in DOMAIN_TAXONOMY[d]]
        tags = (valid or tags)[:3]
        out[items[i - 1]["id"]] = {"domain": d, "tags": tags}
    return out


def judge_candidates(event_title: str, seed_titles: list[str], cands: list[dict]) -> list[dict]:
    """判定候选报道是否属于同一事件。返回 [{i, same, conf, why}]。"""
    lines = []
    for i, c in enumerate(cands, 1):
        lines.append(f"[{i}] {c['title']}\n    摘要: {(c.get('summary') or '')[:220]}")
    user = f"""关注事件：{event_title}
同组已有报道：
{chr(10).join('- ' + t for t in seed_titles[:6])}

判断以下候选报道是否在报道同一事件（同一件事，而不是同一话题/同一区域）：
{chr(10).join(lines)}

输出 JSON 数组，每个元素形如 {{"i": 1, "same": true, "conf": 0.9, "why": "一句话理由"}}。
conf 取 0-1；不确定就 same=false 且 conf 写低。只输出 JSON。"""
    txt = chat("你是新闻编辑，判断报道是否属于同一事件。只输出 JSON。", user,
               max_tokens=1200, feature="follow_judge")
    arr = _parse_json(txt)
    if not isinstance(arr, list):
        raise ValueError("judge not list")
    out = []
    for x in arr:
        if not isinstance(x, dict):
            continue
        try:
            out.append({"i": int(x.get("i")), "same": bool(x.get("same")),
                        "conf": float(x.get("conf") or 0), "why": str(x.get("why") or "")[:200]})
        except Exception:  # noqa: BLE001
            continue
    return out
