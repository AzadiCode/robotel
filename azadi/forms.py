# -*- coding: utf-8 -*-
"""azadi/forms.py — ④ فرم‌ساز (فاز ۵، بخش ۴)

فرم‌های قابل ترکیب با ۱۰ نوع فیلد + اعتبارسنجی + فیلد شرطی:

  متن، عدد، ایمیل، شماره تلفن، عکس، فایل، انتخاب تکی، انتخاب چندگانه،
  تاریخ (شمسی/میلادی)، تأیید (بله/خیر)

  • هر فیلد می‌تواند «when» داشته باشد — شرط برقرار نباشد، فیلد رد می‌شود.
  • فیلدهای انتخابی/تأیید به‌صورت دکمه درخط هم پاسخ می‌گیرند (و متن هم).
  • پاسخ‌ها هم در متغیرها (save) و هم — با save_table — به‌صورت ردیف در
    جدول Data Engine ذخیره می‌شوند (نیازمند طرح جدول معتبر).

نوع نود: form.builder — انتظار ماندگار با kind=formx از طریق نقطه
گسترش MODULE_WAITS موتور؛ هیچ منطق موازی خارج از قرارداد Run ساخته
نمی‌شود.
"""
from __future__ import annotations

import re

from engine2.errors import EngineError, ErrCode
from engine2.lang import eval_cond, fa_digits, norm_fa, to_num

from .data_engine import DataEngine, date_display_fa, normalize_date

__all__ = ["FORM_FIELD_TYPES", "validate_answer", "form_builder_module",
           "behavior_form_builder", "feed_formx", "writes_of_form"]

# ═══════════════════════ انواع فیلد (رقیق رجیستری kind=form_field) ═══════════════════════
FORM_FIELD_TYPES = ("text", "number", "email", "phone", "photo", "file",
                    "select", "multiselect", "date", "confirm")

MAX_OPTIONS = 12


def _opts(field: dict) -> list[str]:
    raw = field.get("options") or []
    if isinstance(raw, str):
        raw = [x.strip() for x in raw.split("|") if x.strip()]
    return [str(x) for x in raw[:MAX_OPTIONS]]


def _match_opt(options: list[str], answer: str) -> str | None:
    """پاسخ متن آزاد → گزینه منطبق (شماره یا برچسب، با نرمال‌سازی فارسی)."""
    a = norm_fa(answer)
    if re.match(r"^\d+$", fa_digits(a).strip()):
        i = int(fa_digits(a).strip()) - 1
        if 0 <= i < len(options):
            return options[i]
    for o in options:
        if norm_fa(o) == a:
            return o
    return None


