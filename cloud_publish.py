"""把仓库内 event-watch / academic-daily 的输出发布到 GitHub Pages 目录（a/、b/），
并生成每日/每周归档页和根目录 archive.html 归档索引。
"""
from __future__ import annotations

import json
import re
import shutil
from datetime import datetime
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
CN = ZoneInfo("Asia/Shanghai")


def _today() -> str:
    return datetime.now(CN).strftime("%Y-%m-%d")


def _footer_link(html: str, href: str) -> str:
    link = f'<p style="font-size:13px;margin:16px 0"><a href="{href}">历史归档 →</a></p>'
    return html.replace("</body>", link + "</body>") if "</body>" in html else html + link


def publish_a() -> None:
    a_out = ROOT / "event-watch" / "data" / "out"
    idx_path = a_out / "index.html"
    if not idx_path.exists():
        return
    (ROOT / "a" / "events").mkdir(parents=True, exist_ok=True)
    (ROOT / "a" / "follows").mkdir(parents=True, exist_ok=True)
    (ROOT / "a" / "topics").mkdir(parents=True, exist_ok=True)
    world = a_out / "world.svg"
    if world.exists():
        shutil.copy2(world, ROOT / "a" / "world.svg")
    idx = idx_path.read_text(encoding="utf-8")
    (ROOT / "a" / "index.html").write_text(_footer_link(idx, "../archive.html"), encoding="utf-8")
    for sub in ("events", "follows"):
        for m in set(re.findall(rf'href="({sub}/[0-9a-fA-F]+\.html)"', idx)):
            src = a_out / m
            if src.exists():
                dst = ROOT / "a" / m
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
    # 专题详情页（全部发布，链接到 topics/<id>.html）
    for p in sorted((a_out / "topics").glob("*.html")):
        dst = ROOT / "a" / "topics" / p.name
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(_footer_link(p.read_text(encoding="utf-8"), "../../archive.html"), encoding="utf-8")

    # 所有关注页（含已取消/历史页）都纳入发布，避免取消后旧按钮页残留
    for p in sorted((a_out / "follows").glob("*.html")):
        dst = ROOT / "a" / "follows" / p.name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dst)

    # A 每日归档：a/archive/YYYY-MM-DD.html（修正相对路径）
    day = _today()
    arch_dir = ROOT / "a" / "archive"
    arch_dir.mkdir(parents=True, exist_ok=True)
    arch = (idx.replace('href="events/', 'href="../events/')
               .replace('href="follows/', 'href="../follows/')
               .replace('href="topics/', 'href="../topics/')
               .replace('href="world.svg"', 'href="../world.svg"'))
    (arch_dir / f"{day}.html").write_text(_footer_link(arch, "../../archive.html"), encoding="utf-8")
    print("A published + archive", day)


