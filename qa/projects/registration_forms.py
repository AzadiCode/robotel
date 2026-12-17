# -*- coding: utf-8 -*-
"""qa/projects/registration_forms.py — ربات پذیرش ۴: ثبت‌نام چندمرحله‌ای

دو فرم پشت‌سرهم (چندمرحله‌ای) با فیلد شرطی (دانشجو/معلم)، اعتبارسنجی
ایمیل/تلفن/تاریخ، یکتایی ایمیل در Data Engine، مرحلهٔ تأیید و ویرایش.
"""
from __future__ import annotations

from ._base import auto, cond, doc, implicit, node

BOT = "bot_reg"
NAME = "ربات ثبت‌نام و فرم‌های چندمرحله‌ای"
OWNER = 1


def build(base_url: str = "") -> dict:
    users = [
        {"name": "fullname", "type": "text", "required": True},
        {"name": "phone", "type": "phone"},
        {"name": "email", "type": "email", "required": True, "unique": "table"},
        {"name": "birth", "type": "date"},
        {"name": "role", "type": "text"},
        {"name": "student_id", "type": "text"},
        {"name": "subject", "type": "text"},
        {"name": "uid", "type": "text"},
    ]
    wf_main = {
        "id": "wf_main", "title": "ثبت‌نام", "entry": "n_start",
        "nodes": {
            "n_start": node(
                "n_start", "ui.message", title="شروع",
                settings={"text": "👋 به سامانهٔ ثبت‌نام خوش آمدید.\n"
                                  "شروع: /register · وضعیت: /status"}),
            "n_check": node(
                "n_check", "data.op", title="قبلاً ثبت‌نام؟",
                settings={"ops": [{
                    "op": "data.find", "table": "users", "var": "reg",
                    "filters": [{"var": "uid", "op": "==", "value": "{id}"}]}]},
                next="n_chr"),
            "n_chr": node(
                "n_chr", "flow.router", title="مسیر",
                outputs=[auto("p_has", cond("reg_count", ">", "0"),
                              "n_already")],
                next="n_form1"),
            "n_already": node(
                "n_already", "ui.message", title="قبلاً",
                settings={"text": "✅ شما قبلاً ثبت‌نام کرده‌اید ({role}).\n"
                                  "ویرایش ایمیل: /edit_email"}),
            "n_form1": node(
                "n_form1", "form.builder", title="فرم ۱",
                settings={
                    "text": "فرم ثبت‌نام — بخش ۱ از ۲",
                    "fields": [
                        {"id": "fullname", "q": "نام و نام خانوادگی؟",
                         "type": "text", "save": "fullname", "min": 3},
                        {"id": "phone", "q": "شماره تماس؟", "type": "phone",
                         "save": "phone"},
                        {"id": "email", "q": "ایمیل؟", "type": "email",
                         "save": "email"},
                        {"id": "birth", "q": "تاریخ تولد؟ (مثل ۱۳۷۳/۰۵/۱۲)",
                         "type": "date", "save": "birth"},
                    ],
                    "timeout_min": 120,
                },
                outputs=[implicit("on_submit", "n_form2"),
                         implicit("on_error", "n_ferr")]),
            "n_form2": node(
                "n_form2", "form.builder", title="فرم ۲",
                settings={
                    "text": "بخش ۲ — نقش شما",
                    "fields": [
                        {"id": "role", "q": "نقش شما؟", "type": "select",
                         "options": ["دانشجو", "معلم"], "save": "role"},
                        {"id": "student_id", "q": "شماره دانشجویی؟",
                         "type": "number", "save": "student_id",
                         "when": {"var": "role", "op": "==", "value": "دانشجو"}},
                        {"id": "subject", "q": "درس/رشتهٔ تدریس؟",
                         "type": "text", "save": "subject",
                         "when": {"var": "role", "op": "==", "value": "معلم"}},
                        {"id": "confirm", "q": "اطلاعات ثبت شود؟",
                         "type": "confirm", "save": "confirmed"},
                    ],
                    "timeout_min": 120,
                },
                outputs=[implicit("on_submit", "n_confr"),
                         implicit("on_error", "n_ferr")]),
            "n_confr": node(
                "n_confr", "flow.router", title="تأیید نهایی",
                outputs=[auto("p_yes", cond("confirmed", "==", "1"),
                              "n_save")],
                next="n_cancelmsg"),
            "n_save": node(
                "n_save", "data.op", title="ثبت",
                settings={"ops": [{
                    "op": "data.upsert", "table": "users", "keys": "uid",
                    "data": "fullname={fullname},phone={phone},email={email},"
                            "birth={birth},role={role},"
                            "student_id={student_id|},subject={subject|},"
                            "uid={id}",
                    "var": "regnew"}]},
                on_error={"policy": "goto", "goto": "n_dup"},
                next="n_done"),
            "n_done": node(
                "n_done", "ui.message", title="پایان",
                settings={"text": "🎉 ثبت‌نام کامل شد، {fullname}!\nنقش: {role}"}),
            "n_dup": node(
                "n_dup", "ui.message", title="تکراری",
                settings={"text": "⚠️ این ایمیل قبلاً ثبت شده است.\n"
                                  "تغییر ایمیل: /edit_email"}),
            "n_cancelmsg": node(
                "n_cancelmsg", "ui.message", title="لغو",
                settings={"text": "ثبت‌نام لغو شد؛ هر وقت خواستی /register "
                                  "بزن."}),
            "n_ferr": node(
                "n_ferr", "ui.message", title="خطا",
                settings={"text": "⚠️ خطا در ثبت‌نام؛ دوباره تلاش کن."}),
            "n_efind": node(
                "n_efind", "data.op", title="پیدا کردن رکورد",
                settings={"ops": [{
                    "op": "data.find", "table": "users", "var": "ed",
                    "filters": [{"var": "uid", "op": "==", "value": "{id}"}]}]},
                next="n_edr"),
            "n_edr": node(
                "n_edr", "flow.router", title="مسیر",
                outputs=[auto("p_e", cond("ed_count", ">", "0"), "n_eform")],
                next="n_ereg"),
            "n_eform": node(
                "n_eform", "form.builder", title="فرم ایمیل",
                settings={"text": "ایمیل جدید:",
                          "fields": [{"id": "email", "q": "ایمیل جدید؟",
                                      "type": "email", "save": "email"}],
                          "timeout_min": 30},
                outputs=[implicit("on_submit", "n_esave"),
                         implicit("on_error", "n_ferr")]),
            "n_esave": node(
                "n_esave", "data.op", title="به‌روزرسانی",
                settings={"ops": [{
                    "op": "data.upsert", "table": "users", "keys": "uid",
                    "data": "email={email},uid={id}"}]},
                on_error={"policy": "goto", "goto": "n_dup"},
                next="n_edone"),
            "n_edone": node(
                "n_edone", "ui.message", title="به‌روز شد",
                settings={"text": "✉️ ایمیل شما به‌روزرسانی شد."}),
            "n_ereg": node(
                "n_ereg", "ui.message", title="بدون رکورد",
                settings={"text": "هنوز ثبت‌نام نکرده‌اید؛ اول /register."}),
            "n_status": node(
                "n_status", "data.query", title="وضعیت",
                settings={"table": "users", "var": "st", "size": 1,
                          "filters": [{"var": "uid", "op": "==",
                                       "value": "{id}"}]},
                next="n_str"),
            "n_str": node(
                "n_str", "flow.router", title="مسیر",
                outputs=[auto("p_r", cond("st_count", ">", "0"),
                              "n_st_yes")],
                next="n_st_no"),
            "n_st_yes": node(
                "n_st_yes", "ui.message", title="ثبت‌نام‌شده",
                settings={"text": "📋 ثبت‌نام‌شده — نقش: {st_role}"}),
            "n_st_no": node(
                "n_st_no", "ui.message", title="ثبت‌نام‌نشده",
                settings={"text": "ثبت‌نام نشده‌اید؛ /register"}),
        },
    }
    return doc(
        BOT, OWNER, name=NAME, workflows=[wf_main],
        commands={"register": "n_check", "status": "n_status",
                  "edit_email": "n_efind"},
        vars_={"fullname": "", "phone": "", "email": "", "birth": "",
               "birth_fa": "", "role": "", "student_id": "", "subject": "",
               "confirmed": "", "reg_count": "", "reg_n": "", "regnew": "",
               "ed_count": "", "ed_n": "", "st_count": "", "st_total": "",
               "st_pages": "", "st_n": "", "st_fullname": "", "st_phone": "",
               "st_email": "", "st_birth": "", "st_role": "",
               "st_student_id": "", "st_subject": "", "st_uid": ""},
        tables=[{"name": "users", "fields": users}],
    )


