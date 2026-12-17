"""只推送已生成日报，不抓取、不调用 AI。"""
from __future__ import annotations

import json
import sys

from . import push
from .common import OUT, log, now_cn


def main() -> int:
    day = now_cn().strftime("%Y-%m-%d")
    ok_l = False
    ok_z = False
    missing = []
    p1 = OUT / f"{day}.json"
    if p1.exists():
        d = json.loads(p1.read_text(encoding="utf-8"))
        if d.get("day") != day:
            missing.append(f"{p1.name}: day={d.get('day')}")
        else:
            ok_l = push.send(d.get("items") or [], d.get("stats") or {}, d.get("news") or [])
            log(f"lilab push-only: {ok_l}")
    else:
        missing.append(p1.name)
    p2 = OUT / f"celegans-{day}.json"
    if p2.exists():
        d = json.loads(p2.read_text(encoding="utf-8"))
        if d.get("day") != day:
            missing.append(f"{p2.name}: day={d.get('day')}")
        else:
            ok_z = push.send_zhang(d.get("items") or [], d.get("stats") or {}, day=day)
            log(f"zhang push-only: {ok_z}")
    else:
        missing.append(p2.name)
    if missing:
        log("push-only FAILED: " + "; ".join(missing))
        print("push-only FAILED: " + "; ".join(missing))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
