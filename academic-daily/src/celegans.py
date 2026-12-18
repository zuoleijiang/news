"""独立日报：秀丽线虫 / 应激响应 / 翻译调控（C. elegans 重点）。"""
from __future__ import annotations

import html
import json
import os
import re
import sys
from datetime import datetime, timedelta

from . import ai
from .common import OUT, load_journals, log, now_cn
from .fetch import TERMS_B1, fetch_europepmc, fetch_pubmed
from .news import fetch_news
from .render import render
from .screen import (_brief, _nonresearch_reason, source_weight,
                     B1_DISEASE_TITLE_RE, B1_BASIC_TITLE_RE, B1_RIBOSOME_RE,
                     B1_NEW_RE, B1_MECH_RE, best_resolution)

WORM_TERMS = '("Caenorhabditis elegans" OR "C. elegans" OR "C elegans" OR nematode OR nematodes)'
STRESS_TERMS = '("stress response" OR "heat shock" OR "oxidative stress" OR "ER stress" OR "unfolded protein response" OR "integrated stress response" OR "osmotic stress" OR "starvation" OR "hypoxia" OR "proteostasis" OR "stress granule" OR "DNA damage response" OR "UPR" OR "HSF-1" OR "SKN-1" OR "DAF-16")'
WORM_RE = re.compile(r"caenorhabditis\s+elegans|\bc\.?\s*elegans\b|nematode", re.I)
STRESS_RE = re.compile(r"stress|heat shock|oxidative|unfolded protein|upr|proteostasis|starvation|hypoxia|osmotic|dna damage|hsf-1|skn-1|daf-16", re.I)
TRANS_RE = re.compile(r"ribosom|translation|trna|polysome|ribosome profiling|ribo-seq|initiation factor|elongation factor|release factor", re.I)


def _match_count(pat, text, terms=None):
    if terms:
        return sum(1 for t in terms if t.lower() in text)
    return len(pat.findall(text)) if pat else 0


def _screen(records, domain, top_n=8):
    journals = load_journals()
    kept, seen = [], set()
    for rec in records:
        if _nonresearch_reason(rec):
            continue
        text = ((rec.get("title") or "") + " " + (rec.get("abstract") or ""))
        low = text.lower()
        title = rec.get("title") or ""
        is_worm_title = bool(WORM_RE.search(title))
        worm_hits = len(WORM_RE.findall(text))
        # 三个栏目均要求秀丽线虫强相关：标题出现，或摘要中多次出现线虫
        is_worm_strong = is_worm_title or worm_hits >= 2
        if not is_worm_strong:
            continue
        if domain == "W2" and not STRESS_RE.search(text):
            continue
        if domain == "W3" and not TRANS_RE.search(text):
            continue
        key = re.sub(r"\W+", "", (rec.get("title") or "").lower())[:100]
        doi = (rec.get("doi") or "").lower()
        if not key or key in seen or (doi and doi in seen):
            continue
        seen.add(key)
        if doi:
            seen.add(doi)
        sw, tier = source_weight(rec, journals)
        if sw <= 0:
            continue
        if domain == "W1":
            hits = len(WORM_RE.findall(text)) + 1
        elif domain == "W2":
            hits = len(STRESS_RE.findall(text)) + 1
        else:
            hits = len(TRANS_RE.findall(text)) + 1
        score = min(2.0, 0.55 + 0.12 * hits) * sw
        # 与 Lilab 日报现有标准对齐：基础机制优先；纯疾病降权；W3 核糖体/机制加分
        title = rec.get("title") or ""
        if domain == "W3":
            if B1_RIBOSOME_RE.search(text):
                score *= 1.08
            if B1_NEW_RE.search(text) or B1_MECH_RE.search(text):
                score *= 1.06
            res = best_resolution(text)
            if res is not None and res <= 2.5:
                score *= 1.08
        if B1_DISEASE_TITLE_RE.search(title) and not B1_BASIC_TITLE_RE.search(title):
            score *= 0.75
        rec.update({"domain": domain, "tier": tier, "score": score,
                    "priority": domain + "-core", "matched": {domain: []}})
        kept.append(rec)
    kept.sort(key=lambda r: r.get("score") or 0, reverse=True)
    selected = kept[:top_n]
    stats = {"received": len(records), "kept": len(kept), "selected": len(selected),
             "dropped_no_anchor": 0, "dropped_no_match": max(0, len(records) - len(kept)),
             "dropped_admission": 0, "dropped_insitu": 0}
    detail = {k: [] for k in ("received", "kept", "selected", "dropped_no_anchor",
                               "dropped_no_match", "dropped_admission", "dropped_insitu")}
    detail["received"] = [_brief(r, domain) for r in records]
    detail["kept"] = [_brief(r, domain, r.get("priority", "")) for r in kept]
    detail["selected"] = [_brief(r, domain, r.get("priority", "")) for r in selected]
    return selected, stats, detail


