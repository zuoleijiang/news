"""渲染层：生成单文件 HTML（手机可读，无外部依赖）。"""
from __future__ import annotations

import html
import json
import os
import re
from datetime import datetime
from urllib.parse import quote

from .common import OUT, now_cn

BADGE = {
    "P0_in_situ": ("原位", "#0f766e"),
    "P0_ai_tools": ("AI/算法", "#7c3aed"),
    "P1_methods": ("方法", "#b45309"),
    "P2_hardware": ("硬件", "#64748b"),
    "B1-hibernation": ("休眠·新机制", "#0e7490"),
    "B1-core": ("翻译调控", "#0369a1"),
    "B1-extended": ("翻译·外延", "#64748b"),
    "B2-core": ("线粒体翻译", "#7c3aed"),
    "B2-novelty": ("线粒体·新奇", "#be185d"),
    "B4-core": ("应激翻译调控", "#0e7490"),
    "B5-core": ("核糖体休眠", "#0891b2"),
}
TIER_COLOR = {"A1": "#b91c1c", "A2": "#c2410c", "A3": "#a16207", "A4": "#4d7c0f",
              "S1": "#0f766e", "preprint": "#475569", "unknown": "#94a3b8"}

CSS = """
*{box-sizing:border-box}
body{margin:0;padding:0 14px 48px;font:16px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans SC",sans-serif;
     color:#1e293b;background:#fff;max-width:760px;margin:0 auto;-webkit-text-size-adjust:100%}
header{padding:22px 0 12px;border-bottom:1px solid #e2e8f0;margin-bottom:6px}
h1{font-size:20px;margin:0 0 6px;letter-spacing:.5px}
h2{font-size:15px;margin:30px 0 4px;color:#334155;letter-spacing:.5px}
.sub{color:#64748b;font-size:13px}
.stats{margin-top:10px;font-size:12px;color:#64748b;line-height:1.9}
.stats b{color:#334155;font-weight:600}
article{padding:18px 0;border-bottom:1px solid #f1f5f9}
.t{font-size:17px;font-weight:600;line-height:1.45;margin:6px 0 8px;letter-spacing:.2px}
.meta{font-size:12.5px;color:#64748b;display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.src{font-weight:600;color:#334155}
.authors{font-size:12.5px;color:#475569;margin:2px 0;line-height:1.5}
.affil{font-size:12px;color:#64748b;margin:2px 0 4px;line-height:1.45}
.abs.clamp{display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.abs.clamp.expanded{display:block;-webkit-line-clamp:unset;overflow:visible}
.abs.abs-hidden{display:none}
.abs.abs-hidden.expanded{display:block}
.abs-toggle{display:inline-block;margin:4px 0 6px;padding:3px 9px;border:1px solid #cbd5e1;border-radius:6px;background:#fff;color:#0f766e;font-size:12px;cursor:pointer}
.badge{display:inline-block;padding:1px 7px;border-radius:4px;color:#fff;font-size:11.5px;font-weight:600}
.tier{display:inline-block;padding:1px 6px;border-radius:3px;color:#fff;font-size:11px;font-weight:600}
.takeaway{font-size:15px;color:#0f172a;background:#f0f9ff;border-left:3px solid #38bdf8;
          padding:8px 10px;margin:8px 0 6px;border-radius:0 4px 4px 0}
.points{margin:4px 0 2px;padding-left:18px;font-size:13.5px;color:#475569}
.points li{margin:2px 0}
.abs{font-size:14px;color:#475569;margin:8px 0 6px}
.chips{margin:6px 0 0}
.chip{display:inline-block;background:#f1f5f9;color:#475569;font-size:11.5px;padding:1px 7px;
      border-radius:10px;margin:3px 4px 0 0}
.res{background:#ecfdf5;color:#047857}
a{color:#1d4ed8;text-decoration:none}
.links{font-size:13px;margin-top:7px}
.links a{margin-right:14px}
.rec{font-size:14px;padding:12px 0;border-bottom:1px dashed #e2e8f0}
.rec .src{font-size:12px;color:#64748b}
.rec .rt{font-weight:600;margin:2px 0 4px}
.rec .rs{color:#64748b}
.note{font-size:12.5px;color:#94a3b8;padding:10px 0}
footer{margin-top:26px;font-size:12px;color:#94a3b8;line-height:1.9;border-top:1px solid #e2e8f0;padding-top:14px}
.empty{padding:40px 0;color:#94a3b8;text-align:center}
.news-item{padding:11px 0;border-bottom:1px dashed #e2e8f0}
.news-item .ns{font-size:12px;color:#64748b}
.news-item .nt{font-weight:600;font-size:14.5px;margin:2px 0 3px}
.news-item .nt a{color:#1e293b}
.news-item .nx{font-size:13px;color:#64748b}
.hub-link{display:inline-block;margin-bottom:8px;padding:5px 10px;border:1px solid #cbd5e1;border-radius:14px;font-size:12.5px;color:#334155;background:#fff;text-decoration:none}
.hub-link:hover{border-color:#0f766e;color:#0f766e}
.stat-link{border:none;background:none;padding:0;margin:0;font:inherit;color:#64748b;cursor:pointer;border-bottom:1px dotted #94a3b8}
.stat-link b{color:#334155;font-weight:600}
.stat-link:hover{color:#0f766e;border-color:#0f766e}
.stat-hint{color:#94a3b8;font-size:11.5px;margin-left:4px}
.stat-modal{position:fixed;inset:0;background:rgba(15,23,42,.45);z-index:100;display:flex;align-items:flex-start;justify-content:center;padding:24px 12px;overflow:auto}
.stat-modal[hidden]{display:none}
.stat-box{background:#fff;max-width:760px;width:100%;border-radius:12px;padding:16px 18px;box-shadow:0 10px 30px rgba(0,0,0,.2);max-height:86vh;overflow:auto}
.stat-close{float:right;border:none;background:#f1f5f9;border-radius:50%;width:30px;height:30px;font-size:18px;line-height:28px;cursor:pointer;color:#475569}
.bucket-head{font-size:14px;font-weight:600;color:#0f172a;margin:2px 0 6px}
.bucket-list{list-style:none;padding:0;margin:6px 0 0}
.bucket-list li{padding:9px 0;border-top:1px dashed #e2e8f0;font-size:13.5px;line-height:1.5}
.bucket-list li a{color:#1e293b}
.bucket-list .bm{display:block;font-size:11.5px;color:#94a3b8;margin-top:2px}
.tabs{position:sticky;top:0;z-index:30;display:flex;flex-wrap:wrap;gap:8px;padding:9px 10px;background:#f1f5f9;border:2px solid #cbd5e1;border-radius:10px;margin:8px 0;box-shadow:0 2px 5px rgba(15,23,42,.06)}
.tabs::before{content:"点击切换：";font-size:11.5px;color:#64748b;align-self:center;font-weight:600}
.tab{border:2px solid #cbd5e1;background:#fff;border-radius:16px;padding:7px 15px;font-size:14px;font-weight:650;color:#334155;cursor:pointer;box-shadow:0 1px 2px rgba(15,23,42,.05)}
.tab:hover{border-color:#0f766e;color:#0f766e}
.tab.active{background:#0f766e;color:#fff;border-color:#0f766e;box-shadow:0 3px 8px rgba(15,118,110,.28)}
.panel{display:none} .panel.active{display:block}
.dtabs{display:flex;flex-wrap:wrap;gap:4px;margin:12px 0 6px;background:#e2e8f0;border-radius:12px;padding:4px}
.dtabs::before{content:"领域：";font-size:11.5px;color:#64748b;align-self:center;padding:0 5px;font-weight:600}
.dtb{border:1px solid transparent;background:transparent;border-radius:10px;padding:7px 12px;font-size:13px;font-weight:650;color:#334155;cursor:pointer}
.dtb:hover{background:rgba(255,255,255,.65);color:#0f766e}
.dtb.active{background:#fff;color:#0f766e;border-color:#cbd5e1;box-shadow:0 1px 4px rgba(15,23,42,.16)}
.dpane{display:none} .dpane.active{display:block}
.legend{font-size:12.5px;color:#64748b;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:8px 10px;margin:8px 0}
.legend summary{cursor:pointer;color:#475569}
.preprint-note{color:#64748b;font-size:12.5px;margin:8px 0;padding:6px 9px;background:#f8fafc;border-left:3px solid #64748b;border-radius:0 6px 6px 0}
.supp-list{list-style:none;padding:0;margin:0}
.supp-item{padding:10px 0;border-bottom:1px dashed #e2e8f0}
.supp-title{font-size:14px;line-height:1.5} .supp-title a{color:#1e293b}
.supp-meta{font-size:12px;color:#64748b;margin-top:3px}
.feedback{margin-top:9px;font-size:12.5px;color:#64748b;display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.fb{border:1px solid #e2e8f0;border-radius:12px;padding:2px 10px;text-decoration:none;font-size:12.5px;background:#fff}
.fb.up{color:#047857;border-color:#a7f3d0;background:#ecfdf5}
.fb.down{color:#b91c1c;border-color:#fecaca;background:#fef2f2}
.fb:hover{text-decoration:none;filter:brightness(.97)}
.fb{cursor:pointer;font-family:inherit}
.fb.up.active{background:#047857;color:#fff;border-color:#047857}
.fb.down.active{background:#b91c1c;color:#fff;border-color:#b91c1c}
.fb-status{font-size:11.5px;color:#0f766e;font-weight:600}
.fb-tray{position:fixed;right:14px;bottom:14px;z-index:80;background:#fff;border:1px solid #cbd5e1;border-radius:10px;padding:10px 12px;box-shadow:0 6px 20px rgba(15,23,42,.18);font-size:12.5px;max-width:260px}
.fb-tray-head{margin-bottom:6px;color:#334155}
.fb-tray-actions{display:flex;gap:6px;flex-wrap:wrap}
.fb-tray-btn{border:1px solid #cbd5e1;background:#f8fafc;border-radius:8px;padding:4px 9px;font-size:12px;cursor:pointer;color:#334155}
.fb-tray-btn.primary{background:#0f766e;color:#fff;border-color:#0f766e}
.fb-tray-msg{margin-top:6px;color:#64748b;font-size:11.5px;line-height:1.4}
"""


