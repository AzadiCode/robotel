# -*- coding: utf-8 -*-
"""azadi/data_engine.py — ③ موتور داده (فاز ۵، بخش ۳)

کاربر دیتابیس موردنیاز ربات را «بدون برنامه‌نویسی» و با طرح اظهاری
می‌سازد؛ این موتور طرح را اعتبارسنجی و اجرا می‌کند:

  • ساخت جدول سفارشی + تعریف فیلد (نوع، پیش‌فرض، اجباری، Unique)
  • ارتباط میان جدول‌ها (فیلد ref + on_delete: restrict/detach)
  • CRUD کامل + Search + Filter + Sort + Pagination
  • Validation (نوع/بازه/گزینه) + Access Control سه‌لایه (§۷.۴ فاز ۲):
      دامنه (ردیف‌های خودم/مشترک) + مجوز طرح جدول + نقش فراخوان
  • مهاجرت نسخه‌دار طرح (§۷.۵ فاز ۲): افزودن خودکار، تغییر نوع با
    بایگانی dry-run، حذف با بایگانی — هیچ داده‌ای بدون رد بایگانی
    حذف نمی‌شود.

ذخیره‌گاه همان recs فاز ۴ است (سازگاری کامل با عملیات table.* قدیم)؛
این لایه قابلیت‌های جدید را «روی» همان مجموعه اعمال می‌کند.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass

from engine2.errors import EngineError, ErrCode
from engine2.lang import fa_digits, norm_fa, to_num
from engine2.scopes import gregorian_to_jalali

from ._db import ensure_db

__all__ = ["DataEngine", "jalali_to_gregorian", "normalize_date",
           "date_display_fa", "MAX_ROW_VAL"]

MAX_ROW_VAL = 200          # همان سقف فاز ۴ برای مقدار فیلد
MAX_RECS_USER = 100        # سقف ردیف کاربر در هر جدول
MAX_RECS_SHARED = 500      # سقف ردیف مشترک
PAGE_MAX = 50              # بیشینه اندازه صفحه
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,19}$")
TABLE_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,30}$")
FIELD_TYPES = ("text", "number", "phone", "email", "date", "bool", "select",
               "ref")
PERM_READ = ("owner", "staff", "none")
PERM_WRITE = ("user", "staff", "none")
ON_DELETE = ("restrict", "detach")

_FA_MONTHS = ("فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
              "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند")


# ═══════════════════════ تاریخ (شمسی/میلادی) ═══════════════════════
def jalali_to_gregorian(jy: int, jm: int, jd: int) -> tuple[int, int, int]:
    """تبدیل جلالی → میلادی (الگوریتم استاندارد، بدون کتابخانه)."""
    jy += 1595
    days = (-355668 + (365 * jy) + ((jy // 33) * 8)
            + (((jy % 33) + 3) // 4) + jd)
    if jm < 7:
        days += (jm - 1) * 31
    else:
        days += (jm - 7) * 30 + 186
    gy = 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        days -= 1
        gy += 100 * (days // 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        gy += (days - 1) // 365
        days = (days - 1) % 365
    gd = days + 1
    leap = (gy % 4 == 0 and gy % 100 != 0) or gy % 400 == 0
    months = (31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    gm = 1
    for md in months:
        if gd <= md:
            break
        gd -= md
        gm += 1
    return gy, gm, gd


def _is_gregorian_valid(y: int, m: int, d: int) -> bool:
    if not (1 <= m <= 12 and 1 <= d <= 31 and 1 <= y <= 9999):
        return False
    leap = (y % 4 == 0 and y % 100 != 0) or y % 400 == 0
    ml = (31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    return d <= ml[m - 1]


def normalize_date(s: str) -> str | None:
    """«2024-08-01» یا «1403/05/12» یا «14030512» → تاریخ میلادی ISO.

    سال ≤ ۱۷۰۰ شمسی فرض می‌شود. خروجی None یعنی تاریخ نامعتبر."""
    raw = fa_digits(str(s or "")).strip().replace("-", "/").replace(".", "/")
    m = re.match(r"^(\d{4})/(\d{1,2})/(\d{1,2})$", raw)
    if not m:
        m2 = re.match(r"^(\d{4})(\d{2})(\d{2})$", raw.replace("/", ""))
        if not m2:
            return None
        m = m2
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if y <= 1700:                                  # شمسی
        if not (1 <= mo <= 12 and 1 <= d <= 31):
            return None
        ml = 31 if mo <= 6 else 30
        if d > ml:
            return None
        gy, gm, gd = jalali_to_gregorian(y, mo, d)
        if not _is_gregorian_valid(gy, gm, gd):    # بازگشت صحت
            return None
        jy, jm, jd = y, mo, d
    else:                                          # میلادی
        if not _is_gregorian_valid(y, mo, d):
            return None
        gy, gm, gd = y, mo, d
        jy, jm, jd = gregorian_to_jalali(gy, gm, gd)
    return f"{gy:04d}-{gm:02d}-{gd:02d}"


def date_display_fa(iso: str) -> str:
    """«2024-08-01» → «۱ مرداد ۱۴۰۳» (نمایش فارسی)."""
    try:
        y, m, d = (int(x) for x in str(iso).split("-")[:3])
    except ValueError:
        return str(iso)
    jy, jm, jd = gregorian_to_jalali(y, m, d)
    fa = str(jd).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
    jy_fa = str(jy).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
    return f"{fa} {_FA_MONTHS[jm - 1]} {jy_fa}"


# ═══════════════════════ کمکی‌ها ═══════════════════════
def _issue(code: str, msg: str, path: str = "") -> dict:
    return {"code": code, "severity": "error", "msg": msg, "path": path}


def _now() -> float:
    return time.time()


def tables_of(doc: dict) -> dict:
    """نقشه نام → طرح جدول از سند پروژه."""
    out = {}
    for t in ((doc.get("data") or {}).get("tables") or []):
        if isinstance(t, dict) and t.get("name"):
            out[str(t["name"])] = t
    return out


# ═══════════════════════ موتور داده ═══════════════════════
@dataclass
class _Ctx:
    """زمینه فراخوان — مبنای کنترل دسترسی سه‌لایه."""
    bot: str
    uid: str
    role: str = "user"          # user | staff | owner
    sandbox: object | None = None


class DataEngine:
    """اجرای طرح داده: اعتبارسنجی، CRUD، پرس‌وجو، یکتایی، روابط، مهاجرت."""

    def __init__(self, store):
        ensure_db(store)
        self.store = store

    # ═══════════ اعتبارسنجی طرح (بدون برنامه‌نویسی) ═══════════
    def validate_schema(self, doc: dict) -> list[dict]:
        issues: list[dict] = []
        data = doc.get("data") or {}
        tables = tables_of(doc)
        if len(tables) > 16:
            issues.append(_issue("NODE.LIMIT_EXCEEDED",
                                 "سقف جداول سفارشی (۱۶) عبور شد",
                                 "data.tables"))
        for name, t in tables.items():
            p = f"data.tables.{name}"
            if not TABLE_NAME_RE.match(str(name)):
                issues.append(_issue("NODE.SETTING_INVALID",
                                     f"نام جدول نامعتبر: {name}", p))
            fields = t.get("fields") or []
            if len(fields) > 12:
                issues.append(_issue("NODE.LIMIT_EXCEEDED",
                                     f"جدول {name} بیش از ۱۲ فیلد دارد", p))
            seen = set()
            for f in fields:
                fname = str(f.get("name") or "")
                if not NAME_RE.match(fname):
                    issues.append(_issue("NODE.SETTING_INVALID",
                                         f"نام فیلد نامعتبر: {fname!r}", p))
                if fname in seen:
                    issues.append(_issue("NODE.SETTING_INVALID",
                                         f"فیلد تکراری: {fname}", p))
                seen.add(fname)
                typ = f.get("type", "text")
                if typ not in FIELD_TYPES:
                    issues.append(_issue("NODE.SETTING_INVALID",
                                         f"نوع فیلد {fname} نامعتبر: {typ}", p))
                if str(f.get("unique", "")) not in ("", "table", "user"):
                    issues.append(_issue("NODE.SETTING_INVALID",
                                         f"unique باید table یا user باشد: {fname}", p))
                perms = f.get("perms") or t.get("perms") or {}
                if perms.get("read", "owner") not in PERM_READ:
                    issues.append(_issue("NODE.SETTING_INVALID",
                                         f"مجوز خواندن نامعتبر در {name}", p))
                if perms.get("write", "user") not in PERM_WRITE:
                    issues.append(_issue("NODE.SETTING_INVALID",
                                         f"مجوز نوشتن نامعتبر در {name}", p))
                if typ == "ref":
                    ref = f.get("ref") or {}
                    target = str(ref.get("table") or "")
                    if not target or target not in tables:
                        issues.append(_issue("NODE.SETTING_INVALID",
                                             f"فیلد ref «{fname}» به جدول "
                                             f"ناموجود اشاره می‌کند: {target!r}", p))
                    elif target == name:
                        issues.append(_issue("NODE.SETTING_INVALID",
                                             f"ارجاع به خود جدول مجاز نیست: {fname}", p))
                    elif str(ref.get("on_delete", "restrict")) not in ON_DELETE:
                        issues.append(_issue("NODE.SETTING_INVALID",
                                             f"on_delete نامعتبر در {fname}", p))
                if f.get("default") is not None and f.get("default") != "":
                    try:
                        self._validate_value(f, str(f["default"]),
                                             skip_ref=True)
                    except EngineError as e:
                        issues.append(_issue("NODE.SETTING_INVALID",
                                             f"پیش‌فرض {fname}: {e.msg}", p))
        # چرخه ارجاع‌ها ممنوع
        graph = {n: {str((f.get("ref") or {}).get("table"))
                     for f in t.get("fields") or [] if f.get("type") == "ref"}
                 for n, t in tables.items()}
        for start in graph:
            seen, stack = set(), [start]
            while stack:
                cur = stack.pop()
                for nxt in graph.get(cur, ()):
                    if nxt == start:
                        issues.append(_issue("NODE.SETTING_INVALID",
                                             f"چرخه ارجاع جدول‌ها شامل {start}",
                                             "data.tables"))
                    if nxt not in seen:
                        seen.add(nxt)
                        stack.append(nxt)
        # روابط اعلان‌شده سطح سند باید با فیلدهای ref سازگار باشند
        for rel in (data.get("relations") or []):
            if not isinstance(rel, dict):
                continue
            src = str(rel.get("from") or "")
            tname, _, fname = src.partition(".")
            t = tables.get(tname)
            if t is None:
                issues.append(_issue("NODE.DANGLING_TARGET",
                                     f"رابطه از جدول ناموجود: {tname!r}",
                                     "data.relations"))
                continue
            fld = next((f for f in t.get("fields") or []
                        if f.get("name") == fname), None)
            if fld is None or fld.get("type") != "ref":
                issues.append(_issue("NODE.SETTING_INVALID",
                                     f"رابطه {src} به فیلد ref اشاره نمی‌کند",
                                     "data.relations"))
        return issues

    # ═══════════ کنترل دسترسی سه‌لایه (§۷.۴) ═══════════
    @staticmethod
    def _role(ctx: _Ctx) -> str:
        return ctx.role if ctx.role in ("user", "staff", "owner") else "user"

    def _check_perm(self, table: dict, ctx: _Ctx, action: str) -> None:
        perms = table.get("perms") or {}
        role = self._role(ctx)
        if action == "read_all":
            need = perms.get("read", "owner")
            if (need == "none" or (need == "owner" and role != "owner")
                    or (need == "staff" and role == "user")):
                raise EngineError(
                    ErrCode.E_ACCESS_DENIED,
                    f"خواندن مشترک جدول {table.get('name')} نیاز به نقش {need} دارد")
        elif action == "write_shared":
            need = perms.get("write", "user")
            if need == "none" or (need == "staff" and role == "user"):
                raise EngineError(
                    ErrCode.E_ACCESS_DENIED,
                    f"نوشتن مشترک جدول {table.get('name')} نیاز به نقش {need} دارد")

    def _table(self, doc: dict, name: str) -> dict:
        t = tables_of(doc).get(str(name or ""))
        if t is None:
            raise EngineError(ErrCode.E_OP_VALIDATION,
                              f"جدول اعلان‌نشده: {name!r}")
        return t

    # ═══════════ اعتبارسنجی مقدار فیلد ═══════════
    def _validate_value(self, f: dict, s: str, *, skip_ref: bool = False) -> str:
        """مقدار یک فیلد را در برابر طرح می‌سنجد و نرمال می‌کند."""
        name, typ = str(f.get("name")), f.get("type", "text")
        s = str(s if s is not None else "")
        if typ == "number":
            n = to_num(s)
            if n is None:
                raise EngineError(ErrCode.E_OP_VALIDATION,
                                  f"فیلد «{name}» باید عدد باشد")
            if f.get("min") is not None and n < float(f["min"]):
                raise EngineError(ErrCode.E_OP_VALIDATION,
                                  f"فیلد «{name}» کمتر از {f['min']} است")
            if f.get("max") is not None and n > float(f["max"]):
                raise EngineError(ErrCode.E_OP_VALIDATION,
                                  f"فیلد «{name}» بیشتر از {f['max']} است")
            return str(int(n)) if float(n).is_integer() else str(n)
        if typ == "phone":
            if not re.match(r"^\+?\d[\d\s-]{7,14}$", fa_digits(s).strip()):
                raise EngineError(ErrCode.E_OP_VALIDATION,
                                  f"فیلد «{name}» تلفن معتبر نیست")
            return s.strip()
        if typ == "email":
            if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", s.strip()):
                raise EngineError(ErrCode.E_OP_VALIDATION,
                                  f"فیلد «{name}» ایمیل معتبر نیست")
            return s.strip()
        if typ == "date":
            iso = normalize_date(s)
            if iso is None:
                raise EngineError(ErrCode.E_OP_VALIDATION,
                                  f"فیلد «{name}» تاریخ معتبر نیست "
                                  f"(شمسی یا میلادی)")
            return iso
        if typ == "bool":
            if s not in ("0", "1", "true", "false", "بله", "خیر"):
                raise EngineError(ErrCode.E_OP_VALIDATION,
                                  f"فیلد «{name}» باید بولی باشد")
            return "1" if s in ("1", "true", "بله") else "0"
        if typ == "select":
            if f.get("options") and s not in f["options"]:
                raise EngineError(ErrCode.E_OP_VALIDATION,
                                  f"فیلد «{name}» باید یکی از "
                                  f"{f['options']} باشد")
            return s
        if typ == "ref" and not skip_ref:
            if not re.match(r"^\d+$", s.strip()):
                raise EngineError(ErrCode.E_OP_VALIDATION,
                                  f"فیلد «{name}» باید شناسه ردیف جدول "
                                  f"مرجع باشد (عدد)")
            return s.strip()
        return s[:MAX_ROW_VAL]

    # ═══════════ دسترسی به ردیف‌ها (ذخیره‌گاه / Sandbox) ═══════════
    def _rows(self, ctx: _Ctx, table: str, uid: str | None) -> list[dict]:
        if ctx.sandbox is not None:
            return [dict(r) for r in (ctx.sandbox.recs.get(table) or [])]
        return self.store.rec_rows(ctx.bot, table, uid=uid)

    def _row_ids(self, ctx: _Ctx, table: str) -> set[int]:
        """شناسه‌های فیزیکی ردیف‌های جدول (برای یکتایی ref)."""
        if ctx.sandbox is not None:
            return {r["id"] for r in (ctx.sandbox.recs.get(table) or [])}
        rows = self.store.conn.execute(
            "SELECT id FROM recs WHERE bot=? AND t=?", (ctx.bot, table))
        return {r["id"] for r in rows}

    # ═══════════ یکتایی و ارجاع ═══════════
    def _check_unique(self, ctx: _Ctx, table: dict, data: dict,
                      exclude_ids: set[int]) -> None:
        for f in table.get("fields") or []:
            mode = str(f.get("unique") or "")
            if not mode:
                continue
            val = str(data.get(f["name"]) or "").strip()
            if not val:
                continue
            uid_scope = ctx.uid if mode == "user" else None
            for r in self._rows(ctx, table["name"], uid_scope):
                if r["id"] in exclude_ids:
                    continue
                if str((r.get("d") or {}).get(f["name"], "")).strip() == val:
                    raise EngineError(
                        ErrCode.E_OP_VALIDATION,
                        f"مقدار «{val}» برای فیلد {f['name']} جدول "
                        f"{table['name']} تکراری است (unique={mode})")

    def _check_refs(self, ctx: _Ctx, doc: dict, table: dict, data: dict) -> None:
        for f in table.get("fields") or []:
            if f.get("type") != "ref":
                continue
            val = str(data.get(f["name"]) or "").strip()
            if not val:
                continue
            target = str((f.get("ref") or {}).get("table") or "")
            ids = self._row_ids(ctx, target)
            if int(val) not in ids:
                raise EngineError(
                    ErrCode.E_OP_VALIDATION,
                    f"ارجاع {f['name']}={val} به ردیفی از جدول "
                    f"{target!r} اشاره نمی‌کند")

    def _detach_refs(self, ctx: _Ctx, doc: dict, table_name: str,
                     removed_ids: set[int]) -> int:
        """on_delete=detach: خالی‌کردن ارجاع‌های به ردیف‌های حذف‌شده."""
        n = 0
        for other in tables_of(doc).values():
            for f in other.get("fields") or []:
                if f.get("type") != "ref":
                    continue
                if str((f.get("ref") or {}).get("table")) != table_name:
                    continue
                if str((f.get("ref") or {}).get("on_delete", "restrict")) != "detach":
                    continue
                for r in self._rows(ctx, other["name"], None):
                    d = r.get("d") or {}
                    if str(d.get(f["name"], "")) and \
                            int(d[f["name"]]) in removed_ids:
                        self._write_row(ctx, other["name"], r,
                                        {**d, f["name"]: ""})
                        n += 1
        return n

    def _restrict_refs(self, ctx: _Ctx, doc: dict, table_name: str,
                       removed_ids: set[int]) -> None:
        for other in tables_of(doc).values():
            if other["name"] == table_name:
                continue
            for f in other.get("fields") or []:
                if f.get("type") != "ref":
                    continue
                if str((f.get("ref") or {}).get("table")) != table_name:
                    continue
                if str((f.get("ref") or {}).get("on_delete", "restrict")) != "restrict":
                    continue
                for r in self._rows(ctx, other["name"], None):
                    val = str((r.get("d") or {}).get(f["name"], ""))
                    if val and int(val) in removed_ids:
                        raise EngineError(
                            ErrCode.E_OP_VALIDATION,
                            f"حذف ممنوع: ردیف {r['n']} جدول {other['name']} "
                            f"به این ردیف ارجاع دارد ({f['name']}) — restrict")

    def _write_row(self, ctx: _Ctx, table: str, row: dict, new_d: dict) -> None:
        if ctx.sandbox is not None:
            for r in ctx.sandbox.recs.get(table, []):
                if r["id"] == row["id"]:
                    r["d"] = new_d
                    return
        else:
            self.store.rec_update(row["id"], new_d)

    # ═══════════ CRUD ═══════════
    def insert(self, ctx: _Ctx, doc: dict, table: str, data: dict,
               scope: str = "own") -> dict:
        """درج ردیف: پیش‌فرض‌ها ← اعتبارسنجی ← یکتایی ← ارجاع ← سقف."""
        t = self._table(doc, table)
        shared = (scope == "all")
        if shared:
            self._check_perm(t, ctx, "write_shared")
        fields = t.get("fields") or []
        clean: dict = {}
        for f in fields:
            v = data.get(f["name"])
            if (v is None or str(v) == "") and f.get("default") is not None:
                v = f["default"]
            if (v is None or str(v) == "") and f.get("required"):
                raise EngineError(ErrCode.E_OP_VALIDATION,
                                  f"فیلد الزامی «{f['name']}» خالی است")
            if v is None or str(v) == "":
                continue
            clean[f["name"]] = self._validate_value(f, str(v))
        self._check_unique(ctx, t, clean, set())
        self._check_refs(ctx, doc, t, clean)
        cap = MAX_RECS_SHARED if shared else MAX_RECS_USER
        owner_uid = None if shared else ctx.uid
        if ctx.sandbox is not None:
            rows = ctx.sandbox.recs.setdefault(t["name"], [])
            if len(rows) >= cap:
                raise EngineError(ErrCode.E_NODE_EXEC,
                                  f"سقف ردیف جدول {t['name']} پر است ({cap})")
            n = ctx.sandbox.rec_seq.get(t["name"], 0) + 1
            ctx.sandbox.rec_seq[t["name"]] = n
            rid = -(len(rows) + 1) - int(_now() * 1000 % 100000)
            rows.append({"id": rid, "u": owner_uid or "", "n": n,
                         "d": clean, "ct": _now()})
        else:
            if self.store.rec_count(ctx.bot, t["name"], owner_uid) >= cap:
                raise EngineError(ErrCode.E_NODE_EXEC,
                                  f"سقف ردیف جدول {t['name']} پر است ({cap})")
            n = self.store.rec_insert(ctx.bot, t["name"], owner_uid, clean)
            rid = self.store.conn.execute(
                "SELECT id FROM recs WHERE bot=? AND t=? AND u IS ? AND n=?",
                (ctx.bot, t["name"], owner_uid, n)).fetchone()["id"]
        return {"id": rid, "n": n, "table": t["name"]}

    def _filtered(self, ctx: _Ctx, doc: dict, table: str,
                  filters: list | None, scope: str) -> list[dict]:
        t = self._table(doc, table)
        shared = (scope == "all")
        if shared:
            self._check_perm(t, ctx, "read_all")
        rows = self._rows(ctx, table, None if shared else ctx.uid)
        if filters:
            rows = [r for r in rows if all(self._match(r, w) for w in filters)]
        return rows

    def _match(self, row: dict, when: dict | None) -> bool:
        """برگه شرط {var, op, value} — همان عملگرهای when فاز ۴."""
        if not when:
            return True
        f = str(when.get("var") or "")
        op = when.get("op", "==")
        if f == "n":
            a = str(row.get("n", ""))
        elif f == "u":
            a = str(row.get("u", ""))
        else:
            a = str((row.get("d") or {}).get(f, ""))
        b = str(when.get("value", ""))
        if op == "empty":
            return a.strip() == ""
        if op == "filled":
            return a.strip() != ""
        if op == "contains":
            return norm_fa(b) in norm_fa(a) if b else False
        x, y = to_num(a), to_num(b)
        if op in ("==", "!="):
            eq = (x == y) if (x is not None and y is not None) else \
                a.strip().casefold() == b.strip().casefold()
            return eq if op == "==" else not eq
        if x is None or y is None:
            return False
        return {">": x > y, ">=": x >= y, "<": x < y, "<=": x <= y}.get(op, False)

    def get(self, ctx: _Ctx, doc: dict, table: str, filters: list | None = None,
            scope: str = "own", order_desc: bool = True) -> dict | None:
        rows = self._filtered(ctx, doc, table, filters, scope)
        return rows[0] if rows else None

    def update(self, ctx: _Ctx, doc: dict, table: str, data: dict,
               filters: list | None = None, scope: str = "own") -> int:
        """به‌روزرسانی همه ردیف‌های منطبق (اولویت با جدیدترین)."""
        t = self._table(doc, table)
        shared = (scope == "all")
        if shared:
            self._check_perm(t, ctx, "write_shared")
        rows = self._filtered(ctx, doc, table, filters, scope)
        if not rows:
            return 0
        merged_all = {}
        for r in rows:
            merged = {**(r.get("d") or {})}
            for f in t.get("fields") or []:
                if f["name"] in data and str(data[f["name"]]) != "":
                    merged[f["name"]] = self._validate_value(
                        f, str(data[f["name"]]))
            self._check_unique(ctx, t, {k: v for k, v in merged.items()
                                        if k in data},
                               {r["id"] for r in rows})
            self._write_row(ctx, t["name"], r, merged)
            merged_all = merged
        self._check_refs(ctx, doc, t, merged_all)
        return len(rows)

    def upsert(self, ctx: _Ctx, doc: dict, table: str, data: dict,
               keys: list[str], scope: str = "own") -> dict:
        """درج اگر نبود، وگرنه به‌روزرسانی — مبنای یکتایی عملی."""
        filters = [{"var": k, "op": "==", "value": str(data.get(k, ""))}
                   for k in keys if k]
        if self.get(ctx, doc, table, filters, scope):
            n = self.update(ctx, doc, table, data, filters, scope)
            return {"created": False, "updated": n}
        rid = self.insert(ctx, doc, table, data, scope)
        return {"created": True, **rid}

    def delete(self, ctx: _Ctx, doc: dict, table: str,
               filters: list | None = None, scope: str = "own") -> dict:
        """حذف منطبق‌ها — با اعمال روابط (restrict/detach)."""
        t = self._table(doc, table)
        shared = (scope == "all")
        if shared:
            self._check_perm(t, ctx, "write_shared")
        rows = self._filtered(ctx, doc, table, filters, scope)
        if not rows:
            return {"deleted": 0, "detached": 0}
        ids = {r["id"] for r in rows}
        self._restrict_refs(ctx, doc, t["name"], ids)
        detached = self._detach_refs(ctx, doc, t["name"], ids)
        if ctx.sandbox is not None:
            kept = [r for r in ctx.sandbox.recs.get(t["name"], [])
                    if r["id"] not in ids]
            ctx.sandbox.recs[t["name"]] = kept
        else:
            self.store.rec_delete(list(ids))
        return {"deleted": len(rows), "detached": detached}

    # ═══════════ پرس‌وجو (Search/Filter/Sort/Pagination) ═══════════
    def query(self, ctx: _Ctx, doc: dict, table: str, opts: dict | None = None,
              scope: str = "own") -> dict:
        opts = opts or {}
        t = self._table(doc, table)
        shared = (scope == "all" or opts.get("scope") == "all")
        if shared:
            self._check_perm(t, ctx, "read_all")
            scope = "all"
        rows = self._filtered(ctx, doc, table, opts.get("filters"), scope)

        q = norm_fa(str(opts.get("q") or ""))
        if q:
            fields = opts.get("fields") or \
                [f["name"] for f in t.get("fields") or []]
            rows = [r for r in rows
                    if any(q in norm_fa(str((r.get("d") or {}).get(f, "")))
                           for f in fields)]

        sort = opts.get("sort") or {}
        by = str(sort.get("by") or "n")
        direction = sort.get("dir", "desc")

        def key(r):
            if by == "n":
                v = r.get("n", 0)
            elif by == "ct":
                v = r.get("ct", 0)
            else:
                raw = (r.get("d") or {}).get(by, "")
                v = to_num(raw)
                if v is None:
                    v = norm_fa(str(raw))
            return (0, v) if isinstance(v, (int, float)) else (1, str(v))

        rows.sort(key=key, reverse=(direction != "asc"))

        total = len(rows)
        size = max(1, min(int(to_num(opts.get("size")) or 10), PAGE_MAX))
        page = max(1, int(to_num(opts.get("page")) or 1))
        pages = max(1, (total + size - 1) // size)
        page = min(page, pages)
        chunk = rows[(page - 1) * size: page * size]
        return {
            "rows": [{"id": r.get("id"), "n": r.get("n"), "u": r.get("u"),
                      "ct": r.get("ct"), "d": dict(r.get("d") or {})}
                     for r in chunk],
            "total": total, "page": page, "pages": pages, "size": size,
            "count": total,
        }

    def count(self, ctx: _Ctx, doc: dict, table: str,
              filters: list | None = None, scope: str = "own") -> int:
        return len(self._filtered(ctx, doc, table, filters, scope))

    # ═══════════ مهاجرت طرح (§۷.۵ فاز ۲) ═══════════
    def migrate(self, doc: dict, new_tables: list, force: bool = False) -> dict:
        """مهاجرت نسخه‌دار — سه قاعده؛ شکست هر مرحله کل را متوقف می‌کند."""
        report = {"ok": False, "tables": {}, "changes": []}
        old = tables_of(doc)
        new = {str(t.get("name")): t for t in new_tables
               if isinstance(t, dict) and t.get("name")}
        conn = self.store.conn
        arch = []
        try:
            conn.execute("BEGIN")
            for name, nt in new.items():
                ot = old.get(name)
                changes, touched, archived, incompatible = [], 0, 0, []
                if ot is None:
                    changes.append("جدول تازه")
                else:
                    of = {f["name"]: f for f in ot.get("fields") or []}
                    nf = {f["name"]: f for f in nt.get("fields") or []}
                    for fname, f in nf.items():
                        if fname not in of:
                            if f.get("required") and f.get("default") is None \
                                    and self.store.rec_count(doc.get("id") or "", name) > 0:
                                incompatible.append(
                                    f"فیلد تازه {fname} اجباری بدون پیش‌فرض است")
                            changes.append(f"افزودن فیلد {fname}")
                    for fname in of:
                        if fname not in nf:
                            changes.append(f"حذف فیلد {fname}")
                    for fname in of:
                        if fname in nf and of[fname].get("type") != \
                                nf[fname].get("type"):
                            bad = self._convert_check(doc.get("id") or "",
                                                      name, fname,
                                                      nf[fname])
                            incompatible += bad
                            changes.append(
                                f"تغییر نوع {fname}: "
                                f"{of[fname].get('type')}→{nf[fname].get('type')}")
                if incompatible and not force:
                    raise EngineError(
                        ErrCode.E_OP_VALIDATION,
                        f"مهاجرت {name}: " + "؛ ".join(incompatible[:4]))
                # اجرا: بایگانی و بازنویسی
                for ch in changes:
                    if ch.startswith(("حذف فیلد", "تغییر نوع")):
                        fname = ch.split(" ", 2)[2] if ch.startswith("حذف") \
                            else ch.split(" ", 2)[2].split(":")[0]
                        rows = self.store.rec_rows(doc.get("id") or "", name)
                        for r in rows:
                            d = dict(r.get("d") or {})
                            if fname in d:
                                arch.append((doc.get("id") or "", name,
                                             r.get("u"), r.get("n"),
                                             json.dumps(d, ensure_ascii=False),
                                             r.get("ct"), "migrate:" + ch))
                                touched += 1
                        archived += touched
                report["tables"][name] = {
                    "changes": changes, "touched": touched,
                    "archived": archived, "incompatible": incompatible,
                    "schema_version": (int(nt.get("schema_version")
                                           or (ot or {}).get("schema_version")
                                           or 1)) + (1 if changes else 0)}
            for a in arch:
                conn.execute(
                    "INSERT INTO recs_archive(bot,t,u,n,d,ct,archived_at,"
                    "reason) VALUES(?,?,?,?,?,?,?,?)",
                    (*a[:6], _now(), a[6]))
            conn.execute("COMMIT")
            report["ok"] = True
        except EngineError:
            conn.execute("ROLLBACK")
            raise
        except Exception as e:                              # noqa: BLE001
            conn.execute("ROLLBACK")
            raise EngineError(ErrCode.E_NODE_EXEC,
                              f"مهاجرت شکست خورد: {e}") from None
        return report

    def _convert_check(self, bot: str, table: str, fname: str,
                       new_f: dict) -> list[str]:
        """dry-run تبدیل نوع: چه ردیف‌هایی ناسازگارند؟"""
        bad = []
        for r in self.store.rec_rows(bot, table):
            v = str((r.get("d") or {}).get(fname, "")).strip()
            if not v:
                continue
            try:
                self._validate_value(new_f, v)
            except EngineError:
                bad.append(f"ردیف {r.get('n')}: مقدار {v!r} برای فیلد "
                           f"{fname} سازگار نیست")
        return bad

    def archive_of(self, bot: str, table: str) -> list[dict]:
        """ردیف‌های بایگانی‌شده یک جدول (بازبینی/بازیابی)."""
        rows = self.store.conn.execute(
            "SELECT aid, u, n, d, ct, archived_at, reason FROM recs_archive"
            " WHERE bot=? AND t=? ORDER BY aid DESC", (bot, table))
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["d"] = json.loads(d["d"] or "{}")
            except ValueError:
                d["d"] = {}
            out.append(d)
        return out
