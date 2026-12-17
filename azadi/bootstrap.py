# -*- coding: utf-8 -*-
"""azadi/bootstrap.py — نصب سیستم فاز ۵ روی موتور engine2

نقش این فایل: تنها نقطه اتصال. همه ماژول‌ها (تلگرام، داده، فرم،
یکپارچه‌سازی، پرداخت، استفاده مجدد) اینجا و «فقط اینجا» به موتور
سیم می‌شوند؛ خودِ engine2 فقط سه نقطه گسترش خنثی دارد که در فاز ۵
اضافه شدند (MODULE_BEHAVIORS / MODULE_OPS / MODULE_WAITS).

ترتیب ثبت رجیستری = ترتیب وابستگی‌ها (هر ورودی پس از وابستگی‌هایش).

بوت‌چک (§۹.۱ فاز ۲): هر ورودی رجیستری باید سناریوی پذیرش سبز داشته
باشد — boot_check همه سناریوها را روی موتور واقعی اجرا می‌کند.
"""
from __future__ import annotations

import asyncio
import json

from engine2 import contracts
from engine2.contracts import Field, NodeSpec, OpSpec, register, register_op
from engine2.events import EventPacket
from engine2.httpio import SafeHttpClient

from . import data_ops, forms, integration, payments, reusable, telegram
from ._db import ensure_db
from .data_engine import DataEngine
from .integration import IntegrationEngine
from .payments import PaymentEngine
from .registry import (REGISTRY, ModuleDecl, FieldSchema, Registry,
                       register_scenario)
from .reusable import BlueprintStore, reusable_module
from .vault import Vault

__all__ = ["install", "M5", "boot_check", "validate_project",
           "load_project", "scenarios_meta"]

BUILD = "2.0.0"
_POPULATED = False


# ═══════════════════════ زمینه فاز ۵ ═══════════════════════
class M5:
    """زمینه خدمات فاز ۵ — روی engine به‌صورت engine.m5 نصب می‌شود."""

    def __init__(self, engine, secret: str | None = None):
        ensure_db(engine.store)
        self.engine = engine
        self.vault = Vault(engine.store, secret=secret)
        self.data = DataEngine(engine.store)
        self.integ = IntegrationEngine(engine, self.vault)
        self.pay = PaymentEngine(engine, self.vault)
        self.blueprints = BlueprintStore(engine.store)

    @property
    def registry(self) -> Registry:
        return REGISTRY


# ═══════════════════════ نصب روی موتور ═══════════════════════
def install(engine, secret: str | None = None) -> M5:
    """نصب کامل سیستم ماژول‌ها روی یک UniversalEngine (یدک‌شونده)."""
    _populate_registry()
    m5 = M5(engine, secret=secret)
    engine.m5 = m5

    # ── سیم‌کسی نقاط گسترش engine2 (تنها مصرف‌کننده‌ی آن‌ها) ──
    from engine2 import nodes as e2_nodes
    from engine2 import ops as e2_ops

    for decl in REGISTRY.all("node"):
        e2_nodes.MODULE_BEHAVIORS[decl.engine_key or decl.id] = decl.executor
    for decl in REGISTRY.all("op"):
        e2_ops.MODULE_OPS[decl.engine_key or decl.id] = decl.executor
    e2_nodes.MODULE_WAITS["formx"] = forms.feed_formx
    e2_nodes.MODULE_WAITS["payx"] = payments.feed_payx
    # در حالت آزمایشی هم ترابور کامل ماژول‌ها در دسترس است
    engine._recorder_factory = telegram.FakeTelegramTransport
    return m5


