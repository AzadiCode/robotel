# -*- coding: utf-8 -*-
"""engine2/demo.py — نمایش یکپارچه موتور جریان (بدون سرور، بدون AI)

اجرا:  python3 -m engine2.demo

سه جریان کوچک ساخته می‌شود: خوش‌آمدگویی شرطی، فرم ثبت‌نام و خرید
ستاره‌ای با عملیات حساس — همه روی FakeTransport و SQLite در حافظه.
"""
import asyncio

from engine2 import FakeTransport, UniversalEngine


def build_doc() -> dict:
    return {
        "pdm": 2, "id": "demo", "owner": 1,
        "meta": {"name": "دموی موتور", "payments": True, "source": "manual"},
        "bot": {
            "runtime": {"start": "hello", "fallback": "hello",
                        "commands": {"form": "form_start",
                                     "buy": "offer"}},
            "publish": {"active": True, "username": "demo_bot"},
        },
        "settings": {"desk": {"staff": ["77"]}},
        "events": [{"id": "bd_hi", "event": "tg.message.text",
                    "match": {"on": "contains", "words": ["سلام"]},
                    "workflow": "wf_main", "priority": 50, "cooldown": 0,
                    "scope": "any", "enabled": True}],
        "workflows": [
            {"id": "wf_main", "title": "جریان اصلی", "entry": "hello",
             "nodes": {
                 "hello": {
                     "id": "hello", "type": "ui.message", "title": "خوش‌آمد",
                     "note": "", "frame": "", "on_entry": [],
                     "settings": {"text": "سلام {name}! /form برای ثبت‌نام، "
                                          "/buy برای خرید."},
                     "outputs": [], "next": None, "on_error": {}},
                 "form_start": {
                     "id": "form_start", "type": "flow.form", "title": "فرم",
                     "note": "", "frame": "", "on_entry": [],
                     "settings": {
                         "text": "فرم ثبت‌نام:",
                         "done": "ثبت شد. ممنون {fname}!",
                         "fields": [
                             {"q": "نام؟", "save": "fname", "type": "text"},
                             {"q": "سن؟", "save": "age", "type": "number"}]},
                     "outputs": [], "next": None, "on_error": {}},
                 "offer": {
                     "id": "offer", "type": "ui.message", "title": "فروش",
                     "note": "", "frame": "", "on_entry": [],
                     "settings": {"text": "خرید ۵۰ ستاره؟"},
                     "outputs": [{
                         "id": "btn_0_0", "mode": "user", "kind": "pay",
                         "label": "پرداخت ۵۰ ⭐",
                         "pay": {"stars": 50, "goto": "paid"},
                         "ops": [{"op": "db_add", "table": "sales",
                                  "data": {"charge": "{event.charge}",
                                           "amount": "{event.amount}"}}]}],
                     "next": None, "on_error": {}},
                 "paid": {
                     "id": "paid", "type": "ui.message", "title": "پرداخت شد",
                     "note": "", "frame": "", "on_entry": [],
                     "settings": {"text": "پرداخت {event.amount} ستاره ثبت شد!"},
                     "outputs": [], "next": None, "on_error": {}},
             }},
        ],
        "data": {
            "vars": {"fname": "", "age": ""},
            "globals": {},
            "tables": [{"name": "sales", "title": "فروش", "scope": "user",
                        "fields": [{"name": "charge", "type": "text",
                                    "required": True},
                                   {"name": "amount", "type": "number",
                                    "required": True}],
                        "perms": {"read": "owner", "write": "user"},
                        "schema_version": 1}],
        },
        "exec": {"error_policy": "stop"},
    }


def upd(i, text):
    return {"update_id": i, "message": {
        "message_id": i, "text": text,
        "chat": {"id": 101, "type": "private"},
        "from": {"id": 11, "first_name": "آزاده", "username": "azadeh",
                 "language_code": "fa"}}}


async def main():
    eng = UniversalEngine(db=":memory:", transport=FakeTransport())
    rep = eng.load_project(build_doc())
    print("۱) اعتبارسنجی PDM 2:", "معتبر" if rep["ok"] else rep["issues"])

    r = await eng.dispatch(upd(1, "/start"), bot="demo")
    r = await eng.dispatch(upd(2, "/form"), bot="demo")
    await eng.dispatch(upd(3, "مریم"), bot="demo")
    await eng.dispatch(upd(4, "سی"), bot="demo")        # نامعتبر → دوباره
    await eng.dispatch(upd(5, "۳۰"), bot="demo")
    r = await eng.dispatch(upd(6, "/buy"), bot="demo")
    await eng.dispatch({"update_id": 7, "callback_query": {
        "id": "cb1", "data": "btn_0_0",
        "message": {"message_id": 9, "chat": {"id": 101, "type": "private"}},
        "from": {"id": 11}}}, bot="demo")
    await eng.dispatch({"update_id": 8, "successful_payment": {
        "telegram_payment_charge_id": "ch_demo_1", "total_amount": 50},
        "message": {"chat": {"id": 101, "type": "private"},
                    "from": {"id": 11}}}, bot="demo")
    # پرداخت تکراری همان charge → رد (idempotivity)
    await eng.dispatch({"update_id": 9, "successful_payment": {
        "telegram_payment_charge_id": "ch_demo_1", "total_amount": 50},
        "message": {"chat": {"id": 101, "type": "private"},
                    "from": {"id": 11}}}, bot="demo")

    print("۲) پیام‌های ارسال‌شده:")
    for m in eng.transport.sent:
        if "text" in m:
            print(f"   [{m.get('op', 'send')}] {m['text']}")
    print("۳) ردیف‌های حساس جدول فروش (باید ۱ باشد):",
          len(eng.store.rec_rows("demo", "sales", "11")))
    print("۴) سنجه‌ها:", dict(eng.metrics_snapshot()))
    print("۵) وضعیت اجرای خرید:", eng.run_view(r.run_id)["status"])


if __name__ == "__main__":
    asyncio.run(main())
