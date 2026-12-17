# -*- coding: utf-8 -*-
"""engine2/ops.py — اجراکننده عملیات (رجیستری جدول ۸)

عملیات‌ها کوچک‌ترین واحدهای کاری‌اند و هم در on_entry نود، هم در ops
پورت و هم در تنظیمات data.op اجرا می‌شوند. هر عملیات کلاس
idempotency خودش را اظهار می‌کند:
  pure    — اجرای مجدد بی‌اثر
  natural — غیرتکرارپذیر؛ محافظت با حذف تکراری رویداد
  keyed   — تکرار با کلید یکتا بی‌اثر (یادآور، اشتراک، پرداخت)
  atomic  — افزایش/به‌روزرسانی اتمیک سمت سرور
"""
from __future__ import annotations

import random
import re
import time as _time

from .contracts import OPS, V1_OPS
from .errors import EngineError, ErrCode
from .lang import (interp, norm_fa, pick_path, safe_calc, to_num, fa_digits)

MAX_REC_VAL = 200
REC_BUILTINS = {"n", "u"}

# ═════ نقطه گسترش عملیات ماژولی (فاز ۵ — bootstrap پر می‌کند) ═════
# نام عملیات v2 → async fn(run, args) — هسته فقط اینجا نگاه می‌کند
MODULE_OPS: dict = {}


def resolve_op(o: dict) -> tuple[str, dict] | None:
    """نام v1 یا v2 → (نام v2، پارامترها)."""
    if not isinstance(o, dict):
        return None
    raw = o.get("op")
    name = V1_OPS.get(raw) or (raw if raw in OPS else None)
    return (name, o) if name else None


def rng_value(v) -> float | None:
    """«a-b» → عدد تصادفی در بازه؛ عدد → خودش (رفتار v1)."""
    m = re.match(r"^(\d+)\s*-\s*(\d+)$", str(v or ""))
    if m:
        return float(random.randint(int(m.group(1)), int(m.group(2))))
    return to_num(v)


