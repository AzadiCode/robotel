# -*- coding: utf-8 -*-
"""qa — تست جامع، شبیه‌ساز، دیباگر و انتشار (فاز ۶)

روی موتور واقعی engine2 (فاز ۴) و ماژول‌های azadi (فاز ۵):

  ① شبیه‌ساز — ورودی‌های واقعی به موتور واقعی، بدون موتور جداگانه
  ② دیباگر — رکورد کامل هر گام + ماسک راز + نقطه شکست + گام‌به‌گام
  ③ تست‌های جامع — unit/integration/e2e/security/regression/stability
  ④ پروژه‌های پذیرش — ۵ ربات واقعی با سناریوهای اجرایی
  ⑤ تست پایداری — هم‌زمانی، ری‌استارت، مهلت، عیب DB، بار زیاد
  ⑥ انتشار — اعتبارسنجی→مجوز→اتصال→بحرانی→نسخه→انتشار→ثبت→Rollback
  ⑦ گزارش خطا — ۸ عنصر الزامی + امکان تکرار تست
"""
from .masking import Masker, assert_no_secret
from .simulator import Simulator
from .debugger import Debugger
from .httpstub import HttpStub
from .acceptance import Scenario, run_scenario, run_all, make_engine
from .release import ReleasePipeline, ReleaseStore
from .reporting import ErrorReports, SOLUTIONS, entry_of_error
from .stability import make_engine as stability_engine, restart_engine, \
    db_fault, flood
from . import projects

BUILD = "1.0.0"

__all__ = [
    "Simulator", "Debugger", "Masker", "assert_no_secret", "HttpStub",
    "Scenario", "run_scenario", "run_all", "make_engine",
    "ReleasePipeline", "ReleaseStore", "ErrorReports", "SOLUTIONS",
    "entry_of_error", "restart_engine", "db_fault", "flood",
    "stability_engine", "projects", "BUILD",
]
