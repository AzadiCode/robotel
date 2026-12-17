# -*- coding: utf-8 -*-
"""engine2/scopes.py — دامنه‌های متغیر و ترتیب تفکیک (DC-1، جدول ۱۶)

ترتیب تفکیک نام ساده عیناً همان امروز (v1) است:
    builtin ← bot.global ← user ← chat ← پیش‌فرض اعلان‌شده در طرح
نام‌های فضانام‌دار (run.i، args.x، event.text، run.result) مستقیم از
ناحیه خودشان خوانده می‌شوند. نوشتن فقط در دامنه‌های نوشتنی مجاز است؛
تلاش برای نوشتن روی builtin رد می‌شود (NODE.VAR_UNDECLARED).

حالت Sandbox (اجرای آزمایشی ۵.۸): همه نوشتن‌ها در حافظه بافر می‌شوند؛
هیچ داده کاربر لمس نمی‌شود.
"""
from __future__ import annotations

import datetime as _dt

from .lang import VAR_RE

# ۲۴ متغیر توکار (جدول ۱۷)
BUILTINS = (
    "name", "first_name", "last_name", "full_name", "username", "id", "lang",
    "premium", "is_owner", "is_admin", "bot_name", "bot_username", "text",
    "param", "ticket_no", "visits", "refs", "ref_link", "invite_link",
    "invites", "date", "time", "hour", "weekday",
)

TEHRAN_TZ = _dt.timezone(_dt.timedelta(hours=3, minutes=30), "Asia/Tehran")

_MONTHS_FA = ("فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
              "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند")


