# -*- coding: utf-8 -*-
"""azadi/telegram.py — ② ماژول‌های پایه تلگرام (فاز ۵، بخش ۲)

۱۸ قابلیت بر اساس API واقعی Bot API؛ هر قابلیت یک اظهارنامه کامل
MC-1 (۱۴ عنصر) دارد که «محدودیت‌های Telegram Bot API» (limits) و
«سطح دسترسی لازم» (access: نقش فراخوان + حقوق لازم ربات در چت) را
صریح اعلام می‌کند و در بوت‌چک/کاتالوگ دیده می‌شود.

دو ترابور:
  • TelegramTransport — واقعی: زیرکلاس HttpTelegramTransport با همه
    متدهای Bot API (پارامترها عین مستندات تلگرام)؛
  • FakeTelegramTransport — آزمایشی: همه فراخوانی‌ها ثبت می‌شوند و
    رفتار (عضویت‌ها، ادمین‌ها، تراکنش‌ها) قابل برنامه‌ریزی است.

نقش فراخوان از توکارهای موتور می‌آید: is_owner/is_admin (scopes.py).
"""
from __future__ import annotations

import re

from engine2.errors import EngineError, ErrCode
from engine2.lang import fa_digits, norm_fa, to_num
from engine2.transport import FakeTransport, HttpTelegramTransport

__all__ = ["TelegramTransport", "FakeTelegramTransport", "TG_MODULES",
           "build_modules"]


# ═══════════════════════════════════════════════════════════════
# ترابور کامل — واقعی
# ═══════════════════════════════════════════════════════════════
class TelegramTransport(HttpTelegramTransport):
    """همه متدهای لازم ماژول‌های فاز ۵ — پارامترها مطابق Bot API."""

    # ── پیام‌ها ─────────────────────────────────────────────
    async def send_photo(self, chat, photo, caption="", buttons=None,
                         silent=False) -> int:
        p = {"chat_id": chat, "photo": photo}
        if caption:
            p["caption"] = caption[:1024]
        if silent:
            p["disable_notification"] = True
        if buttons:
            p["reply_markup"] = {"inline_keyboard": self.kb(buttons)}
        r = await self._call("sendPhoto", **p)
        return int(((r.get("result") or {}).get("message_id") or 0))

    async def send_document(self, chat, document, caption="",
                            filename=None) -> int:
        p = {"chat_id": chat, "document": document}
        if caption:
            p["caption"] = caption[:1024]
        if filename:
            p["visible_filename"] = str(filename)[:64]
        r = await self._call("sendDocument", **p)
        return int(((r.get("result") or {}).get("message_id") or 0))

    async def send_media_group(self, chat, items) -> int:
        """items: ۲ تا ۱۰ نشانی/فایل‌آی‌دی عکس — محدودیت خود تلگرام."""
        media = [{"type": "photo", "media": m} for m in items]
        r = await self._call("sendMediaGroup", chat_id=chat, media=media)
        return int((((r.get("result") or [{}])[0]) or {}).get("message_id")
                   or 0)

    async def send_reply_keyboard(self, chat, text, keys, resize=True,
                                  one_time=False, selective=False) -> int:
        rows = [[{"text": k} for k in row] for row in keys]
        p = {"chat_id": chat, "text": text[:4096],
             "reply_markup": {"keyboard": rows, "resize_keyboard": resize,
                              "one_time_keyboard": one_time,
                              "selective": selective}}
        r = await self._call("sendMessage", **p)
        return int(((r.get("result") or {}).get("message_id") or 0))

    async def send_inline_keyboard(self, chat, text, buttons) -> int:
        p = {"chat_id": chat, "text": text[:4096],
             "reply_markup": {"inline_keyboard": self.kb(buttons)}}
        r = await self._call("sendMessage", **p)
        return int(((r.get("result") or {}).get("message_id") or 0))

    async def forward_message(self, from_chat, to_chat, message_id) -> int:
        r = await self._call("forwardMessage", chat_id=to_chat,
                             from_chat_id=from_chat, message_id=message_id)
        return int(((r.get("result") or {}).get("message_id") or 0))

    # ── اطلاعات ─────────────────────────────────────────────
    async def get_chat(self, chat_id) -> dict:
        r = await self._call("getChat", chat_id=chat_id)
        return dict(r.get("result") or {})

    async def get_chat_member_count(self, chat) -> int:
        r = await self._call("getChatMemberCount", chat_id=chat)
        return int(r.get("result") or 0)

    async def get_chat_member(self, chat, uid) -> dict:
        r = await self._call("getChatMember", chat_id=chat, user_id=uid)
        return dict(r.get("result") or {})

    # ── گروه/ادمین ──────────────────────────────────────────
    async def pin_chat_message(self, chat, msg_id, silent=False,
                               unpin=False) -> bool:
        if unpin:
            r = await self._call("unpinChatMessage", chat_id=chat,
                                 message_id=msg_id)
        else:
            p = {"chat_id": chat, "message_id": msg_id}
            if silent:
                p["disable_notification"] = True
            r = await self._call("pinChatMessage", **p)
        return bool(r.get("ok"))

    async def ban_chat_member(self, chat, uid, until_date=0,
                              revoke_messages=False) -> bool:
        p = {"chat_id": chat, "user_id": uid,
             "revoke_messages": bool(revoke_messages)}
        if until_date:
            p["until_date"] = int(until_date)
        return bool((await self._call("banChatMember", **p)).get("ok"))

    async def unban_chat_member(self, chat, uid,
                                only_if_banned=True) -> bool:
        return bool((await self._call(
            "unbanChatMember", chat_id=chat, user_id=uid,
            only_if_banned=bool(only_if_banned))).get("ok"))

    async def restrict_chat_member(self, chat, uid, permissions,
                                   until_date=0) -> bool:
        p = {"chat_id": chat, "user_id": uid,
             "permissions": permissions}
        if until_date:
            p["until_date"] = int(until_date)
        return bool((await self._call("restrictChatMember", **p)).get("ok"))

    async def promote_chat_member(self, chat, uid, rights) -> bool:
        p = {"chat_id": chat, "user_id": uid}
        for k in ("can_change_info", "can_delete_messages", "can_restrict_members",
                  "can_invite_users", "can_pin_messages", "can_promote_members",
                  "can_manage_chat", "can_manage_video_chats", "can_post_messages",
                  "can_edit_messages", "can_delete_stories", "can_edit_stories",
                  "can_post_stories"):
            if k in rights:
                p[k] = bool(rights[k])
        return bool((await self._call("promoteChatMember", **p)).get("ok"))

    async def approve_chat_join_request(self, chat, uid) -> bool:
        return bool((await self._call("approveChatJoinRequest",
                                      chat_id=chat, user_id=uid)).get("ok"))

    async def decline_chat_join_request(self, chat, uid) -> bool:
        return bool((await self._call("declineChatJoinRequest",
                                      chat_id=chat, user_id=uid)).get("ok"))

    # ── پرداخت ──────────────────────────────────────────────
    async def refund_star_payment(self, uid, charge_id) -> bool:
        return bool((await self._call("refundStarPayment",
                                      user_id=uid,
                                      telegram_payment_charge_id=charge_id
                                      )).get("ok"))

    async def get_star_transactions(self, offset=0, limit=20) -> dict:
        r = await self._call("getStarTransactions", offset=int(offset),
                             limit=int(limit))
        return dict(r.get("result") or {})

    @staticmethod
    def kb(buttons: list) -> list:
        """فهرست تخت دکمه‌ها با شناسه btn_ردیف_ستون → کیبورد درخط."""
        rows: dict[int, list] = {}
        for b in buttons or []:
            try:
                _, r, _c = str(b.get("id", "")).split("_")
                rows.setdefault(int(r), []).append(
                    {"text": b.get("label", ""),
                     **({"url": b["url"]} if b.get("kind") == "url" else
                        {"callback_data": b.get("id", "")})})
            except (ValueError, KeyError):
                continue
        return [rows[k] for k in sorted(rows)]


