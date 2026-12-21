"""手机推送：ntfy 或飞书自定义机器人 Webhook。

配置 config/push.yml：
  enabled: true
  channel: feishu        # feishu | ntfy
  feishu_webhook: https://open.feishu.cn/open-apis/bot/v2/hook/xxxx
  feishu_secret: ""      # 机器人开启"签名校验"时填；用关键词/白名单可留空
  server: https://ntfy.sh
  topic: xxx
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import time
from datetime import datetime, timedelta

import requests

from .common import ROOT, load_yaml, log, now_cn

LIMIT = 3800
FEISHU_KEYWORD = "lilab学术日报"
DISPLAY_NAME = "Lilab学术日报"


def _stable_allowed() -> bool:
    return os.environ.get("AD_ALLOW_STABLE_PUSH", "").strip().lower() in ("1", "true", "yes")


def _target_mode() -> str:
    return (os.environ.get("AD_PUSH_TARGET") or "auto").strip().lower()


def _gate_path():
    return ROOT / "data" / "push_gate.json"


def _read_gate() -> dict:
    try:
        return json.loads(_gate_path().read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001
        return {}


def _daily_push_allowed(kind: str, now=None) -> bool:
    now = now or now_cn()
    # 定时任务提前到 08:20 启动；在 08:15-08:30 之间等待到 08:30，避免调度提前或处理过快导致错过窗口
    if now.hour == 8 and 15 <= now.minute < 30:
        try:
            target = now.replace(minute=30, second=0, microsecond=0)
            wait_s = (target - now).total_seconds()
            if 0 < wait_s <= 15 * 60:
                log(f"waiting for daily 08:30 window ({wait_s:.0f}s)")
                time.sleep(wait_s + 1)
                now = now_cn()
        except Exception as e:  # noqa: BLE001
            log(f"daily window wait failed: {e}")
    if now.hour < 8 or (now.hour == 8 and now.minute < 30):
        log(f"feishu {kind} skipped: before daily 08:30 window ({now.strftime('%H:%M')})")
        return False
    gate = _read_gate()
    if gate.get(kind) == now.strftime("%Y-%m-%d"):
        log(f"feishu {kind} skipped: already pushed today")
        return False
    return True


def _mark_daily_push(kind: str, now=None) -> None:
    now = now or now_cn()
    gate = _read_gate()
    gate[kind] = now.strftime("%Y-%m-%d")
    try:
        _gate_path().parent.mkdir(parents=True, exist_ok=True)
        _gate_path().write_text(json.dumps(gate, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        log(f"push gate write failed: {e}")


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


def _show_date() -> str:
    return now_cn().strftime("%Y-%m-%d")


def _item_block(i: int, r: dict) -> str:
    lines = [f"{i}. {r.get('title', '')}"]
    if r.get("resolution"):
        lines[0] += f" [{r['resolution']:.1f} Å]"
    if r.get("takeaway"):
        lines.append(f"   {r['takeaway']}")
    link = (f"https://doi.org/{r['doi']}" if r.get("doi")
            else (r.get("url") or ""))
    if link:
        lines.append(f"   {link}")
    return "\n".join(lines)


def build_messages(selected: list, stats: dict, day: str) -> list[str]:
    head = f"{DISPLAY_NAME} {day} · 共 {stats.get('selected', len(selected))} 条"
    blocks = [head] + [_item_block(i, r) for i, r in enumerate(selected, 1)]
    msgs, cur = [], ""
    for b in blocks:
        cand = (cur + "\n\n" + b) if cur else b
        if len(cand.encode("utf-8")) > LIMIT and cur:
            msgs.append(cur)
            cur = b
        else:
            cur = cand
    if cur:
        msgs.append(cur)
    return msgs


def _short_authors(authors: str, limit: int = 3) -> str:
    import re
    names = [x.strip() for x in re.split(r"[,;，；]", authors or "") if x.strip()]
    if not names:
        return ""
    suffix = " 等" if len(names) > limit else ""
    return "、".join(names[:limit]) + suffix


def _one_sentence(text: str, limit: int = 120) -> str:
    import re
    s = re.sub(r"\s+", " ", (text or "").strip())
    if not s:
        return ""
    m = re.match(r"(.+?[。！？!?.])(?:\s|$)", s)
    return (m.group(1) if m else s)[:limit]


def _is_preprint_item(r: dict) -> bool:
    if r.get("is_preprint"):
        return True
    if (r.get("source") or "").lower() == "arxiv":
        return True
    return "preprint" in (r.get("pub_type") or "").lower()


def _feishu_item_block(i: int, r: dict, include_summary: bool = True) -> str:
    title = r.get("title", "")
    if r.get("resolution"):
        title += f" [{r['resolution']:.1f} Å]"
    link = (f"https://doi.org/{r['doi']}" if r.get("doi")
            else (r.get("url") or ""))
    head = f"[{title}]({link})" if link else title
    block = f"**{i}. {head}**"
    authors = _short_authors(r.get("authors") or "")
    if authors:
        block += f"\n作者：{authors}"
    if include_summary:
        summary = _one_sentence(r.get("takeaway") or r.get("abstract") or "")
        if summary:
            block += f"\n摘要：{summary}"
    return block


def _web_action(url: str, text: str = "进入网页版") -> dict:
    return {"tag": "action", "actions": [
        {"tag": "button", "type": "primary",
         "text": {"tag": "plain_text", "content": text}, "url": url}]}


def _feishu_card(selected: list, stats: dict, day: str, news_items: list | None = None,
                 keyword: str | None = None, display_name: str | None = None,
                 web_url: str | None = None, include_summary: bool = True) -> dict:
    kw = keyword or FEISHU_KEYWORD
    disp = display_name or DISPLAY_NAME
    news_items = news_items or []
    base = _site_base()
    web = web_url if web_url is not None else (f"{base}/b/latest.html" if base else "")
    published_all = [r for r in selected if not _is_preprint_item(r)]
    preprints_all = [r for r in selected if _is_preprint_item(r)]
    priority = _select_push_items(selected)
    shown = priority
    remaining = max(0, len(selected) - len(shown))
    published = [r for r in shown if not _is_preprint_item(r)]
    preprints = [r for r in shown if _is_preprint_item(r)]
    total = len(selected)
    if not shown:
        md = f"**{disp} {day}**\n\n今天没有可展示的新条目。"
    else:
        blocks = []
        hib_pub = [r for r in published if r.get("domain") == "B5"]
        hib_pre = [r for r in preprints if r.get("domain") == "B5"]
        other_pub = [r for r in published if r.get("domain") != "B5"]
        other_pre = [r for r in preprints if r.get("domain") != "B5"]
        if hib_pub:
            blocks.append(f"**核糖体休眠 · 已发表（{len(hib_pub)}）**")
            blocks.extend(_feishu_item_block(i, r, include_summary) for i, r in enumerate(hib_pub, 1))
        if hib_pre:
            blocks.append(f"**核糖体休眠 · 预印本（{len(hib_pre)}，未经同行评审）**")
            blocks.extend(_feishu_item_block(i, r, include_summary) for i, r in enumerate(hib_pre, 1))
        if other_pub:
            blocks.append(f"**已发表论文（{len(other_pub)}）**")
            blocks.extend(_feishu_item_block(i, r, include_summary) for i, r in enumerate(other_pub, 1))
        if other_pre:
            blocks.append(f"**预印本（{len(other_pre)}，未经同行评审）**")
            blocks.extend(_feishu_item_block(i, r, include_summary) for i, r in enumerate(other_pre, 1))
        md = "\n\n".join(blocks)
        if remaining > 0:
            link = f"[查看所有文章]({web})" if web else "请到网页版查看所有文章"
            md += f"\n\n还有 {remaining} 篇未展示，{link}。"
        md = (f"**{disp} {day} · 共 {total} 条 · 展示 {len(shown)} 条"
              f"（已发表 {len(published)} · 预印本 {len(preprints)}）**\n\n" + md)
    elements = [{"tag": "markdown", "content": md}]
    if web:
        elements.append(_web_action(web, "查看所有文章" if remaining > 0 else "进入网页版"))
    elements.append({"tag": "note", "elements": [{"tag": "plain_text", "content": kw}]})
    return {
        "msg_type": "interactive",
        "card": {
            "header": {
                "title": {"tag": "plain_text",
                          "content": f"{disp} {day} · 共 {total} 条 · 展示 {len(shown)} 条"
                                     f"（已发表 {len(published)} · 预印本 {len(preprints)}）"},
                "template": "blue",
            },
            "elements": elements,
        },
    }


def _select_push_items(selected: list) -> list:
    """飞书卡片最多展示 15 条：B5 休眠优先，B2 线粒体不展示。"""
    priority = [r for r in selected if r.get("domain") == "B5"]
    priority += [r for r in selected if r.get("domain") not in ("B5", "B2")]
    return priority[:15]


def _latest_pub_items(selected: list) -> list:
    """只选择当日（若源数据还没有当天日期，则取本批最新发布日期）的论文。"""
    today = now_cn().strftime("%Y-%m-%d")
    dated = []
    for r in selected:
        d = (r.get("pub_date") or "").strip()[:10]
        if len(d) == 10 and d <= today:
            dated.append((r, d))
    if not dated:
        return []
    latest = max(d for _, d in dated)
    return [r for r, d in dated if d == latest]


_RIBOSOME_DIRECT_RE = re.compile(
    r"\bribosom\w*\b|\brrna\b|\bribosomal[- ]protein\w*\b|\br[- ]protein\w*\b|"
    r"\bpolysom\w*\b|\bmonosom\w*\b|\bmitoribosom\w*\b|\bchlororibosom\w*\b|"
    r"\b(?:70|80|55|28|18|16|23|5)s\b|\braia\b|\byfia\b|\bhpf\b|\brmf\b|"
    r"\bstm1\b|\bbalon\b|\betta\b",
    re.I,
)


def _direct_ribosome_items(selected: list) -> list:
    """稳定版只保留标题直接涉及核糖体/核糖体亚基或 B5 核糖体休眠的条目。"""
    out = []
    for r in selected:
        title = r.get("title") or ""
        if r.get("domain") == "B5" or _RIBOSOME_DIRECT_RE.search(title):
            out.append(r)
    return out


_NEMATODE_DIRECT_RE = re.compile(
    r"caenorhabditis|\bc\.?\s*elegans\b|\belegans\b|\bnematod\w*\b|\bnematicid\w*\b|"
    r"\bworm(?:s)?\b|\bpristionchus\b|\bsteinernema\b|\bheterorhabditis\b|"
    r"\bbrugia\b|\bonchocerca\b|\bascaris\b|\btrichinella\b|\bhaemonchus\b|"
    r"\bteladorsagia\b|\bpanagrellus\b|\bplectus\b|\boscheius\b|\bmesorhabditis\b",
    re.I,
)


def _direct_nematode_items(selected: list) -> list:
    """ZhangLab 稳定版只保留与线虫/秀丽线虫直接相关的条目。"""
    out = []
    for r in selected:
        text = " ".join([
            r.get("title") or "",
            r.get("takeaway") or "",
            r.get("abstract") or "",
            " ".join(r.get("points") or []),
        ])
        if _NEMATODE_DIRECT_RE.search(text):
            out.append(r)
    return out


def _push_seen_path():
    return ROOT / "data" / "push_seen.json"


def _push_key(r: dict) -> str:
    return (r.get("doi") or r.get("url") or (r.get("title") or "").lower()[:120]).strip().lower()


def _read_push_seen() -> dict:
    try:
        return json.loads(_push_seen_path().read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001
        return {}


def _filter_incremental(selected: list, scope: str) -> list:
    seen = _read_push_seen()
    project = scope.split("_", 1)[0]
    # 稳定版只看自己的历史；测试版同时避开稳定版和测试版已推过的文章，
    # 避免测试卡片重复展示已经看过的内容，同时不让测试推送消耗稳定版名额。
    if scope.endswith("_test"):
        blocked_prefixes = (project + "_stable", project + "_test")
    else:
        blocked_prefixes = (scope,)
    blocked = set()
    for key in seen:
        if "|" not in key:
            continue
        pre, art = key.split("|", 1)
        if pre in blocked_prefixes:
            blocked.add(art)
    out = []
    for r in selected:
        if _push_key(r) in blocked:
            continue
        out.append(r)
    return out


def _mark_push_seen(shown: list, scope: str) -> None:
    seen = _read_push_seen()
    today = now_cn().strftime("%Y-%m-%d")
    for r in shown:
        seen[f"{scope}|{_push_key(r)}"] = today
    try:
        _push_seen_path().parent.mkdir(parents=True, exist_ok=True)
        _push_seen_path().write_text(json.dumps(seen, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        log(f"push seen write failed: {e}")


def _feishu_targets(cfg: dict, allow_stable: bool = True) -> list[tuple[str, str, str]]:
    """返回本次要推送的飞书目标：test / stable（仅每日学术报告允许 stable）。"""
    target = (os.environ.get("AD_PUSH_TARGET") or "auto").strip().lower()
    test_webhook = (os.environ.get("AD_FEISHU_WEBHOOK") or cfg.get("feishu_webhook") or "").strip()
    test_secret = (os.environ.get("AD_FEISHU_SECRET") or cfg.get("feishu_secret") or "").strip()
    stable_webhook = os.environ.get("AD_FEISHU_WEBHOOK_STABLE", "").strip()
    stable_secret = os.environ.get("AD_FEISHU_SECRET_STABLE", "").strip()
    mapping = {
        "test": (test_webhook, test_secret),
        "stable": (stable_webhook, stable_secret),
    }
    if not allow_stable:
        wanted = ["test"]
    elif target == "both":
        wanted = ["test", "stable"]
    elif target in mapping:
        wanted = [target]
    else:
        # 配置了稳定机器人 webhook 后自动切换 stable；未配置时继续使用当前测试机器人
        wanted = ["stable"] if stable_webhook else ["test"]
    if not _stable_allowed():
        wanted = [x for x in wanted if x != "stable"]
        if not wanted:
            log("feishu stable skipped: stable push disabled until AD_ALLOW_STABLE_PUSH=1")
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
    for attempt in range(2):
        try:
            r = requests.post(webhook, json=body, timeout=30)
            data = r.json() if "json" in r.headers.get("content-type", "") else {}
            code = data.get("code", data.get("StatusCode", 0))
            if r.status_code < 300 and code in (0, None):
                log(f"feishu[{name}] push ok")
                return True
            log(f"feishu[{name}] push fail {r.status_code}: {r.text[:200]}")
        except Exception as e:  # noqa: BLE001
            log(f"feishu[{name}] push error: {e}")
        if attempt == 0:
            time.sleep(2)
    return False


def _send_feishu(cfg: dict, selected: list, stats: dict, news_items: list | None = None) -> bool:
    targets = _feishu_targets(cfg)
    if not targets:
        return False
    day = _show_date()
    payload = _feishu_card(selected, stats, day, news_items)
    return all([_post_feishu(name, webhook, secret, payload) for name, webhook, secret in targets])


def _send_ntfy(cfg: dict, selected: list, stats: dict) -> bool:
    topic = (os.environ.get("AD_PUSH_TOPIC") or cfg.get("topic") or "").strip()
    if not topic:
        log("push skipped: empty topic")
        return False
    server = (cfg.get("server") or "https://ntfy.sh").rstrip("/")
    day = _show_date()
    msgs = build_messages(selected, stats, day)
    click = (cfg.get("click_url") or "").strip()
    ok_all = True
    for idx, body in enumerate(msgs, 1):
        suffix = f" ({idx}/{len(msgs)})" if len(msgs) > 1 else ""
        headers = {
            "Title": f"Academic Daily {day}{suffix}",
            "Priority": str(cfg.get("priority", 3)),
            "Tags": "microscope,books",
        }
        if click and idx == 1:
            headers["Click"] = click
        try:
            r = requests.post(f"{server}/{topic}", data=body.encode("utf-8"),
                              headers=headers, timeout=20)
            if r.status_code >= 300:
                ok_all = False
            log(f"push {idx}/{len(msgs)} -> {r.status_code}")
        except Exception as e:  # noqa: BLE001
            ok_all = False
            log(f"push error: {e}")
    return ok_all


def send_zhang(selected: list, stats: dict, day: str | None = None) -> bool:
    """ZhangLab 学术日报：测试版走 test 通道；稳定版仅显式允许并在 08:30 窗口发送。"""
    day = day or now_cn().strftime("%Y-%m-%d")
    base = _site_base()
    web_url = f"{base}/b/celegans.html" if base else ""
    display = os.environ.get("AD_FEISHU_ZHANG_DISPLAY", "ZhangLab学术日报").strip()
    if _target_mode() == "test":
        webhook = (os.environ.get("AD_FEISHU_WEBHOOK_ZHANG_TEST")
                   or os.environ.get("AD_FEISHU_WEBHOOK") or "").strip()
        secret = (os.environ.get("AD_FEISHU_SECRET_ZHANG_TEST")
                  or os.environ.get("AD_FEISHU_SECRET") or "").strip()
        keyword = os.environ.get("AD_FEISHU_ZHANG_TEST_KEYWORD", FEISHU_KEYWORD).strip()
        if not webhook:
            log("zhang test feishu skipped: empty webhook")
            return False
        scope = "zhang_test"
        selected = _latest_pub_items(selected)
        if not selected:
            log("zhang test feishu skipped: no latest-date articles")
            return False
        inc = _filter_incremental(selected, scope)
        if not inc:
            log("zhang test feishu skipped: no new articles")
            return False
        payload = _feishu_card(inc, stats, day, keyword=keyword, display_name=display,
                               web_url=web_url, include_summary=True)
        ok = _post_feishu("zhang-test", webhook, secret, payload)
        if ok:
            _mark_push_seen(_select_push_items(inc), scope)
        return ok
    if not _stable_allowed():
        log("zhang stable feishu skipped: stable push disabled until AD_ALLOW_STABLE_PUSH=1")
        return False
    webhook = os.environ.get("AD_FEISHU_WEBHOOK_ZHANG_STABLE", "").strip()
    secret = os.environ.get("AD_FEISHU_SECRET_ZHANG_STABLE", "").strip()
    if not webhook:
        log("zhang stable feishu skipped: empty webhook")
        return False
    if not _daily_push_allowed("zhang_daily"):
        return False
    keyword = os.environ.get("AD_FEISHU_ZHANG_KEYWORD", "zhanglab学术日报").strip()
    scope = "zhang_stable"
    selected = _latest_pub_items(selected)
    if not selected:
        log("zhang stable feishu skipped: no latest-date articles")
        return False
    selected = _direct_nematode_items(selected)
    if not selected:
        log("zhang stable feishu skipped: no direct nematode articles")
        return False
    inc = _filter_incremental(selected, scope)
    if not inc:
        log("zhang stable feishu skipped: no new articles")
        return False
    payload = _feishu_card(inc, stats, day, keyword=keyword, display_name=display,
                           web_url=web_url, include_summary=True)
    ok = _post_feishu("zhang-stable", webhook, secret, payload)
    if ok:
        _mark_push_seen(_select_push_items(inc), scope)
        _mark_daily_push("zhang_daily")
    return ok


def _hib_path():
    return ROOT / "data" / "hib_pushed.json"


def _hib_key(r: dict) -> str:
    return (r.get("doi") or r.get("url") or (r.get("title") or "").lower()[:120]).strip().lower()


def _read_hib() -> dict:
    try:
        return json.loads(_hib_path().read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001
        return {}


def _filter_hib_for_push(selected: list) -> list:
    gate = _read_hib()
    now = now_cn()
    cutoff = (now - timedelta(days=30)).strftime("%Y-%m-%d")
    out = []
    for r in selected:
        if r.get("domain") == "B5":
            k = _hib_key(r)
            if gate.get(k, "") >= cutoff:
                continue
        out.append(r)
    return out


def _mark_hib_pushed(selected: list) -> None:
    gate = _read_hib()
    today = now_cn().strftime("%Y-%m-%d")
    changed = False
    for r in selected:
        if r.get("domain") == "B5":
            gate[_hib_key(r)] = today
            changed = True
    if changed:
        try:
            _hib_path().parent.mkdir(parents=True, exist_ok=True)
            _hib_path().write_text(json.dumps(gate, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception as e:  # noqa: BLE001
            log(f"hib push gate write failed: {e}")


def send(selected: list, stats: dict, news_items: list | None = None) -> bool:
    cfg = load_yaml("push.yml") or {}
    enabled = cfg.get("enabled") or os.environ.get("AD_PUSH_ENABLED") == "1"
    if not enabled:
        return False
    channel = (cfg.get("channel") or ("feishu" if cfg.get("feishu_webhook") else "ntfy")).lower()
    if channel == "feishu":
        if _target_mode() != "test" and not _daily_push_allowed("lilab_daily"):
            return False
        scope = "lilab_test" if _target_mode() == "test" else "lilab_stable"
        selected = _latest_pub_items(selected)
        if not selected:
            log("lilab feishu skipped: no latest-date articles")
            return False
        if scope == "lilab_stable":
            selected = _direct_ribosome_items(selected)
            if not selected:
                log("lilab stable feishu skipped: no direct ribosome articles")
                return False
        push_selected = _filter_incremental(selected, scope)
        if not push_selected:
            log("lilab feishu skipped: no new articles")
            return False
        ok = _send_feishu(cfg, push_selected, stats, news_items)
        if ok:
            _mark_push_seen(_select_push_items(push_selected), scope)
            if _target_mode() != "test":
                _mark_daily_push("lilab_daily")
        return ok
    return _send_ntfy(cfg, selected, stats)


def send_weekly() -> bool:
    """科研周报推送到飞书（卡片带公网链接）。"""
    cfg = load_yaml("push.yml") or {}
    enabled = cfg.get("enabled") or os.environ.get("AD_PUSH_ENABLED") == "1"
    if not enabled:
        return False
    channel = (cfg.get("channel") or ("feishu" if cfg.get("feishu_webhook") else "ntfy")).lower()
    if channel != "feishu":
        return False
    targets = _feishu_targets(cfg, allow_stable=False)
    if not targets:
        log("weekly feishu skipped: no configured target")
        return False
    base = _site_base()
    day = now_cn().strftime("%Y-%m-%d")
    if base:
        body = f"{DISPLAY_NAME} · 科研周报已更新（Lilab学术日报 / ZhangLab学术日报）。\n\n[打开本周科研周报]({base}/b/weekly.html)"
    else:
        body = f"{DISPLAY_NAME} · 科研周报已更新（Lilab学术日报 / ZhangLab学术日报）。公网链接未配置。"
    elements = [{"tag": "markdown", "content": body}]
    if base:
        elements.append(_web_action(f"{base}/b/weekly.html"))
    elements.append({"tag": "note", "elements": [{"tag": "plain_text", "content": "lilab学术日报"}]})
    payload = {
        "msg_type": "interactive",
        "card": {
            "header": {"title": {"tag": "plain_text",
                                 "content": f"{DISPLAY_NAME} · 科研周报 {day}"},
                       "template": "purple"},
            "elements": elements,
        },
    }
    return all([_post_feishu(name, webhook, secret, payload) for name, webhook, secret in targets])
