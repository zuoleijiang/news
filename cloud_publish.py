"""把仓库内 event-watch / academic-daily 的输出发布到 GitHub Pages 目录（a/、b/），
并生成每日/每周归档页和根目录 archive.html 归档索引。
"""
from __future__ import annotations

import re
import shutil
from datetime import datetime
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
                         .replace('href="stats.html', f'href="stats-{day}.html'))
        (arch_dir / f"stats-{day}.html").write_text(_footer_link(arch_stats, "../../../archive.html"), encoding="utf-8")
    arch_daily = (raw.replace('href="stats.html#', f'href="stats-{day}.html#')
                     .replace('href="weekly.html"', 'href="../../weekly.html"'))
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
    (arch_dir / f"weekly-{day}.html").write_text(_footer_link(raw, "../../../archive.html"), encoding="utf-8")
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
<div class="nav"><a href="a/">事件观察台</a><a href="b/latest.html">学术日报</a><a href="b/weekly.html">科研周报</a></div></header>
<section><h2>事件观察台 · 每日归档</h2><ul>{a_li(a_days)}</ul></section>
<section><h2>学术日报 · 每日归档</h2><ul>{b_li(b_days)}</ul></section>
<section><h2>科研周报 · 每周归档</h2><ul>{w_li(w_days)}</ul></section>
<p style="color:#94a3b8;font-size:12px">归档目前保留全部记录；清理策略后续再定。</p>
</body></html>"""
    (ROOT / "archive.html").write_text(html, encoding="utf-8")
    print(f"archive index: A={len(a_days)} B={len(b_days)} W={len(w_days)}")


def main() -> None:
    publish_a()
    publish_b_daily()
    publish_weekly()
    build_archive_index()


if __name__ == "__main__":
    main()