# ═══════════════════════════════════════════════════════════════
# ترابور کامل — آزمایشی
# ═══════════════════════════════════════════════════════════════
class FakeTelegramTransport(FakeTransport, TelegramTransport):
    """آزمایشی: ارث می‌برد از FakeTransport فاز ۴ + همه متدهای جدید.

    state قابل برنامه‌ریزی:
      chats{chat_id: info} / members{(chat,uid): status}
      admins{(chat,uid): True} / join_pending{(chat,uid)}
      star_txns[...] / pinned{(chat, msg_id)} / media_groups[[...]]
    """

    def __init__(self):
        super().__init__()
        self.calls: list[dict] = []          # همه فراخوانی‌ها با متد API
        self.chats: dict = {}
        self.members: dict = {}
        self.admins: set = set()
        self.join_pending: set = set()
        self.star_txns: list = []
        self.pinned: set = set()
        self.restrictions: list = []
        self.bans: list = []

    def _api(self, method: str, **params) -> dict:
        self.calls.append({"method": method, **params})
        return {"ok": True, "result": {}}

    # ── متدهای پایه فاز ۴ هم در calls ثبت می‌شوند ──────────
    async def send_message(self, chat, text, buttons=None, photo=None,
                           silent=False) -> int:
        self._api("sendMessage", chat_id=str(chat))
        return await FakeTransport.send_message(self, chat, text, buttons,
                                                photo, silent)

    async def edit_message_text(self, chat, msg_id, text,
                                buttons=None) -> bool:
        self._api("editMessageText", chat_id=str(chat), message_id=msg_id)
        return await FakeTransport.edit_message_text(self, chat, msg_id,
                                                     text, buttons)

    async def delete_message(self, chat, msg_id) -> bool:
        self._api("deleteMessage", chat_id=str(chat), message_id=msg_id)
        return await FakeTransport.delete_message(self, chat, msg_id)

    async def answer_callback(self, cb_id, text=None, show_alert=False):
        self._api("answerCallbackQuery", callback_query_id=cb_id)
        await FakeTransport.answer_callback(self, cb_id, text, show_alert)
        if self.sent and self.sent[-1].get("text") is None:
            self.sent[-1]["text"] = ""          # برای texts() تمیز بماند

    async def send_invoice(self, chat, title, stars, payload="") -> int:
        self._api("sendInvoice", chat_id=str(chat), amount=stars)
        return await FakeTransport.send_invoice(self, chat, title, stars,
                                                payload)

    async def answer_pre_checkout(self, pre_id, ok=True, error=None):
        self._api("answerPreCheckoutQuery", pre_checkout_query_id=pre_id,
                  ok=ok)
        return await FakeTransport.answer_pre_checkout(self, pre_id, ok,
                                                       error)

    def calls_of(self, method: str) -> list[dict]:
        return [c for c in self.calls if c["method"] == method]

    # پیام‌ها
    async def send_photo(self, chat, photo, caption="", buttons=None,
                         silent=False) -> int:
        self._api("sendPhoto", chat_id=str(chat), photo=photo,
                  caption=caption)
        self.next_msg_id += 1
        self.sent.append({"op": "send_photo", "chat": str(chat),
                          "photo": photo, "caption": caption,
                          "msg_id": self.next_msg_id})
        return self.next_msg_id

    async def send_document(self, chat, document, caption="",
                            filename=None) -> int:
        self._api("sendDocument", chat_id=str(chat), document=document,
                  visible_filename=filename)
        self.next_msg_id += 1
        self.sent.append({"op": "send_document", "chat": str(chat),
                          "document": document, "caption": caption,
                          "filename": filename, "msg_id": self.next_msg_id})
        return self.next_msg_id

    async def send_media_group(self, chat, items) -> int:
        self._api("sendMediaGroup", chat_id=str(chat), media=list(items))
        self.next_msg_id += 1
        self.sent.append({"op": "send_media", "chat": str(chat),
                          "items": list(items), "msg_id": self.next_msg_id})
        return self.next_msg_id

    async def send_reply_keyboard(self, chat, text, keys, resize=True,
                                  one_time=False, selective=False) -> int:
        self._api("sendMessage", chat_id=str(chat),
                  reply_markup_kind="reply_keyboard", rows=list(keys))
        self.next_msg_id += 1
        self.sent.append({"op": "reply_keyboard", "chat": str(chat),
                          "text": text, "keys": list(keys),
                          "one_time": one_time, "msg_id": self.next_msg_id})
        return self.next_msg_id

    async def send_inline_keyboard(self, chat, text, buttons) -> int:
        self._api("sendMessage", chat_id=str(chat),
                  reply_markup_kind="inline_keyboard")
        self.next_msg_id += 1
        self.sent.append({"op": "inline_keyboard", "chat": str(chat),
                          "text": text, "buttons": [dict(b) for b in buttons],
                          "msg_id": self.next_msg_id})
        return self.next_msg_id

    async def forward_message(self, from_chat, to_chat, message_id) -> int:
        self._api("forwardMessage", chat_id=str(to_chat),
                  from_chat_id=str(from_chat), message_id=message_id)
        self.next_msg_id += 1
        self.sent.append({"op": "forward", "chat": str(to_chat),
                          "from_chat": str(from_chat),
                          "message_id": message_id,
                          "msg_id": self.next_msg_id})
        return self.next_msg_id

    # اطلاعات
    async def get_chat(self, chat_id) -> dict:
        self._api("getChat", chat_id=str(chat_id))
        base = self.chats.get(str(chat_id)) or {
            "id": chat_id, "type": "private", "first_name": "کاربر"}
        return dict(base)

    async def get_chat_member_count(self, chat) -> int:
        self._api("getChatMemberCount", chat_id=str(chat))
        return len({(c, u) for (c, u) in self.members if c == str(chat)
                    and self.members[(c, u)] in
                    ("member", "administrator", "creator", "restricted")}) + 1

    async def get_chat_member(self, chat, uid) -> dict:
        self._api("getChatMember", chat_id=str(chat), user_id=str(uid))
        st = self.members.get((str(chat), str(uid)), "left")
        return {"user": {"id": uid}, "status": st,
                "is_member": st in ("member", "administrator", "creator")}

    async def ban_chat_member(self, chat, uid, until_date=0,
                              revoke_messages=False) -> bool:
        self._api("banChatMember", chat_id=str(chat), user_id=str(uid),
                  until_date=until_date, revoke_messages=revoke_messages)
        self.bans.append({"chat": str(chat), "uid": str(uid),
                          "until": until_date, "revoke": revoke_messages})
        self.members[(str(chat), str(uid))] = "kicked"
        return True

    async def unban_chat_member(self, chat, uid,
                                only_if_banned=True) -> bool:
        self._api("unbanChatMember", chat_id=str(chat), user_id=str(uid),
                  only_if_banned=only_if_banned)
        self.members[(str(chat), str(uid))] = "left"
        return True

    async def restrict_chat_member(self, chat, uid, permissions,
                                   until_date=0) -> bool:
        self._api("restrictChatMember", chat_id=str(chat), user_id=str(uid),
                  permissions=dict(permissions), until_date=until_date)
        self.restrictions.append({"chat": str(chat), "uid": str(uid),
                                  "permissions": dict(permissions),
                                  "until": until_date})
        self.members[(str(chat), str(uid))] = "restricted"
        return True

    async def promote_chat_member(self, chat, uid, rights) -> bool:
        # نام‌های پارامتر مطابق Bot API ثبت می‌شوند (can_*)
        api_params = {f"can_{k}": bool(v) for k, v in rights.items()}
        self._api("promoteChatMember", chat_id=str(chat), user_id=str(uid),
                  **api_params)
        if any(rights.values()):
            self.admins.add((str(chat), str(uid)))
            self.members[(str(chat), str(uid))] = "administrator"
        else:
            self.admins.discard((str(chat), str(uid)))
            self.members[(str(chat), str(uid))] = "member"
        return True

    async def approve_chat_join_request(self, chat, uid) -> bool:
        self._api("approveChatJoinRequest", chat_id=str(chat),
                  user_id=str(uid))
        self.join_pending.discard((str(chat), str(uid)))
        self.members[(str(chat), str(uid))] = "member"
        return True

    async def decline_chat_join_request(self, chat, uid) -> bool:
        self._api("declineChatJoinRequest", chat_id=str(chat),
                  user_id=str(uid))
        self.join_pending.discard((str(chat), str(uid)))
        return True

    # گروه/ادمین
    async def pin_chat_message(self, chat, msg_id, silent=False,
                               unpin=False) -> bool:
        self._api("unpinChatMessage" if unpin else "pinChatMessage",
                  chat_id=str(chat), message_id=msg_id)
        if unpin:
            self.pinned.discard((str(chat), msg_id))
        else:
            self.pinned.add((str(chat), msg_id))
        return True

    # پرداخت
    async def refund_star_payment(self, uid, charge_id) -> bool:
        self._api("refundStarPayment", user_id=str(uid),
                  telegram_payment_charge_id=charge_id)
        return True

    async def get_star_transactions(self, offset=0, limit=20) -> dict:
        self._api("getStarTransactions", offset=offset, limit=limit)
        return {"transactions": list(self.star_txns)}