def publish_b_daily() -> None:
    b_out = ROOT / "academic-daily" / "data" / "out"
    dated = sorted(p for p in b_out.glob("*.html") if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.html", p.name))
    if not dated:
        return
    day = dated[-1].stem
    raw = dated[-1].read_text(encoding="utf-8")
    (ROOT / "b").mkdir(parents=True, exist_ok=True)
    (ROOT / "b" / "latest.html").write_text(_footer_link(raw, "../archive.html"), encoding="utf-8")
    stats_src = b_out / "stats.html"
    if stats_src.exists():
        stats_raw = stats_src.read_text(encoding="utf-8")
        (ROOT / "b" / "stats.html").write_text(_footer_link(stats_raw, "../archive.html"), encoding="utf-8")
    arch_dir = ROOT / "b" / "archive" / "daily"
    arch_dir.mkdir(parents=True, exist_ok=True)
    if stats_src.exists():
        arch_stats = (stats_raw.replace('href="latest.html"', f'href="{day}.html"')
                         .replace('href="stats.html', f'href="stats-{day}.html"')
                         .replace('href="index.html"', 'href="../../index.html"'))
        (arch_dir / f"stats-{day}.html").write_text(_footer_link(arch_stats, "../../../archive.html"), encoding="utf-8")
    arch_daily = (raw.replace('href="stats.html#', f'href="stats-{day}.html#')
                     .replace('href="weekly.html"', 'href="../../weekly.html"')
                     .replace('href="index.html"', 'href="../../index.html"'))
    (arch_dir / f"{day}.html").write_text(_footer_link(arch_daily, "../../../archive.html"), encoding="utf-8")
    print("B daily published + archive", day)


def publish_weekly() -> None:
    b_out = ROOT / "academic-daily" / "data" / "out"
    src = b_out / "weekly.html"
    if not src.exists():
        return
    raw = src.read_text(encoding="utf-8")
    (ROOT / "b").mkdir(parents=True, exist_ok=True)
    (ROOT / "b" / "weekly.html").write_text(_footer_link(raw, "../archive.html"), encoding="utf-8")
    day = _today()
    arch_dir = ROOT / "b" / "archive" / "weekly"
    arch_dir.mkdir(parents=True, exist_ok=True)
    arch_weekly = raw.replace('href="index.html"', 'href="../../index.html"')
    (arch_dir / f"weekly-{day}.html").write_text(_footer_link(arch_weekly, "../../../archive.html"), encoding="utf-8")
    print("B weekly published + archive", day)


def _collect_archives() -> dict:
    a_dir = ROOT / "a" / "archive"
    b_dir = ROOT / "b" / "archive" / "daily"
    w_dir = ROOT / "b" / "archive" / "weekly"
    a_days = {p.stem for p in a_dir.glob("????-??-??.html")} if a_dir.exists() else set()
    b_days = {p.stem for p in b_dir.glob("????-??-??.html")} if b_dir.exists() else set()
    b_stats = {p.stem[len("stats-"):] for p in b_dir.glob("stats-????-??-??.html")} \
        if b_dir.exists() else set()
    weekly = []
    if w_dir.exists():
        for p in sorted(w_dir.glob("weekly-????-??-??.html")):
            pub = p.name[len("weekly-"):-len(".html")]
            weekly.append({"pub": pub, "file": p.name, "period": _weekly_period(p) or pub})
    weekly.sort(key=lambda x: x["pub"], reverse=True)
    return {"a_days": a_days, "b_days": b_days, "b_stats": b_stats, "weekly": weekly}


def _day_links(day: str, data: dict, prefix: str = "") -> str:
    links = []
    if day in data["a_days"]:
        links.append(f'<a href="{prefix}a/archive/{day}.html">事件观察台日报</a>')
    if day in data["b_days"]:
        links.append(f'<a href="{prefix}b/archive/daily/{day}.html">学术日报</a>')
    if day in data["b_stats"]:
        links.append(f'<a href="{prefix}b/archive/daily/stats-{day}.html">学术日报统计明细</a>')
    return " · ".join(links) or '<span class="muted">无记录</span>'


def _archive_shell(title: str, body: str) -> str:
    css = """
body{margin:0 auto;padding:0 16px 48px;font:16px/1.7 -apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans SC",sans-serif;color:#1e293b;background:#f8fafc;max-width:840px}
header{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:18px 20px;margin:20px 0 14px}
h1{font-size:23px;margin:0 0 6px} .sub{color:#64748b;font-size:13px}
section{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:14px 18px;margin:14px 0}
h2{font-size:17px;margin:0 0 6px} h3{font-size:14px;margin:12px 0 4px;color:#334155}
ul{margin:0;padding-left:20px} li{padding:4px 0} a{color:#0f766e;text-decoration:none} a:hover{text-decoration:underline}
.nav{font-size:13.5px;margin-top:8px} .nav a{margin-right:12px}
.date{font-weight:600;color:#0f172a} .muted{color:#94a3b8;font-size:12.5px}
details{margin:8px 0;padding:6px 10px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px}
summary{cursor:pointer;color:#475569;font-size:13px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px;margin:14px 0}
.card{display:block;background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:16px;color:inherit}
.card:hover{border-color:#0f766e;text-decoration:none}
.card h2{margin:0 0 4px;color:#0f766e}
.card .cm{font-size:12.5px;color:#64748b}
"""
    return (f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)}</title>'
            f'<style>{css}</style></head><body>{body}</body></html>')


