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


def build_archive_index() -> None:
    a_days = sorted((p.stem for p in (ROOT / "a" / "archive").glob("????-??-??.html")), reverse=True) \
        if (ROOT / "a" / "archive").exists() else []
    b_days = sorted((p.stem for p in (ROOT / "b" / "archive" / "daily").glob("????-??-??.html")), reverse=True) \
        if (ROOT / "b" / "archive" / "daily").exists() else []
    w_days = sorted((p.name[len("weekly-"):-len(".html")] for p in (ROOT / "b" / "archive" / "weekly").glob("weekly-????-??-??.html")), reverse=True) \
        if (ROOT / "b" / "archive" / "weekly").exists() else []

    def a_li(days):
        return "".join(f'<li><a href="a/archive/{d}.html">{d}</a></li>' for d in days) or "<li>暂无归档</li>"

    def b_li(days):
        out = []
        for d in days:
            stats = f' · <a href="b/archive/daily/stats-{d}.html">统计明细</a>' if (ROOT / "b" / "archive" / "daily" / f"stats-{d}.html").exists() else ""
            out.append(f'<li><a href="b/archive/daily/{d}.html">{d}</a>{stats}</li>')
        return "".join(out) or "<li>暂无归档</li>"

    def w_li(days):
        return "".join(f'<li><a href="b/archive/weekly/weekly-{d}.html">{d} 周报</a></li>' for d in days) or "<li>暂无归档</li>"

    html = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>历史归档 · 事件观察台 / 学术日报 / 科研周报</title>
<style>
body{{margin:0 auto;padding:0 16px 48px;font:16px/1.7 -apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans SC",sans-serif;color:#1e293b;background:#f8fafc;max-width:840px}}
header{{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:20px;margin:20px 0 14px}}
h1{{font-size:23px;margin:0 0 6px}} .sub{{color:#64748b;font-size:13px}}
section{{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:14px 18px;margin:14px 0}}
h2{{font-size:17px;margin:0 0 6px}} ul{{margin:0;padding-left:20px}} li{{padding:4px 0}} a{{color:#0f766e;text-decoration:none}} a:hover{{text-decoration:underline}}
.nav{{font-size:13.5px;margin-top:8px}} .nav a{{margin-right:12px}}
</style></head><body>
<header><h1>历史归档</h1><div class="sub">每日热点 / 学术日报 / 科研周报的云端归档；点击日期查看。</div>
<div class="nav"><a href="a/">事件观察台</a><a href="b/index.html">学术日报 / 科研周报</a><a href="a/index.html">A 首页</a></div></header>
<section><h2>事件观察台 · 每日归档</h2><ul>{a_li(a_days)}</ul></section>
<section><h2>学术日报 · 每日归档</h2><ul>{b_li(b_days)}</ul></section>
<section><h2>科研周报 · 每周归档</h2><ul>{w_li(w_days)}</ul></section>
<p style="color:#94a3b8;font-size:12px">归档目前保留全部记录；清理策略后续再定。</p>
</body></html>"""
    (ROOT / "archive.html").write_text(html, encoding="utf-8")
    print(f"archive index: A={len(a_days)} B={len(b_days)} W={len(w_days)}")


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