def _populate_registry() -> None:
    """ثبت همه اظهارنامه‌ها در رجیستری مرکزی — یک‌بار در هر فرایند."""
    global _POPULATED
    if _POPULATED:
        return
    _POPULATED = True

    # سناریوهای پذیرش پیش از ثبت‌ها فعال می‌شوند (ثبتِ هر اظهارنامه
    # باید بتواند سناریوی خود را در SCENARIOS پیدا کند)
    _register_scenarios()

    def put(decl: ModuleDecl):
        REGISTRY.register(decl, replace=True)

    # ۱) کانکتور تلگرام (پیش‌نیاز همه ماژول‌های تلگرام)
    put(_telegram_connector())
    # ۲) موتور داده
    for d in data_ops.data_modules():
        put(d)
    # ۳) ماژول‌های پایه تلگرام (۱۸ قابلیت)
    for d in telegram.build_modules():
        put(d)
    # ۴) انواع فیلد فرم
    for d in _form_field_decls():
        put(d)
    # ۵) فرم‌ساز
    put(forms.form_builder_module())
    # ۶) یکپارچه‌سازی
    for d in integration.integ_modules():
        put(d)
    # ۷) پرداخت
    for d in payments.payment_modules():
        put(d)
    # ۸) استفاده مجدد
    put(reusable_module())

    # ── ثبت انواع نود در رجیستری قراردادی engine2 (NC-1) ──
    register(NodeSpec(
        id="form.builder", version="2.1.0", title="فرم‌ساز", category="flow",
        desc="فرم ترکیبی ۱۰ نوع فیلد + شرطی + ذخیره در جدول",
        ports={"auto": False, "user": False, "next": "پس از تکمیل فرم",
               "implicit": ["on_submit", "on_timeout", "on_error"]},
        schema=(
            Field("text", "متن آغازین", "textarea", max=3500),
            Field("fields", "سؤال‌ها", "formfields", req=True),
            Field("save_table", "جدول ذخیره پاسخ", "text", max=32),
            Field("done", "پیام پایان", "textarea", max=3500),
            Field("timeout_min", "انقضا (دقیقه)", "number", default=1440,
                  min=1, max=43200),
            Field("silent", "بدون صدا", "bool", default=False),
        ),
        inputs=("event", "vars"), outputs=("پاسخ‌ها در {save}",),
        prerequisites=("forms",),
        errors=("E_NODE_EXEC", "OP.VALIDATION", "E_WAIT_EXPIRED"),
        idem_class="natural", test="accept:form.builder",
        writes_fn=forms.writes_of_form, compat="pdm2",
    ))
    register(NodeSpec(
        id="integ.request", version="2.1.0", title="درخواست وب کامل",
        category="integration",
        desc="HTTPS با سربرگ/بدنه/احراز هویت گاوصندوقی، تلاش‌مجدد و تجزیه",
        ports={"auto": False, "user": False, "next": "پس از نتیجه",
               "implicit": ["on_result", "on_error"]},
        schema=(
            Field("method", "متد", "select",
                  options=integration.HTTP_METHODS, default="get"),
            Field("url", "نشانی (https)", "url", req=True),
            Field("headers", "سربرگ‌ها", "textarea"),
            Field("query", "پرس‌وجو", "textarea"),
            Field("body_kind", "نوع بدنه", "select",
                  options=("none", "json", "form")),
            Field("body", "بدنه", "textarea", max=350),
            Field("auth", "احراز هویت", "select",
                  options=integration.AUTH_TYPES, default="none"),
            Field("vault_id", "شناسه گاوصندوق", "text", max=64),
            Field("timeout", "مهلت (ثانیه)", "number", default=8, min=1,
                  max=8),
            Field("retries", "تلاش مجدد", "number", default=1, min=0, max=3),
            Field("retry_on", "تلاش مجدد روی", "text", max=60),
            Field("expect", "وضعیت‌های مورد انتظار", "text", max=60),
            Field("pick", "مسیر نتیجه", "text", max=120),
            Field("var", "ذخیره نتیجه در متغیر", "var", req=True),
        ),
        inputs=("vars",), outputs=("{var}", "run.http_status"),
        prerequisites=("external_http",),
        errors=("E_CONN_TIMEOUT", "E_CONN_HOST", "E_OP_RETRY_EXHAUSTED",
                "E_HTTP_QUOTA", "OP.VALIDATION"),
        idem_class="keyed", test="accept:integ.request",
        writes_fn=lambda s, doc: ({str(s["var"])} if s.get("var") else set()),
        v1_keys=("title", "text", "do", "route"), compat="pdm2",
    ))
    register(NodeSpec(
        id="data.query", version="2.1.0", title="پرس‌وجوی جدول",
        category="data",
        desc="جست‌وجو/فیلتر/مرتب‌سازی/صفحه‌بندی + شاخه‌بندی روی نتیجه",
        ports={"auto": True, "user": False, "next": False,
               "implicit": ["on_error"]},
        schema=(
            Field("table", "جدول", "text", req=True, max=32),
            Field("var", "پیشوند متغیرها", "var", req=True),
            Field("scope", "دامنه", "select", options=("own", "all"),
                  default="own"),
            Field("q", "عبارت جست‌وجو", "text", max=120),
            Field("filters", "فیلترها", "whens"),
            Field("sort_by", "مرتب‌سازی بر اساس", "text", max=30,
                  default="n"),
            Field("sort_dir", "جهت", "select", options=("asc", "desc"),
                  default="desc"),
            Field("page", "صفحه", "number", default=1, min=1, max=1000),
            Field("size", "اندازه صفحه", "number", default=10, min=1,
                  max=50),
        ),
        inputs=("vars",), outputs=("{var}_count", "{var}_n"),
        prerequisites=(), errors=("OP.VALIDATION", "E_ACCESS_DENIED"),
        idem_class="pure", test="accept:data.query",
        writes_fn=data_ops.writes_of_query, compat="pdm2",
    ))
    register(NodeSpec(
        id="pay.charge", version="2.1.0", title="دریافت پرداخت",
        category="payment",
        desc="سفارش + پرداخت روی درگاه؛ ادامه پس از تأیید سمت سرور",
        ports={"auto": False, "user": False, "next": False,
               "implicit": ["on_result", "on_timeout", "on_error"]},
        schema=(
            Field("title", "عنوان", "text", req=True, max=100),
            Field("amount", "مبلغ (۱–۱۰٬۰۰۰)", "number", req=True, min=1,
                  max=10000),
            Field("gateway", "درگاه", "select", options=("stars", "sandbox"),
                  default="stars"),
            Field("payload", "بار سفارش", "text", max=200),
            Field("var", "متغیر شناسه سفارش", "var"),
            Field("timeout_min", "انقضا (دقیقه)", "number", default=60,
                  min=1, max=1440),
            Field("notify_text", "متن اعلان نتیجه", "text", max=200),
            Field("merchant_notify", "اعلان بازرگان", "url"),
        ),
        inputs=("event", "vars"), outputs=("{var} شناسه سفارش",),
        prerequisites=("payments",),
        errors=("OP.VALIDATION", "E_NODE_EXEC", "E_WAIT_EXPIRED"),
        idem_class="keyed", test="accept:pay.charge",
        writes_fn=lambda s, doc: ({str(s["var"])} if s.get("var") else set()),
        compat="pdm2",
    ))

    # ── ثبت عملیات در رجیستری جدول ۸ engine2 ──
    for decl in REGISTRY.all("op"):
        register_op(OpSpec(
            name=decl.engine_key or decl.id, v1=decl.engine_key or decl.id,
            params=tuple(f.k for f in decl.input_schema),
            idem=decl.idem_class or "natural",
            role=str((decl.access or {}).get("role") or "user"),
            tg=decl.category == "telegram",
            errors=tuple(e for e in ("E_ACCESS_DENIED", "OP.VALIDATION")
                         if "E_ACCESS_DENIED" in (decl.access or {})),
        ))

    _register_scenarios()