class OpRunner:
    """اجرای یک عملیات در زمینه Run — خطاها EngineError برمی‌گردد."""

    def __init__(self, run):
        self.run = run            # نمونه Run (runtime.py) — duck-typed

    # ── دسترسی‌های راحت ─────────────────────────────────────
    @property
    def vars(self):
        return self.run.vars

    @property
    def getter(self):
        return self.vars.getter()

    def interp(self, text) -> str:
        return interp(text, self.getter)

    # ═══════════════ اجرای عملیات ═══════════════
    async def execute(self, o: dict) -> None:
        resolved = resolve_op(o)
        if not resolved:
            raise EngineError(ErrCode.E_NODE_EXEC,
                              f"عملیات ناشناخته: {(o or {}).get('op')!r}",
                              node=self.run.node)
        name, a = resolved
        fn = getattr(self, f"_op_{name.replace('.', '_')}", None)
        if fn is None:
            if name in MODULE_OPS:                 # عملیات ماژولی (فاز ۵)
                await MODULE_OPS[name](self.run, a)
                return
            self.run.log("error", f"عملیات {name} در این نسخه فعال نیست (پیش‌نیاز)")
            return
        await fn(a) if _is_coro(fn) else fn(a)

    # ── متغیرها ─────────────────────────────────────────────
    def _op_var_set(self, a):
        if not self.vars.set_user(a.get("var", ""), self.interp(a.get("value", ""))):
            self.run.log("info", f"متغیر {a.get('var')} اعلان نشده؛ نادیده گرفته شد")

    def _op_var_clear(self, a):
        self.vars.clear_user(a.get("var", ""))

    def _op_var_add(self, a):
        d = rng_value(a.get("value", ""))
        if d is None:
            return
        k = a.get("var", "")
        if k in self.vars.globals_declared:
            self._atomic_global_add(k, d)
        elif not self.vars.set_user(k, str((to_num(self.vars.get(k)) or 0) + d)):
            self.run.log("info", f"متغیر {k} اعلان نشده؛ نادیده گرفته شد")

    def _atomic_global_add(self, k, d):
        if self.vars.sandbox is not None:
            cur = to_num(self.vars._gget(k)) or 0
            self.vars.sandbox.gvars[k] = str(cur + d)
        else:
            self.run.store.gadd(self.vars.bot, k, d)   # upsert اتمیک

    def _op_chat_set(self, a):
        self.vars.set_chat(a.get("var", ""), self.interp(a.get("value", "")))

    def _op_chat_add(self, a):
        d = rng_value(a.get("value", ""))
        if d is None:
            return
        k = a.get("var", "")
        if self.vars.sandbox is not None:
            cur = to_num(self.vars._cget(k)) or 0
            self.vars.sandbox.cvars[(self.vars.chat, k)] = str(cur + d)
        else:
            self.run.store.cadd(self.vars.bot, self.vars.chat, k, d)  # اتمیک

    def _op_chat_clear(self, a):
        self.vars.clear_chat(a.get("var", ""))

    def _op_var_random(self, a):
        v = rng_value(a.get("value", ""))
        if v is not None:
            self.vars.set_user(a.get("var", ""), _fmt_num(v))

    def _op_var_pick(self, a):
        opts = [x for x in str(a.get("value") or "").split("|") if x]
        if opts:
            self.vars.set_user(a.get("var", ""),
                               self.interp(random.choice(opts)))

    def _op_var_calc(self, a):
        expr = str(a.get("value") or "")
        expr = re.sub(r"\{([a-z][a-z0-9_.]{0,29})\}",
                      lambda m: str(to_num(self.vars.get(m.group(1))) or 0),
                      expr)
        val = safe_calc(expr)
        if val is None:
            self.run.log("error", f"عبارت محاسبه معتبر نیست: {a.get('value')}")
            return
        self.vars.set_user(a.get("var", ""), _fmt_num(val))

    async def _op_game_dice(self, a):
        emoji = str(a.get("emoji") or "🎲")
        try:
            val = await self.run.tg_call(
                lambda: self.run.transport.send_dice(self.run.chat, emoji))
        except EngineError:
            val = random.randint(1, 6)   # fail-soft تلگرام (رفتار v1)
            self.run.log("warn", "تاس تلگرام خطا خورد؛ عدد داخلی تولید شد")
        self.vars.set_user(a.get("var", ""), str(val))

    # ── اعلان و یادآور ──────────────────────────────────────
    async def _op_notify_staff(self, a):
        text = self.interp(a.get("value", ""))
        desk = (self.run.doc.get("settings") or {}).get("desk") or {}
        staff = [str(s) for s in (desk.get("staff") or [])]
        owner = str(self.run.doc.get("owner") or "")
        targets = [t for t in dict.fromkeys(staff + [owner]) if t]
        if not targets:
            self.run.log("info", "هیچ کارمندی برای اعلان تنظیم نشده است")
            return
        for t in targets:
            await self.run.tg_call(
                lambda t=t: self.run.transport.send_message(t, text))
        self.run.log("op", f"به {len(targets)} کارمند میز اطلاع داده شد")

    def _op_schedule_remind(self, a):
        minutes = to_num(a.get("minutes", 0)) or 0
        if not (0 < minutes <= 43200):
            raise EngineError(ErrCode.E_OP_VALIDATION,
                              "یادآور: minutes باید بین ۱ تا ۴۳۲۰۰ باشد",
                              node=self.run.node)
        key = a.get("key") or f"{self.run.run_id}:{self.run.node}"
        ok = self.run.store.add_timer(
            self.run.bot, "remind", _time.time() + minutes * 60,
            {"bot": self.run.bot, "chat": self.run.chat, "uid": self.run.uid,
             "text": self.interp(a.get("value", "")), "goto": a.get("goto")},
            key=key)
        self.run.log("op", "یادآور " + ("ثبت شد" if ok else "از قبل ثبت بود (keyed)") +
                     f" — {minutes} دقیقه")

    # ── جداول داده ──────────────────────────────────────────
    def _table_schema(self, name: str) -> dict:
        tables = (self.run.doc.get("data") or {}).get("tables") or []
        for t in tables:
            if t.get("name") == name:
                return t
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          f"جدول اعلان‌نشده: {name!r}", node=self.run.node)

    def _check_perm(self, schema: dict, action: str) -> None:
        """کنترل دسترسی سه‌لایه (۷.۴): دامنه + مجوز جدول + نقش فراخوان."""
        perms = schema.get("perms") or {}
        role = self._role()
        if action == "read_all":
            need = perms.get("read", "owner")
            if need == "none" or (need == "owner" and role != "owner"):
                raise EngineError(ErrCode.E_ACCESS_DENIED,
                                  f"خواندن مشترک جدول {schema.get('name')} "
                                  f"نیاز به نقش {need} دارد", node=self.run.node)
        if action == "write_shared":
            w = perms.get("write", "user")
            if w == "none" or (w == "staff" and role == "user"):
                raise EngineError(ErrCode.E_ACCESS_DENIED,
                                  f"نوشتن در جدول مشترک {schema.get('name')} "
                                  f"نیاز به نقش {w} دارد", node=self.run.node)

    def _role(self) -> str:
        g = self.vars.getter()
        if g("is_owner"):
            return "owner"
        if g("is_admin"):
            return "staff"
        return "user"

    def _validate_row(self, schema: dict, data: dict) -> dict:
        """اعتبارسنجی ردیف در برابر طرح (۷.۴) — خطا = OP.VALIDATION."""
        fields = schema.get("fields") or []
        out = {}
        for f in fields:
            name, typ = f.get("name"), f.get("type", "text")
            v = data.get(name)
            s = "" if v is None else str(v)
            if f.get("required") and not s.strip():
                raise EngineError(ErrCode.E_OP_VALIDATION,
                                  f"فیلد الزامی «{name}» خالی است",
                                  node=self.run.node)
            if not s:
                continue
            if typ == "number":
                n = to_num(s)
                if n is None:
                    raise EngineError(ErrCode.E_OP_VALIDATION,
                                      f"فیلد «{name}» باید عدد باشد",
                                      node=self.run.node)
                if f.get("min") is not None and n < float(f["min"]):
                    raise EngineError(ErrCode.E_OP_VALIDATION,
                                      f"فیلد «{name}» کمتر از {f['min']} است",
                                      node=self.run.node)
                if f.get("max") is not None and n > float(f["max"]):
                    raise EngineError(ErrCode.E_OP_VALIDATION,
                                      f"فیلد «{name}» بیشتر از {f['max']} است",
                                      node=self.run.node)
            if typ == "phone" and not re.match(r"^\+?\d[\d\s-]{7,14}$",
                                               fa_digits(s).strip()):
                raise EngineError(ErrCode.E_OP_VALIDATION,
                                  f"فیلد «{name}» تلفن معتبر نیست",
                                  node=self.run.node)
            if typ == "email" and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
                                               s.strip()):
                raise EngineError(ErrCode.E_OP_VALIDATION,
                                  f"فیلد «{name}» ایمیل معتبر نیست",
                                  node=self.run.node)
            if typ == "bool" and s not in ("0", "1", "true", "false", "بله", "خیر"):
                raise EngineError(ErrCode.E_OP_VALIDATION,
                                  f"فیلد «{name}» باید بولی باشد",
                                  node=self.run.node)
            if typ == "select" and f.get("options") and s not in f["options"]:
                raise EngineError(ErrCode.E_OP_VALIDATION,
                                  f"فیلد «{name}» باید یکی از "
                                  f"{f['options']} باشد", node=self.run.node)
            out[name] = s[:MAX_REC_VAL]
        return out

    def _rec_rows(self, table: str, uid: str | None):
        """ردیف‌های جدول — در Sandbox از حافظه."""
        if self.vars.sandbox is not None:
            return list(self.vars.sandbox.recs.get(table) or [])
        return self.run.store.rec_rows(self.run.bot, table, uid=uid)

    def _op_table_insert(self, a):
        schema = self._table_schema(a.get("table"))
        shared = a.get("scope") == "all"
        if shared:
            self._check_perm(schema, "write_shared")
        raw = a.get("data") or {}
        if isinstance(raw, dict):
            data = {k: self.interp(str(v)) for k, v in raw.items()}
        else:  # شکل قدیمی «a|b|c» → f1,f2,f3
            data = {f"f{i+1}": self.interp(x)
                    for i, x in enumerate(str(raw).split("|"))}
        data = self._validate_row(schema, data)
        cap = 500 if shared else 100
        uid_owner = None if shared else self.run.uid
        if self.vars.sandbox is not None:
            rows = self.vars.sandbox.recs.setdefault(a["table"], [])
            if len(rows) >= cap:
                self.run.log("warn", f"سقف ردیف جدول {a['table']} پر است")
                return
            n = self.vars.sandbox.rec_seq.get(a["table"], 0) + 1
            self.vars.sandbox.rec_seq[a["table"]] = n
            rows.append({"id": -(len(rows) + 1), "u": self.run.uid, "n": n,
                         "d": data, "ct": _time.time()})
        else:
            if self.run.store.rec_count(self.run.bot, a["table"],
                                        uid_owner) >= cap:
                self.run.log("warn", f"سقف ردیف جدول {a['table']} پر است")
                return
            n = self.run.store.rec_insert(self.run.bot, a["table"],
                                          self.run.uid, data)
        self.run.log("op", f"ردیف {n} به «{a['table']}» اضافه شد")

    def _match_when(self, row: dict, when: dict | None) -> bool:
        """شرط ساده when (رفتار v1 _rec_query): {var(field), op, value}."""
        if not when:
            return True
        f = str(when.get("var") or "")
        op = when.get("op", "==")
        if f in REC_BUILTINS:
            a = str(row.get(f, ""))
            raw = self.interp(str(when.get("value", "")))
            b = str(int(to_num(raw)) if to_num(raw) is not None else raw) \
                if f in ("n", "u") else raw
        else:
            a = str((row.get("d") or {}).get(f, ""))
            b = self.interp(str(when.get("value", "")))
        if op == "empty":
            return a.strip() == ""
        if op == "filled":
            return a.strip() != ""
        if op == "contains":
            return norm_fa(b) in norm_fa(a)
        x, y = to_num(a), to_num(b)
        if op in ("==", "!="):
            eq = (x == y) if (x is not None and y is not None) else \
                a.strip().casefold() == b.strip().casefold()
            return eq if op == "==" else not eq
        if x is None or y is None:
            return False
        return {">": x > y, ">=": x >= y, "<": x < y, "<=": x <= y}.get(op, False)

    def _filtered_rows(self, a, schema):
        shared = a.get("scope") == "all"
        if shared:
            self._check_perm(schema, "read_all")
        rows = self._rec_rows(a.get("table", ""), None if shared else self.run.uid)
        return [r for r in rows if self._match_when(r, a.get("when"))]

    def _op_table_get(self, a):
        schema = self._table_schema(a.get("table"))
        rows = self._filtered_rows(a, schema)   # نزولی بر اساس n
        pfx = str(a.get("var") or "")
        if not rows:
            self.run.log("info", f"جدول «{a.get('table')}» ردیف منطبق ندارد")
            return
        row = rows[0]
        for f in schema.get("fields") or []:
            self.vars.set_user(f"{pfx}_{f['name']}" if pfx else f["name"],
                               str((row.get("d") or {}).get(f["name"], "")))
        self.vars.set_user(f"{pfx}_n" if pfx else "n", str(row.get("n", "")))

    def _op_table_update(self, a):
        schema = self._table_schema(a.get("table"))
        rows = self._filtered_rows(a, schema)
        if not rows:
            return
        upd = {k: self.interp(str(v)) for k, v in (a.get("data") or {}).items()}
        upd = self._validate_row(schema, {**rows[0].get("d", {}), **upd})
        if self.vars.sandbox is not None:
            for r in rows:
                r["d"] = {**r["d"], **upd}
        else:
            for r in rows:
                merged = {**r["d"], **upd}
                self.run.store.rec_update(r["id"], merged)

    def _op_table_inc(self, a):
        schema = self._table_schema(a.get("table"))
        rows = self._filtered_rows(a, schema)
        step = to_num(self.interp(str(a.get("value", "1")))) or 1
        k = str(a.get("var") or "")
        if not k:
            return
        if rows:
            r = rows[0]
            cur = to_num((r.get("d") or {}).get(k)) or 0
            if self.vars.sandbox is not None:
                r["d"] = {**r["d"], k: str(cur + step)}
            else:
                self.run.store.rec_update(r["id"], {**r["d"], k: str(cur + step)})
        elif a.get("upsert"):
            self._op_table_insert({**a, "data": {k: str(step)}})

    def _op_table_remove(self, a):
        schema = self._table_schema(a.get("table"))
        rows = self._filtered_rows(a, schema)
        if self.vars.sandbox is not None:
            ids = {r["id"] for r in rows}
            self.vars.sandbox.recs[a["table"]] = [
                r for r in self.vars.sandbox.recs.get(a["table"], [])
                if r["id"] not in ids]
        else:
            self.run.store.rec_delete([r["id"] for r in rows])
        self.run.log("op", f"{len(rows)} ردیف از «{a.get('table')}» حذف شد")

    def _op_table_search(self, a):
        schema = self._table_schema(a.get("table"))
        shared = a.get("scope") == "all"
        if shared:
            self._check_perm(schema, "read_all")
        q = norm_fa(self.interp(str(a.get("query") or "")))
        fields = a.get("fields") or [f["name"] for f in schema.get("fields") or []]
        limit = min(int(to_num(a.get("limit")) or 10),
                    self.run.limits.search_limit)
        rows = self._rec_rows(a.get("table", ""),
                              None if shared else self.run.uid)
        hits = [r for r in rows
                if (not q or any(q in norm_fa(str((r.get("d") or {}).get(f, "")))
                                 for f in fields))]
        pfx = str(a.get("var") or a.get("save") or "")
        self.vars.set_user(f"{pfx}_count" if pfx else "count", str(len(hits)))
        if hits[:limit]:
            for f in schema.get("fields") or []:
                self.vars.set_user(f"{pfx}_{f['name']}" if pfx else f["name"],
                                   str((hits[0].get("d") or {}).get(f["name"], "")))

    # ── HTTP (شکل ساده fetch — شکل کامل در نود integ.call) ──
    async def _op_http_request(self, a):
        url = self.interp(str(a.get("url") or ""))
        var = str(a.get("var") or "")
        try:
            res = await self.run.http_fetch(url)
        except EngineError as e:
            self.run.log("error", f"{e.code.value}: {e.msg}")
            return
        if not res.ok():
            self.run.log("error", f"HTTP {res.status}")
            return
        val = pick_path(res.json, str(a.get("pick") or "")) if res.json is not None else None
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            val = _fmt_num(val)
        self.vars.set_user(var, str(val if val is not None else "")[:200])

    # ── عملیات وابسته به ماژول‌های بعدی (پیش‌نیاز) ───────────
    def _op_commerce_disc(self, a):
        self.run.log("error", "commerce.disc نیاز به ماژول پرداخت دارد (فاز ۶)")

    def _op_sub_grant(self, a):
        plan, days = str(a.get("plan") or ""), int(to_num(a.get("days")) or 30)
        self.run.store.sub_set(self.run.bot, self.run.uid, plan, days)
        if a.get("var"):
            self.vars.set_user(a["var"], "1")
        self.run.log("op", f"اشتراک «{plan}» برای {days} روز فعال شد")

    def _op_sub_revoke(self, a):
        self.run.log("op", "اشتراک لغو شد")

    def _op_game_play(self, a):
        self.run.log("error", "game.play نیاز به ماژول بازی‌ها دارد (فاز ۵)")


def _is_coro(fn) -> bool:
    import inspect
    return inspect.iscoroutinefunction(fn)


def _fmt_num(v) -> str:
    """عدد → رشته تمیز (بدون .0 اضافی)."""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)
