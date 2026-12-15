"""项目 B · 科研周报：各主要领域每周 1–3 条大事件。

用法：python -m src.weekly [--days 7]
输出：data/out/weekly.html
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher

import requests
import yaml

from .common import CONFIG, OUT, load_env_file, log
from .news import _parse, _session, parse_dt

load_env_file()
BASE = os.environ.get("AD_LLM_BASE", "https://api.deepseek.com/v1").rstrip("/")
KEY = os.environ.get("AD_LLM_KEY", "")
MODEL = os.environ.get("AD_LLM_MODEL", "deepseek-chat")
USAGE = {"prompt_tokens": 0, "completion_tokens": 0, "calls": 0}

HTML_HEAD = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>科研周报</title><style>
:root{--ink:#1e293b;--muted:#64748b;--line:#e2e8f0;--accent:#0f766e}
*{box-sizing:border-box}
body{margin:0 auto;padding:0 16px 56px;font:16px/1.7 -apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans SC",sans-serif;
color:var(--ink);background:#f8fafc;max-width:840px;-webkit-text-size-adjust:100%}
header.hero{background:#fff;border:1px solid var(--line);border-radius:12px;padding:20px 20px 16px;margin:20px 0 14px}
h1{font-size:24px;line-height:1.3;margin:0 0 6px;letter-spacing:.3px}
.sub{color:var(--muted);font-size:13.5px}
.stats{font-size:12.5px;color:#94a3b8;margin-top:8px}
.toc{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0 18px}
.toc a{font-size:12.5px;color:#475569;background:#fff;border:1px solid var(--line);border-radius:14px;
padding:3px 10px;text-decoration:none}
.toc a:hover{border-color:var(--accent);color:var(--accent)}
section.field{background:#fff;border:1px solid var(--line);border-radius:12px;padding:0 18px 8px;margin:16px 0;
border-top:4px solid var(--accent)}
section.field.fixed{border-top-color:#c2410c}
.field-head{display:flex;align-items:baseline;justify-content:space-between;gap:10px;padding:14px 0 10px;
border-bottom:2px solid #e2e8f0;margin-bottom:4px}
.field-head h2{font-size:18px;line-height:1.35;margin:0;color:#0f172a;letter-spacing:.2px}
.fixed .field-head h2{color:#9a3412}
.count{flex:0 0 auto;font-size:12px;color:#fff;background:var(--accent);border-radius:10px;padding:1px 9px}
.fixed .count{background:#c2410c}
.item{padding:14px 0 12px;border-bottom:1px dashed #e2e8f0}
.item:last-child{border-bottom:none}
.t{font-weight:650;font-size:15.5px;line-height:1.55} .t a{color:#0f172a;text-decoration:none}
.t a:hover{color:#1d4ed8;text-decoration:underline}
.num{display:inline-block;color:#94a3b8;font-size:13px;margin-right:6px;font-weight:600}
.s{font-size:14px;color:#0f172a;background:#f0f9ff;border-left:3px solid #38bdf8;padding:6px 10px;margin:7px 0 5px;border-radius:0 6px 6px 0}
.w{font-size:13.5px;color:#475569;margin-top:4px}
.w:before{content:"为什么重要 · ";color:#94a3b8}
.meta{font-size:12px;color:#94a3b8;margin-top:5px}
.empty{font-size:13.5px;color:#94a3b8;padding:12px 0 14px}
a{color:#1d4ed8;text-decoration:none}
footer{margin-top:24px;font-size:12px;color:#94a3b8;line-height:1.9;border-top:1px solid var(--line);padding-top:12px}
@media(max-width:480px){h1{font-size:21px}.field-head h2{font-size:16.5px}}
</style></head><body>"""


def _chat(system: str, user: str, max_tokens: int = 1200) -> str:
    r = requests.post(f"{BASE}/chat/completions",
                      headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"},
                      json={"model": MODEL, "temperature": 0.2, "max_tokens": max_tokens,
                            "messages": [{"role": "system", "content": system},
                                         {"role": "user", "content": user}]},
                      timeout=120)
    if r.status_code >= 400:
        raise RuntimeError(f"LLM HTTP {r.status_code}: {r.text[:200]}")
    d = r.json()
    u = d.get("usage") or {}
    USAGE["prompt_tokens"] += int(u.get("prompt_tokens") or 0)
    USAGE["completion_tokens"] += int(u.get("completion_tokens") or 0)
    USAGE["calls"] += 1
    return d["choices"][0]["message"]["content"]


