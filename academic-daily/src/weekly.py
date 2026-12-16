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
from html import escape

import requests
import yaml

from .common import CONFIG, OUT, load_env_file, log, now_cn
from .fetch import TERMS_B1, TERMS_B2, TERMS_B3, fetch_europepmc
from .news import _parse, _session, parse_dt

load_env_file()
BASE = os.environ.get("AD_LLM_BASE", "https://api.deepseek.com/v1").rstrip("/")
KEY = os.environ.get("AD_LLM_KEY", "")
MODEL = os.environ.get("AD_LLM_MODEL", "deepseek-chat")
USAGE = {"prompt_tokens": 0, "completion_tokens": 0, "calls": 0}
_LLM_FAILS = 0
_LLM_DISABLED = False
MAX_LLM_FAILS = 2

HTML_HEAD = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>科研周报</title><style>
:root{--ink:#1e293b;--muted:#64748b;--line:#e2e8f0;--accent:#0f766e}
*{box-sizing:border-box}
html{scroll-behavior:smooth;scroll-padding-top:var(--toc-h,72px)}
body{margin:0 auto;padding:0 16px 70px;font:16px/1.7 -apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans SC",sans-serif;
color:var(--ink);background:#f8fafc;max-width:840px;-webkit-text-size-adjust:100%}
header.hero{background:#fff;border:1px solid var(--line);border-radius:12px;padding:20px 20px 16px;margin:20px 0 8px;scroll-margin-top:var(--toc-h,76px)}
h1{font-size:24px;line-height:1.3;margin:0 0 6px;letter-spacing:.3px}
.sub{color:var(--muted);font-size:13.5px}
.stats{font-size:12.5px;color:#94a3b8;margin-top:8px}
.hub-link{display:inline-block;margin-bottom:8px;padding:5px 10px;border:1px solid #cbd5e1;border-radius:14px;font-size:12.5px;color:#334155;background:#fff;text-decoration:none}
.hub-link:hover{border-color:var(--accent);color:var(--accent)}
.toc{position:-webkit-sticky;position:sticky;top:0;z-index:30;display:flex;flex-wrap:wrap;gap:5px;
margin:8px -4px 12px;padding:7px 4px;background:rgba(248,250,252,.97);border-bottom:1px solid var(--line)}
.toc a{flex:0 0 auto;font-size:12px;color:#475569;background:#fff;border:1px solid var(--line);border-radius:14px;
padding:3px 9px;text-decoration:none;white-space:nowrap}
.toc a:hover{border-color:var(--accent);color:var(--accent)}
.toc a.active{background:var(--accent);color:#fff;border-color:var(--accent)}
.toc a.toplink{background:#0f766e;color:#fff;border-color:#0f766e;font-weight:600}
section.field, section.mustread{scroll-margin-top:var(--toc-h,72px)}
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
section.mustread{background:#fff;border:1px solid var(--line);border-radius:12px;padding:16px 18px 8px;margin:16px 0;border-top:4px solid #0f766e}
.mr-head h2{font-size:18px;margin:0 0 4px;color:#0f172a}
.mr-head .sub{font-size:13px}
.mr-block{border-top:1px dashed var(--line);padding:10px 0 2px;margin-top:8px}
.mr-block h3{font-size:15px;margin:0 0 4px;color:#0f172a}
.mr-item{padding:10px 0;border-top:1px dashed #e2e8f0}
.mr-item:first-of-type{border-top:none}
.mr-item .t{font-weight:600;font-size:14.5px;line-height:1.5}
.mr-item .t a{color:#0f172a}
.mr-item .s{font-size:13.5px;color:#0f172a;background:#f0f9ff;border-left:3px solid #38bdf8;padding:5px 9px;margin:5px 0;border-radius:0 6px 6px 0}
.mr-item .w{font-size:13px;color:#475569}
.mr-item .meta{font-size:11.5px;margin-top:4px}
.mr-badge{display:inline-block;font-size:11px;color:#fff;background:#0f766e;border-radius:9px;padding:1px 7px;margin-right:4px}
a{color:#1d4ed8;text-decoration:none}
footer{margin-top:24px;font-size:12px;color:#94a3b8;line-height:1.9;border-top:1px solid var(--line);padding-top:12px}
.to-top{position:fixed;right:14px;bottom:18px;z-index:40;background:#0f766e;color:#fff;border-radius:20px;
padding:7px 12px;font-size:12.5px;box-shadow:0 4px 12px rgba(15,23,42,.25);opacity:0;pointer-events:none;
transition:opacity .2s;text-decoration:none}
.to-top.show{opacity:1;pointer-events:auto}
.tabs{position:sticky;top:0;z-index:35;display:flex;flex-wrap:wrap;gap:8px;padding:9px 10px;background:#f1f5f9;border:2px solid #cbd5e1;border-radius:10px;margin:8px 0;box-shadow:0 2px 5px rgba(15,23,42,.06)}
.tabs::before{content:"点击切换：";font-size:11.5px;color:#64748b;align-self:center;font-weight:600}
.tab{border:2px solid #cbd5e1;background:#fff;border-radius:16px;padding:7px 14px;font-size:13.5px;font-weight:650;color:#334155;cursor:pointer;box-shadow:0 1px 2px rgba(15,23,42,.05)}
.tab:hover{border-color:var(--accent);color:var(--accent)}
.tab.active{background:var(--accent);color:#fff;border-color:var(--accent);box-shadow:0 3px 8px rgba(15,118,110,.28)}
.panel{display:none} .panel.active{display:block}
.mustread-link{margin:20px 0 4px;font-size:14px}
.mustread-link a{color:var(--accent);font-weight:600}
.mustread-banner-wrap{margin:12px 0 4px}
.mustread-banner{display:inline-block;padding:9px 16px;border-radius:8px;background:var(--accent);color:#fff;
font-weight:700;font-size:14px;text-decoration:none;box-shadow:0 2px 6px rgba(15,118,110,.22)}
.mustread-banner:hover{background:#0b5f59;color:#fff}
@media(max-width:480px){h1{font-size:21px}.field-head h2{font-size:16.5px}.toc{margin-left:-8px;margin-right:-8px;padding-left:8px;padding-right:8px}.toc a{font-size:11.5px;padding:3px 8px}}
</style></head><body>"""


def _chat(system: str, user: str, max_tokens: int = 1200) -> str:
    global _LLM_FAILS, _LLM_DISABLED
    if _LLM_DISABLED:
        raise RuntimeError("LLM circuit open after consecutive failures")
    try:
        r = requests.post(f"{BASE}/chat/completions",
                          headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"},
                          json={"model": MODEL, "temperature": 0.2, "max_tokens": max_tokens,
                                "messages": [{"role": "system", "content": system},
                                             {"role": "user", "content": user}]},
                          timeout=60)
        if r.status_code >= 400:
            raise RuntimeError(f"LLM HTTP {r.status_code}: {r.text[:200]}")
        d = r.json()
        u = d.get("usage") or {}
        USAGE["prompt_tokens"] += int(u.get("prompt_tokens") or 0)
        USAGE["completion_tokens"] += int(u.get("completion_tokens") or 0)
        USAGE["calls"] += 1
        _LLM_FAILS = 0
        return d["choices"][0]["message"]["content"]
    except Exception:
        _LLM_FAILS += 1
        if _LLM_FAILS >= MAX_LLM_FAILS:
            _LLM_DISABLED = True
        raise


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


GLOBAL_PRIORITY_SOURCES = {
    "Nature (News)", "Science (News)", "STAT News", "Endpoints News", "GEN",
    "ScienceDaily", "Phys.org", "MIT News (Research)", "IEEE Spectrum", "EE Times",
    "SpaceNews", "NASA", "World Nuclear News", "New Atlas", "Ars Technica",
    "36氪", "机器之心", "量子位", "科学网",
}
GLOBAL_SOCIAL_SOURCES = {"hacker news", "lobsters", "reddit", "x", "twitter", "weibo", "微博"}
GLOBAL_ENTERTAINMENT_RE = re.compile(
    r"\b(?:celebrity|entertainment|movie|film|tv series|television|music|album|concert|"
    r"box office|oscar|grammy|awards?|sports?|football|soccer|basketball|tennis|cricket|"
    r"olympics?|league|player|coach|transfer)\b|娱乐|明星|电影|电视剧|综艺|音乐|演唱会|"
    r"票房|足球|篮球|体育|赛事|奥运|球员|教练|转会", re.I)
GLOBAL_IMPORTANT_RE = re.compile(
    r"breakthrough|major|launch|approval|recall|ban|emergency|acquisition|merger|"
    r"first|record|discovery|clinical trial|policy|safety|funding|重大|突破|首次|"
    r"批准|召回事|禁令|紧急|收购|合并|临床|安全|融资", re.I)

MR_KEYWORDS = {
    "B1": ["ribosom", "translation initiation", "translation elongation", "translation termination",
           "translation regulation", "trna", "eif2", "eif3", "eif4e", "eif4g", "4e-bp", "eef1",
           "eef2", "gcn2", "uorf", "ires", "frameshift", "ribosome profiling", "ribo-seq",
           "polysome", "ribosome rescue", "ribosome quality control", "hibernation", "dormancy",
           "chloroplast", "plastid", "plant", "bacterial", "archaeal", "prokaryot", "trypanosom", "plasmodium"],
    "B2": ["mitoribosome", "mitochondrial ribosome", "mitochondrial translation", "mt-mrna",
           "mt-trna", "mtif2", "mtif3", "mteftu", "mtefg1", "mtrf1", "mtrfr", "c12orf65",
           "mitochondrial codon", "mitochondrial transfer", "mitochondrial transplantation",
           "mitochondrial donation", "mitochondrial replacement", "mtdna editing", "mitotalen",
           "ddcbe", "mitochondrial medicine", "tunneling nanotubes", "mitocaption", "circulating mtdna"],
    "B3": ["cryo-em", "cryo-et", "cryo-electron", "cryo electron", "single-particle", "single particle",
           "subtomogram", "cryodrgn", "3dflex", "modelangelo", "microed", "cryo-fib", "lamella",
           "ctf refinement", "3d refinement", "particle picking", "electron microscopy",
           "electron tomography", "structural basis", "cryo-em structure", "cryo-et structure"],
}
MR_SECTIONS = [
    ("B1", "B1 · 翻译调控必读", "结构/因子/机制/翻译调控", 2),
    ("B2", "B2 · 线粒体翻译必读", "mitoribosome / 线粒体翻译机器 / 线粒体翻译新奇方向", 2),
    ("B3", "B3 · 冷冻电镜技术必读", "原位 cryo-ET / AI 工具 / 方法学", 2),
    ("cross", "交叉必读 · B1/B2/B3 任意两领域及以上", "三个关注领域的交叉论文", 2),
]


def _mr_key(rec: dict) -> str:
    return (rec.get("doi") or re.sub(r"\W+", "", (rec.get("title") or "").lower())[:80]).lower()


def fetch_must_read_pool(days: int) -> list[dict]:
    pool = {}
    for dom, terms in (("B1", TERMS_B1), ("B2", TERMS_B2), ("B3", TERMS_B3)):
        try:
            recs = fetch_europepmc(days=days, limit=80, terms=terms, domain=dom)
        except Exception as e:  # noqa: BLE001
            log(f"must-read fetch {dom} failed: {e}")
            continue
        for r in recs:
            if r.get("is_preprint"):
                continue
            title = r.get("title") or ""
            if re.match(r"^\s*(corrigendum|erratum|retraction|retracted|correction|editorial|comment|reply|letter|perspective|commentary|news|news and views|book review)\b", title, re.I):
                continue
            ptype = (r.get("pub_type") or "").lower()
            if any(x in ptype for x in ("news", "editorial", "comment", "letter", "review",
                                         "perspective", "correspondence", "correction",
                                         "erratum", "retract", "book")):
                continue
            if len(r.get("abstract") or "") < 80:
                continue
            key = _mr_key(r)
            if not key:
                continue
            entry = pool.get(key)
            if not entry:
                entry = {"key": key, "rec": r, "domains": set(), "query_domains": set()}
                pool[key] = entry
            entry["query_domains"].add(dom)
            text = (title + " " + (r.get("abstract") or "")).lower()
            for d, kws in MR_KEYWORDS.items():
                if any(k in text for k in kws):
                    entry["domains"].add(d)
    for e in pool.values():
        e["domains"] |= e["query_domains"]
    log(f"must-read pool: {len(pool)}")
    return list(pool.values())


def _mr_rank(pool: list[dict], dom: str, limit: int = 14) -> list[dict]:
    if dom == "cross":
        arr = [p for p in pool if len(p["domains"]) >= 2]
    else:
        arr = [p for p in pool if dom in p["domains"]]

    def score(p):
        r = p["rec"]
        text = ((r.get("title") or "") + " " + (r.get("abstract") or "")).lower()
        title = (r.get("title") or "").lower()
        hits = title_hits = 0
        for d in p["domains"]:
            for k in MR_KEYWORDS[d]:
                if k in text:
                    hits += 1
                    if k in title:
                        title_hits += 1
        return (title_hits, hits, r.get("pub_date") or "")

    arr.sort(key=score, reverse=True)
    return arr[:limit]


def _mr_pick(label: str, desc: str, candidates: list[dict], quota: int,
             no_llm: bool) -> list[dict]:
    if not candidates:
        return []
    fallback = [{"entry": p, "summary_zh": "", "why": ""} for p in candidates[:quota]]
    if no_llm or not KEY:
        return fallback
    lines = []
    for i, p in enumerate(candidates, 1):
        r = p["rec"]
        abs_txt = re.sub(r"\s+", " ", r.get("abstract") or "")[:420]
        lines.append(f"[{i}] {r.get('title')} — {r.get('journal', '')} ({r.get('pub_date', '')})\n摘要：{abs_txt}")
    prompt = f"""栏目：{label}（{desc}）
以下是本周 Europe PMC 候选论文，请选出最值得读的至多 {quota} 篇。
要求：只选与栏目主题直接相关、有实质进展的论文；不相关不要选，宁缺毋滥。
输出 JSON 数组，每条 {{"i": 序号, "summary_zh": "中文一句话结论（≤60字）", "why": "为什么必读（≤35字）"}}。只输出 JSON，不要复述候选。

{chr(10).join(lines)}"""
    try:
        txt = _chat("你是科研编辑，负责从一周论文中挑选领域必读篇目。只输出 JSON。", prompt, 1400)
        arr = _parse_json(txt)
        out, seen = [], set()
        if isinstance(arr, list):
            for x in arr:
                if len(out) >= quota or not isinstance(x, dict):
                    continue
                try:
                    i = int(x.get("i"))
                except Exception:  # noqa: BLE001
                    continue
                if not 1 <= i <= len(candidates):
                    continue
                p = candidates[i - 1]
                if p["key"] in seen:
                    continue
                seen.add(p["key"])
                out.append({"entry": p, "summary_zh": str(x.get("summary_zh") or "")[:140],
                            "why": str(x.get("why") or "")[:90]})
        if out:
            return out
    except Exception as e:  # noqa: BLE001
        log(f"must-read pick failed {label}: {e}")
    return fallback


def build_must_read_sections(pool: list[dict], no_llm: bool) -> list[dict]:
    used = set()
    chosen = {}
    labels = {s[0]: s for s in MR_SECTIONS}
    # 先选交叉，避免交叉篇目在单一领域里重复
    _, clabel, cdesc, cquota = labels["cross"]
    cross = _mr_pick(clabel, cdesc, _mr_rank(pool, "cross"), cquota, no_llm)
    chosen["cross"] = cross
    used.update(x["entry"]["key"] for x in cross)
    for dom in ("B1", "B2", "B3"):
        _, label, desc, quota = labels[dom]
        cands = [p for p in _mr_rank(pool, dom) if p["key"] not in used]
        picked = _mr_pick(label, desc, cands, quota, no_llm)
        chosen[dom] = picked
        used.update(x["entry"]["key"] for x in picked)
    return [
        {"id": sid, "label": labels[sid][1], "desc": labels[sid][2], "items": chosen.get(sid) or []}
        for sid in ("B1", "B2", "B3", "cross")
    ]


def render_must_read(sections: list[dict]) -> str:
    parts = ['<section class="mustread" id="must-read"><div class="mr-head">'
             '<h2>每周必读 · 文献</h2>'
             '<div class="sub">仅收录本周 Europe PMC 研究型期刊论文（不含新闻/社论/评论/综述/撤稿更正）；'
             '强调文献阅读，非新闻属性。新闻与行业动态见每周大事新闻。</div></div>']
    for sec in sections:
        parts.append(f'<div class="mr-block"><h3>{escape(sec["label"])}</h3>')
        if not sec["items"]:
            parts.append('<div class="empty">本周暂无匹配论文</div>')
        for ch in sec["items"]:
            p = ch["entry"]
            r = p["rec"]
            url = r.get("url") or (f"https://doi.org/{r['doi']}" if r.get("doi") else "")
            title = f'<a href="{escape(url)}" target="_blank" rel="noopener">{escape(r.get("title") or "")}</a>' if url else escape(r.get("title") or "")
            doms = " × ".join(d for d in ("B1", "B2", "B3") if d in p["domains"])
            meta = " · ".join(x for x in [r.get("journal") or "", r.get("pub_date") or ""] if x)
            doi = (f' · <a href="https://doi.org/{escape(r["doi"])}" target="_blank" rel="noopener">DOI</a>'
                   if r.get("doi") else "")
            parts.append(
                f'<div class="mr-item"><div class="t"><span class="mr-badge">{escape(doms)}</span>'
                f'{title}</div>'
                + (f'<div class="s">{escape(ch["summary_zh"])}</div>' if ch.get("summary_zh") else "")
                + (f'<div class="w">为什么必读：{escape(ch["why"])}</div>' if ch.get("why") else "")
                + f'<div class="meta">{escape(meta)}{doi}</div></div>')
        parts.append('</div>')
    parts.append('</section>')
    return "".join(parts)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="科研周报：各领域 1–3 条本周大事件")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--no-push", action="store_true")
    args = ap.parse_args(argv)

    wcfg = yaml.safe_load(open(CONFIG / "weekly_fields.yml", encoding="utf-8")) or {}
    fields = wcfg.get("fields") or []
    # 产业政策与学术动态仍排最后，但不再显示“固定栏目”标识
    fields = sorted(fields, key=lambda f: 1 if f.get("id") == "industry" else 0)
    cand_n = int(wcfg.get("candidate_per_field", 15))
    items = fetch_all(args.days)
    items = uniq_by_key(items)

    must_sections = []
    try:
        must_pool = fetch_must_read_pool(args.days)
        must_sections = build_must_read_sections(must_pool, no_llm=args.no_llm)
        log("must-read: " + ", ".join(f"{s['id']}={len(s['items'])}" for s in must_sections))
    except Exception as e:  # noqa: BLE001
        log(f"must-read failed: {e}")

    # 先为每个领域独立构建候选池，避免前面的宽泛领域把后续专业领域的候选吃完
    field_pools = {}
    for f in fields:
        fid = f.get("id") or f.get("name")
        kws = [k.lower() for k in (f.get("keywords") or [])]
        scored = []
        for it in items:
            text = (it["title"] + " " + (it.get("summary") or "")).lower()
            hits = sum(1 for k in kws if k in text)
            if hits == 0:
                continue
            scored.append((hits, it["_dt"], it))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        field_pools[fid] = [x[2] for x in scored[:cand_n]]

    used, used_titles, results = set(), [], []

    for f in fields:
        fid = f.get("id") or f.get("name")
        cand, cand_titles = [], []
        for it in field_pools.get(fid, []):
            if it["_key"] in used or _similar_any(it["title"], used_titles):
                continue
            if _similar_any(it["title"], cand_titles):
                continue
            cand_titles.append(it["title"])
            cand.append(it)
            if len(cand) >= cand_n:
                break

        chosen = []
        if cand and KEY and not args.no_llm:
            lines = "\n".join(f"[{i}] ({c.get('published_iso','')[:10]}) {c['title']} — {c['source']}"
                              for i, c in enumerate(cand, 1))
            prompt = f"""领域：{f['name']}
本周候选新闻如下：
{lines}

请从候选里选出本周该领域最值得关注的 5–{f.get('quota', 2)} 条（候选不足时按实际数量；候选充足时尽量不少于 5 条，不凑数）。
注意：候选是用关键词初筛的，可能混入不属于该领域的条目；不属于该领域的不要选，若都不属于就返回空数组 []。
判据：有实际进展、机制突破或明确影响；按重要性从高到低输出，不要因为发布日期更新而优先；避免重复。
每条给：
- i：序号
- summary_zh：一句话中文结论（≤50 字）
- why：为什么重要（≤30 字）
输出 JSON 数组：[{{"i": 1, "summary_zh": "...", "why": "..."}}]。只输出 JSON。"""
            try:
                txt = _chat("你是科技编辑，负责从一周的新闻里选出领域内最重要的大事件。只输出 JSON。", prompt, 3000)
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
        # 候选充足时补足到 5 条，避免模型过度保守导致栏目过少
        min_take = min(5, int(f.get("quota", 2)), len(cand))
        if len(chosen) < min_take:
            for c in cand:
                if len(chosen) >= min_take:
                    break
                if c["_key"] in used or _similar_any(c["title"], used_titles):
                    continue
                used.add(c["_key"])
                used_titles.append(c["title"])
                chosen.append({"item": c, "summary_zh": "", "why": ""})
        results.append({"field": f, "chosen": chosen})
        print(f"{f['name']}: {len(chosen)} 条")

    # 全领域重要大事：重点来源每日头条，不区分学科，按关注度/影响力选 5–10 条
    all_field = {"id": "all", "name": "全领域重要大事", "quota": 10}
    all_cand, all_sources, all_titles = [], set(), []
    preferred_all = [it for it in items if (it.get("source") or "").strip() in GLOBAL_PRIORITY_SOURCES]
    if len(preferred_all) < 5:
        preferred_all = [it for it in items
                         if not GLOBAL_ENTERTAINMENT_RE.search((it.get("title") or "") + " " + (it.get("summary") or ""))]
    for it in sorted(preferred_all, key=lambda x: x.get("_dt") or "", reverse=True):
        if it["_key"] in used or _similar_any(it["title"], used_titles):
            continue
        full = (it.get("title") or "") + " " + (it.get("summary") or "")
        if GLOBAL_ENTERTAINMENT_RE.search(full):
            continue
        src = (it.get("source") or "").strip()
        if src.lower() in GLOBAL_SOCIAL_SOURCES and not GLOBAL_IMPORTANT_RE.search(full):
            continue
        if src and src.lower() in all_sources:
            continue
        if _similar_any(it["title"], all_titles):
            continue
        all_cand.append(it)
        all_titles.append(it["title"])
        if src:
            all_sources.add(src.lower())
        if len(all_cand) >= 50:
            break
    all_chosen = []
    if all_cand and KEY and not args.no_llm:
        lines = "\n".join(f"[{i}] ({c.get('published_iso','')[:10]}) {c['title']} — {c['source']}"
                          for i, c in enumerate(all_cand, 1))
        prompt = f"""领域：全领域重要大事（不区分科目，重点来源每日头条）
本周重点来源候选新闻如下：
{lines}

请从候选里选出本周最受关注的 5–10 条重要大事，不区分学科；优先看实际进展、影响力和突破性；
只保留科技、科研、产业和公共政策相关重大进展；娱乐、明星、影视、体育等娱乐性内容不要选；
社媒来源除非特别重要否则不要选；按重要性从高到低输出，不要因为发布日期更新而优先；避免重复和同一来源刷屏。每来源最多 1 条。
每条给：
- i：序号
- summary_zh：一句话中文结论（≤50 字）
- why：为什么重要（≤30 字）
输出 JSON 数组：[{{"i": 1, "summary_zh": "...", "why": "..."}}]。只输出 JSON。"""
        try:
            arr = _parse_json(_chat(
                "你是科技与公共事务编辑，负责从一周全领域新闻里选出最重要的大事。只输出 JSON。",
                prompt, 3000))
            if isinstance(arr, list):
                for x in arr:
                    if not isinstance(x, dict):
                        continue
                    try:
                        i = int(x.get("i"))
                    except Exception:  # noqa: BLE001
                        continue
                    if not (1 <= i <= len(all_cand)):
                        continue
                    c = all_cand[i - 1]
                    if c["_key"] in used or _similar_any(c["title"], used_titles):
                        continue
                    used.add(c["_key"])
                    used_titles.append(c["title"])
                    all_chosen.append({"item": c, "summary_zh": str(x.get("summary_zh") or "")[:120],
                                       "why": str(x.get("why") or "")[:80]})
                    if len(all_chosen) >= 10:
                        break
        except Exception as e:  # noqa: BLE001
            log(f"weekly llm failed all: {e}")
    if not all_chosen:
        for c in all_cand[:8]:
            if c["_key"] in used or _similar_any(c["title"], used_titles):
                continue
            used.add(c["_key"])
            used_titles.append(c["title"])
            all_chosen.append({"item": c, "summary_zh": "", "why": ""})
    if len(all_chosen) < min(5, len(all_cand)):
        for c in all_cand:
            if len(all_chosen) >= min(5, len(all_cand)):
                break
            if c["_key"] in used or _similar_any(c["title"], used_titles):
                continue
            used.add(c["_key"])
            used_titles.append(c["title"])
            all_chosen.append({"item": c, "summary_zh": "", "why": ""})
    results.insert(0, {"field": all_field, "chosen": all_chosen})
    print(f"{all_field['name']}: {len(all_chosen)} 条")
    end_dt = now_cn()
    start = (end_dt - timedelta(days=args.days)).strftime("%Y-%m-%d")
    end = end_dt.strftime("%Y-%m-%d")
    parts = [HTML_HEAD,
             f'<header class="hero" id="top"><a class="hub-link" href="index.html">← 返回统一入口</a><h1>科研周报 · 本周大事新闻</h1>'
             f'<div class="sub">{start} ~ {end} · 各主要领域本周大事新闻 · 每领域 5–10 条</div>'
             f'<div class="stats">共 {len(results)} 个栏目 · {sum(len(r["chosen"]) for r in results)} 条 · 点击领域标签切换，不在同一页平铺</div></header>']
    parts.append('<p class="mustread-banner-wrap"><a class="mustread-banner" href="mustread.html">★ 每周必读 · 文献 →</a></p>')
    parts.append('<div class="tabs" role="tablist" aria-label="周报领域切换">' + "".join(
        f'<button type="button" class="tab{" active" if i == 0 else ""}" data-wtab="{r["field"].get("id", f"f{i}")}" '
        f'role="tab" aria-selected="{"true" if i == 0 else "false"}">{escape(r["field"]["name"])} {len(r["chosen"])}</button>'
        for i, r in enumerate(results)) + '</div>')
    for i, r in enumerate(results):
        f = r["field"]
        fid = f.get("id", f"f{i}")
        parts.append(f'<section class="panel wpanel{" active" if i == 0 else ""}" data-wtab="{fid}" id="f-{fid}">')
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
    parts.append('<p class="mustread-link"><a href="mustread.html">每周必读 · 文献篇 →</a></p>')
    parts.append(f'<footer>科研周报（项目 B 扩展）· 生成时间 {now_cn().strftime("%Y-%m-%d %H:%M")}（北京时间） · '
                 f'候选 {len(items)} 条 · 各领域 5–10 条（候选不足时按实际显示）；每周必读见文献专页</footer>')
    parts.append('<a class="to-top" id="to-top" href="#top" aria-label="返回顶部">↑ 顶部</a>')
    parts.append("""<script>
(function(){
  var tabs = Array.prototype.slice.call(document.querySelectorAll('.tabs .tab'));
  tabs.forEach(function(b){ b.addEventListener('click', function(){
    tabs.forEach(function(x){ x.classList.remove('active'); x.setAttribute('aria-selected','false'); });
    document.querySelectorAll('.wpanel').forEach(function(x){ x.classList.remove('active'); });
    b.classList.add('active'); b.setAttribute('aria-selected','true');
    var p = document.querySelector('.wpanel[data-wtab="' + b.dataset.wtab + '"]');
    if (p) p.classList.add('active');
  });});
  var top = document.getElementById('to-top');
  window.addEventListener('scroll', function(){ if (top) top.classList.toggle('show', window.scrollY > 420); }, {passive:true});
})();
</script></body></html>""")
    out = OUT / "weekly.html"
    out.write_text("".join(parts), encoding="utf-8")
    print("HTML:", out)

    # 必读文献单独成页，强调文献而不是新闻属性
    must_parts = [HTML_HEAD,
                  f'<header class="hero" id="top"><a class="hub-link" href="index.html">← 返回统一入口</a> '
                  f'<a class="hub-link" href="weekly.html">← 返回本周大事新闻</a>'
                  f'<h1>每周必读 · 文献</h1>'
                  f'<div class="sub">{start} ~ {end} · 研究型期刊论文精选；强调文献阅读，不含新闻/社论/评论/综述/撤稿更正</div></header>',
                  render_must_read(must_sections),
                  '<a class="to-top" id="to-top" href="#top" aria-label="返回顶部">↑ 顶部</a>',
                  '<script>window.addEventListener("scroll",function(){var t=document.getElementById("to-top");if(t)t.classList.toggle("show",window.scrollY>420);},{passive:true});</script>',
                  '</body></html>']
    must_out = OUT / "mustread.html"
    must_out.write_text("".join(must_parts), encoding="utf-8")
    print("HTML:", must_out)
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
