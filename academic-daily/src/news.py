"""项目 B：科研新闻与行业动态（非论文，只做补充栏目）。"""
from __future__ import annotations

import concurrent.futures as cf
import re
import socket
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import requests
import yaml
from lxml import etree

from .common import CONFIG, log


def parse_dt(s: str):
    if not s:
        return None
    try:
        dt = parsedate_to_datetime(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:  # noqa: BLE001
        pass
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:  # noqa: BLE001
        return None

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124 Safari/537.36")


def _cfg():
    with open(CONFIG / "news_sources.yml", "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _session(proxy: str | None):
    s = requests.Session()
    s.headers.update({"User-Agent": UA})
    if proxy:
        hostport = proxy.replace("http://", "").replace("https://", "").split("/")[0]
        host, _, port = hostport.partition(":")
        try:
            with socket.create_connection((host, int(port or 80)), timeout=1):
                s.proxies.update({"http": proxy, "https": proxy})
        except Exception:  # noqa: BLE001
            pass
    return s


def _clean(s: str, n: int = 400) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = re.sub(r"&[a-z]+;", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:n] + ("…" if len(s) > n else "")


def _parse(content: bytes, max_items: int = 40) -> list[dict]:
    parser = etree.XMLParser(recover=True, huge_tree=True, resolve_entities=False)
    try:
        root = etree.fromstring(content, parser)
    except Exception:  # noqa: BLE001
        return []
    items = root.xpath('//*[local-name()="item" or local-name()="entry"]')[:max_items]
    out = []
    for e in items:
        def local(name):
            for c in e:
                if c.tag.split("}")[-1].lower() == name and (c.text or "").strip():
                    return c.text.strip()
            return ""

        title = _clean(local("title"), 200)
        link = local("link")
        if not link:
            for c in e:
                if c.tag.split("}")[-1].lower() == "link":
                    link = (c.get("href") or "").strip()
                    if link:
                        break
        desc = _clean(local("description") or local("summary") or local("content"), 400)
        pub = local("pubdate") or local("published") or local("updated") or local("date")
        if title:
            out.append({"title": title, "url": link, "summary": desc, "published": pub})
    return out


def fetch_news(days: int | None = None, max_items: int | None = None) -> list[dict]:
    cfg = _cfg()
    days = days or int(cfg.get("days", 4))
    max_items = max_items or int(cfg.get("max_items", 8))
    proxy = cfg.get("proxy")
    since = datetime.now(timezone.utc) - timedelta(days=days)
    kws = [k.lower() for k in (cfg.get("keywords") or [])]
    integrity_kws = [k.lower() for k in (cfg.get("integrity_keywords") or [])]
    excl = [k.lower() for k in (cfg.get("exclude") or [])]
    feeds = cfg.get("feeds") or []

    def one(feed):
        try:
            s = _session(proxy)
            r = s.get(feed["url"], timeout=(10, 25))
            if r.status_code != 200:
                return []
            items = _parse(r.content)
        except Exception as e:  # noqa: BLE001
            log(f"news feed failed {feed.get('name')}: {e}")
            return []
        res = []
        for it in items:
            text = (it["title"] + " " + it["summary"]).lower()
            if any(x in text for x in excl):
                continue
            title_low = (it["title"] or "").lower()
            is_integrity = bool(feed.get("always")) or any(k in title_low for k in integrity_kws)
            if not feed.get("always") and not any(k in text for k in kws) and not any(k in text for k in integrity_kws):
                continue
            dt = parse_dt(it["published"])
            if dt and dt < since:
                continue
            it["source"] = feed.get("name", "")
            it["integrity"] = is_integrity
            it["published_iso"] = dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if dt else ""
            res.append(it)
        return res

    out = []
    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        for res in ex.map(one, feeds):
            out.extend(res)

    # 按标题去重
    seen, uniq = set(), []
    for it in out:
        k = re.sub(r"\W+", "", it["title"].lower())[:80]
        if k in seen:
            continue
        seen.add(k)
        uniq.append(it)
    uniq.sort(key=lambda x: x.get("published_iso") or "", reverse=True)
    log(f"news fetched: {len(uniq)} matched, returning {min(len(uniq), max_items)}")
    return uniq[:max_items]