def _parse_json(txt: str):
    m = re.search(r"\[.*\]|\{.*\}", txt, re.S)
    if not m:
        raise ValueError("no json")
    return json.loads(m.group(0))


def _clean(s, n=260):
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", s).strip()[:n]


def fetch_all(days: int) -> list[dict]:
    cfg = yaml.safe_load(open(CONFIG / "news_sources.yml", encoding="utf-8")) or {}
    feeds = cfg.get("feeds") or []
    proxy = cfg.get("proxy")
    since = datetime.now(timezone.utc) - timedelta(days=days)

    def one(feed):
        try:
            r = _session(proxy).get(feed["url"], timeout=(10, 25))
            if r.status_code != 200:
                return []
            items = _parse(r.content, max_items=60)
        except Exception as e:  # noqa: BLE001
            log(f"weekly feed failed {feed.get('name')}: {e}")
            return []
        res = []
        for it in items:
            dt = parse_dt(it.get("published"))
            if dt and dt < since:
                continue
            it["source"] = feed.get("name", "")
            it["_dt"] = dt or datetime.now(timezone.utc)
            it["published_iso"] = it["_dt"].astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            res.append(it)
        return res

    out = []
    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        for r in ex.map(one, feeds):
            out.extend(r)
    # 去重
    seen, uniq = set(), []
    for it in out:
        k = re.sub(r"\W+", "", it["title"].lower())[:80]
        if k and k not in seen:
            seen.add(k)
            it["_key"] = k
            uniq.append(it)
    log(f"weekly candidates: {len(uniq)}")
    return uniq


def uniq_by_key(items):
    seen, out = set(), []
    for it in items:
        if it["_key"] not in seen:
            seen.add(it["_key"])
            out.append(it)
    return out


def _norm_title(s: str) -> str:
    return re.sub(r"\W+", "", (s or "").lower())


def _title_tokens(s: str) -> set:
    return set(re.findall(r"[a-z0-9]{3,}|[\u4e00-\u9fff]{2,}", (s or "").lower()))