# ═══════════════════════ سناریوهای پذیرش ═══════════════════════
from qa.acceptance import Scenario  # noqa: E402


def _assert(c, m):
    if not c:
        raise AssertionError(m)


async def _register(sim, *, role="دانشجو", email="azadeh@example.com",
                    student_id="401123", subject="ریاضی", confirm="بله"):
    await sim.command("register")
    await sim.message("آزاده محمدی")
    await sim.message("09121234567")
    await sim.message(email)
    await sim.message("۱۳۷۳/۰۵/۱۲")
    await sim.message(role)
    if role == "دانشجو":
        await sim.message(student_id)
    if role == "معلم":
        await sim.message(subject)
    await sim.message(confirm)


def _first_row(engine, table="users"):
    rows = engine.store.rec_rows(BOT, table, "11")
    return rows[0]["d"] if rows else None


async def _scn_student_flow(ctx):
    sim = ctx.sim
    await _register(sim)
    joined = "\n".join(sim.texts())
    _assert("شماره دانشجویی؟" in joined, "فیلد شرطی دانشجو پرسیده نشد")
    _assert("درس/رشتهٔ تدریس؟" not in joined, "فیلد معلم نباید پرسیده شود")
    _assert(sim.has_text("🎉 ثبت‌نام کامل شد، آزاده محمدی!"),
            "پیام پایان ثبت‌نام ارسال نشد")
    row = _first_row(sim.engine)
    _assert(row and row.get("role") == "دانشجو" and
            row.get("student_id") == "401123" and
            row.get("email") == "azadeh@example.com",
            f"ردیف جدول ناقص است: {row}")
    _assert(row.get("birth") == "1994-08-03", f"تاریخ شمسی نرمال نشد: {row}")