def _esc(s, n: int | None = None) -> str:
    s = (s or "").strip()
    if n and len(s) > n:
        s = s[:n].rstrip() + "…"
    return html.escape(s)


def _news_importance(it: dict) -> float:
    src = it.get("source") or ""
    score = {"Nature (News)": 6.0, "Science (News)": 6.0, "Retraction Watch": 6.0,
             "STAT News": 4.0, "Endpoints News": 4.0, "ScienceDaily": 3.0,
             "MIT News (Research)": 3.0}.get(src, 2.0)
    if it.get("integrity"):
        score += 8.0
    low = ((it.get("title") or "") + " " + (it.get("summary") or "")).lower()
    for kw, w in (("retraction", 4.0), ("retracted", 4.0), ("research integrity", 3.0),
                  ("misconduct", 3.0), ("correction", 2.0), ("policy", 1.0),
                  ("funding", 1.0), ("crispr", 1.0), ("clinical trial", 1.0)):
        if kw in low:
            score += w
    return score


def _feedback_html(r: dict, day: str = "") -> str:
    key = r.get("doi") or r.get("url") or r.get("title") or ""
    attrs = {
        "fb-key": key,
        "fb-title": r.get("title") or "",
        "fb-source": r.get("journal") or r.get("source") or "",
        "fb-url": r.get("url") or (f"https://doi.org/{r['doi']}" if r.get("doi") else ""),
        "fb-date": r.get("pub_date") or day,
    }
    attr_html = " ".join(f'data-{k}="{_esc(v)}"' for k, v in attrs.items())
    return (f'<div class="feedback" {attr_html}><span>这篇适合我：</span>'
            f'<button type="button" class="fb up" data-fb-verdict="适合">适合</button>'
            f'<button type="button" class="fb down" data-fb-verdict="不适合">不适合</button>'
            f'<span class="fb-status" data-fb-status></span></div>')


