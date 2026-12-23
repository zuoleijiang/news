"""共用工具：路径、配置、数据库、HTTP、文本。"""
from __future__ import annotations

import hashlib
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config"
DATA = ROOT / "data"
OUT = DATA / "out"
EVENTS_OUT = OUT / "events"
DB_PATH = DATA / "events.db"
LOG_PATH = DATA / "run.log"

for _p in (DATA, OUT, EVENTS_OUT):
    _p.mkdir(parents=True, exist_ok=True)

UA = "EventWatch/0.1 (personal research digest)"


def load_yaml(name: str):
    with open(CONFIG / name, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


import socket
import time

_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"


def _proxy() -> str | None:
    """配置里的代理；仅在本机端口可连时启用，否则直连。"""
    try:
        cfg = load_yaml("sources.yml") or {}
        p = (cfg.get("proxy") or "").strip()
    except Exception:  # noqa: BLE001
        return None
    if not p:
        return None
    hostport = p.replace("http://", "").replace("https://", "").split("/")[0]
    host, _, port = hostport.partition(":")
    try:
        with socket.create_connection((host, int(port or 80)), timeout=1):
            return p
    except Exception:  # noqa: BLE001
        return None


_PROXY = None


def session() -> requests.Session:
    global _PROXY
    if _PROXY is None:
        _PROXY = _proxy()
    s = requests.Session()
    s.headers.update({"User-Agent": _UA})
    if _PROXY:
        s.proxies.update({"http": _PROXY, "https": _PROXY})
    return s


def get(s, url, *, params=None, tries=2, timeout=(8, 15)):
    last = None
    for i in range(tries):
        try:
            r = s.get(url, params=params, timeout=timeout)
            if r.status_code == 200:
                return r
            last = f"HTTP {r.status_code}"
        except Exception as e:  # noqa: BLE001
            last = str(e)
        time.sleep(1.5 + i)
    raise RuntimeError(f"GET failed {url}: {last}")


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS articles(
      id TEXT PRIMARY KEY, source_id TEXT, title TEXT, summary TEXT, url TEXT,
      published TEXT, fetched TEXT, lang TEXT, country TEXT, mtype TEXT, weight REAL
    );
    CREATE TABLE IF NOT EXISTS events(
      id TEXT PRIMARY KEY, title TEXT, n_sources INTEGER, n_articles INTEGER,
      heat REAL, countries TEXT, first_ts TEXT, last_ts TEXT, built TEXT
    );
    CREATE TABLE IF NOT EXISTS event_articles(
      event_id TEXT, article_id TEXT, PRIMARY KEY (event_id, article_id)
    );
    CREATE TABLE IF NOT EXISTS community(
      id TEXT PRIMARY KEY, title TEXT, url TEXT, points INTEGER, comments INTEGER,
      created TEXT, source TEXT
    );
    CREATE TABLE IF NOT EXISTS followed_events(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      title TEXT, seed_event_id TEXT, keywords TEXT, seed_articles TEXT,
      created TEXT, last_refresh TEXT, last_analysis TEXT, auto_daily INTEGER DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS followed_articles(
      follow_id INTEGER, article_id TEXT, confidence REAL, source TEXT, added TEXT,
      PRIMARY KEY (follow_id, article_id)
    );
    CREATE TABLE IF NOT EXISTS followed_topics(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      topic_id TEXT UNIQUE,
      name TEXT,
      active INTEGER DEFAULT 1,
      created TEXT,
      unfollowed_at TEXT
    );
    CREATE TABLE IF NOT EXISTS domain_cache(
      key TEXT PRIMARY KEY, domain TEXT, tags TEXT, ts TEXT
    );
    CREATE TABLE IF NOT EXISTS translations(
      article_id TEXT PRIMARY KEY, zh_title TEXT, zh_summary TEXT, model TEXT, ts TEXT
    );
    CREATE TABLE IF NOT EXISTS source_health(
      source_id TEXT PRIMARY KEY, last_attempt TEXT, last_success TEXT,
      status TEXT, n_items INTEGER DEFAULT 0, error TEXT
    );
    CREATE TABLE IF NOT EXISTS custom_topics(
      id TEXT PRIMARY KEY, name TEXT, terms TEXT, active INTEGER DEFAULT 1, created TEXT
    );
    CREATE TABLE IF NOT EXISTS auto_topics(
      id TEXT PRIMARY KEY, name TEXT, anchors TEXT, terms TEXT, reason TEXT, updated TEXT
    );
    CREATE TABLE IF NOT EXISTS disabled_topics(
      topic_id TEXT PRIMARY KEY, name TEXT, source TEXT, disabled_at TEXT
    );
    CREATE TABLE IF NOT EXISTS topic_briefs(
      topic_id TEXT PRIMARY KEY, brief TEXT, model TEXT, ts TEXT
    );
    CREATE TABLE IF NOT EXISTS llm_cache(
      feature TEXT, cache_key TEXT, payload TEXT, model TEXT, prompt_version TEXT,
      created TEXT, expires TEXT, PRIMARY KEY(feature, cache_key)
    );
    CREATE TABLE IF NOT EXISTS llm_call_log(
      id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, feature TEXT, model TEXT, status TEXT,
      prompt_tokens INTEGER DEFAULT 0, completion_tokens INTEGER DEFAULT 0,
      duration_ms INTEGER DEFAULT 0, cache_hit INTEGER DEFAULT 0, detail TEXT
    );
    """)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(events)")}
    if "domain" not in cols:
        conn.execute("ALTER TABLE events ADD COLUMN domain TEXT")
    if "community_heat" not in cols:
        conn.execute("ALTER TABLE events ADD COLUMN community_heat REAL DEFAULT 0")
    if "community_sources" not in cols:
        conn.execute("ALTER TABLE events ADD COLUMN community_sources TEXT")
    if "community_items" not in cols:
        conn.execute("ALTER TABLE events ADD COLUMN community_items TEXT")
    ccols = {r[1] for r in conn.execute("PRAGMA table_info(community)")}
    if "source_id" not in ccols:
        conn.execute("ALTER TABLE community ADD COLUMN source_id TEXT")
    if "lang" not in ccols:
        conn.execute("ALTER TABLE community ADD COLUMN lang TEXT")
    if "discussion_score" not in ccols:
        conn.execute("ALTER TABLE community ADD COLUMN discussion_score REAL DEFAULT 0")
    if "tags" not in cols:
        conn.execute("ALTER TABLE events ADD COLUMN tags TEXT")
    fcols = {r[1] for r in conn.execute("PRAGMA table_info(followed_events)")}
    if "analysis" not in fcols:
        conn.execute("ALTER TABLE followed_events ADD COLUMN analysis TEXT")
    if "active" not in fcols:
        conn.execute("ALTER TABLE followed_events ADD COLUMN active INTEGER DEFAULT 1")
    if "unfollowed_at" not in fcols:
        conn.execute("ALTER TABLE followed_events ADD COLUMN unfollowed_at TEXT")
    if "analysis_sig" not in fcols:
        conn.execute("ALTER TABLE followed_events ADD COLUMN analysis_sig TEXT")
    ecols = {r[1] for r in conn.execute("PRAGMA table_info(events)")}
    if "n_reposts" not in ecols:
        conn.execute("ALTER TABLE events ADD COLUMN n_reposts INTEGER DEFAULT 0")
    acols = {r[1] for r in conn.execute("PRAGMA table_info(articles)")}
    if "is_repost" not in acols:
        conn.execute("ALTER TABLE articles ADD COLUMN is_repost INTEGER DEFAULT 0")
    if "repost_root" not in acols:
        conn.execute("ALTER TABLE articles ADD COLUMN repost_root TEXT")
    # 兼容旧版“停用即把 custom_topics.active 置 0”的数据：补登记到统一停用表，主页可恢复。
    try:
        conn.execute(
            "INSERT OR IGNORE INTO disabled_topics(topic_id,name,source,disabled_at) "
            "SELECT id,name,'手动创建',COALESCE(created,'') FROM custom_topics WHERE active=0")
        conn.commit()
    except Exception:  # noqa: BLE001
        pass
    return conn


def log(msg: str) -> None:
    line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(line + "\n")


CN_TZ = ZoneInfo("Asia/Shanghai")


def now_cn() -> datetime:
    return datetime.now(CN_TZ)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def to_local(dt: datetime) -> str:
    """统一按北京时间展示（数据库仍保存 UTC）。"""
    return dt.astimezone(CN_TZ).strftime("%m-%d %H:%M")


def parse_dt(s: str) -> datetime | None:
    if not s:
        return None
    s = s.strip()
    fmts = ["%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S %Z",
            "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S"]
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:  # noqa: BLE001
        pass
    for f in fmts:
        try:
            dt = datetime.strptime(s, f)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:  # noqa: BLE001
            continue
    return None


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


STOP = set("""a an the of for and or in on to with by from at as is are was were be been being
this that these those we our their its it they he she his her has have had will would can could
said says after before over under about into out up down more most new news say report reports
""".split())


def tokens(title: str) -> set:
    t = (title or "").lower()
    if re.search(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", t):
        t = re.sub(r"[^\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", "", t)
        return {t[i:i + 2] for i in range(len(t) - 1)}
    t = re.sub(r"[^a-zа-яё\u0600-\u06ff\u00c0-\u024f\s\d]", " ", t)
    return {w for w in t.split() if len(w) > 2 and w not in STOP}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def fingerprint(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8", "ignore")).hexdigest()[:16]


def load_env_file(path: Path | None = None) -> None:
    """读取 projects/llm.env（每行 KEY=VALUE），不覆盖已有环境变量。"""
    import os

    p = path or (ROOT.parent / "llm.env")
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and v and k not in os.environ:
            os.environ[k] = v
