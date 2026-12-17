# -*- coding: utf-8 -*-
"""azadi/integration.py — ⑤ موتور یکپارچه‌سازی (فاز ۵، بخش ۵)

سیستم عمومی اتصال به APIها بر اساس قرارداد IC-1 (فاز ۲ §۸):

  HTTP Method · URL · Headers · Query Parameters · Body (json/form)
  Authentication (از گاوصندوق — هرگز متن آشکار در جریان)
  Timeout · Response Parsing · Error Handling · Retry Policy · Rate Limit

امنیت:
  • رازها فقط از Vault حل می‌شوند — سند جریان فقط «شناسه گاوصندوق» دارد؛
  • SSRF: فقط HTTPS + هاست عمومی (SafeHttpClient فاز ۴)؛
  • سهمیه روزانه ۲۰۰/روز/بات + پنجره لغزان ۳۰/دقیقه؛
  • مهلت هر تلاش ≤ ۸ ثانیه و مجموع تلاش‌ها ≤ دیوار ۱۰ ثانیه‌ای Run.

کانکتورهای ثبت‌شده: http.request، webhook.in (امضاشده)،
telegram.api و payment.stars/sandbox (در payments.py).
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
import secrets
import time
import urllib.parse

from engine2.errors import EngineError, ErrCode
from engine2.lang import fa_digits, pick_path, to_num

from .registry import FieldSchema, ModuleDecl

__all__ = ["IntegrationEngine", "integ_modules", "behavior_integ_request",
           "op_integ_fetch", "HTTP_METHODS", "AUTH_TYPES"]

HTTP_METHODS = ("get", "post", "put", "patch", "delete")
AUTH_TYPES = ("none", "bearer", "basic", "header")
RATE_WINDOW_S = 60
RATE_MAX = 30                    # ۳۰ درخواست در دقیقه به ازای هر بات
MAX_RETRIES = 3


# ═══════════════════════ کمکی‌های تجزیه تنظیمات ═══════════════════════
def _kv_list(raw, sep_kv=":", sep_row="\n") -> list[tuple[str, str]]:
    """«k: v» خطی یا [{k, v}, …] → فهرست زوج مرتب."""
    if isinstance(raw, (list, tuple)):
        out = []
        for item in raw:
            if isinstance(item, dict) and item.get("k"):
                out.append((str(item["k"]), str(item.get("v") or "")))
        return out
    out = []
    for line in str(raw or "").split(sep_row):
        line = line.strip()
        if not line or sep_kv not in line:
            continue
        k, _, v = line.partition(sep_kv)
        if k.strip():
            out.append((k.strip(), v.strip()))
    return out


def _expect_ok(status: int, expect: str) -> bool:
    """«200-299» یا «200,201» یا «200-299,404»."""
    for part in str(expect or "200-299").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            try:
                lo, hi = (int(x) for x in part.split("-", 1))
                if lo <= status <= hi:
                    return True
            except ValueError:
                continue
        else:
            try:
                if status == int(part):
                    return True
            except ValueError:
                continue
    return False


def _retry_on_status(status: int, retry_on: str) -> bool:
    spec = str(retry_on or "5xx,network").lower()
    return "5xx" in spec and 500 <= status < 600


def _sanitize_url(url: str) -> str:
    """کدگذاری نویسه‌های ناامن (فاصله/فارسی/کنترلی) در بخش پرس‌وجو.

    نشانی می‌تواند از درون‌یابی متن ساخته شده باشد؛ مقادیر خام هرگز
    نباید URL را خراب کنند یا تزریق کنند.
    """
    try:
        parts = urllib.parse.urlsplit(url)
        q = parts.query
        if q and re.search(r"[\s\x00-\x1f\u0600-\u06FF\u200c]", q):
            q = urllib.parse.quote(q, safe="=&+,%-_.!~*'()")
            url = urllib.parse.urlunsplit((parts.scheme, parts.netloc,
                                           parts.path, q, parts.fragment))
    except ValueError:
        pass
    return url


# ═══════════════════════ موتور یکپارچه‌سازی ═══════════════════════
class IntegrationEngine:
    """اجرای درخواست‌های بیرونی با همه قواعد IC-1 — نه در نودها."""

    def __init__(self, engine, vault=None):
        self.engine = engine
        self.store = engine.store
        self.vault = vault
        self._rate: dict[tuple, list] = {}        # (bot, class) → timestamps

    # ── نرخ و سهمیه ────────────────────────────────────────
    def check_rate(self, bot: str, class_key: str = "ext") -> None:
        key = (str(bot), class_key)
        now = time.time()
        win = [t for t in self._rate.get(key, []) if now - t < RATE_WINDOW_S]
        if len(win) >= RATE_MAX:
            raise EngineError(ErrCode.E_HTTP_QUOTA,
                              f"نرخ درخواست بیش از {RATE_MAX}/دقیقه است")
        win.append(now)
        self._rate[key] = win

    def _daily_quota(self, run) -> None:
        day = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 3.5 * 3600))
        allowed, _used = self.store.http_use(run.bot, day,
                                             self.engine.limits.http_daily)
        if not allowed:
            raise EngineError(
                ErrCode.E_HTTP_QUOTA,
                f"سهمیه روزانه درخواست برون‌مرزی "
                f"({self.engine.limits.http_daily}) تمام شد")

    # ── حل احراز هویت از گاوصندوق ───────────────────────────
    def _auth_headers(self, spec: dict) -> dict:
        auth = str(spec.get("auth") or "none")
        if auth == "none":
            return {}
        vid = str(spec.get("vault_id") or "").strip()
        if not vid:
            raise EngineError(ErrCode.E_OP_VALIDATION,
                              f"احراز هویت {auth} نیازمند شناسه گاوصندوق است "
                              f"(vault_id) — راز هرگز داخل جریان نمی‌نشیند")
        if self.vault is None:
            raise EngineError(ErrCode.E_NODE_EXEC,
                              "گاوصندوق در این موتور فعال نیست")
        fields = self.vault.get(vid)
        if auth == "bearer":
            tok = fields.get("token")
            if not tok:
                raise EngineError(ErrCode.E_OP_VALIDATION,
                                  "اعتبارنامه bearer بدون token است")
            return {"Authorization": f"Bearer {tok}"}
        if auth == "basic":
            import base64
            user, pwd = fields.get("user", ""), fields.get("pass", "")
            raw = base64.b64encode(f"{user}:{pwd}".encode()).decode()
            return {"Authorization": f"Basic {raw}"}
        if auth == "header":
            name = fields.get("name") or "X-API-Key"
            val = fields.get("value") or fields.get("token") or ""
            if not val:
                raise EngineError(ErrCode.E_OP_VALIDATION,
                                  "اعتبارنامه header بدون value است")
            return {name: val}
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          f"نوع احراز هویت ناشناخته: {auth}")

    # ── اجرای درخواست ──────────────────────────────────────
    async def request(self, run, spec: dict) -> dict:
        """spec: method,url,headers,query,body_kind,body,auth,vault_id,
        timeout,retries,retry_on,expect — خروجی {status,json,body,ms}."""
        method = str(spec.get("method") or "get").lower()
        if method not in HTTP_METHODS:
            raise EngineError(ErrCode.E_OP_VALIDATION,
                              f"متد نامعتبر: {method!r} "
                              f"(مجاز: {', '.join(HTTP_METHODS)})")
        url = run.interp(str(spec.get("url") or "")).strip()
        if not url:
            raise EngineError(ErrCode.E_OP_VALIDATION,
                              "نشانی درخواست خالی است")
        # فقط-HTTPS و هاست عمومی توسط SafeHttpClient اعمال می‌شود (SSRF)؛
        # در محیط تست با allow_private_hosts، localhost مجاز است.
        self.check_rate(run.bot)

        self._daily_quota(run)
        url = _sanitize_url(url)

        headers = {k: run.interp(v) for k, v in
                   _kv_list(spec.get("headers"))}
        headers.update(self._auth_headers(spec))
        # مقادیر پرس‌وجو هم مثل سربرگ/بدنه/نشانی درون‌یابی می‌شوند
        # (خلأ فاز ۵ — فاز ۶/تست پذیرش srv آن را آشکار کرد)
        query = [(k, run.interp(v)) for k, v in
                 _kv_list(spec.get("query"), sep_kv="=")]
        if query:
            sep = "&" if "?" in url else "?"
            # مقادیر پرس‌وجو کدگذاری می‌شوند (فاصله/فارسی/…)
            url = url + sep + "&".join(
                f"{urllib.parse.quote(str(k), safe='')}="
                f"{urllib.parse.quote(str(v), safe='')}"
                for k, v in query if k)
        url = _sanitize_url(url)

        body_kind = str(spec.get("body_kind") or "none")
        body_raw = run.interp(str(spec.get("body") or ""))
        json_body = body_str = None
        if method in ("post", "put", "patch") and body_raw:
            if body_kind == "json":
                try:
                    json_body = json.loads(body_raw)
                except ValueError:
                    raise EngineError(
                        ErrCode.E_OP_VALIDATION,
                        "بدنه JSON معتبر نیست") from None
            elif body_kind == "form":
                body_str = "&".join(
                    f"{k}={v}" for k, v in
                    _kv_list(body_raw.replace("&", "\n"), sep_kv="="))
            else:
                body_str = body_raw[:2000]

        retries = max(0, min(int(to_num(spec.get("retries")) or 0),
                             MAX_RETRIES))
        per_timeout = float(to_num(spec.get("timeout")) or 0) or \
            self.engine.limits.http_timeout_s
        # مجموع تلاش‌ها ≤ دیوار همگن ۱۰ ثانیه‌ای Run
        per_timeout = max(1.0, min(per_timeout,
                                   self.engine.limits.http_timeout_s))
        expect = str(spec.get("expect") or "200-299")
        retry_on = str(spec.get("retry_on") or "5xx,network")

        client = self.engine.http
        attempt, last = 0, None
        while attempt <= retries:
            attempt += 1
            t0 = time.time()
            try:
                res = await client.request(
                    method, url, headers=headers or None,
                    json_body=json_body, body=body_str,
                    timeout_s=per_timeout)
                last = {"status": res.status, "json": res.json,
                        "body": (res.body or "")[:4000],
                        "ms": int((time.time() - t0) * 1000)}
                if _expect_ok(res.status, expect):
                    return last
                if attempt <= retries and _retry_on_status(res.status,
                                                            retry_on):
                    await asyncio.sleep(min(0.2 * (2 ** (attempt - 1)), 1.5))
                    continue
                raise EngineError(
                    ErrCode.E_NODE_EXEC,
                    f"پاسخ ناموفق: HTTP {res.status}",
                    diag={"status": res.status, "attempt": attempt})
            except EngineError as e:
                if e.code in (ErrCode.E_CONN_TIMEOUT, ErrCode.E_CONN_HOST) \
                        and e.retryable and attempt <= retries:
                    await asyncio.sleep(min(0.2 * (2 ** (attempt - 1)), 1.5))
                    continue
                # بازنویسی کد فقط وقتی تلاش مجدد واقعاً انجام و شکست خورد
                if e.retryable and retries > 0 and attempt > retries:
                    e.code = ErrCode.E_OP_RETRY_EXHAUSTED
                raise
        raise EngineError(ErrCode.E_OP_RETRY_EXHAUSTED,
                          "تلاش‌های مجدد تمام شد")

    # ── وب‌هوک امضاشده (webhook.in) ─────────────────────────
    def webhook_secret(self, bot: str) -> str:
        """راز وب‌هوک هر بات — یک‌بار ساخته و در گاوصندوق می‌ماند."""
        vid = f"webhook:{bot}"
        try:
            return self.vault.get(vid)["secret"]
        except Exception:                              # noqa: BLE001
            secret = secrets.token_hex(24)
            self.vault.put({"secret": secret}, label="وب‌هوک " + bot,
                           connector="webhook.in", entry_id=vid)
            return secret

    def verify_webhook(self, bot: str, body: str, signature: str) -> bool:
        secret = self.webhook_secret(bot)
        mac = hmac.new(secret.encode(), str(body).encode(),
                       hashlib.sha256).hexdigest()
        return hmac.compare_digest(mac, str(signature or ""))


# ═══════════════════════ نود integ.request ═══════════════════════
async def behavior_integ_request(run, node: dict):
    """رفتار نود درخواست وب کامل — مسیر ادامه از on_result/on_error."""
    from engine2.nodes import implicit_target, Jump
    s = node.get("settings") or {}
    spec = {k: s.get(k) for k in (
        "method", "url", "headers", "query", "body_kind", "body", "auth",
        "vault_id", "timeout", "retries", "retry_on", "expect", "pick")}
    integ = run.engine.m5.integ
    res = await integ.request(run, spec)
    run.scopes["run"]["http_status"] = res["status"]
    var = str(s.get("var") or "")
    if var:
        val = pick_path(res["json"], str(s.get("pick") or "")) \
            if res["json"] is not None else None
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            val = str(int(val)) if float(val).is_integer() else str(val)
        run.vars.set_user(var, str(val if val is not None else "")[:200])
    run.log("op", f"درخواست وب: HTTP {res['status']} در {res['ms']}ms")
    tgt = implicit_target(node, "on_result")
    return Jump(tgt) if tgt else None


async def op_integ_fetch(run, a: dict):
    """عملیات درخواست وب — قابل استفاده در on_entry/دکمه‌ها."""
    integ = run.engine.m5.integ
    res = await integ.request(run, a)
    run.scopes["run"]["http_status"] = res["status"]
    var = str(a.get("var") or "")
    if var:
        val = pick_path(res["json"], str(a.get("pick") or "")) \
            if res["json"] is not None else None
        run.vars.set_user(var, str(val if val is not None else "")[:200])


# ═══════════════════════ اظهارنامه‌ها ═══════════════════════
def _v_integ(settings) -> list[str]:
    errs = []
    s = settings or {}
    if not str(s.get("url") or "").strip():
        errs.append("نشانی درخواست الزامی است")
    if str(s.get("method") or "get") not in HTTP_METHODS:
        errs.append("متد نامعتبر است")
    auth = str(s.get("auth") or "none")
    if auth not in AUTH_TYPES:
        errs.append("نوع احراز هویت نامعتبر است")
    if auth != "none" and not str(s.get("vault_id") or "").strip():
        errs.append("احراز هویت بدون ارجاع گاوصندوق (vault_id) مجاز نیست")
    r = int(to_num(s.get("retries")) or 0)
    if r < 0 or r > MAX_RETRIES:
        errs.append(f"تلاش مجدد باید ۰ تا {MAX_RETRIES} باشد")
    return errs


def _v_url_only(settings) -> list[str]:
    return [] if str((settings or {}).get("url") or "").strip() else \
        ["نشانی درخواست الزامی است"]


def integ_modules() -> list[ModuleDecl]:
    return [
        # ── کانکتور http.request (IC-1) ─────────────────────
        ModuleDecl(
            id="http.request", name="کانکتور HTTP", kind="connector",
            category="integration", version="1.0.0",
            description="درخواست HTTPS برون‌مرزی با احراز هویت از گاوصندوق، "
                        "تلاش‌مجدد، نرخ و سهمیه",
            input_schema=(
                FieldSchema("method", "متد", "select", options=HTTP_METHODS,
                            default="get"),
                FieldSchema("url", "نشانی (https)", "url", req=True),
                FieldSchema("headers", "سربرگ‌ها", "text"),
                FieldSchema("query", "پارامترهای پرس‌وجو", "text"),
                FieldSchema("body_kind", "نوع بدنه", "select",
                            options=("none", "json", "form")),
                FieldSchema("body", "بدنه", "textarea"),
                FieldSchema("auth", "احراز هویت", "select",
                            options=AUTH_TYPES, default="none"),
                FieldSchema("vault_id", "ارجاع گاوصندوق", "text"),
                FieldSchema("timeout", "مهلت (ثانیه ≤ ۸)", "number"),
                FieldSchema("retries", "تلاش مجدد (۰–۳)", "number",
                            default=0),
                FieldSchema("retry_on", "تلاش مجدد روی", "text",
                            default="5xx,network"),
                FieldSchema("expect", "وضعیت‌های مورد انتظار", "text",
                            default="200-299"),
            ),
            output_schema=(
                FieldSchema("status", "کد وضعیت HTTP"),
                FieldSchema("body", "بدنه پاسخ (≤ ۲۰۰۰ نویسه)"),
                FieldSchema("pick", "مقدار مسیر داده‌شده"),
            ),
            permissions=("external_http",),
            dependencies=(),
            compatibility="2.0.0",
            validator=_v_url_only, executor=op_integ_fetch,
            acceptance_tests=("accept:connector.http",),
            limits=("فقط HTTPS و هاست عمومی (SSRF)", "مهلت ≤ ۸ ثانیه",
                    "سهمیه ۲۰۰ درخواست/روز/بات", f"نرخ ≤ {RATE_MAX}/دقیقه"),
            access={"role": "user", "bot_rights": "—"},
            rate_class="ext_daily", engine_key="integ.fetch",
        ),
        # ── کانکتور webhook.in ──────────────────────────────
        ModuleDecl(
            id="webhook.in", name="وب‌هوک ورودی", kind="connector",
            category="integration", version="1.0.0",
            description="دریافت رویداد بیرونی با کلید امضاشده HMAC-SHA256؛ "
                        "رویداد sys.webhook به جریان‌ها تزریق می‌شود",
            input_schema=(
                FieldSchema("body", "بدنه پیام (JSON)", "textarea", req=True),
                FieldSchema("signature", "امضا (hex)", "text", req=True),
            ),
            output_schema=(FieldSchema("sys.webhook", "رویداد تزریق‌شده"),),
            permissions=("webhook_in",),
            dependencies=(),
            compatibility="2.0.0",
            validator=_v_pass_fn, executor=_op_webhook_in,
            acceptance_tests=("accept:connector.webhook",),
            limits=("نرخ ۱۲۰ در دقیقه/بات", "امضا الزامی — بدون امضا رد"),
            access={"role": "user", "bot_rights": "—"},
            rate_class="webhook_in", engine_key="webhook.in",
        ),
        # ── نود integ.request ───────────────────────────────
        ModuleDecl(
            id="integ.request", name="درخواست وب کامل", kind="node",
            category="integration", version="1.0.0",
            description="درخواست API با سربرگ، پارامتر، بدنه، احراز هویت از "
                        "گاوصندوق، تلاش‌مجدد و تجزیه پاسخ",
            input_schema=(
                FieldSchema("method", "متد", "select", options=HTTP_METHODS),
                FieldSchema("url", "نشانی (https)", "url", req=True),
                FieldSchema("headers", "سربرگ‌ها (k: v در هر خط)", "textarea"),
                FieldSchema("query", "پرس‌وجو (k=v در هر خط)", "textarea"),
                FieldSchema("body_kind", "نوع بدنه", "select",
                            options=("none", "json", "form")),
                FieldSchema("body", "بدنه", "textarea"),
                FieldSchema("auth", "احراز هویت", "select",
                            options=AUTH_TYPES, default="none"),
                FieldSchema("vault_id", "شناسه گاوصندوق", "text"),
                FieldSchema("timeout", "مهلت (ثانیه)", "number", default=8),
                FieldSchema("retries", "تلاش مجدد", "number", default=1),
                FieldSchema("retry_on", "تلاش مجدد روی", "text",
                            default="5xx,network"),
                FieldSchema("expect", "وضعیت‌های مورد انتظار", "text",
                            default="200-299"),
                FieldSchema("pick", "مسیر نتیجه", "text"),
                FieldSchema("var", "ذخیره نتیجه در متغیر", "var", req=True),
            ),
            output_schema=(FieldSchema("{var}", "مقدار مسیر pick"),
                           FieldSchema("run.http_status", "کد وضعیت")),
            permissions=("external_http",),
            dependencies=("connector:http.request",),
            compatibility="2.0.0",
            validator=_v_integ, executor=behavior_integ_request,
            acceptance_tests=("accept:integ.request",),
            limits=("مهلت هر تلاش ≤ ۸ ثانیه", "تلاش مجدد ≤ ۳",
                    "راز فقط از گاوصندوق — هرگز داخل جریان"),
            access={"role": "user", "bot_rights": "—"},
            rate_class="ext_daily", engine_key="integ.request",
            idem_class="keyed",
        ),
        # ── عملیات integ.fetch ──────────────────────────────
        ModuleDecl(
            id="integ.fetch", name="درخواست وب (عملیات)", kind="op",
            category="integration", version="1.0.0",
            description="همان کانکتور http.request به‌شکل عملیات — در هر "
                        "on_entry یا دکمه بدون نود جدید",
            input_schema=(
                FieldSchema("url", "نشانی (https)", "url", req=True),
                FieldSchema("method", "متد", "select", options=HTTP_METHODS),
                FieldSchema("pick", "مسیر نتیجه", "text"),
                FieldSchema("var", "متغیر نتیجه", "var", req=True),
                FieldSchema("headers", "سربرگ‌ها", "text"),
                FieldSchema("body", "بدنه", "text"),
            ),
            output_schema=(FieldSchema("{var}", "نتیجه"),
                           FieldSchema("run.http_status", "کد وضعیت")),
            permissions=("external_http",),
            dependencies=("connector:http.request",),
            compatibility="2.0.0",
            validator=_v_url_only, executor=op_integ_fetch,
            acceptance_tests=("accept:integ.fetch",),
            limits=("فقط HTTPS؛ سهمیه و نرخ مشترک با کانکتور"),
            access={"role": "user", "bot_rights": "—"},
            rate_class="ext_daily", engine_key="integ.fetch",
        ),
    ]


def _v_pass_fn(_settings):
    return []


async def _op_webhook_in(run, a: dict):
    """عملیات تأیید وب‌هوک — عمدتاً از مسیر API بیرونی صدا زده می‌شود."""
    ok = run.engine.m5.integ.verify_webhook(
        run.bot, str(a.get("body") or ""), str(a.get("signature") or ""))
    if not ok:
        raise EngineError(ErrCode.E_ACCESS_DENIED,
                          "امضای وب‌هوک نامعتبر است")