def build_archive_index() -> None:
    data = _collect_archives()
    a_days, b_days, b_stats, weekly = data["a_days"], data["b_days"], data["b_stats"], data["weekly"]
    now = _today()
    month = now[:7]

    cards = f"""<div class="cards">
<a class="card" href="a/archive/index.html"><h2>事件观察台</h2><div class="cm">每日热点 / 关注事件 / AI 分析<br>{len(a_days)} 天归档</div></a>
<a class="card" href="b/archive/daily/index.html"><h2>学术日报</h2><div class="cm">每日论文与统计明细<br>{len(b_days)} 天归档</div></a>
<a class="card" href="b/archive/weekly/index.html"><h2>科研周报</h2><div class="cm">每周大事件与必读篇目<br>{len(weekly)} 期归档</div></a>
</div>"""
    main_body = f"""<header><h1>历史归档</h1>
<div class="sub">按项目分栏：事件观察台 / 学术日报 / 科研周报；每个项目独立按 年 → 月 → 日 浏览。</div>
<div class="nav"><a href="a/index.html">事件观察台</a><a href="b/index.html">学术日报 / 科研周报</a></div></header>
{cards}
<section><h2>归档浏览规则</h2><div class="muted">点击项目进入自己的归档；项目首页展示当前月最近 10 天（更早的当月日期可展开），过去月份和年份通过年/月记录逐层进入。所有归档文件均保留。</div></section>"""
    (ROOT / "archive.html").write_text(
        _archive_shell("历史归档 · 事件观察台 / 学术日报 / 科研周报", main_body), encoding="utf-8")

    def build_project(title: str, dir_path: Path, dates: set, kind: str,
                      home_link: str, root_link: str, weekly_items: list | None = None) -> None:
        dir_path.mkdir(parents=True, exist_ok=True)
        weekly_items = weekly_items or []
        dates = set(dates)
        years = sorted({d[:4] for d in dates}, reverse=True)
        months = sorted({d[:7] for d in dates}, reverse=True)

        def entry_li(d: str) -> str:
            if kind == "a":
                body = f'<a href="{d}.html">事件观察台日报 · {d}</a>'
            elif kind == "bdaily":
                body = f'<a href="{d}.html">学术日报 · {d}</a>'
                if d in b_stats:
                    body += f' · <a href="stats-{d}.html">统计明细</a>'
            else:
                ws = [w for w in weekly_items if w["pub"] == d]
                body = " · ".join(
                    f'<a href="{escape(w["file"])}">{escape(w["period"])}</a>'
                    f'<span class="muted"> · 发布 {w["pub"]}</span>' for w in ws) or "无记录"
            return f'<li><span class="date">{d}</span> · {body}</li>'

        cur_dates = sorted([d for d in dates if d.startswith(month)], reverse=True)
        if kind in ("a", "bdaily"):
            recent, older = cur_dates[:10], cur_dates[10:]
            cur_html = f'<ul>{"".join(entry_li(d) for d in recent) or "<li class=muted>本月暂无归档</li>"}</ul>'
            if older:
                cur_html += (f'<details><summary>展开更早的 {len(older)} 天</summary>'
                             f'<ul>{"".join(entry_li(d) for d in older)}</ul></details>')
        else:
            cur_html = f'<ul>{"".join(entry_li(d) for d in cur_dates) or "<li class=muted>本月暂无周报</li>"}</ul>'

        year_rows = "".join(
            f'<li><a href="{y}.html">{y} 年</a> <span class="muted">· {len([m for m in months if m.startswith(y + "-")])} 个月</span></li>'
            for y in years) or '<li class="muted">暂无归档</li>'
        month_link = (f' <span class="muted">· <a href="{month}.html">查看本月完整记录</a></span>'
                      if month in months else "")
        index_body = (
            f'<header><h1>{title} · 归档</h1>'
            f'<div class="sub"><a href="{home_link}">← 返回当前{title}</a> · '
            f'<a href="{root_link}">← 返回归档总入口</a></div></header>'
            f'<section><h2>当前月 · {month}</h2>{month_link}{cur_html}</section>'
            f'<section><h2>年记录</h2><div class="muted">点击年份进入月记录，再点击月份查看每日/每周记录。</div>'
            f'<ul>{year_rows}</ul></section>')
        (dir_path / "index.html").write_text(_archive_shell(f"{title} · 归档", index_body), encoding="utf-8")

        for y in years:
            ym = [m for m in months if m.startswith(y + "-")]
            rows = "".join(f'<li><a href="{m}.html">{m}</a></li>' for m in ym)
            body = (f'<header><h1>{title} · {y} 年</h1>'
                    f'<div class="sub"><a href="index.html">← 返回{title}归档</a> · '
                    f'<a href="{root_link}">归档总入口</a></div></header>'
                    f'<section><h2>月记录</h2><ul>{rows or "<li class=muted>暂无</li>"}</ul></section>')
            (dir_path / f"{y}.html").write_text(_archive_shell(f"{title} · {y} 年归档", body), encoding="utf-8")

        for m in months:
            y = m[:4]
            md = sorted([d for d in dates if d.startswith(m)], reverse=True)
            rows = "".join(entry_li(d) for d in md) or '<li class="muted">本月暂无归档</li>'
            label = "每日记录" if kind != "weekly" else "每周记录"
            body = (f'<header><h1>{title} · {m}</h1>'
                    f'<div class="sub"><a href="index.html">← 返回{title}归档</a> · '
                    f'<a href="{y}.html">{y} 年</a> · <a href="{root_link}">归档总入口</a></div></header>'
                    f'<section><h2>{label}</h2><ul>{rows}</ul></section>')
            (dir_path / f"{m}.html").write_text(_archive_shell(f"{title} · {m} 归档", body), encoding="utf-8")

    build_project("事件观察台", ROOT / "a" / "archive", a_days, "a",
                  "../index.html", "../../archive.html")
    build_project("学术日报", ROOT / "b" / "archive" / "daily", b_days, "bdaily",
                  "../../index.html", "../../../archive.html")
    build_project("科研周报", ROOT / "b" / "archive" / "weekly", {w["pub"] for w in weekly}, "weekly",
                  "../../weekly.html", "../../../archive.html", weekly_items=weekly)
    print(f"archive trees: A={len(a_days)} B={len(b_days)} W={len(weekly)}")