# ═══════════════════════════════════════════════════════════════
# کمکی‌های اجرای ماژول‌ها
# ═══════════════════════════════════════════════════════════════
def _need_role(run, role: str) -> None:
    """نقش فراخوان از توکارهای موتور خوانده می‌شود (is_owner/is_admin)."""
    g = run.vars.getter()
    if role == "owner" and not g("is_owner"):
        raise EngineError(ErrCode.E_ACCESS_DENIED,
                          "این عملیات فقط برای مالک ربات مجاز است",
                          node=run.node)
    if role == "staff" and not (g("is_owner") or g("is_admin")):
        raise EngineError(ErrCode.E_ACCESS_DENIED,
                          "این عملیات فقط برای مالک یا کارکنان مجاز است",
                          node=run.node)


def _tg(run, name: str):
    """متد ترابور با بررسی قابلیت + بودجه تلگرام."""
    fn = getattr(run.transport, name, None)
    if fn is None:
        raise EngineError(ErrCode.E_NODE_EXEC,
                          f"ترابور فعلی از {name} پشتیبانی نمی‌کند "
                          f"(قابلیت تلگرام فاز ۵)", node=run.node)

    async def call(**params):
        return await run.tg_call(lambda: fn(**params))
    return call


def _interp(run, v, default="") -> str:
    s = run.interp(str(v if v is not None else default))
    return s if s != "" or v is None else default


def _chat_of(run, a) -> str:
    c = run.interp(str(a.get("chat") or "")).strip()
    return c or run.chat


def _save(run, var, value) -> None:
    if var:
        run.vars.set_user(str(var), str(value)[:200])


async def _send_message(run, a):
    text = run.interp(str(a.get("text") or ""))
    if not text.strip():
        raise EngineError(ErrCode.E_OP_VALIDATION, "متن پیام خالی است",
                          node=run.node)
    if len(text) > 4096:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "متن پیام بیش از ۴۰۹۶ نویسه است (محدودیت تلگرام)",
                          node=run.node)
    chat = _chat_of(run, a)
    mid = await run.tg_call(lambda: run.transport.send_message(
        chat, text, silent=bool(a.get("silent"))))
    run.scopes["run"]["last_msg_id"] = mid
    run.note_sent({"op": "send", "chat": chat, "text": text, "msg_id": mid})
    _save(run, a.get("var"), mid)
    return mid


