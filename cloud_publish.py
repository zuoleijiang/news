"""把仓库内 event-watch / academic-daily 的输出发布到 GitHub Pages 目录（a/、b/），
并生成每日/每周归档页和根目录 archive.html 归档索引。
"""
from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timedelta
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
CN = ZoneInfo("Asia/Shanghai")


def _today() -> str:
    return datetime.now(CN).strftime("%Y-%m-%d")


def _footer_link(html: str, href: str, label: str = "历史归档 →") -> str:
    link = f'<p style="font-size:13px;margin:16px 0"><a href="{href}">{label}</a></p>'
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
    (ROOT / "a" / "index.html").write_text(_footer_link(idx, "archive/index.html"), encoding="utf-8")
    # AI / 搜索引擎可读文件：A 目录内副本 + 站点根目录发现入口
    for name in ("llms.txt", "summary.md"):
        src = a_out / name
        if src.exists():
            shutil.copy2(src, ROOT / "a" / name)
    for name in ("llms.txt", "sitemap.xml", "robots.txt"):
        src = a_out / name
        if src.exists():
            shutil.copy2(src, ROOT / name)
    # 发布当前 out 中所有事件页（含已不再位于热点榜的关注/历史关注事件）
    for p in sorted((a_out / "events").glob("*.html")):
        dst = ROOT / "a" / "events" / p.name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dst)
    for m in set(re.findall(r'href="(follows/[0-9a-fA-F]+\.html)"', idx)):
        src = a_out / m
        if src.exists():
            dst = ROOT / "a" / m
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    # 专题详情页（全部发布，链接到 topics/<id>.html）
    for p in sorted((a_out / "topics").glob("*.html")):
        dst = ROOT / "a" / "topics" / p.name
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(_footer_link(p.read_text(encoding="utf-8"), "../archive/index.html"), encoding="utf-8")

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
               .replace('href="world.svg"', 'href="../world.svg"')
               .replace('href="archive/index.html"', 'href="index.html"')
               .replace('href="../b/', 'href="../../b/'))
    arch = arch.replace('</body>', '<div class="stats"><a class="back" href="../index.html">← 返回最新发布</a></div></body>')
    (arch_dir / f"{day}.html").write_text(_footer_link(arch, "index.html", "归档目录 →"), encoding="utf-8")
    print("A published + archive", day)


