# -*- coding: utf-8 -*-
"""engine2/lang.py — زبان مشترک سیستم: درون‌یابی، شرط، محاسبه امن

قرارداد ۵.۳: «زبان شرط مشترک همه‌جای سیستم است (پورت‌ها، فیلتر Binding،
شاخه‌بندی، جستجوی جدول)». ارزیابی «کلی» است: مقدار اشتباه یا مسیر
ناموجود هرگز خطا نمی‌سازد؛ نتیجه false ارزیابی می‌شود.

درون‌یابی {var} و {var|پیش‌فرض} عیناً با عبارت باقاعده v1 انجام می‌شود و
نام ناشناخته دست‌نخورده باقی می‌ماند (رفتار v1 — ai.py: PH_RE).
safe_calc از ai.py عیناً پورت شده: بدون eval، فقط AST حسابی محدود.
"""
from __future__ import annotations

import ast
import math
import re

# نام متغیر مجاز (رفتار v1 — ai.py)
VAR_RE = re.compile(r"^[a-z][a-z0-9_]{0,19}$")

# ═══════════════ ارقام فارسی/عربی ═══════════════
_FA_DIG = "۰۱۲۳۴۵۶۷۸۹"
_AR_DIG = "٠١٢٣٤٥٦٧٨٩"
_DIG_MAP = {}
for _i, (_f, _a) in enumerate(zip(_FA_DIG, _AR_DIG)):
    _DIG_MAP[ord(_f)] = str(_i)
    _DIG_MAP[ord(_a)] = str(_i)
_DIG_MAP[ord("٫")] = "."
_DIG_MAP[ord("،")] = ","

_FA_NORM = str.maketrans({
    "ي": "ی", "ك": "ک", "ۀ": "ه", "أ": "ا", "إ": "ا", "ـ": "", "ة": "ه",
    "ؤ": "و", "ى": "ی",
})


def fa_digits(s) -> str:
    """تبدیل ارقام فارسی/عربی به لاتین."""
    return str(s).translate(_DIG_MAP)


def to_num(s):
    """رشته → عدد (ارقام فارسی/عربی هم قبول)؛ نامعتبر = None — همان v1."""
    try:
        x = float(fa_digits(s).replace(",", "").replace("٫", ".").strip())
    except (ValueError, TypeError):
        return None
    return x if math.isfinite(x) else None


def norm_fa(s) -> str:
    """یکسان‌سازی حروف عربی/فارسی، ارقام و casefold برای تطبیق کلمه‌ها (v1)."""
    return str(s or "").translate(_FA_NORM).translate(_DIG_MAP).casefold().strip()


# ═══════════════ درون‌یابی متن (رفتار v1) ═══════════════
PH_RE = re.compile(r"\{([a-z][a-z0-9_.]{0,29})(?:\|([^{}]{0,60}))?\}")


def interp(text, getter) -> str:
    """{name} / {name|پیش‌فرض} — getter(name) → str|None.
    نام ناشناخته یا مقدار خالی با پیش‌فرض جایگزین می‌شود؛ بدون پیش‌فرض،
    عبارت خام دست‌نخورده می‌ماند (رفتار v1 fill())."""
    def rep(m):
        v = getter(m.group(1))
        if v is None or v == "":
            return m.group(2) if m.group(2) is not None else m.group(0)
        return str(v)
    return PH_RE.sub(rep, str(text if text is not None else ""))


# ═══════════════ ارزیابی شرط (رفتار v1 check) ═══════════════
COND_OPS = ("==", "!=", ">", ">=", "<", "<=", "contains", "empty", "filled", "sub")


def eval_cond(cond, getter, depth: int = 0, max_depth: int = 3, list_cap: int = 6,
              sub_check=None) -> bool:
    """ارزیابی کلی Condition (۵.۳):
       {all:[≤۶]} | {any:[≤۶]} | {not: Cond} | {var,op,value}
    getter(name) → str (نام‌های ناموجود → ""). sub_check(plan) → bool."""
    if not isinstance(cond, dict) or depth > max_depth:
        return False
    if "all" in cond:
        items = cond["all"] if isinstance(cond["all"], list) else []
        return all(eval_cond(c, getter, depth + 1, max_depth, list_cap, sub_check)
                   for c in items[:list_cap])
    if "any" in cond:
        items = cond["any"] if isinstance(cond["any"], list) else []
        return any(eval_cond(c, getter, depth + 1, max_depth, list_cap, sub_check)
                   for c in items[:list_cap])
    if "not" in cond:
        return not eval_cond(cond["not"], getter, depth + 1, max_depth, list_cap, sub_check)

    op = cond.get("op", "==")
    if op == "sub":                       # اشتراک دوره کاربر فعال است؟
        plan = str(cond.get("plan") or cond.get("value") or "")
        return bool(sub_check(plan)) if sub_check else False
    a = getter(cond.get("var", "")) or ""
    if op == "empty":
        return str(a).strip() == ""
    if op == "filled":
        return str(a).strip() != ""
    b = interp(str(cond.get("value", "")), getter)
    if op == "contains":
        return norm_fa(b) in norm_fa(a) if b else False
    x, y = to_num(a), to_num(b)
    if op in ("==", "!="):
        eq = (x == y) if (x is not None and y is not None) else \
            str(a).strip().casefold() == str(b).strip().casefold()
        return eq if op == "==" else not eq
    if x is None or y is None:
        return False
    return {">": x > y, ">=": x >= y, "<": x < y, "<=": x <= y}.get(op, False)