def main():
    records = []
    for domain, terms, lim in (("W1", WORM_TERMS, 200), ("W2", STRESS_TERMS, 150), ("W3", TERMS_B1, 150)):
        for preprints in (False, True):
            try:
                records += fetch_europepmc(days=3, limit=min(lim, 120) if preprints else lim,
                                           terms=terms, domain=domain, preprints_only=preprints)
            except Exception as e:  # noqa: BLE001
                log(f"celegans epmc {domain} failed: {e}")
        try:
            records += fetch_pubmed(days=3, limit=80, terms=terms, domain=domain)
        except Exception as e:  # noqa: BLE001
            log(f"celegans pubmed {domain} failed: {e}")

    selected, details, stats_all = [], {k: [] for k in ("received", "kept", "selected",
        "dropped_no_anchor", "dropped_no_match", "dropped_admission", "dropped_insitu")}, {
        "received": len(records), "kept": 0, "selected": 0,
        "dropped_no_anchor": 0, "dropped_no_match": 0, "dropped_admission": 0, "dropped_insitu": 0}
    today = now_cn().strftime("%Y-%m-%d")
    cutoff_3 = (now_cn() - timedelta(days=2)).strftime("%Y-%m-%d")

    def _pub_in_window(rec):
        d = (rec.get("pub_date") or "").strip()[:10]
        return bool(re.match(r"^\d{4}-\d{2}-\d{2}$", d)) and cutoff_3 <= d <= today

    for domain in ("W1", "W2", "W3"):
        drows = [r for r in records if r.get("domain") == domain and _pub_in_window(r)]
        if not drows:
            continue
        sel, st, det = _screen(drows, domain)
        selected += sel
        stats_all["kept"] += st["kept"]
        stats_all["dropped_no_match"] += st["dropped_no_match"]
        for k in details:
            details[k].extend(det.get(k) or [])

    # 跨领域去重，C. elegans 优先
    picked, seen_title, seen_doi = [], set(), set()
    for rec in sorted(selected, key=lambda r: (("W1", "W2", "W3").index(r.get("domain", "W3")),
                                               -float(r.get("score") or 0))):
        t = re.sub(r"\W+", "", (rec.get("title") or "").lower())[:100]
        d = (rec.get("doi") or "").lower()
        if t in seen_title or (d and d in seen_doi):
            continue
        seen_title.add(t)
        if d:
            seen_doi.add(d)
        picked.append(rec)
    selected = picked
    stats_all["selected"] = len(selected)
    _worder = {"W1": 3, "W2": 2, "W3": 1}
    selected.sort(key=lambda r: (
        _worder.get(r.get("domain"), 0),
        (r.get("pub_date") or "")[:10],
        float(r.get("score") or 0),
    ), reverse=True)
    details["selected"] = [_brief(r, r.get("domain") or "", r.get("priority") or "") for r in selected]
    try:
        ai.enrich(selected, limit=50)
    except Exception as e:  # noqa: BLE001
        log(f"celegans ai failed: {e}")
    cfg = {
        "doc_title": "ZhangLab学术日报",
        "heading": "ZhangLab学术日报",
        "show_full_abstract": True,
        "domain_header": "秀丽线虫（重点） · 应激响应 · 翻译调控",
        "domains": [("W1", "秀丽线虫（重点）"),
                    ("W2", "应激响应"), ("W3", "翻译调控")],
        "domain_short": {"W1": "秀丽线虫", "W2": "应激响应", "W3": "翻译调控"},
        "badge_map": {"W1-core": ("秀丽线虫", "#0369a1"),
                      "W2-core": ("应激响应", "#7c3aed"), "W3-core": ("翻译调控", "#be185d")},
        "plain_stats": True,
        "extra_header": "",
        "back_href": "index.html",
        "archive_href": "archive/zhanglab/index.html",
        "legend_html": """<details class="legend" id="classification"><summary>分类标准与标签说明</summary>
<b>本独立日报主题：</b>W1 = 秀丽线虫（Caenorhabditis elegans，重点）；W2 = 应激响应（热激、氧化应激、ER 应激、UPR、ISR、渗透/饥饿/缺氧等）；W3 = 翻译调控（核糖体、翻译起始/延伸/终止、tRNA、翻译质控等）。<br>
<b>重点：</b>三个栏目均要求与秀丽线虫强相关（标题出现线虫，或摘要中多次出现线虫）；W2 为线虫应激响应，W3 为线虫翻译调控；不满足线虫强相关的非线虫研究不入选。<br>
<b>分栏：</b>已发表论文 = 期刊正式发表论文；预印本 = Europe PMC / arXiv 预印本（未经同行评审）；撤稿/科研诚信沿用同一架构。<br>
<b>来源：</b>显示实际杂志/来源名称；仅对顶级期刊标注“顶刊”，不展示内部评级；板块/粗筛补漏不做 AI 分析，粗筛补漏仅列篇名、作者和杂志名。
</details>""",
    }
    # 与 Lilab学术日报共用同一期撤稿/科研诚信部分
    news_items = []
    day = now_cn().strftime("%Y-%m-%d")
    try:
        import json
        payload = json.loads((OUT / f"{day}.json").read_text(encoding="utf-8"))
        news_items = payload.get("news") or []
    except Exception:  # noqa: BLE001
        news_items = []
    if not news_items:
        try:
            news_items = fetch_news()
        except Exception as e:  # noqa: BLE001
            log(f"celegans news failed: {e}")
    body = render(selected, stats_all, news_items=news_items, details=details, config=cfg)
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / "celegans.html"
    out.write_text(body, encoding="utf-8")
    print("HTML:", out)
    try:
        (OUT / f"celegans-{day}.json").write_text(json.dumps(
            {"day": day, "items": selected, "stats": stats_all},
            ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        log(f"celegans json write failed: {e}")
    if os.environ.get("AD_NO_PUSH") != "1":
        try:
            from . import push as push_mod
            push_mod.send_zhang(selected, stats_all, day=day)
        except Exception as e:  # noqa: BLE001
            log(f"zhang stable push failed: {e}")
    print("selected", len(selected), {d: sum(1 for r in selected if r.get("domain") == d) for d in ("W1", "W2", "W3")})


if __name__ == "__main__":
    main()