def _telegram_connector() -> ModuleDecl:
    return ModuleDecl(
        id="telegram.api", name="کانکتور تلگرام", kind="connector",
        category="telegram", version="1.0.0",
        description="همه فراخوانی‌های Bot API از این کانکتور می‌گذرند؛ "
                    "توکن فقط از گاوصندوق/مالک — مهلت ۱۵ ثانیه",
        input_schema=(FieldSchema("method", "متد Bot API", "text"),),
        output_schema=(FieldSchema("result", "پاسخ تلگرام"),),
        permissions=("telegram.api",), dependencies=(),
        compatibility="2.0.0",
        validator=lambda s: [], executor=_connector_marker,
        acceptance_tests=("accept:connector.telegram",),
        limits=("توکن از مالک ربات؛ در سند جریان هرگز نمی‌نشیند",
                "۳۰ فراخوانی تلگرام در هر Run (بودجه موتور)"),
        access={"role": "user", "bot_rights": "بسته به متد"},
        engine_key="telegram.api", rate_class="tg",
    )


async def _connector_marker(run, a):
    run.log("op", "کانکتور تلگرام از طریق ماژول‌های tg.* مصرف می‌شود")


def _form_field_decls() -> list[ModuleDecl]:
    """۱۰ نوع فیلد فرم — هر یک اظهارنامه kind=form_field."""
    from .forms import FORM_FIELD_TYPES
    desc = {
        "text": ("متن آزاد", "متن با طول/الگوی اختیاری"),
        "number": ("عدد", "عدد با بازه اختیاری"),
        "email": ("ایمیل", "نشانی ایمیل معتبر"),
        "phone": ("شماره تلفن", "شماره تلفن با ارقام فارسی/لاتین"),
        "photo": ("عکس", "فایل عکس تلگرام (file_id ذخیره می‌شود)"),
        "file": ("فایل", "سند/فایل تلگرام (file_id ذخیره می‌شود)"),
        "select": ("انتخاب تکی", "یک گزینه از فهرست (دکمه/شماره/برچسب)"),
        "multiselect": ("انتخاب چندگانه", "چند گزینه با «،» یا دکمه toggle"),
        "date": ("تاریخ", "شمسی یا میلادی → نرمال به ISO + نمایش فارسی"),
        "confirm": ("تأیید", "بله/خیر (دکمه یا متن)"),
    }
    out = []
    for t in FORM_FIELD_TYPES:
        name, d = desc[t]
        out.append(ModuleDecl(
            id=f"field.{t}", name=name, kind="form_field", category="form",
            version="1.0.0", description=d,
            input_schema=(FieldSchema("q", "متن سؤال", "text", req=True),),
            output_schema=(FieldSchema("{save}", "پاسخ نرمال‌شده"),),
            permissions=("forms",), dependencies=("connector:telegram.api",),
            compatibility="2.0.0",
            validator=lambda s: ([] if str(s.get("q") or "").strip()
                                 else ["متن سؤال الزامی است"]),
            executor=_field_marker,
            acceptance_tests=("accept:form.builder",),
            limits=("≤ ۱۲ گزینه برای انتخاب‌ها",),
            access={"role": "user", "bot_rights": "—"},
            engine_key=f"field.{t}",
        ))
    return out


