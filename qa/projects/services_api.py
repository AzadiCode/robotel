# -*- coding: utf-8 -*-
"""qa/projects/services_api.py — ربات پذیرش ۵: خدماتی با API خارجی

درخواست وب واقعی (سرور آزمایشی محلی از همان SafeHttpClient) + متغیرها +
حلقه روی فهرست + تاب‌آوری خطای سرویس + محاسبهٔ امن + وب‌هوک امضاشده.
"""
from __future__ import annotations

from ._base import body_port, doc, implicit, node

BOT = "bot_srv"
NAME = "ربات خدماتی با API خارجی"
OWNER = 1


def build(base_url: str = "") -> dict:
    api = base_url or "http://127.0.0.1:9"
    wf_main = {
        "id": "wf_main", "title": "سرویس", "entry": "n_start",
        "nodes": {
            "n_start": node(
                "n_start", "ui.message", title="راهنما",
                settings={"text": "📡 سرویس قیمت لحظه‌ای\n"
                                  "/price بیت‌کوین · /report · /convert 2"}),
            "n_price": node(
                "n_price", "integ.request", title="قیمت",
                settings={"method": "get", "url": api + "/price",
                          "query": "sym={param}", "pick": "price",
                          "var": "price", "retries": 1, "timeout": 3},
                outputs=[implicit("on_result", "n_pmsg"),
                         implicit("on_error", "n_perr")]),
            "n_pmsg": node(
                "n_pmsg", "ui.message", title="نمایش",
                settings={"text": "💰 قیمت {param}: {price}"}),
            "n_perr": node(
                "n_perr", "ui.message", title="خطای سرویس",
                settings={"text": "⚠️ سرویس در دسترس نیست؛ بعداً تلاش کن."}),
            "n_seed": node(
                "n_seed", "data.op", title="شروع گزارش",
                settings={"ops": [{"op": "var.set", "var": "lines",
                                   "value": ""}]},
                next="n_loop"),
            "n_loop": node(
                "n_loop", "flow.loop", title="حلقه نمادها",
                settings={"max_iter": 4},
                outputs=[body_port("n_lget")],
                next="n_rpt"),
            "n_lget": node(
                "n_lget", "integ.request", title="قیمت نماد",
                settings={"method": "get", "url": api + "/price",
                          "query": "sym={run.i}", "pick": "line",
                          "var": "line", "retries": 0, "timeout": 2},
                outputs=[implicit("on_result", "n_lapp")],
                on_error={"policy": "goto", "goto": "n_lfail"}),
            "n_lapp": node(
                "n_lapp", "data.op", title="افزودن سطر",
                settings={"ops": [{"op": "var.set", "var": "lines",
                                   "value": "{lines|}• {line}\n"}]}),
            "n_lfail": node(
                "n_lfail", "data.op", title="خطای این نماد",
                settings={"ops": [{"op": "var.set", "var": "line",
                                   "value": "⚠️ خطای سرویس"}]},
                next="n_lapp"),
            "n_rpt": node(
                "n_rpt", "ui.message", title="گزارش",
                settings={"text": "📊 گزارش قیمت‌ها:\n{lines}"}),
            "n_conv": node(
                "n_conv", "integ.request", title="نرخ",
                settings={"method": "get", "url": api + "/rate",
                          "pick": "rate", "var": "rate", "retries": 1,
                          "timeout": 3},
                outputs=[implicit("on_result", "n_calc"),
                         implicit("on_error", "n_perr")]),
            "n_calc": node(
                "n_calc", "data.op", title="محاسبهٔ امن",
                settings={"ops": [{"op": "var.calc", "var": "result",
                                   "value": "{param}*{rate}"}]},
                next="n_cmsg"),
            "n_cmsg": node(
                "n_cmsg", "ui.message", title="نتیجه",
                settings={"text": "💱 {param} دلار = {result} تومان"}),
        },
    }
    wf_hook = {
        "id": "wf_hook", "title": "وب‌هوک", "entry": "n_push",
        "nodes": {
            "n_push": node(
                "n_push", "data.op", title="به‌روزرسانی",
                settings={"ops": [{"op": "var.set", "var": "price",
                                   "value": "{event.price}"}]},
                next="n_pushmsg"),
            "n_pushmsg": node(
                "n_pushmsg", "ui.message", title="اعلان",
                settings={"text": "📢 قیمت به‌روزرسانی شد: {price}"}),
        },
    }
    events = [{
        "id": "b_hook", "event": "sys.webhook", "scope": "private",
        "workflow": "wf_hook", "priority": 70, "enabled": True, "match": {},
    }]
    return doc(
        BOT, OWNER, name=NAME, workflows=[wf_main, wf_hook], events=events,
        commands={"price": "n_price", "report": "n_seed",
                  "convert": "n_conv"},
        vars_={"price": "", "line": "", "lines": "", "rate": "",
               "result": ""},
        payments=False,
    )


# ═══════════════════════ سناریوهای پذیرش ═══════════════════════
from qa.acceptance import Scenario  # noqa: E402


