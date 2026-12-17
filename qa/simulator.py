# -*- coding: utf-8 -*-
"""qa/simulator.py — شبیه‌ساز ورودی‌های واقعی (فاز ۶، بخش ۱)

محیط آزمایش بدون ربات واقعی که هر نوع ورودی را می‌سازد و به
«موتور واقعی» تزریق می‌کند:

  پیام کاربر · دستور · /start · کلیک دکمه (callback) · رسانه ·
  اطلاعات کاربر (پروفایل هر رویداد) · پاسخ فرم (پیام/دکمه) ·
  نتیجه API (سرور محلی qa/httpstub یا وب‌هوک امضاشده) ·
  وضعیت پرداخت آزمایشی (Stars و درگاه sandbox)

قاعده محور: شبیه‌ساز موتور اجرای جداگانه ندارد — فقط EventPacket
می‌سازد و engine.dispatch (همان مسیر وب‌هوک تولید) را صدا می‌زند؛
اعتبارسنجی، حذف تکراری، صف چت و بودجه‌ها عیناً فعال‌اند.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from contextlib import contextmanager

from engine2.events import EventPacket

__all__ = ["Simulator"]

_UPD = [900_000]


def _upd() -> int:
    """update_id یکتا — حذف تکراری رویداد واقعاً آزمون می‌شود."""
    _UPD[0] += 1
    return _UPD[0]


class Simulator:
    """سازنده ورودی روی موتور واقعی — بدون هیچ منطق اجرای موازی."""

    def __init__(self, engine, bot: str, *, chat: int | str = 101,
                 uid: int | str = 11, first_name: str = "آزاده",
                 username: str = "azadeh", chat_type: str = "private",
                 language: str = "fa"):
        self.engine = engine
        self.bot = str(bot)
        self.chat = str(chat)
        self.uid = str(uid)
        self.first_name = first_name
        self.username = username
        self.chat_type = chat_type
        self.language = language
        self.results: list = []          # پاسخ dispatch ها به ترتیب

    # ═══════════════ تغییر زمینه کاربر ═══════════════
    @contextmanager
    def as_user(self, uid=None, *, chat=None, first_name=None,
                username=None, chat_type=None):
        """ورود به نقش کاربر دیگر — «اطلاعات کاربر» شبیه‌سازی واقعی."""
        old = (self.chat, self.uid, self.first_name, self.username,
               self.chat_type)
        try:
            if uid is not None:
                self.uid = str(uid)
            if chat is not None:
                self.chat = str(chat)
            if first_name is not None:
                self.first_name = first_name
            if username is not None:
                self.username = username
            if chat_type is not None:
                self.chat_type = chat_type
            yield self
        finally:
            (self.chat, self.uid, self.first_name, self.username,
             self.chat_type) = old

    # ═══════════════ سازنده پاکت ═══════════════
    def _user(self) -> dict:
        return {"id": int(self.uid) if str(self.uid).isdigit() else self.uid,
                "first_name": self.first_name, "username": self.username,
                "language_code": self.language}

    def _packet(self, type_: str, payload: dict, *, source: str = "tg",
                chat_type: str | None = None, auth: dict | None = None,
                update_id: int | None = None) -> EventPacket:
        return EventPacket(
            type=type_, bot=self.bot, chat=self.chat, uid=self.uid,
            chat_type=chat_type or self.chat_type, user=self._user(),
            payload=payload, source=source, update_id=update_id or _upd(),
            auth=auth or {"verified": True, "method": "secret"})

    async def _dispatch(self, ev: EventPacket):
        res = await self.engine.dispatch(ev)
        self.results.append(res)
        return res

    # ═══════════════ ورودی‌های متنی ═══════════════
    async def start(self, param: str = ""):
        """دستور /start (با پارامتر لینک دعوت)."""
        text = "/start" + (f" {param}" if param else "")
        return await self._dispatch(self._packet("tg.start", {
            "text": text, "param": param, "message_id": 5}))

    async def command(self, cmd: str, param: str = ""):
        """دستور سفارشی — «/ban 5» → command=ban, param=«5»."""
        text = f"/{cmd}" + (f" {param}" if param else "")
        return await self._dispatch(self._packet("tg.command", {
            "text": text, "command": cmd.lstrip("/"), "param": param,
            "message_id": 5}))

    async def message(self, text: str):
        """پیام متنی کاربر — پاسخ فرم هم از همین مسیر وارد می‌شود."""
        return await self._dispatch(self._packet("tg.message.text", {
            "text": text, "message_id": 5}))

    async def media(self, kind: str = "photo", file_id: str = "file_1",
                    caption: str = "", file_name: str | None = None):
        """پیام رسانه‌ای (عکس/سند) — برای فیلدهای عکس/فایل فرم."""
        return await self._dispatch(self._packet("tg.message.media", {
            "kind": kind, "text": caption, "file_id": file_id,
            "file_name": file_name, "file_size": 1024, "message_id": 5}))

    async def callback(self, data: str, cb_id: str = "cb_q1"):
        """کلیک دکمه درخط — مسیر سریع callback موتور."""
        return await self._dispatch(self._packet("tg.callback", {
            "data": data, "message_id": 5, "cb_id": cb_id}))

    # ═══════════════ رویدادهای خام تلگرام ═══════════════
    async def update(self, update: dict):
        """آپدیت خام تلگرام — از همان نرمال‌ساز from_telegram عبور می‌کند."""
        self.results.append(None)
        self.results[-1] = await self.engine.dispatch(update, bot=self.bot)
        return self.results[-1]

    async def join_request(self, chat: int | str, uid: int | str,
                           first_name: str = "کاربر تازه"):
        """درخواست عضویت گروه — رویداد واقعی chat_join_request."""
        return await self.update({
            "update_id": _upd(),
            "chat_join_request": {
                "chat": {"id": chat, "type": "supergroup",
                         "title": "گروه آزمون"},
                "from": {"id": uid, "first_name": first_name,
                         "username": f"u{uid}", "language_code": "fa"}}})

    async def member_update(self, chat: int | str, uid: int | str,
                            status: str, *, actor: int | str = 1):
        """تغییر وضعیت عضو (chat_member) — ورود/خروج/ارتقا."""
        return await self.update({
            "update_id": _upd(),
            "chat_member": {
                "chat": {"id": chat, "type": "supergroup"},
                "from": {"id": actor, "first_name": "ادمین"},
                "new_chat_member": {"user": {"id": uid}, "status": status},
                "old_chat_member": {"user": {"id": uid}, "status": "left"}}})

    # ═══════════════ نتیجه API / وب‌هوک ═══════════════
    async def webhook(self, payload: dict, *, valid: bool = True):
        """وب‌هوک امضاشده (sys.webhook) — امضا با راز همان ربات."""
        integ = getattr(self.engine, "m5", None)
        integ = integ.integ if integ is not None else None
        body = json.dumps(payload, ensure_ascii=False)
        sig = ""
        if integ is not None:
            secret = integ.webhook_secret(self.bot)
            sig = hmac.new(secret.encode(), body.encode(),
                           hashlib.sha256).hexdigest()
        if not valid:
            sig = "deadbeef" + sig[8:]
        ev = self._packet("sys.webhook", {**payload, "signature": sig},
                          source="webhook",
                          auth={"verified": valid,
                                "method": "secret" if valid else "forged"})
        ev.dedupe_key = ""            # وب‌هوک: کلید محتوایی پایدار
        return await self._dispatch(ev)

    # ═══════════════ وضعیت پرداخت آزمایشی ═══════════════
    async def payment_pre(self, pre_id: str, amount: int,
                          currency: str = "XTR", payload: str = ""):
        """پیش‌پرداخت Stars — پاسخ زیر ۱۰ ثانیه توسط موتور داده می‌شود."""
        return await self._dispatch(self._packet("tg.payment.pre", {
            "pre_id": pre_id, "currency": currency, "amount": amount,
            "payload": payload}))

    async def payment_ok(self, charge: str, amount: int,
                         currency: str = "XTR", payload: str = "",
                         *, verified: bool = True):
        """پرداخت موفق تلگرام — verify سمت سرور در موتور انجام می‌شود."""
        return await self._dispatch(self._packet(
            "tg.payment.ok", {
                "charge": charge, "charge_prov": charge, "amount": amount,
                "currency": currency, "invoice_payload": payload},
            auth={"verified": verified,
                  "method": "secret" if verified else "forged"}))

    def sandbox_pending(self) -> list[dict]:
        """پرداخت‌های sandbox در انتظار — برای ساختن callback درگاه."""
        conn = self.engine.store.conn
        rows = conn.execute(
            "SELECT * FROM pay_payments WHERE gateway='sandbox' AND "
            "status='pending' ORDER BY created").fetchall()
        return [dict(r) for r in rows]

    async def sandbox_callback(self, order_id: str, ref: str,
                               status: str = "paid",
                               *, valid_signature: bool = True):
        """callback درگاه آزمایشی — امضای درست/غلط؛ تأیید سمت سرور در
        PaymentEngine انجام می‌شود، نه اینجا."""
        m5 = self.engine.m5
        secret = m5.pay._sandbox_secret(self.bot)
        msg = f"{order_id}{ref}{status}".encode()
        sig = hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()
        if not valid_signature:
            sig = "bad0" + sig[4:]
        return await m5.pay.on_sandbox_callback(
            self.bot, self.chat, self.uid,
            {"order_id": order_id, "ref": ref, "status": status}, sig)

    # ═══════════════ ابزار مشاهده خروجی ═══════════════
    @property
    def transport(self):
        """ترابور آزمایشی — همه فراخوانی‌های Bot API ثبت شده‌اند."""
        return self.engine.transport

    def texts(self, chat: str | None = None) -> list[str]:
        return self.transport.texts(chat)

    def has_text(self, fragment: str, chat: str | None = None) -> bool:
        return any(fragment in t for t in self.texts(chat))

    def last_text(self) -> str:
        return self.transport.texts()[-1] if self.transport.texts() else ""

    def calls_of(self, method: str) -> list[dict]:
        tr = self.transport
        return ([c for c in tr.calls if c.get("method") == method]
                if hasattr(tr, "calls") else [])

    def runs(self, chat: str | None = None) -> list[dict]:
        return self.engine.runs_of(self.bot, chat)

    def run_of(self, res) -> dict | None:
        return self.engine.store.get_run(res.run_id) if res and res.run_id \
            else None
