# -*- coding: utf-8 -*-
"""qa/httpstub.py — سرور HTTP محلی قابل برنامه‌ریزی (شبیه‌ساز سرویس بیرونی)

برای «نتیجه API» آزمایشی: موتور واقعی از SafeHttpClient واقعی به این
سرور محلی وصل می‌شود — یعنی همان مسیر تولید (HTTPS/مهلت/سقف پاسخ)،
فقط مقصد، سرویس آزمایشی است.

مسیرها قابل برنامه‌ریزی‌اند:
  code=200/500/…, json=…, delay (برای تست مهلت), fail_times (برای تست
  تلاش مجدد), raw (بدنه غیر JSON برای تست پاسخ نامعتبر).
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer


class HttpStub:
    def __init__(self):
        self.routes: dict[str, dict] = {}
        self.hits: list[str] = []
        self.headers_log: list[dict] = []   # هدرهای دریافتی (برای تست احراز هویت)
        self._srv: HTTPServer | None = None
        self._t: threading.Thread | None = None
        outer = self

        class H(BaseHTTPRequestHandler):
            def _handle(self):                            # noqa: N802
                path = self.path
                outer.hits.append(path)
                base, _, qs = path.partition("?")
                outer.headers_log.append(
                    {"path": base,
                     "authorization": self.headers.get("Authorization")})
                query = {}
                for part in qs.split("&"):
                    if "=" in part:
                        k, _, v = part.partition("=")
                        from urllib.parse import unquote_plus
                        query[unquote_plus(k)] = unquote_plus(v)
                r = outer.routes.get(base) or {"code": 404, "json": {}}
                delay = float(r.get("delay") or 0)
                handler = r.get("handler")
                if handler is not None:
                    # پاسخ پویا بر اساس پرس‌وجو: (code, dict|str)
                    code, payload = handler(base, query)
                    r = {"code": code,
                         "json": payload if isinstance(payload, dict) else None,
                         "raw": payload if isinstance(payload, str) else None}
                if delay:
                    import time
                    time.sleep(delay)
                fails = r.get("fail_times") or 0
                if fails > 0:
                    r["fail_times"] = fails - 1
                    r = {"code": 500, "json": {"err": "simulated"}}
                code = int(r.get("code") or 200)
                raw = r.get("raw")
                body = raw.encode() if raw is not None else \
                    json.dumps(r.get("json") or {}, ensure_ascii=False).encode()
                self.send_response(code)
                self.send_header("Content-Type",
                                 r.get("ctype") or "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def do_GET(self):                             # noqa: N802
                self._handle()

            def do_POST(self):                            # noqa: N802
                try:
                    self.rfile.read(int(self.headers.get("Content-Length") or 0))
                except (ValueError, OSError):
                    pass
                self._handle()

            def log_message(self, *a):                    # سکوت
                pass

        self._handler = H

    # ── برنامه‌ریزی مسیر ────────────────────────────────────
    def route(self, path: str, *, code: int = 200, json: dict | None = None,
              raw: str | None = None, delay: float = 0.0,
              fail_times: int = 0, ctype: str | None = None,
              handler=None) -> "HttpStub":
        self.routes[path] = {"code": code, "json": json or {},
                             "raw": raw, "delay": delay,
                             "fail_times": fail_times, "ctype": ctype,
                             "handler": handler}
        return self

    def url(self, path: str = "") -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    # ── چرخه عمر ────────────────────────────────────────────
    def start(self) -> "HttpStub":
        self._srv = HTTPServer(("127.0.0.1", 0), self._handler)
        self.port = self._srv.server_address[1]
        self._t = threading.Thread(target=self._srv.serve_forever, daemon=True)
        self._t.start()
        return self

    def stop(self) -> None:
        if self._srv is not None:
            self._srv.shutdown()
            self._srv = None