async def _edit_message(run, a):
    mid = to_num(run.interp(str(a.get("msg_id") or "{run.last_msg_id}")))
    text = run.interp(str(a.get("text") or ""))
    if mid is None:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "شناسه پیام برای ویرایش نامعتبر است", node=run.node)
    if len(text) > 4096:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "متن ویرایش بیش از ۴۰۹۶ نویسه است (محدودیت تلگرام)",
                          node=run.node)
    ok = await _tg(run, "edit_message_text")(chat=_chat_of(run, a),
                                             msg_id=int(mid), text=text)
    run.note_sent({"op": "edit", "msg_id": int(mid), "text": text})
    return ok


async def _delete_message(run, a):
    mid = to_num(run.interp(str(a.get("msg_id") or "{run.last_msg_id}")))
    if mid is None:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "شناسه پیام برای حذف نامعتبر است", node=run.node)
    ok = await _tg(run, "delete_message")(chat=_chat_of(run, a),
                                          msg_id=int(mid))
    run.note_sent({"op": "delete", "msg_id": int(mid)})
    return ok


async def _send_photo(run, a):
    photo = run.interp(str(a.get("photo") or "")).strip()
    if not photo:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "عکس (file_id یا نشانی https) الزامی است",
                          node=run.node)
    if not (photo.startswith("https://") or re.match(r"^[A-Za-z0-9_-]+$", photo)):
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "عکس باید file_id یا نشانی https باشد",
                          node=run.node)
    caption = run.interp(str(a.get("caption") or ""))
    if len(caption) > 1024:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "زیرنویس عکس بیش از ۱۰۲۴ نویسه است (محدودیت تلگرام)",
                          node=run.node)
    send = _tg(run, "send_photo")
    mid = await send(chat=_chat_of(run, a), photo=photo, caption=caption)
    run.scopes["run"]["last_msg_id"] = mid
    _save(run, a.get("var"), mid)
    return mid


async def _send_document(run, a):
    doc = run.interp(str(a.get("document") or "")).strip()
    if not doc:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "سند (file_id یا نشانی https) الزامی است",
                          node=run.node)
    send = _tg(run, "send_document")
    mid = await send(chat=_chat_of(run, a), document=doc,
                     caption=run.interp(str(a.get("caption") or "")),
                     filename=run.interp(str(a.get("filename") or "")) or None)
    run.scopes["run"]["last_msg_id"] = mid
    _save(run, a.get("var"), mid)
    return mid


async def _send_media(run, a):
    raw = run.interp(str(a.get("items") or ""))
    items = [x.strip() for x in raw.split("|") if x.strip()]
    if not (2 <= len(items) <= 10):
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "آلبوم رسانه باید ۲ تا ۱۰ قلم داشته باشد "
                          "(محدودیت sendMediaGroup)", node=run.node)
    send = _tg(run, "send_media_group")
    mid = await send(chat=_chat_of(run, a), items=items)
    _save(run, a.get("var"), mid)
    return mid


def _parse_keys(raw: str) -> list[list[str]]:
    """«ردیف۱؛ ردیف۲» (؛ فارسی/لاتین) با جداکننده | برای دکمه‌ها — ۶×۳."""
    rows = []
    for part in re.split(r"[;؛]", str(raw or "")):
        keys = [k.strip() for k in part.split("|") if k.strip()]
        if keys:
            rows.append(keys[:3])
    if len(rows) > 6:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "کیبورد بیش از ۶ ردیف دارد", node=None)
    return rows[:6]


async def _reply_keyboard(run, a):
    keys = _parse_keys(run.interp(str(a.get("keys") or "")))
    if not keys:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "کلیدهای کیبورد خالی است", node=run.node)
    send = _tg(run, "send_reply_keyboard")
    mid = await send(chat=_chat_of(run, a),
                     text=run.interp(str(a.get("text") or "")),
                     keys=keys, one_time=bool(a.get("one_time")))
    _save(run, a.get("var"), mid)
    return mid


async def _inline_keyboard(run, a):
    """«برچسب>داده» با | جدا می‌شود؛ «برچسب>url:https://…» دکمه پیوندی است."""
    raw = run.interp(str(a.get("items") or ""))
    buttons = []
    for i, part in enumerate(raw.split("|")):
        part = part.strip()
        if not part or ">" not in part:
            continue
        label, _, data = part.partition(">")
        if data.startswith("url:"):
            buttons.append({"id": f"btn_{i // 3}_{i % 3}", "label": label,
                            "kind": "url", "url": data[4:]})
        else:
            buttons.append({"id": f"btn_{i // 3}_{i % 3}", "label": label,
                            "kind": "goto", "target": data})
    if not buttons:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "دکمه‌های درخط خالی است", node=run.node)
    if len(buttons) > 18:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "بیش از ۱۸ دکمه (۶ ردیف × ۳)", node=run.node)
    send = _tg(run, "send_inline_keyboard")
    mid = await send(chat=_chat_of(run, a),
                     text=run.interp(str(a.get("text") or "")),
                     buttons=buttons)
    _save(run, a.get("var"), mid)
    return mid


async def _answer_callback(run, a):
    cb_id = run.interp(str(a.get("cb_id") or "{event.cb_id}"))
    if not cb_id or cb_id.startswith("{"):
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "شناسه callback در دسترس نیست ({event.cb_id})",
                          node=run.node)
    text = run.interp(str(a.get("text") or ""))
    if len(text) > 200:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "متن پاسخ callback بیش از ۲۰۰ نویسه است "
                          "(محدودیت تلگرام)", node=run.node)
    await _tg(run, "answer_callback")(cb_id=cb_id, text=text,
                                      show_alert=bool(a.get("alert")))
    return True


async def _forward(run, a):
    from_chat = run.interp(str(a.get("from_chat") or "")).strip()
    mid = to_num(run.interp(str(a.get("msg_id") or "")))
    if not from_chat or mid is None:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "فرستادن پیام نیازمند from_chat و msg_id است",
                          node=run.node)
    fwd = _tg(run, "forward_message")
    new_id = await fwd(from_chat=from_chat, to_chat=_chat_of(run, a),
                       message_id=int(mid))
    _save(run, a.get("var"), new_id)
    return new_id


async def _user_info(run, a):
    uid = run.interp(str(a.get("uid") or "{id}")).strip()
    get_chat = _tg(run, "get_chat")
    info = await get_chat(chat_id=uid)
    pfx = str(a.get("var") or "u")
    for k, v in (("id", "id"), ("first_name", "first_name"),
                 ("last_name", "last_name"), ("username", "username"),
                 ("lang", "language_code")):
        _save(run, f"{pfx}_{v}", info.get(k, ""))
    _save(run, f"{pfx}_premium", "1" if info.get("is_premium") else "")
    return info