def _weekly_period(path: Path) -> str:
    try:
        txt = path.read_text(encoding="utf-8")
    except Exception:  # noqa: BLE001
        return ""
    m = re.search(r'<div class="sub">\s*([^<·]+?)\s*·', txt)
    if m:
        return m.group(1).strip()
    m = re.search(r"\d{4}-\d{2}-\d{2}\s*~\s*\d{4}-\d{2}-\d{2}", txt)
    return m.group(0) if m else ""


def build_b_hub() -> None:
    daily_dir = ROOT / "b" / "archive" / "daily"
    weekly_dir = ROOT / "b" / "archive" / "weekly"
    daily_days = sorted((p.stem for p in daily_dir.glob("????-??-??.html")), reverse=True) \
        if daily_dir.exists() else []
    weekly_files = sorted(weekly_dir.glob("weekly-????-??-??.html"), reverse=True) \
        if weekly_dir.exists() else []

    daily_rows, weekly_rows = [], []
    for d in daily_days:
        stats = f' · <a href="archive/daily/stats-{d}.html">统计明细</a>' \
            if (daily_dir / f"stats-{d}.html").exists() else ""
        daily_rows.append(
            f'<li><span class="ed">有效日期：{d}</span>'
            f'<a href="archive/daily/{d}.html">查看学术日报</a>{stats}</li>')
    for p in weekly_files:
        d = p.name[len("weekly-"):-len(".html")]
        period = _weekly_period(p) or d
        weekly_rows.append(
            f'<li><span class="ed">覆盖周期：{escape(period)}</span>'
            f'<a href="archive/weekly/{p.name}">查看科研周报</a>'
            f'<span class="pub">发布：{d}</span></li>')

    latest_daily = daily_days[0] if daily_days else ""
    latest_weekly_period = _weekly_period(weekly_files[0]) if weekly_files else ""
    daily_meta = f'最新一期 · 有效日期：{latest_daily}' if latest_daily else '暂无日报归档'
    weekly_meta = f'最新一期 · 覆盖周期：{escape(latest_weekly_period)}' if weekly_files else '暂无周报归档'

    html = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>学术日报 · 科研周报</title>
