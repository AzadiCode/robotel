# -*- coding: utf-8 -*-
"""qa/projects/support_ticketing.py — ربات پذیرش ۱: پشتیبانی و تیکتینگ

فرم چندسؤالی + ذخیره در Data Engine + مسیر شرطی دسته‌بندی + زیرجریان
اطلاع‌رسانی فوری به مالک برای تیکت‌های فنی + پرس‌وجو «تیکت‌های من».

سناریوهای پذیرش (ورودی/خروجی مورد انتظار/خطا/رفتار اجرایی) در
SCENARIOS — همه روی موتور واقعی اجرا می‌شوند.
"""
from __future__ import annotations

from ._base import auto, cond, doc, implicit, node, user

BOT = "bot_support"
NAME = "ربات پشتیبانی و تیکتینگ"
OWNER = 1


def build(base_url: str = "") -> dict:
    tickets = [{"name": "subject", "type": "text", "required": True},
               {"name": "category", "type": "text"},
               {"name": "desc", "type": "text"},
               {"name": "status", "type": "text", "default": "باز"},
               {"name": "uid", "type": "text"}]
    wf_main = {
        "id": "wf_main", "title": "پشتیبانی", "entry": "n_start",
        "nodes": {
            "n_start": node(
                "n_start", "ui.message", title="خوش‌آمد",
                settings={"text": "سلام {name} 👋\nبه پشتیبانی آزادی خوش آمدید."},
                outputs=[user("p_new", "🎫 ثبت تیکت جدید", "n_form"),
                         user("p_my", "📋 تیکت‌های من", "n_my")]),
            "n_form": node(
                "n_form", "form.builder", title="فرم تیکت",
                settings={
                    "text": "برای ثبت تیکت چند سؤال کوتاه دارم:",
                    "fields": [
                        {"id": "subject", "q": "موضوع تیکت؟", "type": "text",
                         "save": "subject", "min": 3, "max": 80},
                        {"id": "cat", "q": "دستهٔ تیکت؟", "type": "select",
                         "options": ["فنی", "مالی", "عمومی"],
                         "save": "category"},
                        {"id": "desc", "q": "توضیح — بنویس «رد» اگر نداری",
                         "type": "text", "save": "desc", "optional": True,
                         "skip": "رد"},
                    ],
                    "timeout_min": 60,
                },
                outputs=[implicit("on_submit", "n_save"),
                         implicit("on_error", "n_err")]),
            "n_save": node(
                "n_save", "data.op", title="ثبت در جدول",
                settings={"ops": [{
                    "op": "data.upsert", "table": "tickets",
                    "data": "subject={subject},category={category},"
                            "desc={desc|},uid={id},status=باز",
                    "var": "new"}]},
                on_error={"policy": "goto", "goto": "n_err"},
                next="n_route"),
            "n_route": node(
                "n_route", "flow.router", title="مسیر دسته",
                settings={"text": "دستهٔ عمومی ثبت شد."},
                outputs=[auto("p_tech", cond("category", "==", "فنی"),
                              "n_escalate"),
                         auto("p_fin", cond("category", "==", "مالی"),
                              "n_finmsg")],
                next="n_saved"),
            "n_escalate": node(
                "n_escalate", "flow.call", title="اطلاع فوری مالک",
                settings={"call": "wf_escalate",
                          "args": "subject={subject}"},
                next="n_saved"),
            "n_finmsg": node(
                "n_finmsg", "ui.message", title="مالی",
                settings={"text": "💰 تیکت مالی ثبت شد و به واحد مالی ارجاع شد."},
                next="n_saved"),
            "n_saved": node(
                "n_saved", "ui.message", title="پایان ثبت",
                settings={"text": "✅ تیکت «{subject}» ثبت شد ({category}).\n"
                                  "پیگیری: /tickets"}),
            "n_my": node(
                "n_my", "data.query", title="تیکت‌های من",
                settings={"table": "tickets", "var": "my", "size": 5},
                next="n_my2"),
            "n_my2": node(
                "n_my2", "ui.message", title="گزارش",
                settings={"text": "📋 شما {my_count} تیکت دارید.\n"
                                  "آخرین: «{my_subject}» — وضعیت {my_status}"}),
            "n_err": node(
                "n_err", "ui.message", title="خطا",
                settings={"text": "⚠️ خطا در ثبت تیکت؛ لطفاً دوباره تلاش کن."}),
        },
    }
    wf_escalate = {
        "id": "wf_escalate", "title": "اطلاع‌رسانی فوری", "entry": "e_note",
        "nodes": {
            "e_note": node(
                "e_note", "data.op", title="پیام به مالک",
                settings={"ops": [{
                    "op": "tg.send_message", "chat": str(OWNER),
                    "text": "🚨 تیکت فنی جدید: «{args.subject}» از @{username}"}]}),
        },
    }
    return doc(
        BOT, OWNER, name=NAME, workflows=[wf_main, wf_escalate],
        commands={"tickets": "n_my", "new": "n_form"},
        vars_={"subject": "", "category": "", "desc": "", "new": "",
               "my_count": "", "my_total": "", "my_pages": "", "my_n": "",
               "my_subject": "", "my_category": "", "my_desc": "",
               "my_status": "", "my_uid": ""},
        tables=[{"name": "tickets", "fields": tickets}],
        staff=[77],
    )


