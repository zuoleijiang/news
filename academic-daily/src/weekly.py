"""项目 B · 科研日报：各主要领域近7天大事新闻。

用法：python -m src.weekly [--days 7]
输出：data/out/weekly.html
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import hashlib
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from difflib import SequenceMatcher
from html import escape

import requests
import yaml

from .common import CONFIG, OUT, ROOT, load_env_file, log, now_cn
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
<meta name="viewport" content="width=device-width,initial-scale=1"><title>科研日报</title><style>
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
section.field{scroll-margin-top:var(--toc-h,72px)}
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
.zh-title{margin:4px 0 0;padding:4px 8px;background:#f0fdfa;border-left:3px solid #0f766e;color:#134e4a;font-size:13px;line-height:1.5}

.tabs{position:sticky;top:0;z-index:35;display:flex;flex-wrap:wrap;gap:8px;padding:9px 10px;background:#f1f5f9;border:2px solid #cbd5e1;border-radius:10px;margin:8px 0;box-shadow:0 2px 5px rgba(15,23,42,.06)}
.tabs::before{content:"点击切换：";font-size:11.5px;color:#64748b;align-self:center;font-weight:600}
.tab{border:2px solid #cbd5e1;background:#fff;border-radius:16px;padding:7px 14px;font-size:13.5px;font-weight:650;color:#334155;cursor:pointer;box-shadow:0 1px 2px rgba(15,23,42,.05)}
.tab:hover{border-color:var(--accent);color:var(--accent)}
.tab.active{background:var(--accent);color:#fff;border-color:var(--accent);box-shadow:0 3px 8px rgba(15,118,110,.28)}
.group-tabs{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0 0}
.gtab{border:2px solid #cbd5e1;background:#fff;border-radius:14px;padding:5px 11px;font-size:12.5px;font-weight:650;color:#334155;cursor:pointer}
.gtab:hover{border-color:var(--accent);color:var(--accent)}
.gtab.active{background:#0f766e;color:#fff;border-color:#0f766e}

.panel{display:none} .panel.active{display:block}
font-weight:700;font-size:14px;text-decoration:none;box-shadow:0 2px 6px rgba(15,118,110,.22)}

.mobile-tabs{display:none}
@media(max-width:640px){
  .tabs{display:none;}
  .group-tabs{display:none}
  .mobile-tabs{display:block;position:sticky;top:0;z-index:35;width:100%;margin:8px 0;padding:8px 10px;font-size:14px;font-weight:600;color:#0f172a;background:#f1f5f9;border:2px solid #cbd5e1;border-radius:10px;box-shadow:0 2px 5px rgba(15,23,42,.06);transition:transform .18s ease}
  .mobile-tabs.hidden{transform:translateY(-110%)}
}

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


def fetch_all(days: int, since_dt=None, until_dt=None) -> list[dict]:
    cfg = yaml.safe_load(open(CONFIG / "news_sources.yml", encoding="utf-8")) or {}
    feeds = cfg.get("feeds") or []
    proxy = cfg.get("proxy")
    since = since_dt or (datetime.now(timezone.utc) - timedelta(days=days))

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
            if until_dt and dt and dt > until_dt:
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

TR_SCRIPT = r"""
<script>
(function(){
  var LS='weekly_tr_cache_v1';
  var cache={}; try{cache=JSON.parse(localStorage.getItem(LS)||'{}')||{};}catch(e){}
  function save(){try{localStorage.setItem(LS,JSON.stringify(cache));}catch(e){}}
  function bad(z){return !z || /INVALID SOURCE|QUOTA|MYMEMORY WARNING|NO QUERY SPECIFIED|LANGUAGE PAIR|'AUTO'/i.test(String(z));}
  Object.keys(cache).forEach(function(k){if(bad(cache[k])) delete cache[k];}); save();
  function addBox(a){
    var next=a.nextElementSibling;
    if(next && next.classList && next.classList.contains('zh-title')) return next;
    var box=document.createElement('div'); box.className='zh-title'; box.textContent='';
    a.insertAdjacentElement('afterend',box); return box;
  }
  function translateLink(a){
    if(a.dataset.trState) return;
    var text=(a.textContent||'').trim();
    if(text.length<10 || !/[A-Za-z]{3,}/.test(text) || /[\u4e00-\u9fff]/.test(text)) return;
    a.dataset.trState='fetching';
    var box=addBox(a); var k='t:'+text;
    if(cache[k]){box.textContent='中文：'+cache[k]; a.dataset.trState='done'; return;}
    box.textContent='翻译中...';
    fetch('https://api.mymemory.translated.net/get?q='+encodeURIComponent(text.slice(0,400))+'&langpair=autodetect|zh-CN',{cache:'no-store'})
      .then(function(r){return r.json();}).then(function(j){
        var z=j&&j.responseData&&j.responseData.translatedText;
        if(bad(z) || (j&&j.quotaFinished)) throw new Error('translation error');
        cache[k]=z; save(); box.textContent='中文：'+z; a.dataset.trState='done';
      }).catch(function(){ box.textContent='翻译失败，切换栏目可重试'; delete a.dataset.trState; });
  }
  function translateActive(){
    var panel=document.querySelector('.wpanel.active'); if(!panel) return;
    var links=Array.prototype.slice.call(panel.querySelectorAll('.t a'));
    var idx=0;
    links.forEach(function(a){
      if(a.dataset.trState) return;
      setTimeout(function(){ translateLink(a); }, idx*280); idx++;
    });
  }
  function init(){
    translateActive();
    document.addEventListener('click', function(e){
      var b=e.target.closest&&e.target.closest('.tabs .tab');
      if(b) setTimeout(translateActive,100);
    });
  }
  if(document.readyState==='loading') document.addEventListener('DOMContentLoaded',init); else init();
})();
</script>
"""


TR_CACHE_PATH = ROOT / "data" / "weekly_title_cache.json"
_TR_CACHE = {}
_TR_FAILS = 0
_TR_DISABLED = False


def _tr_load():
    global _TR_CACHE
    try:
        d = json.loads(TR_CACHE_PATH.read_text(encoding="utf-8"))
        _TR_CACHE = d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        _TR_CACHE = {}


def _tr_save():
    try:
        TR_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = TR_CACHE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(_TR_CACHE, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(TR_CACHE_PATH)
    except Exception as e:  # noqa: BLE001
        log(f"weekly translation cache save failed: {e}")


def _tr_bad(z):
    return (not z) or bool(re.search(r"INVALID SOURCE|QUOTA|MYMEMORY WARNING|NO QUERY SPECIFIED|LANGUAGE PAIR|'AUTO'", str(z), re.I))


def _tr_title(text: str, allow: bool = True):
    """服务端预翻译，缓存到仓库；失败不缓存。"""
    global _TR_FAILS, _TR_DISABLED
    text = (text or "").strip()
    if not text or len(text) < 8 or re.search(r"[\u4e00-\u9fff]", text):
        return ""
    key = hashlib.sha1(text.encode("utf-8")).hexdigest()
    if key in _TR_CACHE:
        return _TR_CACHE[key]
    if not allow or _TR_DISABLED:
        return ""
    try:
        r = requests.get("https://api.mymemory.translated.net/get",
                         params={"q": text[:450], "langpair": "autodetect|zh-CN"},
                         timeout=15)
        j = r.json()
        z = j.get("responseData", {}).get("translatedText") if isinstance(j, dict) else ""
        if _tr_bad(z) or (isinstance(j, dict) and j.get("quotaFinished")):
            raise RuntimeError("translation error/quota")
        _TR_CACHE[key] = z
        _TR_FAILS = 0
        return z
    except Exception as e:  # noqa: BLE001
        _TR_FAILS += 1
        log(f"weekly title translation failed: {str(e)[:120]}")
        if _TR_FAILS >= 5:
            _TR_DISABLED = True
            log("weekly title translation circuit open")
        time.sleep(0.4)
        return ""


def _translate_results(results):
    _tr_load()
    changed = False
    before = len(_TR_CACHE)
    for r in results:
        for ch in r.get("chosen") or []:
            it = ch.get("item") or {}
            zh = _tr_title(it.get("title") or "")
            if zh:
                it["title_zh"] = zh
                if len(_TR_CACHE) > before:
                    changed = True
                    before = len(_TR_CACHE)
    if changed:
        _tr_save()
    log(f"weekly translations: cache_entries={len(_TR_CACHE)}")


WEEKLY_GROUPS = [
    ("life", "生命与医学", ["molcell", "compbio", "neuro", "immunomicro", "genome", "oncology", "clinical", "publichealth"]),
    ("physical", "物质与工程", ["chemmat", "physastro", "earthclimate", "agrieco", "mech", "ee", "aero", "civil", "nuclear"]),
    ("info", "数学与信息", ["math", "cs", "ai"]),
    ("industry", "产业与学术", ["industry"]),
    ("domestic", "国内新闻补充", ["domestic"]),
]
_GROUP_ORDER = {fid: (gi, fi) for gi, (_, _, ids) in enumerate(WEEKLY_GROUPS) for fi, fid in enumerate(ids)}
_GROUP_NAMES = {gid: name for gid, name, _ in WEEKLY_GROUPS}


DOMESTIC_SOURCES = {
    "36氪", "机器之心", "量子位", "科学网", "中国新闻网",
    "人民网时政", "人民网财经", "钛媒体", "IT之家", "InfoQ", "新浪科技",
}
DOMESTIC_CATS = [
    ("AI与数字", ["人工智能", "大模型", "机器人", "人形机器人", "具身智能", "芯片", "半导体", "量子", "算力", "计算机", "数据", "开源", "软件"]),
    ("空天与国防", ["航天", "火箭", "卫星", "空间站", "探月", "火星", "军工", "国防", "军事科技", "无人机", "低空经济", "航空", "飞机"]),
    ("能源与制造", ["新能源", "电池", "核能", "核电", "核工业", "聚变", "制造", "装备", "汽车", "电动车", "储能", "电网", "光伏", "风电", "材料"]),
    ("生物医药与农业", ["生物医药", "创新药", "医疗器械", "临床", "农业", "育种", "种业", "基因", "疫苗", "医院", "生态", "植物"]),
    ("综合科技与政策", ["科技", "研发", "突破", "政策", "规划", "攻关", "产业链", "供应链", "国产", "高校", "科研", "成果", "China", "Chinese", "Beijing", "Shanghai", "Shenzhen"]),
]


def _domestic_cat(it):
    text = ((it.get("title") or "") + " " + (it.get("summary") or "")).lower()
    for name, kws in DOMESTIC_CATS:
        if any(k.lower() in text for k in kws):
            return name
    return "其他"


def _pick_domestic(cand, quota, used, used_titles):
    """国内补充：按主题轮转并限制单一来源，保证信息面广度。"""
    pools = {name: [] for name, _ in DOMESTIC_CATS}
    for it in cand:
        pools.setdefault(_domestic_cat(it), []).append(it)
    chosen, src_counts, cat_counts = [], {}, {}
    order = [n for n, _ in DOMESTIC_CATS] + ["其他"]
    # 第一轮每主题最多 3 条、每来源最多 2 条，轮转取用
    while len(chosen) < quota:
        added = False
        for cat in order:
            if cat_counts.get(cat, 0) >= 3:
                continue
            for it in pools.get(cat, []):
                if it["_key"] in used or _similar_any(it["title"], used_titles):
                    continue
                src = (it.get("source") or "").strip()
                if src and src_counts.get(src, 0) >= 2:
                    continue
                used.add(it["_key"]); used_titles.append(it["title"])
                chosen.append({"item": it, "summary_zh": "", "why": ""})
                src_counts[src] = src_counts.get(src, 0) + 1
                cat_counts[cat] = cat_counts.get(cat, 0) + 1
                added = True
                break
            if len(chosen) >= quota:
                break
        if not added:
            break
    # 不足时放宽来源上限，但仍避免同一来源刷屏
    for it in cand:
        if len(chosen) >= quota:
            break
        if it["_key"] in used or _similar_any(it["title"], used_titles):
            continue
        src = (it.get("source") or "").strip()
        if src and src_counts.get(src, 0) >= 4:
            continue
        used.add(it["_key"]); used_titles.append(it["title"])
        chosen.append({"item": it, "summary_zh": "", "why": ""})
        src_counts[src] = src_counts.get(src, 0) + 1
    return chosen


def _load_domestic_pool(since_dt, until_dt):
    path = ROOT / "data" / "weekly_domestic_pool.json"
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        raw = d.get("items") if isinstance(d, dict) else d
        if not isinstance(raw, list):
            return []
    except Exception:  # noqa: BLE001
        return []
    out = []
    for rec in raw:
        if not isinstance(rec, dict) or not rec.get("title"):
            continue
        dt = parse_dt(rec.get("published_iso") or rec.get("_dt") or "")
        if dt is None:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if dt < since_dt or dt > until_dt:
            continue
        rec = dict(rec)
        rec["_dt"] = dt
        rec["_key"] = rec.get("_key") or _norm_title(rec.get("title") or "")[:80]
        rec.setdefault("source", "")
        rec.setdefault("url", "")
        rec.setdefault("summary", "")
        out.append(rec)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="科研日报：各领域近7天大事新闻")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--daily", action="store_true", help="每日滚动版：最近7天（含今天）")
    ap.add_argument("--llm", action="store_true", help="手动启用 LLM 选文/摘要（默认纯规则，不调用 API）")
    ap.add_argument("--no-llm", action="store_true", help="兼容参数：同时强制关闭 LLM")
    ap.add_argument("--no-push", action="store_true")
    args = ap.parse_args(argv)
    args.no_llm = bool(args.no_llm or not args.llm)
    if os.environ.get("AD_WEEKLY_ALLOW_LLM", "0") != "1":
        args.no_llm = True

    # 固定周周期：上一个完整自然周（周一 00:00 至周日 23:59，北京时间）
    cn_tz = ZoneInfo("Asia/Shanghai")
    today_cn = now_cn().date()
    if args.daily:
        week_start = today_cn - timedelta(days=6)
        week_end = today_cn
        since_dt = datetime.combine(week_start, datetime.min.time(), tzinfo=cn_tz).astimezone(timezone.utc)
        until_dt = now_cn().astimezone(timezone.utc)
    else:
        # 兼容旧周报模式：上一个完整自然周（周一 00:00 至周日 23:59，北京时间）
        monday_this = today_cn - timedelta(days=today_cn.weekday())
        week_start = monday_this - timedelta(days=7)
        week_end = monday_this - timedelta(days=1)
        since_dt = datetime.combine(week_start, datetime.min.time(), tzinfo=cn_tz).astimezone(timezone.utc)
        until_dt = datetime.combine(week_end, datetime.max.time(), tzinfo=cn_tz).astimezone(timezone.utc)
    start = week_start.strftime("%Y-%m-%d")
    end = week_end.strftime("%Y-%m-%d")

    wcfg = yaml.safe_load(open(CONFIG / "weekly_fields.yml", encoding="utf-8")) or {}
    fields = wcfg.get("fields") or []
    # 按分级领域顺序排列；国内新闻补充固定放最后
    fields = sorted(fields, key=lambda f: _GROUP_ORDER.get(f.get("id"), (99, 99)))
    for _f in fields:
        if _f.get("id") == "domestic":
            _f["name"] = "国内新闻补充"
    cand_n = int(wcfg.get("candidate_per_field", 15))
    items = fetch_all(max(args.days, 8) if args.daily else args.days, since_dt=since_dt, until_dt=until_dt)
    items = uniq_by_key(items)
    # 合并每日快照池中的国内候选，避免 RSS 保留时间短导致上一周国内栏目为空
    seen_keys = {x["_key"] for x in items}
    for extra in _load_domestic_pool(since_dt, until_dt):
        if extra.get("_key") not in seen_keys:
            items.append(extra)
            seen_keys.add(extra.get("_key"))

    # 先为每个领域独立构建候选池，避免前面的宽泛领域把后续专业领域的候选吃完
    field_pools = {}
    for f in fields:
        fid = f.get("id") or f.get("name")
        kws = [k.lower() for k in (f.get("keywords") or [])]
        scored = []
        for it in items:
            if fid == "domestic" and (it.get("source") or "").strip() not in DOMESTIC_SOURCES:
                continue
            text = (it["title"] + " " + (it.get("summary") or "")).lower()
            hits = sum(1 for k in kws if k in text)
            if hits == 0:
                continue
            scored.append((hits, it["_dt"], it))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        pool_n = max(cand_n, 120) if fid == "domestic" else cand_n
        field_pools[fid] = [x[2] for x in scored[:pool_n]]

    used, used_titles, results = set(), [], []
    select_fields = sorted(fields, key=lambda f: 0 if f.get("id") == "domestic" else 1)

    for f in select_fields:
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

        if fid == "domestic" and args.no_llm:
            chosen = _pick_domestic(cand, int(f.get("quota", 12)), used, used_titles)
            results.append({"field": f, "chosen": chosen})
            print(f"{f['name']}: {len(chosen)} 条")
            continue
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

    by_field = {r["field"].get("id"): r for r in results}
    results = [by_field[f.get("id")] for f in fields if f.get("id") in by_field]
    _translate_results(results)

    parts = [HTML_HEAD,
             f'<header class="hero" id="top"><a class="hub-link" href="index.html">← 返回统一入口</a><h1>科研日报 · 近7天大事新闻</h1>'
             f'<div class="sub">{start} ~ {end} · 各主要领域近7天大事新闻 · 每领域 5–10 条</div>'
             f'<div class="stats">共 {len(results)} 个栏目 · {sum(len(r["chosen"]) for r in results)} 条 · 点击领域标签切换，不在同一页平铺</div></header>']
    present = {r["field"].get("id"): r for r in results}
    active_groups = []
    for gid, gname, ids in WEEKLY_GROUPS:
        if any(i in present for i in ids):
            active_groups.append((gid, gname, [i for i in ids if i in present]))
    if not active_groups:
        active_groups = [("other", "其他", [r["field"].get("id") for r in results])]
    parts.append('<div class="group-tabs" role="tablist" aria-label="周报分类">' + "".join(
        f'<button type="button" class="gtab{" active" if gi == 0 else ""}" data-wgroup="{gid}">{escape(gname)}</button>'
        for gi, (gid, gname, _) in enumerate(active_groups)) + '</div>')
    first_group = active_groups[0][0]
    first_field = active_groups[0][2][0] if active_groups[0][2] else results[0]["field"].get("id")
    parts.append('<div class="tabs" role="tablist" aria-label="周报领域切换">' + "".join(
        f'<button type="button" class="tab{" active" if r["field"].get("id") == first_field else ""}" data-wtab="{r["field"].get("id", f"f{i}")}" data-wgroup="{next((g for g,n,ids in active_groups if r["field"].get("id") in ids), "other")}" role="tab" aria-selected="{"true" if r["field"].get("id") == first_field else "false"}">{escape(r["field"]["name"])} {len(r["chosen"])}</button>'
        for i, r in enumerate(results)) + '</div>')
    parts.append('<select class="mobile-tabs" id="mobile-tabs" aria-label="选择周报栏目">' + "".join(
        f'<optgroup label="{escape(gname)}">' + "".join(
            f'<option value="{fid}">{escape(present[fid]["field"]["name"])}（{len(present[fid]["chosen"])}）</option>'
            for fid in ids) + '</optgroup>' for gid, gname, ids in active_groups) + '</select>')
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
            zh_title = it.get("title_zh") or ""
            parts.append('<div class="item">'
                         f'<div class="t"><span class="num">{j:02d}</span>{title}</div>'
                         + (f'<div class="zh-title">中文：{_clean(zh_title, 260)}</div>' if zh_title else "")
                         + (f'<div class="s">{_clean(ch["summary_zh"], 160)}</div>' if ch["summary_zh"] else "")
                         + (f'<div class="w">{_clean(ch["why"], 100)}</div>' if ch["why"] else "")
                         + f'<div class="meta">{_clean(it.get("source"), 40)} · {it.get("published_iso", "")[:10]}</div>'
                         '</div>')
        parts.append('</section>')
    parts.append(f'<footer>科研日报（项目 B 扩展）· 生成时间 {now_cn().strftime("%Y-%m-%d %H:%M")}（北京时间） · '
                 f'候选 {len(items)} 条 · 各领域 5–10 条（候选不足时按实际显示）</footer>')
    parts.append('<a class="to-top" id="to-top" href="#top" aria-label="返回顶部">↑ 顶部</a>')
    parts.append("""<script>
