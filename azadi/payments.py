# -*- coding: utf-8 -*-
"""azadi/payments.py — ⑥ موتور پرداخت (فاز ۵، بخش ۶)

قرارداد عمومی درگاه‌های پرداخت:

  ایجاد سفارش → ایجاد پرداخت → دریافت نتیجه → تأیید سمت سرور →
  ثبت تراکنش → اعلان نتیجه
  (+ جلوگیری از پرداخت تکراری، مدیریت لغو و شکست)

قاعده امنیتی محور (شرط صریح دستور فاز ۵):
  «هیچ پرداختی صرفاً بر اساس callback تأییدنشده موفق محسوب نشود» —
  callback فقط وضعیت را به «در انتظار تأیید» می‌برد؛ ثبت نهایی
  (capture) تنها پس از verify سمت سرور درگاه انجام می‌شود:
    • Stars: رویداد successful_payment روی وب‌هوک امضاشده تلگرام +
      در حالت reconcile، تطبیق شفاف با getStarTransactions؛
    • Sandbox: امضای HMAC راز مشترک (گاوصندوق) + تأیید صریح سرور.
  یکتایی دفتر تراکنش (bot, kind, ref) دوباره‌ثبیت را در سطح DB ناممکن می‌کند.

نود pay.charge با انتظار ماندگار kind=payx؛ عملیات pay.refund (مالک).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time

from engine2.errors import EngineError, ErrCode
from engine2.events import EventPacket
from engine2.lang import to_num

from .registry import FieldSchema, ModuleDecl

__all__ = ["PaymentEngine", "payment_modules", "behavior_pay_charge",
           "feed_payx", "MAX_STARS"]

MAX_STARS = 10_000            # سقف هر فاکتور Stars (فاز ۲ §۸.۲)
ORDER_TTL_S = 24 * 3600


def _now() -> float:
    return time.time()


# ═══════════════════════ مدل وضعیت‌ها ═══════════════════════
# سفارش: draft → pending → paid → refunded | cancelled | failed
# پرداخت: created → pending → (verify) → captured | failed | cancelled
ORDER_STATES = ("draft", "pending", "paid", "refunded", "cancelled", "failed")
PAY_STATES = ("created", "pending", "captured", "failed", "cancelled")


class VerifyResult(dict):
    """نتیجه verify سمت سرور: ok/ref/amount/raw."""


# ═══════════════════════ موتور پرداخت ═══════════════════════
class PaymentEngine:
    def __init__(self, engine, vault=None):
        self.engine = engine
        self.store = engine.store
        self.vault = vault
        self._seq = 0

    # ── شناسه‌ها ───────────────────────────────────────────
    def _order_id(self) -> str:
        self._seq += 1
        return "po_" + f"{int(_now())}{self._seq:04d}" + secrets.token_hex(2)

    # ── سفارش ──────────────────────────────────────────────
    def create_order(self, bot, uid, chat, title, amount, currency="XTR",
                     payload="", meta=None) -> dict:
        amt = int(to_num(amount) or 0)
        if not (1 <= amt <= MAX_STARS):
            raise EngineError(ErrCode.E_OP_VALIDATION,
                              f"مبلغ باید ۱ تا {MAX_STARS} باشد "
                              f"(سقف Stars)")
        order_id = self._order_id()
        t = _now()
        self.store.conn.execute(
            "INSERT INTO pay_orders(order_id, bot, uid, chat, title, amount,"
            " currency, payload, status, meta, created, updated)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (order_id, bot, str(uid), str(chat), str(title)[:100], amt,
             currency, str(payload)[:200], "pending",
             json.dumps(meta or {}, ensure_ascii=False), t, t))
        return self.get_order(order_id)

    def get_order(self, order_id: str) -> dict | None:
        row = self.store.conn.execute(
            "SELECT * FROM pay_orders WHERE order_id=?",
            (order_id,)).fetchone()
        return self._order(row) if row else None

    @staticmethod
    def _order(row) -> dict:
        d = dict(row)
        try:
            d["meta"] = json.loads(d.get("meta") or "{}")
        except ValueError:
            d["meta"] = {}
        return d

    def orders_of(self, bot: str, uid: str) -> list[dict]:
        rows = self.store.conn.execute(
            "SELECT * FROM pay_orders WHERE bot=? AND uid=?"
            " ORDER BY created DESC LIMIT 50", (bot, str(uid))).fetchall()
        return [self._order(r) for r in rows]

    def _set_order(self, order_id: str, status: str, **fields) -> None:
        cols = {"status": status, "updated": _now(), **fields}
        keys = ", ".join(f"{k}=?" for k in cols)
        self.store.conn.execute(
            f"UPDATE pay_orders SET {keys} WHERE order_id=?",
            (*cols.values(), order_id))

    # ── پرداخت ─────────────────────────────────────────────
    def _new_payment(self, order: dict, gateway: str,
                     gateway_ref: str | None = None) -> dict:
        pay_id = "pp_" + secrets.token_hex(8)
        try:
            self.store.conn.execute(
                "INSERT INTO pay_payments(pay_id, order_id, bot, gateway,"
                " gateway_ref, status, amount, currency, created)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                (pay_id, order["order_id"], order["bot"], gateway,
                 gateway_ref, "pending", order["amount"],
                 order.get("currency") or "XTR", _now()))
        except Exception:                                  # noqa: BLE001
            # ارجاع تکراری درگاه → همان پرداخت قبلی
            row = self.store.conn.execute(
                "SELECT pay_id FROM pay_payments WHERE gateway=? AND"
                " gateway_ref=?", (gateway, gateway_ref)).fetchone()
            if row:
                return self.get_payment(row["pay_id"])
            raise
        return self.get_payment(pay_id)

    def get_payment(self, pay_id: str) -> dict | None:
        row = self.store.conn.execute(
            "SELECT * FROM pay_payments WHERE pay_id=?",
            (pay_id,)).fetchone()
        return dict(row) if row else None

    def payment_by_ref(self, gateway: str, ref: str) -> dict | None:
        row = self.store.conn.execute(
            "SELECT * FROM pay_payments WHERE gateway=? AND gateway_ref=?",
            (gateway, ref)).fetchone()
        return dict(row) if row else None

    # ── دفتر تراکنش (یکتایی سطح DB) ─────────────────────────
    def record_txn(self, bot, kind, ref, amount, order_id=None, pay_id=None,
                   currency="XTR", note="") -> bool:
        """ثبت فقط‌یک‌بار: نخستین True، تکراری False (بدون استثنا)."""
        try:
            self.store.conn.execute(
                "INSERT INTO pay_txns(bot, order_id, pay_id, kind, amount,"
                " currency, ref, note, ts) VALUES(?,?,?,?,?,?,?,?,?)",
                (bot, order_id, pay_id, kind, int(amount), currency,
                 str(ref), str(note)[:200], _now()))
            return True
        except Exception:                                  # noqa: BLE001
            return False

    def txns_of(self, bot: str, order_id: str | None = None) -> list[dict]:
        if order_id:
            rows = self.store.conn.execute(
                "SELECT * FROM pay_txns WHERE bot=? AND order_id=?"
                " ORDER BY ts", (bot, order_id)).fetchall()
        else:
            rows = self.store.conn.execute(
                "SELECT * FROM pay_txns WHERE bot=? ORDER BY ts DESC"
                " LIMIT 100", (bot,)).fetchall()
        return [dict(r) for r in rows]

    # ── ایجاد پرداخت روی درگاه ──────────────────────────────
    async def start_payment(self, run, order: dict, gateway: str) -> dict:
        """فاکتور/پیوند پرداخت بساز و پرداخت را pending کن."""
        if gateway == "stars":
            mid = await run.tg_call(lambda: run.transport.send_invoice(
                run.chat, order["title"], order["amount"],
                payload=order["order_id"]))
            pay = self._new_payment(order, "stars")
            return {"kind": "invoice", "msg_id": mid, "pay": pay}
        if gateway == "sandbox":
            ref = "sbx_" + secrets.token_hex(8)
            pay = self._new_payment(order, "sandbox", gateway_ref=ref)
            link = f"https://sandbox.pay.example/{ref}"
            await run.tg_call(lambda: run.transport.send_message(
                run.chat,
                f"🧾 برای پرداخت {order['amount']} {order.get('currency')}"
                f" «{order['title']}» به این نشانی برو:\n{link}\n"
                f"شناسه سفارش: {order['order_id']}"))
            return {"kind": "link", "url": link, "pay": pay}
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          f"درگاه ناشناخته: {gateway!r}")

    # ── تأیید سمت سرور ──────────────────────────────────────
    async def verify_stars(self, run, ev) -> VerifyResult:
        """successful_payment → تأیید. مسیر تأیید بسته به حالت درگاه:

        event     — رویداد از وب‌هوک امضاشده تلگرام (کانال احرازشده)؛
        reconcile — علاوه بر آن، تطبیق شفاف با getStarTransactions.
        """
        charge = str(ev.payload.get("charge") or "")
        amount = int(to_num(ev.payload.get("amount")) or 0)
        if not charge:
            return VerifyResult(ok=False, reason="بدون شناسه تراکنش")
        mode = "event"
        pay_settings = (run.doc.get("settings") or {}).get("payments")
        if isinstance(pay_settings, dict):
            mode = str(pay_settings.get("stars_verify", "event"))
        auth_ok = bool((ev.auth or {}).get("verified")) and \
            (ev.auth or {}).get("method") in ("secret", "internal")
        if not auth_ok:
            return VerifyResult(ok=False, reason="رویداد از کانال "
                                                 "احرازنشده آمده است")
        if mode == "reconcile":
            txns = await run.transport.get_star_transactions()
            hit = [t for t in (txns.get("transactions") or [])
                   if str(t.get("charge")) == charge
                   or str(t.get("id")) == charge]
            if not hit:
                return VerifyResult(ok=False,
                                    reason="تراکنش در getStarTransactions"
                                           " پیدا نشد (reconcile)")
        return VerifyResult(ok=True, ref=charge, amount=amount)

    def verify_sandbox(self, bot, payload: dict,
                       signature: str) -> VerifyResult:
        """درگاه آزمایشی: امضای HMAC راز مشترک = تأیید سمت سرور."""
        ref = str(payload.get("ref") or "")
        if not ref:
            return VerifyResult(ok=False, reason="بدون ارجاع")
        pay = self.payment_by_ref("sandbox", ref)
        if pay is None:
            return VerifyResult(ok=False, reason="پرداخت sandbox یافت نشد")
        secret = self._sandbox_secret(bot)
        mac = hmac.new(secret.encode(),
                       str(payload.get("order_id", "")).encode() +
                       ref.encode() +
                       str(payload.get("status", "")).encode(),
                       hashlib.sha256).hexdigest()
        if not hmac.compare_digest(mac, str(signature or "")):
            return VerifyResult(ok=False, reason="امضای درگاه نامعتبر است")
        return VerifyResult(ok=True, ref=ref, amount=pay["amount"],
                            pay_id=pay["pay_id"])

    def _sandbox_secret(self, bot: str) -> str:
        vid = f"paygate:{bot}:sandbox"
        try:
            return self.vault.get(vid)["secret"]
        except Exception:                                  # noqa: BLE001
            secret = secrets.token_hex(24)
            self.vault.put({"secret": secret},
                           label="درگاه آزمایشی " + bot,
                           connector="payment.sandbox", entry_id=vid)
            return secret

    # ── ثبت نهایی (capture) ─────────────────────────────────
    def capture(self, bot: str, pay: dict, ref: str,
                note: str = "") -> bool:
        """فقط پس از verify موفق؛ یکتایی تراکنش دوباره‌ثبیت را می‌بندد."""
        if not self.record_txn(bot, "capture", ref, pay["amount"],
                               order_id=pay["order_id"], pay_id=pay["pay_id"],
                               currency=pay.get("currency") or "XTR",
                               note=note):
            return False                       # تکراری — از قبل ثبت شده
        self.store.conn.execute(
            "UPDATE pay_payments SET status='captured', captured_at=?,"
            " gateway_ref=? WHERE pay_id=? AND status!='captured'",
            (_now(), ref, pay["pay_id"]))
        self._set_order(pay["order_id"], "paid")
        return True

    def cancel(self, order_id: str, reason: str = "لغو") -> dict:
        order = self.get_order(order_id)
        if not order:
            raise EngineError(ErrCode.E_NODE_NOT_FOUND,
                              f"سفارش {order_id!r} پیدا نشد")
        if order["status"] == "paid":
            raise EngineError(ErrCode.E_OP_VALIDATION,
                              "سفارش پرداخت‌شده قابل لغو نیست — بازگشت وجه")
        if order["status"] in ("cancelled", "refunded"):
            return order
        self.record_txn(order["bot"], "cancel", f"cancel:{order_id}",
                        order["amount"], order_id=order_id, note=reason)
        self._set_order(order_id, "cancelled")
        self.store.conn.execute(
            "UPDATE pay_payments SET status='cancelled' WHERE order_id=?"
            " AND status IN ('created','pending')", (order_id,))
        return self.get_order(order_id)

    async def refund(self, run, order_id: str) -> dict:
        """بازگشت وجه — فقط مالک؛ از طریق درگاه اصلی."""
        g = run.vars.getter()
        if not g("is_owner"):
            raise EngineError(ErrCode.E_ACCESS_DENIED,
                              "بازگشت وجه فقط برای مالک ربات مجاز است")
        order = self.get_order(order_id)
        if not order or order["status"] != "paid":
            raise EngineError(ErrCode.E_OP_VALIDATION,
                              f"سفارش {order_id!r} در وضعیت قابل بازگشت نیست")
        pay = self.store.conn.execute(
            "SELECT * FROM pay_payments WHERE order_id=? AND status='captured'"
            " ORDER BY captured_at DESC LIMIT 1", (order_id,)).fetchone()
        if pay is None:
            raise EngineError(ErrCode.E_OP_VALIDATION,
                              "پرداخت ثبت‌شده‌ای برای این سفارش نیست")
        if pay["gateway"] == "stars":
            await run.tg_call(lambda: run.transport.refund_star_payment(
                order["uid"], pay["gateway_ref"]))
        ok = self.record_txn(order["bot"], "refund",
                             f"refund:{pay['gateway_ref']}", order["amount"],
                             order_id=order_id, pay_id=pay["pay_id"])
        if not ok:
            raise EngineError(ErrCode.E_OP_VALIDATION,
                              "بازگشت وجه از قبل ثبت شده است (تکراری)")
        self._set_order(order_id, "refunded")
        self.store.conn.execute(
            "UPDATE pay_payments SET status='failed' WHERE pay_id=?",
            (pay["pay_id"],))
        return self.get_order(order_id)

    # ── اعلان نتیجه ─────────────────────────────────────────
    async def notify(self, run, order: dict, template: str = "") -> None:
        text = run.interp(template or (
            "✅ پرداخت {order.amount} {order.currency} برای «{order.title}» "
            "تأیید شد.\nشناسه سفارش: {order.order_id}"))
        get = {"order.amount": str(order["amount"]),
               "order.currency": order.get("currency") or "XTR",
               "order.title": order["title"],
               "order.order_id": order["order_id"]}
        for k, v in get.items():
            text = text.replace("{" + k + "}", v)
        await run.tg_call(lambda: run.transport.send_message(
            run.chat, text))
        url = (order.get("meta") or {}).get("merchant_notify")
        if url:
            try:                                            # best-effort
                await run.engine.m5.integ.request(run, {
                    "method": "post", "url": url, "body_kind": "json",
                    "body": json.dumps({"order": order["order_id"],
                                        "status": order["status"]},
                                       ensure_ascii=False)})
            except EngineError:
                run.log("warn", "اعلان بازرگان به نشانی ثبت‌شده نرسید")

    # ── رویدادهای درگاه آزمایشی ─────────────────────────────
    async def on_sandbox_callback(self, bot: str, chat: str, uid: str,
                                  payload: dict, signature: str) -> dict:
        """نقطه ورود سرور (route وب‌هوک درگاه):

        ۱) تأیید امضا — نامعتبر: هرگز capture نمی‌شود (قاعده محور فاز ۵)؛
        ۲) معتبر: رویداد مصنوعی به Run در انتظار payx همان چت داده می‌شود
           و همان‌جا verify نهایی + capture + اعلان + ادامه جریان انجام
           می‌شود — منطق capture فقط یک‌جا (feed_payx) است.
        """
        v = self.verify_sandbox(bot, payload, signature)
        if not v.get("ok"):
            return {"ok": False, "captured": False,
                    "reason": v.get("reason")}
        ev = EventPacket(
            type="sys.webhook", bot=bot, chat=str(chat), uid=str(uid),
            source="webhook",
            auth={"verified": True, "method": "secret"},
            payload={"payment": {**dict(payload),
                                 "signature": str(signature or "")}})
        res = await self._feed_waiting_run(bot, str(chat), ev)
        if res == "ignored":
            # اجرایی در انتظار نیست — تأیید و ثبت مستقل سرور
            pay = self.payment_by_ref("sandbox", v["ref"])
            if pay is not None:
                captured = self.capture(bot, pay, v["ref"],
                                        note="sandbox verify (no run)")
                return {"ok": True, "captured": captured}
            return {"ok": False, "captured": False,
                    "reason": "پرداخت ناشناخته"}
        return {"ok": True, "captured": res == "resumed",
                "fed": res}

    async def _feed_waiting_run(self, bot: str, chat: str, ev) -> str:
        """رویداد مصنوعی را به Run در انتظار payx همان چت برسان."""
        from engine2.nodes import feed_event
        row = self.store.active_run(bot, chat)
        if not row or row["status"] != "waiting":
            return "ignored"
        from engine2.runtime import Run
        run = Run.from_row(self.engine, row)
        if (run.wait or {}).get("kind") != "payx":
            return "ignored"
        return await feed_event(run, ev)


# ═══════════════════════ نود pay.charge ═══════════════════════
async def behavior_pay_charge(run, node: dict):
    """ساخت سفارش + شروع پرداخت روی درگاه + انتظار payx."""
    from engine2.runtime import now
    s = node.get("settings") or {}
    title = run.interp(str(s.get("title") or "")).strip()
    amount = to_num(run.interp(str(s.get("amount") or "")))
    if not title:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "عنوان پرداخت الزامی است", node=node.get("id"))
    if amount is None or not (1 <= amount <= MAX_STARS):
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          f"مبلغ باید ۱ تا {MAX_STARS} باشد",
                          node=node.get("id"))
    gateway = str(s.get("gateway") or "stars")
    if gateway not in ("stars", "sandbox"):
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          f"درگاه ناشناخته: {gateway!r}", node=node.get("id"))
    meta = {"merchant_notify": s.get("merchant_notify") or None,
            "notify_text": s.get("notify_text") or ""}
    pay_eng = run.engine.m5.pay
    order = pay_eng.create_order(run.bot, run.uid, run.chat, title,
                                 int(amount), "XTR",
                                 payload=str(s.get("payload") or ""),
                                 meta=meta)
    instr = await pay_eng.start_payment(run, order, gateway)
    if s.get("var"):
        run.vars.set_user(str(s["var"]), order["order_id"])
    run.log("op", f"سفارش {order['order_id']} ({amount} XTR) روی درگاه "
                  f"{gateway} ساخته شد")
    timeout_min = float(to_num(s.get("timeout_min")) or 60)
    run.park_wait({
        "kind": "payx", "node_id": node["id"], "capture": "callback",
        "order_id": order["order_id"], "pay_id": instr["pay"]["pay_id"],
        "gateway": gateway,
        "expires_at": now() + timeout_min * 60,
    }, "در انتظار نتیجه پرداخت…")


async def feed_payx(run, node, w, ev) -> str:
    """رویدادهای پرداخت به Run در انتظار payx."""
    from engine2.nodes import implicit_target
    pay_eng = run.engine.m5.pay
    order = pay_eng.get_order(w.get("order_id") or "")

    # ── پیش‌پرداخت: پاسخ زیر ۱۰ ثانیه + اعتبارسنجی مبلغ ──
    if ev.type == "tg.payment.pre":
        ok = True
        err = None
        if order is None or order["status"] != "pending":
            ok, err = False, "سفارش یافت نشد یا بسته شده است"
        elif int(to_num(ev.payload.get("amount")) or 0) != order["amount"]:
            ok, err = False, "مبلغ با سفارش نمی‌خواند"
        await run.transport.answer_pre_checkout(ev.payload.get("pre_id"),
                                                ok=ok, error=err)
        run.log("op", "پیش‌پرداخت " + ("تأیید" if ok else "رد") + " شد")
        run.save()
        return "waiting"

    # ── پرداخت موفق تلگرام: verify سمت سرور سپس capture ──
    if ev.type == "tg.payment.ok":
        v = await pay_eng.verify_stars(run, ev)
        if not v.get("ok"):
            run.log("error", f"تأیید سمت سرور ناموفق: {v.get('reason')} — "
                             f"پرداخت ثبت نشد")
            run.save()
            return "waiting"                     # هرگز بدون verify ثبت نمی‌شود
        ref = v["ref"]
        pay = pay_eng.payment_by_ref("stars", ref) or \
            pay_eng.get_payment(w.get("pay_id") or "")
        if pay is None:
            run.log("error", "پرداخت متناظر پیدا نشد")
            run.save()
            return "waiting"
        if not pay_eng.capture(run.bot, pay, ref, note="stars verified"):
            run.log("warn", "پرداخت تکراری رد شد (از قبل ثبت شده)")
            run.save()
            return "waiting"
        order = pay_eng.get_order(pay["order_id"])
        await pay_eng.notify(run, order,
                             (order.get("meta") or {}).get("notify_text"))
        tgt = implicit_target(node, "on_result")
        await run.resume(ev, tgt)
        return "resumed"

    # ── callback درگاه sandbox: امضا → verify → capture ──
    if ev.type == "sys.webhook":
        payload = dict(ev.payload or {})
        inner = payload.get("payment") or payload
        if not isinstance(inner, dict):
            return "ignored"
        v = pay_eng.verify_sandbox(run.bot, inner,
                                   str(inner.get("signature") or ""))
        if not v.get("ok"):
            run.log("error", f"callback درگاه رد شد: {v.get('reason')} — "
                             f"پرداخت ثبت نمی‌شود")
            run.save()
            return "waiting"                     # تأییدنشده → هرگز موفق نیست
        pay = pay_eng.payment_by_ref("sandbox", v["ref"])
        if pay is None:
            run.log("error", "پرداخت sandbox یافت نشد")
            run.save()
            return "waiting"
        if not pay_eng.capture(run.bot, pay, v["ref"], note="sandbox verify"):
            run.log("warn", "پرداخت تکراری رد شد (از قبل ثبت شده)")
            run.save()
            return "waiting"
        order = pay_eng.get_order(pay["order_id"])
        await pay_eng.notify(run, order,
                             (order.get("meta") or {}).get("notify_text"))
        tgt = implicit_target(node, "on_result")
        await run.resume(ev, tgt)
        return "resumed"

    return "ignored"


# ═══════════════════════ عملیات pay.refund ═══════════════════════
async def op_pay_refund(run, a: dict):
    pay_eng = run.engine.m5.pay
    order_id = run.interp(str(a.get("order_id") or "")).strip()
    if not order_id:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "شناسه سفارش برای بازگشت وجه الزامی است",
                          node=run.node)
    order = await pay_eng.refund(run, order_id)
    if a.get("var"):
        run.vars.set_user(str(a["var"]),
                          "1" if order["status"] == "refunded" else "0")
    run.log("op", f"بازگشت وجه سفارش {order_id} انجام شد")


def _v_pay(settings) -> list[str]:
    errs = []
    s = settings or {}
    if not str(s.get("title") or "").strip():
        errs.append("عنوان پرداخت الزامی است")
    amt = to_num(s.get("amount"))
    if amt is None or not (1 <= amt <= MAX_STARS):
        errs.append(f"مبلغ باید ۱ تا {MAX_STARS} باشد")
    if str(s.get("gateway") or "stars") not in ("stars", "sandbox"):
        errs.append("درگاه نامعتبر است (stars یا sandbox)")
    return errs


# ═══════════════════════ اظهارنامه‌ها ═══════════════════════
def payment_modules() -> list[ModuleDecl]:
    return [
        ModuleDecl(
            id="payment.stars", name="درگاه تلگرام Stars", kind="gateway",
            category="payment", version="1.0.0",
            description="پرداخت XTR تلگرام با پیش‌پرداخت الزامی، تأیید "
                        "سمت سرور (event/reconcile) و بازگشت وجه",
            input_schema=(
                FieldSchema("title", "عنوان فاکتور", "text", req=True),
                FieldSchema("amount", f"مبلغ (۱–{MAX_STARS} Stars)", "number",
                            req=True, min=1, max=MAX_STARS),
                FieldSchema("payload", "بار سفارش (اختیاری)", "text"),
            ),
            output_schema=(FieldSchema("charge", "شناسه تراکنش تلگرام"),
                           FieldSchema("order_id", "شناسه سفارش"),),
            permissions=("payments",),
            dependencies=("connector:telegram.api",),
            compatibility="2.0.0",
            validator=_v_pass_fn, executor=_gateway_noop,
            acceptance_tests=("accept:gateway.stars",),
            limits=(f"سقف هر فاکتور {MAX_STARS} ستاره",
                    "پاسخ پیش‌پرداخت زیر ۱۰ ثانیه الزامی است",
                    "idempotency سخت روی شناسه charge"),
            access={"role": "user", "bot_rights": "—"},
            engine_key="payment.stars",
        ),
        ModuleDecl(
            id="payment.sandbox", name="درگاه آزمایشی", kind="gateway",
            category="payment", version="1.0.0",
            description="درگاه محلی برای تست/توسعه — callback با امضای "
                        "HMAC راز مشترک؛ بدون تأیید سرور، پرداخت ثبت نمی‌شود",
            input_schema=(
                FieldSchema("title", "عنوان", "text", req=True),
                FieldSchema("amount", "مبلغ", "number", req=True, min=1),
            ),
            output_schema=(FieldSchema("order_id", "شناسه سفارش"),),
            permissions=("payments",),
            dependencies=("connector:webhook.in",),
            compatibility="2.0.0",
            validator=_v_pass_fn, executor=_gateway_noop,
            acceptance_tests=("accept:gateway.sandbox",),
            limits=("فقط برای محیط تست/توسعه", "امضای نامعتبر = رد کامل"),
            access={"role": "user", "bot_rights": "—"},
            engine_key="payment.sandbox",
        ),
        ModuleDecl(
            id="pay.charge", name="دریافت پرداخت", kind="node",
            category="payment", version="1.0.0",
            description="ایجاد سفارش و پرداخت روی درگاه (Stars یا آزمایشی)، "
                        "انتظار تا تأیید سمت سرور و ادامه جریان پس از پرداخت",
            input_schema=(
                FieldSchema("title", "عنوان", "text", req=True),
                FieldSchema("amount", f"مبلغ (۱–{MAX_STARS})", "number",
                            req=True, min=1, max=MAX_STARS),
                FieldSchema("gateway", "درگاه", "select",
                            options=("stars", "sandbox"), default="stars"),
                FieldSchema("payload", "بار سفارش", "text"),
                FieldSchema("var", "متغیر شناسه سفارش", "var"),
                FieldSchema("timeout_min", "انقضا (دقیقه)", "number",
                            default=60),
                FieldSchema("notify_text", "متن اعلان نتیجه", "text"),
                FieldSchema("merchant_notify", "اعلان بازرگان (URL)", "url"),
            ),
            output_schema=(FieldSchema("{var}", "شناسه سفارش"),
                           FieldSchema("run.last_msg_id", "پیام فاکتور")),
            permissions=("payments",),
            dependencies=("gateway:payment.stars", "module:data_engine"),
            compatibility="2.0.0",
            validator=_v_pay, executor=behavior_pay_charge,
            acceptance_tests=("accept:pay.charge",),
            limits=("سقف ۱۰٬۰۰۰ ستاره در هر فاکتور",
                    "هیچ پرداختی بدون تأیید سمت سرور ثبت نمی‌شود"),
            access={"role": "user", "bot_rights": "—"},
            engine_key="pay.charge", idem_class="keyed",
        ),
        ModuleDecl(
            id="pay.refund", name="بازگشت وجه", kind="op",
            category="payment", version="1.0.0",
            description="بازگشت وجه سفارش پرداخت‌شده — فقط مالک",
            input_schema=(
                FieldSchema("order_id", "شناسه سفارش", "text", req=True),
                FieldSchema("var", "متغیر نتیجه", "var"),
            ),
            output_schema=(FieldSchema("{var}", "۱ اگر بازگشت انجام شد"),),
            permissions=("payments",),
            dependencies=("gateway:payment.stars",),
            compatibility="2.0.0",
            validator=_order_req, executor=op_pay_refund,
            acceptance_tests=("accept:pay.refund",),
            limits=("تکرار بازگشت وجه در سطح دفتر تراکنش بسته است"),
            access={"role": "owner",
                    "bot_rights": "بازگشت Stars از طریق Bot API"},
            engine_key="pay.refund", idem_class="keyed",
        ),
    ]


def _v_pass_fn(_settings):
    return []


def _order_req(settings) -> list[str]:
    return [] if str((settings or {}).get("order_id") or "").strip() else \
        ["شناسه سفارش الزامی است"]


async def _gateway_noop(_run, _a):
    """درگاه‌ها از مسیر نود pay.charge اجرا می‌شوند؛ executor نشانگر است."""
    return None