def _assert(c, m):
    if not c:
        raise AssertionError(m)


async def _scn_price_ok(ctx):
    ctx.http.route("/price", handler=lambda p, q: (
        200, {"price": 65000, "line": "بیت‌کوین: ۶۵٬۰۰۰"}))
    sim = ctx.sim
    res = await sim.command("price", "بیت‌کوین")
    _assert(res.action == "started", "دستور price اجرا نشد")
    _assert(sim.has_text("💰 قیمت بیت‌کوین: 65000"),
            "پیام قیمت درست نیست")
    _assert(sim.engine.store.uget(BOT, "11", "price") == "65000",
            "نتیجه API در متغیر ذخیره نشد")
    run = sim.run_of(res)
    _assert(run["status"] == "completed", "اجرا completed نشد")


async def _scn_price_500_retry_exhausted(ctx):
    calls = {"n": 0}

    def handler(p, q):
        calls["n"] += 1
        return 500, {"err": "down"}

    ctx.http.route("/price", handler=handler)
    sim = ctx.sim
    res = await sim.command("price", "x")
    _assert(calls["n"] >= 2, f"تلاش مجدد انجام نشد ({calls['n']} فراخوانی)")
    _assert(sim.has_text("⚠️ سرویس در دسترس نیست"),
            "مسیر خطای سرویس اجرا نشد")
    run = sim.run_of(res)
    _assert(run["status"] == "completed",
            "خطای مدیریت‌شده باید اجرا را completed کند")


async def _scn_timeout(ctx):
    ctx.http.route("/price", handler=lambda p, q: (200, {"price": 1}),
                   delay=4.5)         # بیشتر از مهلت ۳ ثانیهٔ نود
    sim = ctx.sim
    await sim.command("price", "slow")
    _assert(sim.has_text("⚠️ سرویس در دسترس نیست"),
            "انقضای مهلت باید به مسیر خطا برود")
    _assert(sim.engine.store.uget(BOT, "11", "price") in (None, ""),
            "نتیجهٔ نرسیده نباید ذخیره شود")


async def _scn_report_loop(ctx):
    lines = {0: ("بیت‌کوین: ۶۵٬۰۰۰", 65000), 1: ("اتریوم: ۳٬۴۰۰", 3400),
             2: ("تون‌کوین: ۲.۱", 2.1)}

    def handler(p, q):
        sym = str(q.get("sym", ""))
        if sym.isdigit() and int(sym) in lines:
            return 200, {"line": lines[int(sym)][0],
                         "price": lines[int(sym)][1]}
        return 500, {"err": "down"}               # نماد ۳: خطای دائمی

    ctx.http.route("/price", handler=handler)
    sim = ctx.sim
    res = await sim.command("report")
    _assert(sim.has_text("📊 گزارش قیمت‌ها:"), "سربرگ گزارش نیامد")
    _assert(sim.has_text("• بیت‌کوین: ۶۵٬۰۰۰"), "سطر نماد ۰ نیامد")
    _assert(sim.has_text("• اتریوم: ۳٬۴۰۰"), "سطر نماد ۱ نیامد")
    _assert(sim.has_text("• تون‌کوین: ۲.۱"), "سطر نماد ۲ نیامد")
    _assert(sim.has_text("• ⚠️ خطای سرویس"),
            "خطای یک نماد نباید کل گزارش را بکشد")
    run = sim.run_of(res)
    _assert(run["status"] == "completed", "گزارش باید کامل شود")


async def _scn_convert(ctx):
    ctx.http.route("/rate", json={"rate": 90000})
    sim = ctx.sim
    await sim.command("convert", "2")
    _assert(sim.has_text("💱 2 دلار = 180000 تومان"),
            "محاسبهٔ امن نرخ درست نیست")


async def _scn_webhook_push(ctx):
    sim = ctx.sim
    res = await sim.webhook({"price": "68000"})
    _assert(res.action == "started", f"وب‌هوک اجرا نشد: {res.action}")
    _assert(sim.has_text("📢 قیمت به‌روزرسانی شد: 68000"),
            "اعلان وب‌هوک ارسال نشد")
    _assert(sim.engine.store.uget(BOT, "11", "price") == "68000",
            "مقدار وب‌هوک در متغیر ذخیره نشد")


SCENARIOS = [
    Scenario("srv-01", "دریافت قیمت از API و ذخیره در متغیر", BOT,
             _scn_price_ok),
    Scenario("srv-02", "خطای ۵xx + تلاش مجدد + مسیر خطا", BOT,
             _scn_price_500_retry_exhausted),
    Scenario("srv-03", "انقضای مهلت درخواست (Timeout)", BOT, _scn_timeout),
    Scenario("srv-04", "گزارش حلقه‌ای با تاب‌آوری خطای یک نماد", BOT,
             _scn_report_loop),
    Scenario("srv-05", "تبدیل با محاسبهٔ امن AST", BOT, _scn_convert),
    Scenario("srv-06", "وب‌هوک امضاشده → متغیر + اعلان", BOT,
             _scn_webhook_push),
]
