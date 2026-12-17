# -*- coding: utf-8 -*-
"""qa/projects/group_management.py — ربات پذیرش ۳: مدیریت گروه

درخواست عضویت (تأیید/رد بر پایهٔ لیست سیاه) + دستورهای مدیریتی با دو
لایه دسترسی: نقش موتور (مالک/کارکنان) و وضعیت گروه (ادمین تلگرام).
"""
from __future__ import annotations

from ._base import auto, cond, doc, node

BOT = "bot_group"
NAME = "ربات مدیریت گروه"
OWNER = 1
GROUP = "-400"


def build(base_url: str = "") -> dict:
    wf_main = {
        "id": "wf_main", "title": "مدیریت", "entry": "n_start",
        "nodes": {
            "n_start": node(
                "n_start", "ui.message", title="راهنما",
                settings={"text": "🤖 ربات مدیریت گروه آماده است.\n"
                                  "/ban <id> · /restrict <id> · /pin <msg_id> "
                                  "· /block <id> (بن دائمی)"}),
            "n_ban": node(
                "n_ban", "data.op", title="وضعیت فراخوان",
                settings={"ops": [{"op": "tg.member_status", "chat": "{gid}",
                                   "uid": "{id}", "var": "sender_status"}]},
                next="n_banr"),
            "n_banr": node(
                "n_banr", "flow.router", title="ادمین؟",
                settings={"text": "⛔️ فقط ادمین‌های گروه می‌توانند بن کنند."},
                outputs=[auto("p_adm", cond("sender_status", "==",
                                            "administrator"), "n_do_ban"),
                         auto("p_cre", cond("sender_status", "==", "creator"),
                              "n_do_ban")],
                next="n_notadm"),
            "n_do_ban": node(
                "n_do_ban", "data.op", title="بن",
                settings={"ops": [{"op": "tg.ban", "uid": "{param}"}]},
                on_error={"policy": "goto", "goto": "n_forbidden"},
                next="n_banned"),
            "n_banned": node("n_banned", "ui.message", title="بن شد",
                             settings={"text": "🚫 کاربر {param} بن شد."}),
            "n_notadm": node(
                "n_notadm", "ui.message", title="غیرادمین",
                settings={"text": "⛔️ فقط ادمین‌های گروه اجازهٔ این کار را "
                                  "دارند."}),
            "n_restrict": node(
                "n_restrict", "data.op", title="وضعیت فراخوان",
                settings={"ops": [{"op": "tg.member_status", "chat": "{gid}",
                                   "uid": "{id}", "var": "sender_status"}]},
                next="n_restr"),
            "n_restr": node(
                "n_restr", "flow.router", title="ادمین؟",
                settings={"text": "⛔️ فقط ادمین‌های گروه می‌توانند محدود کنند."},
                outputs=[auto("p_adm2", cond("sender_status", "==",
                                             "administrator"), "n_do_rest"),
                         auto("p_cre2", cond("sender_status", "==", "creator"),
                              "n_do_rest")],
                next="n_notadm"),
            "n_do_rest": node(
                "n_do_rest", "data.op", title="محدودسازی",
                settings={"ops": [{"op": "tg.restrict", "uid": "{param}",
                                   "allow": "send_messages"}]},
                on_error={"policy": "goto", "goto": "n_forbidden"},
                next="n_rested"),
            "n_rested": node("n_rested", "ui.message", title="محدود شد",
                             settings={"text": "🔇 کاربر {param} محدود شد."}),
            "n_pin": node(
                "n_pin", "data.op", title="سنجاق",
                settings={"ops": [{"op": "tg.pin", "msg_id": "{param}"}]},
                on_error={"policy": "goto", "goto": "n_forbidden"},
                next="n_pinned"),
            "n_pinned": node("n_pinned", "ui.message", title="سنجاق شد",
                             settings={"text": "📌 پیام {param} سنجاق شد."}),
            "n_block": node(
                "n_block", "data.op", title="لیست سیاه",
                settings={"ops": [{"op": "tg.ban", "uid": "{param}"}]},
                on_error={"policy": "goto", "goto": "n_forbidden"},
                next="n_blockok"),
            "n_blockok": node(
                "n_blockok", "ui.message", title="افزوده شد",
                settings={"text": "⚫️ کاربر {param} بن دائمی شد و درخواست "
                                  "عضویت بعدی‌اش به‌همراه سابقهٔ بن اعلام "
                                  "می‌شود."}),
            "n_approve": node(
                "n_approve", "data.op", title="تأیید عضویت",
                settings={"ops": [{"op": "tg.approve_join", "chat": "{gid}",
                                   "uid": "{param}"}]},
                on_error={"policy": "goto", "goto": "n_forbidden"},
                next="n_apok"),
            "n_apok": node(
                "n_apok", "ui.message", title="تأیید شد",
                settings={"text": "✅ عضویت {param} تأیید شد."}),
            "n_decline": node(
                "n_decline", "data.op", title="رد عضویت",
                settings={"ops": [{"op": "tg.decline_join", "chat": "{gid}",
                                   "uid": "{param}"}]},
                on_error={"policy": "goto", "goto": "n_forbidden"},
                next="n_decok"),
            "n_decok": node(
                "n_decok", "ui.message", title="رد شد",
                settings={"text": "⛔️ درخواست {param} رد شد."}),
            "n_forbidden": node(
                "n_forbidden", "ui.message", title="دسترسی",
                settings={"text": "🔒 این دستور فقط برای مدیریت ربات مجاز "
                                  "است."}),
        },
    }
    wf_join = {
        "id": "wf_join", "title": "درخواست عضویت", "entry": "n_join",
        "nodes": {
            "n_join": node(
                "n_join", "data.op", title="وضعیت عضو",
                settings={"ops": [{"op": "tg.member_status", "chat": "{gid}",
                                   "uid": "{event.target}",
                                   "var": "target_status"}]},
                next="n_joinr"),
            "n_joinr": node(
                "n_joinr", "flow.router", title="مسیر",
                outputs=[auto("p_bl", cond("target_status", "==", "kicked"),
                              "n_warn")],
                next="n_ask"),
            "n_warn": node(
                "n_warn", "data.op", title="اطلاع سابقهٔ بن",
                settings={"ops": [{
                    "op": "tg.send_message", "chat": str(OWNER),
                    "text": "⛔️ درخواست عضویت {event.target} دارای سابقهٔ بن "
                            "است.\nرد: /decline {event.target}"}]}),
            "n_ask": node(
                "n_ask", "data.op", title="اطلاع مالک",
                settings={"ops": [{
                    "op": "tg.send_message", "chat": str(OWNER),
                    "text": "👋 درخواست عضویت {event.target} منتظر تأیید است.\n"
                            "تأیید: /approve {event.target} · رد: /decline "
                            "{event.target}"}]}),
        },
    }
    events = [{
        "id": "b_join", "event": "tg.member_join", "scope": "group",
        "workflow": "wf_join", "priority": 60, "enabled": True,
        "match": {},
        "filter": {"var": "event.status", "op": "==", "value": "join_request"},
    }]
    return doc(
        BOT, OWNER, name=NAME, workflows=[wf_main, wf_join], events=events,
        commands={"ban": "n_ban", "restrict": "n_restrict", "pin": "n_pin",
                  "block": "n_block", "approve": "n_approve",
                  "decline": "n_decline"},
        vars_={"gid": GROUP, "sender_status": "", "target_status": ""},
        staff=[50],
    )


