"""把仓库内 event-watch / academic-daily 的输出发布到 GitHub Pages 目录（a/、b/）。"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> None:
    a_out = ROOT / "event-watch" / "data" / "out"
    b_out = ROOT / "academic-daily" / "data" / "out"
    (ROOT / "a" / "events").mkdir(parents=True, exist_ok=True)
    (ROOT / "a" / "follows").mkdir(parents=True, exist_ok=True)
    (ROOT / "b").mkdir(parents=True, exist_ok=True)

    idx_path = a_out / "index.html"
    if idx_path.exists():
        world = a_out / "world.svg"
        if world.exists():
            shutil.copy2(world, ROOT / "a" / "world.svg")
        idx = idx_path.read_text(encoding="utf-8")
        (ROOT / "a" / "index.html").write_text(idx, encoding="utf-8")
        for sub in ("events", "follows"):
            for m in set(re.findall(rf'href="({sub}/[0-9a-fA-F]+\.html)"', idx)):
                src = a_out / m
                if src.exists():
                    dst = ROOT / "a" / m
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dst)

    for name in ("weekly.html", "latest.html", "stats.html"):
        src = b_out / name
        if src.exists():
            shutil.copy2(src, ROOT / "b" / name)

    print("published cloud site files")


if __name__ == "__main__":
    main()
