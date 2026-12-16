"""共用工具：配置加载、数据库、HTTP、文本归一化。"""
from __future__ import annotations

import csv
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
DB_PATH = DATA / "acad.db"
LOG_PATH = DATA / "run.log"

for _p in (DATA, OUT):
    _p.mkdir(parents=True, exist_ok=True)

UA = "AcademicDaily/0.1 (personal research digest; contact: local)"


# ---------------------------------------------------------------- 配置

def load_yaml(name: str) -> dict:
    with open(CONFIG / name, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def norm_name(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def load_journals() -> dict:
    """返回 {规范化刊名: {tier, weight, fit, use}}"""
    out = {}
    with open(CONFIG / "journals.csv", "r", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            key = norm_name(row["journal"])
            out[key] = {
                "journal": row["journal"],
                "tier": row["tier"],
                "weight": float(row["weight"]),
                "fit": row["fit"],
                "use": row["use"],
            }
    return out


# ---------------------------------------------------------------- HTTP

def session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": UA})
    return s


def get(s: requests.Session, url: str, *, params=None, tries: int = 4, timeout: int = 60):
    last = None
    for i in range(tries):
        try:
            r = s.get(url, params=params, timeout=timeout)
            if r.status_code == 200:
                return r
            last = f"HTTP {r.status_code}"
        except Exception as e:  # noqa: BLE001
            last = str(e)
        time.sleep(2 + 2 * i)
    raise RuntimeError(f"GET failed {url}: {last}")


# ---------------------------------------------------------------- 文本

def norm_title(t: str) -> str:
    t = (t or "").lower()
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"[^a-z0-9α-ω\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def fingerprint(t: str) -> str:
    return hashlib.sha1(norm_title(t).encode("utf-8")).hexdigest()[:16]


STOP = set("a an the of for and or in on to with by from at as is are was were be been "
           "using via into that this these those we our their its it".split())


def tokens(t: str) -> set:
    return {w for w in norm_title(t).split() if len(w) > 2 and w not in STOP}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


# ---------------------------------------------------------------- 数据库

SCHEMA = """
CREATE TABLE IF NOT EXISTS items(
  id TEXT PRIMARY KEY,
  domain TEXT, source TEXT, external_id TEXT, doi TEXT,
  title TEXT, abstract TEXT, journal TEXT, pub_date TEXT,
  pub_type TEXT, url TEXT, authors TEXT,
  priority TEXT, matched TEXT, tech_signals TEXT,
  tier TEXT, score REAL, selected INTEGER DEFAULT 0,
  first_seen TEXT
);
CREATE TABLE IF NOT EXISTS runs(
  run_id TEXT PRIMARY KEY, started TEXT, fetched INTEGER,
  kept INTEGER, selected INTEGER, note TEXT
);
CREATE INDEX IF NOT EXISTS idx_items_title ON items(title);
CREATE INDEX IF NOT EXISTS idx_items_pubdate ON items(pub_date);
"""


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def log(msg: str) -> None:
    line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(line + "\n")


CN_TZ = ZoneInfo("Asia/Shanghai")


def now_cn() -> datetime:
    return datetime.now(CN_TZ)


def today() -> str:
    return now_cn().strftime("%Y-%m-%d")


def days_ago(n: int) -> str:
    return (now_cn() - timedelta(days=n)).strftime("%Y-%m-%d")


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
