"""AI 要点生成：只产出中文要点与一句话结论，不做标题翻译。

环境变量：
  AD_LLM_BASE   默认 https://api.deepseek.com/v1（任何 OpenAI 兼容端点）
  AD_LLM_KEY    必填，缺省时自动跳过（日报仍可正常出，只是条目没有要点）
  AD_LLM_MODEL  默认 deepseek-chat
"""
from __future__ import annotations

import json
import os
import re
import time

import requests

from .common import load_env_file

load_env_file()

BASE = os.environ.get("AD_LLM_BASE", "https://api.deepseek.com/v1").rstrip("/")
KEY = os.environ.get("AD_LLM_KEY") or os.environ.get("DEEPSEEK_API_KEY") or ""
MODEL = os.environ.get("AD_LLM_MODEL", "deepseek-chat")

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


def digest_one(rec: dict, timeout: int = 60) -> dict | None:
    if not KEY:
        return None
    prompt = TPL.format(title=rec.get("title", ""), journal=rec.get("journal", ""),
                        abstract=(rec.get("abstract") or "")[:3000])
    payload = {"model": MODEL,
               "messages": [{"role": "system", "content": SYS},
                            {"role": "user", "content": prompt}],
               "temperature": 0.2, "max_tokens": 400}
    r = requests.post(f"{BASE}/chat/completions",
                      headers={"Authorization": f"Bearer {KEY}",
                               "Content-Type": "application/json"},
                      json=payload, timeout=timeout)
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
    txt = r.json()["choices"][0]["message"]["content"]
    m = re.search(r"\{.*\}", txt, re.S)
    if not m:
        raise RuntimeError("no json in response")
    data = json.loads(m.group(0))
    points = [str(p).strip()[:80] for p in (data.get("points") or []) if str(p).strip()][:3]
    return {"takeaway": str(data.get("takeaway", "")).strip()[:160], "points": points}


def enrich(items: list, limit: int = 12, sleep: float = 0.3, max_consecutive_failures: int = 2) -> int:
    """就地补充 takeaway/points，返回成功条数。失败不抛出；连续失败后本轮熔断。"""
    if not KEY:
        return 0
    ok = 0
    failures = 0
    for rec in items[:limit]:
        try:
            got = digest_one(rec)
            if got and got.get("takeaway"):
                rec.update(got)
                ok += 1
                failures = 0
            else:
                failures += 1
        except Exception as e:  # noqa: BLE001
            rec["ai_error"] = str(e)[:120]
            failures += 1
        if failures >= max_consecutive_failures:
            for rest in items[items.index(rec) + 1:limit]:
                rest["ai_error"] = "AI circuit open after consecutive failures"
            break
        time.sleep(sleep)
    return ok