def publish_b_daily() -> None:
    b_out = ROOT / "academic-daily" / "data" / "out"
    dated = sorted(p for p in b_out.glob("*.html") if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.html", p.name))
    if not dated:
        return
    day = dated[-1].stem
    raw = dated[-1].read_text(encoding="utf-8")
    (ROOT / "b").mkdir(parents=True, exist_ok=True)
    (ROOT / "b" / "latest.html").write_text(_footer_link(raw, "archive/lilab/index.html"), encoding="utf-8")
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
        (arch_dir / f"stats-{day}.html").write_text(_footer_link(arch_stats, "../lilab/index.html"), encoding="utf-8")
    arch_daily = (raw.replace('href="stats.html#', f'href="stats-{day}.html#')
                     .replace('href="weekly.html"', 'href="../../weekly.html"')
                     .replace('href="news.html"', 'href="../../news.html"')
                     .replace('href="archive/lilab/index.html"', 'href="../lilab/index.html"')
                     .replace('href="index.html"', 'href="../../index.html"'))
    (arch_dir / f"{day}.html").write_text(_footer_link(arch_daily, "../lilab/index.html"), encoding="utf-8")
    print("B daily published + archive", day)


def publish_b_celegans() -> None:
    src = ROOT / "academic-daily" / "data" / "out" / "celegans.html"
    if not src.exists():
        return
    (ROOT / "b").mkdir(parents=True, exist_ok=True)
    raw = src.read_text(encoding="utf-8")
    (ROOT / "b" / "celegans.html").write_text(_footer_link(raw, "archive/zhanglab/index.html"), encoding="utf-8")
    day = _today()
    arch_dir = ROOT / "b" / "archive" / "zhanglab"
    arch_dir.mkdir(parents=True, exist_ok=True)
    arch_page = (raw.replace('href="index.html"', 'href="../../index.html"')
                    .replace('href="archive/zhanglab/index.html"', 'href="index.html"')
                    .replace('href="weekly.html"', 'href="../../weekly.html"'))
    (arch_dir / f"{day}.html").write_text(_footer_link(arch_page, "index.html"), encoding="utf-8")
    print("B celegans published + archive", day)


def publish_weekly() -> None:
    b_out = ROOT / "academic-daily" / "data" / "out"
    src = b_out / "weekly.html"
    if not src.exists():
        return
    raw = src.read_text(encoding="utf-8")
    (ROOT / "b").mkdir(parents=True, exist_ok=True)
    (ROOT / "b" / "weekly.html").write_text(_footer_link(raw, "archive/weekly/index.html"), encoding="utf-8")
    today_cn = datetime.now(CN).date()
    day = today_cn.strftime("%Y-%m-%d")
    arch_dir = ROOT / "b" / "archive" / "weekly"
    arch_dir.mkdir(parents=True, exist_ok=True)
    arch_daily = raw.replace('href="index.html"', 'href="../../index.html"')
    (arch_dir / f"daily-{day}.html").write_text(_footer_link(arch_daily, "index.html"), encoding="utf-8")
    print("B research daily published + archive", day)


def _collect_archives() -> dict:
    a_dir = ROOT / "a" / "archive"
    b_dir = ROOT / "b" / "archive" / "daily"
    z_dir = ROOT / "b" / "archive" / "zhanglab"
    w_dir = ROOT / "b" / "archive" / "weekly"
    a_days = {p.stem for p in a_dir.glob("????-??-??.html")} if a_dir.exists() else set()
    b_days = {p.stem for p in b_dir.glob("????-??-??.html")} if b_dir.exists() else set()
    z_days = {p.stem for p in z_dir.glob("????-??-??.html")} if z_dir.exists() else set()
    b_stats = {p.stem[len("stats-"):] for p in b_dir.glob("stats-????-??-??.html")} \
        if b_dir.exists() else set()
    weekly = []
    if w_dir.exists():
        old = list(w_dir.glob("weekly-????-??-??.html")) + list(w_dir.glob("daily-????-??-??.html"))
        for p in sorted(set(old), key=lambda x: x.name):
            pub = p.name.split("-", 1)[1][:-5] if "-" in p.name else p.stem
            weekly.append({"pub": pub, "file": p.name, "period": _weekly_period(p) or pub})
    weekly.sort(key=lambda x: x["pub"], reverse=True)
    return {"a_days": a_days, "b_days": b_days, "z_days": z_days, "b_stats": b_stats, "weekly": weekly}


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


def _build_b_project_archives(b_days: set, z_days: set, weekly: list) -> None:
    def write_page(dir_name: str, title: str, home_href: str, daily_links: list, note: str):
        d = ROOT / "b" / "archive" / dir_name
        d.mkdir(parents=True, exist_ok=True)
        daily_li = "".join(daily_links) or '<li class="muted">暂无归档</li>'
        weekly_li = "".join(
            f'<li><a href="../weekly/{escape(w["file"])}">{escape(w["period"] or w["pub"])}</a>'
            f' <span class="muted">· 发布 {escape(w["pub"])}</span></li>' for w in weekly
        ) or '<li class="muted">暂无周报归档</li>'
        body = (f'<header><h1>{title} · 归档</h1>'
                f'<div class="sub">{note} · <a href="../../index.html">← 返回统一入口</a> · '
                f'<a href="{home_href}">← 返回最新日报</a></div></header>'
                f'<section><h2>日报归档</h2><ul>{daily_li}</ul></section>'
                f'<section><h2>科研日报归档</h2><ul>{weekly_li}</ul></section>')
        (d / "index.html").write_text(_archive_shell(f"{title} · 归档", body), encoding="utf-8")

    lilab_links = [f'<li><a href="../daily/{d}.html">Lilab学术日报 · {d}</a></li>'
                   for d in sorted(b_days, reverse=True)]
    zhang_links = [f'<li><a href="{d}.html">ZhangLab学术日报 · {d}</a></li>'
                   for d in sorted(z_days, reverse=True)]
    write_page("lilab", "Lilab学术日报", "../../latest.html", lilab_links,
               "Lilab 项目归档（日报与周报）")
    write_page("zhanglab", "ZhangLab学术日报", "../../celegans.html", zhang_links,
               "ZhangLab 项目归档（日报与周报）")


def build_archive_index() -> None:
    data = _collect_archives()
    a_days, b_days, b_stats, weekly = data["a_days"], data["b_days"], data["b_stats"], data["weekly"]
    now = _today()
    month = now[:7]

    cards = f"""<div class="cards">
<a class="card" href="a/archive/index.html"><h2>事件观察台</h2><div class="cm">每日热点 / 关注事件 / AI 分析<br>{len(a_days)} 天归档</div></a>
</div>"""
    main_body = f"""<header><h1>事件观察台 · 历史归档</h1>
<div class="sub">事件观察台独立归档；Lilab / ZhangLab 学术日报和科研日报的归档在各自项目入口内。</div>
<div class="nav"><a href="a/index.html">事件观察台</a></div></header>
{cards}"""
    (ROOT / "archive.html").write_text(
        _archive_shell("历史归档 · 事件观察台", main_body), encoding="utf-8")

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
    build_project("科研日报", ROOT / "b" / "archive" / "weekly", {w["pub"] for w in weekly}, "weekly",
                  "../../weekly.html", "../../index.html", weekly_items=weekly)
    _build_b_project_archives(b_days, data["z_days"], weekly)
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
    """统一入口：Lilab / ZhangLab 学术日报与科研日报。"""
    html = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>统一入口 · Lilab学术日报 / ZhangLab学术日报 / 科研日报</title>
<style>
:root{--ink:#1e293b;--muted:#64748b;--line:#e2e8f0;--accent:#0f766e}
*{box-sizing:border-box}
body{margin:0 auto;padding:0 16px 32px;font:16px/1.7 -apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans SC",sans-serif;color:var(--ink);background:#f8fafc;max-width:920px}
header{padding:28px 0 8px}
h1{font-size:24px;margin:0 0 6px}
.sub{font-size:13.5px;color:var(--muted)}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;margin:18px 0}
.card{display:block;background:#fff;border:1px solid var(--line);border-radius:14px;padding:18px;text-decoration:none;color:inherit;min-height:150px}
.card:hover{border-color:var(--accent);box-shadow:0 4px 14px rgba(15,118,110,.08)}
.card h2{font-size:18px;margin:0 0 6px;color:var(--accent)}
.card p{font-size:13px;color:var(--muted);margin:0;line-height:1.6}
footer{font-size:12.5px;color:var(--muted);border-top:1px solid var(--line);padding-top:12px;margin-top:22px}
footer a{color:var(--muted)}
</style></head><body>
<header><h1>统一入口</h1><div class="sub">Lilab学术日报 / ZhangLab学术日报 · 科研日报</div></header>
<main class="cards">
<a class="card" href="latest.html"><h2>Lilab学术日报</h2><p>已发表论文 · 预印本 · 科研新闻 · 撤稿与科研诚信；科研新闻与 ZhangLab 共用</p></a>
<a class="card" href="celegans.html"><h2>ZhangLab学术日报</h2><p>秀丽线虫 · 应激响应 · 翻译调控（C. elegans 重点）；科研新闻与 Lilab 共用</p></a>
<a class="card" href="weekly.html"><h2>科研日报 · 大事新闻</h2><p>全领域重要大事 · 各领域点击切换 · 每领域 5–10 条</p></a>
</main>
<footer><a href="archive/lilab/index.html">Lilab学术日报归档</a> · <a href="archive/zhanglab/index.html">ZhangLab学术日报归档</a> · <a href="archive/weekly/index.html">科研日报归档</a></footer>
</body></html>"""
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
<meta name="viewport" content="width=device-width,initial-scale=1"><title>科研新闻检索 · Lilab / ZhangLab 共用</title>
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
<div class="sub">汇总 Lilab学术日报与 ZhangLab学术日报共用的科研新闻（Nature / Science / Retraction Watch 等）；可按关键词筛选，撤稿与科研诚信单独标记。</div>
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
    publish_b_celegans()
    publish_weekly()
    build_archive_index()
    build_b_hub()
    build_b_news()


if __name__ == "__main__":
    main()