async def _scn_teacher_flow(ctx):
    sim = ctx.sim
    await _register(sim, role="معلم", email="ostad@example.com")
    joined = "\n".join(sim.texts())
    _assert("درس/رشتهٔ تدریس؟" in joined, "فیلد شرطی معلم پرسیده نشد")
    _assert("شماره دانشجویی؟" not in joined, "فیلد دانشجو نباید پرسیده شود")
    row = _first_row(sim.engine)
    _assert(row and row.get("subject") == "ریاضی", f"ردیف معلم ناقص: {row}")


async def _scn_invalid_phone(ctx):
    sim = ctx.sim
    await sim.command("register")
    await sim.message("آزاده محمدی")
    await sim.message("abc")                     # تلفن نامعتبر
    _assert(sim.has_text("⛔ شماره تلفن معتبر نیست"),
            "تلفن نامعتبر رد نشد")
    await sim.message("09121234567")             # معتبر
    _assert(sim.has_text("ایمیل؟"), "سؤال بعدی نیامد")


async def _scn_duplicate_email(ctx):
    sim = ctx.sim
    await _register(sim, email="dup@example.com")
    with sim.as_user(22, chat=202, first_name="بهرام"):
        await _register(sim, email="dup@example.com")
    _assert(sim.has_text("⚠️ این ایمیل قبلاً ثبت شده است"),
            "یکتایی ایمیل اعمال نشد")
    total = sim.engine.store.rec_count(BOT, "users")
    _assert(total == 1, f"باید فقط یک ردیف باشد: {total}")


async def _scn_confirm_no(ctx):
    sim = ctx.sim
    await _register(sim, email="cancel@example.com", confirm="خیر")
    _assert(sim.has_text("ثبت‌نام لغو شد"), "مسیر لغو تأیید اجرا نشد")
    _assert(sim.engine.store.rec_count(BOT, "users") == 0,
            "با تأیید «خیر» نباید ردیف ثبت شود")


async def _scn_already_registered(ctx):
    sim = ctx.sim
    await _register(sim, email="once@example.com")
    await sim.command("register")
    _assert(sim.has_text("✅ شما قبلاً ثبت‌نام کرده‌اید"),
            "مسیر ثبت‌نام تکراری اجرا نشد")
    _assert(sim.engine.store.rec_count(BOT, "users", "11") == 1,
            "نباید رکورد تکراری ساخته شود")


async def _scn_edit_email(ctx):
    sim = ctx.sim
    await _register(sim, email="old@example.com")
    await sim.command("edit_email")
    await sim.message("new@example.com")
    _assert(sim.has_text("✉️ ایمیل شما به‌روزرسانی شد"),
            "ویرایش ایمیل انجام نشد")
    row = _first_row(sim.engine)
    _assert(row and row.get("email") == "new@example.com",
            f"ایمیل ردیف به‌روز نشد: {row}")


async def _scn_status_command(ctx):
    sim = ctx.sim
    await sim.command("status")
    _assert(sim.has_text("ثبت‌نام نشده‌اید"), "وضعیت خالی درست نیست")
    await _register(sim, email="st@example.com")
    await sim.command("status")
    _assert(sim.has_text("نقش: دانشجو"), "وضعیت ثبت‌نام‌شده درست نیست")


SCENARIOS = [
    Scenario("reg-01", "ثبت‌نام کامل دانشجو با فیلد شرطی", BOT,
             _scn_student_flow),
    Scenario("reg-02", "ثبت‌نام معلم — فیلد شرطی معکوس", BOT,
             _scn_teacher_flow),
    Scenario("reg-03", "رد شماره تلفن نامعتبر", BOT, _scn_invalid_phone),
    Scenario("reg-04", "یکتایی ایمیل بین کاربران", BOT, _scn_duplicate_email),
    Scenario("reg-05", "لغو در مرحلهٔ تأیید نهایی", BOT, _scn_confirm_no),
    Scenario("reg-06", "جلوگیری از ثبت‌نام تکراری", BOT,
             _scn_already_registered),
    Scenario("reg-07", "ویرایش ایمیل پس از ثبت‌نام", BOT, _scn_edit_email),
    Scenario("reg-08", "وضعیت ثبت‌نام قبل و بعد", BOT, _scn_status_command),
]