async def _chat_info(run, a):
    chat = _chat_of(run, a)
    get_chat = _tg(run, "get_chat")
    info = await get_chat(chat_id=chat)
    pfx = str(a.get("var") or "c")
    _save(run, f"{pfx}_type", info.get("type", ""))
    _save(run, f"{pfx}_title", info.get("title") or info.get("first_name")
          or "")
    _save(run, f"{pfx}_desc", info.get("description", ""))
    if a.get("with_count"):
        cnt = _tg(run, "get_chat_member_count")
        _save(run, f"{pfx}_members", await cnt(chat=chat))
    return info


async def _member_status(run, a):
    chat = _chat_of(run, a)
    uid = run.interp(str(a.get("uid") or "{id}"))
    get = _tg(run, "get_chat_member")
    m = await get(chat=chat, uid=uid)
    _save(run, a.get("var"), m.get("status", "left"))
    return m


async def _member_count(run, a):
    cnt = _tg(run, "get_chat_member_count")
    n = await cnt(chat=_chat_of(run, a))
    _save(run, a.get("var"), n)
    return n


async def _approve_join(run, a):
    _need_role(run, "staff")
    chat, uid = _chat_of(run, a), run.interp(str(a.get("uid") or "{event.target}"))
    if not uid or uid.startswith("{"):
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "شناسه کاربر برای پاسخ درخواست عضویت لازم است",
                          node=run.node)
    return await _tg(run, "approve_chat_join_request")(chat=chat, uid=uid)


async def _decline_join(run, a):
    _need_role(run, "staff")
    chat, uid = _chat_of(run, a), run.interp(str(a.get("uid") or "{event.target}"))
    if not uid or uid.startswith("{"):
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "شناسه کاربر برای پاسخ درخواست عضویت لازم است",
                          node=run.node)
    return await _tg(run, "decline_chat_join_request")(chat=chat, uid=uid)


async def _pin(run, a):
    _need_role(run, "staff")
    mid = to_num(run.interp(str(a.get("msg_id") or "{run.last_msg_id}")))
    if mid is None:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "شناسه پیام برای سنجاق نامعتبر است", node=run.node)
    return await _tg(run, "pin_chat_message")(
        chat=_chat_of(run, a), msg_id=int(mid),
        silent=bool(a.get("silent")), unpin=bool(a.get("unpin")))


_RESTRICT_RIGHTS = ("send_messages", "send_photos", "send_videos",
                    "send_audios", "send_documents", "send_polls",
                    "send_other", "add_links", "add_invites", "change_info")

_EPOCH_RIGHTS = {"send_messages": "can_send_messages",
                 "send_photos": "can_send_photos",
                 "send_videos": "can_send_videos",
                 "send_audios": "can_send_audios",
                 "send_documents": "can_send_documents",
                 "send_polls": "can_send_polls",
                 "send_other": "can_send_other_messages",
                 "add_links": "can_add_link_previews",
                 "add_invites": "can_invite_users",
                 "change_info": "can_change_info"}


async def _restrict(run, a):
    _need_role(run, "staff")
    chat = _chat_of(run, a)
    uid = run.interp(str(a.get("uid") or "")).strip()
    if not uid:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "شناسه کاربر برای محدودسازی لازم است",
                          node=run.node)
    mins = to_num(run.interp(str(a.get("until") or "0"))) or 0
    if mins > 366 * 24 * 60:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "مدت محدودسازی بیش از ۳۶۶ روز است (محدودیت تلگرام)",
                          node=run.node)
    perms = {"send_messages": False, "send_photos": False,
             "send_videos": False, "send_audios": False,
             "send_documents": False, "send_polls": False,
             "send_other": False, "add_links": False,
             "add_invites": False, "change_info": False}
    raw = norm_fa(run.interp(str(a.get("allow") or "")))
    allow = {x.strip() for x in raw.split(",") if x.strip()}
    if "all" in allow:
        perms = {k: True for k in perms}
    else:
        for k in allow:
            if k not in _RESTRICT_RIGHTS:
                raise EngineError(ErrCode.E_OP_VALIDATION,
                                  f"حق ناشناخته در allow: {k} "
                                  f"(مجاز: {', '.join(_RESTRICT_RIGHTS)})",
                                  node=run.node)
            perms[k] = True
    import time as _t
    until_date = int(_t.time() + mins * 60) if mins else 0
    return await _tg(run, "restrict_chat_member")(
        chat=chat, uid=uid, permissions=perms, until_date=until_date)


async def _ban(run, a):
    _need_role(run, "staff")
    chat = _chat_of(run, a)
    uid = run.interp(str(a.get("uid") or "")).strip()
    if not uid:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "شناسه کاربر برای ممنوع‌کردن لازم است", node=run.node)
    mins = to_num(run.interp(str(a.get("until") or "0"))) or 0
    if mins > 366 * 24 * 60:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "مدت ممنوعیت بیش از ۳۶۶ روز است (محدودیت تلگرام)",
                          node=run.node)
    import time as _t
    until_date = int(_t.time() + mins * 60) if mins else 0
    return await _tg(run, "ban_chat_member")(
        chat=chat, uid=uid, until_date=until_date,
        revoke_messages=bool(a.get("revoke")))


async def _unban(run, a):
    _need_role(run, "staff")
    uid = run.interp(str(a.get("uid") or "")).strip()
    if not uid:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "شناسه کاربر برای رفع ممنوعیت لازم است",
                          node=run.node)
    return await _tg(run, "unban_chat_member")(
        chat=_chat_of(run, a), uid=uid)


_PROMOTE_RIGHTS = ("change_info", "delete_messages", "restrict_members",
                   "invite_users", "pin_messages", "promote_members",
                   "manage_chat", "anonymous")


async def _promote(run, a):
    _need_role(run, "owner")
    chat = _chat_of(run, a)
    uid = run.interp(str(a.get("uid") or "")).strip()
    if not uid:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "شناسه کاربر برای ارتقا لازم است", node=run.node)
    rights = {k: False for k in _PROMOTE_RIGHTS}
    raw = norm_fa(run.interp(str(a.get("rights") or "")))
    for x in (x.strip() for x in raw.split(",") if x.strip()):
        if x not in _PROMOTE_RIGHTS:
            raise EngineError(ErrCode.E_OP_VALIDATION,
                              f"حق ناشناخته: {x} (مجاز: "
                              f"{', '.join(_PROMOTE_RIGHTS)})", node=run.node)
        rights[x] = True
    return await _tg(run, "promote_chat_member")(chat=chat, uid=uid,
                                                 rights=rights)