def validate_answer(field: dict, answer: str, ev_type: str,
                    payload: dict | None = None) -> tuple[bool, str, str]:
    """اعتبارسنجی پاسخ یک فیلد → (ok, مقدار_نرمال, پیام_خطا).

    ok=False یعنی پاسخ نامعتبر است و باید دوباره پرسیده شود.
    مقدار سوم فقط در صورت خطا معنا دارد.
    """
    t = field.get("type") or "text"
    a = str(answer or "").strip()
    payload = payload or {}
    skip = str(field.get("skip") or "")
    if skip and a == skip:
        return True, "", ""                      # ردکردن آگاهانه

    if t == "text":
        if not a:
            return False, "", "پاسخ خالی است"
        mn, mx = field.get("min"), field.get("max")
        if mn is not None and len(a) < int(mn):
            return False, "", f"پاسخ باید حداقل {mn} نویسه باشد"
        if mx is not None and len(a) > int(mx):
            return False, "", f"پاسخ باید حداکثر {mx} نویسه باشد"
        pat = str(field.get("pattern") or "")
        if pat:
            if len(pat) > 80:
                return False, "", "الگوی اعتبارسنجی بیش از حد مجاز است"
            try:
                if not re.fullmatch(pat, a):
                    return False, "", "پاسخ با الگوی خواسته‌شده نمی‌خواند"
            except re.error:
                return False, "", "الگوی اعتبارسنجی نامعتبر است"
        return True, a[:200], ""

    if t == "number":
        n = to_num(a)
        if n is None:
            return False, "", "پاسخ باید عدد باشد"
        if field.get("min") is not None and n < float(field["min"]):
            return False, "", f"عدد باید ≥ {field['min']} باشد"
        if field.get("max") is not None and n > float(field["max"]):
            return False, "", f"عدد باید ≤ {field['max']} باشد"
        return True, (str(int(n)) if float(n).is_integer() else str(n)), ""

    if t == "email":
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", a):
            return False, "", "ایمیل معتبر نیست"
        return True, a, ""

    if t == "phone":
        if not re.match(r"^\+?\d[\d\s-]{7,14}$", fa_digits(a)):
            return False, "", "شماره تلفن معتبر نیست"
        return True, fa_digits(a).replace(" ", ""), ""

    if t == "photo":
        if ev_type == "tg.message.media" and payload.get("kind") == "photo":
            return True, str(payload.get("file_id") or ""), ""
        return False, "", "یک عکس بفرست" + (
            f" (یا بنویس «{skip}»)" if skip else "")

    if t == "file":
        if ev_type == "tg.message.media" and payload.get("kind") == "document":
            return True, str(payload.get("file_id") or ""), ""
        return False, "", "یک فایل/سند بفرست" + (
            f" (یا بنویس «{skip}»)" if skip else "")

    if t == "select":
        opts = _opts(field)
        if not opts:
            return False, "", "فیلد انتخابی بدون گزینه است (نقص تنظیم)"
        hit = _match_opt(opts, a)
        if hit is None:
            return False, "", "یکی از گزینه‌ها را انتخاب کن"
        return True, hit, ""

    if t == "multiselect":
        opts = _opts(field)
        if not opts:
            return False, "", "فیلد چندگزینه‌ای بدون گزینه است (نقص تنظیم)"
        picked = []
        for part in re.split(r"[،,؛;|+]", a):
            part = part.strip()
            if not part:
                continue
            hit = _match_opt(opts, part)
            if hit is None:
                return False, "", f"«{part}» در گزینه‌ها نیست"
            if hit not in picked:
                picked.append(hit)
        if not picked:
            return False, "", "حداقل یک گزینه انتخاب کن (با «،» جدا کن)"
        mn = int(field.get("min") or 1)
        if len(picked) < mn:
            return False, "", f"حداقل {mn} گزینه لازم است"
        return True, "|".join(picked), ""

    if t == "date":
        iso = normalize_date(a)
        if iso is None:
            return False, "", "تاریخ معتبر نیست (مثل ۱۴۰۳/۰۵/۱۲ یا 2024-08-01)"
        return True, iso, ""

    if t == "confirm":
        if norm_fa(a) in ("بله", "yes", "y", "1", "+", "تایید", "تأیید"):
            return True, "1", ""
        if norm_fa(a) in ("خیر", "no", "n", "0", "-", "رد"):
            return True, "", ""
        return False, "", "با «بله» یا «خیر» پاسخ بده"

    return False, "", f"نوع فیلد ناشناخته: {t}"


# ═══════════════════════ کمکی‌های نود ═══════════════════════
def _fields_of(settings: dict) -> list[dict]:
    out = []
    for i, f in enumerate(settings.get("fields") or []):
        if not isinstance(f, dict):
            continue
        f = dict(f)
        f.setdefault("id", f"f{i + 1}")
        out.append(f)
    return out


def writes_of_form(settings: dict, doc: dict) -> set:
    """متغیرهای نوشتنی فرم — برای writes_fn اظهارنامه نوع نود.

    نمایش فارسی تاریخ ({save}_fa) فقط وقتی اعلان شده باشد نوشته
    می‌شود؛ در غیر این صورت بی‌صدا کنار می‌رود (بدون خطای اعلان).
    """
    out = set()
    declared = set(((doc.get("data") or {}).get("vars") or {}) or {})
    for f in _fields_of(settings):
        if f.get("save"):
            out.add(str(f["save"]))
            if f.get("type") == "date" and f"{f['save']}_fa" in declared:
                out.add(f"{f['save']}_fa")
    return out


def _role_of(run) -> str:
    g = run.vars.getter()
    if g("is_owner"):
        return "owner"
    if g("is_admin"):
        return "staff"
    return "user"


def _field_active(run, field: dict, answers: dict) -> bool:
    """فیلد شرطی: شرط when در برابر متغیرها و پاسخ‌های تا این لحظه."""
    cond = field.get("when")
    if not cond:
        return True
    base = run.vars.getter()

    def getter(name):
        v = answers.get(name)
        return str(v) if v is not None else base(name)
    return eval_cond(cond, getter)


