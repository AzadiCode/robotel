# -*- coding: utf-8 -*-
"""engine2/transport.py — درگاه ترابور تلگرام

موتور جریان هرگز مستقیم به تلگرام وصل نمی‌شود؛ همه پیام‌ها از این
درگاه می‌گذرند. تست‌ها FakeTransport می‌گیرند (بدون شبکه)، محیط
تولید HttpTelegramTransport (توکن از گاوصندوق — فاز ۶).

فراخوانی هر متد یک واحد از بودجه tg_run مصرف می‌کند (۳۰ در هر Run).
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class Transport(Protocol):
    async def send_message(self, chat: str, text: str, buttons: list | None = None,
                           photo: str | None = None, silent: bool = False) -> int: ...
    async def edit_message_text(self, chat: str, msg_id: int, text: str,
                                buttons: list | None = None) -> bool: ...
    async def delete_message(self, chat: str, msg_id: int) -> bool: ...
    async def answer_callback(self, cb_id: str, text: str | None = None,
                              show_alert: bool = False) -> None: ...
    async def send_dice(self, chat: str, emoji: str = "🎲") -> int: ...
    async def send_invoice(self, chat: str, title: str, stars: int,
                           payload: str = "") -> int: ...
    async def answer_pre_checkout(self, pre_id: str, ok: bool = True,
                                  error: str | None = None) -> None: ...
    async def get_chat_member(self, chat: str, uid: str) -> str: ...


class FakeTransport:
    """ترابور آزمایشی: همه فراخوانی‌ها ثبت می‌شوند؛ رفتار قابل برنامه‌ریزی."""

    def __init__(self):
        self.sent: list[dict] = []          # پیام‌های ارسالی
        self.next_msg_id = 1000
        self.fail_next = 0                  # تعداد شکست مصنوعی بعدی
        self.dice_value = 4
        self.member_status = "member"
        self.pre_checkout_ok = True

    def _fail(self) -> bool:
        if self.fail_next > 0:
            self.fail_next -= 1
            raise ConnectionError("شبیه‌سازی خطای شبکه تلگرام")
        return False

    def texts(self, chat: str | None = None) -> list[str]:
        return [m["text"] for m in self.sent
                if "text" in m and (chat is None or m.get("chat") == chat)]

    async def send_message(self, chat, text, buttons=None, photo=None,
                           silent=False) -> int:
        self._fail()
        self.next_msg_id += 1
        self.sent.append({"op": "send", "chat": str(chat), "text": text,
                          "buttons": [dict(b) for b in (buttons or [])],
                          "photo": photo, "silent": silent,
                          "msg_id": self.next_msg_id})
        return self.next_msg_id

    async def edit_message_text(self, chat, msg_id, text, buttons=None) -> bool:
        self._fail()
        self.sent.append({"op": "edit", "chat": str(chat), "msg_id": msg_id,
                          "text": text, "buttons": [dict(b) for b in (buttons or [])]})
        return True

    async def delete_message(self, chat, msg_id) -> bool:
        self._fail()
        self.sent.append({"op": "delete", "chat": str(chat), "msg_id": msg_id})
        return True

    async def answer_callback(self, cb_id, text=None, show_alert=False) -> None:
        self.sent.append({"op": "answer_callback", "cb_id": cb_id,
                          "text": text, "show_alert": show_alert})

    async def send_dice(self, chat, emoji="🎲") -> int:
        self._fail()
        self.next_msg_id += 1
        self.sent.append({"op": "dice", "chat": str(chat), "emoji": emoji,
                          "value": self.dice_value, "msg_id": self.next_msg_id})
        return self.dice_value

    async def send_invoice(self, chat, title, stars, payload="") -> int:
        self._fail()
        self.next_msg_id += 1
        self.sent.append({"op": "invoice", "chat": str(chat), "title": title,
                          "stars": stars, "payload": payload,
                          "msg_id": self.next_msg_id})
        return self.next_msg_id

    async def answer_pre_checkout(self, pre_id, ok=True, error=None) -> None:
        self.sent.append({"op": "pre_checkout", "pre_id": pre_id, "ok": ok,
                          "error": error})

    async def get_chat_member(self, chat, uid) -> str:
        return self.member_status


class HttpTelegramTransport:
    """ترابور واقعی — توکن فقط از بیرون تزریق می‌شود (گاوصندوق فاز ۶)."""

    def __init__(self, token: str, http=None, api="https://api.telegram.org"):
        self.token = token
        self.api = api.rstrip("/")
        self._http = http

    async def _call(self, method: str, **params) -> dict:
        import json as _json
        from .httpio import SafeHttpClient
        client = self._http or SafeHttpClient(allow_private_hosts=False)
        url = f"{self.api}/bot{self.token}/{method}"
        res = await client.request("post", url, json_body=params)
        try:
            return _json.loads(res.body or "{}")
        except ValueError:
            return {"ok": False, "description": "پاسخ نامعتبر"}

    async def send_message(self, chat, text, buttons=None, photo=None,
                           silent=False) -> int:
        p = {"chat_id": chat, "text": text}
        if silent:
            p["disable_notification"] = True
        if buttons:
            p["reply_markup"] = {"inline_keyboard": _kb(buttons)}
        r = await self._call("sendMessage" if not photo else "sendPhoto",
                             **({"photo": photo, "caption": text} if photo else p))
        return int(((r.get("result") or {}).get("message_id") or 0))

    async def edit_message_text(self, chat, msg_id, text, buttons=None) -> bool:
        p = {"chat_id": chat, "message_id": msg_id, "text": text}
        if buttons:
            p["reply_markup"] = {"inline_keyboard": _kb(buttons)}
        r = await self._call("editMessageText", **p)
        return bool(r.get("ok"))

    async def delete_message(self, chat, msg_id) -> bool:
        return bool((await self._call("deleteMessage", chat_id=chat,
                                      message_id=msg_id)).get("ok"))

    async def answer_callback(self, cb_id, text=None, show_alert=False) -> None:
        await self._call("answerCallbackQuery", callback_query_id=cb_id,
                         text=text, show_alert=show_alert)

    async def send_dice(self, chat, emoji="🎲") -> int:
        r = await self._call("sendDice", chat_id=chat, emoji=emoji)
        return int(((r.get("result") or {}).get("dice") or {}).get("value") or 0)

    async def send_invoice(self, chat, title, stars, payload="") -> int:
        r = await self._call("sendInvoice", chat_id=chat, title=title,
                             description=title, payload=payload,
                             currency="XTR", prices=[{"label": title,
                                                      "amount": stars}])
        return int(((r.get("result") or {}).get("message_id") or 0))

    async def answer_pre_checkout(self, pre_id, ok=True, error=None) -> None:
        await self._call("answerPreCheckoutQuery", pre_checkout_query_id=pre_id,
                         ok=ok, error_message=error)

    async def get_chat_member(self, chat, uid) -> str:
        r = await self._call("getChatMember", chat_id=chat, user_id=uid)
        return str(((r.get("result") or {}).get("status") or "left"))


def _kb(buttons: list) -> list:
    """فهرست تخت دکمه‌ها → ردیف‌های کیبورد درخط (۶×۳)."""
    rows: dict[int, list] = {}
    for b in buttons:
        try:
            _, r, c = str(b.get("id", "")).split("_")
            rows.setdefault(int(r), []).append(
                {"text": b.get("label", ""),
                 **({"url": b["url"]} if b.get("kind") == "url" else
                    {"callback_data": b.get("id", "")})})
        except (ValueError, KeyError):
            continue
    return [rows[k] for k in sorted(rows)]