async def _demote(run, a):
    _need_role(run, "owner")
    uid = run.interp(str(a.get("uid") or "")).strip()
    if not uid:
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          "شناسه کاربر برای سلب دسترسی لازم است", node=run.node)
    return await _tg(run, "promote_chat_member")(
        chat=_chat_of(run, a), uid=uid,
        rights={k: False for k in _PROMOTE_RIGHTS})


# ═══════════════════════════════════════════════════════════════
# اظهارنامه ۱۸ قابلیت
# ═══════════════════════════════════════════════════════════════
from .registry import FieldSchema, ModuleDecl   # noqa: E402


def _v_text(*keys, max_len=None):
    """اعتبارسنج مشترک: کلیدهای الزامی عددی/متن."""
    def v(settings):
        errs = []
        for k in keys:
            val = str((settings or {}).get(k) or "").strip()
            if not val:
                errs.append(f"پارامتر {k} الزامی است")
            elif max_len and len(val) > max_len:
                errs.append(f"پارامتر {k} بیش از {max_len} نویسه است")
        return errs
    return v


def _v_pass(_settings):
    return []


def _decl(**kw) -> ModuleDecl:
    """سازنده اظهارنامه با مقادیر پیش‌فرض قراردادی.

    هر قابلیت تلگرام حداقل به مجوز «telegram.api» (دسترسی به کانکتور
    تلگرام) وابسته است — اظهار صریح، حتی وقتی چیز بیشتری لازم نیست.
    """
    kw.setdefault("kind", "op")
    kw.setdefault("category", "telegram")
    kw.setdefault("version", "1.0.0")
    kw.setdefault("permissions", ("telegram.api",))
    kw.setdefault("dependencies", ("connector:telegram.api",))
    kw.setdefault("compatibility", "2.0.0")
    kw.setdefault("validator", _v_pass)
    kw.setdefault("input_schema", ())
    kw.setdefault("output_schema",
                  (FieldSchema("ok", "۱ اگر انجام شد"),))
    kw.setdefault("acceptance_tests", ())
    return ModuleDecl(**kw)


