"""项目 A 推送到飞书：每日热点摘要 + 关注事件。

用法：python -m src.push
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from datetime import datetime

import requests

from .common import ROOT, db, load_yaml, log, now_cn
from .topics import build_topics
from .regions import build_regions

DOMAIN_LABELS = [("politics", "时政"), ("tech", "科技"), ("society", "社会")]


def _site_base() -> str:
    p = ROOT.parent / "github.env"
    if not p.exists():
        return ""
    try:
        for line in p.read_text(encoding="utf-8-sig").splitlines():
            if line.strip().startswith("SITE_BASE="):
                return line.split("=", 1)[1].strip().strip('"').strip("'").rstrip("/")
    except Exception:  # noqa: BLE001
        pass
    return ""


def _trunc(s: str, n: int) -> str:
    s = (s or "").replace("\n", " ").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def _md_link(title: str, url: str) -> str:
    t = (title or "").replace("\n", " ").strip()
    if url:
        return f"[{t}]({url})"
    return t


def _event_orig_url(conn, event_id: str) -> str:
    row = conn.execute(
        """SELECT a.url FROM event_articles ea JOIN articles a ON a.id = ea.article_id
           WHERE ea.event_id = ? ORDER BY a.weight DESC LIMIT 1""", (event_id,)).fetchone()
    return row["url"] if row and row["url"] else ""


def _follow_orig_url(conn, fid: int) -> str:
    row = conn.execute(
        """SELECT a.url FROM followed_articles fa JOIN articles a ON a.id = fa.article_id
           WHERE fa.follow_id = ? ORDER BY a.published LIMIT 1""", (fid,)).fetchone()
    return row["url"] if row and row["url"] else ""


def _event_url(conn, event_id: str) -> str:
    base = _site_base()
    return f"{base}/a/events/{event_id}.html" if base else _event_orig_url(conn, event_id)


def _follow_url(conn, fid: int) -> str:
    base = _site_base()
    return f"{base}/a/follows/{fid}.html" if base else _follow_orig_url(conn, fid)


def build_card(conn, day: str) -> dict:
    follows = conn.execute(
        """SELECT f.id, f.title, f.analysis,
                  (SELECT COUNT(*) FROM followed_articles fa WHERE fa.follow_id = f.id) AS n
           FROM followed_events f WHERE f.active != 0 ORDER BY f.id""").fetchall()
    sections = []
    if follows:
        lines = ["**关注事件**"]
        for fo in follows:
            lang = conn.execute(
                """SELECT COUNT(DISTINCT a.lang) FROM followed_articles fa
                   JOIN articles a ON a.id = fa.article_id WHERE fa.follow_id = ?""",
                (fo["id"],)).fetchone()[0]
            mark = " · 有 AI 分析" if fo["analysis"] else ""
            line = (f"★ {_md_link(fo['title'], _follow_url(conn, fo['id']))}"
                    f"（{fo['n']} 篇 / {lang} 语言{mark}）")
            orig = _follow_orig_url(conn, fo["id"])
            if _site_base() and orig:
                line += f" [原文]({orig})"
            lines.append(line)
            if fo["analysis"]:
                try:
                    a = json.loads(fo["analysis"]).get("analysis") or {}
                    cf = a.get("confirmed_facts") or []
                    if cf:
                        for fact in cf[:2]:
                            lines.append(f"    · {fact.get('text', '')}")
                    else:
                        lines.append("    · AI 分析已生成，暂无已确认事实")
                except Exception:  # noqa: BLE001
                    pass
        sections.append("\n".join(lines))

    topics = build_topics(conn, limit=5)
    if topics:
        lines = ["**专题热点**"]
        for t in topics:
            lines.append(f"◆ {t['name']}（{t['n_articles']} 篇 · {t['n_sources']} 出版方 · "
                         f"{t['n_langs']} 语言 · 热度 {t['heat']:.2f}）")
        sections.append("\n".join(lines))

    official = conn.execute(
        """SELECT id, title, heat FROM events
           WHERE domain = 'politics' AND n_sources = 1
             AND (title LIKE '%习近平%' OR title LIKE '%李强%' OR title LIKE '%政治局%'
                  OR title LIKE '%国务院%' OR title LIKE '%领导人%' OR title LIKE '%会见%'
                  OR title LIKE '%出席%' OR title LIKE '%考察%' OR title LIKE '%讲话%')
           ORDER BY first_ts DESC LIMIT 3""").fetchall()
    if official:
        lines = ["**时政 · 官方动态（单源）**"]
        for i, r in enumerate(official, 1):
            lines.append(f"{i}. {_md_link(r['title'], _event_url(conn, r['id']))}")
        sections.append("\n".join(lines))

    regions = build_regions(conn)
    if regions:
        by_id = {r.get("id"): r for r in regions}
        order = ["mideast", "africa", "latam", "south_asia", "southeast_asia"]
        chosen = [by_id[i] for i in order if i in by_id and by_id[i].get("items")]
        if not chosen:
            chosen = [r for r in regions if r.get("items")][:5]
        lines = ["**区域头条（主要媒体）**"]
        for rg in chosen:
            it = rg["items"][0]
            lines.append(f"• {rg['name']}：{_md_link(it.get('title', ''), it.get('url', ''))}"
                         f"（{it.get('source_name', '')} · {it.get('lang', '')}）")
        base = _site_base()
        if base:
            lines.append(f"[查看全部区域头条]({base}/a/#regions)")
        sections.append("\n".join(lines))

    for d, label in DOMAIN_LABELS:
        rows = conn.execute(
            """SELECT id, title, n_sources, heat FROM events
               WHERE domain = ? AND n_sources >= 2
               ORDER BY heat DESC LIMIT 5""", (d,)).fetchall()
        lines = [f"**{label} · 媒体广度**"]
        if not rows:
            lines.append("暂无多源事件")
        for i, r in enumerate(rows, 1):
            line = (f"{i}. {_md_link(r['title'], _event_url(conn, r['id']))}"
                    f"（{r['n_sources']} 家 · {r['heat']:.2f}）")
            orig = _event_orig_url(conn, r["id"])
            if _site_base() and orig:
                line += f" [原文]({orig})"
            lines.append(line)
        sections.append("\n".join(lines))

    md = "\n\n".join(sections) if sections else "今日暂无事件。"
    base = _site_base()
    if base:
        md += f"\n\n[打开事件观察台 · 网页版]({base}/a/)"
    return {
        "msg_type": "interactive",
        "card": {
            "header": {
                "title": {"tag": "plain_text", "content": f"事件观察台 · 日报 {day}"},
                "template": "green",
            },
            "elements": [
                {"tag": "markdown", "content": md},
                {"tag": "note", "elements": [{"tag": "plain_text",
                                               "content": "点击标题可打开报道原文 · 事件观察台日报"}]},
            ],
        },
    }


def send():
    cfg = load_yaml("push.yml") or {}
    if not (cfg.get("enabled") or os.environ.get("AD_PUSH_ENABLED") == "1"):
        return False
    webhook = (os.environ.get("AD_FEISHU_WEBHOOK") or cfg.get("feishu_webhook") or "").strip()
    if not webhook:
        log("feishu push skipped: empty webhook")
        return False
    conn = db()
    day = now_cn().strftime("%Y-%m-%d")
    payload = build_card(conn, day)
    secret = (os.environ.get("AD_FEISHU_SECRET") or cfg.get("feishu_secret") or "").strip()
    if secret:
        ts = str(int(time.time()))
        string_to_sign = f"{ts}\n{secret}"
        sign = base64.b64encode(
            hmac.new(string_to_sign.encode("utf-8"), digestmod=hashlib.sha256).digest()
        ).decode("utf-8")
        payload["timestamp"] = ts
        payload["sign"] = sign
    try:
        r = requests.post(webhook, json=payload, timeout=30)
        data = r.json() if "json" in r.headers.get("content-type", "") else {}
        code = data.get("code", data.get("StatusCode", 0))
        ok = r.status_code < 300 and code in (0, None)
        log(f"feishu push {'ok' if ok else 'fail'} {r.status_code}: {r.text[:160]}")
        print("feishu push:", "ok" if ok else "fail")
        return ok
    except Exception as e:  # noqa: BLE001
        log(f"feishu push error: {e}")
        print("feishu push error:", e)
        return False


if __name__ == "__main__":
    raise SystemExit(0 if send() else 1)
