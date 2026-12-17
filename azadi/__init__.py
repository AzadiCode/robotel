# -*- coding: utf-8 -*-
"""azadi — سیستم ماژول‌ها، موتور داده و یکپارچه‌سازی (فاز ۵)

لایه قابلیت‌های قابل ترکیب روی موتور جریان engine2 (فاز ۴):

  ① رجیستری مرکزی — قرارداد MC-1 با هر ۱۴ عنصر الزامی
  ② ماژول‌های پایه تلگرام — ۱۸ قابلیت بر پایه Bot API واقعی
  ③ موتور داده — جداول سفارشی، یکتایی، روابط، CRUD و پرس‌وجو
  ④ فرم‌ساز — ۱۰ نوع فیلد + فیلد شرطی + ذخیره در موتور داده
  ⑤ موتور یکپارچه‌سازی — HTTP کامل + گاوصندوق اعتبارنامه
  ⑥ موتور پرداخت — قرارداد عمومی درگاه با تأیید سمت سرور
  ⑦ استفاده مجدد — دارایی‌های نسخه‌دار با پارامتر و وابستگی

بدون AI و بدون قالب از پیش‌ساخته — ترکیب ماژول‌های واقعی.
"""
from .registry import (REGISTRY, Registry, ModuleDecl, FieldSchema,
                       RegistrationError, UnknownEntryError, SCENARIOS,
                       register_scenario, semver_satisfies)
from .vault import Vault, VaultError, vault_ref
from .data_engine import DataEngine, jalali_to_gregorian, normalize_date
from .telegram import TelegramTransport, FakeTelegramTransport
from .reusable import BlueprintStore

__version__ = "1.0.0"

# رجیستری مرکزی در همان import آماده است — منبع یگانه همیشه پُر
from . import bootstrap as _bootstrap  # noqa: E402
_bootstrap._populate_registry()


def install(engine, secret: str | None = None):
    """نصب کامل سیستم فاز ۵ روی موتور — تنها مسیر راه‌اندازی."""
    from .bootstrap import install as _install
    return _install(engine, secret=secret)


def boot_check() -> dict:
    """بوت‌چک: سناریوهای پذیرش همه ورودی‌های رجیستری روی موتور واقعی."""
    from .bootstrap import boot_check as _bc
    return _bc()


def validate_project(engine, doc: dict) -> dict:
    from .bootstrap import validate_project as _vp
    return _vp(engine, doc)


def load_project(engine, doc: dict) -> dict:
    from .bootstrap import load_project as _lp
    return _lp(engine, doc)


__all__ = [
    "install", "boot_check", "validate_project", "load_project",
    "REGISTRY", "Registry", "ModuleDecl", "FieldSchema",
    "RegistrationError", "UnknownEntryError", "SCENARIOS",
    "register_scenario", "semver_satisfies",
    "Vault", "VaultError", "vault_ref",
    "DataEngine", "jalali_to_gregorian", "normalize_date",
    "TelegramTransport", "FakeTelegramTransport", "BlueprintStore",
    "__version__",
]
