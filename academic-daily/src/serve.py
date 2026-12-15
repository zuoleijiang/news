"""本机静态服务：手机与电脑同网即可打开每日日报。

用法：python -m src.serve [--port 8765]
"""
from __future__ import annotations

import argparse
import http.server
import socket

from .common import OUT


def lan_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:  # noqa: BLE001
        return "127.0.0.1"
    finally:
        s.close()


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(OUT), **kwargs)

    def do_GET(self):  # noqa: N802
        if self.path in ("/", ""):
            self.path = "/latest.html"
        return super().do_GET()

    def log_message(self, *args):  # 安静模式
        pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="日报本机静态服务")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args(argv)

    httpd = http.server.ThreadingHTTPServer(("0.0.0.0", args.port), Handler)
    ip = lan_ip()
    print(f"服务已启动：http://{ip}:{args.port}  （本机 http://127.0.0.1:{args.port}）")
    print("手机与电脑连同一 Wi-Fi，浏览器打开上面地址，可「添加到主屏幕」。")
    print("Ctrl+C 停止。")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
