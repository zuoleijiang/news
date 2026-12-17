"""项目 A 的飞书推送入口（已停用）。

事件观察台独立于学术日报，不再向飞书推送本项目的任何内容。
保留模块仅用于兼容旧命令；send() 直接成功返回，不发起任何网络请求。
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
from .official import build_official

DOMAIN_LABELS = [("politics", "时政"), ("tech", "科技"), ("society", "社会")]
# 事件观察台独立运营，不接入学术日报的飞书通道。
A_PUSH_ENABLED = False
FEISHU_KEYWORD = "事件观察台"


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

    official = build_official(conn, limit=8)
    if official:
        lines = ["**官方发布（中文官方来源 · 分板块）**"]
        for i, it in enumerate(official, 1):
            tag = "（Google News 聚合）" if it.get("aggregate") else ""
            sec = f"[{it.get('section')}] " if it.get("section") else ""
            lines.append(f"{i}. {sec}{_md_link(it.get('title', ''), it.get('url', ''))}"
                         f"（{it.get('source_name', '')}{tag}）")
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
    md = f"{FEISHU_KEYWORD} · 事件观察台日报 {day}\n\n" + md
    base = _site_base()
    if base:
        md += f"\n\n[打开事件观察台 · 网页版]({base}/a/)"
    elements = [{"tag": "markdown", "content": md}]
    if base:
        elements.append({"tag": "action", "actions": [
            {"tag": "button", "type": "primary",
             "text": {"tag": "plain_text", "content": "进入网页版"}, "url": f"{base}/a/"}]})
    elements.append({"tag": "note", "elements": [{"tag": "plain_text",
                                                   "content": "点击标题可打开报道原文 · 事件观察台日报"}]})
    return {
        "msg_type": "interactive",
        "card": {
            "header": {
                "title": {"tag": "plain_text", "content": f"{FEISHU_KEYWORD} · 事件观察台 · 日报 {day}"},
                "template": "green",
            },
            "elements": elements,
        },
    }


def _feishu_targets(cfg: dict, allow_stable: bool = True) -> list[tuple[str, str, str]]:
    """返回本次要推送的飞书目标；A 项目只允许测试版。"""
    target = (os.environ.get("AD_PUSH_TARGET") or "auto").strip().lower()
    test_webhook = (os.environ.get("AD_FEISHU_WEBHOOK") or cfg.get("feishu_webhook") or "").strip()
    test_secret = (os.environ.get("AD_FEISHU_SECRET") or cfg.get("feishu_secret") or "").strip()
    stable_webhook = os.environ.get("AD_FEISHU_WEBHOOK_STABLE", "").strip()
    stable_secret = os.environ.get("AD_FEISHU_SECRET_STABLE", "").strip()
    mapping = {"test": (test_webhook, test_secret), "stable": (stable_webhook, stable_secret)}
    if not allow_stable:
        wanted = ["test"]
    elif target == "both":
        wanted = ["test", "stable"]
    elif target in mapping:
        wanted = [target]
    else:
        wanted = ["stable"] if stable_webhook else ["test"]
    out = []
    for name in wanted:
        webhook, secret = mapping[name]
        if not webhook:
            log(f"feishu {name} skipped: empty webhook")
            continue
        out.append((name, webhook, secret))
    return out


def _post_feishu(name: str, webhook: str, secret: str, payload: dict) -> bool:
    body = dict(payload)
    if secret:
        ts = str(int(time.time()))
        string_to_sign = f"{ts}\n{secret}"
        sign = base64.b64encode(
            hmac.new(string_to_sign.encode("utf-8"), digestmod=hashlib.sha256).digest()
        ).decode("utf-8")
        body["timestamp"] = ts
        body["sign"] = sign
    try:
        r = requests.post(webhook, json=body, timeout=30)
        data = r.json() if "json" in r.headers.get("content-type", "") else {}
        code = data.get("code", data.get("StatusCode", 0))
        ok = r.status_code < 300 and code in (0, None)
        log(f"feishu[{name}] push {'ok' if ok else 'fail'} {r.status_code}: {r.text[:160]}")
        print(f"feishu[{name}] push:", "ok" if ok else "fail")
        return ok
    except Exception as e:  # noqa: BLE001
        log(f"feishu[{name}] push error: {e}")
        print(f"feishu[{name}] push error:", e)
        return False


def send():
    if not A_PUSH_ENABLED:
        log("event-watch Feishu push disabled: project A is independent")
        print("event-watch Feishu push disabled")
        return True
    cfg = load_yaml("push.yml") or {}
    if not (cfg.get("enabled") or os.environ.get("AD_PUSH_ENABLED") == "1"):
        return False
    targets = _feishu_targets(cfg, allow_stable=False)
    if not targets:
        log("feishu push skipped: no configured target")
        return False
    conn = db()
    day = now_cn().strftime("%Y-%m-%d")
    payload = build_card(conn, day)
    return all([_post_feishu(name, webhook, secret, payload) for name, webhook, secret in targets])


if __name__ == "__main__":
    raise SystemExit(0 if send() else 1)