(function(){
  var tabs = Array.prototype.slice.call(document.querySelectorAll('.tabs .tab'));
  function setGroup(gid, activateFirst){
    document.querySelectorAll('.gtab').forEach(function(g){ g.classList.toggle('active', g.dataset.wgroup === gid); });
    document.querySelectorAll('.tabs .tab').forEach(function(t){ t.style.display = (t.dataset.wgroup === gid) ? '' : 'none'; });
    if (activateFirst) { var first = document.querySelector('.tabs .tab[data-wgroup="' + gid + '"]'); if (first) first.click(); }
  }
  tabs.forEach(function(b){ b.addEventListener('click', function(){
    tabs.forEach(function(x){ x.classList.remove('active'); x.setAttribute('aria-selected','false'); });
    document.querySelectorAll('.wpanel').forEach(function(x){ x.classList.remove('active'); });
    b.classList.add('active'); b.setAttribute('aria-selected','true');
    var p = document.querySelector('.wpanel[data-wtab="' + b.dataset.wtab + '"]');
    if (p) p.classList.add('active');
  });});
  document.querySelectorAll('.gtab').forEach(function(g){ g.addEventListener('click', function(){ setGroup(g.dataset.wgroup, true); }); });
  setGroup(document.querySelector('.gtab.active') ? document.querySelector('.gtab.active').dataset.wgroup : 'life', false);
  var top = document.getElementById('to-top');
  window.addEventListener('scroll', function(){ if (top) top.classList.toggle('show', window.scrollY > 420); }, {passive:true});
  var msel = document.getElementById('mobile-tabs');
  if (msel) { msel.addEventListener('change', function(){ var t = document.querySelector('.tabs .tab[data-wtab="' + msel.value + '"]'); if (t) { if (t.dataset.wgroup) setGroup(t.dataset.wgroup, false); t.click(); } }); }
  var mbar = document.querySelector('.mobile-tabs'); var lastY = window.scrollY || 0;
  window.addEventListener('scroll', function(){ if (!mbar) return; var y = window.scrollY || 0; if (y > 120 && y > lastY + 4) mbar.classList.add('hidden'); else if (y < lastY - 4 || y < 80) mbar.classList.remove('hidden'); lastY = y; }, {passive:true});
})();
</script>""")
    parts.append("</body></html>")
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