async def _field_marker(run, a):
    run.log("op", "نوع فیلد فرم — از نود form.builder مصرف می‌شود")


# ═══════════════════════ اعتبارسنجی غنی بارگذاری ═══════════════════════
def validate_project(engine, doc: dict) -> dict:
    """اعتبارسنجی کامل: engine2 + طرح داده DataEngine + تنظیمات ماژول‌ها."""
    report = contracts.validate_project(doc, engine.limits).as_dict()
    issues = list(report.get("issues") or [])
    # طرح جداول (unique/ref/relations) — موتور داده
    issues.extend(_data_issues(engine, doc))
    # تنظیمات نودهای ماژولی — validator اظهارنامه MC-1
    for wf in doc.get("workflows") or []:
        for nid, node in (wf.get("nodes") or {}).items():
            decl = REGISTRY.try_get("node", node.get("type") or "")
            if decl is None:
                continue
            for err in (decl.validator(node.get("settings") or {}) or []):
                issues.append({
                    "code": "NODE.SETTING_INVALID", "severity": "error",
                    "msg": f"{nid}: {err}", "node": nid,
                    "path": f"workflows.{wf.get('id')}.nodes.{nid}"})
    report["issues"] = issues
    report["ok"] = not any(i.get("severity") == "error" for i in issues)
    return report


def _data_issues(engine, doc: dict) -> list[dict]:
    try:
        return DataEngine(engine.store).validate_schema(doc)
    except Exception:                                      # noqa: BLE001
        return []


def load_project(engine, doc: dict) -> dict:
    """اعتبارسنجی غنی + ذخیره — مسیر پیشنهادی استودیو/API."""
    report = validate_project(engine, doc)
    if report["ok"]:
        engine.load_project(doc)
    return report


# ═══════════════════════ سناریوهای پذیرش بوت ═══════════════════════
def _op_doc(op_id: str, args: dict, *, owner: int = 1, vars_: dict | None = None,
            tables: list | None = None, meta: dict | None = None) -> dict:
    """سند کمکی سناریو: یک نود data.op با یک عملیات ماژولی."""
    return {
        "pdm": 2, "id": "b_scn", "owner": owner,
        "meta": {"name": "سناریو", "payments": True,
                 "source": "manual", "created": 0, "updated": 0},
        "bot": {"runtime": {"start": "n1", "fallback": None, "commands": {},
                            "allowed_updates": ["message"]},
                "publish": {"active": True, "username": "scn_bot"}},
        "settings": {"desk": {"staff": [], "closed": "", "reply_btn": ""}},
        "events": [],
        "workflows": [{"id": "wf_main", "title": "اصلی", "entry": "n1",
                       "nodes": {
                           "n1": {"id": "n1", "type": "data.op",
                                  "title": "اجرا", "note": "", "frame": "",
                                  "on_entry": [], "next": None,
                                  "settings": {"ops": [{"op": op_id,
                                                        **args}]},
                                  "outputs": [], "on_error": {}}}}],
        "data": {"vars": vars_ or {}, "globals": {}, "tables": tables or [],
                 "relations": []},
        "exec": {"error_policy": "stop"},
        "version": {"pdm": 2, "n": 1, "history": []},
    }


def _ev(**kw) -> EventPacket:
    kw.setdefault("type", "tg.start")
    kw.setdefault("bot", "b_scn")
    kw.setdefault("chat", "101")
    kw.setdefault("uid", "11")
    return EventPacket(
        type=kw["type"], bot=kw["bot"], chat=kw["chat"], uid=kw["uid"],
        chat_type=kw.get("chat_type", "private"),
        user={"id": int(kw["uid"]), "first_name": "آزاده",
              "username": "azadeh", "language_code": "fa"},
        payload=kw.get("payload", {"text": kw.get("text", "/start")}),
        update_id=kw.get("update_id"))


_UPD = [1000]


def _upd() -> int:
    """شناسه رویداد یکتا برای هر فراخوانی سناریو (حذف تکراری!)."""
    _UPD[0] += 1
    return _UPD[0]


async def _run_op(engine, doc) -> dict:
    engine.load_project(doc)
    res = await engine.dispatch(_ev(update_id=_upd()))
    row = engine.store.get_run(res.run_id) if res.run_id else None
    return {"res": res, "run": row}


def _tg_scn(op_id, args, expect_api, *, owner=1, vars_=None, ok=True,
            error_code=None):
    """کارخانه سناریو: اجرای عملیات تلگرامی روی موتور واقعی."""
    async def fn(ctx) -> bool:
        engine = ctx["engine"]
        out = await _run_op(engine, _op_doc(op_id, args, owner=owner,
                                            vars_=vars_))
        run = out["run"]
        if error_code:
            return (run is not None and run["status"] == "failed"
                    and (run["state"].get("error") or {}).get("code")
                    == error_code)
        if run is None or run["status"] != ("completed" if ok else "failed"):
            return False
        tr = getattr(engine, "transport", None)
        if expect_api and tr is not None:
            return any(c["method"] == expect_api for c in tr.calls)
        return True
    return fn