def _feedback_ui() -> str:
    return """<div id="fb-tray" class="fb-tray" hidden>
<div class="fb-tray-head"><b>反馈已开启自动提交</b> · 当前选择 <span id="fb-count">0</span> 条</div>
<div class="fb-tray-actions">
<button type="button" id="fb-copy" class="fb-tray-btn">复制反馈</button>
<button type="button" id="fb-clear" class="fb-tray-btn">清空本地记录</button>
</div>
<div id="fb-msg" class="fb-tray-msg"></div>
</div>
<script>(function(){
  var LS='lilab_feedback_buffer_v1';
  var EP='https://api.npoint.io/b3b3139be5cf4868bdb9';
  var store={}; try{store=JSON.parse(localStorage.getItem(LS)||'{}')||{};}catch(e){}
  function save(){try{localStorage.setItem(LS,JSON.stringify(store));}catch(e){}}
  function endpoint(){var m=document.querySelector('meta[name="feedback-endpoint"]');var ep=(window.FEEDBACK_ENDPOINT||(m&&m.content)||'').trim();if(!ep||ep.indexOf('feishu')>=0||ep.indexOf('ntfy')>=0)ep=EP;return ep;}
  function msg(t){var el=document.getElementById('fb-msg');if(el)el.textContent=t||'';}
  function newId(){return Date.now().toString(36)+Math.random().toString(36).slice(2,8);}
  function render(){
    var arr=Object.values(store);
    var tray=document.getElementById('fb-tray'); if(!tray)return;
    tray.hidden=arr.length===0;
    var c=document.getElementById('fb-count'); if(c)c.textContent=arr.length;
    document.querySelectorAll('button.fb').forEach(function(b){
      var box=b.closest('.feedback'); var k=box&&box.dataset.fbKey; var v=b.dataset.fbVerdict;
      var active=!!(store[k]&&store[k].verdict===v);
      b.classList.toggle('active', active);
      b.textContent=(active?'✓ ':'')+v;
    });
    document.querySelectorAll('.feedback').forEach(function(box){
      var k=box.dataset.fbKey; var s=box.querySelector('[data-fb-status]');
      if(s)s.textContent=store[k]?('已选：'+store[k].verdict+'（可调整）'):'';
    });
  }
  function sendBatch(items){
    var ep=endpoint();
    items.forEach(function(it){if(!it.id)it.id=newId();});
    save();
    var attempt=0;
    function attemptSend(){
      fetch(ep,{cache:'no-store'})
        .then(function(r){if(!r.ok)throw new Error('HTTP '+r.status);return r.json();})
        .then(function(doc){
          var map={};
          (doc&&Array.isArray(doc.items)?doc.items:[]).forEach(function(x){if(x&&x.id)map[x.id]=x;});
          items.forEach(function(x){map[x.id]=x;});
          var merged=Object.keys(map).map(function(k){return map[k];});
          return fetch(ep,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({page:'Lilab/ZhangLab学术日报',items:merged})})
            .then(function(r){if(!r.ok)throw new Error('HTTP '+r.status);return r.text();})
            .then(function(){return fetch(ep,{cache:'no-store'});})
            .then(function(r){if(!r.ok)throw new Error('HTTP '+r.status);return r.json();})
            .then(function(doc2){
              var ids={}; (doc2&&Array.isArray(doc2.items)?doc2.items:[]).forEach(function(x){if(x&&x.id)ids[x.id]=1;});
              if(items.some(function(x){return !ids[x.id];})) throw new Error('merge verify failed');
            });
        })
        .then(function(){msg('已提交线上反馈：'+items.length+' 条');})
        .catch(function(e){
          attempt++;
          if(attempt<=4){msg('线上提交重试中...');setTimeout(attemptSend,1200*attempt);}
          else{msg('线上提交失败：'+e.message+'（本地保留，可再次点击重试）');}
        });
    }
    attemptSend();
  }
  function flushAll(){var arr=Object.values(store);if(arr.length)sendBatch(arr);}
  document.addEventListener('click',function(e){
    var b=e.target.closest&&e.target.closest('button.fb'); if(!b)return;
    var box=b.closest('.feedback'); if(!box)return;
    var k=box.dataset.fbKey||''; if(!k)return;
    var v=b.dataset.fbVerdict||'';
    var base={title:box.dataset.fbTitle||'',source:box.dataset.fbSource||'',url:box.dataset.fbUrl||'',date:box.dataset.fbDate||'',ts:new Date().toISOString()};
    if(store[k]&&store[k].verdict===v){
      var old=store[k]; delete store[k];
      sendBatch([Object.assign({},old,{verdict:'取消',action:'取消',ts:new Date().toISOString()})]);
    } else {
      var rec=Object.assign({verdict:v,id:newId()},base,{page:'Lilab/ZhangLab学术日报',action:'选择'});
      store[k]=rec;
      sendBatch([rec]);
    }
    save(); render();
  });
  var cp=document.getElementById('fb-copy');
  if(cp)cp.addEventListener('click',function(){
    var txt=JSON.stringify({page:'Lilab/ZhangLab学术日报',items:Object.values(store)},null,2);
    if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(txt).then(function(){msg('已复制 '+Object.keys(store).length+' 条反馈');});}
    else{msg('浏览器不支持复制，请手动导出');}
  });
  var cl=document.getElementById('fb-clear');
  if(cl)cl.addEventListener('click',function(){store={};save();render();msg('已清空本地缓冲池');});
  window.addEventListener('online',flushAll);
  document.addEventListener('visibilitychange',function(){if(!document.hidden)flushAll();});
  render();
  setTimeout(flushAll,300);
})();</script>"""

