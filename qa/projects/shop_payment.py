# -*- coding: utf-8 -*-
"""qa/projects/shop_payment.py — ربات پذیرش ۲: فروشگاه با سفارش و پرداخت

کاتالوگ دکمه‌ای ← ثبت سفارش در Data Engine ← پرداخت Stars با پیش‌پرداخت
و تأیید سمت سرور ← تحویل؛ به‌علاوه درگاه sandbox برای حمایت مالی.

قاعده محور: هیچ پرداختی صرفاً با callback تأییدنشده موفق نیست —
verify سمت سرور در PaymentEngine انجام می‌شود.
"""
from __future__ import annotations

from ._base import auto, cond, doc, implicit, node, user

BOT = "bot_shop"
NAME = "ربات فروشگاهی با سفارش و پرداخت"
OWNER = 1


def build(base_url: str = "") -> dict:
    orders = [{"name": "item", "type": "text"},
              {"name": "price", "type": "text"},
              {"name": "uid", "type": "text"},
              {"name": "status", "type": "text", "default": "pending"},
              {"name": "order_ref", "type": "text"}]
    wf_main = {
        "id": "wf_main", "title": "فروشگاه", "entry": "n_start",
        "nodes": {
            "n_start": node(
                "n_start", "ui.message", title="کاتالوگ",
                settings={"text": "🛍 فروشگاه آزادی\nمحصول را انتخاب کن:"},
                outputs=[user("p_p1", "☕ قهوه — ۲۵⭐", "n_b1"),
                         user("p_p2", "🍵 چای — ۱۵⭐", "n_b2")]),
            "n_b1": node("n_b1", "data.op", title="قهوه",
                         settings={"ops": [
                             {"op": "var.set", "var": "prod", "value": "قهوه"},
                             {"op": "var.set", "var": "price", "value": "25"}]},
                         next="n_order"),
            "n_b2": node("n_b2", "data.op", title="چای",
                         settings={"ops": [
                             {"op": "var.set", "var": "prod", "value": "چای"},
                             {"op": "var.set", "var": "price", "value": "15"}]},
                         next="n_order"),
            "n_order": node(
                "n_order", "data.op", title="سفارش",
                settings={"ops": [{
                    "op": "data.upsert", "table": "orders", "keys": "uid",
                    "data": "item={prod},price={price},uid={id},status=pending",
                    "var": "new"}]},
                next="n_route"),
            "n_route": node(
                "n_route", "flow.router", title="مسیر قیمت",
                outputs=[auto("p_25", cond("price", "==", "25"), "n_pay25"),
                         auto("p_15", cond("price", "==", "15"), "n_pay15")],
                next="n_payerr"),
            "n_pay25": node(
                "n_pay25", "pay.charge", title="پرداخت قهوه",
                settings={"title": "خرید {prod}", "amount": 25,
                          "gateway": "stars", "var": "order_id",
                          "timeout_min": 60,
                          "notify_text": "✅ پرداخت {order.amount} "
                                         "{order.currency} برای «{order.title}» "
                                         "تأیید شد."},
                outputs=[implicit("on_result", "n_paid"),
                         implicit("on_timeout", "n_timeout"),
                         implicit("on_error", "n_payerr")]),
            "n_pay15": node(
                "n_pay15", "pay.charge", title="پرداخت چای",
                settings={"title": "خرید {prod}", "amount": 15,
                          "gateway": "stars", "var": "order_id",
                          "timeout_min": 60,
                          "notify_text": "✅ پرداخت {order.amount} "
                                         "{order.currency} برای «{order.title}» "
                                         "تأیید شد."},
                outputs=[implicit("on_result", "n_paid"),
                         implicit("on_timeout", "n_timeout"),
                         implicit("on_error", "n_payerr")]),
            "n_paid": node(
                "n_paid", "data.op", title="به‌روزرسانی سفارش",
                settings={"ops": [{
                    "op": "data.upsert", "table": "orders",
                    "keys": "uid",
                    "data": "order_ref={order_id},item={prod},price={price},"
                            "uid={id},status=paid"}]},
                next="n_ship"),
            "n_ship": node(
                "n_ship", "ui.message", title="تحویل",
                settings={"text": "🎉 پرداخت موفق! «{prod}» برای شما ارسال "
                                  "شد.\nشناسه سفارش: {order_id}"}),
            "n_timeout": node(
                "n_timeout", "ui.message", title="انقضا",
                settings={"text": "⏰ مهلت پرداخت تمام شد؛ دوباره: /start"}),
            "n_payerr": node(
                "n_payerr", "ui.message", title="خطای پرداخت",
                settings={"text": "⚠️ پرداخت انجام نشد؛ پشتیبانی: /donate"}),
            "n_donate": node(
                "n_donate", "pay.charge", title="حمایت (sandbox)",
                settings={"title": "حمایت از ربات", "amount": 5,
                          "gateway": "sandbox", "var": "order_id",
                          "timeout_min": 30},
                outputs=[implicit("on_result", "n_thx"),
                         implicit("on_error", "n_payerr")]),
            "n_thx": node("n_thx", "ui.message", title="سپاس",
                          settings={"text": "❤️ از حمایت شما سپاسگزاریم!"}),
            "n_orders": node("n_orders", "data.query", title="سفارش‌ها",
                             settings={"table": "orders", "var": "o",
                                       "size": 5},
                             next="n_orders2"),
            "n_orders2": node(
                "n_orders2", "ui.message", title="کارنامه",
                settings={"text": "📦 {o_count} سفارش در کارنامهٔ شما."}),
        },
    }
    return doc(
        BOT, OWNER, name=NAME, workflows=[wf_main],
        commands={"donate": "n_donate", "orders": "n_orders"},
        vars_={"prod": "", "price": "", "new": "", "order_id": "",
               "o_count": "", "o_total": "", "o_pages": "", "o_n": "",
               "o_item": "", "o_price": "", "o_uid": "", "o_status": "",
               "o_order_ref": ""},
        tables=[{"name": "orders", "fields": orders}],
    )


