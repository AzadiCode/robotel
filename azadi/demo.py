# -*- coding: utf-8 -*-
"""azadi/demo.py — دموی اجرایی شرط پایان فاز ۵

یک ربات کامل فقط از ماژول‌های واقعی: فرم ثبت‌نام + دیتابیس + غنی‌سازی
API + پرداخت Stars + پنل مدیریت کاربران مالک — روی موتور واقعی و بدون
هیچ شبکه واقعی (ترابور آزمایشی + API محلی).

اجرا:  python3 -m azadi.demo
"""
from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import azadi
from engine2 import SafeHttpClient, UniversalEngine
from azadi.telegram import FakeTelegramTransport


class _ScoreAPI(BaseHTTPRequestHandler):
    def do_GET(self):                            # noqa: N802
        score = 700 + (len(self.path) % 5) * 13
        body = json.dumps({"score": score}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def build_doc(api_port: int) -> dict:
    """ربات فروشگاه — همه اجزا از ماژول‌های واقعی رجیستری."""
    doc = {
        "pdm": 2, "id": "shop", "owner": 1,
        "meta": {"name": "فروشگاه آزادی", "payments": True,
                 "source": "manual", "created": 0, "updated": 0},
        "bot": {"runtime": {"start": "n1", "fallback": None,
                            "commands": {"panel": "panel"},
                            "allowed_updates": ["message", "callback_query"]},
                "publish": {"active": True, "username": "azadi_shop"}},
        "settings": {"desk": {"staff": [], "closed": "", "reply_btn": ""}},
        "events": [],
        "data": {
            "vars": {k: "" for k in (
                "member_name", "phone", "city", "birth", "photo",
                "api_score", "order_id", "sub_ok",
                "adm_count", "adm_total", "adm_pages", "adm_n",
                "adm_member_name", "adm_phone", "adm_city", "adm_birth",
                "adm_vip_until", "adm_photo", "adm_blocked", "adm_credit")},
            "globals": {},
            "tables": [{"name": "members",
                        "perms": {"read": "staff", "write": "user"},
                        "fields": [
                            {"name": "member_name", "type": "text",
                             "required": True},
                            {"name": "phone", "type": "phone"},
                            {"name": "city", "type": "select",
                             "options": ("تهران", "اصفهان", "شیراز")},
                            {"name": "birth", "type": "date"},
                            {"name": "photo", "type": "text"},
                            {"name": "vip_until", "type": "date"},
                            {"name": "blocked", "type": "bool",
                             "default": "0"},
                            {"name": "credit", "type": "number",
                             "default": "0"}]}],
            "relations": []},
        "exec": {"error_policy": "stop"},
        "version": {"pdm": 2, "n": 1, "history": []},
    }
    doc["workflows"] = [{"id": "wf_main", "title": "فروشگاه",
                         "entry": "n1", "nodes": {}}]
    n = doc["workflows"][0]["nodes"]

    def node(nid, type_, settings, **kw):
        n.update({nid: {"id": nid, "type": type_, "title": nid, "note": "",
                        "frame": "", "on_entry": [], "settings": settings,
                        "outputs": kw.get("outputs", []),
                        "next": kw.get("next"), "on_error": {}}})

    # جریان ثبت‌نام: فرم → API → پیشنهاد → پرداخت → اشتراک
    node("n1", "form.builder", {
        "text": "به فروشگاه آزادی خوش آمدی! ثبت‌نام ۵ سؤالی:",
        "save_table": "members",
        "fields": [
            {"q": "نام و نام‌خانوادگی؟", "type": "text", "save": "member_name"},
            {"q": "شماره تلفن؟", "type": "phone", "save": "phone"},
            {"q": "شهر؟", "type": "select", "save": "city",
             "options": "تهران|اصفهان|شیراز"},
            {"q": "تاریخ تولد؟", "type": "date", "save": "birth"},
            {"q": "عکس پروفایل (یا «رها»)", "type": "photo", "save": "photo",
             "skip": "رها"}]}, next="enrich")
    node("enrich", "integ.request", {
        "method": "get",
        "url": f"http://127.0.0.1:{api_port}/score?name={{member_name}}",
        "pick": "score", "var": "api_score", "retries": 1}, next="offer")
    node("offer", "ui.message", {
        "text": "امتیاز اعتباری تو: {api_score}\n"
                "برای اشتراک ویژه (۵۰ ستاره) دکمه زیر را بزن:"},
        outputs=[{"id": "btn_0_0", "mode": "user", "kind": "goto",
                  "label": "💎 خرید اشتراک ویژه", "target": "charge"}])
    node("charge", "pay.charge", {
        "title": "اشتراک ویژه", "amount": "50", "gateway": "stars",
        "var": "order_id",
        "notify_text": "🎉 اشتراک ویژه فعال شد. سپاس!"},
        outputs=[{"id": "on_result", "mode": "auto", "kind": "goto",
                  "goto": "grant"},
                 {"id": "on_timeout", "mode": "auto", "kind": "goto",
                  "goto": "timeout_msg"}])
    node("grant", "data.op", {
        "text": "انجام شد", "ops": [
            {"op": "data.upsert", "table": "members",
             "keys": "member_name",
             "data": "member_name={member_name},vip_until=1405/12/29",
             "var": "sub_ok"},
            {"op": "sub.grant", "plan": "vip", "days": "30"}]}, next="thanks")
    node("thanks", "ui.message", {
        "text": "همه‌چیز آماده است {member_name}! 🌟"})
    node("timeout_msg", "ui.message", {"text": "مهلت پرداخت تمام شد."})

    # پنل مالک: پرس‌وجوی اعضا + مسدودسازی
    node("panel", "data.query", {
        "table": "members", "var": "adm", "scope": "all",
        "sort_by": "member_name", "sort_dir": "asc", "page": 1, "size": 10},
        outputs=[{"id": "has", "mode": "auto", "kind": "goto",
                  "when": {"var": "adm_count", "op": ">", "value": "0"},
                  "goto": "panel_show"}], next="panel_empty")
    node("panel_empty", "ui.message", {"text": "هنوز عضوی ثبت‌نام نکرده."})
    node("panel_show", "ui.message", {
        "text": "👤 {adm_member_name} — {adm_phone} ({adm_city})\n"
                "اعضا: {adm_count}"},
        outputs=[{"id": "btn_0_0", "mode": "user", "kind": "goto",
                  "label": "⛔ مسدودکردن این عضو", "target": "do_ban"}])
    node("do_ban", "data.op", {
        "text": "انجام شد", "ops": [
            {"op": "data.upsert", "table": "members", "keys": "member_name",
             "scope": "all",
             "data": "member_name={adm_member_name},blocked=1"},
            {"op": "tg.ban", "uid": "77", "chat": "-100",
             "until": "60"}]}, next="after_ban")
    node("after_ban", "ui.message", {"text": "عضو مسدود شد."})
    return doc


def ev(eng, type_="tg.start", uid=11, chat=101, text="", payload=None):
    from engine2.events import EventPacket
    ev._ctr[0] += 1
    return EventPacket(
        type=type_, bot="shop", chat=str(chat), uid=str(uid),
        chat_type="private",
        user={"id": uid, "first_name": "کاربر", "username": "u",
              "language_code": "fa"},
        payload={"text": text, **(payload or {})},
        update_id=900000 + ev._ctr[0],
        auth={"verified": True, "method": "secret"})


ev._ctr = [900000]


async def main() -> None:
    # API محلی امتیاز
    srv = HTTPServer(("127.0.0.1", 0), _ScoreAPI)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    eng = UniversalEngine(db=":memory:", transport=FakeTelegramTransport(),
                          http=SafeHttpClient(allow_private_hosts=True,
                                              timeout_s=3))
    azadi.install(eng, secret="demo-secret")
    doc = build_doc(port)
    rep = eng.load_project(doc)
    assert rep["ok"], rep["issues"]
    print("① ربات بارگذاری شد — همه نودها از رجیستری مرکزی:")
    from engine2.contracts import REGISTRY as E2
    print("   انواع نود:", sorted({n["type"] for w in doc["workflows"]
                                    for n in w["nodes"].values()}))

    # ── کاربر: ثبت‌نام کامل ──
    print("② کاربر ۱۱ ثبت‌نام می‌کند…")
    await eng.dispatch(ev(eng))
    for t in ("آزاده کریمی", "09121234567"):
        await eng.dispatch(ev(eng, "tg.message.text", text=t))
    q = [m for m in eng.transport.sent if "شهر" in str(m.get("text", ""))][-1]
    await eng.dispatch(ev(eng, "tg.callback",
                          payload={"data": q["buttons"][0]["id"], "cb_id": "c"}))
    await eng.dispatch(ev(eng, "tg.message.text", text="1375/03/21"))
    await eng.dispatch(ev(eng, "tg.message.media",
                          payload={"kind": "photo", "text": "",
                                   "file_id": "AgACPhoto"}))
    from azadi.data_engine import _Ctx
    rows = eng.m5.data.query(_Ctx(bot="shop", uid="11"), doc, "members", {})
    print("   دیتابیس:", rows["rows"][0]["d"]["member_name"],
          "| شهر:", rows["rows"][0]["d"]["city"],
          "| تولد:", rows["rows"][0]["d"]["birth"])
    print("   API: امتیاز =", eng.store.uget("shop", "11", "api_score"))

    # ── پرداخت ──
    print("③ خرید اشتراک…")
    await eng.dispatch(ev(eng, "tg.callback",
                          payload={"data": "btn_0_0", "cb_id": "buy"}))
    order_id = eng.store.uget("shop", "11", "order_id")
    await eng.dispatch(ev(eng, "tg.payment.ok",
                          payload={"charge": "chg_demo", "amount": 50,
                                   "currency": "XTR",
                                   "invoice_payload": order_id}))
    order = eng.m5.pay.get_order(order_id)
    print("   سفارش:", order_id, "→", order["status"],
          "| تراکنش‌ها:", [t["kind"] for t in eng.m5.pay.txns_of("shop",
                                                                 order_id)])

    # ── پنل مالک ──
    print("④ مالک /panel می‌زند…")
    await eng.dispatch(ev(eng, "tg.command", uid=1, chat=103,
                          payload={"text": "/panel", "command": "panel"}))
    print("   پیام پنل:", [t for t in eng.transport.texts()
                           if "اعضا:" in t][-1][:60])
    await eng.dispatch(ev(eng, "tg.callback", uid=1, chat=103,
                          payload={"data": "btn_0_0", "cb_id": "ban"}))
    print("   tg.ban اجرا شد:", bool(eng.transport.calls_of("banChatMember")))

    print("\n✅ شرط پایان فاز ۵ برقرار: فرم + دیتابیس + مدیریت کاربران + "
          "API + پرداخت — همه از ترکیب ماژول‌های واقعی.")
    srv.shutdown()
    eng.store.close()


if __name__ == "__main__":
    asyncio.run(main())