def _question_buttons(field: dict, fidx: int) -> tuple[list, dict]:
    """دکمه‌های درخط فیلد انتخابی + نقشه btn_id → (فیلد، گزینه)."""
    buttons, keymap = [], {}
    t = field.get("type")
    opts = _opts(field) if t in ("select", "multiselect") else \
        (["بله", "خیر"] if t == "confirm" else [])
    if not opts:
        return [], {}
    for j, o in enumerate(opts):
        bid = f"btn_{j // 3}_{j % 3}"
        buttons.append({"id": bid, "label": o, "kind": "goto"})
        keymap[bid] = (fidx, j)
    if t == "multiselect":
        bid = f"btn_{len(opts) // 3}_{len(opts) % 3}"
        if bid in keymap:                      # سرریز ردیف — جای امن
            bid = "btn_5_2"
        buttons.append({"id": bid, "label": "✅ تأیید انتخاب‌ها", "kind": "goto"})
        keymap[bid] = (fidx, -1)
    return buttons, keymap


async def _ask_field(run, node, fields, fidx: int, silent: bool) -> dict:
    """پرسیدن فیلد جاری؛ نقشه دکمه‌ها را برای callback برمی‌گرداند."""
    field = fields[fidx]
    q = "❓ " + run.interp(str(field.get("q") or ""))
    hint = str(field.get("help") or "")
    if hint:
        q += f"\n💡 {hint}"
    opts = _opts(field)
    if opts and field.get("type") in ("select", "multiselect"):
        q += "\n" + " · ".join(f"{i+1}) {o}" for i, o in enumerate(opts))
        if field.get("type") == "multiselect":
            q += "\n(چند گزینه را با «،» جدا کن یا با دکمه‌ها انتخاب کن)"
    buttons, keymap = _question_buttons(field, fidx)
    await run.tg_call(lambda: run.transport.send_message(
        run.chat, q, buttons=buttons or None, silent=silent))
    return keymap


def _advance(run, fields: list, i: int, answers: dict) -> int | None:
    """ردکردن فیلدهای شرطیِ غیرفعال؛ None یعنی فرم تمام است."""
    while i < len(fields):
        if _field_active(run, fields[i], answers):
            return i
        run.log("op", f"فیلد شرطی «{fields[i].get('q', '')[:30]}» رد شد")
        i += 1
    return None


# ═══════════════════════ رفتار نود form.builder ═══════════════════════
async def behavior_form_builder(run, node: dict):
    from engine2.runtime import now
    s = node.get("settings") or {}
    fields = _fields_of(s)
    if not fields:
        raise EngineError(ErrCode.E_NODE_EXEC, "فرم بدون سؤال است",
                          node=node.get("id"))
    invalid = [f for f in fields
               if (f.get("type") or "text") not in FORM_FIELD_TYPES]
    if invalid:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          f"نوع فیلد نامعتبر: {invalid[0].get('type')!r} "
                          f"(مجاز: {', '.join(FORM_FIELD_TYPES)})",
                          node=node.get("id"))
    for f in fields:
        if f.get("type") in ("select", "multiselect") and not _opts(f):
            raise EngineError(ErrCode.E_OP_VALIDATION,
                              f"فیلد انتخابی «{f.get('q', '')[:30]}» گزینه ندارد",
                              node=node.get("id"))
    timeout_min = float(to_num(s.get("timeout_min")) or 1440)
    silent = bool(s.get("silent"))
    intro = run.interp(s.get("text") or "")
    if intro:
        await run.tg_call(lambda: run.transport.send_message(
            run.chat, intro, silent=silent))
    fidx = _advance(run, fields, 0, {})
    if fidx is None:
        run.log("warn", "همه فیلدهای فرم شرطی و غیرفعال بودند؛ فرم تمام شد")
        from engine2.nodes import implicit_target
        tgt = implicit_target(node, "on_submit") or node.get("next")
        await run.resume(run.event, tgt)
        return
    keys = await _ask_field(run, node, fields, fidx, silent)
    run.park_wait({
        "kind": "formx", "node_id": node["id"], "capture": "all",
        "i": fidx, "answers": {}, "keys": keys, "sel": [],
        "expires_at": now() + timeout_min * 60,
    }, f"فرم ترکیبی شروع شد ({len(fields)} سؤال)")


