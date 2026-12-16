"""把仓库内 event-watch / academic-daily 的输出发布到 GitHub Pages 目录（a/、b/），
并生成每日/每周归档页和根目录 archive.html 归档索引。
"""
from __future__ import annotations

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
"""
    return (f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)}</title>'
            f'<style>{css}</style></head><body>{body}</body></html>')


def build_archive_index() -> None:
    data = _collect_archives()
    a_days, b_days, weekly = data["a_days"], data["b_days"], data["weekly"]
    now = _today()
    year, month = now[:4], now[:7]
    arch_dir = ROOT / "archive"
    arch_dir.mkdir(parents=True, exist_ok=True)

    # 年-月-日归档树：按所有归档日期（日报 + 周报发布日）生成
    all_dates = set(a_days) | set(b_days) | {w["pub"] for w in weekly}
    years = sorted({d[:4] for d in all_dates if len(d) >= 4}, reverse=True)
    month_set = {d[:7] for d in all_dates if len(d) >= 7}

    # 当前月每日直达（最近 10 天）；更早的当月日期折叠
    current_days = sorted((a_days | b_days) & {d for d in (a_days | b_days) if d.startswith(month)}, reverse=True)
    recent_days, older_days = current_days[:10], current_days[10:]

    def day_li(d: str, prefix: str = "") -> str:
        return f'<li><span class="date">{d}</span> · {_day_links(d, data, prefix)}</li>'

    recent_html = "".join(day_li(d) for d in recent_days) or '<li class="muted">本月暂无日报归档</li>'
    older_html = ""
    if older_days:
        older_html = ('<details><summary>展开更早的 ' + str(len(older_days)) + ' 天</summary><ul>'
                      + "".join(day_li(d) for d in older_days) + '</ul></details>')
    cur_weeks = [w for w in weekly if w["pub"].startswith(month)]
    week_html = ""
    if cur_weeks:
        week_html = '<h3>本月科研周报</h3><ul>' + "".join(
            f'<li><a href="b/archive/weekly/{escape(w["file"])}">{escape(w["period"])}</a>'
            f'<span class="muted"> · 发布 {w["pub"]}</span></li>' for w in cur_weeks) + '</ul>'

    year_rows = []
    for y in years:
        ys = {d[:7] for d in month_set if d.startswith(y + "-")}
        year_rows.append(f'<li><a href="archive/{y}.html">{y} 年</a> <span class="muted">· {len(ys)} 个月</span></li>')
    year_html = "".join(year_rows) or '<li class="muted">暂无归档记录</li>'

    main_body = f"""
<header><h1>历史归档</h1>
<div class="sub">当前月每日记录可直接进入；过去月份与年份通过年/月记录逐层进入（年 → 月 → 日）。</div>
<div class="nav"><a href="a/index.html">事件观察台</a><a href="b/index.html">学术日报 / 科研周报</a><a href="archive.html">归档索引</a></div></header>
<section><h2>当前月 · {month}</h2>
<div class="muted"><a href="archive/{month}.html">查看本月完整记录 →</a></div>
<ul>{recent_html}</ul>{older_html}{week_html}</section>
<section><h2>年记录</h2><div class="muted">点击年份进入月记录；主界面不直接展开旧月份的每日条目。</div>
<ul>{year_html}</ul></section>
<p style="color:#94a3b8;font-size:12px">归档文件全部保留，不删除历史；清理策略后续再定。</p>"""
    (ROOT / "archive.html").write_text(_archive_shell("历史归档 · 事件观察台 / 学术日报 / 科研周报", main_body), encoding="utf-8")

    # 年记录页
    for y in years:
        months = sorted({d[:7] for d in month_set if d.startswith(y + "-")}, reverse=True)
        rows = "".join(f'<li><a href="{m}.html">{m}</a></li>' for m in months)
        body = (f'<header><h1>{y} 年 · 归档</h1>'
                f'<div class="sub"><a href="../archive.html">← 返回归档索引</a></div></header>'
                f'<section><h2>月记录</h2><ul>{rows or "<li class=muted>暂无</li>"}</ul></section>')
        (arch_dir / f"{y}.html").write_text(_archive_shell(f"{y} 年归档", body), encoding="utf-8")

    # 月记录页（年-月-日）
    for m in sorted(month_set, reverse=True):
        y = m[:4]
        days = sorted((a_days | b_days) & {d for d in (a_days | b_days) if d.startswith(m)}, reverse=True)
        day_rows = "".join(day_li(d, "../") for d in days) or '<li class="muted">本月暂无日报归档</li>'
        ws = [w for w in weekly if w["pub"].startswith(m)]
        wrows = "".join(
            f'<li><a href="../b/archive/weekly/{escape(w["file"])}">{escape(w["period"])}</a>'
            f'<span class="muted"> · 发布 {w["pub"]}</span></li>' for w in ws)
        body = (f'<header><h1>{m} · 月记录</h1>'
                f'<div class="sub"><a href="../archive.html">← 返回归档索引</a> · <a href="{y}.html">{y} 年</a></div></header>'
                f'<section><h2>每日记录</h2><ul>{day_rows}</ul></section>'
                + (f'<section><h2>科研周报</h2><ul>{wrows}</ul></section>' if wrows else ""))
        (arch_dir / f"{m}.html").write_text(_archive_shell(f"{m} 归档", body), encoding="utf-8")

    print(f"archive index: A={len(a_days)} B={len(b_days)} W={len(weekly)} years={len(years)} months={len(month_set)}")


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
<div class="links"><a href="../archive.html">历史归档索引</a><a href="../a/index.html">事件观察台</a><a href="latest.html" target="_blank">打开最新日报</a><a href="weekly.html" target="_blank">打开最新周报</a></div></header>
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


def main() -> None:
    publish_a()
    publish_b_daily()
    publish_weekly()
    build_archive_index()
    build_b_hub()


if __name__ == "__main__":
    main()