# ═══════════════════════ سناریوهای پذیرش ═══════════════════════
from qa.acceptance import Scenario  # noqa: E402


def _assert(c, m):
    if not c:
        raise AssertionError(m)


async def _scn_join_approve(ctx):
    sim = ctx.sim
    res = await sim.join_request(GROUP, 301, "پویا")
    _assert(res.action == "started", f"رویداد عضویت اجرا نشد: {res.action}")
    _assert(sim.has_text("منتظر تأیید است", chat="1"),
            "اطلاعِ مالک ارسال نشد")
    run = sim.run_of(res)
    _assert(run["status"] == "completed", "اجرای عضویت completed نشد")
    with sim.as_user(1, first_name="مالک"):          # مالک تأیید می‌کند
        await sim.command("approve", "301")
    approved = [c for c in sim.calls_of("approveChatJoinRequest")
                if str(c.get("user_id")) == "301"]
    _assert(approved, "دستور تأیید مالک اجرا نشد")
    _assert(sim.has_text("✅ عضویت 301 تأیید شد"), "پیام تأیید ارسال نشد")


async def _scn_join_decline_blocked(ctx):
    sim = ctx.sim
    with sim.as_user(1, first_name="مالک"):          # مالک: بن دائمی
        await sim.command("block", "302")
    _assert(sim.has_text("⚫️ کاربر 302"), "بن دائمی ناموفق بود")
    # سابقهٔ بن (kicked) → اطلاع به مالک با هشدار → رد با دستور مدیر
    sim.transport.members[(GROUP, "302")] = "kicked"
    await sim.join_request(GROUP, 302, "مزاحم")
    _assert(sim.has_text("سابقهٔ بن", chat="1"),
            "هشدار سابقهٔ بن به مالک اعلام نشد")
    with sim.as_user(1, first_name="مالک"):
        await sim.command("decline", "302")
    declined = [c for c in sim.calls_of("declineChatJoinRequest")
                if str(c.get("user_id")) == "302"]
    _assert(declined, "دستور رد مالک اجرا نشد")
    _assert(sim.has_text("⛔️ درخواست 302 رد شد"), "پیام رد ارسال نشد")