# ═══════════════════════ تغذیه انتظار formx ═══════════════════════
async def feed_formx(run, node, w, ev) -> str:
    """رویداد ورودی به فرم در انتظار → resumed|ignored|waiting."""
    if run.status != "waiting":
        return "ignored"
    s = node.get("settings") or {}
    fields = _fields_of(s)
    silent = bool(s.get("silent"))
    fidx = w.get("i", 0)
    if fidx >= len(fields):
        return await _finish_form(run, node, w, ev, fields, silent)

    field = fields[fidx]

    # ── پاسخ با دکمه درخط ──────────────────────────────────
    if ev.type == "tg.callback":
        data = str(ev.payload.get("data") or "")
        hit = (w.get("keys") or {}).get(data)
        if hit is None:
            run.log("info", "callback فرم ناشناخته نادیده گرفته شد")
            return "waiting"
        cb_id = ev.payload.get("cb_id")
        f_hit, opt = hit
        if f_hit != fidx:
            return "waiting"                     # دکمه سؤال قبلی
        if cb_id:
            await run.transport.answer_callback(cb_id)
        t = field.get("type")
        if t == "multiselect":
            opts = _opts(field)
            if opt == -1:                        # تأیید انتخاب‌ها
                if not w.get("sel"):
                    if cb_id:
                        await run.transport.answer_callback(
                            cb_id, "حداقل یک گزینه انتخاب کن")
                    run.save()
                    return "waiting"
                answer = "|".join(opts[j] for j in w["sel"])
                w["sel"] = []
            else:
                sel = w.setdefault("sel", [])
                if opt in sel:
                    sel.remove(opt)
                else:
                    sel.append(opt)
                if cb_id:
                    await run.transport.answer_callback(
                        cb_id, "✓ " + _opts(field)[opt])
                run.save()
                return "waiting"
        elif t == "confirm":
            answer = "بله" if opt == 0 else "خیر"
        else:
            answer = _opts(field)[opt] if _opts(field) else ""
        ok, val, err = validate_answer(field, answer, "tg.message.text", {})
        if not ok:
            run.log("warn", f"پاسخ دکمه‌ای رد شد: {err}")
            run.save()
            return "waiting"
        return await _accept(run, node, w, ev, fields, fidx, val, silent)

    # ── پاسخ با پیام/رسانه ─────────────────────────────────
    if ev.type not in ("tg.message.text", "tg.message.media"):
        return "ignored"

    answer = ev.text() or "عکس ارسال شد"
    ok, val, err = validate_answer(field, answer, ev.type,
                                   ev.payload or {})
    if not ok:
        await run.tg_call(lambda: run.transport.send_message(
            run.chat, f"⛔ {err}؛ دوباره تلاش کن: " +
            run.interp(str(field.get("q") or "")), silent=silent))
        run.save()
        return "waiting"
    return await _accept(run, node, w, ev, fields, fidx, val, silent)


async def _accept(run, node, w, ev, fields, fidx, val, silent):
    field = fields[fidx]
    fid = str(field.get("id") or f"f{fidx + 1}")
    answers = w.setdefault("answers", {})
    if val != "" or not field.get("optional"):
        answers[fid] = val
    if field.get("save"):
        run.vars.set_user(str(field["save"]), val)
        if field.get("type") == "date":
            run.vars.set_user(f"{field['save']}_fa",
                              date_display_fa(val) if val else "")
    run.log("op", f"پاسخ «{field.get('q', '')[:30]}» ثبت شد")

    nxt = _advance(run, fields, fidx + 1, answers)
    if nxt is None:
        return await _finish_form(run, node, w, ev, fields, silent)
    w["i"] = nxt
    w["keys"] = await _ask_field(run, node, fields, nxt, silent)
    run.save()
    return "waiting"


