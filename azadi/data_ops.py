# -*- coding: utf-8 -*-
"""azadi/data_ops.py — سطح نود و عملیات موتور داده

نود data.query: پرس‌وجوی جدول (Search + Filter + Sort + Pagination) با
پورت‌های خودکار برای شاخه‌بندی روی نتیجه؛ عملیات data.find و
data.upsert برای استفاده در on_entry و دکمه‌ها.

کنترل دسترسی همان سه‌لایه DataEngine است (دامنه/مجوز/نقش) — نقش از
توکارهای is_owner/is_admin می‌آید.
"""
from __future__ import annotations

from engine2.errors import EngineError, ErrCode
from engine2.lang import to_num

from ._ctx import run_ctx
from .registry import FieldSchema, ModuleDecl

__all__ = ["data_modules", "behavior_data_query", "writes_of_query",
           "op_data_find", "op_data_upsert"]


def _table_of(doc: dict, name) -> dict:
    for t in ((doc.get("data") or {}).get("tables") or []):
        if t.get("name") == name:
            return t
    raise EngineError(ErrCode.E_OP_VALIDATION,
                      f"جدول اعلان‌نشده: {name!r}")


def writes_of_query(settings: dict, doc: dict) -> set:
    """متغیرهای نوشتنی نود پرس‌وجو — برای اعلان writes_fn."""
    out = set()
    pfx = str(settings.get("var") or "")
    if not pfx:
        return out
    out |= {f"{pfx}_count", f"{pfx}_total", f"{pfx}_pages", f"{pfx}_n"}
    try:
        t = _table_of(doc, settings.get("table"))
    except EngineError:
        return out
    for f in t.get("fields") or []:
        out.add(f"{pfx}_{f['name']}")
    return out


async def behavior_data_query(run, node: dict):
    s = node.get("settings") or {}
    data = run.engine.m5.data
    ctx = run_ctx(run)
    table = str(s.get("table") or "")
    opts = {
        "q": run.interp(str(s.get("q") or "")),
        "filters": _interp_filters(run, s.get("filters")),
        "sort": {"by": str(s.get("sort_by") or "n"),
                 "dir": str(s.get("sort_dir") or "desc")},
        "page": int(to_num(s.get("page")) or 1),
        "size": int(to_num(s.get("size")) or 10),
    }
    res = data.query(ctx, run.doc, table, opts,
                     scope=str(s.get("scope") or "own"))
    pfx = str(s.get("var") or "")
    if pfx:
        run.vars.set_user(f"{pfx}_count", str(res["count"]))
        run.vars.set_user(f"{pfx}_total", str(res["total"]))
        run.vars.set_user(f"{pfx}_pages", str(res["pages"]))
        run.vars.set_user(f"{pfx}_n", str(res["rows"][0]["n"])
                          if res["rows"] else "0")
        t = _table_of(run.doc, table)
        for f in t.get("fields") or []:
            val = (res["rows"][0]["d"].get(f["name"], "")
                   if res["rows"] else "")
            run.vars.set_user(f"{pfx}_{f['name']}", str(val))
    run.log("op", f"پرس‌وجو «{table}»: {res['count']} ردیف "
                  f"(صفحه {res['page']}/{res['pages']})")
    return None                       # پورت‌های خودکار/next در چرخه گام


def _interp_filters(run, filters) -> list:
    """مقادیر برگه‌های شرط پیش از پرس‌وجو درون‌یابی می‌شوند."""
    out = []
    for w in filters or []:
        if not isinstance(w, dict):
            continue
        out.append({"var": w.get("var"), "op": w.get("op", "=="),
                    "value": run.interp(str(w.get("value") or ""))})
    return out