# ═══════════════════════ سناریوهای پذیرش ═══════════════════════
from qa.acceptance import Scenario  # noqa: E402


def _assert(c, m):
    if not c:
        raise AssertionError(m)


async def _buy_coffee(sim):
    await sim.start()
    await sim.callback("p_p1")
    return sim.engine.store.uget(BOT, "11", "order_id")


async def _scn_full_payment(ctx):
    sim = ctx.sim
    order_id = await _buy_coffee(sim)
    _assert(order_id, "شناسه سفارش ساخته نشد")
    _assert(sim.calls_of("sendInvoice"), "فاکتور Stars ارسال نشد")
    await sim.payment_pre("pq1", 25, payload=order_id)
    _assert(any(s.get("op") == "pre_checkout" and s.get("ok")
                for s in sim.transport.sent),
            "پیش‌پرداخت تأیید نشد")
    await sim.payment_ok("chg_shop_1", 25, payload=order_id)
    m5 = sim.engine.m5
    order = m5.pay.get_order(order_id)
    _assert(order and order["status"] == "paid",
            f"سفارش paid نشد: {order and order['status']}")
    _assert(sim.has_text("🎉 پرداخت موفق! «قهوه»"),
            "پیام تحویل ارسال نشد")
    _assert(len(m5.pay.txns_of(BOT, order_id)) == 1,
            "دفتر تراکنش بیش از یک رکورد capture دارد")
    runs = sim.runs()
    _assert(all(r["status"] in ("completed", "waiting") for r in runs),
            "اجرایی failed شد")


