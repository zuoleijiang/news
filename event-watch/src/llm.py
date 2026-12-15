"""LLM 封装：跨语种关键词扩展、候选判定。复用 projects/llm.env。"""
from __future__ import annotations

import json
import os
import re

import requests

from .common import load_env_file, log

load_env_file()

BASE = os.environ.get("AD_LLM_BASE", "https://api.deepseek.com/v1").rstrip("/")
KEY = os.environ.get("AD_LLM_KEY") or os.environ.get("DEEPSEEK_API_KEY") or ""
MODEL = os.environ.get("AD_LLM_MODEL", "deepseek-chat")

LANGS = ["en", "zh", "ru", "ar", "es", "fr", "tr", "ja", "ko", "de", "pt", "hi", "fa"]

USAGE = {"prompt_tokens": 0, "completion_tokens": 0, "calls": 0}


def available() -> bool:
    return bool(KEY)


def chat(system: str, user: str, *, max_tokens: int = 1500, temperature: float = 0.2,
         timeout: int = 120) -> str:
    if not KEY:
        raise RuntimeError("no AD_LLM_KEY")
    r = requests.post(
        f"{BASE}/chat/completions",
        headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"},
        json={"model": MODEL, "temperature": temperature, "max_tokens": max_tokens,
              "messages": [{"role": "system", "content": system},
                           {"role": "user", "content": user}]},
        timeout=timeout)
    if r.status_code >= 400:
        raise RuntimeError(f"LLM HTTP {r.status_code}: {r.text[:200]}")
    d = r.json()
    u = d.get("usage") or {}
    USAGE["prompt_tokens"] += int(u.get("prompt_tokens") or 0)
    USAGE["completion_tokens"] += int(u.get("completion_tokens") or 0)
    USAGE["calls"] += 1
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
    txt = chat("你是新闻检索专家，擅长跨语言关键词扩展。只输出 JSON。", user, max_tokens=1500)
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
- 以事件的核心主体和核心动作来定，不要只看出现的国家名；
- 产品发布、技术突破、科研成果、产业动态 → tech；但纯医学/健康新闻按主类归 society 或 tech 时看是否是科研/产业；
- 航展、装备展、航空航天或防务产品发布/技术展示 → tech（可用“航空航天”“航空”“防务科技”标签）；若核心是战争、军演、军事威慑或外交谈判 → politics；
- 战争、外交、选举、政府政策、国际关系 → politics；
- 灾害、犯罪、民生、文化、体育、事故 → society。

输出 JSON 数组，每条 {{"i": 序号, "domain": "politics|tech|society", "tags": ["标签1","标签2"]}}。只输出 JSON。"""
    txt = chat("你是新闻编辑，负责给事件分类并打细分标签。只输出 JSON。", user,
               max_tokens=2500, temperature=0.1)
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

判断以下候选报道是否在报道同一事件（同一件事，而不是同一话题/同一国家）：
{chr(10).join(lines)}

输出 JSON 数组，每个元素形如 {{"i": 1, "same": true, "conf": 0.9, "why": "一句话理由"}}。
conf 取 0-1；不确定就 same=false 且 conf 写低。只输出 JSON。"""
    txt = chat("你是新闻编辑，判断报道是否属于同一事件。只输出 JSON。", user, max_tokens=1200)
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
