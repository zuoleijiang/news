"""中文官方来源轨与来源健康摘要（轻量，不依赖外部服务）。"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from .common import load_yaml


def build_official(conn, days: int = 2, limit: int = 8) -> list[dict]:
    try:
        ids = set((load_yaml("official_sources.yml") or {}).get("sources") or [])
    except Exception:  # noqa: BLE001
        ids = set()
    if not ids:
        return []
    try:
        src_cfg = {s["id"]: s for s in ((load_yaml("sources.yml") or {}).get("sources") or [])}
    except Exception:  # noqa: BLE001
        src_cfg = {}
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = conn.execute(
        "SELECT * FROM articles WHERE published >= ? ORDER BY published DESC", (since,)).fetchall()
    out, seen, seen_urls = [], set(), set()
    for r in rows:
        sid = r["source_id"]
        if sid not in ids:
            continue
        key = re.sub(r"\W+", "", (r["title"] or "").lower())[:90]
        url_key = (r["url"] or "").strip().lower()
        if not key or key in seen or (url_key and url_key in seen_urls):
            continue
        seen.add(key)
        if url_key:
            seen_urls.add(url_key)
        s = src_cfg.get(sid, {})
        out.append({
            "id": r["id"], "source_id": sid,
            "source_name": s.get("name") or sid,
            "title": r["title"] or "", "url": r["url"] or "",
            "published": r["published"] or "", "lang": r["lang"] or "",
            "aggregate": sid == "google_news_cn",
        })
        if len(out) >= limit:
            break
    return out


def build_source_health(conn, limit: int = 20) -> dict:
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM source_health ORDER BY CASE status WHEN 'ok' THEN 0 ELSE 1 END, source_id").fetchall()]
    except Exception:  # noqa: BLE001
        rows = []
    try:
        src_cfg = {s["id"]: s.get("name") or s["id"] for s in ((load_yaml("sources.yml") or {}).get("sources") or [])}
    except Exception:  # noqa: BLE001
        src_cfg = {}
    for r in rows:
        r["source_name"] = src_cfg.get(r.get("source_id"), r.get("source_id"))
    total = len(rows)
    ok = sum(1 for r in rows if r.get("status") == "ok")
    errors = [r for r in rows if r.get("status") not in ("ok", "empty")][:limit]
    empty = [r for r in rows if r.get("status") == "empty"][:limit]
    return {"total": total, "ok": ok, "errors": errors, "empty": empty}