def validate_cond(cond, depth: int = 0, max_depth: int = 3) -> list[str]:
    """اعتبارسنجی ساختار شرط (برای NC-1) — خطاهای ساختاری، نه منطقی."""
    errs: list[str] = []
    if not isinstance(cond, dict) or not cond:
        return ["شرط خالی یا نامعتبر است"]
    if depth > max_depth:
        return ["عمق شرط بیش از ۳"]
    keys = set(cond.keys())
    if "all" in keys or "any" in keys:
        k = "all" if "all" in keys else "any"
        if len(keys) != 1:
            errs.append(f"شرط {k} باید تنها کلید خودش باشد")
        items = cond.get(k)
        if not isinstance(items, list) or not items:
            errs.append(f"فهرست {k} خالی است")
        elif len(items) > 6:
            errs.append("فهرست all/any بیش از ۶ شرط است")
        else:
            for c in items:
                errs += validate_cond(c, depth + 1, max_depth)
        return errs
    if "not" in keys:
        if len(keys) != 1:
            errs.append("شرط not باید تنها کلید خودش باشد")
        errs += validate_cond(cond["not"], depth + 1, max_depth)
        return errs
    var = cond.get("var")
    if not isinstance(var, str) or not var:
        errs.append("فیلد var در برگه شرط الزامی است")
    op = cond.get("op", "==")
    if op not in COND_OPS:
        errs.append(f"عملگر ناشناخته: {op}")
    if op not in ("empty", "filled", "sub") and "value" not in cond:
        errs.append("فیلد value برای این عملگر الزامی است")
    return errs


# ═══════════════ محاسبه امن (پورت ai.py:safe_calc) ═══════════════
_CALC_OPS = {
    ast.Add: lambda x, y: x + y,
    ast.Sub: lambda x, y: x - y,
    ast.Mult: lambda x, y: x * y,
    ast.Div: lambda x, y: x / y,
    ast.FloorDiv: lambda x, y: x // y,
    ast.Mod: lambda x, y: x % y,
    ast.Pow: lambda x, y: x ** y,
}
_CALC_UOPS = {ast.UAdd: lambda x: x, ast.USub: lambda x: -x}


def safe_calc(expr: str):
    """عبارت حسابی امن: فقط عدد، + - * / // % ** و پرانتز.
    بدون eval و بدون نام و تابع — خطا/حمله = None (عین ai.py)."""
    expr = fa_digits(expr)
    if not expr.strip() or len(expr) > 120:
        return None
    if not re.fullmatch(r"[0-9+\-*/().\s%]*", expr):
        return None
    try:
        tree = ast.parse(expr, mode="eval")
    except (SyntaxError, ValueError):
        return None

    def ev(n, d):
        if d > 24:
            return None
        if isinstance(n, ast.Expression):
            return ev(n.body, d + 1)
        if isinstance(n, ast.Constant):
            return n.value if isinstance(n.value, (int, float)) \
                and not isinstance(n.value, bool) else None
        if isinstance(n, ast.BinOp) and type(n.op) in _CALC_OPS:
            x, y = ev(n.left, d + 1), ev(n.right, d + 1)
            if x is None or y is None:
                return None
            try:
                if type(n.op) in (ast.Div, ast.FloorDiv, ast.Mod) and y == 0:
                    return None
                if type(n.op) is ast.Pow and abs(y) > 64:
                    return None
                v = _CALC_OPS[type(n.op)](x, y)
                return v if isinstance(v, (int, float)) and math.isfinite(v) else None
            except (OverflowError, ZeroDivisionError, ValueError):
                return None
        if isinstance(n, ast.UnaryOp) and type(n.op) in _CALC_UOPS:
            x = ev(n.operand, d + 1)
            return _CALC_UOPS[type(n.op)](x) if x is not None else None
        return None

    return ev(tree, 0)


def pick_path(obj, path: str):
    """برداشت مسیر نقطه‌چین از پاسخ JSON — مثل data.0.price (تنظیم pick)."""
    if not path:
        return obj
    cur = obj
    for seg in str(path).split("."):
        if not seg:
            continue
        if isinstance(cur, list):
            try:
                cur = cur[int(seg)]
            except (ValueError, IndexError):
                return None
        elif isinstance(cur, dict):
            cur = cur.get(seg)
        else:
            return None
        if cur is None:
            return None
    return cur