async def _scn_ban_by_group_admin(ctx):
    sim = ctx.sim
    sim.transport.members[(GROUP, "50")] = "administrator"
    with sim.as_user(50, chat=GROUP, chat_type="supergroup",
                     first_name="ادمین گروه"):
        res = await sim.command("ban", "777")
    _assert(any(b["uid"] == "777" and b["chat"] == GROUP
                for b in sim.transport.bans), "بن انجام نشد")
    _assert(sim.has_text("🚫 کاربر 777 بن شد", chat=GROUP),
            "پیام تأیید بن ارسال نشد")


async def _scn_ban_denied_for_non_staff(ctx):
    """ادمین گروه اما نه کارکنان ربات → لایهٔ دسترسی موتور رد می‌کند."""
    sim = ctx.sim
    sim.transport.members[(GROUP, "99")] = "administrator"
    with sim.as_user(99, chat=GROUP, chat_type="supergroup",
                     first_name="غریبه"):
        await sim.command("ban", "888")
    _assert(not any(b["uid"] == "888" for b in sim.transport.bans),
            "کاربر بدون نقش نباید بتواند بن کند")
    _assert(sim.has_text("🔒 این دستور فقط برای مدیریت", chat=GROUP),
            "مسیر خطای دسترسی اجرا نشد")


async def _scn_ban_non_admin_sender(ctx):
    sim = ctx.sim
    sim.transport.members[(GROUP, "98")] = "member"
    with sim.as_user(98, chat=GROUP, chat_type="supergroup",
                     first_name="عادی"):
        await sim.command("ban", "999")
    _assert(not any(b["uid"] == "999" for b in sim.transport.bans),
            "عضو عادی نباید بن کند")
    _assert(sim.has_text("فقط ادمین‌های گروه", chat=GROUP),
            "چک وضعیت گروه اجرا نشد")


async def _scn_pin_by_owner(ctx):
    sim = ctx.sim
    with sim.as_user(1, chat=GROUP, chat_type="supergroup",
                     first_name="مالک"):
        await sim.command("pin", "55")
    _assert((GROUP, 55) in sim.transport.pinned, "پیام سنجاق نشد")
    _assert(sim.has_text("📌 پیام 55", chat=GROUP), "پیام سنجاق ارسال نشد")


SCENARIOS = [
    Scenario("grp-01", "تأیید درخواست عضویت عادی", BOT, _scn_join_approve),
    Scenario("grp-02", "رد عضو لیست سیاه", BOT, _scn_join_decline_blocked),
    Scenario("grp-03", "بن توسط ادمین گروه (کارکنان ربات)", BOT,
             _scn_ban_by_group_admin),
    Scenario("grp-04", "رد بنِ ادمینِ گروه بدون نقش موتور (E_ACCESS_DENIED)",
             BOT, _scn_ban_denied_for_non_staff),
    Scenario("grp-05", "رد دستور عضو عادی گروه", BOT,
             _scn_ban_non_admin_sender),
    Scenario("grp-06", "سنجاش پیام توسط مالک", BOT, _scn_pin_by_owner),
]