async def op_data_find(run, a: dict):
    """پرس‌وجوی ساده در عملیات — نتیجه در {pfx}_* ذخیره می‌شود."""
    data = run.engine.m5.data
    ctx = run_ctx(run)
    pfx = str(a.get("var") or "")
    res = data.query(ctx, run.doc, str(a.get("table") or ""), {
        "q": run.interp(str(a.get("q") or "")),
        "filters": _interp_filters(run, a.get("filters")),
        "page": 1, "size": int(to_num(a.get("limit")) or 10),
    }, scope=str(a.get("scope") or "own"))
    if pfx:
        run.vars.set_user(f"{pfx}_count", str(res["count"]))
        if res["rows"]:
            run.vars.set_user(f"{pfx}_n", str(res["rows"][0]["n"]))
    run.log("op", f"یافته‌ها: {res['count']}")


async def op_data_upsert(run, a: dict):
    """درج اگر نبود وگرنه به‌روزرسانی — کلیدها/داده به شکل رشته یا دیک."""
    data = run.engine.m5.data
    ctx = run_ctx(run)
    raw = a.get("data") or {}
    if isinstance(raw, str):                    # «k=v,k2=v2»
        payload = {}
        for pair in raw.split(","):
            k, _, v = pair.partition("=")
            if k.strip():
                payload[k.strip()] = run.interp(v.strip())
    else:
        payload = {k: run.interp(str(v)) for k, v in raw.items()}
    keys = a.get("keys") or []
    if isinstance(keys, str):
        keys = [x.strip() for x in keys.split(",") if x.strip()]
    else:
        keys = [str(k) for k in keys if k]
    res = data.upsert(ctx, run.doc, str(a.get("table") or ""), payload,
                      keys, scope=str(a.get("scope") or "own"))
    if a.get("var"):
        run.vars.set_user(str(a["var"]), "1" if res.get("created") else "0")
    run.log("op", "درج/به‌روزرسانی " + ("انجام شد (تازه)"
             if res.get("created") else "انجام شد (به‌روزرسانی)"))


# ═══════════════════════ اظهارنامه‌ها ═══════════════════════
def _v_query(settings) -> list[str]:
    errs = []
    s = settings or {}
    if not str(s.get("table") or "").strip():
        errs.append("نام جدول الزامی است")
    if not str(s.get("var") or "").strip():
        errs.append("پیشوند متغیرها الزامی است")
    if str(s.get("scope") or "own") not in ("own", "all"):
        errs.append("دامنه نامعتبر است (own/all)")
    if str(s.get("sort_dir") or "desc") not in ("asc", "desc"):
        errs.append("جهت مرتب‌سازی نامعتبر است")
    return errs


def _v_table_var(settings) -> list[str]:
    errs = []
    s = settings or {}
    if not str(s.get("table") or "").strip():
        errs.append("نام جدول الزامی است")
    if not str(s.get("var") or "").strip():
        errs.append("متغیر نتیجه الزامی است")
    return errs


