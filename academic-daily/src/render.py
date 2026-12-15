"""渲染层：生成单文件 HTML（手机可读，无外部依赖）。"""
from __future__ import annotations

import html
import json
from datetime import datetime

from .common import OUT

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
"""


def _esc(s, n: int | None = None) -> str:
    s = (s or "").strip()
    if n and len(s) > n:
        s = s[:n].rstrip() + "…"
    return html.escape(s)


def render(selected: list, stats: dict, *, day: str | None = None,
           params: str = "", news_items: list | None = None) -> str:
    day = day or datetime.now().strftime("%Y-%m-%d")
    news_items = news_items or []
    parts = [f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>学术日报 {day}</title><style>{CSS}</style></head><body>
<header><h1>学术日报 · {day}</h1>
<div class="sub">B1 翻译调控 · B2 线粒体翻译 · B3 冷冻电镜 · 每日 {stats.get('selected', 0)} 条 · <a href="weekly.html">科研周报 →</a></div>
<div class="stats">抓取 <b>{stats.get('received', 0)}</b> ·
入库 <b>{stats.get('kept', 0)}</b> ·
入选 <b>{stats.get('selected', 0)}</b> ·
无锚点 <b>{stats.get('dropped_no_anchor', 0)}</b> ·
未命中 <b>{stats.get('dropped_no_match', 0)}</b> ·
未过准入 <b>{stats.get('dropped_admission', 0)}</b> ·
原位未达标 <b>{stats.get('dropped_insitu', 0)}</b></div>
</header>"""]

    if not selected:
        parts.append('<div class="empty">今日无入选条目（抓取 0 条或全部未过准入）。</div>')

    DOMAINS = [("B1", "B1 · 翻译调控（翻译因子 / 休眠新因子 / 结构）"),
               ("B2", "B2 · 线粒体（核糖体 / 线粒体翻译 + 新奇方向）"),
               ("B3", "B3 · 冷冻电镜技术（原位与算法优先）")]
    for dkey, dlabel in DOMAINS:
        items = [r for r in selected if (r.get("domain") or "B3") == dkey]
        parts.append(f'<h2>{dlabel}</h2>')
        if not items:
            parts.append('<div class="note">本领域今日无新入选条目。</div>')
            continue
        for i, r in enumerate(items, 1):
            label, color = BADGE.get(r.get("priority", ""), ("—", "#94a3b8"))
            tier = str(r.get("tier", "unknown"))
            tcolor = TIER_COLOR.get(tier, "#94a3b8")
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

            if r.get("takeaway"):
                body = f'<div class="takeaway">{_esc(r["takeaway"])}</div>'
                pts = r.get("points") or []
                if pts:
                    body += '<ul class="points">' + "".join(f"<li>{_esc(p)}</li>" for p in pts) + "</ul>"
            else:
                body = f'<div class="abs">{_esc(r.get("abstract"), 340)}</div>'

            parts.append(f"""<article>
<div class="meta"><span class="badge" style="background:{color}">{label}</span>
<span class="tier" style="background:{tcolor}">{_esc(tier)}</span>
<span>{_esc(r.get('journal') or r.get('source'))}</span><span>{_esc(r.get('pub_date'))}</span>
<span>score {r.get('score', 0):.2f}</span></div>
<div class="t">{i}. {_esc(r.get('title'))}</div>
{body}
<div class="chips">{chips}{sig}</div>
<div class="links">{''.join(links)}</div></article>""")

    parts.append('<h2>科研新闻与行业动态（非论文条目）</h2>')
    if not news_items:
        parts.append('<div class="note">今日无匹配的科研新闻。</div>')
    else:
        for it in news_items:
            link = (f'<a href="{_esc(it.get("url"))}" target="_blank" rel="noopener">'
                    f'{_esc(it.get("title"))}</a>') if it.get("url") else _esc(it.get("title"))
            parts.append(f'<div class="news-item"><div class="ns">{_esc(it.get("source"))} · '
                         f'{_esc((it.get("published_iso") or "")[:10])}</div>'
                         f'<div class="nt">{link}</div>'
                         f'<div class="nx">{_esc(it.get("summary"), 260)}</div></div>')

    ai_note = ("AI 要点：本次已生成。" if any(r.get("takeaway") for r in selected)
               else "AI 要点：未启用（未设置 AD_LLM_KEY）。")
    parts.append(f"""<footer>
生成时间 {datetime.now().strftime('%Y-%m-%d %H:%M')} · 参数 {_esc(params)}<br>
{ai_note} 原位结构门槛：优于 {6.0:.0f} Å，或与翻译机器相关。<br>
准入判据：提出新方法 / 达到新能力边界 / 给出可复用工具，三选一；算法类须有成型应用。
</footer></body></html>""")
    return "".join(parts)


def write_html(content: str, day: str | None = None) -> str:
    day = day or datetime.now().strftime("%Y-%m-%d")
    path = OUT / f"{day}.html"
    path.write_text(content, encoding="utf-8")
    (OUT / "latest.html").write_text(content, encoding="utf-8")
    return str(path)


def write_json(selected: list, stats: dict, *, day: str | None = None,
               news_items: list | None = None) -> str:
    day = day or datetime.now().strftime("%Y-%m-%d")
    payload = {"day": day, "stats": stats,
               "items": [{k: v for k, v in r.items() if k != "matched"} for r in selected],
               "news": news_items or []}
    path = OUT / f"{day}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return str(path)