def _is_preprint(r: dict) -> bool:
    if r.get("is_preprint"):
        return True
    if (r.get("source") or "").lower() == "arxiv":
        return True
    return "preprint" in (r.get("pub_type") or "").lower()


def render(selected: list, stats: dict, *, day: str | None = None,
           params: str = "", news_items: list | None = None,
           details: dict | None = None, config: dict | None = None) -> str:
    day = day or now_cn().strftime("%Y-%m-%d")
    cfg = config or {}
    news_items = news_items or []
    published_all = [r for r in selected if not _is_preprint(r)]
    preprints_all = [r for r in selected if _is_preprint(r)]
    regular = [it for it in news_items if not it.get("integrity")]
    integrity = [it for it in news_items if it.get("integrity")]
    stat_defs = [
        ("received", "抓取"), ("kept", "入库"), ("selected", "入选"),
        ("dropped_no_anchor", "无锚点"), ("dropped_no_match", "未命中"),
        ("dropped_admission", "未过准入"), ("dropped_insitu", "原位未达标"),
    ]
    if details is not None and not cfg.get("plain_stats"):
        stats_href = cfg.get("stats_href", "stats.html")
        stat_html = " · ".join(
            f'<a class="stat-link" href="{stats_href}#bucket-{k}">{label} <b>{stats.get(k, 0)}</b></a>'
            for k, label in stat_defs)
        stat_html += ' <span class="stat-hint">（点击数字查看文章列表）</span>'
    else:
        stat_html = " · ".join(
            f'{label} <b>{stats.get(k, 0)}</b>' for k, label in stat_defs)
    default_legend = """<details class="legend" id="classification"><summary>分类标准与标签说明</summary>
<b>分栏：</b>已发表论文 = 期刊正式发表的研究型论文；预印本 = arXiv / Europe PMC 预印本（<b>未经同行评审</b>，引用需谨慎）；撤稿与科研诚信 = 撤稿、更正、学术诚信相关条目。<br>
<b>领域：</b>B1 = 翻译调控（核糖体/翻译机器、翻译起始延伸终止、翻译调控、休眠）；B2 = 线粒体翻译（mitoribosome、mt-tRNA、mt-mRNA、线粒体翻译及新奇方向）；B3 = 冷冻电镜（原位结构、计算方法、方法学、硬件）；B4 = 应激翻译调控（热激/氧化应激/ER 应激/UPR/ISR/应激颗粒等与翻译、核糖体交叉）；B5 = 核糖体休眠（hibernation/dormancy、RaiA/YfiA/HPF/RMF/Stm1/Balon/SerZ 等，检索回溯 30 天）。<br>
<b>来源与顶刊：</b>论文展示实际杂志/来源名称，不显示内部评级；仅对配置中的顶级期刊标注“顶刊”，用于重点提示，不代表论文质量结论。预印本单独标记，来源名照常显示。<br>
<b>B3 优先级：</b>P0 原位（1.00）&gt; P0 AI/算法（0.95）&gt; P1 方法（0.70）&gt; P2 硬件（0.20，需能力突破证据）。<br>
<b>标签：</b>原位 = 原位结构；AI/算法 = 计算/算法工具；方法 = 方法学；硬件 = 仪器硬件；翻译相关 = 命中翻译机器规则；物种标签（植物/原核/人源/其他真核）仅用于不漏检和展示。标签只表示筛选属性，不表示论文质量结论。<br>
<b>排除与排序：</b>新闻、社论、评论、综述、通讯、撤稿/更正等非研究型条目不作为学术论文；排序综合来源权重、领域相关性、新颖度和技术价值。预印本单独成栏，并在强相关时保留展示名额。
</details>"""
    legend_html = cfg.get("legend_html") or default_legend
    doc_title = cfg.get("doc_title", "Lilab学术日报")
    heading = cfg.get("heading", "Lilab学术日报")
    show_full_abstract = bool(cfg.get("show_full_abstract"))
    domain_header = cfg.get("domain_header", "核糖体休眠（近30天） · 应激翻译调控 · 翻译调控 · 冷冻电镜 · 线粒体翻译")
    back_href = cfg.get("back_href", "index.html")
    extra_header = cfg.get("extra_header", ' · <a href="weekly.html">科研周报 →</a>')
    archive_href = cfg.get("archive_href", "archive/lilab/index.html")
    feedback_endpoint = cfg.get("feedback_endpoint") or os.environ.get("FEEDBACK_ENDPOINT", "")
    parts = [f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="feedback-endpoint" content="{_esc(feedback_endpoint)}">
<title>{doc_title} {day}</title><style>{CSS}</style></head><body>
<header><a class="hub-link" href="{back_href}">← 返回统一入口</a> · <a class="hub-link" href="{archive_href}">历史归档 →</a><h1>{heading} · {day}</h1>
<div class="sub">{domain_header} · 每日 {len(selected)} 条（已发表 {len(published_all)} · 预印本 {len(preprints_all)}）{extra_header} · <a href="#classification">分类标准</a></div>
<div class="stats">{stat_html}</div>
{legend_html}
</header>"""]

    DOMAINS = cfg.get("domains") or [
        ("B5", "核糖体休眠（30天）"),
        ("B4", "应激翻译调控"),
        ("B1", "翻译调控"),
        ("B3", "冷冻电镜技术"),
        ("B2", "线粒体翻译")]
    DOMAIN_SHORT = cfg.get("domain_short") or {
        "B1": "翻译调控", "B2": "线粒体翻译", "B3": "冷冻电镜",
        "B4": "应激翻译调控", "B5": "核糖体休眠（30天）"}
    badge_map = {**BADGE, **(cfg.get("badge_map") or {})}

    def article_parts(items):
        out = []
        for i, r in enumerate(items, 1):
            label, color = badge_map.get(r.get("priority", ""), ("—", "#94a3b8"))
            tier = str(r.get("tier", "unknown"))
            top_badge = ('<span class="badge" style="background:#b91c1c">顶刊</span> '
                         if tier in ("A1", "A2") else "")
            matched = r.get("matched") or {}
            prio = r.get("priority")
            if prio in matched:
                hits = matched[prio][:5]
            else:
                hits = [x for vals in matched.values() for x in vals][:5]
            chips = "".join(f'<span class="chip">{_esc(h)}</span>' for h in hits)
            if r.get("translation_related"):
                chips += '<span class="chip res">翻译相关</span>'
            if r.get("resolution"):
                chips += f'<span class="chip res">{r["resolution"]:.1f} Å</span>'
            sig = "".join(f'<span class="chip">✓ {_esc(s)}</span>' for s in r.get("signals", []))
            links = [f'<a href="{_esc(r.get("url"))}" target="_blank" rel="noopener">原文</a>']
            if r.get("doi"):
                links.append(f'<a href="https://doi.org/{_esc(r["doi"])}" target="_blank" rel="noopener">DOI</a>')
            abstract = r.get("abstract") or ""
            if show_full_abstract:
                body = ''
                if r.get("takeaway"):
                    body = f'<div class="takeaway">{_esc(r["takeaway"])}</div>'
                    pts = r.get("points") or []
                    if pts:
                        body += '<ul class="points">' + "".join(f"<li>{_esc(p)}</li>" for p in pts) + "</ul>"
                if abstract:
                    body += (f'<div class="abs clamp">{_esc(abstract)}</div>'
                             '<button type="button" class="abs-toggle" data-collapsed="展开全文" data-expanded="收起摘要">展开全文</button>')
                elif not body:
                    body = '<div class="abs">暂无摘要</div>'
            else:
                if r.get("takeaway"):
                    body = f'<div class="takeaway">{_esc(r["takeaway"])}</div>'
                    pts = r.get("points") or []
                    if pts:
                        body += '<ul class="points">' + "".join(f"<li>{_esc(p)}</li>" for p in pts) + "</ul>"
                else:
                    body = ''
                if abstract:
                    body += (f'<div class="abs abs-hidden">{_esc(abstract)}</div>'
                             '<button type="button" class="abs-toggle" data-collapsed="点击展开摘要" data-expanded="收起摘要">点击展开摘要</button>')
                elif not body:
                    body = '<div class="abs">暂无摘要</div>'
            pre_badge = ('<span class="badge" style="background:#475569">预印本</span> '
                         if _is_preprint(r) else "")
            species_chips = "".join(f'<span class="chip">{_esc(s)}</span>'
                                    for s in (r.get("species") or []))
            out.append(f"""<article>
<div class="meta">{pre_badge}{top_badge}<span class="badge" style="background:{color}">{label}</span>{species_chips}
<span class="src">来源：{_esc(r.get('journal') or r.get('source'))}</span><span>{_esc(r.get('pub_date'))}</span>
<span>score {r.get('score', 0):.2f}</span></div>
<div class="t">{i}. {_esc(r.get('title'))}</div>
{(f'<div class="authors">作者：{_esc(r.get("authors"), 320)}</div>' if r.get("authors") else "")}
{(f'<div class="affil">通讯单位：{_esc(r.get("affiliation") or r.get("corresponding_institution"), 240)}</div>' if (r.get("affiliation") or r.get("corresponding_institution")) else "")}
{body}
<div class="chips">{chips}{sig}</div>
<div class="links">{''.join(links)}</div>{_feedback_html(r, day)}</article>""")
        return out

    def domain_panel(group, items_all):
        out = [
            '<div class="dtabs" data-group="' + group + '">' + "".join(
                f'<button type="button" class="dtb{" active" if di == 0 else ""}" data-d="{dkey}">'
                f'{DOMAIN_SHORT[dkey]}</button>'
                for di, (dkey, _) in enumerate(DOMAINS)) + '</div>'
        ]
        for di, (dkey, dlabel) in enumerate(DOMAINS):
            items = [r for r in items_all if (r.get("domain") or DOMAINS[0][0]) == dkey]
            items.sort(key=lambda r: ((r.get("pub_date") or "")[:10],
                                      float(r.get("score") or 0)), reverse=True)
            out.append(f'<div class="dpane{" active" if di == 0 else ""}" data-group="{group}" data-d="{dkey}">')
            out.append(f'<h2>{dlabel}</h2>')
            if items:
                out.extend(article_parts(items))
            else:
                out.append('<div class="note">本领域今日无新入选条目。</div>')
            out.append('</div>')
        return out

    def news_html(it):
        link = (f'<a href="{_esc(it.get("url"))}" target="_blank" rel="noopener">'
                f'{_esc(it.get("title"))}</a>') if it.get("url") else _esc(it.get("title"))
        badge = ('<span class="badge" style="background:#b91c1c">撤稿/科研诚信</span> '
                 if it.get("integrity") else "")
        return (f'<div class="news-item"><div class="ns">{badge}{_esc(it.get("source"))} · '
                f'{_esc((it.get("published_iso") or "")[:10])}</div>'
                f'<div class="nt">{link}</div>'
                f'<div class="nx">{_esc(it.get("summary"), 260)}</div></div>')

    ranked_integrity = sorted(integrity,
                              key=lambda it: (_news_importance(it), it.get("published_iso") or ""),
                              reverse=True)

    tab_defs = [
        ("published", "已发表论文", len(published_all)),
        ("preprints", "预印本", len(preprints_all)),
        ("integrity", "撤稿/科研诚信", len(ranked_integrity)),
    ]

    # 粗筛补漏：通过初筛和分数门槛、但未进入重点展示的文章；不做 AI 分析
    selected_titles = {re.sub(r"\W+", "", (r.get("title") or "").lower())[:120] for r in selected}
    supplement, seen_supp = [], set()
    for item in ((details or {}).get("kept") or []):
        key = re.sub(r"\W+", "", (item.get("title") or "").lower())[:120]
        if not key or key in selected_titles or key in seen_supp:
            continue
        seen_supp.add(key)
        supplement.append(item)
    if supplement:
        tab_defs.append(("supplement", "粗筛补漏", len(supplement)))
    parts.append('<div class="tabs" role="tablist" aria-label="日报分栏">' + "".join(
        f'<button type="button" class="tab{" active" if k == "published" else ""}" '
        f'data-tab="{k}" role="tab" aria-selected="{"true" if k == "published" else "false"}">'
        f'{label} {n}</button>'
        for k, label, n in tab_defs) + '</div>')

    # 1) 已发表论文
    parts.append('<section class="panel active" id="panel-published" role="tabpanel">')
    parts.append('<div class="note">已发表论文：期刊正式发表的研究型论文；新闻、社论、评论、综述、撤稿更正等已排除。</div>')
    if published_all:
        parts.extend(domain_panel("published", published_all))
    else:
        parts.append('<div class="empty">今日无已发表入选条目。</div>')
    parts.append('</section>')

    # 2) 预印本
    parts.append('<section class="panel" id="panel-preprints" role="tabpanel">')
    parts.append('<div class="preprint-note">预印本：arXiv / Europe PMC 预印本，<b>未经同行评审</b>；与已发表论文分开展示，引用请谨慎。</div>')
    if preprints_all:
        parts.extend(domain_panel("preprints", preprints_all))
    else:
        parts.append('<div class="empty">今日无预印本入选条目。</div>')
    parts.append('</section>')

    # 3) 撤稿与科研诚信
    parts.append('<section class="panel" id="panel-integrity" role="tabpanel">')
    parts.append('<h2>撤稿与科研诚信</h2>')
    parts.append('<div class="note">撤稿、更正、科研诚信相关条目单独成栏，与论文分开；按重要性 + 时间排序，直接展示前 5 条。</div>')
    if ranked_integrity:
        parts.extend(news_html(it) for it in ranked_integrity[:5])
        rest_integrity = ranked_integrity[5:]
        if rest_integrity:
            parts.append(
                f'<details style="margin:10px 0"><summary>展开其余 {len(rest_integrity)} 条撤稿/科研诚信新闻</summary>'
                + "".join(news_html(it) for it in rest_integrity) + '</details>')
    else:
        parts.append('<div class="note">今日无撤稿或科研诚信相关新闻。</div>')
    parts.append('</section>')

    if supplement:
        def supp_items(items):
            out = []
            for it in items:
                title = it.get("title") or ""
                url = it.get("url") or ""
                title_html = (f'<a href="{_esc(url)}" target="_blank" rel="noopener">{_esc(title)}</a>'
                              if url else _esc(title))
                authors = it.get("authors") or "—"
                journal = it.get("source") or "—"
                out.append(
                    f'<li class="supp-item"><div class="supp-title">{title_html}</div>'
                    f'<div class="supp-meta">作者：{_esc(authors)} · 杂志：{_esc(journal)}</div>'
                    + (f'<div class="supp-meta">通讯单位：{_esc(it.get("affiliation"), 220)}</div>' if it.get("affiliation") else "")
                    + f'{_feedback_html(it, day)}</li>')
            return "".join(out)

        domain_labels = DOMAIN_SHORT
        parts.append('<section class="panel" id="panel-supplement" role="tabpanel">')
        parts.append('<h2>粗筛补漏</h2>')
        parts.append('<div class="note">以下为通过初筛和分数门槛、但未进入本期重点展示的文章；'
                     '不做 AI 分析，仅显示篇名、作者和杂志名。按栏目和已发表/预印本分开，不混入重点列表。</div>')
        for dom in [dkey for dkey, _ in DOMAINS]:
            dom_items = [x for x in supplement if x.get("domain") == dom]
            parts.append(f'<h3>{domain_labels.get(dom, dom)}</h3>')
            if not dom_items:
                parts.append('<div class="note">本期无未展示条目</div>')
                continue
            pub = [x for x in dom_items if not x.get("is_preprint")]
            pre = [x for x in dom_items if x.get("is_preprint")]
            if pub:
                parts.append(f'<h4>已发表（{len(pub)}）</h4><ul class="supp-list">{supp_items(pub)}</ul>')
            if pre:
                parts.append(f'<h4>预印本（{len(pre)}）</h4><ul class="supp-list">{supp_items(pre)}</ul>')
        parts.append('</section>')

    parts.append("""<script>
document.querySelectorAll('.tab').forEach(function(b){b.addEventListener('click',function(){
  document.querySelectorAll('.tab').forEach(function(x){x.classList.remove('active');x.setAttribute('aria-selected','false');});
  document.querySelectorAll('.panel').forEach(function(x){x.classList.remove('active');});
  b.classList.add('active');b.setAttribute('aria-selected','true');
  var p=document.getElementById('panel-'+b.dataset.tab);if(p)p.classList.add('active');
});});
document.querySelectorAll('.dtb').forEach(function(b){b.addEventListener('click',function(){
  var wrap=b.closest('.dtabs');if(!wrap)return;var group=wrap.dataset.group;
  wrap.querySelectorAll('.dtb').forEach(function(x){x.classList.remove('active');});
  b.classList.add('active');
  document.querySelectorAll('.dpane[data-group="'+group+'"]').forEach(function(x){
    x.classList.toggle('active',x.dataset.d===b.dataset.d);
  });
});});
document.querySelectorAll('.abs-toggle').forEach(function(b){b.addEventListener('click',function(){
  var box=b.previousElementSibling; if(!box)return;
  var open=box.classList.toggle('expanded');
  b.textContent=open?(b.dataset.expanded||'收起摘要'):(b.dataset.collapsed||'展开全文');
});});
</script>""")

    parts.append(_feedback_ui())

    ai_note = ("AI 要点：本次已生成。" if any(r.get("takeaway") for r in selected)
               else "AI 要点：未启用（未设置 AD_LLM_KEY）。")
    parts.append(f"""<footer>
生成时间 {now_cn().strftime('%Y-%m-%d %H:%M')}（北京时间） · 参数 {_esc(params)}<br>
{ai_note} 原位结构门槛：优于 {6.0:.0f} Å，或与翻译机器相关。<br>
准入判据：提出新方法 / 达到新能力边界 / 给出可复用工具，三选一；算法类须有成型应用。
</footer></body></html>""")
    return "".join(parts)


REASON_ZH = {
    "no_anchor": "无 B3 锚点", "no_priority_match": "未命中优先规则",
    "novelty_formulation": "纳米制剂/剂型排除", "novelty_no_evidence": "缺实验/机制证据",
    "review/editorial": "综述/社论", "no_application": "缺应用证据",
}


def _bucket_html(key: str, label: str, items: list) -> str:
    lis = []
    for it in items:
        title = it.get("title") or ""
        url = it.get("url") or ""
        ttl = (f'<a href="{_esc(url)}" target="_blank" rel="noopener">{_esc(title, 180)}</a>'
               if url else _esc(title, 180))
        rsn = REASON_ZH.get(it.get("reason"), it.get("reason") or "")
        bits = [it.get("domain"), it.get("source"), it.get("pub_date"), rsn]
        meta = " · ".join(str(b) for b in bits if b)
        lis.append(f'<li>{ttl}<span class="bm">{_esc(meta)}</span></li>')
    empty = '<div class="note">本类暂无条目。</div>' if not lis else ""
    return (f'<section id="bucket-{key}"><div class="bucket-head">{label} · {len(items)} 篇</div>'
            f'{empty}<ul class="bucket-list">{"".join(lis)}</ul></section>')


def render_stats(details: dict, stats: dict, day: str | None = None) -> str:
    day = day or now_cn().strftime("%Y-%m-%d")
    stat_defs = [
        ("received", "抓取"), ("kept", "入库"), ("selected", "入选"),
        ("dropped_no_anchor", "无锚点"), ("dropped_no_match", "未命中"),
        ("dropped_admission", "未过准入"), ("dropped_insitu", "原位未达标"),
    ]
    nav = " · ".join(f'<a href="#bucket-{k}">{label}</a>' for k, label in stat_defs)
    secs = "".join(_bucket_html(k, label, details.get(k) or []) for k, label in stat_defs)
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Lilab学术日报统计明细 · {day}</title><style>{CSS}</style></head><body>
<header><a class="hub-link" href="index.html">← 返回统一入口</a><h1>Lilab学术日报统计明细 · {day}</h1>
<div class="sub"><a href="latest.html">← 返回日报</a> · 点击分类可跳转到对应文章列表</div>
<div class="stats">{nav}</div></header>
{secs}
<footer>统计明细页 · 生成时间 {now_cn().strftime('%Y-%m-%d %H:%M')}（北京时间）</footer>
</body></html>"""


def write_stats(details: dict, stats: dict, day: str | None = None) -> str:
    day = day or now_cn().strftime("%Y-%m-%d")
    path = OUT / "stats.html"
    path.write_text(render_stats(details, stats, day), encoding="utf-8")
    return str(path)


def write_html(content: str, day: str | None = None) -> str:
    day = day or now_cn().strftime("%Y-%m-%d")
    path = OUT / f"{day}.html"
    path.write_text(content, encoding="utf-8")
    (OUT / "latest.html").write_text(content, encoding="utf-8")
    return str(path)


def write_json(selected: list, stats: dict, *, day: str | None = None,
               news_items: list | None = None) -> str:
    day = day or now_cn().strftime("%Y-%m-%d")
    payload = {"day": day, "stats": stats,
               "items": [{k: v for k, v in r.items() if k != "matched"} for r in selected],
               "news": news_items or []}
    path = OUT / f"{day}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return str(path)
