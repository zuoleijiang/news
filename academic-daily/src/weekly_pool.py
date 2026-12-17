"""每天把国内科技新闻候选追加到周报候选池，避免 RSS 只保留最近条目导致周报空白。"""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import weekly
from .common import DATA, log, now_cn

POOL_PATH = DATA / "weekly_domestic_pool.json"


def _load():
    try:
        d = json.loads(POOL_PATH.read_text(encoding="utf-8"))
        if isinstance(d, list):
            return d
        if isinstance(d, dict):
            return d.get("items") or []
    except Exception:  # noqa: BLE001
        pass
    return []


def _save(items):
    POOL_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = POOL_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps({"updated_at": now_cn().strftime("%Y-%m-%d %H:%M:%S"),
                               "items": items}, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(POOL_PATH)


def update_pool(days: int = 2) -> int:
    fresh = weekly.fetch_all(days=days)
    fresh = [it for it in fresh if (it.get("source") or "").strip() in weekly.DOMESTIC_SOURCES]
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=30)
    existing = _load()
    merged = {}
    for it in existing:
        iso = it.get("published_iso") or ""
        try:
            dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            if dt < cutoff:
                continue
        except Exception:  # noqa: BLE001
            pass
        k = it.get("_key") or it.get("url") or it.get("title")
        if k:
            merged[k] = it
    added = 0
    for it in fresh:
        k = it.get("_key") or it.get("url") or it.get("title")
        if not k:
            continue
        rec = {kk: vv for kk, vv in it.items() if kk != "_dt"}
        if k not in merged:
            added += 1
        merged[k] = rec
    out = sorted(merged.values(), key=lambda x: x.get("published_iso") or "", reverse=True)
    _save(out)
    log(f"weekly domestic pool: fresh={len(fresh)} added={added} total={len(out)}")
    print(f"weekly domestic pool: fresh={len(fresh)} added={added} total={len(out)}")
    return len(out)


if __name__ == "__main__":
    update_pool()