def build_modules() -> list[ModuleDecl]:
    """۱۸ قابلیت پایه تلگرام — هر یک با محدودیت‌ها و سطح دسترسی."""
    D = _decl
    return [
        # ── ۱. Send Message ─────────────────────────────────
        D(id="tg.send_message", name="ارسال پیام",
          description="ارسال پیام متنی به هر چت (متن ≤ ۴۰۹۶ نویسه)",
          input_schema=(
              FieldSchema("text", "متن پیام", "textarea", req=True, max=3500),
              FieldSchema("chat", "چت مقصد (خالی = چت جاری)", "text"),
              FieldSchema("silent", "بدون صدا", "bool", default=False),
              FieldSchema("var", "ذخیره شناسه پیام در متغیر", "var")),
          output_schema=(FieldSchema("last_msg_id", "شناسه پیام ارسالی"),),
          limits=("متن ≤ ۴۰۹۶ نویسه", "۳۰ پیام/ثانیه به یک چت (فلوود تلگرام)"),
          access={"role": "user", "bot_rights": "—"},
          acceptance_tests=("accept:tg.send_message",),
          validator=_v_text("text"), executor=_send_message),
        # ── ۲. Edit Message ────────────────────────────────
        D(id="tg.edit_message", name="ویرایش پیام",
          description="ویرایش متن پیام قبلی (پیش‌فرض آخرین پیام همین اجرا)",
          input_schema=(
              FieldSchema("msg_id", "شناسه پیام (خالی = آخرین پیام)", "text"),
              FieldSchema("text", "متن جدید", "textarea", req=True, max=3500),
              FieldSchema("chat", "چت (خالی = جاری)", "text")),
          limits=("فقط پیام‌های خود ربات قابل ویرایش‌اند", "متن ≤ ۴۰۹۶ نویسه"),
          access={"role": "user", "bot_rights": "—"},
          acceptance_tests=("accept:tg.edit_message",),
          validator=_v_text("text"), executor=_edit_message),
        # ── ۳. Delete Message ──────────────────────────────
        D(id="tg.delete_message", name="حذف پیام",
          description="حذف پیام (پیش‌فرض آخرین پیام همین اجرا)",
          input_schema=(
              FieldSchema("msg_id", "شناسه پیام (خالی = آخرین پیام)", "text"),
              FieldSchema("chat", "چت (خالی = جاری)", "text")),
          limits=("در گروه فقط پیام ≤ ۴۸ ساعت (محدودیت تلگرام)"),
          access={"role": "user", "bot_rights": "در گروه: حذف پیام دیگران نیازمند ادمین با حق delete_messages"},
          acceptance_tests=("accept:tg.delete_message",),
          validator=_v_pass, executor=_delete_message),
        # ── ۴. Send Photo ──────────────────────────────────
        D(id="tg.send_photo", name="ارسال عکس",
          description="ارسال عکس با file_id یا نشانی https و زیرنویس",
          input_schema=(
              FieldSchema("photo", "عکس (file_id یا https)", "text", req=True),
              FieldSchema("caption", "زیرنویس (≤ ۱۰۲۴)", "textarea"),
              FieldSchema("chat", "چت (خالی = جاری)", "text"),
              FieldSchema("var", "متغیر شناسه پیام", "var")),
          limits=("حجم عکس ≤ ۱۰ مگابایت (Bot API)", "زیرنویس ≤ ۱۰۲۴ نویسه"),
          access={"role": "user", "bot_rights": "—"},
          acceptance_tests=("accept:tg.send_photo",),
          validator=_v_text("photo"), executor=_send_photo),
        # ── ۵. Send Document ───────────────────────────────
        D(id="tg.send_document", name="ارسال سند",
          description="ارسال فایل/سند با file_id یا نشانی https",
          input_schema=(
              FieldSchema("document", "سند (file_id یا https)", "text", req=True),
              FieldSchema("caption", "زیرنویس", "textarea"),
              FieldSchema("filename", "نام نمایشی فایل", "text"),
              FieldSchema("chat", "چت (خالی = جاری)", "text"),
              FieldSchema("var", "متغیر شناسه پیام", "var")),
          limits=("حجم سند ≤ ۵۰ مگابایت (Bot API)"),
          access={"role": "user", "bot_rights": "—"},
          acceptance_tests=("accept:tg.send_document",),
          validator=_v_text("document"), executor=_send_document),
        # ── ۶. Send Media ──────────────────────────────────
        D(id="tg.send_media", name="ارسال آلبوم رسانه",
          description="ارسال آلبوم عکس با «|» جدا (۲ تا ۱۰ قلم)",
          input_schema=(
              FieldSchema("items", "نشانی‌ها با | جدا", "textarea", req=True),
              FieldSchema("chat", "چت (خالی = جاری)", "text"),
              FieldSchema("var", "متغیر شناسه پیام", "var")),
          limits=("۲ تا ۱۰ قلم در هر آلبوم (sendMediaGroup)", "عکس ≤ ۱۰MB"),
          access={"role": "user", "bot_rights": "—"},
          acceptance_tests=("accept:tg.send_media",),
          validator=_v_text("items"), executor=_send_media),
        # ── ۷. Reply Keyboard ──────────────────────────────
        D(id="tg.reply_keyboard", name="کیبورد پاسخ",
          description="کیبورد زیر چت؛ ردیف‌ها با «؛» و دکمه‌ها با «|»",
          input_schema=(
              FieldSchema("text", "متن پیام", "textarea", req=True),
              FieldSchema("keys", "کلیدها (ردیف؛ردیف / دکمه|دکمه)", "text", req=True),
              FieldSchema("one_time", "پنهان پس از انتخاب", "bool"),
              FieldSchema("chat", "چت (خالی = جاری)", "text")),
          limits=("حداکثر ۶ ردیف × ۳ دکمه (سقف پلتفرم)",
                  "کلید خالی ممنوع (محدودیت تلگرام)"),
          access={"role": "user", "bot_rights": "—"},
          acceptance_tests=("accept:tg.reply_keyboard",),
          validator=_v_text("keys"), executor=_reply_keyboard),
        # ── ۸. Inline Keyboard ─────────────────────────────
        D(id="tg.inline_keyboard", name="کیبورد درخط",
          description="دکمه‌های درخط «برچسب>داده» با |؛ دکمه پیوندی: «برچسب>url:https://…»",
          input_schema=(
              FieldSchema("text", "متن پیام", "textarea", req=True),
              FieldSchema("items", "دکمه‌ها", "textarea", req=True),
              FieldSchema("chat", "چت (خالی = جاری)", "text"),
              FieldSchema("var", "متغیر شناسه پیام", "var")),
          limits=("callback_data ≤ ۶۴ بایت (محدودیت تلگرام)",
                  "حداکثر ۱۸ دکمه (۶×۳)"),
          access={"role": "user", "bot_rights": "—"},
          acceptance_tests=("accept:tg.inline_keyboard",),
          validator=_v_text("items"), executor=_inline_keyboard),
        # ── ۹. Callback Query ──────────────────────────────
        D(id="tg.answer_callback", name="پاسخ callback",
          description="پاسخ به کلیک دکمه درخط (toast یا هشدار ≤ ۲۰۰ نویسه)",
          input_schema=(
              FieldSchema("cb_id", "شناسه callback (خالی = رویداد جاری)", "text"),
              FieldSchema("text", "متن پاسخ", "text"),
              FieldSchema("alert", "نمایش به شکل هشدار", "bool")),
          limits=("متن ≤ ۲۰۰ نویسه", "پاسخ ≤ ۱۰ ثانیه پس از کلیک"),
          access={"role": "user", "bot_rights": "—"},
          acceptance_tests=("accept:tg.answer_callback",),
          validator=_v_pass, executor=_answer_callback),
        # ── ۱۰. Forward Message ────────────────────────────
        D(id="tg.forward", name="فرستادن پیام",
          description="فرستادن پیام از چتی به چت دیگر",
          input_schema=(
              FieldSchema("from_chat", "چت مبدأ", "text", req=True),
              FieldSchema("msg_id", "شناسه پیام", "text", req=True),
              FieldSchema("chat", "چت مقصد (خالی = جاری)", "text"),
              FieldSchema("var", "متغیر شناسه جدید", "var")),
          limits=("چت‌های با محافظت محتوا forward نمی‌کنند (خطای تلگرام)"),
          access={"role": "user", "bot_rights": "—"},
          acceptance_tests=("accept:tg.forward",),
          validator=_v_text("from_chat", "msg_id"), executor=_forward),
        # ── ۱۱. User Information ───────────────────────────
        D(id="tg.user_info", name="اطلاعات کاربر",
          description="getChat روی شناسه کاربر → {v}_first_name و…",
          input_schema=(
              FieldSchema("uid", "شناسه کاربر (خالی = کاربر جاری)", "text"),
              FieldSchema("var", "پیشوند متغیرها (پیش‌فرض u)", "var")),
          output_schema=(FieldSchema("u_*", "فیلدهای کاربر"),),
          limits=("اطلاعات فقط برای کاربرانی که ربات را بلاک نکرده‌اند"),
          access={"role": "user", "bot_rights": "—"},
          acceptance_tests=("accept:tg.user_info",),
          validator=_v_pass, executor=_user_info),
        # ── ۱۲. Chat Information ───────────────────────────
        D(id="tg.chat_info", name="اطلاعات چت",
          description="getChat (+ شمار اعضا) → {v}_type/title/desc/members",
          input_schema=(
              FieldSchema("chat", "چت (خالی = جاری)", "text"),
              FieldSchema("var", "پیشوند متغیرها (پیش‌فرض c)", "var"),
              FieldSchema("with_count", "شمار اعضا", "bool")),
          output_schema=(FieldSchema("c_*", "فیلدهای چت"),),
          limits=("توضیحات چت ≤ ۲۵۶ نویسه (خروجی تلگرام)"),
          access={"role": "user", "bot_rights": "—"},
          acceptance_tests=("accept:tg.chat_info",),
          validator=_v_pass, executor=_chat_info),
        # ── ۱۳. Group Member Management ────────────────────
        D(id="tg.member_status", name="وضعیت عضو",
          description="getChatMember → وضعیت عضو در متغیر",
          input_schema=(
              FieldSchema("chat", "چت (خالی = جاری)", "text"),
              FieldSchema("uid", "کاربر (خالی = جاری)", "text"),
              FieldSchema("var", "متغیر نتیجه", "var", req=True)),
          output_schema=(FieldSchema("{var}", "وضعیت عضو"),),
          limits=("مقادیر تلگرام: creator|administrator|member|restricted|left|kicked"),
          access={"role": "user", "bot_rights": "—"},
          acceptance_tests=("accept:tg.member_status",),
          validator=_v_text("var"), executor=_member_status),
        D(id="tg.member_count", name="شمار اعضا",
          description="getChatMemberCount → عدد در متغیر",
          input_schema=(
              FieldSchema("chat", "چت (خالی = جاری)", "text"),
              FieldSchema("var", "متغیر نتیجه", "var", req=True)),
          output_schema=(FieldSchema("{var}", "شمار اعضا"),),
          limits=("حداکثر ۲۰۰۰۰ عضو شمرده می‌شود (محدودیت تلگرام)"),
          access={"role": "user", "bot_rights": "—"},
          acceptance_tests=("accept:tg.member_count",),
          validator=_v_text("var"), executor=_member_count),
        # ── ۱۴. Join Request ───────────────────────────────
        D(id="tg.approve_join", name="تأیید درخواست عضویت",
          description="approveChatJoinRequest — برای رویداد tg.member_join با وضعیت join_request",
          input_schema=(
              FieldSchema("chat", "چت (خالی = جاری)", "text"),
              FieldSchema("uid", "کاربر (خالی = رویداد جاری)", "text")),
          limits=("نیازمند فعال‌بودن درخواست عضویت در گروه"),
          access={"role": "staff",
                  "bot_rights": "ربات باید ادمین گروه با حق invite_users باشد"},
          acceptance_tests=("accept:tg.approve_join",),
          validator=_v_pass, executor=_approve_join),
        D(id="tg.decline_join", name="رد درخواست عضویت",
          description="declineChatJoinRequest — رد درخواست عضویت",
          input_schema=(
              FieldSchema("chat", "چت (خالی = جاری)", "text"),
              FieldSchema("uid", "کاربر (خالی = رویداد جاری)", "text")),
          limits=("نیازمند فعال‌بودن درخواست عضویت در گروه"),
          access={"role": "staff",
                  "bot_rights": "ربات باید ادمین گروه با حق invite_users باشد"},
          acceptance_tests=("accept:tg.decline_join",),
          validator=_v_pass, executor=_decline_join),
        # ── ۱۵. Pin Message ────────────────────────────────
        D(id="tg.pin", name="سنجاق پیام",
          description="pinChatMessage / unpinChatMessage",
          input_schema=(
              FieldSchema("msg_id", "شناسه پیام (خالی = آخرین پیام)", "text"),
              FieldSchema("unpin", "حذف سنجاق", "bool"),
              FieldSchema("silent", "بدون اعلان", "bool"),
              FieldSchema("chat", "چت (خالی = جاری)", "text")),
          limits=("گروه: سنجاق هم‌زمان محدود؛ کانال: فقط ادمین"),
          access={"role": "staff",
                  "bot_rights": "ربات باید ادمین با حق pin_messages باشد"},
          acceptance_tests=("accept:tg.pin",),
          validator=_v_pass, executor=_pin),
        # ── ۱۶. Restrict User ──────────────────────────────
        D(id="tg.restrict", name="محدودسازی کاربر",
          description="restrictChatMember با فهرست حقوق مجاز (allow)",
          input_schema=(
              FieldSchema("uid", "شناسه کاربر", "text", req=True),
              FieldSchema("allow", "حقوق مجاز (all یا فهرم کاما)", "text"),
              FieldSchema("until", "مدت (دقیقه، ≤ ۳۶۶ روز)", "number"),
              FieldSchema("chat", "چت (خالی = جاری)", "text")),
          limits=("until ≤ ۳۶۶ روز", "حقوق: " + "، ".join(_RESTRICT_RIGHTS)),
          access={"role": "staff",
                  "bot_rights": "ربات باید ادمین با حق restrict_members باشد"},
          acceptance_tests=("accept:tg.restrict",),
          validator=_v_text("uid"), executor=_restrict),
        # ── ۱۷. Ban / Unban ────────────────────────────────
        D(id="tg.ban", name="ممنوع‌کردن کاربر",
          description="banChatMember با مدت اختیاری و حذف پیام‌ها",
          input_schema=(
              FieldSchema("uid", "شناسه کاربر", "text", req=True),
              FieldSchema("until", "مدت (دقیقه؛ خالی = همیشه)", "number"),
              FieldSchema("revoke", "حذف همه پیام‌های کاربر", "bool"),
              FieldSchema("chat", "چت (خالی = جاری)", "text")),
          limits=("until ≤ ۳۶۶ روز — بیشتر از آن همیشه تلقی می‌شود (تلگرام)"),
          access={"role": "staff",
                  "bot_rights": "ربات باید ادمین با حق ban_users باشد"},
          acceptance_tests=("accept:tg.ban",),
          validator=_v_text("uid"), executor=_ban),
        D(id="tg.unban", name="رفع ممنوعیت",
          description="unbanChatMember",
          input_schema=(
              FieldSchema("uid", "شناسه کاربر", "text", req=True),
              FieldSchema("chat", "چت (خالی = جاری)", "text")),
          limits=("only_if_banned پیش‌فرض روشن است"),
          access={"role": "staff",
                  "bot_rights": "ربات باید ادمین با حق ban_users باشد"},
          acceptance_tests=("accept:tg.unban",),
          validator=_v_text("uid"), executor=_unban),
        # ── ۱۸. Admin Operations ───────────────────────────
        D(id="tg.promote", name="ارتقا به ادمین",
          description="promoteChatMember با فهرست حقوق",
          input_schema=(
              FieldSchema("uid", "شناسه کاربر", "text", req=True),
              FieldSchema("rights", "حقوق (فهرست کاما از " + "، ".join(_PROMOTE_RIGHTS) + ")", "text"),
              FieldSchema("chat", "چت (خالی = جاری)", "text")),
          limits=("promote_members فقط توسط ادمین با آن حق ممکن است (تلگرام)"),
          access={"role": "owner",
                  "bot_rights": "ربات باید ادمین با حق promote_members باشد"},
          acceptance_tests=("accept:tg.promote",),
          validator=_v_text("uid"), executor=_promote),
        D(id="tg.demote", name="سلب دسترسی ادمین",
          description="تنزل ادمین به عضو عادی",
          input_schema=(
              FieldSchema("uid", "شناسه کاربر", "text", req=True),
              FieldSchema("chat", "چت (خالی = جاری)", "text")),
          limits=("سلب حقِ خودِ فرمان‌دهنده ممکن نیست (محدودیت تلگرام)"),
          access={"role": "owner",
                  "bot_rights": "ربات باید ادمین با حق promote_members باشد"},
          acceptance_tests=("accept:tg.demote",),
          validator=_v_text("uid"), executor=_demote),
    ]
