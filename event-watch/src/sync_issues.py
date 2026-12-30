"""把 GitHub 仓库里的 [follow] issue 同步为关注事件。

用法：python -m src.sync_issues
在自动任务 A 运行前调用；处理完的 issue 会评论并关闭。
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone

import requests

from . import follow
from .common import ROOT, db, load_yaml, log
from .topics import disable_topic, restore_topic, topic_catalog


def _env() -> dict:
    d = {}
    p = ROOT.parent / "github.env"
    if p.exists():
        for line in p.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                d[k.strip()] = v.strip().strip('"').strip("'")
    return d


def sync() -> int:
    env = _env()
    user, repo, token = env.get("GITHUB_USER"), env.get("GITHUB_REPO"), env.get("GITHUB_TOKEN")
    if not (user and repo and token):
        print("未配置 github.env，跳过 issue 同步")
        return 0
    h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    api = f"https://api.github.com/repos/{user}/{repo}/issues"
    try:
        r = requests.get(api, headers=h, params={"state": "open", "per_page": 50}, timeout=30)
        r.raise_for_status()
        issues = r.json()
    except Exception as e:  # noqa: BLE001
        log(f"sync issues list failed: {e}")
        print("同步失败：", e)
        return 0

    conn = db()
    done = 0
    for iss in issues:
        if iss.get("pull_request"):
            continue
        title = iss.get("title") or ""
        low = title.lower()
        num = iss.get("number")
        if low.startswith("[follow]"):
            m = re.search(r"\b[0-9a-f]{16}\b", title + " " + (iss.get("body") or ""))
            num = iss.get("number")
            if not m:
                msg = "没有找到事件 ID（应为 16 位十六进制），请回到最新热点页重新点击关注。"
            else:
                eid = m.group(0)
                ev = conn.execute("SELECT id FROM events WHERE id = ?", (eid,)).fetchone()
                if not ev:
                    msg = "该事件已不在当前事件表中（可能已过期），请回到最新热点页重新点击关注。"
                else:
                    row = conn.execute("SELECT id, active FROM followed_events WHERE seed_event_id = ?",
                                       (eid,)).fetchone()
                    if row and (row["active"] or 0) != 0:
                        msg = f"已在关注列表中（关注事件 #{row['id']}）。"
                    elif row:
                        fid = follow.add(conn, eid)
                        msg = f"已重新关注事件 #{fid}；历史内容保留，下次刷新会继续更新。" if fid else "重新关注失败，请稍后重试。"
                    else:
                        fid = follow.add(conn, eid)
                        msg = f"已加入关注事件（#{fid}），下次刷新会做跨语种聚合。" if fid else "加入关注失败，请稍后重试。"
        elif low.startswith("[unfollow]"):
            num = iss.get("number")
            txt = title + " " + (iss.get("body") or "")
            mnum = re.search(r"\b(\d+)\b", txt)
            mhex = re.search(r"\b[0-9a-f]{16}\b", txt)
            row = None
            if mhex:
                row = conn.execute("SELECT id FROM followed_events WHERE seed_event_id = ?",
                                   (mhex.group(0),)).fetchone()
            if row is None and mnum:
                row = conn.execute("SELECT id FROM followed_events WHERE id = ?",
                                   (int(mnum.group(1)),)).fetchone()
            if row is None:
                msg = "未找到对应的关注事件，可能已取消或不存在。"
            else:
                follow.remove(conn, row["id"])
                msg = f"已取消关注事件 #{row['id']}（历史内容保留，不再新增）。"
        elif low.startswith("[update-event]"):
            num = iss.get("number")
            txt = title + " " + (iss.get("body") or "")
            mhex = re.search(r"\b[0-9a-f]{16}\b", txt, re.I)
            if not mhex:
                msg = "缺少事件 ID，无法更新。"
            else:
                eid = mhex.group(0).lower()
                row = conn.execute(
                    "SELECT id, active FROM followed_events WHERE seed_event_id = ? AND active != 0",
                    (eid,)).fetchone()
                try:
                    if row:
                        # 关注中的事件：一次“事件更新”同时刷新关注聚合并重新生成 AI 分析
                        added = follow.refresh(conn, row["id"], days=7, fetch_latest=True)
                        ai_ok, ai_err = True, ""
                        try:
                            from . import analyze as analyze_mod
                            analyze_mod.analyze_follow(conn, row["id"])
                        except Exception as e:  # noqa: BLE001
                            ai_ok, ai_err = False, str(e)
                            log(f"update-event analyze failed #{row['id']}: {e}")
                        if ai_ok:
                            msg = f"事件更新完成：新增 {added} 篇关注报道，已重新生成 AI 分析。"
                        else:
                            msg = f"事件内容已更新：新增 {added} 篇报道，但 AI 分析生成失败（{ai_err[:80]}）。"
                    else:
                        # 未关注事件：仍然可以独立更新内容，不需要关注记录
                        res = follow.update_event(conn, eid, days=2)
                        if res.get("ok"):
                            msg = f"事件更新完成：新增抓取 {res.get('fetched', 0)} 篇报道，当前事件 {res.get('events', 0)} 个。"
                        else:
                            msg = f"事件更新失败：{res.get('error') or '未知错误'}"
                except Exception as e:  # noqa: BLE001
                    msg = f"事件更新失败：{e}"
        elif low.startswith("[refresh]"):
            num = iss.get("number")
            txt = title + " " + (iss.get("body") or "")
            mnum = re.search(r"\b(\d+)\b", txt)
            mhex = re.search(r"\b[0-9a-f]{16}\b", txt)
            row = None
            if mhex:
                row = conn.execute("SELECT id, active FROM followed_events WHERE seed_event_id = ?",
                                   (mhex.group(0),)).fetchone()
            if row is None and mnum:
                row = conn.execute("SELECT id, active FROM followed_events WHERE id = ?",
                                   (int(mnum.group(1)),)).fetchone()
            if row is None:
                msg = "未找到对应的关注事件，请先关注后再更新。"
            elif row["active"] == 0:
                msg = f"事件 #{row['id']} 已取消关注，先重新关注后再更新。"
            else:
                added = follow.refresh(conn, row["id"], days=7, fetch_latest=True)
                ai_ok, ai_err = True, ""
                try:
                    from . import analyze as analyze_mod
                    analyze_mod.analyze_follow(conn, row["id"])
                except Exception as e:  # noqa: BLE001
                    ai_ok, ai_err = False, str(e)
                    log(f"refresh issue #{num} analyze failed: {e}")
                if ai_ok:
                    msg = f"事件 #{row['id']} 更新完成：新增 {added} 篇报道，已重新生成 AI 分析。"
                else:
                    msg = (f"事件 #{row['id']} 内容已更新：新增 {added} 篇报道，但 AI 分析生成失败"
                           f"（{ai_err[:80]}）；请稍后重试。")
        elif low.startswith("[update-topic]"):
            num = iss.get("number")
            m = re.search(r"\[update-topic\]\s+([A-Za-z0-9_-]+)", title, re.I)
            tid = m.group(1) if m else ""
            if not tid:
                msg = "缺少专题 ID，无法更新。"
            else:
                try:
                    from .topics import refresh_topic_data
                    res = refresh_topic_data(conn, tid, days=2)
                    if res.get("ok"):
                        msg = (f"专题更新完成：新增抓取 {res.get('fetched', 0)} 篇新闻，"
                               f"当前事件 {res.get('events', 0)} 个。")
                    else:
                        msg = res.get("error") or "专题更新失败。"
                except Exception as e:  # noqa: BLE001
                    log(f"update-topic failed {tid}: {e}")
                    msg = f"专题更新失败：{e}"
        elif low.startswith("[follow-topic]"):
            m = re.search(r"\[follow-topic\]\s+([A-Za-z0-9_-]+)", title, re.I)
            topics = topic_catalog(conn)
            tid = m.group(1) if m else ""
            tp = next((t for t in topics if t.get("id") == tid), None)
            if not tp:
                msg = "未找到对应专题，可能专题已下线。"
            else:
                now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                row = conn.execute("SELECT id, active FROM followed_topics WHERE topic_id = ?", (tid,)).fetchone()
                if row:
                    conn.execute("UPDATE followed_topics SET active = 1 WHERE topic_id = ?", (tid,))
                    msg = f"已重新关注专题「{tp.get('name')}」。"
                else:
                    conn.execute("INSERT INTO followed_topics(topic_id, name, active, created) VALUES (?,?,1,?)",
                                 (tid, tp.get("name") or tid, now))
                    msg = f"已关注专题「{tp.get('name')}」，其下事件集将纳入关注。"
                conn.commit()
        elif low.startswith("[unfollow-topic]"):
            m = re.search(r"\[unfollow-topic\]\s+([A-Za-z0-9_-]+)", title, re.I)
            tid = m.group(1) if m else ""
            row = conn.execute("SELECT id, name FROM followed_topics WHERE topic_id = ?", (tid,)).fetchone()
            if not row:
                msg = "未找到对应的关注专题。"
            else:
                now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                conn.execute("UPDATE followed_topics SET active = 0, unfollowed_at = ? WHERE topic_id = ?", (now, tid))
                conn.commit()
                msg = f"已取消关注专题「{row['name']}」；历史内容保留。"
        elif low.startswith("[topic-add]"):
            name = re.sub(r"^\[topic-add\]\s*", "", title, flags=re.I).strip()
            body = iss.get("body") or ""
            m = re.search(r"terms\s*[:：]\s*(.+)", body, re.S | re.I)
            raw_terms = m.group(1) if m else body
            terms = [t.strip() for t in re.split(r"[,，\n;；]+", raw_terms) if t.strip()][:12]
            if not name:
                msg = "创建专题失败：请在标题提供专题名称。"
            else:
                auto_note = ""
                if not terms:
                    try:
                        from .topics import suggest_topic_terms
                        terms = suggest_topic_terms(conn, name, [])
                        auto_note = "（关键词由系统自动生成）" if terms else ""
                    except Exception as e:  # noqa: BLE001
                        log(f"topic auto terms failed: {e}")
                if not terms:
                    terms = [name]
                    auto_note = "（仅使用专题名称作为关键词）"
                tid = "custom-" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:10]
                now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                conn.execute(
                    """INSERT INTO custom_topics(id,name,terms,active,created) VALUES(?,?,?,1,?)
                       ON CONFLICT(id) DO UPDATE SET name=excluded.name, terms=excluded.terms, active=1""",
                    (tid, name, json.dumps(terms, ensure_ascii=False), now))
                # 创建手动专题时自动关注，便于立即出现在「关注的专题」
                conn.execute(
                    """INSERT INTO followed_topics(topic_id, name, active, created) VALUES(?,?,1,?)
                       ON CONFLICT(topic_id) DO UPDATE SET name=excluded.name, active=1, unfollowed_at=NULL""",
                    (tid, name, now))
                conn.commit()
                msg = f"已创建并关注手动专题「{name}」（{len(terms)} 个关键词）{auto_note}。"
        elif low.startswith("[analyze-event]"):
            m = re.search(r"\[analyze-event\]\s*([0-9a-fA-F]{16})", title, re.I)
            eid = m.group(1).lower() if m else ""
            if not eid:
                msg = "AI 分析失败：缺少事件 ID。"
            else:
                try:
                    from . import adhoc_analysis
                    res = adhoc_analysis.analyze_event(conn, eid)
                    msg = "事件 AI 分析已生成，刷新事件页查看。" if res.get("ok") else f"事件 AI 分析失败：{res.get('error') or '未知错误'}"
                except Exception as e:  # noqa: BLE001
                    log(f"analyze-event failed {eid}: {e}")
                    msg = f"事件 AI 分析失败：{e}"
        elif low.startswith("[topic-analyze]"):
            m = re.search(r"\[topic-analyze\]\s+([A-Za-z0-9_-]+)", title, re.I)
            tid = m.group(1) if m else ""
            if not tid:
                msg = "AI 分析失败：缺少专题 ID。"
            else:
                try:
                    from . import adhoc_analysis
                    res = adhoc_analysis.analyze_topic(conn, tid)
                    msg = "专题 AI 分析已生成，刷新专题页查看。" if res.get("ok") else f"专题 AI 分析失败：{res.get('error') or '未知错误'}"
                except Exception as e:  # noqa: BLE001
                    log(f"topic-analyze failed {tid}: {e}")
                    msg = f"专题 AI 分析失败：{e}"
        elif low.startswith("[topic-suggest]"):
            name = re.sub(r"^\[topic-suggest\]\s*", "", title, flags=re.I).strip()
            if not name:
                msg = "生成关键词失败：缺少专题名称。"
            else:
                try:
                    from .topics import suggest_topic_terms
                    terms = suggest_topic_terms(conn, name, [])
                    msg = ("关键词建议：" + "，".join(terms)) if terms else "关键词建议生成失败，请稍后重试或手动填写。"
                except Exception as e:  # noqa: BLE001
                    log(f"topic suggest failed {name}: {e}")
                    msg = f"关键词建议生成失败：{e}"
        elif low.startswith("[topic-edit]"):
            m = re.search(r"\[topic-edit\]\s+([A-Za-z0-9_-]+)", title, re.I)
            tid = m.group(1) if m else ""
            body = iss.get("body") or ""
            mt = re.search(r"terms\s*[:：]\s*(.*)", body, re.S | re.I)
            raw_terms = mt.group(1) if mt else body
            terms = [t.strip() for t in re.split(r"[,，\n;；]+", raw_terms) if t.strip()][:12]
            row = conn.execute("SELECT name FROM custom_topics WHERE id = ?", (tid,)).fetchone() if tid else None
            if row is None:
                msg = "编辑关键词失败：只支持编辑手动创建的专题。"
            elif not terms:
                msg = "编辑关键词失败：请至少保留一个关键词或别名。"
            else:
                conn.execute("UPDATE custom_topics SET terms = ? WHERE id = ?",
                             (json.dumps(terms, ensure_ascii=False), tid))
                conn.commit()
                msg = f"已更新手动专题「{row['name']}」的关键词（{len(terms)} 个）。"
        elif low.startswith("[topic-remove]"):
            m = re.search(r"\[topic-remove\]\s+([A-Za-z0-9_-]+)", title, re.I)
            tid = m.group(1) if m else ""
            _ok, msg = disable_topic(conn, tid)
        elif low.startswith("[topic-restore]"):
            m = re.search(r"\[topic-restore\]\s+([A-Za-z0-9_-]+)", title, re.I)
            tid = m.group(1) if m else ""
            _ok, msg = restore_topic(conn, tid)
        else:
            continue
        try:
            requests.post(f"{api}/{num}/comments", headers=h, json={"body": msg}, timeout=30)
            requests.patch(f"{api}/{num}", headers=h, json={"state": "closed"}, timeout=30)
        except Exception as e:  # noqa: BLE001
            log(f"sync issue #{num} update failed: {e}")
        done += 1
        print(f"issue #{num}: {msg}")
    return done


if __name__ == "__main__":
    print("processed", sync(), "issue(s)")