def data_modules() -> list[ModuleDecl]:
    _D = dict(kind="module", category="data", version="1.0.0",
              compatibility="2.0.0")
    return [
        ModuleDecl(
            id="data_engine", name="موتور داده", **_D,
            description="جداول سفارشی با نوع/پیش‌فرض/اجباری/یکتایی، "
                        "روابط، CRUD، جست‌وجو، فیلتر، مرتب‌سازی، صفحه‌بندی، "
                        "اعتبارسنجی و کنترل دسترسی",
            input_schema=(
                FieldSchema("tables", "طرح جداول", "text"),
                FieldSchema("op", "عملیات", "select",
                            options=("insert", "update", "delete", "query",
                                     "upsert")),
            ),
            output_schema=(FieldSchema("rows", "ردیف‌های منطبق"),),
            permissions=(), dependencies=(),
            validator=lambda s: [],
            executor=_data_engine_marker,
            acceptance_tests=("accept:data.engine",),
            limits=("۱۶ جدول × ۱۲ فیلد", "۱۰۰ ردیف کاربر / ۵۰۰ مشترک",
                    "صفحه ≤ ۵۰ ردیف"),
            access={"role": "user", "bot_rights": "—"},
            engine_key="data_engine",
        ),
        ModuleDecl(
            id="data.query", name="پرس‌وجوی جدول", kind="node",
            category="data", version="1.0.0",
            description="جست‌وجو/فیلتر/مرتب‌سازی/صفحه‌بندی روی جدول با "
                        "شاخه‌بندی روی نتیجه از طریق پورت‌های خودکار",
            input_schema=(
                FieldSchema("table", "جدول", "text", req=True),
                FieldSchema("var", "پیشوند متغیرها", "var", req=True),
                FieldSchema("scope", "دامنه", "select",
                            options=("own", "all"), default="own"),
                FieldSchema("q", "عبارت جست‌وجو", "text"),
                FieldSchema("filters", "فیلترها (برگه‌های شرط)", "whens"),
                FieldSchema("sort_by", "مرتب‌سازی بر اساس", "text",
                            default="n"),
                FieldSchema("sort_dir", "جهت", "select",
                            options=("asc", "desc"), default="desc"),
                FieldSchema("page", "صفحه", "number", default=1),
                FieldSchema("size", "اندازه صفحه (≤ ۵۰)", "number",
                            default=10),
            ),
            output_schema=(
                FieldSchema("{var}_count", "شمار یافته‌ها"),
                FieldSchema("{var}_n", "شماره نخستین ردیف"),
                FieldSchema("{var}_{field}", "فیلدهای نخستین ردیف"),
            ),
            permissions=(),
            dependencies=("module:data_engine",),
            compatibility="2.0.0",
            validator=_v_query, executor=behavior_data_query,
            acceptance_tests=("accept:data.query",),
            limits=("صفحه ≤ ۵۰ ردیف", "خواندن مشترک نیازمند مجوز جدول"),
            access={"role": "user", "bot_rights": "—"},
            engine_key="data.query", idem_class="pure",
        ),
        ModuleDecl(
            id="data.find", name="پرس‌وجو (عملیات)", kind="op",
            category="data", version="1.0.0",
            description="جست‌وجوی ساده جدول در on_entry/دکمه‌ها",
            input_schema=(
                FieldSchema("table", "جدول", "text", req=True),
                FieldSchema("var", "پیشوند نتیجه", "var", req=True),
                FieldSchema("q", "عبارت", "text"),
                FieldSchema("filters", "فیلترها", "whens"),
                FieldSchema("limit", "حداکثر", "number", default=10),
                FieldSchema("scope", "دامنه", "select",
                            options=("own", "all"), default="own"),
            ),
            output_schema=(FieldSchema("{var}_count", "شمار یافته‌ها"),),
            permissions=(), dependencies=("module:data_engine",),
            compatibility="2.0.0",
            validator=_v_table_var, executor=op_data_find,
            acceptance_tests=("accept:data.find",),
            limits=(), access={"role": "user", "bot_rights": "—"},
            engine_key="data.find", idem_class="pure",
        ),
        ModuleDecl(
            id="data.upsert", name="درج/به‌روزرسانی", kind="op",
            category="data", version="1.0.0",
            description="درج ردیف اگر نبود و وگرنه به‌روزرسانی روی کلیدها",
            input_schema=(
                FieldSchema("table", "جدول", "text", req=True),
                FieldSchema("keys", "کلیدهای یکتایی (کاما)", "text"),
                FieldSchema("data", "داده‌ها (k=v با کاما)", "text"),
                FieldSchema("var", "متغیر ۱/۰ تازه‌بودن", "var"),
                FieldSchema("scope", "دامنه", "select",
                            options=("own", "all"), default="own"),
            ),
            output_schema=(FieldSchema("{var}", "۱ اگر درج تازه بود"),),
            permissions=(), dependencies=("module:data_engine",),
            compatibility="2.0.0",
            validator=_v_table_var, executor=op_data_upsert,
            acceptance_tests=("accept:data.upsert",),
            limits=("یکتایی و ارجاع‌ها در برابر طرح اعمال می‌شود"),
            access={"role": "user", "bot_rights": "—"},
            engine_key="data.upsert", idem_class="natural",
        ),
    ]


async def _data_engine_marker(run, a):
    run.log("op", "موتور داده از طریق نود data.query و عملیات "
                  "data.find/data.upsert در دسترس است")
