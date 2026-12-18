"""入口：抓取 -> 筛选 -> AI 要点 -> 渲染。覆盖 B1/B2/B3。"""
from __future__ import annotations

import argparse
import re
import sys
import traceback
from datetime import datetime, timedelta

from . import ai, push
from .common import db, fingerprint, log, now_cn
from .fetch import (TERMS_B1, TERMS_B2, TERMS_B3, TERMS_B4, TERMS_B5, fetch_arxiv,
                   fetch_europepmc, fetch_pubmed)
from .news import fetch_news
from .render import render, write_html, write_json, write_stats
from .screen import _brief, persist, screen


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="学术日报（B3 冷冻电镜）")
    ap.add_argument("--days", type=int, default=3, help="非休眠领域最多回看天数")
    ap.add_argument("--top", type=int, default=8, help="入选条数上限")
    ap.add_argument("--limit", type=int, default=300, help="Europe PMC 最多抓取条数")
    ap.add_argument("--no-arxiv", action="store_true", help="跳过 arXiv")
    ap.add_argument("--ai", action="store_true", help="生成 AI 要点（需 AD_LLM_KEY）")
    ap.add_argument("--max-ai", type=int, default=50, help="单次最多生成要点的条数")
    ap.add_argument("--push", action="store_true", help="推送到手机（config/push.yml）")
    ap.add_argument("--no-news", action="store_true", help="跳过科研新闻栏目")
    args = ap.parse_args(argv)

    started = datetime.now().isoformat(timespec="seconds")
    log(f"run start days={args.days} top={args.top} ai={args.ai}")

    records = []
    for domain, terms, lim in (("B3", TERMS_B3, args.limit),
                               ("B1", TERMS_B1, 180),
                               ("B2", TERMS_B2, 180),
                               ("B4", TERMS_B4, 160),
                               ("B5", TERMS_B5, 600)):
        days = 30 if domain == "B5" else min(args.days, 3)
        pre_lim = 300 if domain == "B5" else min(lim, 120)
        pub_lim = 300 if domain == "B5" else 120
        try:
            records += fetch_europepmc(days=days, limit=lim, terms=terms, domain=domain)
            records += fetch_europepmc(days=days, limit=pre_lim, terms=terms,
                                       domain=domain, preprints_only=True)
        except Exception as e:  # noqa: BLE001
            log(f"europepmc {domain} failed: {e}")
            print(f"Europe PMC {domain} 失败:", e, file=sys.stderr)
        try:
            records += fetch_pubmed(days=days, limit=pub_lim, terms=terms, domain=domain)
        except Exception as e:  # noqa: BLE001
            log(f"pubmed {domain} failed: {e}")
            print(f"PubMed {domain} 失败:", e, file=sys.stderr)

    if not args.no_arxiv:
        try:
            records += fetch_arxiv()
        except Exception as e:  # noqa: BLE001
            log("arxiv failed: " + str(e))
            print("arXiv 失败:", e, file=sys.stderr)

    selected, stats = [], {"received": len(records), "kept": 0, "selected": 0}
    details = {k: [] for k in ("received", "kept", "selected", "dropped_no_anchor",
                               "dropped_no_match", "dropped_admission", "dropped_insitu")}
    per_stats = {}
    today = now_cn().strftime("%Y-%m-%d")
    cutoff_b5 = (now_cn() - timedelta(days=29)).strftime("%Y-%m-%d")
    cutoff_3 = (now_cn() - timedelta(days=2)).strftime("%Y-%m-%d")

    def _pub_in_window(rec, cutoff):
        d = (rec.get("pub_date") or "").strip()[:10]
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", d):
            return False
        return cutoff <= d <= today

    for domain in ("B1", "B2", "B3", "B4", "B5"):
        cutoff = cutoff_b5 if domain == "B5" else cutoff_3
        drows = [r for r in records if r.get("domain") == domain and _pub_in_window(r, cutoff)]
        if not drows:
            continue
        sel, st = screen(drows, domain=domain, top_n=1000 if domain == "B5" else args.top)
        selected += sel
        for k in details:
            details[k].extend((st.get("_detail") or {}).get(k) or [])
        per_stats[domain] = st
        stats["kept"] += st.get("kept", 0)
        stats["dropped_no_anchor"] = stats.get("dropped_no_anchor", 0) + st.get("dropped_no_anchor", 0)
        stats["dropped_no_match"] = stats.get("dropped_no_match", 0) + st.get("dropped_no_match", 0)
        stats["dropped_admission"] = stats.get("dropped_admission", 0) + st.get("dropped_admission", 0)
        stats["dropped_insitu"] = stats.get("dropped_insitu", 0) + st.get("dropped_insitu", 0)

    # 跨领域去重：同一篇论文只保留一个主领域。
    # 线粒体翻译/核糖体主题优先归 B2；其余跨领域重复优先 B1/B2（科学问题），B3 仅在无重复时保留。
    def _domain_rank(rec):
        title = (rec.get("title") or "").lower()
        mito = any(k in title for k in ("mitochondri", "mitoribosom", "mt-", "mtdna", "mt-rna", "mtrna"))
        order = ("B2", "B5", "B4", "B1", "B3") if mito else ("B5", "B4", "B1", "B2", "B3")
        d = rec.get("domain") or "B3"
        return order.index(d) if d in order else 9

    picked_map = {}   # title/doi key -> rec
    for r in selected:
        keys = [("t", fingerprint(r.get("title") or ""))]
        doi = (r.get("doi") or "").lower()
        if doi:
            keys.append(("d", doi))
        hit_keys = [k for k in keys if k in picked_map]
        if not hit_keys:
            for k in keys:
                picked_map[k] = r
            continue
        old = picked_map[hit_keys[0]]
        if _domain_rank(r) < _domain_rank(old):
            # 新领域优先级更高：替换旧记录
            for k, v in list(picked_map.items()):
                if v is old:
                    del picked_map[k]
            for k in keys:
                picked_map[k] = r
    deduped, seen_ids = [], set()
    for r in picked_map.values():
        if id(r) in seen_ids:
            continue
        seen_ids.add(id(r))
        deduped.append(r)
    # B5 展示 30 天、其它领域展示最近 3 天；每个领域都按发表日期从新到旧排序。
    deduped = [r for r in deduped
               if _pub_in_window(r, cutoff_b5 if r.get("domain") == "B5" else cutoff_3)]
    _domain_order = {"B5": 5, "B4": 4, "B1": 3, "B3": 2, "B2": 1}
    deduped.sort(key=lambda r: (
        _domain_order.get(r.get("domain"), 0),
        (r.get("pub_date") or "")[:10],
        float(r.get("score") or 0),
    ), reverse=True)
    stats["dropped_cross_domain_dup"] = len(selected) - len(deduped)
    selected = deduped
    stats["selected"] = len(selected)
    details["selected"] = [_brief(r, r.get("domain") or "", r.get("priority") or "") for r in selected]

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
    html_path = write_html(render(selected, stats, params=params, news_items=news_items,
                                  details=details))
    write_stats(details, stats)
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