<style>
:root{{--ink:#1e293b;--muted:#64748b;--line:#e2e8f0;--accent:#0f766e}}
*{{box-sizing:border-box}}
body{{margin:0 auto;padding:0 16px 52px;font:16px/1.7 -apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans SC",sans-serif;color:var(--ink);background:#f8fafc;max-width:920px}}
header{{background:#fff;border:1px solid var(--line);border-radius:12px;padding:18px 18px 14px;margin:18px 0 10px}}
h1{{font-size:23px;margin:0 0 6px}} .sub{{font-size:13px;color:var(--muted)}}
.links{{font-size:13px;margin-top:8px}} .links a{{margin-right:12px}}
a{{color:#0f766e;text-decoration:none}} a:hover{{text-decoration:underline}}
.tabs{{position:sticky;top:0;z-index:20;display:flex;gap:8px;padding:8px 0;background:rgba(248,250,252,.97);border-bottom:1px solid var(--line)}}
.tab{{padding:6px 16px;border:1px solid var(--line);border-radius:16px;background:#fff;font-size:14px;cursor:pointer;color:#334155}}
.tab.active{{background:var(--accent);color:#fff;border-color:var(--accent)}}
.panel{{display:none}} .panel.active{{display:block}}
.meta-row{{display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px;font-size:13px;color:var(--muted);padding:12px 0 6px}}
iframe{{display:block;width:100%;height:76vh;min-height:600px;border:1px solid var(--line);border-radius:10px;background:#fff}}
h2{{font-size:17px;margin:22px 0 6px}} .note{{font-size:12.5px;color:#94a3b8;margin-bottom:6px}}
ul.history{{list-style:none;padding:0;margin:0;background:#fff;border:1px solid var(--line);border-radius:10px}}
ul.history li{{display:flex;flex-wrap:wrap;gap:8px 14px;align-items:baseline;padding:10px 12px;border-top:1px dashed #e2e8f0;font-size:13.5px}}
ul.history li:first-child{{border-top:none}}
.ed{{font-weight:600;color:#0f172a}} .pub{{color:#94a3b8;font-size:12px}}
@media(max-width:480px){{h1{{font-size:20px}} iframe{{height:72vh;min-height:520px}}}}
</style></head><body>
<header><h1>学术日报 · 科研周报</h1>
<div class="sub">B 项目统一入口 · 可切换学术日报与科研周报 · 历史记录标注有效日期/覆盖周期</div>
<div class="links"><a href="../archive.html">历史归档索引</a><a href="news.html">科研新闻检索</a><a href="../a/index.html">事件观察台</a><a href="latest.html" target="_blank">打开最新日报</a><a href="weekly.html" target="_blank">打开最新周报</a></div></header>
<div class="tabs" role="tablist" aria-label="B 项目日报与周报切换">
<button class="tab active" data-tab="daily" role="tab" aria-selected="true">学术日报</button>
<button class="tab" data-tab="weekly" role="tab" aria-selected="false">科研周报</button>
</div>
<section class="panel active" id="panel-daily" role="tabpanel">
<div class="meta-row"><span>{escape(daily_meta)}</span><a href="latest.html" target="_blank">在新页面打开日报 ↗</a></div>
<iframe src="latest.html" title="学术日报"></iframe>
<h2>历史推送记录 · 学术日报</h2>
<div class="note">按每日归档生成；每条标注该期有效日期。</div>
<ul class="history">{''.join(daily_rows) or '<li>暂无归档</li>'}</ul>
</section>
<section class="panel" id="panel-weekly" role="tabpanel">
<div class="meta-row"><span>{weekly_meta}</span><a href="weekly.html" target="_blank">在新页面打开周报 ↗</a></div>
<iframe src="weekly.html" title="科研周报"></iframe>
<h2>历史推送记录 · 科研周报</h2>
<div class="note">按每周归档生成；每条标注该期覆盖的有效周期。</div>
<ul class="history">{''.join(weekly_rows) or '<li>暂无归档</li>'}</ul>
</section>
<script>
(function(){{
  var tabs=document.querySelectorAll('.tab');
  function show(id){{
    tabs.forEach(function(b){{var on=b.dataset.tab===id;b.classList.toggle('active',on);b.setAttribute('aria-selected',on?'true':'false');}});
    document.querySelectorAll('.panel').forEach(function(p){{p.classList.toggle('active',p.id==='panel-'+id);}});
  }}
  tabs.forEach(function(b){{b.addEventListener('click',function(){{show(b.dataset.tab);}});}});
}})();
</script></body></html>"""
    (ROOT / "b").mkdir(parents=True, exist_ok=True)
    (ROOT / "b" / "index.html").write_text(html, encoding="utf-8")
    print("B hub: b/index.html")


def build_b_news() -> None:
    """汇总 B 日报 JSON 中的科研新闻，生成可检索归档页 b/news.html。"""
    src_dir = ROOT / "academic-daily" / "data" / "out"
    items, seen = [], set()
    if src_dir.exists():
        for p in sorted(src_dir.glob("????-??-??.json")):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                continue
            day = d.get("day") or p.stem
            for it in (d.get("news") or []):
                if not isinstance(it, dict):
                    continue
                key = it.get("url") or (it.get("title") or "").lower()
                if not key or key in seen:
                    continue
                seen.add(key)
                x = dict(it)
                x["day"] = day
                items.append(x)
    items.sort(key=lambda x: (x.get("published_iso") or x.get("day") or ""), reverse=True)
    items = items[:500]
    rows = []
    for it in items:
        title = escape(it.get("title") or "")
        url = it.get("url") or ""
        source = escape(it.get("source") or "")
        date = escape((it.get("published_iso") or it.get("day") or "")[:10])
        summary = escape((it.get("summary") or "")[:300])
        integrity = bool(it.get("integrity"))
        if not integrity:
            low = (it.get("title") or "").lower()
            integrity = any(k in low for k in (
                "retraction", "retracted", "retract ", "corrigendum", "erratum", "author correction",
                "research integrity", "scientific misconduct", "paper mill", "fabricated", "falsified"))
        badge = '<span class="badge">撤稿/科研诚信</span>' if integrity else ""
        link = (f'<a href="{escape(url)}" target="_blank" rel="noopener">{title}</a>'
                if url else title)
        rows.append(
            f'<div class="news-item" data-kind="{"integrity" if integrity else "other"}" '
            f'data-search="{escape((it.get("title") or "") + " " + (it.get("source") or "") + " " + (it.get("summary") or ""))}">'
            f'<div class="ns">{badge}{source} · {date}</div>'
            f'<div class="nt">{link}</div><div class="nx">{summary}</div></div>')
    body = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>科研新闻检索 · 学术日报</title>
<style>
:root{{--ink:#1e293b;--muted:#64748b;--line:#e2e8f0;--accent:#0f766e}}
*{{box-sizing:border-box}}
body{{margin:0 auto;padding:0 16px 48px;font:16px/1.7 -apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans SC",sans-serif;color:var(--ink);background:#f8fafc;max-width:920px}}
header{{background:#fff;border:1px solid var(--line);border-radius:12px;padding:18px;margin:18px 0 10px}}
h1{{font-size:22px;margin:0 0 6px}} .sub{{font-size:13px;color:var(--muted)}}
.nav a{{color:var(--accent);text-decoration:none;margin-right:14px;font-size:13.5px}}
.tools{{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:12px 0}}
input#q{{flex:1;min-width:200px;padding:8px 10px;border:1px solid var(--line);border-radius:8px;font:14px inherit}}
button.f{{border:1px solid var(--line);background:#fff;border-radius:14px;padding:5px 12px;font-size:13px;cursor:pointer;color:#334155}}
button.f.active{{background:var(--accent);color:#fff;border-color:var(--accent)}}
#count{{font-size:12.5px;color:var(--muted)}}
.news-item{{background:#fff;border:1px solid var(--line);border-radius:10px;padding:12px 14px;margin:8px 0}}
.ns{{font-size:12px;color:var(--muted)}} .nt{{font-size:15px;font-weight:600;margin:3px 0}} .nt a{{color:#1e293b}}
.nx{{font-size:13px;color:#475569}}
.badge{{display:inline-block;background:#b91c1c;color:#fff;border-radius:4px;padding:1px 6px;font-size:11px;margin-right:6px}}
.empty{{color:var(--muted);font-size:14px;padding:20px}}
</style></head><body>
<header><h1>科研新闻检索</h1>
<div class="sub">汇总学术日报中的科研新闻（Nature / Science / Retraction Watch 等）；可按关键词筛选，撤稿与科研诚信单独标记。</div>
<div class="nav"><a href="index.html">← 学术日报统一入口</a><a href="latest.html">最新日报</a><a href="../archive.html">历史归档</a></div></header>
<div class="tools"><input id="q" placeholder="搜索标题、来源、摘要…">
<button class="f active" data-kind="all">全部</button>
<button class="f" data-kind="integrity">撤稿/科研诚信</button>
<button class="f" data-kind="other">其他</button><span id="count"></span></div>
<div id="list">{''.join(rows) or '<div class="empty">暂无新闻归档。</div>'}</div>
<script>
(function(){{var q=document.getElementById('q'),kind='all';
function apply(){{var rows=document.querySelectorAll('.news-item'),s=(q.value||'').toLowerCase(),n=0;
rows.forEach(function(el){{var ok=(kind==='all'||el.dataset.kind===kind)&&el.dataset.search.toLowerCase().indexOf(s)>=0;el.style.display=ok?'':'none';if(ok)n++;}});
document.getElementById('count').textContent='显示 '+n+' 条';}}
q.addEventListener('input',apply);
document.querySelectorAll('button.f').forEach(function(b){{b.addEventListener('click',function(){{kind=b.dataset.kind;document.querySelectorAll('button.f').forEach(function(x){{x.classList.toggle('active',x===b);}});apply();}});}});
apply();}})();
</script></body></html>"""
    (ROOT / "b").mkdir(parents=True, exist_ok=True)
    (ROOT / "b" / "news.html").write_text(body, encoding="utf-8")
    print(f"B news index: {len(items)} items")


def main() -> None:
    publish_a()
    publish_b_daily()
    publish_weekly()
    build_archive_index()
    build_b_hub()
    build_b_news()


if __name__ == "__main__":
    main()
