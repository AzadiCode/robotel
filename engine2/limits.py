# -*- coding: utf-8 -*-
"""engine2/limits.py — بودجه‌ها و سقف‌های سخت اجرا (جدول ۱۳ سند فاز ۲)

«بودجه‌ها در شروع Run تخصیص و در هر گام کسر می‌شوند؛ اتمام هر بعد، خطای
مربوط را می‌سازد و هیچ مسیر فراری نمی‌تواند بودجه را دور بزند» (۵.۹).
سقف‌های پلتفرم قابل تنظیم به پایین‌اند (exec پروژه)؛ هیچ پروژه‌ای
نمی‌تواند آن‌ها را بالا ببرد (۳.۶).
"""
from __future__ import annotations

from dataclasses import dataclass, asdict


@dataclass(frozen=True)
class Limits:
    # ── بودجه‌های هر Run (جدول ۱۳) ───────────────────────────
    hops: int = 20                 # پرش در هر Run
    ops: int = 60                  # عملیات در هر Run
    tg_calls: int = 30             # فراخوانی تلگرام در هر Run
    sync_ms: int = 10_000          # دیوار زمانی همگن (ده ثانیه)
    loop_hard: int = 50            # سقف سخت تکرار حلقه
    loop_default: int = 5          # پیش‌فرض max_iter
    subflow_depth: int = 3         # عمق زیرجریان
    cond_depth: int = 3            # عمق شرط (همان امروز)
    cond_list: int = 6             # طول فهرست all/any
    entry_ops: int = 6             # عملیات ورودی هر نود/پورت
    auto_ports: int = 5            # پورت خودکار روی هر نود
    alt_texts: int = 4             # متن شرطی
    btn_rows: int = 6              # ۶ ردیف × ۳ دکمه درخط
    btn_cols: int = 3
    # ── صف و رویداد ──────────────────────────────────────────
    queue_per_chat: int = 3        # صف رویداد هر چت (سرریز: رد شمارش‌شده)
    dedup_window_h: int = 48       # پنجره حذف تکراری update_id (ساعت)
    binding_words: int = 10        # واژه در هر تطبیق
    bindings_per_bot: int = 20     # تریگر گروهی هر پروژه
    cooldown_max_s: int = 86_400
    # ── داده (جدول ۱۶ و ۳.۳) ─────────────────────────────────
    var_len: int = 200             # مقدار متغیر ≤ ۲۰۰ کاراکتر
    user_vars: int = 40
    chat_vars: int = 20
    global_vars: int = 20
    run_vars: int = 16
    table_fields: int = 12
    recs_user: int = 100           # سقف ردیف کاربر در هر جدول
    recs_shared: int = 500         # سقف ردیف مشترک
    search_limit: int = 50
    # ── کانکتور HTTP (IC-1) ──────────────────────────────────
    http_timeout_s: int = 8
    http_daily: int = 200          # ۲۰۰ درخواست برون‌مرزی در روز/بات
    http_max_bytes: int = 65_536   # سقف خواندن پاسخ
    http_body_keep: int = 200      # طرح نتیجه: body ≤ ۲۰۰ کاراکتر
    http_retry: int = 1            # تلاش‌مجدد یک‌باره فقط عملیات شبکه‌ای
    # ── انتظار (جدول ۱۱) ─────────────────────────────────────
    wait_min_s: float = 1.0        # حداقل انتظار صریح (۱ ثانیه)
    wait_max_min: float = 43_200.0  # حداکثر ۳۰ روز
    # ── سقف‌های ساخت پروژه (۳.۲ / پلن) ────────────────────────
    nodes_per_project: int = 200   # ۲۰۰/۴۰۰/۸۰۰ طبق پلن — پایه ۲۰۰
    workflows_min: int = 1
    staff_max: int = 5
    # ── رد گام و گزارش (۵.۱۰) ────────────────────────────────
    trace_max: int = 50
    log_max: int = 300
    sent_max: int = 50
    # ── نشانه‌گذاری زمان‌بند ──────────────────────────────────
    tick_granularity_s: float = 0.05

    def as_dict(self) -> dict:
        return asdict(self)


# نام‌های مستعار سطح اجرا: پروژه می‌تواند فقط «پایین‌تر» ببرد (۳.۶)
TIGHTENABLE = {
    "hops", "ops", "tg_calls", "sync_ms", "loop_hard", "subflow_depth",
    "queue_per_chat", "http_daily",
}


def tighten(base: Limits, project_exec: dict | None) -> Limits:
    """exec پروژه فقط می‌تواند سقف‌ها را پایین بیاورد؛ بالا بردن بی‌اثر است."""
    if not project_exec:
        return base
    cur = base.as_dict()
    for k, v in (project_exec or {}).items():
        key = str(k)
        if key in TIGHTENABLE and isinstance(v, (int, float)) and v > 0:
            cur[key] = min(cur[key], int(v))
    return Limits(**cur)
