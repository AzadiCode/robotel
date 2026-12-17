# -*- coding: utf-8 -*-
"""engine2/errors.py — کدهای خطا و رکورد خطا (جدول ۱۲ و ۹ سند فاز ۲)

دو خانواده خطا:
  • E_*  : خطاهای اجرایی موتور جریان (جدول ۱۲ — WC-1 بخش ۵.۷)
  • NODE_* / OP_* : کدهای اعتبارسنجی ایستا (جدول ۹ — NC-1 بخش ۴.۶)

هر خطا: کد + نود + پیام + شدت + قابلیت تلاش‌مجدد + اطلاعات تشخیصیِ امن
(بدون توکن، بدون داده حساس کاربر). خطاهای بودجه «مهلک»اند و مسیر
on_error نمی‌تواند آن‌ها را دور بزند (قرارداد ۵.۹).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class ErrCode(str, Enum):
    # ── خطاهای اجرایی (جدول ۱۲) ─────────────────────────────
    E_RUN_BUDGET_HOPS = "E_RUN_BUDGET_HOPS"      # عبور از ۲۰ پرش
    E_RUN_BUDGET_OPS = "E_RUN_BUDGET_OPS"        # عبور از ۶۰ عملیات
    E_RUN_TIMEOUT = "E_RUN_TIMEOUT"              # عبور از ۱۰ ثانیه همگام
    E_RUN_TG_QUOTA = "E_RUN_TG_QUOTA"            # عبور از ۳۰ فراخوانی تلگرام
    E_WAIT_EXPIRED = "E_WAIT_EXPIRED"            # انقضای انتظار بدون on_timeout
    E_OP_RETRY_EXHAUSTED = "E_OP_RETRY_EXHAUSTED"  # شکست تلاش‌مجدد عملیات شبکه‌ای
    E_CONN_TIMEOUT = "E_CONN_TIMEOUT"            # مهلت ۸ ثانیه کانکتور
    E_CONN_HOST = "E_CONN_HOST"                  # هاست نامعتبر/غیرمجاز
    E_SUBFLOW_DEPTH = "E_SUBFLOW_DEPTH"          # عمق زیرجریان بیش از ۳
    E_NODE_EXEC = "E_NODE_EXEC"                  # خطای نامشخص رفتار نود
    E_QUEUE_OVERFLOW = "E_QUEUE_OVERFLOW"        # صف چت پر (بیش از ۳ رویداد)
    E_CANCELLED = "E_CANCELLED"                  # لغو کاربر/ادمین/زمان‌بند
    # ── خطاهای تکمیلی موتور v2 (فاز ۴) ──────────────────────
    E_DUPLICATE_EVENT = "E_DUPLICATE_EVENT"      # رویداد تکراری (update_id)
    E_OP_VALIDATION = "OP.VALIDATION"            # داده ورودی خارج از طرح
    E_ACCESS_DENIED = "E_ACCESS_DENIED"          # نقش/مجوز عملیات کافی نیست
    E_NODE_NOT_FOUND = "E_NODE_NOT_FOUND"        # نود/جریان مقصد وجود ندارد
    E_HTTP_QUOTA = "E_HTTP_QUOTA"                # سهمیه روزانه ۲۰۰ درخواست

    # ── کدهای اعتبارسنجی ایستا (جدول ۹) ─────────────────────
    NODE_TYPE_UNKNOWN = "NODE.TYPE_UNKNOWN"
    NODE_SETTING_INVALID = "NODE.SETTING_INVALID"
    NODE_DANGLING_TARGET = "NODE.DANGLING_TARGET"
    NODE_VAR_UNDECLARED = "NODE.VAR_UNDECLARED"
    NODE_LIMIT_EXCEEDED = "NODE.LIMIT_EXCEEDED"
    NODE_PORT_CONFLICT = "NODE.PORT_CONFLICT"
    NODE_PREREQ_MISSING = "NODE.PREREQ_MISSING"
    NODE_LOOP_ORPHAN = "NODE.LOOP_ORPHAN"          # پرش بازگشتی غیررسمی به حلقه
    NODE_SUBFLOW_RECURSION = "NODE.SUBFLOW_RECURSION"
    NODE_UNREACHABLE = "NODE.UNREACHABLE"          # warn
    NODE_DEAD_END = "NODE.DEAD_END"                # warn
    NODE_VAR_READ_NEVER_SET = "NODE.VAR_READ_NEVER_SET"  # warn

    def __str__(self) -> str:  # pragma: no cover
        return self.value


# خطاهای بودجه: هیچ مسیر فراری (استثنا، خطای تودرتو، زیرجریان) دورشان نمی‌زند
FATAL_BUDGET_CODES = frozenset({
    ErrCode.E_RUN_BUDGET_HOPS, ErrCode.E_RUN_BUDGET_OPS, ErrCode.E_RUN_TIMEOUT,
    ErrCode.E_RUN_TG_QUOTA, ErrCode.E_SUBFLOW_DEPTH, ErrCode.E_QUEUE_OVERFLOW,
    ErrCode.E_DUPLICATE_EVENT,
})

# خطاهایی که سیاست on_error نود می‌تواند آن‌ها را بگیرد (بودجه‌ها نه)
NODE_ROUTABLE_CODES = frozenset({
    ErrCode.E_NODE_EXEC, ErrCode.E_CONN_TIMEOUT, ErrCode.E_CONN_HOST,
    ErrCode.E_OP_RETRY_EXHAUSTED, ErrCode.E_OP_VALIDATION, ErrCode.E_ACCESS_DENIED,
    ErrCode.E_HTTP_QUOTA, ErrCode.E_NODE_NOT_FOUND,
})


class Severity(str, Enum):
    INFO = "info"
    WARN = "warn"
    ERROR = "error"
    CRITICAL = "critical"

    def __str__(self) -> str:  # pragma: no cover
        return self.value


@dataclass
class EngineError(Exception):
    """خطای قراردادی موتور — همه‌جا به‌جای استثنای خام پخش می‌شود."""
    code: ErrCode
    msg: str = ""
    node: str | None = None
    severity: Severity = Severity.ERROR
    retryable: bool = False          # فقط عملیات شبکه‌ای (E_CONN_*) true است
    diag: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.code in (ErrCode.E_CONN_TIMEOUT, ErrCode.E_CONN_HOST):
            self.retryable = True
        if self.code in FATAL_BUDGET_CODES:
            self.severity = Severity.CRITICAL
        super().__init__(f"{self.code.value}: {self.msg}")

    # آیا سیاست خطای نود/جریان اجازه مدیریت این خطا را دارد؟
    @property
    def routable(self) -> bool:
        return self.code in NODE_ROUTABLE_CODES

    @property
    def fatal(self) -> bool:
        return self.code in FATAL_BUDGET_CODES

    def record(self) -> dict:
        """رکورد امن برای ثبت در سند Run و مشاهده در استودیو (بدون راز)."""
        return {
            "code": self.code.value, "msg": self.msg, "node": self.node,
            "severity": self.severity.value, "retryable": self.retryable,
            "diag": self.diag,
        }
