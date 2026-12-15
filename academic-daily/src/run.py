"""入口：抓取 -> 筛选 -> AI 要点 -> 渲染。默认只跑 B3。"""
from __future__ import annotations

import argparse
import sys
import traceback
from datetime import datetime

from . import ai, push
from .common import db, log
from .fetch import TERMS_B1, TERMS_B2, TERMS_B3, fetch_arxiv, fetch_europepmc
from .news import fetch_news
from .render import render, write_html, write_json
from .screen import persist, screen


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="学术日报（B3 冷冻电镜）")
    ap.add_argument("--days", type=int, default=5, help="Europe PMC 回看天数")
    ap.add_argument("--top", type=int, default=8, help="入选条数上限")
    ap.add_argument("--limit", type=int, default=300, help="Europe PMC 最多抓取条数")
    ap.add_argument("--no-arxiv", action="store_true", help="跳过 arXiv")
    ap.add_argument("--ai", action="store_true", help="生成 AI 要点（需 AD_LLM_KEY）")
    ap.add_argument("--max-ai", type=int, default=24, help="单次最多生成要点的条数")
    ap.add_argument("--push", action="store_true", help="推送到手机（config/push.yml）")
    ap.add_argument("--no-news", action="store_true", help="跳过科研新闻栏目")
    args = ap.parse_args(argv)

    started = datetime.now().isoformat(timespec="seconds")
    log(f"run start days={args.days} top={args.top} ai={args.ai}")

    records = []
    for domain, terms, lim in (("B3", TERMS_B3, args.limit),
                               ("B1", TERMS_B1, 180),
                               ("B2", TERMS_B2, 180)):
        try:
            records += fetch_europepmc(days=args.days, limit=lim, terms=terms, domain=domain)
        except Exception as e:  # noqa: BLE001
            log(f"europepmc {domain} failed: {e}")
            print(f"Europe PMC {domain} 失败:", e, file=sys.stderr)

    if not args.no_arxiv:
        try:
            records += fetch_arxiv()
        except Exception as e:  # noqa: BLE001
            log("arxiv failed: " + str(e))
            print("arXiv 失败:", e, file=sys.stderr)

    selected, stats = [], {"received": len(records), "kept": 0, "selected": 0}
    per_stats = {}
    for domain in ("B1", "B2", "B3"):
        drows = [r for r in records if r.get("domain") == domain]
        if not drows:
            continue
        sel, st = screen(drows, domain=domain, top_n=args.top)
        selected += sel
        per_stats[domain] = st
        stats["kept"] += st.get("kept", 0)
        stats["dropped_no_anchor"] = stats.get("dropped_no_anchor", 0) + st.get("dropped_no_anchor", 0)
        stats["dropped_no_match"] = stats.get("dropped_no_match", 0) + st.get("dropped_no_match", 0)
        stats["dropped_admission"] = stats.get("dropped_admission", 0) + st.get("dropped_admission", 0)
        stats["dropped_insitu"] = stats.get("dropped_insitu", 0) + st.get("dropped_insitu", 0)
    stats["selected"] = len(selected)

    ai_ok = 0
    if args.ai:
        if ai.available():
            ai_ok = ai.enrich(selected, limit=args.max_ai)
            log(f"ai digest: {ai_ok}/{len(selected)}")
        else:
            log("ai skipped: no AD_LLM_KEY")

    persist(records, selected)

    news_items = []
    if not args.no_news:
        try:
            news_items = fetch_news()
        except Exception as e:  # noqa: BLE001
            log("news failed: " + str(e))

    params = f"days={args.days} top={args.top} sources={len(records)} ai={ai_ok} news={len(news_items)}"
    html_path = write_html(render(selected, stats, params=params, news_items=news_items))
    json_path = write_json(selected, stats, news_items=news_items)

    conn = db()
    conn.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?,?)",
                 (started, started, stats["received"], stats["kept"],
                  stats["selected"], json_path))
    conn.commit()

    log(f"run done {stats} ai={ai_ok}")
    pushed = push.send(selected, stats, news_items) if args.push else False
    print(f"抓取 {stats['received']} / 入库 {stats['kept']} / 入选 {stats['selected']} / AI {ai_ok}"
          + (" / 已推送" if pushed else ""))
    print("HTML:", html_path)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        raise SystemExit(1)