def gregorian_to_jalali(gy: int, gm: int, gd: int) -> tuple[int, int, int]:
    """تبدیل میلادی → جلالی (الگوریتم استاندارد، بدون کتابخانه بیرونی).

    ترمیم فاز ۵: در نسخه فاز ۴ ثابت «-80» اضافه‌ای در شمارش روز وجود
    داشت و خروجی ~۸۰ روز انحراف داشت ({date} توکار نادرست بود)؛
    الگوریتم استاندارد چنین ثابتی در این فرمول ندارد.
    """
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy - 1600
    gm2 = gm - 1
    gd2 = gd - 1
    g_day_no = 365 * gy2 + (gy2 + 3) // 4 - (gy2 + 99) // 100 + \
        (gy2 + 399) // 400 + gd2 + g_d_m[gm2]
    if gm2 > 1 and ((gy % 4 == 0 and gy % 100 != 0) or gy % 400 == 0):
        g_day_no += 1
    j_day_no = g_day_no - 79
    j_np = j_day_no // 12053
    j_day_no %= 12053
    jy = 979 + 33 * j_np + 4 * (j_day_no // 1461)
    j_day_no %= 1461
    if j_day_no >= 366:
        jy += (j_day_no - 1) // 365
        j_day_no = (j_day_no - 1) % 365
    if j_day_no < 186:
        jm = 1 + j_day_no // 31
        jd = 1 + (j_day_no % 31)
    else:
        jm = 7 + (j_day_no - 186) // 30
        jd = 1 + ((j_day_no - 186) % 30)
    return jy, jm, jd


def fa_num(n) -> str:
    return str(n).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


class Sandbox:
    """بافر نوشتن‌های آزمایشی — هیچ داده‌ای روی دیسک نمی‌رود (۵.۸ dry_run)."""

    def __init__(self):
        self.uvars: dict = {}       # (uid, k) → v
        self.cvars: dict = {}       # (chat, k) → v
        self.gvars: dict = {}       # k → v
        self.recs: dict = {}        # table → list[dict]
        self.rec_seq: dict = {}     # table → last n


class VarSpace:
    """خواندن/نوشتن متغیرها با ترتیب تفکیک v1 و پشتیبانی Sandbox."""

    def __init__(self, store, doc: dict, bot: str, uid: str, chat: str,
                 run_state: dict, event, sandbox: Sandbox | None = None):
        self.store = store
        self.doc = doc
        self.bot = bot
        self.uid = str(uid)
        self.chat = str(chat)
        self.run = run_state          # {run: {}, args: {}, result: ""}
        self.event = event
        self.sandbox = sandbox
        self.declared = (doc.get("data") or {}).get("vars") or {}
        self.globals_declared = (doc.get("data") or {}).get("globals") or {}

    # ── خواندن (ترتیب v1) ───────────────────────────────────
    def get(self, name: str):
        if not name:
            return None
        if name == "run.result":
            return self.run.get("result")
        if name.startswith("run."):
            return self.run["run"].get(name[4:])
        if name.startswith("args."):
            return self.run["args"].get(name[5:])
        if name == "event.text":
            return self.event.text() if self.event else None
        if name.startswith("event."):
            return self.event.payload.get(name[6:]) if self.event else None
        b = self.builtin(name)
        if b is not None:
            return b
        if name in self.globals_declared:
            v = self._gget(name)
            if v is not None:
                return v
            d = self.globals_declared.get(name)
            return None if d is None else str(d)   # پیش‌فرض اعلان‌شده
        uv = self._uget(name)
        if uv is not None:
            return uv
        cv = self._cget(name)
        if cv is not None:
            return cv
        d = self.declared.get(name)
        return None if d is None else str(d)

    def getter(self):
        """پیوند مستقیم برای lang.interp و eval_cond."""
        return lambda n: ("" if (v := self.get(n)) is None else str(v))

    # ── نوشتن ───────────────────────────────────────────────
    def set_user(self, name: str, value) -> bool:
        if name in BUILTINS or not VAR_RE.match(name or ""):
            return False
        if name not in self.declared:
            return False              # NODE.VAR_UNDECLARED در ذخیره رد می‌شود
        v = str(value)[:200]
        if self.sandbox is not None:
            self.sandbox.uvars[(self.uid, name)] = v
        else:
            self.store.uset(self.bot, self.uid, name, v)
        return True

    def set_chat(self, name: str, value) -> bool:
        if name in BUILTINS or not VAR_RE.match(name or ""):
            return False
        v = str(value)[:200]
        if self.sandbox is not None:
            self.sandbox.cvars[(self.chat, name)] = v
        else:
            self.store.cset(self.bot, self.chat, name, v)
        return True

    def set_global(self, name: str, value) -> bool:
        if name not in self.globals_declared:
            return False
        v = str(value)[:200]
        if self.sandbox is not None:
            self.sandbox.gvars[name] = v
        else:
            self.store.gset(self.bot, name, v)
        return True

    def clear_user(self, name: str) -> None:
        if self.sandbox is not None:
            self.sandbox.uvars.pop((self.uid, name), None)
        else:
            self.store.udel(self.bot, self.uid, name)

    def clear_chat(self, name: str) -> None:
        if self.sandbox is not None:
            self.sandbox.cvars.pop((self.chat, name), None)
        else:
            self.store.cdel(self.bot, self.chat, name)

    # ── لایه ذخیره با پشتیبانی Sandbox ──────────────────────
    def _uget(self, k):
        if self.sandbox is not None and (self.uid, k) in self.sandbox.uvars:
            return self.sandbox.uvars[(self.uid, k)]
        return self.store.uget(self.bot, self.uid, k)

    def _cget(self, k):
        if self.sandbox is not None and (self.chat, k) in self.sandbox.cvars:
            return self.sandbox.cvars[(self.chat, k)]
        return self.store.cget(self.bot, self.chat, k)

    def _gget(self, k):
        if self.sandbox is not None and k in self.sandbox.gvars:
            return self.sandbox.gvars[k]
        return self.store.gget(self.bot, k)

    # ── ۲۴ متغیر توکار (جدول ۱۷) ────────────────────────────
    def builtin(self, k: str):
        ev = self.event
        u = (ev.user if ev else {}) or {}
        meta = self.doc.get("meta") or {}
        publish = (self.doc.get("bot") or {}).get("publish") or {}
        if k == "name":
            return u.get("first_name") or "کاربر"
        if k == "first_name":
            return u.get("first_name", "")
        if k == "last_name":
            return u.get("last_name", "")
        if k == "full_name":
            return (u.get("first_name", "") + " " + u.get("last_name", "")).strip() or "کاربر"
        if k == "username":
            return u.get("username", "")
        if k == "id":
            return str(u.get("id", self.uid))
        if k == "lang":
            return u.get("language_code", "fa")
        if k == "premium":
            return "1" if u.get("is_premium") else ""
        if k == "is_owner":
            return "1" if str(u.get("id", self.uid)) == str(self.doc.get("owner", "")) else ""
        if k == "is_admin":
            desk = (self.doc.get("settings") or {}).get("desk") or {}
            staff = [str(s) for s in (desk.get("staff") or [])]
            return "1" if (str(u.get("id", self.uid)) in staff or
                           str(u.get("id", self.uid)) == str(self.doc.get("owner", ""))) else ""
        if k == "bot_name":
            return meta.get("name") or "ربات"
        if k == "bot_username":
            return publish.get("username") or "azadi_bot"
        if k == "text":
            return ev.text() if ev else ""
        if k == "param":
            return str((ev.payload if ev else {}).get("param", "")) if ev else ""
        if k == "ticket_no":
            return ""
        if k in ("visits", "refs", "invites"):
            v = self.store.uget(self.bot, self.uid, f"_{k}")
            return v or "0"
        if k == "ref_link":
            return f"https://t.me/{publish.get('username') or 'azadi_bot'}?start=ref{u.get('id', self.uid)}"
        if k == "invite_link":
            return f"https://t.me/{publish.get('username') or 'azadi_bot'}?start=inv{u.get('id', self.uid)}"
        if k in ("date", "time", "hour", "weekday"):
            now = _dt.datetime.now(TEHRAN_TZ)
            if k == "date":
                jy, jm, jd = gregorian_to_jalali(now.year, now.month, now.day)
                return f"{fa_num(jd)} {_MONTHS_FA[jm - 1]} {fa_num(jy)}"
            if k == "time":
                return now.strftime("%H:%M")
            if k == "hour":
                return str(now.hour)
            return ["دوشنبه", "سه‌شنبه", "چهارشنبه", "پنج‌شنبه", "جمعه",
                    "شنبه", "یک‌شنبه"][now.weekday()]
        return None
