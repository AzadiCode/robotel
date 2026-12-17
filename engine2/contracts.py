# -*- coding: utf-8 -*-
"""engine2/contracts.py — رجیستری قراردادی انواع نود + اعتبارسنجی PDM 2

NC-1 (بخش ۴ فاز ۲): هر نوع نود هنگام ثبت باید اظهارنامه کامل بدهد:
id+version، title+desc، category، inputs، outputs (پورت‌ها)،
settings_schema، validation، prerequisites، errors، compat، execution
(کلاس idempotency) و test (شناسه سناریوی پذیرش — اجباری).

اعتبارسنجی دو لایه دارد (۴.۶): لایه ساخت‌یافته (settings در برابر طرح)
و لایه منطقی (کیفیت گراف). وضعیت هر نود: ok / warn / error.
کدهای مشکل ثابت‌اند (جدول ۹) تا استودیو، گزارش نقص و تست یک زبان
صحبت کنند.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .errors import ErrCode
from .limits import Limits
from .lang import validate_cond, VAR_RE
from .scopes import BUILTINS

NODE_ID_RE = re.compile(r"^[a-z0-9_]{1,30}$")
WF_ID_RE = re.compile(r"^[a-z0-9_]{1,30}$")
PORT_ID_RE = re.compile(r"^(btn_[0-9]_[0-9]|on_[a-z_]{1,20}|[a-z0-9_]{1,20})$")
PORT_KINDS = ("goto", "url", "alert", "pay", "app", "copy", "share", "contact",
              "location", "inline", "return", "body")
# شناسه پورت‌های ضمنی (۴.۴): مسیرشان را موتور رویداد تعیین می‌کند نه شرط
IMPLICIT_PORT_IDS = frozenset({"on_error", "on_result", "on_timeout",
                                "on_submit", "on_resume"})
FIELD_TYPES = ("text", "number", "phone", "email", "photo", "photo_optional")
TABLE_FIELD_TYPES = ("text", "number", "phone", "email", "date", "bool", "select",
                      "ref")            # ref: ارجاع به ردیف جدول دیگر (فاز ۵ — Data Engine)

# انواع شناخته‌شده در نقشه‌راه اما فعال در این فاز نیستند (پیش‌نیاز)
KNOWN_BUT_DISABLED = {
    "ai.chat": "گفتگوی هوشمند در فاز ۵ (موتور AI) فعال می‌شود",
    "game.launch": "مرکز بازی وابسته به ماژول بازی‌ها است (فاز ۵)",
    "gate.join": "گیت عضویت وابسته به کانکتور تلگرام کامل است (فاز ۶)",
}


@dataclass(frozen=True)
class Field:
    """یک فیلد طرح تنظیمات — همان شکل فرم خودکار استودیو."""
    k: str
    label: str
    type: str = "text"
    req: bool = False
    max: int | None = None
    min: float | None = None
    default: object = None
    options: tuple = ()
    help: str = ""


@dataclass(frozen=True)
class NodeSpec:
    """اظهارنامه نوع نود (جدول ۶ سند فاز ۲)."""
    id: str
    version: str
    title: str
    desc: str
    category: str                       # ui|flow|data|logic|integration|gate|ai|game
    ports: dict                         # {auto, user, next: label|False, implicit: [...]}
    schema: tuple                       # فیلدهای تنظیمات
    inputs: tuple                       # زمینه ورودی موردانتظار
    outputs: tuple                      # خروجی‌ها/متغیرهای تولیدی
    prerequisites: tuple                # ماژول/مجوز لازم
    errors: tuple                       # کدهای خطای ممکن
    idem_class: str = "natural"         # pure|natural|keyed|atomic
    test: str = ""                      # شناسه سناریوی پذیرش (اجباری)
    v1_keys: tuple = ()
    compat: str = ""                     # حداقل نسخه موتور لازم
    # نقطه گسترش فاز ۵: استخراج متغیرهای نوشتنی از تنظیمات نودهای ماژولی
    # امضا: writes_fn(settings, doc) -> set[str] — نبود = بدون نوشتن متغیر
    writes_fn: object = None

    def catalog(self) -> dict:
        """مدخل کاتالوگ برای API رجیستری استودیو."""
        return {
            "id": self.id, "version": self.version, "title": self.title,
            "desc": self.desc, "category": self.category, "ports": self.ports,
            "schema": [dict(f.__dict__, options=list(f.options)) for f in self.schema],
            "prerequisites": list(self.prerequisites), "errors": list(self.errors),
            "execution": {"idem_class": self.idem_class, "async": True},
            "test": self.test, "compat": self.compat,
        }


# ═══════════════════════ رجیستری انواع نود ═══════════════════════
REGISTRY: dict[str, NodeSpec] = {}


def register(spec: NodeSpec) -> None:
    """ثبت نوع نود — بدون سناریوی پذیرش، ثبت رد می‌شود (NC-1 ۴.۷)."""
    if not spec.test:
        raise ValueError(f"نوع نود {spec.id} بدون سناریوی پذیرش (فیلد test) قابل ثبت نیست")
    REGISTRY[spec.id] = spec


register(NodeSpec(
    id="ui.message", version="2.0.0", title="پیام", category="ui",
    desc="ارسال، ویرایش و حذف پیام متنی با دکمه‌ها و پیوست‌ها",
    ports={"auto": True, "user": True, "next": False, "implicit": ["on_error"]},
    schema=(
        Field("op", "عملیات", "select", options=("send", "edit", "delete"),
              default="send", help="ارسال (پیش‌فرض)، ویرایش یا حذف پیام قبلی"),
        Field("text", "متن پیام", "textarea", req=True, max=3500,
              help="متغیرها با شکل {نام}؛ مثل «سلام {name}»"),
        Field("photo", "نشانی تصویر (اختیاری)", "url"),
        Field("media", "شناسه رسانه از کتابخانه (اختیاری)", "text", max=64),
        Field("edit_id", "شناسه پیام برای ویرایش", "text", max=32,
              help="مثلاً {run.last_msg_id} — فقط در حالت ویرایش"),
        Field("delete_id", "شناسه پیام برای حذف", "text", max=32,
              help="فقط در حالت حذف"),
        Field("board", "پیوست جدول برترین‌ها (اختیاری)", "board"),
        Field("list", "پیوست فهرست داده (اختیاری)", "listattach"),
    ),
    inputs=("event", "vars"), outputs=("run.last_msg_id",),
    prerequisites=(), errors=("E_RUN_TG_QUOTA", "E_NODE_EXEC"),
    idem_class="natural", test="accept:ui.message",
    v1_keys=("title", "text", "photo", "media", "board", "list", "alt"),
))

register(NodeSpec(
    id="flow.form", version="2.0.0", title="فرم چندسؤالی", category="flow",
    desc="چند سؤال پشت‌سرهم با اعتبارسنجی نوع پاسخ؛ پاسخ‌ها در متغیرها ذخیره می‌شوند",
    ports={"auto": False, "user": False, "next": "پس از تکمیل فرم",
           "implicit": ["on_submit", "on_error"]},
    schema=(
        Field("text", "متن پیش از فرم", "textarea", req=True, max=3500),
        Field("fields", "سؤال‌های فرم", "fields", req=True,
              help="برای هر سؤال مشخص کن پاسخ در کدام متغیر ذخیره شود"),
        Field("done", "پیام پایان (اختیاری)", "textarea", max=3500),
        Field("silent", "بدون صدای اعلان", "bool", default=False),
    ),
    inputs=("event", "vars"), outputs=("فیلدهای ذخیره‌شده",),
    prerequisites=(), errors=("E_NODE_EXEC", "E_RUN_TIMEOUT"),
    idem_class="natural", test="accept:flow.form",
    v1_keys=("title", "text", "fields", "save", "types", "skip", "silent", "done", "next"),
))

register(NodeSpec(
    id="flow.ask", version="2.0.0", title="پرسش آزاد", category="flow",
    desc="منتظر پیام بعدی کاربر بمان و در متغیر ذخیره کن",
    ports={"auto": False, "user": False, "next": "پس از پاسخ کاربر",
           "implicit": ["on_submit", "on_error"]},
    schema=(
        Field("text", "متن پرسش", "textarea", req=True, max=3500),
        Field("save", "ذخیره پاسخ در متغیر (اختیاری)", "var"),
        Field("done", "پیام پایان (اختیاری)", "textarea", max=3500),
        Field("ticket", "حالت تیکت پشتیبانی", "bool", default=False),
        Field("tag", "برچسب تیکت", "text", max=30),
    ),
    inputs=("event", "vars"), outputs=("{save} در صورت تنظیم",),
    prerequisites=(), errors=("E_NODE_EXEC",),
    idem_class="natural", test="accept:flow.ask",
    v1_keys=("title", "text", "ask", "save", "done", "next", "ticket", "tag"),
))

register(NodeSpec(
    id="flow.router", version="2.0.0", title="مسیر شرطی", category="logic",
    desc="بدون پیام، بر اساس شرط شاخه می‌زند (شرط/سوییچ چندمسیری)",
    ports={"auto": True, "user": False, "next": False, "implicit": ["on_error"]},
    schema=(
        Field("text", "متن هنگام عدم تطبیق هیچ شرطی", "textarea", max=3500,
              default="گزینه‌ای برای شما پیدا نشد؛ دوباره تلاش کنید.",
              help="فقط وقتی ارسال می‌شود که هیچ پورت خودکاری برقرار نباشد"),
    ),
    inputs=("event", "vars"), outputs=(),
    prerequisites=(), errors=("E_NODE_EXEC",),
    idem_class="pure", test="accept:flow.router",
    v1_keys=("title", "text", "route"),
))

register(NodeSpec(
    id="flow.wait", version="2.0.0", title="انتظار", category="logic",
    desc="توقف جریان تا رویداد منطبق، الگو یا صرفاً گذشت زمان (تأخیر)",
    ports={"auto": False, "user": False, "next": "پس از رویداد",
           "implicit": ["on_resume", "on_timeout", "on_error"]},
    schema=(
        Field("capture", "نوع انتظار", "select",
              options=("all", "pattern", "none"), default="all",
              help="all: هر پیام کاربر جریان را ادامه می‌دهد؛ pattern: فقط پیام منطبق؛ "
                   "none: هیچ پیامی — صرفاً انتظار زمانی (تأخیر)"),
        Field("pattern", "الگوی انتظار (اختیاری)", "text", max=120),
        Field("timeout", "انقضا (دقیقه)", "number", default=60, min=0.02, max=43200),
    ),
    inputs=("event",), outputs=(),
    prerequisites=(), errors=("E_WAIT_EXPIRED",),
    idem_class="pure", test="accept:flow.wait",
    compat="pdm2",
))

register(NodeSpec(
    id="flow.loop", version="2.0.0", title="حلقه محدود", category="logic",
    desc="تکرار کراندار با سقف سخت ۵۰، شرط توقف و شمارنده run.i",
    ports={"auto": False, "user": False, "next": "پایان حلقه",
           "implicit": ["on_error", "body"]},
    schema=(
        Field("max_iter", "حداکثر تکرار", "number", default=5, min=1, max=50),
        Field("break_when", "توقف وقتی… (اختیاری)", "condition"),
    ),
    inputs=("event", "vars"), outputs=("run.i",),
    prerequisites=(), errors=("E_NODE_EXEC",),
    idem_class="pure", test="accept:flow.loop",
    compat="pdm2",
))

register(NodeSpec(
    id="flow.call", version="2.0.0", title="فراخوانی زیرجریان", category="flow",
    desc="اجرای یک جریان دیگر با آرگومان و بازگشت نتیجه در run.result",
    ports={"auto": False, "user": False, "next": "پس از بازگشت",
           "implicit": ["on_error"]},
    schema=(
        Field("call", "جریان مقصد", "workflow", req=True),
        Field("args", "آرگومان‌ها (اختیاری)", "text", max=200,
              help="مثل: item=قهوه,qty=2 — در {args.item} قابل خواندن"),
    ),
    inputs=("event", "vars"), outputs=("args.*", "run.result (پس از بازگشت)"),
    prerequisites=(), errors=("E_SUBFLOW_DEPTH", "E_NODE_NOT_FOUND"),
    idem_class="pure", test="accept:flow.call",
    compat="pdm2",
))

register(NodeSpec(
    id="flow.return", version="2.0.0", title="بازگشت از زیرجریان", category="flow",
    desc="پایان زیرجریان و بازگشت به جریان والد با مقدار اختیاری",
    ports={"auto": False, "user": False, "next": False, "implicit": []},
    schema=(Field("value", "مقدار بازگشتی (اختیاری)", "text", max=200,
                  help="در {run.result} قابل خواندن است"),),
    inputs=("vars",), outputs=("run.result",),
    prerequisites=(), errors=(), idem_class="pure", test="accept:flow.call",
    compat="pdm2",
))

register(NodeSpec(
    id="flow.error", version="2.0.0", title="مدیریت خطا", category="flow",
    desc="نود مقصد مسیر خطا: پیام عذرخواهی/جبران با دسترسی به {run.error_code}",
    ports={"auto": True, "user": True, "next": False, "implicit": []},
    schema=(
        Field("text", "متن پیام", "textarea", req=True, max=3500,
              help="متغیرهای خطا: {run.error_code} و {run.error_msg}"),
    ),
    inputs=("run.error_code", "run.error_msg"), outputs=("run.last_msg_id",),
    prerequisites=(), errors=("E_RUN_TG_QUOTA",),
    idem_class="natural", test="accept:flow.error",
))

register(NodeSpec(
    id="data.op", version="2.0.0", title="عملیات داده", category="data",
    desc="ذخیره، محاسبه، جدول‌ها و اعلان‌ها بدون خروجی کاربر",
    ports={"auto": True, "user": False, "next": False, "implicit": ["on_error"]},
    schema=(
        Field("text", "متن هنگام عدم تطبیق (سازگاری v1)", "textarea", max=3500,
              default="انجام شد."),
        Field("ops", "عملیات", "ops", req=True, help="به‌ترتیب اجرا می‌شوند"),
    ),
    inputs=("event", "vars"), outputs=(),
    prerequisites=(), errors=("E_NODE_EXEC", "OP.VALIDATION", "E_ACCESS_DENIED"),
    idem_class="mixed", test="accept:data.op",
    v1_keys=("title", "text", "do", "route"),
))

register(NodeSpec(
    id="integ.call", version="2.0.0", title="درخواست وب", category="integration",
    desc="فراخوانی HTTPS برون‌مرزی با مهلت ۸ ثانیه، تلاش‌مجدد یک‌باره و سهمیه روزانه",
    ports={"auto": False, "user": False, "next": "پس از نتیجه",
           "implicit": ["on_result", "on_error"]},
    schema=(
        Field("url", "نشانی درخواست (https)", "url", req=True),
        Field("pick", "مسیر نتیجه در پاسخ (اختیاری)", "text", max=120,
              help="مثل data.0.price — با نقطه جدا می‌شود"),
        Field("var", "ذخیره نتیجه در متغیر", "var", req=True),
        Field("method", "متد", "select", options=("get", "post"), default="get"),
        Field("body", "پارامترهای درخواست (اختیاری)", "text", max=350),
    ),
    inputs=("vars",), outputs=("{var}", "run.http_status"),
    prerequisites=(), errors=("E_CONN_TIMEOUT", "E_CONN_HOST",
                              "E_OP_RETRY_EXHAUSTED", "E_HTTP_QUOTA"),
    idem_class="keyed", test="accept:integ.call",
    v1_keys=("title", "text", "do", "route"),
))


# ═══════════════════════ رجیستری عملیات (جدول ۸) ═══════════════════════
@dataclass(frozen=True)
class OpSpec:
    name: str          # نام v2
    v1: str            # معادل v1
    params: tuple      # پارامترهای کلیدی
    idem: str          # pure | natural | keyed | atomic
    role: str = "user" # نقش لازم: user | staff | owner
    prereq: str | None = None
    tg: bool = False   # فراخوانی تلگرام می‌شمارد
    errors: tuple = ()


OPS: dict[str, OpSpec] = {}
V1_OPS: dict[str, str] = {}


def register_op(spec: OpSpec) -> None:
    OPS[spec.name] = spec
    V1_OPS[spec.v1] = spec.name


for _s in (
    OpSpec("var.set", "set", ("var", "value"), "pure"),
    OpSpec("var.clear", "clear", ("var",), "pure"),
    OpSpec("var.add", "add", ("var", "value"), "natural"),
    OpSpec("var.random", "random", ("var", "value"), "natural"),
    OpSpec("var.pick", "pick", ("var", "value"), "natural"),
    OpSpec("var.calc", "calc", ("var", "value"), "pure"),
    OpSpec("chat.set", "cset", ("var", "value"), "natural"),
    OpSpec("chat.add", "cadd", ("var", "value"), "natural"),
    OpSpec("chat.clear", "cclear", ("var",), "natural"),
    OpSpec("notify.staff", "notify", ("value",), "natural", role="user", tg=True),
    OpSpec("schedule.remind", "remind", ("minutes", "value", "goto", "key"),
           "keyed"),
    OpSpec("game.dice", "dice", ("var", "emoji"), "natural", tg=True,
           prereq="games"),
    OpSpec("game.play", "game_play", ("game",), "natural", tg=True, prereq="games"),
    OpSpec("table.insert", "db_add", ("table", "data"), "natural"),
    OpSpec("table.get", "db_get", ("table", "var"), "pure"),
    OpSpec("table.update", "db_set", ("table", "data"), "natural"),
    OpSpec("table.inc", "db_inc", ("table", "var", "value", "upsert"), "atomic"),
    OpSpec("table.remove", "db_del", ("table",), "natural"),
    OpSpec("table.search", "db_find", ("table", "query", "fields", "limit"), "pure"),
    OpSpec("http.request", "fetch", ("url", "pick", "var"), "keyed"),
    OpSpec("commerce.disc", "disc", ("var", "price"), "atomic", prereq="payments"),
    OpSpec("sub.grant", "sub_add", ("plan", "days", "var"), "keyed", prereq="payments"),
    OpSpec("sub.revoke", "sub_del", ("plan",), "keyed", prereq="payments"),
):
    register_op(_s)


# ═══════════════════════ گزارش اعتبارسنجی ═══════════════════════
@dataclass
class Issue:
    code: ErrCode
    severity: str          # error | warn | info
    msg: str
    node: str | None = None
    path: str = ""

    def as_dict(self) -> dict:
        return {"code": self.code.value, "severity": self.severity,
                "msg": self.msg, "node": self.node, "path": self.path}


@dataclass
class ValidationReport:
    issues: list[Issue] = field(default_factory=list)

    def add(self, code: ErrCode, severity: str, msg: str,
            node: str | None = None, path: str = "") -> None:
        self.issues.append(Issue(code, severity, msg, node, path))

    def error(self, code: ErrCode, msg: str, node=None, path=""):
        self.add(code, "error", msg, node, path)

    def warn(self, code: ErrCode, msg: str, node=None, path=""):
        self.add(code, "warn", msg, node, path)

    @property
    def ok(self) -> bool:
        return not any(i.severity == "error" for i in self.issues)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "error"]

    def per_node(self) -> dict:
        """کش valid برای استودیو (NC-1 ۴.۱): وضعیت هر نود + فهرست مشکل‌ها."""
        out: dict[str, dict] = {}
        for i in self.issues:
            nid = i.node or "__doc__"
            out.setdefault(nid, {"status": "ok", "issues": []})
            if i.severity == "error":
                out[nid]["status"] = "error"
            elif i.severity == "warn" and out[nid]["status"] == "ok":
                out[nid]["status"] = "warn"
            out[nid]["issues"].append(i.as_dict())
        return out

    def as_dict(self) -> dict:
        return {"ok": self.ok,
                "issues": [i.as_dict() for i in self.issues],
                "nodes": self.per_node()}


# ═══════════════════════ اعتبارسنجی سند پروژه ═══════════════════════
def _node_targets(node: dict) -> list[tuple[str, str]]:
    """همه یال‌های خروجی نود: (port_id یا __next/next، مقصد)."""
    out = []
    if node.get("next"):
        out.append(("next", node["next"]))
    for p in node.get("outputs") or []:
        if p.get("mode") == "user" and p.get("kind") == "pay":
            if (p.get("pay") or {}).get("goto"):
                out.append((p["id"], p["pay"]["goto"]))
        elif p.get("mode") == "user" and p.get("target"):
            out.append((p["id"], p["target"]))
        elif p.get("mode") == "auto" and p.get("goto"):
            out.append((p["id"], p["goto"]))
    return out


def validate_project(doc: dict, limits: Limits) -> ValidationReport:
    """اعتبارسنجی کامل PDM 2 — لایه ساخت‌یافته + لایه منطقی گراف."""
    r = ValidationReport()
    if not isinstance(doc, dict):
        r.error(ErrCode.NODE_SETTING_INVALID, "سند پروژه باید یک شیء JSON باشد", path=".")
        return r
    if doc.get("pdm") != 2:
        r.error(ErrCode.NODE_SETTING_INVALID,
                "فیلد pdm باید ۲ باشد (سند PDM 2)", path="pdm")

    workflows = doc.get("workflows") or []
    if not isinstance(workflows, list) or len(workflows) < limits.workflows_min:
        r.error(ErrCode.NODE_SETTING_INVALID, "پروژه حداقل یک جریان لازم دارد",
                path="workflows")
        workflows = []

    nodes_total = sum(len(w.get("nodes") or {}) for w in workflows)
    if nodes_total > limits.nodes_per_project:
        r.error(ErrCode.NODE_LIMIT_EXCEEDED,
                f"سقف نود پروژه ({limits.nodes_per_project}) عبور شد: {nodes_total}",
                path="workflows")

    data = doc.get("data") or {}
    declared = data.get("vars") or {}
    globals_ = data.get("globals") or {}
    tables = {t.get("name"): t for t in (data.get("tables") or [])
              if isinstance(t, dict) and t.get("name")}

    # ── طرح داده ────────────────────────────────────────────
    for scope, src, cap in (("user", declared, limits.user_vars),
                            ("global", globals_, limits.global_vars)):
        names = [k for k in src if isinstance(k, str)]
        if len(names) > cap:
            r.error(ErrCode.NODE_LIMIT_EXCEEDED,
                    f"متغیرهای {scope} بیش از سقف {cap} هستند", path=f"data.{scope}")
        for k in names:
            if not VAR_RE.match(k):
                r.error(ErrCode.NODE_SETTING_INVALID,
                        f"نام متغیر نامعتبر: {k}", path=f"data.{scope}.{k}")
            if k in BUILTINS:
                r.error(ErrCode.NODE_SETTING_INVALID,
                        f"نام توکار قابل اعلان نیست: {k}", path=f"data.{scope}.{k}")
    if len(tables) > 16:
        r.error(ErrCode.NODE_LIMIT_EXCEEDED, "سقف جداول سفارشی (۱۶) عبور شد",
                path="data.tables")
    for name, t in tables.items():
        if not NODE_ID_RE.match(str(name)):
            r.error(ErrCode.NODE_SETTING_INVALID, f"نام جدول نامعتبر: {name}",
                    path=f"data.tables.{name}")
        flds = t.get("fields") or []
        if len(flds) > limits.table_fields:
            r.error(ErrCode.NODE_LIMIT_EXCEEDED,
                    f"جدول {name} بیش از {limits.table_fields} فیلد دارد")
        for f in flds:
            if f.get("type") not in TABLE_FIELD_TYPES:
                r.error(ErrCode.NODE_SETTING_INVALID,
                        f"نوع فیلد {f.get('name')} در جدول {name} نامعتبر است")

    # ── جریان‌ها و نودها ────────────────────────────────────
    wf_ids = set()
    for wf in workflows:
        wid = wf.get("id")
        if not WF_ID_RE.match(str(wid or "")):
            r.error(ErrCode.NODE_SETTING_INVALID, f"شناسه جریان نامعتبر: {wid!r}",
                    path="workflows")
            continue
        wf_ids.add(wid)
        nodes = wf.get("nodes") or {}
        entry = wf.get("entry")
        if not entry or entry not in nodes:
            r.error(ErrCode.NODE_DANGLING_TARGET,
                    f"نقطه ورود جریان {wid} نامعتبر است", path=f"workflows.{wid}.entry")
        for nid, node in nodes.items():
            _validate_node(r, doc, wf, wid, nid, node, declared, globals_,
                           tables, limits)

    # ── نقاط استاندارد runtime ──────────────────────────────
    rt = (doc.get("bot") or {}).get("runtime") or {}
    all_nodes = {}
    for wf in workflows:
        for nid, n in (wf.get("nodes") or {}).items():
            all_nodes[nid] = n
    for key in ("start", "fallback"):
        if rt.get(key) and rt[key] not in all_nodes:
            r.error(ErrCode.NODE_DANGLING_TARGET,
                    f"نقطه {key} به نود ناموجود اشاره می‌کند: {rt.get(key)}",
                    path=f"bot.runtime.{key}")
    for cmd, target in (rt.get("commands") or {}).items():
        if not re.match(r"^[a-z0-9_]{1,30}$", str(cmd)) or cmd == "start":
            r.error(ErrCode.NODE_SETTING_INVALID, f"کلید دستور نامعتبر: {cmd}",
                    path="bot.runtime.commands")
        if target not in all_nodes:
            r.error(ErrCode.NODE_DANGLING_TARGET,
                    f"دستور /{cmd} به نود ناموجود اشاره می‌کند", path="bot.runtime.commands")

    # ── سیاست اجرا ──────────────────────────────────────────
    ex = doc.get("exec") or {}
    if ex.get("error_policy") not in (None, "stop", "fallback", "continue"):
        r.error(ErrCode.NODE_SETTING_INVALID, "سیاست خطا نامعتبر است", path="exec")
    if ex.get("fallback_node") and ex["fallback_node"] not in all_nodes:
        r.error(ErrCode.NODE_DANGLING_TARGET, "نود جایگزین خطا وجود ندارد",
                path="exec.fallback_node")

    # ── رویدادها (Binding) ──────────────────────────────────
    from .events import EVENT_TYPES
    n_matched = 0
    for b in doc.get("events") or []:
        if not isinstance(b, dict):
            continue
        if b.get("event") and b["event"] not in EVENT_TYPES:
            r.error(ErrCode.NODE_SETTING_INVALID,
                    f"نوع رویداد ناشناخته: {b.get('event')}", path="events")
        if b.get("workflow") and b["workflow"] not in wf_ids:
            r.error(ErrCode.NODE_DANGLING_TARGET,
                    f"Binding به جریان ناموجود اشاره می‌کند: {b.get('workflow')}",
                    path="events")
        m = b.get("match") or {}
        if m:
            n_matched += 1
            words = m.get("words") or []
            if len(words) > limits.binding_words:
                r.error(ErrCode.NODE_LIMIT_EXCEEDED,
                        "بیش از ۱۰ واژه در تطبیق", path="events")
            if m.get("on") not in ("contains", "exact", "starts", "command", "mention"):
                r.error(ErrCode.NODE_SETTING_INVALID,
                        f"نوع تطبیق نامعتبر: {m.get('on')}", path="events")
        cd = b.get("cooldown") or 0
        if not isinstance(cd, (int, float)) or cd < 0 or cd > limits.cooldown_max_s:
            r.error(ErrCode.NODE_SETTING_INVALID, "کول‌داون نامعتبر", path="events")
    if n_matched > limits.bindings_per_bot:
        r.error(ErrCode.NODE_LIMIT_EXCEEDED,
                f"بیش از {limits.bindings_per_bot} تریگر گروهی", path="events")

    # ── چرخه‌های غیرمجاز گراف (NODE.LOOP_ORPHAN) ────────────
    for wf in workflows:
        _check_cycles(r, wf)

    # ── چرخه فراخوانی زیرجریان ──────────────────────────────
    call_edges: dict[str, set] = {}
    for wf in workflows:
        if not wf.get("id"):
            continue
        call_edges[wf["id"]] = {
            n.get("settings", {}).get("call")
            for n in (wf.get("nodes") or {}).values()
            if n.get("type") == "flow.call"
            and n.get("settings", {}).get("call")}
    for wid in wf_ids:
        seen, stack = set(), [wid]
        while stack:
            cur = stack.pop()
            for nxt in call_edges.get(cur, ()):
                if nxt == wid:
                    r.error(ErrCode.NODE_SUBFLOW_RECURSION,
                            f"چرخه فراخوانی زیرجریان شامل {wid}", path="workflows")
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)

    return r


def _validate_node(r, doc, wf, wid, nid, node, declared, globals_, tables, limits):
    p = f"workflows.{wid}.nodes.{nid}"
    if not NODE_ID_RE.match(str(nid)):
        r.error(ErrCode.NODE_SETTING_INVALID, f"شناسه نود نامعتبر: {nid}", path=p)
    if not isinstance(node, dict):
        r.error(ErrCode.NODE_SETTING_INVALID, "ساختار نود نامعتبر است", path=p)
        return
    ntype = node.get("type")
    if ntype in KNOWN_BUT_DISABLED:
        r.error(ErrCode.NODE_PREREQ_MISSING,
                f"{ntype}: {KNOWN_BUT_DISABLED[ntype]}", node=nid, path=p)
        return
    spec = REGISTRY.get(ntype)
    if spec is None:
        r.error(ErrCode.NODE_TYPE_UNKNOWN, f"نوع نود در رجیستری نیست: {ntype!r}",
                node=nid, path=p)
        return
    if len(str(node.get("title") or "")) > 30:
        r.warn(ErrCode.NODE_SETTING_INVALID, "عنوان نود بیش از ۳۰ نویسه است",
               node=nid, path=p)

    # ── تنظیمات در برابر طرح ────────────────────────────────
    s = node.get("settings") or {}
    fmap = {f.k: f for f in spec.schema}
    # ui.message: متن فقط برای ارسال/ویرایش الزامی است (حذف بدون متن)
    _msg_op = str(s.get("op") or "send")
    for f in spec.schema:
        v = s.get(f.k)
        if v is None or v == "":
            if f.req and not (ntype == "ui.message" and f.k == "text"
                              and _msg_op == "delete"):
                r.error(ErrCode.NODE_SETTING_INVALID,
                        f"تنظیم الزامی «{f.label}» خالی است", node=nid, path=f"{p}.{f.k}")
            continue
        if f.type == "number":
            try:
                fv = float(str(v))
            except (TypeError, ValueError):
                r.error(ErrCode.NODE_SETTING_INVALID,
                        f"«{f.label}» باید عدد باشد", node=nid, path=f"{p}.{f.k}")
                fv = None
            if fv is not None and f.min is not None and fv < f.min:
                r.error(ErrCode.NODE_SETTING_INVALID,
                        f"«{f.label}» کمتر از حد مجاز است ({f.min})", node=nid,
                        path=f"{p}.{f.k}")
            if fv is not None and f.max is not None and fv > f.max:
                r.error(ErrCode.NODE_SETTING_INVALID,
                        f"«{f.label}» بیشتر از حد مجاز است ({f.max})", node=nid,
                        path=f"{p}.{f.k}")
        elif f.type == "bool" and not isinstance(v, bool):
            r.error(ErrCode.NODE_SETTING_INVALID, f"«{f.label}» باید بولی باشد",
                    node=nid, path=f"{p}.{f.k}")
        elif f.type == "select" and f.options and str(v) not in f.options:
            r.error(ErrCode.NODE_SETTING_INVALID,
                    f"مقدار «{f.label}» مجاز نیست", node=nid, path=f"{p}.{f.k}")
        elif f.type in ("text", "textarea", "url", "media", "var") and f.max:
            if len(str(v)) > f.max:
                r.error(ErrCode.NODE_LIMIT_EXCEEDED,
                        f"«{f.label}» بیش از {f.max} نویسه است", node=nid,
                        path=f"{p}.{f.k}")
        if f.type == "url" and str(v) and not str(v).startswith(("https://", "http://")):
            r.error(ErrCode.NODE_SETTING_INVALID,
                    f"«{f.label}» باید نشانی http(s) باشد", node=nid, path=f"{p}.{f.k}")
        if f.type == "var" and str(v) and not VAR_RE.match(str(v)):
            r.error(ErrCode.NODE_SETTING_INVALID,
                    f"نام متغیر نامعتبر: {v}", node=nid, path=f"{p}.{f.k}")
        if f.type == "workflow" and str(v) and str(v) == wid:
            r.error(ErrCode.NODE_SUBFLOW_RECURSION,
                    "فراخوانی بازگشتی مستقیم جریان از خودش ممنوع است", node=nid, path=p)
    for k in s:
        if k not in fmap:
            r.warn(ErrCode.NODE_SETTING_INVALID,
                   f"تنظیم ناشناخته «{k}» در {ntype} (نادیده گرفته می‌شود)",
                   node=nid, path=f"{p}.{k}")

    # ── متغیرهای نوشتنی باید اعلان شده باشند ────────────────
    writes = set()
    if ntype == "flow.form":
        for fld in s.get("fields") or []:
            if isinstance(fld, dict):
                if not str(fld.get("q") or "").strip():
                    r.error(ErrCode.NODE_SETTING_INVALID, "متن سؤال فرم خالی است",
                            node=nid, path=p)
                if fld.get("type") and fld["type"] not in FIELD_TYPES:
                    r.error(ErrCode.NODE_SETTING_INVALID,
                            f"نوع پاسخ نامعتبر: {fld.get('type')}", node=nid, path=p)
                if fld.get("save"):
                    writes.add(str(fld["save"]))
    if ntype == "flow.ask" and s.get("save"):
        writes.add(str(s["save"]))
    if ntype == "integ.call" and s.get("var"):
        writes.add(str(s["var"]))
    # متغیرهای نوشتنی نودهای ماژولی (فاز ۵) — از اظهارنامه نوع نود
    if getattr(spec, "writes_fn", None) is not None:
        try:
            writes |= {str(v) for v in (spec.writes_fn(s, doc) or ())}
        except Exception:                              # noqa: BLE001
            r.warn(ErrCode.NODE_SETTING_INVALID,
                   "بررسی متغیرهای نوشتنی این نوع نود ناموفق بود", node=nid, path=p)
    on_entry = node.get("on_entry") or []
    if len(on_entry) > limits.entry_ops:
        r.error(ErrCode.NODE_LIMIT_EXCEEDED,
                f"بیش از {limits.entry_ops} عملیات ورودی", node=nid, path=p)
    for o in on_entry:
        writes |= _validate_op(r, o, nid, p, declared, globals_, tables, doc, limits)
    # عملیات تنظیمات data.op (settings.ops) هم مثل on_entry اعتبارسنجی می‌شود
    if ntype == "data.op":
        sops = (node.get("settings") or {}).get("ops") or []
        if len(sops) > limits.entry_ops:
            r.error(ErrCode.NODE_LIMIT_EXCEEDED,
                    f"بیش از {limits.entry_ops} عملیات در نود داده", node=nid,
                    path=p)
        for o in sops:
            writes |= _validate_op(r, o, nid, p, declared, globals_, tables,
                                   doc, limits)
    for prt in node.get("outputs") or []:
        if len(prt.get("ops") or []) > limits.entry_ops:
            r.error(ErrCode.NODE_LIMIT_EXCEEDED,
                    "بیش از ۶ عملیات روی پورت", node=nid, path=p)
        for o in prt.get("ops") or []:
            writes |= _validate_op(r, o, nid, p, declared, globals_, tables,
                                   doc, limits)
    for v in writes:
        if v not in declared and v not in globals_:
            r.error(ErrCode.NODE_VAR_UNDECLARED,
                    f"نوشتن در متغیر اعلان‌نشده: {v}", node=nid, path=p)

    # ── پورت‌ها ─────────────────────────────────────────────
    nodes = wf.get("nodes") or {}
    seen_ids = set()
    autos = 0
    user_rows = set()
    for prt in node.get("outputs") or []:
        pid = prt.get("id")
        if not isinstance(pid, str) or not PORT_ID_RE.match(pid):
            r.error(ErrCode.NODE_SETTING_INVALID, f"شناسه پورت نامعتبر: {pid!r}",
                    node=nid, path=p)
            continue
        if pid in seen_ids:
            r.error(ErrCode.NODE_PORT_CONFLICT, f"پورت تکراری: {pid}", node=nid, path=p)
        seen_ids.add(pid)
        mode = prt.get("mode")
        kind = prt.get("kind") or ("goto" if mode == "auto" else "goto")
        if mode not in ("user", "auto"):
            r.error(ErrCode.NODE_SETTING_INVALID, f"mode پورت نامعتبر: {mode}",
                    node=nid, path=p)
            continue
        if kind not in PORT_KINDS:
            r.error(ErrCode.NODE_SETTING_INVALID, f"kind پورت نامعتبر: {kind}",
                    node=nid, path=p)
        if mode == "auto":
            if pid in IMPLICIT_PORT_IDS or kind == "body":
                pass          # پورت ضمنی/بدنه: بدون شرط، فعال‌شده توسط موتور
            elif not prt.get("when"):
                r.error(ErrCode.NODE_SETTING_INVALID,
                        "پورت خودکار بدون شرط (when) مجاز نیست", node=nid, path=p)
            else:
                autos += 1
                for e in validate_cond(prt["when"]):
                    r.error(ErrCode.NODE_SETTING_INVALID,
                            f"شرط پورت {pid}: {e}", node=nid, path=p)
        else:
            m = re.match(r"^btn_(\d+)_(\d+)$", pid)
            if m:
                user_rows.add(int(m.group(1)))
                if int(m.group(2)) >= 3:
                    r.error(ErrCode.NODE_LIMIT_EXCEEDED,
                            "بیش از ۳ دکمه در هر ردیف", node=nid, path=p)
            if len(str(prt.get("label") or "")) > 30 and kind != "pay":
                r.warn(ErrCode.NODE_SETTING_INVALID, "برچسب دکمه بیش از ۳۰ نویسه",
                       node=nid, path=p)
        if prt.get("when"):
            for e in validate_cond(prt["when"]):
                r.error(ErrCode.NODE_SETTING_INVALID, f"شرط پورت {pid}: {e}",
                        node=nid, path=p)
        # مقصد باید وجود داشته باشد
        if mode == "user" and kind == "pay":
            tgt = (prt.get("pay") or {}).get("goto")
        elif mode == "user":
            tgt = prt.get("target")
        else:
            tgt = prt.get("goto")
        if kind in ("goto", "pay") and tgt:
            if tgt not in nodes:
                r.error(ErrCode.NODE_DANGLING_TARGET,
                        f"مقصد پورت {pid} وجود ندارد: {tgt}", node=nid, path=p)
        if kind == "body" and not tgt:
            r.error(ErrCode.NODE_DANGLING_TARGET,
                    "پورت بدنه حلقه بدون مقصد است", node=nid, path=p)
    if autos > limits.auto_ports:
        r.error(ErrCode.NODE_LIMIT_EXCEEDED,
                f"بیش از {limits.auto_ports} پورت خودکار", node=nid, path=p)
    if len(user_rows) > limits.btn_rows:
        r.error(ErrCode.NODE_LIMIT_EXCEEDED,
                f"بیش از {limits.btn_rows} ردیف دکمه", node=nid, path=p)

    # ── next و on_error ─────────────────────────────────────
    if node.get("next") and node["next"] not in nodes:
        r.error(ErrCode.NODE_DANGLING_TARGET,
                f"مقصد next وجود ندارد: {node['next']}", node=nid, path=p)
    oe = node.get("on_error") or {}
    if oe:
        if oe.get("policy") not in ("stop", "goto", "continue"):
            r.error(ErrCode.NODE_SETTING_INVALID, "سیاست on_error نامعتبر است",
                    node=nid, path=p)
        if oe.get("policy") == "goto":
            if not oe.get("goto") or oe["goto"] not in nodes:
                r.error(ErrCode.NODE_DANGLING_TARGET,
                        "مقصد on_error.goto وجود ندارد", node=nid, path=p)

    # ── پیش‌نیاز عملیات‌های پرداخت/بازی ─────────────────────
    meta = doc.get("meta") or {}
    settings = doc.get("settings") or {}
    needs_pay = any(o.get("op") in ("disc", "sub_add", "sub_del")
                    for o in on_entry) or any(
        (prt.get("kind") == "pay") for prt in node.get("outputs") or [])
    if needs_pay and not meta.get("payments"):
        r.error(ErrCode.NODE_PREREQ_MISSING,
                "عملیات پرداخت نیاز به فعال‌بودن payments دارد", node=nid, path=p)
    needs_games = any(o.get("op") in ("dice", "game_play") for o in on_entry)
    if needs_games and not (settings.get("games") or {}).get("on"):
        r.error(ErrCode.NODE_PREREQ_MISSING,
                "عملیات بازی نیاز به فعال‌بودن ماژول بازی‌ها دارد", node=nid, path=p)


def _validate_op(r, o, nid, p, declared, globals_, tables, doc, limits) -> set:
    """اعتبارسنجی یک عملیات؛ مجموعه متغیرهای نوشتنی را برمی‌گرداند."""
    raw = (o or {}).get("op") if isinstance(o, dict) else None
    name = V1_OPS.get(raw) or (raw if raw in OPS else None)
    if name is None:
        r.error(ErrCode.NODE_SETTING_INVALID, f"عملیات ناشناخته: {raw!r}",
                node=nid, path=p)
        return set()
    spec = OPS[name]
    if spec.prereq == "payments" and not (doc.get("meta") or {}).get("payments"):
        r.error(ErrCode.NODE_PREREQ_MISSING,
                f"عملیات {name} نیاز به payments دارد", node=nid, path=p)
    if spec.prereq == "games" and not ((doc.get("settings") or {}).get("games") or {}).get("on"):
        r.error(ErrCode.NODE_PREREQ_MISSING,
                f"عملیات {name} نیاز به ماژول بازی‌ها دارد", node=nid, path=p)
    writes: set = set()
    var = o.get("var")
    if name == "table.get" and var:
        # رفتار امروز: هر فیلد در {var}_{field} + شماره ردیف در {var}_n
        t = tables.get(str(o.get("table")))
        if t:
            for f in (t.get("fields") or []):
                writes.add(f"{var}_{f.get('name')}")
        writes.add(f"{var}_n")
    elif name.startswith(("var.", "chat.")) and var:
        writes.add(str(var))
    elif name in ("notify.staff", "schedule.remind"):
        pass
    elif name == "table.inc" and var:
        pass  # فیلد داخل ردیف؛ نادیده
    if name in ("var.set", "var.add", "var.clear", "var.random", "var.pick",
                "var.calc") and var:
        if not VAR_RE.match(str(var)):
            r.error(ErrCode.NODE_SETTING_INVALID, f"نام متغیر نامعتبر: {var}",
                    node=nid, path=p)
    if name in ("var.set", "var.add", "var.clear") and var and var not in declared:
        r.error(ErrCode.NODE_VAR_UNDECLARED,
                f"نوشتن در متغیر اعلان‌نشده: {var}", node=nid, path=p)
    if name.startswith("chat.") and var and not VAR_RE.match(str(var)):
        r.error(ErrCode.NODE_SETTING_INVALID, f"نام متغیر چت نامعتبر: {var}",
                node=nid, path=p)
    if name.startswith("table.") and name != "table.search":
        t = o.get("table")
        if not t or str(t) not in tables:
            r.error(ErrCode.NODE_SETTING_INVALID,
                    f"جدول اعلان‌نشده: {t!r}", node=nid, path=p)
    if name == "schedule.remind":
        m = o.get("minutes")
        try:
            mv = float(m)
            if not (0 < mv <= 43200):
                raise ValueError
        except (TypeError, ValueError):
            r.error(ErrCode.NODE_SETTING_INVALID,
                    "یادآور: minutes باید بین ۱ تا ۴۳۲۰۰ باشد", node=nid, path=p)
    return writes


def _check_cycles(r: ValidationReport, wf: dict) -> None:
    """هر چرخه گراف مگر از مسیر رسمی حلقه → NODE.LOOP_ORPHAN (۵.۴).

    مسیر رسمی حلقه «بدنه بدون یال بازگشتی» است: دور بعدی را رانتایم
    می‌پراند، نه گراف. پس هر یال بازگشتی در گراف، يتیم است.
    """
    nodes = wf.get("nodes") or {}
    color: dict[str, int] = {}     # 0=سفید 1=خاکستری 2=سیاه

    def dfs(nid: str, path: list[str]):
        color[nid] = 1
        node = nodes.get(nid) or {}
        for _port, tgt in _node_targets(node):
            if tgt not in nodes:
                continue
            c = color.get(tgt, 0)
            if c == 1:
                cycle = path[path.index(tgt):] + [tgt] if tgt in path else [nid, tgt]
                r.error(ErrCode.NODE_LOOP_ORPHAN,
                        "پرش بازگشتی غیر از مسیر رسمی حلقه ممنوع است: "
                        + " → ".join(cycle), node=tgt,
                        path=f"workflows.{wf.get('id')}")
            elif c == 0:
                dfs(tgt, path + [tgt])
        color[nid] = 2

    for nid in nodes:
        if color.get(nid, 0) == 0:
            dfs(nid, [nid])