def _register_scenarios() -> None:
    """ثبت سناریوی پذیرش هر ورودی — همه روی موتور واقعی اجرا می‌شوند."""
    # ── تلگرام (۲۲) ────────────────────────────────────────
    tg = [
        # (sid, op, args, api, owner, vars_, _)
        # owner=11: کاربر رویداد خودش مالک است (برای عملیات staff/owner)
        ("accept:tg.send_message", "tg.send_message",
         {"text": "سلام از ماژول"}, "sendMessage", 1, None, None),
        ("accept:tg.edit_message", "tg.edit_message",
         {"msg_id": "55", "text": "ویرایش"}, "editMessageText", 1, None, None),
        ("accept:tg.delete_message", "tg.delete_message",
         {"msg_id": "55"}, "deleteMessage", 1, None, None),
        ("accept:tg.send_photo", "tg.send_photo",
         {"photo": "https://example.com/a.jpg"}, "sendPhoto", 1, None, None),
        ("accept:tg.send_document", "tg.send_document",
         {"document": "https://example.com/a.pdf"}, "sendDocument", 1,
         None, None),
        ("accept:tg.send_media", "tg.send_media",
         {"items": "https://a/1.jpg|https://a/2.jpg"}, "sendMediaGroup", 1,
         None, None),
        ("accept:tg.reply_keyboard", "tg.reply_keyboard",
         {"text": "انتخاب کن", "keys": "الف|ب"}, "sendMessage", 1, None, None),
        ("accept:tg.inline_keyboard", "tg.inline_keyboard",
         {"text": "بزن", "items": "برو>yes"}, "sendMessage", 1, None, None),
        ("accept:tg.answer_callback", "tg.answer_callback",
         {"cb_id": "cb1", "text": "ok"}, "answerCallbackQuery", 1, None, None),
        ("accept:tg.forward", "tg.forward",
         {"from_chat": "200", "msg_id": "9"}, "forwardMessage", 1, None, None),
        ("accept:tg.user_info", "tg.user_info", {"uid": "11", "var": "u"},
         "getChat", 1, {"u_id": "", "u_first_name": "", "u_username": ""}, None),
        ("accept:tg.chat_info", "tg.chat_info",
         {"chat": "101", "var": "c", "with_count": "1"}, "getChat", 1,
         {"c_type": "", "c_title": ""}, None),
        ("accept:tg.member_status", "tg.member_status",
         {"chat": "-100", "uid": "5", "var": "st"}, "getChatMember", 1,
         {"st": ""}, None),
        ("accept:tg.member_count", "tg.member_count",
         {"chat": "-100", "var": "cnt"}, "getChatMemberCount", 1,
         {"cnt": ""}, None),
        ("accept:tg.approve_join", "tg.approve_join",
         {"chat": "-100", "uid": "77"}, "approveChatJoinRequest", 11, None, None),
        ("accept:tg.decline_join", "tg.decline_join",
         {"chat": "-100", "uid": "77"}, "declineChatJoinRequest", 11, None, None),
        ("accept:tg.pin", "tg.pin", {"msg_id": "55"}, "pinChatMessage", 11,
         None, None),
        ("accept:tg.restrict", "tg.restrict",
         {"uid": "5", "allow": "send_messages"}, "restrictChatMember", 11,
         None, None),
        ("accept:tg.ban", "tg.ban", {"uid": "5"}, "banChatMember", 11,
         None, None),
        ("accept:tg.unban", "tg.unban", {"uid": "5"}, "unbanChatMember", 11,
         None, None),
        ("accept:tg.promote", "tg.promote",
         {"uid": "5", "rights": "pin_messages"}, "promoteChatMember", 11,
         None, None),
        ("accept:tg.demote", "tg.demote", {"uid": "5"}, "promoteChatMember",
         11, None, None),
    ]
    for sid, op, args, api, owner, vars_, _ in tg:
        register_scenario(sid, _tg_scn(op, args, api, owner=owner,
                                       vars_=vars_))
    # سناریوهای نقش: staff-op با کاربر عادی باید E_ACCESS_DENIED بدهد
    register_scenario("accept:tg.role_guard",
                      _tg_scn("tg.ban", {"uid": "5"}, None, owner=999,
                              error_code="E_ACCESS_DENIED"))

    # ── فرم‌ساز ────────────────────────────────────────────
    async def _scn_form(ctx) -> bool:
        engine = ctx["engine"]
        doc = _op_doc("noop", {}, owner=1)
        doc["workflows"][0]["nodes"]["n1"] = {
            "id": "n1", "type": "form.builder", "title": "فرم", "note": "",
            "frame": "", "on_entry": [], "next": None,
            "settings": {"text": "فرم ثبت‌نام",
                         "fields": [
                             {"q": "نام؟", "type": "text", "save": "fname"},
                             {"q": "سن؟", "type": "number", "save": "age"},
                             {"q": "تاریخ تولد؟", "type": "date",
                              "save": "birth"},
                         ]},
            "outputs": [], "on_error": {}}
        doc["data"]["vars"] = {"fname": "", "age": "", "birth": "",
                               "birth_fa": ""}
        engine.load_project(doc)
        r1 = await engine.dispatch(_ev(update_id=_upd()))
        if r1.action != "started":
            return False
        r2 = await engine.dispatch(_ev(type="tg.message.text",
                                       text="آزاده", update_id=_upd()))
        r3 = await engine.dispatch(_ev(type="tg.message.text",
                                       text="۳۰", update_id=_upd()))
        r4 = await engine.dispatch(_ev(type="tg.message.text",
                                       text="۱۳۷۳/۰۵/۱۲", update_id=_upd()))
        run = engine.store.get_run(r1.run_id)
        return (r4.action == "resumed" and run["status"] == "completed"
                and engine.store.uget("b_scn", "11", "fname") == "آزاده")
    register_scenario("accept:form.builder", _scn_form)

    # ── یکپارچه‌سازی: کانکتور http + وب‌هوک ─────────────────
    async def _scn_http(ctx) -> bool:
        engine = ctx["engine"]
        httpd = _TinyHTTP()
        httpd.start()
        try:
            out = await _run_op(engine, _op_doc(
                "integ.fetch", {"url": httpd.url("/ok"),
                                "pick": "v", "var": "api_val"},
                vars_={"api_val": ""}))
            run = out["run"]
            return (run is not None and run["status"] == "completed"
                    and engine.store.uget("b_scn", "11", "api_val") == "42")
        finally:
            httpd.stop()
    register_scenario("accept:connector.http", _scn_http)
    register_scenario("accept:integ.fetch", _scn_http)

    async def _scn_webhook(ctx) -> bool:
        engine = ctx["engine"]
        integ = engine.m5.integ
        secret = integ.webhook_secret("b_scn")
        body = '{"x": 1}'
        good = integ.verify_webhook("b_scn", body, _hmac(secret, body))
        bad = integ.verify_webhook("b_scn", body, "deadbeef")
        return good and not bad
    register_scenario("accept:connector.webhook", _scn_webhook)

    async def _scn_integ_node(ctx) -> bool:
        engine = ctx["engine"]
        httpd = _TinyHTTP()
        httpd.start()
        try:
            doc = _op_doc("noop", {})
            doc["workflows"][0]["nodes"]["n1"] = {
                "id": "n1", "type": "integ.request", "title": "API",
                "note": "", "frame": "", "on_entry": [], "next": None,
                "settings": {"method": "get", "url": httpd.url("/ok"),
                             "pick": "v", "var": "api_val"},
                "outputs": [], "on_error": {}}
            doc["data"]["vars"] = {"api_val": ""}
            engine.load_project(doc)
            res = await engine.dispatch(_ev(update_id=_upd()))
            run = engine.store.get_run(res.run_id)
            return (res.action == "started" and run["status"] == "completed"
                    and engine.store.uget("b_scn", "11", "api_val") == "42")
        finally:
            httpd.stop()
    register_scenario("accept:integ.request", _scn_integ_node)

    # ── داده ──────────────────────────────────────────────
    async def _scn_data(ctx) -> bool:
        engine = ctx["engine"]
        tables = [{"name": "notes", "fields": [
            {"name": "title", "type": "text", "required": True}]}]
        out = await _run_op(engine, _op_doc(
            "data.upsert", {"table": "notes", "keys": "title",
                            "data": "title=یادداشت اول", "var": "made"},
            tables=tables, vars_={"made": ""}))
        run = out["run"]
        ok1 = run is not None and run["status"] == "completed"
        ok2 = engine.store.rec_count("b_scn", "notes", "11") == 1
        out2 = await _run_op(engine, _op_doc(
            "data.find", {"table": "notes", "var": "f", "q": "یادداشت"},
            tables=tables, vars_={"f_count": "", "f_n": ""}))
        ok3 = (out2["run"] is not None
               and out2["run"]["status"] == "completed")
        return ok1 and ok2 and ok3
    for sid in ("accept:data.engine", "accept:data.find",
                "accept:data.upsert"):
        register_scenario(sid, _scn_data)

    async def _scn_data_query(ctx) -> bool:
        engine = ctx["engine"]
        tables = [{"name": "notes", "fields": [
            {"name": "title", "type": "text"}]}]
        engine.load_project(_op_doc("data.upsert", {
            "table": "notes", "keys": "title", "data": "title=aa"},
            tables=tables, vars_={"made": ""}))
        await engine.dispatch(_ev(update_id=_upd()))
        doc = _op_doc("noop", {})
        doc["workflows"][0]["nodes"]["n1"] = {
            "id": "n1", "type": "data.query", "title": "پرس‌وجو", "note": "",
            "frame": "", "on_entry": [], "next": None,
            "settings": {"table": "notes", "var": "q", "size": "5"},
            "outputs": [], "on_error": {}}
        doc["data"]["vars"] = {"q_count": "", "q_total": "", "q_pages": "",
                               "q_n": "", "q_title": ""}
        doc["data"]["tables"] = tables
        engine.load_project(doc)
        res = await engine.dispatch(_ev(update_id=_upd()))
        run = engine.store.get_run(res.run_id)
        return (res.action == "started" and run["status"] == "completed"
                and engine.store.uget("b_scn", "11", "q_count") == "1")
    register_scenario("accept:data.query", _scn_data_query)

    # ── پرداخت ────────────────────────────────────────────
    async def _scn_pay_stars(ctx) -> bool:
        engine = ctx["engine"]
        m5 = engine.m5
        engine.transport.star_txns = []
        doc = _op_doc("noop", {})
        doc["workflows"][0]["nodes"]["n1"] = {
            "id": "n1", "type": "pay.charge", "title": "پرداخت", "note": "",
            "frame": "", "on_entry": [], "next": None,
            "settings": {"title": "اشتراک ویژه", "amount": "50",
                         "gateway": "stars", "var": "order_id"},
            "outputs": [], "on_error": {}}
        doc["data"]["vars"] = {"order_id": ""}
        engine.load_project(doc)
        r1 = await engine.dispatch(_ev(update_id=_upd()))
        if r1.action != "started":
            return False
        order_id = engine.store.uget("b_scn", "11", "order_id")
        pre = await engine.dispatch(_ev(
            type="tg.payment.pre", update_id=_upd(),
            payload={"pre_id": "pq1", "currency": "XTR", "amount": 50,
                     "payload": order_id}))
        if pre.action != "resumed":
            return False
        engine.transport.star_txns = [
            {"id": "chg_ok1", "charge": "chg_ok1", "amount": 50}]
        ok = await engine.dispatch(_ev(
            type="tg.payment.ok", update_id=_upd(),
            payload={"charge": "chg_ok1", "amount": 50, "currency": "XTR",
                     "invoice_payload": order_id}))
        run = engine.store.get_run(r1.run_id)
        order = m5.pay.get_order(order_id)
        return (ok.action == "resumed" and run["status"] == "completed"
                and order["status"] == "paid"
                and len(m5.pay.txns_of("b_scn", order_id)) == 1)
    register_scenario("accept:gateway.stars", _scn_pay_stars)
    register_scenario("accept:pay.charge", _scn_pay_stars)

    async def _scn_pay_sandbox(ctx) -> bool:
        engine = ctx["engine"]
        m5 = engine.m5
        doc = _op_doc("noop", {})
        doc["workflows"][0]["nodes"]["n1"] = {
            "id": "n1", "type": "pay.charge", "title": "پرداخت", "note": "",
            "frame": "", "on_entry": [], "next": None,
            "settings": {"title": "تست", "amount": "10",
                         "gateway": "sandbox", "var": "order_id"},
            "outputs": [], "on_error": {}}
        doc["data"]["vars"] = {"order_id": ""}
        engine.load_project(doc)
        r1 = await engine.dispatch(_ev(update_id=_upd()))
        order_id = engine.store.uget("b_scn", "11", "order_id")
        pay = m5.pay.store.conn.execute(
            "SELECT * FROM pay_payments WHERE order_id=?",
            (order_id,)).fetchone()
        # callback بدون امضا → هرگز موفق نیست
        bad = await m5.pay.on_sandbox_callback(
            "b_scn", "101", "11",
            {"order_id": order_id, "ref": pay["gateway_ref"],
             "status": "paid"}, "badsig")
        if bad.get("captured"):
            return False
        order = m5.pay.get_order(order_id)
        if order["status"] == "paid":
            return False
        # callback با امضای درست → verify سمت سرور → capture
        secret = m5.pay._sandbox_secret("b_scn")
        sig = _hmac(secret, f"{order_id}{pay['gateway_ref']}paid")
        good = await m5.pay.on_sandbox_callback(
            "b_scn", "101", "11",
            {"order_id": order_id, "ref": pay["gateway_ref"],
             "status": "paid"}, sig)
        order = m5.pay.get_order(order_id)
        return good.get("captured") and order["status"] == "paid"
    register_scenario("accept:gateway.sandbox", _scn_pay_sandbox)

    async def _scn_pay_refund(ctx) -> bool:
        engine = ctx["engine"]
        m5 = engine.m5
        # سفارش ساختگی پرداخت‌شده
        order = m5.pay.create_order("b_scn", "11", "101", "X", 10)
        pay = m5.pay._new_payment(order, "stars", "chg_ref1")
        m5.pay.capture("b_scn", pay, "chg_ref1")
        out = await _run_op(engine, _op_doc(
            "pay.refund", {"order_id": order["order_id"]}, owner=11,
            vars_={"refunded": ""}))
        run = out["run"]
        after = m5.pay.get_order(order["order_id"])
        return (run is not None and run["status"] == "completed"
                and after["status"] == "refunded")
    register_scenario("accept:pay.refund", _scn_pay_refund)

    # ── استفاده مجدد ──────────────────────────────────────
    async def _scn_reusable(ctx) -> bool:
        engine = ctx["engine"]
        m5 = engine.m5
        doc = _op_doc("tg.send_message", {"text": "سلام"}, vars_={})
        m5.blueprints.save(doc, "wf_main", blueprint_id="hello_flow",
                           version="1.0.0")
        target = _op_doc("noop", {}, owner=1)
        chk = m5.blueprints.validate_install(target, "hello_flow",
                                             engine_build=BUILD)
        res = m5.blueprints.install(target, "hello_flow",
                                    engine_build=BUILD)
        ok = chk["ok"] and res["ok"]
        ids = {w["id"] for w in res["doc"]["workflows"]}
        return ok and "wf_main2" in ids
    register_scenario("accept:reusable.assets", _scn_reusable)

    # ── کانکتور تلگرام ────────────────────────────────────
    async def _scn_tg_conn(ctx) -> bool:
        return REGISTRY.try_get("connector", "telegram.api") is not None \
            and len(REGISTRY.all("op", "telegram")) >= 20
    register_scenario("accept:connector.telegram", _scn_tg_conn)