# ═══════════════════════ سناریوهای پذیرش ═══════════════════════
from qa.acceptance import Scenario  # noqa: E402


async def _new_ticket(sim, subject="خطای ورود", cat="فنی", desc="رد"):
    await sim.start()
    await sim.callback("p_new")
    await sim.message(subject)
    await sim.message(cat)
    await sim.message(desc)


def _assert(cond_, msg):                     # ادعای صریح سناریو
    if not cond_:
        raise AssertionError(msg)


async def _scn_new_ticket(ctx):
    sim = ctx.sim
    await _new_ticket(sim)
    _assert(sim.has_text("خوش آمدید"), "پیام خوش‌آمد ارسال نشد")
    _assert(sim.has_text("موضوع تیکت؟"), "سؤال اول فرم پرسیده نشد")
    _assert(sim.has_text("✅ تیکت «خطای ورود» ثبت شد (فنی)"),
            "پیام تأیید ثبت تیکت ارسال نشد")
    _assert(sim.engine.store.rec_count(BOT, "tickets", "11") == 1,
            "ردیف تیکت در جدول ثبت نشد")
    _assert(sim.has_text("🚨 تیکت فنی جدید: «خطای ورود»", chat="1"),
            "زیرجریان اطلاع‌رسانی فنی به مالک اجرا نشد")
    runs = sim.runs()
    _assert(runs and runs[0]["status"] == "completed",
            f"اجرای اصلی completed نشد: {runs[0]['status'] if runs else '—'}")


async def _scn_my_tickets(ctx):
    sim = ctx.sim
    await _new_ticket(sim)
    await sim.command("tickets")
    _assert(sim.has_text("📋 شما 1 تیکت دارید"), "شمارش تیکت‌ها درست نیست")
    _assert(sim.has_text("«خطای ورود»"), "آخرین تیکت در گزارش نیست")


async def _scn_invalid_answer(ctx):
    sim = ctx.sim
    await sim.start()
    await sim.callback("p_new")
    await sim.message("اب")                      # کوتاه‌تر از حداقل ۳
    _assert(sim.has_text("⛔"), "پاسخ نامعتبر رد نشد و دوباره پرسیده نشد")
    run = sim.engine.store.active_run(BOT, "101")
    _assert(run and run["status"] == "waiting",
            "فرم باید پس از پاسخ نامعتبر در انتظار بماند")
    await sim.message("مشکل تست")                # معتبر
    _assert(sim.has_text("دستهٔ تیکت؟"), "پس از پاسخ معتبر، سؤال بعدی نیامد")


async def _scn_finance_no_escalate(ctx):
    sim = ctx.sim
    await _new_ticket(sim, subject="فاکتور اشتباه", cat="مالی")
    _assert(sim.has_text("واحد مالی"), "مسیر مالی اجرا نشد")
    owner_msgs = sim.texts(chat="1")
    _assert(not any("فاکتور اشتباه" in t for t in owner_msgs),
            "تیکت مالی نباید به مالک اطلاع‌رسانی شود")


async def _scn_cancel_during_form(ctx):
    sim = ctx.sim
    await sim.start()
    await sim.callback("p_new")
    res = await sim.command("cancel")
    run = sim.engine.store.active_run(BOT, "101")
    _assert(run is None or run["status"] != "waiting",
            "فرم پس از /cancel باید بسته شود")
    _assert(res.action in ("resumed", "ignored"),
            f"پاسخ غیرمنتظره دستور لغو: {res.action}")


async def _scn_duplicate_update(ctx):
    """رویداد تکراری (همان update_id) فقط یک‌بار پردازش می‌شود."""
    sim = ctx.sim
    upd = {"update_id": 777_001,
           "message": {"message_id": 9, "text": "سلام",
                       "chat": {"id": 101, "type": "private"},
                       "from": {"id": 11, "first_name": "آزاده",
                                "username": "azadeh"}}}
    r1 = await sim.update(upd)
    r2 = await sim.update(dict(upd))             # دقیقاً همان update_id
    _assert(r2.action == "duplicate",
            f"رویداد تکراری باید duplicate باشد: {r2.action}")


SCENARIOS = [
    Scenario("sup-01", "ثبت تیکت فنی با فرم و زیرجریان اطلاع‌رسانی", BOT,
             _scn_new_ticket,
             description="ورودی: کلیک دکمه + ۳ پاسخ فرم؛ خروجی: ردیف جدول + "
                         "پیام مالک + اجرای completed"),
    Scenario("sup-02", "گزارش «تیکت‌های من» از Data Engine", BOT,
             _scn_my_tickets),
    Scenario("sup-03", "رد پاسخ نامعتبر فرم و درخواست مجدد", BOT,
             _scn_invalid_answer),
    Scenario("sup-04", "مسیر مالی بدون اطلاع‌رسانی فوری", BOT,
             _scn_finance_no_escalate),
    Scenario("sup-05", "لغو فرم با دستور cancel", BOT, _scn_cancel_during_form),
    Scenario("sup-06", "حذف رویداد تکراری update_id", BOT,
             _scn_duplicate_update),
]
