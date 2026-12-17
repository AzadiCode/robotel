# بسته azadi — سیستم ماژول‌ها، موتور داده و یکپارچه‌سازی (فاز ۵)

لایه قابلیت‌های قابل ترکیب روی موتور جریان `engine2` (فاز ۴).
بدون AI، بدون قالب از پیش‌ساخته — هر ربات از ترکیب ماژول‌های واقعی
رجیستری ساخته می‌شود.

## راه‌اندازی

```python
from engine2 import UniversalEngine
from azadi.telegram import FakeTelegramTransport   # یا TelegramTransport واقعی
import azadi

engine = UniversalEngine(db="azadi.db", transport=FakeTelegramTransport())
m5 = azadi.install(engine, secret="…")   # تنها مسیر نصب
engine.m5                                # ← داده/یکپارچه‌سازی/پرداخت/گاوصندوق/دارایی‌ها
```

`azadi.install` همه ماژول‌ها را در رجیستری مرکزی ثبت، انواع نود را در
NC-1 موتور (`engine2.contracts.REGISTRY`)، عملیات‌ها را در جدول ۸
(`OPS`) و رفتارها/انتظارها را در سه نقطه گسترش موتور سیم می‌کند.
`azadi.boot_check()` سناریوی پذیرش هر ۴۷ ورودی را روی موتور واقعی
اجرا می‌کند — بوت بدون پذیرش سبز کامل نمی‌شود.

## ساختار

| فایل | نقش |
|---|---|
| `registry.py` | ① رجیستری مرکزی — قرارداد MC-1 با ۱۴ عنصر الزامی |
| `telegram.py` | ② ۱۸ قابلیت پایه تلگرام + ترابور کامل (واقعی/آزمایشی) |
| `data_engine.py` + `data_ops.py` | ③ موتور داده + سطح نود/عملیات |
| `forms.py` | ④ فرم‌ساز — ۱۰ نوع فیلد + شرطی + ذخیره در جدول |
| `integration.py` | ⑤ موتور یکپارچه‌سازی (IC-1) + وب‌هوک امضاشده |
| `vault.py` | گاوصندوق اعتبارنامه (رمزنگاری‌شده — راز هرگز در جریان نیست) |
| `payments.py` | ⑥ موتور پرداخت — قرارداد درگاه با تأیید سمت سرور |
| `reusable.py` | ⑦ دارایی‌های قابل استفاده مجدد (نسخه/پارامتر/وابستگی) |
| `bootstrap.py` | نصب روی موتور + ۳۸ سناریوی پذیرش بوت |
| `demo.py` | دموی اجرایی شرط پایان — `python3 -m azadi.demo` |

## افزودن ماژول جدید (بدون دست‌زدن به موتور)

یک فایل اظهارنامه + یک ثبت:

```python
from azadi.registry import ModuleDecl, FieldSchema, register_scenario

async def _run(run, args): ...          # اجرا روی Run موتور
def _validate(settings): return []       # اعتبارسنجی تنظیمات

register_scenario("accept:x.mine", _scn)  # سناریوی پذیرش (اجباری)

REGISTRY.register(ModuleDecl(
    id="x.mine", name="…", kind="op",        # op | node | module | connector
    category="utility", version="1.0.0",      # | gateway | form_field | blueprint
    description="…",
    input_schema=(FieldSchema("k", "برچسب"),),
    output_schema=(FieldSchema("out", "خروجی"),),
    permissions=("x",), dependencies=("connector:telegram.api",),
    compatibility="2.0.0",
    validator=_validate, executor=_run,
    acceptance_tests=("accept:x.mine",),
))
# برای op: از engine2.ops import MODULE_OPS ; MODULE_OPS["x.mine"] = _run
# برای node: engine2.contracts.register(NodeSpec(...)) + MODULE_BEHAVIORS
```

هسته `engine2` هیچ تغییری نمی‌خواهد — تست
`test_custom_module_runs_without_engine_changes` همین را ثابت می‌کند.

## تست

```bash
python3 -m pytest tests/ -q                # ۲۱۶ تست سبز (شامل ۱۰۳ تست فاز ۵)
python3 -c "import azadi; print(azadi.boot_check()['ok'])"   # True
python3 -m azadi.demo                      # دموی شرط پایان
```