def _hmac(secret: str, body: str) -> str:
    import hashlib
    import hmac as _h
    return _h.new(secret.encode(), body.encode(),
                  hashlib.sha256).hexdigest()


class _TinyHTTP:
    """سرور HTTP محلی برای سناریوهای یکپارچه‌سازی."""

    def __init__(self):
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        self.hits = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self):                       # noqa: N802
                outer.hits.append(self.path)
                if self.path == "/flaky":
                    code = 500 if len(outer.hits) < 2 else 200
                    body = b'{"v": "ok"}'
                elif self.path == "/ok":
                    code, body = 200, b'{"v": "42"}'
                else:
                    code, body = 404, b'{}'
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                try:
                    self.wfile.write(body)
                except BrokenPipeError:
                    pass

            def log_message(self, *a):              # سکوت
                pass

        self._srv = HTTPServer(("127.0.0.1", 0), H)
        self.port = self._srv.server_address[1]
        self._t = threading.Thread(target=self._srv.serve_forever,
                                   daemon=True)

    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    def start(self):
        self._t.start()

    def stop(self):
        self._srv.shutdown()


# ═══════════════════════ بوت‌چک ═══════════════════════
def boot_check() -> dict:
    """اجرای سناریوهای پذیرش همه ورودی‌های رجیستری روی موتور واقعی.

    بوت بدون پذیرش سبز کامل نمی‌شود (§۹.۱ فاز ۲). هر سناریو موتور تازه
    می‌گیرد تا حذف تکراری update_id و وضعیت‌ها بین سناریوها اثر نگذارد.
    از داخل حلقه رویداد هم قابل فراخوانی است (نخ جدا).
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return _boot_check_impl()
    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(_boot_check_impl).result()


def _boot_check_impl() -> dict:
    from engine2 import UniversalEngine
    _populate_registry()                    # رجیستری باید پیش از بوت پر باشد
    boot = REGISTRY.verify_boot()
    results = {"ok": boot["ok"], "entries": boot["entries"],
               "problems": boot["problems"], "scenarios": {},
               "failures": []}
    for sid, fn in scenarios_meta():
        engine = UniversalEngine(
            db=":memory:", transport=telegram.FakeTelegramTransport(),
            http=SafeHttpClient(allow_private_hosts=True, timeout_s=3))
        install(engine)
        try:
            ok = bool(asyncio.run(fn({"engine": engine})))
        except Exception as e:                              # noqa: BLE001
            ok = False
            results["failures"].append(f"{sid}: {e!r}")
        results["scenarios"][sid] = ok
        if not ok and not any(f.startswith(sid + ":") for f in
                              results["failures"]):
            results["failures"].append(sid)
        engine.store.close()
    # همه acceptance_tests پوشش داده شده باشند
    covered = set(results["scenarios"])
    missing = {t for e in REGISTRY.all() for t in e.acceptance_tests
               if t not in covered}
    if missing:
        results["failures"].append(f"سناریو بدون پوشش: {sorted(missing)}")
    results["ok"] = not results["failures"]
    return results


def scenarios_map() -> dict:
    from .registry import SCENARIOS
    return SCENARIOS


def scenarios_meta():
    from .registry import SCENARIOS
    return list(SCENARIOS.items())
