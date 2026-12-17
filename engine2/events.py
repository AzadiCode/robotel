# -*- coding: utf-8 -*-
"""engine2/events.py — پاکت رویداد، کاتالوگ و نرمال‌ساز تلگرام

قرارداد ۶.۱: پاکت دادهٔ یگانه ورودی به همه موتورهاست — منطق کسب‌وکار
هرگز آپدیت خام تلگرام را نمی‌بیند. نرمال‌ساز، هر نوع آپدیت را به پاکت
تبدیل می‌کند؛ توزیع‌کننده فقط با پاکت کار می‌کند.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

# کاتالوگ رویدادها (جدول ۱۴)
EVENT_TYPES = frozenset({
    "tg.start",            # دستور /start با پارامتر لینک
    "tg.command",          # دستور سفارشی ثبت‌شده
    "tg.message.text",     # پیام متنی خصوصی/گروه
    "tg.message.media",    # پیام رسانه‌ای
    "tg.callback",         # کلیک دکمه درخط — مسیر سریع به پورت نود
    "tg.member_join",      # عضویت عضو جدید / درخواست عضویت
    "tg.member_left",      # خروج عضو
    "tg.member_status",    # تغییر وضعیت عضو
    "tg.reaction",         # واکنش ایموجی روی پیام
    "tg.inline_query",     # جستجوی درخط
    "tg.channel_post",     # نوشته کانال
    "tg.payment.pre",      # پیش‌پرداخت Stars (پاسخ زیر ۱۰ ثانیه)
    "tg.payment.ok",       # پرداخت موفق
    "sys.schedule",        # رویداد زمان‌بند (یادآور و کارهای تأخیری)
    "sys.webhook",         # رویداد وب‌هوک بیرونی با کلید امضاشده
    "sys.error",           # خطای مدیریت‌نشده Run — فقط مشاهده‌پذیری
    "sys.timeout",         # انقضای انتظار (داخلی — از توزیع‌کننده عبور نمی‌کند)
})

SOURCES = ("tg", "app", "webhook", "schedule", "internal")

CHAT_SCOPES = {"private": "private", "group": "group", "supergroup": "group",
               "channel": "channel"}

# رویدادهایی که پیام کاربر را «نشان» انتظار فرم/پرسش می‌کنند
TEXT_EVENTS = ("tg.message.text", "tg.message.media", "tg.start", "tg.command")


@dataclass
class EventPacket:
    """پاکت رویداد (۶.۱) — شکل واحد ورودی همه موتورها."""
    type: str
    bot: str
    chat: str = ""
    chat_type: str = "private"          # private|group|channel
    uid: str = ""
    user: dict = field(default_factory=dict)
    payload: dict = field(default_factory=dict)
    source: str = "tg"
    update_id: int | None = None
    auth: dict = field(default_factory=lambda: {"verified": True, "method": "internal"})
    ts: float = field(default_factory=time.time)
    id: str = ""
    dedupe_key: str = ""

    def __post_init__(self):
        if not self.id:
            self.id = f"evt_{_stable_id(self.type, self.bot, self.chat, self.uid, self.update_id, self.ts)[:12]}"
        self.uid = str(self.uid)
        self.chat = str(self.chat)
        if not self.dedupe_key:
            # تلگرام: update_id معتبر است؛ در غیر این صورت محتوای پاکت
            # (پایدار بین فرایندها — hashlib نه hash پاشور)
            self.dedupe_key = (f"u:{self.update_id}" if self.update_id
                               else "c:" + _stable_id(
                                   self.type, self.bot, self.chat,
                                   self.uid, _canon(self.payload)))

    # ── اعتبارسنجی داده ورودی (فاز ۴ بخش ۱) ────────────────
    def validate(self) -> list[str]:
        errs = []
        if self.type not in EVENT_TYPES:
            errs.append(f"نوع رویداد ناشناخته: {self.type}")
        if not self.bot:
            errs.append("شناسه ربات الزامی است")
        if self.source not in SOURCES:
            errs.append(f"منبع نامعتبر: {self.source}")
        if self.type.startswith("tg.") and self.type != "tg.inline_query":
            if not self.chat:
                errs.append("شناسه چت الزامی است")
            if not self.uid:
                errs.append("شناسه کاربر الزامی است")
        if self.type == "tg.command" and not self.payload.get("command"):
            errs.append("رویداد دستور بدون نام دستور است")
        if self.type == "tg.callback" and not self.payload.get("data"):
            errs.append("رویداد callback بدون داده است")
        if self.type == "tg.payment.pre" and not self.payload.get("pre_id"):
            errs.append("پیش‌پرداخت بدون شناسه است")
        if self.type == "tg.payment.ok" and not self.payload.get("charge"):
            errs.append("پرداخت موفق بدون شناسه تراکنش است")
        return errs

    def scope(self) -> str:
        return CHAT_SCOPES.get(self.chat_type, "private")

    def text(self) -> str:
        return str(self.payload.get("text") or "")

    def snapshot(self) -> dict:
        """تصویر امن رویداد برای سند Run (بدون داده حجیم)."""
        return {"type": self.type, "chat": self.chat, "uid": self.uid,
                "user": dict(self.user), "payload": _clip(self.payload),
                "update_id": self.update_id, "ts": self.ts}


def _stable_id(*parts) -> str:
    import hashlib
    return hashlib.md5("|".join(str(p) for p in parts).encode(
        "utf-8", "replace")).hexdigest()


def _canon(obj) -> str:
    import json
    try:
        return json.dumps(obj, sort_keys=True, ensure_ascii=False)[:120]
    except (TypeError, ValueError):
        return str(obj)[:120]


def _clip(obj, depth=0):
    if depth > 3:
        return "…"
    if isinstance(obj, dict):
        return {k: _clip(v, depth + 1) for k, v in list(obj.items())[:20]}
    if isinstance(obj, (list, tuple)):
        return [_clip(v, depth + 1) for v in obj[:20]]
    if isinstance(obj, str) and len(obj) > 200:
        return obj[:200] + "…"
    return obj


# ═══════════════ نرمال‌ساز تلگرام ═══════════════
def from_telegram(bot: str, update: dict, verified: bool = True) -> EventPacket:
    """آپدیت خام تلگرام → پاکت رویداد (جدول ۱۴)."""
    upd_id = update.get("update_id")
    msg = (update.get("message") or update.get("edited_message") or
           update.get("channel_post") or {})
    cb = update.get("callback_query") or {}

    if update.get("channel_post") is not None:
        msg = update["channel_post"]
        chat = msg.get("chat") or {}
        return EventPacket(
            type="tg.channel_post", bot=bot, chat=str(chat.get("id", "")),
            chat_type=chat.get("type", "channel"),
            uid=str((msg.get("from") or {}).get("id", "")),
            user=dict(msg.get("from") or {}),
            payload={"text": msg.get("text") or "", "message_id": msg.get("message_id")},
            update_id=upd_id, auth={"verified": verified, "method": "secret"})

    if cb:
        m = cb.get("message") or {}
        chat = m.get("chat") or {}
        return EventPacket(
            type="tg.callback", bot=bot, chat=str(chat.get("id", "")),
            chat_type=chat.get("type", "private"), uid=str((cb.get("from") or {}).get("id", "")),
            user=dict(cb.get("from") or {}),
            payload={"data": cb.get("data") or "", "message_id": m.get("message_id"),
                     "cb_id": cb.get("id")},
            update_id=upd_id, auth={"verified": verified, "method": "secret"})

    if update.get("inline_query"):
        iq = update["inline_query"]
        return EventPacket(
            type="tg.inline_query", bot=bot, chat="", uid=str(iq.get("from", {}).get("id", "")),
            user=dict(iq.get("from") or {}), payload={"query": iq.get("query") or ""},
            update_id=upd_id, auth={"verified": verified, "method": "secret"})

    if update.get("message_reaction"):
        rr = update["message_reaction"]
        chat = rr.get("chat") or {}
        return EventPacket(
            type="tg.reaction", bot=bot, chat=str(chat.get("id", "")),
            chat_type=chat.get("type", "group"), uid=str((rr.get("user") or {}).get("id", "")),
            user=dict(rr.get("user") or {}),
            payload={"emoji": ((rr.get("new_reaction") or [{}])[0] or {}).get("emoji", ""),
                     "message_id": rr.get("message_id")},
            update_id=upd_id, auth={"verified": verified, "method": "secret"})

    jr = update.get("chat_join_request")
    if jr:
        # درخواست عضویت (فاز ۵ — ماژول Join Request): همان رویداد عضویت با
        # وضعیت join_request؛ تأیید/رد از طریق approveChatJoinRequest
        chat = jr.get("chat") or {}
        u = jr.get("from") or {}
        return EventPacket(
            type="tg.member_join", bot=bot, chat=str(chat.get("id", "")),
            chat_type=chat.get("type", "group"), uid=str(u.get("id", "")),
            user=dict(u),
            payload={"status": "join_request", "target": u.get("id"),
                     "text": ""},
            update_id=upd_id, auth={"verified": verified, "method": "secret"})

    cm = update.get("chat_member") or update.get("my_chat_member") or {}
    if cm:
        st = ((cm.get("new_chat_member") or {}).get("status") or "")
        typ = ("tg.member_left" if st == "left" or st == "kicked"
               else "tg.member_join" if st in ("member", "restricted", "administrator")
               else "tg.member_status")
        chat = cm.get("chat") or {}
        return EventPacket(
            type=typ, bot=bot, chat=str(chat.get("id", "")),
            chat_type=chat.get("type", "group"),
            uid=str((cm.get("from") or {}).get("id", "")),
            user=dict(cm.get("from") or {}),
            payload={"status": st, "target": (cm.get("new_chat_member") or {}).get("user", {}).get("id")},
            update_id=upd_id, auth={"verified": verified, "method": "secret"})

    if update.get("pre_checkout_query"):
        pq = update["pre_checkout_query"]
        return EventPacket(
            type="tg.payment.pre", bot=bot,
            chat=str(((pq.get("from") or {}).get("id") or "")),
            uid=str((pq.get("from") or {}).get("id", "")),
            user=dict(pq.get("from") or {}),
            payload={"pre_id": pq.get("id"), "currency": pq.get("currency"),
                     "amount": pq.get("total_amount"),
                     "payload": pq.get("invoice_payload")},
            update_id=upd_id, auth={"verified": verified, "method": "secret"})

    if update.get("successful_payment"):
        sp = update["successful_payment"]
        chat = msg.get("chat") or {}
        return EventPacket(
            type="tg.payment.ok", bot=bot, chat=str(chat.get("id", "")),
            chat_type=chat.get("type", "private"), uid=str((msg.get("from") or {}).get("id", "")),
            user=dict(msg.get("from") or {}),
            payload={"charge": sp.get("telegram_payment_charge_id"),
                     "charge_prov": sp.get("provider_payment_charge_id"),
                     "amount": sp.get("total_amount"),
                     "currency": sp.get("currency"),
                     "invoice_payload": sp.get("invoice_payload")},
            update_id=upd_id, auth={"verified": verified, "method": "secret"})

    # ── پیام معمولی (متنی/رسانه‌ای/دستور) ──────────────────
    if msg:
        chat = msg.get("chat") or {}
        frm = msg.get("from") or {}
        text = msg.get("text") or msg.get("caption") or ""
        base = dict(bot=bot, chat=str(chat.get("id", "")),
                    chat_type=chat.get("type", "private"),
                    uid=str(frm.get("id", "")), user=dict(frm),
                    update_id=upd_id,
                    auth={"verified": verified, "method": "secret"})
        if text.startswith("/start"):
            return EventPacket(type="tg.start", payload={
                "text": text, "param": text[6:].strip(),
                "message_id": msg.get("message_id")}, **base)
        if text.startswith("/"):
            parts = text[1:].split("@", 1)[0].split(None, 1)
            return EventPacket(type="tg.command", payload={
                "text": text, "command": parts[0] if parts else "",
                "param": parts[1] if len(parts) > 1 else "",
                "message_id": msg.get("message_id")}, **base)
        media_kinds = ("photo", "video", "document", "voice", "audio",
                       "sticker", "dice", "location", "contact", "video_note")
        if any(k in msg for k in media_kinds):
            kind = next(k for k in media_kinds if k in msg)
            media_obj = msg.get(kind) or {}
            if isinstance(media_obj, list):          # photo: فهرست سایزها → بزرگ‌ترین
                media_obj = media_obj[-1] if media_obj else {}
            return EventPacket(type="tg.message.media", payload={
                "kind": kind, "text": text,
                "file_id": media_obj.get("file_id"),      # فاز ۵: ارسال مجدد/فرم
                "file_name": media_obj.get("file_name"),
                "file_size": media_obj.get("file_size"),
                "message_id": msg.get("message_id")}, **base)
        return EventPacket(type="tg.message.text", payload={
            "text": text, "message_id": msg.get("message_id")}, **base)

    return EventPacket(type="sys.error", bot=bot, source="internal",
                       payload={"msg": "آپدیت ناشناخته", "raw_keys":
                                sorted(update.keys())[:10]},
                       update_id=upd_id, auth={"verified": False, "method": "internal"})
