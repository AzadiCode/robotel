# engine2 — Universal Workflow Engine (نسخه ۲)

موتور واقعی اجرای جریان‌های قابل ترکیب — پیاده‌سازی دقیق قراردادهای
تأییدشده سند فاز ۲ (NC-1 قرارداد نود، WC-1 قرارداد جریان، موتور
رویداد بخش ۶، موتور داده بخش ۷، PDM 2) و مصرف‌کنندهٔ همان سند
پروژه‌ای که استودیوی فاز ۳ ذخیره می‌کند.

**بدون AI، بدون قالب از پیش‌ساخته** — منطق از ترکیب نودها ساخته می‌شود.

## معماری (۱۵ ماژول، بدون وابستگی بیرونی)

```
engine2/
  contracts.py  ← رجیستری NC-1 (۱۱ نوع نود) + اعتبارسنجی PDM 2 (جدول ۹)
  limits.py     ← بودجه‌های سخت اجرا (جدول ۱۳) + سقف‌های پایین‌آوردنی
  lang.py       ← زبان مشترک: شرط کلی، درون‌یابی {var}، محاسبه AST امن
  errors.py     ← کدهای خطا (جدول ۱۲) + رکورد امن خطا
  events.py     ← پاکت رویداد (۶.۱) + نرمال‌ساز آپدیت تلگرام (جدول ۱۴)
  dispatcher.py ← توزیع‌کننده با ترتیب ثابت ۶.۴ + صف چت ۳تایی
  runtime.py    ← ماشین حالت Run: چرخه گام WC-1، انتظار، زیرجریان، خطا
  nodes.py      ← رفتار نودها + تغذیه انتظارها (دکمه/فرم/پرسش/الگو/پرداخت)
  ops.py        ← اجراکننده عملیات (جدول ۸) با کلاس‌های idempotency
  scopes.py     ← دامنه‌های داده (جدول ۱۶) + ۲۴ توکار (جدول ۱۷) + Sandbox
  store.py      ← ذخیره‌گاه SQLite/WAL: runs، uvars/cvars/gvars، recs، idem
  transport.py  ← درگاه تلگرام (Protocol) + FakeTransport + ترابور HTTP
  httpio.py     ← کانکتور امن IC-1: HTTPS، پرهیز SSRF، مهلت ۸s، سهمیه
  scheduler.py  ← تیک انقضای انتظارها + یادآورها (sys.schedule)
  engine.py     ← نمای یکپارچه UniversalEngine
```

## شروع سریع

```python
from engine2 import UniversalEngine, FakeTransport

engine = UniversalEngine(db="azadi.db", transport=FakeTransport())

# ۱) بارگذاری سند PDM 2 (خروجی استودیو) با اعتبارسنجی کامل
report = engine.load_project(pdm2_doc)
assert report["ok"], report["issues"]

# ۲) توزیع رویداد (آپدیت خام تلگرام یا پاکت ساخته‌شده)
res = await engine.dispatch({"update_id": 1, "message": {...}}, bot="b1")
print(res.action, res.run_id)          # started  b1:101:1

# ۳) زمان‌بند (در حلقه تولید: هر چند ثانیه)
await engine.tick()

# ۴) مشاهده/لغو/بازیابی
engine.run_view(res.run_id)
await engine.cancel_run(res.run_id, "دلیل")
await engine.recover()                  # پس از ری‌استارت فرایند
```

## چرخه گام (WC-1 ۵.۳) — برای هر نود به‌ترتیب

1. عملیات `on_entry` (≤۶)؛
2. رفتار اصلی نوع نود؛
3. پورت‌های خودکار به‌ترتیب اظهار — نخستین شرط برقرار برنده است؛
4. پورت‌های کاربری → `waiting` (وضعیت کامل ماندگار می‌شود)؛
5. `next`؛ پایان زنجیره → دور بعدی حلقه / بازگشت زیرجریان / پایان.

## نگاشت نودهای فاز ۴ ← قرارداد فاز ۲

| فاز ۴ خواست | پیاده‌سازی engine2 |
|---|---|
| Trigger | نقاط استاندارد `bot.runtime` (start/commands/fallback) + Bindingهای `events[]` + `flow.wait` در میانه جریان |
| Message | `ui.message` با `op: send\|edit\|delete` |
| Condition | `flow.router` با یک پورت خودکار (true/false) |
| Switch | `flow.router` با چند پورت خودکار (اولویت اظهار) |
| Variable | `data.op` با `var.set/add/clear/random/pick/calc` و `chat.*` |
| Database | `data.op` با `table.insert/get/update/inc/remove/search` |
| Delay | `flow.wait` با `capture: none` + `on_timeout` |
| Loop | `flow.loop` (بدنه بدون یال بازگشتی، سقف ۵۰، `run.i`، `break_when`) |
| Subflow | `flow.call` + `flow.return` (پشته ≤۳، `args.*`، `run.result`) |
| API | `integ.call` (HTTPS، ۸s، تلاش‌مجدد یک‌باره، سهمیه ۲۰۰/روز) |
| Error Handler | پورت ضمنی `on_error` + سیاست `on_error` نود + `exec.error_policy` + نود `flow.error` |

دامنه‌های داده: execution = `run.*`، user = uvars، chat = cvars،
project = `bot.global` (gvars) — ترتیب تفکیک عین v1:
`builtin ← bot.global ← user ← chat ← پیش‌فرض اعلان‌شده`.

وضعیت‌ها: `pending | running | waiting | completed | failed | cancelled`
(نگاشت فاز ۲: done=completed، error=failed).

## امنیت (فاز ۴ بخش ۷)

- هیچ `eval`/اجرای کد دلخواه — `var.calc` فقط AST حسابی محدود (پورت v1)؛
- حلقه نامحدود ناممکن: سقف ۵۰ تکرار + بودجه ۲۰ پرش/۶۰ عملیات/۱۰ثانیه؛
- HTTP: فقط HTTPS + هاست عمومی (حفاظت SSRF با بررسی DNS)، مهلت ۸ ثانیه،
  سقف پاسخ، بدون دنبال‌کردن تغییر مسیر، سهمیه ۲۰۰/روز/بات؛
- جداسازی کامل داده کاربران (کلید bot+uid در همه کوئری‌ها)؛
- کنترل دسترسی سه‌لایه جداول (دامنه + مجوز طرح + نقش فراخوان)؛
- حذف تکراری update_id (۴۸ ساعت) + idempotency کلیددار پرداخت/یادآور؛
- عمق زیرجریان ≤ ۳ + رد ایستای چرخه فراخوانی؛
- کلید یکتای رویداد پایدار بین فرایندها (hashlib، نه hash پاشور).

## تست

```bash
python -m pytest tests/test_engine2_units.py tests/test_engine2_acceptance.py -q
# ۵۰ تست: ۳۵ واحد + ۱۲ سناریوی الزامی فاز ۴ + ۳ مکمل
```

هر نوع نود در رجیستری شناسه سناریوی پذیرش دارد (فیلد اجباری
`test` — NC-1 ۴.۷) و ثبت بدون آن رد می‌شود.