async def _scn_unverified_payment(ctx):
    """پرداختِ بدون کانال احرازشده هرگز موفق نمی‌شود."""
    sim = ctx.sim
    order_id = await _buy_coffee(sim)
    await sim.payment_pre("pq2", 25, payload=order_id)
    await sim.payment_ok("chg_fake", 25, payload=order_id, verified=False)
    order = sim.engine.m5.pay.get_order(order_id)
    _assert(order["status"] == "pending",
            f"پرداخت تأییدنشده نباید ثبت شود: {order['status']}")
    _assert(not sim.has_text("پرداخت موفق"),
            "پیام تحویل نباید برای پرداخت تأییدنشده ارسال شود")
    run = sim.engine.store.active_run(BOT, "101")
    _assert(run and run["status"] == "waiting", "اجرا باید در انتظار بماند")


async def _scn_wrong_amount_pre(ctx):
    sim = ctx.sim
    order_id = await _buy_coffee(sim)
    await sim.payment_pre("pq3", 999, payload=order_id)   # مبلغ مغایر
    _assert(any(s.get("op") == "pre_checkout" and s.get("ok") is False
                for s in sim.transport.sent),
            "پیش‌پرداخت با مبلغ مغایر باید رد شود")


async def _scn_duplicate_charge(ctx):
    sim = ctx.sim
    order_id = await _buy_coffee(sim)
    await sim.payment_pre("pq4", 25, payload=order_id)
    await sim.payment_ok("chg_dup", 25, payload=order_id)
    await sim.payment_ok("chg_dup", 25, payload=order_id)  # تکراری
    n_fulfilled = sum(1 for t in sim.texts() if "🎉 پرداخت موفق!" in t)
    _assert(n_fulfilled == 1,
            "پرداخت تکراری نباید دوباره تحویل بسازد")
    _assert(len(sim.engine.m5.pay.txns_of(BOT, order_id)) == 1,
            "idempotency دفتر تراکنش شکست خورد")


async def _scn_sandbox_donation(ctx):
    sim = ctx.sim
    await sim.command("donate")
    _assert(sim.has_text("برای پرداخت"), "پیوند درگاه sandbox ارسال نشد")
    pend = sim.sandbox_pending()
    _assert(len(pend) == 1, "پرداخت sandbox ساخته نشد")
    pay = pend[0]
    order_id = pay["order_id"]
    # ۱) امضای نامعتبر — هرگز capture نمی‌شود
    bad = await sim.sandbox_callback(order_id, pay["gateway_ref"],
                                     valid_signature=False)
    _assert(not bad.get("captured"), "callback با امضای نامعتبر رد نشد")
    _assert(sim.engine.m5.pay.get_order(order_id)["status"] == "pending",
            "سفارش با امضای نامعتبر نباید paid شود")
    # ۲) امضای درست → verify سمت سرور → capture
    good = await sim.sandbox_callback(order_id, pay["gateway_ref"])
    _assert(good.get("captured"), "callback امضاشده capture نشد")
    _assert(sim.has_text("❤️ از حمایت"), "پیام سپاس ارسال نشد")


async def _scn_orders_history(ctx):
    sim = ctx.sim
    order_id = await _buy_coffee(sim)
    await sim.payment_pre("pq5", 25, payload=order_id)
    await sim.payment_ok("chg_hist", 25, payload=order_id)
    await sim.command("orders")
    _assert(sim.has_text("📦 1 سفارش"), "کارنامه سفارش‌ها درست نیست")


SCENARIOS = [
    Scenario("shop-01", "خرید کامل: سفارش ← Stars ← تأیید سرور ← تحویل", BOT,
             _scn_full_payment),
    Scenario("shop-02", "پرداخت تأییدنشده هرگز موفق نمی‌شود", BOT,
             _scn_unverified_payment),
    Scenario("shop-03", "رد پیش‌پرداخت با مبلغ مغایر", BOT, _scn_wrong_amount_pre),
    Scenario("shop-04", "پرداخت تکراری فقط یک‌بار ثبت می‌شود", BOT,
             _scn_duplicate_charge),
    Scenario("shop-05", "درگاه sandbox: امضای بد رد، امضای درست capture", BOT,
             _scn_sandbox_donation),
    Scenario("shop-06", "کارنامه سفارش‌ها از Data Engine", BOT,
             _scn_orders_history),
]