def _similar_titles(a: str, b: str) -> bool:
    na, nb = _norm_title(a), _norm_title(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    if min(len(na), len(nb)) >= 20 and SequenceMatcher(None, na, nb).ratio() >= 0.74:
        return True
    ta, tb = _title_tokens(a), _title_tokens(b)
    if ta and tb:
        inter = len(ta & tb)
        if inter >= 3 and inter / len(ta | tb) >= 0.55:
            return True
    return False


def _similar_any(title: str, used_titles: list) -> bool:
    return any(_similar_titles(title, t) for t in used_titles)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="科研周报：各领域 1–3 条本周大事件")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--no-push", action="store_true")
    args = ap.parse_args(argv)

    wcfg = yaml.safe_load(open(CONFIG / "weekly_fields.yml", encoding="utf-8")) or {}
    fields = wcfg.get("fields") or []
    cand_n = int(wcfg.get("candidate_per_field", 15))
    items = fetch_all(args.days)
    items = uniq_by_key(items)

    used, used_titles, results = set(), [], []
    for f in fields:
        kws = [k.lower() for k in (f.get("keywords") or [])]
        scored = []
        for it in items:
            if it["_key"] in used or _similar_any(it["title"], used_titles):
                continue
            text = (it["title"] + " " + (it.get("summary") or "")).lower()
            hits = sum(1 for k in kws if k in text)
            if hits == 0:
                continue
            scored.append((hits, it["_dt"], it))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        cand = [x[2] for x in scored[:cand_n]]

        chosen = []
        if cand and KEY and not args.no_llm:
            lines = "\n".join(f"[{i}] {c['title']} — {c['source']}"
                              for i, c in enumerate(cand, 1))
            prompt = f"""领域：{f['name']}
本周候选新闻如下：
{lines}

请从候选里选出本周该领域最值得关注的至多 {f.get('quota', 2)} 条（有不合适就少选，不凑数）。
注意：候选是用关键词初筛的，可能混入不属于该领域的条目（如把免疫学论文放进结构生物学）；不属于该领域的不要选，若都不属于就返回空数组 []。
判据：有实际进展或影响、不是点击量；避免与已选重复。
每条给：
- i：序号
- summary_zh：一句话中文结论（≤50 字）
- why：为什么重要（≤30 字）
输出 JSON 数组：[{{"i": 1, "summary_zh": "...", "why": "..."}}]。只输出 JSON。"""
            try:
                txt = _chat("你是科技编辑，负责从一周的新闻里选出领域内最重要的大事件。只输出 JSON。", prompt, 1500)
                arr = _parse_json(txt)
                if isinstance(arr, list):
                    for x in arr:
                        if not isinstance(x, dict):
                            continue
                        try:
                            i = int(x.get("i"))
                        except Exception:  # noqa: BLE001
                            continue
                        if 1 <= i <= len(cand):
                            c = cand[i - 1]
                            if c["_key"] in used or _similar_any(c["title"], used_titles):
                                continue
                            used.add(c["_key"])
                            used_titles.append(c["title"])
                            chosen.append({"item": c, "summary_zh": str(x.get("summary_zh") or "")[:120],
                                           "why": str(x.get("why") or "")[:80]})
                            if len(chosen) >= int(f.get("quota", 2)):
                                break
            except Exception as e:  # noqa: BLE001
                log(f"weekly llm failed {f.get('id')}: {e}")
        if not chosen:
            for c in cand[: int(f.get("quota", 2))]:
                if c["_key"] in used or _similar_any(c["title"], used_titles):
                    continue
                used.add(c["_key"])
                used_titles.append(c["title"])
                chosen.append({"item": c, "summary_zh": "", "why": ""})
        results.append({"field": f, "chosen": chosen})
        print(f"{f['name']}: {len(chosen)} 条")

    start = (datetime.now(timezone.utc) - timedelta(days=args.days)).strftime("%Y-%m-%d")
    end = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    parts = [HTML_HEAD,
             f'<header class="hero"><h1>科研周报</h1>'
             f'<div class="sub">{start} ~ {end} · 各主要领域本周大事件 · 每领域 1–3 条</div>'
             f'<div class="stats">共 {len(results)} 个栏目 · {sum(len(r["chosen"]) for r in results)} 条 · 不深入分析</div></header>']
    parts.append('<div class="toc">' + "".join(
        f'<a href="#f-{r["field"].get("id", i)}">{r["field"]["name"]}</a>'
        for i, r in enumerate(results)) + '</div>')
    for i, r in enumerate(results):
        f = r["field"]
        fid = f.get("id", f"f{i}")
        fixed = " fixed" if f.get("fixed_column") else ""
        parts.append(f'<section class="field{fixed}" id="f-{fid}">')
        parts.append(f'<div class="field-head"><h2>{f["name"]}</h2>'
                     f'<span class="count">{len(r["chosen"])} 条</span></div>')
        if not r["chosen"]:
            parts.append('<div class="empty">本周无匹配条目</div>')
        for j, ch in enumerate(r["chosen"], 1):
            it = ch["item"]
            title = (f'<a href="{it.get("url")}" target="_blank" rel="noopener">{_clean(it["title"], 200)}</a>'
                     if it.get("url") else _clean(it["title"]))
            parts.append('<div class="item">'
                         f'<div class="t"><span class="num">{j:02d}</span>{title}</div>'
                         + (f'<div class="s">{_clean(ch["summary_zh"], 160)}</div>' if ch["summary_zh"] else "")
                         + (f'<div class="w">{_clean(ch["why"], 100)}</div>' if ch["why"] else "")
                         + f'<div class="meta">{_clean(it.get("source"), 40)} · {it.get("published_iso", "")[:10]}</div>'
                         '</div>')
        parts.append('</section>')
    parts.append(f'<footer>科研周报（项目 B 扩展）· 生成时间 {datetime.now().strftime("%Y-%m-%d %H:%M")} · '
                 f'候选 {len(items)} 条 · 主类唯一、标签多选；「产业政策与学术生态」为固定栏目，不占主类</footer></body></html>')
    out = OUT / "weekly.html"
    out.write_text("".join(parts), encoding="utf-8")
    print("HTML:", out)
    if not args.no_push:
        try:
            from . import push as push_mod
            if push_mod.send_weekly():
                print("飞书推送：ok")
        except Exception as e:  # noqa: BLE001
            log(f"weekly push error: {e}")
    if USAGE["calls"]:
        print("LLM usage:", dict(USAGE))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