async def _finish_form(run, node, w, ev, fields, silent):
    """پایان فرم: پیام پایان + ذخیره ردیف در Data Engine + مسیر ادامه."""
    from engine2.nodes import implicit_target
    s = node.get("settings") or {}
    answers = w.get("answers") or {}
    save_table = str(s.get("save_table") or "").strip()
    if save_table:
        from ._ctx import run_ctx
        data = {}
        for f in fields:
            fid = str(f.get("id") or "")
            key = str(f.get("save") or fid)
            if fid in answers and key:
                data[key] = answers[fid]
        try:
            eng = run.engine.m5.data
            ctx = run_ctx(run)
            res = eng.insert(ctx, run.doc, save_table, data, scope="own")
            run.log("op", f"پاسخ فرم در جدول «{save_table}» ذخیره شد "
                          f"(ردیف {res['n']})")
        except EngineError as e:
            e.node = e.node or node.get("id")
            run.status = "running"
            run.wait = None
            run.set_event(ev)
            from engine2.runtime import now
            run._seg_start = now()
            run._handle_error(e, node)
            return "resumed"
    if s.get("done"):
        await run.tg_call(lambda: run.transport.send_message(
            run.chat, run.interp(s["done"]), silent=silent))
    tgt = implicit_target(node, "on_submit") or node.get("next")
    await run.resume(ev, tgt)
    return "resumed"


# ═══════════════════════ اظهارنامه ماژول ═══════════════════════
def form_builder_module():
    """ماژول فرم‌ساز — نوع نود form.builder با قرارداد کامل MC-1."""
    from .registry import FieldSchema, ModuleDecl
    return ModuleDecl(
        id="form.builder", name="فرم‌ساز", kind="node", category="form",
        version="1.0.0",
        description="فرم چندسؤالی ترکیبی با ۱۰ نوع فیلد، فیلد شرطی، "
                    "دکمه‌های درخط برای انتخاب‌ها و ذخیره پاسخ در جدول",
        input_schema=(
            FieldSchema("text", "متن آغازین", "textarea", max=3500),
            FieldSchema("fields", "سؤال‌ها (۱۰ نوع فیلد + شرطی)", "formfields",
                        req=True),
            FieldSchema("save_table", "جدول ذخیره پاسخ (اختیاری)", "text"),
            FieldSchema("done", "پیام پایان", "textarea", max=3500),
            FieldSchema("timeout_min", "انقضا (دقیقه)", "number",
                        default=1440, min=1, max=43200),
            FieldSchema("silent", "بدون صدا", "bool", default=False),
        ),
        output_schema=(
            FieldSchema("{save}", "پاسخ هر فیلد در متغیر خودش"),
            FieldSchema("row", "ردیف ساخته‌شده در جدول (اگر save_table)"),
        ),
        permissions=("forms",),
        dependencies=("connector:telegram.api", "module:data_engine"),
        compatibility="2.0.0",
        validator=_validate_form_settings,
        executor=behavior_form_builder,
        acceptance_tests=("accept:form.builder",),
        limits=("۱۰ نوع فیلد مجاز", "حداکثر ۱۲ گزینه در هر فیلد انتخابی",
                "الگوی pattern ≤ ۸۰ نویسه"),
        access={"role": "user", "bot_rights": "—"},
        engine_key="form.builder",
    )


def _validate_form_settings(settings) -> list[str]:
    errs = []
    fields = settings.get("fields") or []
    if not fields:
        errs.append("فرم بدون سؤال است")
    for i, f in enumerate(fields):
        if not isinstance(f, dict) or not str(f.get("q") or "").strip():
            errs.append(f"متن سؤال {i + 1} خالی است")
            continue
        t = f.get("type") or "text"
        if t not in FORM_FIELD_TYPES:
            errs.append(f"سؤال {i + 1}: نوع نامعتبر {t!r}")
        if t in ("select", "multiselect") and not _opts(f):
            errs.append(f"سؤال {i + 1}: گزینه‌ای تعیین نشده")
        if t in ("select", "multiselect") and len(_opts(f)) > MAX_OPTIONS:
            errs.append(f"سؤال {i + 1}: بیش از {MAX_OPTIONS} گزینه")
        if f.get("save") and not re.match(r"^[a-z][a-z0-9_]{0,19}$",
                                          str(f.get("save"))):
            errs.append(f"سؤال {i + 1}: نام متغیر ذخیره نامعتبر")
    st = str(settings.get("save_table") or "")
    if st and not re.match(r"^[a-z][a-z0-9_]{1,30}$", st):
        errs.append("نام جدول ذخیره نامعتبر است")
    return errs
