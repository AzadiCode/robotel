# -*- coding: utf-8 -*-
"""engine2/httpio.py — کانکتور HTTP امن (IC-1)

قرارداد ۶ فاز ۲: فقط HTTPS، فقط هاست عمومی (لیست انکار خصوصی — حفاظت
SSRF)، مهلت ۸ ثانیه، سهمیه ۲۰۰ در روز/بات. تلاش‌مجدد یک‌باره فقط برای
خطای شبکه‌ای (E_OP_RETRY_EXHAUSTED بعد از شکست دوم).

هیچ تغییر مسیری (redirect) خودکار دنبال نمی‌شود.
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from .errors import EngineError, ErrCode


@dataclass
class HttpResponse:
    status: int
    body: str = ""
    json: object = None

    def ok(self) -> bool:
        return 200 <= self.status < 300


class SafeHttpClient:
    """کلاینت HTTP امن — همه قواعد IC-1 اینجا اعمال می‌شود، نه در نودها."""

    def __init__(self, timeout_s: int = 8, max_bytes: int = 65_536,
                 allow_private_hosts: bool = False, max_redirect: int = 0):
        self.timeout = timeout_s
        self.max_bytes = max_bytes
        self.allow_private = allow_private_hosts   # فقط محیط تست/localhost
        self.max_redirect = max_redirect

    # ── اعتبارسنجی نشانی (SSRF) ────────────────────────────
    def _validate_url(self, url: str) -> str:
        try:
            u = urllib.parse.urlsplit(str(url))
        except ValueError as e:
            raise EngineError(ErrCode.E_CONN_HOST, f"نشانی نامعتبر: {e}")
        if u.scheme not in ("https", "http"):
            raise EngineError(ErrCode.E_CONN_HOST,
                              "فقط نشانی http(s) مجاز است")
        if u.scheme != "https" and not self.allow_private:
            raise EngineError(ErrCode.E_CONN_HOST,
                              "فقط HTTPS مجاز است (IC-1)")
        host = (u.hostname or "").lower()
        if not host:
            raise EngineError(ErrCode.E_CONN_HOST, "هاست خالی است")
        if not self.allow_private:
            self._check_public_host(host)
        return urllib.parse.urlunsplit((u.scheme, u.netloc, u.path,
                                        u.query, ""))

    def _check_public_host(self, host: str) -> None:
        if host in ("localhost", "localhost.localdomain", "0.0.0.0",
                    "::1", "[::1]"):
            raise EngineError(ErrCode.E_CONN_HOST,
                              f"هاست خصوصی ممنوع است: {host}")
        try:
            infos = socket.getaddrinfo(host, None)
        except socket.gaierror as e:
            raise EngineError(ErrCode.E_CONN_HOST, f"حل نام هاست نشد: {e}")
        for info in infos:
            ip = info[4][0]
            try:
                a = ipaddress.ip_address(ip.split("%")[0])
            except ValueError:
                continue
            if (a.is_private or a.is_loopback or a.is_link_local
                    or a.is_reserved or a.is_multicast or a.is_unspecified):
                raise EngineError(ErrCode.E_CONN_HOST,
                                  f"هاست در محدوده خصوصی است: {host} ({ip})")

    # ── درخواست (در نخ جدا تا حلقه رویداد قفل نشود) ─────────
    async def request(self, method: str, url: str, headers: dict | None = None,
                      json_body: dict | None = None, body: str | None = None,
                      timeout_s: int | None = None) -> HttpResponse:
        clean_url = self._validate_url(url)
        data = None
        hdrs = {"User-Agent": "AzadiBotMaker/2"}
        if json_body is not None:
            data = json.dumps(json_body, ensure_ascii=False).encode()
            hdrs["Content-Type"] = "application/json"
        elif body is not None:
            data = str(body).encode()
        if headers:
            hdrs.update({k: v for k, v in headers.items()
                         if k.lower() != "host"})
        return await asyncio.to_thread(self._do, method.upper(), clean_url,
                                       hdrs, data,
                                       timeout_s or self.timeout)

    def _do(self, method: str, url: str, headers: dict, data, timeout: int) -> HttpResponse:
        req = urllib.request.Request(url, data=data, headers=headers,
                                     method=method)

        class _NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **kw):  # دنبال‌نکردن تغییر مسیر
                return None

        opener = urllib.request.build_opener(_NoRedirect)
        try:
            with opener.open(req, timeout=timeout) as resp:
                raw = resp.read(self.max_bytes + 1)
                if len(raw) > self.max_bytes:
                    raise EngineError(ErrCode.E_CONN_HOST,
                                      "پاسخ بیش از سقف مجاز است")
                text = raw.decode("utf-8", errors="replace")
                return HttpResponse(resp.status, text, _try_json(text))
        except urllib.error.HTTPError as e:
            text = ""
            try:
                text = e.read(self.max_bytes).decode("utf-8", errors="replace")
            except Exception:
                pass
            return HttpResponse(e.code, text, _try_json(text))
        except (urllib.error.URLError, socket.timeout, TimeoutError) as e:
            reason = getattr(e, "reason", e)
            raise EngineError(ErrCode.E_CONN_TIMEOUT,
                              f"مهلت/شبکه: {reason}", retryable=True)
        except (ConnectionError, OSError) as e:
            raise EngineError(ErrCode.E_CONN_TIMEOUT,
                              f"خطای شبکه: {e}", retryable=True)

    async def get(self, url: str, **kw) -> HttpResponse:
        return await self.request("get", url, **kw)


def _try_json(text: str):
    if not text:
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None
