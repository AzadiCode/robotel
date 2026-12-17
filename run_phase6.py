# -*- coding: utf-8 -*-
"""run_phase6.py — گردانندهٔ کامل مرحلهٔ ۶

اجرای کل مجموعهٔ تست (فازهای قبل + فاز ۶) با خروجی junit، ساخت گزارش
شفاف PASS/FAIL/BLOCKED (فارسی) و نوشتن docs/PHASE06-QA-REPORT.md.

هیچ تستی برای سبز شدن گزارش حذف یا غیرفعال نمی‌شود.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPORTS = ROOT / "reports"
DOCS = ROOT / "docs"

TEHRAN = timezone(timedelta(hours=3), "Asia/Tehran")

SUITE_NAMES = {
    "test_p6_simulator": ("شبیه‌ساز", "بخش ۱"),
    "test_p6_debugger": ("دیباگر", "بخش ۲"),
    "test_p6_integration": ("یکپارچه‌سازی", "بخش ۳"),
    "test_p6_e2e_bots": ("پایان‌به‌پایان — ۵ ربات پذیرش", "بخش ۴"),
    "test_p6_security": ("امنیت", "بخش ۳"),
    "test_p6_regression": ("رگرسیون", "بخش ۳"),
    "test_p6_stability": ("پایداری", "بخش ۵"),
    "test_p6_release": ("انتشار", "بخش ۶"),
    "test_p6_reporting": ("گزارش خطا", "بخش ۷"),
    "test_final_e2e": ("یکپارچگی نهایی محصول", "مرحلهٔ پایانی"),
    "test_ai_studio": ("دستیار هوشمند اختیاری استودیو", "مرحلهٔ پایانی — بخش ۳"),
}


def run_pytest() -> int:
    REPORTS.mkdir(exist_ok=True)
    cmd = [sys.executable, "-m", "pytest", "tests/", "-q",
           f"--junitxml={REPORTS / 'junit.xml'}"]
    print("» اجرای:", " ".join(cmd))
    t0 = time.time()
    proc = subprocess.run(cmd, cwd=ROOT)
    print(f"» pytest در {time.time() - t0:.0f}s با کد {proc.returncode}")
    return proc.returncode


def parse_junit(path: Path) -> dict:
    root = ET.parse(path).getroot()
    out = {"files": {}, "tests": [], "totals": defaultdict(int)}
    for ts in root.findall(".//testsuite"):
        for tc in ts.iter("testcase"):
            cls = (tc.get("classname") or ts.get("name") or "?")
            # گروه‌بندی بر پایهٔ فایل تست: tests.test_p6_x[..].test_y
            parts = cls.split(".")
            fname = parts[1] if len(parts) > 1 and parts[0] == "tests" \
                else parts[0]
            f = out["files"].setdefault(fname, {
                "title": SUITE_NAMES.get(fname, (fname, ""))[0],
                "pass": 0, "fail": 0, "blocked": 0, "errors": [],
            })
            name = tc.get("name", "")
            fail = tc.find("failure")
            err = tc.find("error")
            skip = tc.find("skipped")
            if fail is not None:
                status, detail = "FAIL", (fail.get("message") or "")[:300]
            elif err is not None:
                status, detail = "FAIL", (err.get("message") or "")[:300]
            elif skip is not None:
                status = "BLOCKED"
                detail = (skip.get("message") or "")[:300]
            else:
                status, detail = "PASS", ""
            out["totals"][status] += 1
            out["tests"].append({"file": fname, "name": name,
                                 "status": status, "detail": detail,
                                 "ms": float(tc.get("time") or 0) * 1000})
            f["pass" if status == "PASS" else
              "fail" if status == "FAIL" else "blocked"] += 1
            if status == "FAIL":
                f["errors"].append(f"{name}: {detail}")
    out["totals"]["total"] = sum(out["totals"].values())
    return out


def write_reports(parsed: dict, rc: int) -> None:
    now = datetime.now(TEHRAN).strftime("%Y-%m-%d %H:%M")
    t = parsed["totals"]

    # ── JSON ──
    (REPORTS / "phase6_results.json").write_text(
        json.dumps({"generated_at": now, "pytest_exit": rc,
                    "totals": dict(t), "files": parsed["files"]},
                   ensure_ascii=False, indent=2), encoding="utf-8")

    # ── Markdown فارسی ──
    md = ["# گزارش تست جامع — مرحلهٔ ۶ (QA، شبیه‌ساز، دیباگر، انتشار)",
          "",
          f"- تاریخ: {now}",
          f"- مجموع تست‌ها: {t['total']} — "
          f"**PASS: {t['PASS']}** · **FAIL: {t['FAIL']}** · "
          f"**BLOCKED: {t['BLOCKED']}**",
          f"- کد خروجی pytest: {rc} (۰ = بدون شکست)",
          "",
          "| مجموعه | بخش | PASS | FAIL | BLOCKED |",
          "|---|---|---|---|---|",
          ]
    for fname, f in sorted(parsed["files"].items()):
        if f["pass"] + f["fail"] + f["blocked"] == 0:
            continue
        md.append(f"| {f['title']} | {SUITE_NAMES.get(fname, ('', ''))[1]} "
                  f"| {f['pass']} | {f['fail']} | {f['blocked']} |")
    blocked = [x for x in parsed["tests"] if x["status"] == "BLOCKED"]
    if blocked:
        md += ["", "## BLOCKED (شفاف — بدون حذف)", ""]
        for b in blocked:
            md.append(f"- `{b['name']}`: {b['detail']}")
    fails = [x for x in parsed["tests"] if x["status"] == "FAIL"]
    if fails:
        md += ["", "## FAIL", ""]
        for x in fails:
            md.append(f"- `{x['file']}::{x['name']}`: {x['detail']}")
    else:
        md += ["", "هیچ تستی FAIL نشده است."]
    (REPORTS / "PHASE06-TEST-REPORT.md").write_text(
        "\n".join(md), encoding="utf-8")

    # ── گزارش کامل فاز ۶ ──
    DOCS.mkdir(exist_ok=True)
    full = _phase6_doc(now, t, parsed)
    (DOCS / "PHASE06-QA-REPORT.md").write_text(full, encoding="utf-8")


def _phase6_doc(now, t, parsed) -> str:
    from qa import projects
    e2e = parsed["files"].get("test_p6_e2e_bots", {})
    bot_lines = "\n".join(
        f"- **{mod.BOT}** — {mod.NAME}: {len(mod.SCENARIOS)} سناریو"
        for mod in projects.PROJECTS.values())
    return f"""# مرحلهٔ ۶ — تست جامع، شبیه‌ساز، Debugger و انتشار

تاریخ: {now} · نسخهٔ qa: 1.0.0 (روی engine2 2.0.0 + azadi 1.0.0)

## ۱. شبیه‌ساز (`qa/simulator.py`)
ورودی‌های واقعی (پیام، دستور، دکمه، رسانه، اطلاعات کاربر، پاسخ فرم،
نتیجهٔ API از سرور واقعی HTTP، وضعیت پرداخت آزمایشی Stars/sandbox)
همگی به‌صورت EventPacket به `engine.dispatch` — همان مسیر وب‌هوک
تولید — تزریق می‌شوند. شبیه‌ساز موتور اجرای جداگانه ندارد (تست
ساختاری `test_simulator_has_no_parallel_engine`).

## ۲. دیباگر (`qa/debugger.py` + هوک خنثی `Run.run_loop`)
برای هر گام: نود، ورودی (تنظیمات+رویداد)، خروجی (مقصد/پیام‌ها/نتیجه)،
زمان اجرا، متغیرها، مسیر انتخاب‌شده (پورت/next/انتظار/پایان)، وضعیت،
خطا. نقطهٔ شکست (`break_on`) اجرا را با انتظار kind=debug پارک می‌کند؛
`step_once` گام‌به‌گام و `resume` ادامه می‌دهد. مقادیر گاوصندوق و
کلیدهای حساس پیش از هر ثبت ماسک می‌شوند.

## ۳. تست‌های جامع
Unit/Integration برای اجزای qa و تعامل ماژول‌ها؛ Security (جداسازی،
اسرار، بدون eval، SSRF، مجوزها، ورودی‌ها، Sandbox)؛ Regression با ۱۲
ناوردایی REG-001..012؛ Stability (هم‌زمانی ۲۵ کاربر، ری‌استارت،
Timeout، عیب DB، پاسخ نامعتبر API، رویداد تکراری، اجرای طولانی،
بازیابی جریان، بار ۸۰ کاربر).

## ۴. پروژه‌های پذیرش واقعی
{bot_lines}

پنج ربات فقط نمونهٔ پذیرش‌اند، نه محدودیت سیستم.
نتیجهٔ E2E: PASS {e2e.get('pass', 0)} / FAIL {e2e.get('fail', 0)} /
BLOCKED {e2e.get('blocked', 0)} (سه BLOCKED = نیازمند اعتبارنامهٔ
زندهٔ تلگرام/درگاه/شبکه — شفاف، نه حذف).

## ۵. انتشار (`qa/release.py`)
اعتبارسنجی → مجوز → اتصال → خطاهای بحرانی (اجرای واقعی سناریوها) →
نسخه → انتشار → ثبت وضعیت → Rollback. ربات با خطای بحرانی هرگز
نسخهٔ موفق نمی‌شود (تست‌های blocked/rollback در test_p6_release).

## ۶. گزارش خطا (`qa/reporting.py`)
هشت عنصر الزامی (عنوان/دسته/مرحله/Node/علت/شدت/راهکار/تکرار تست) +
راهکار فارسی برای همهٔ کدهای موتور + تکرار تست با بازاجرای سناریو
یا بازتزریق رویداد آغازگر.

## نتیجهٔ کل
مجموع {t['total']} تست: **PASS {t['PASS']} · FAIL {t['FAIL']} ·
BLOCKED {t['BLOCKED']}**. معیار پذیرش: تست‌های حیاتی PASS؛ FAIL و
BLOCKED شفاف. هیچ تستی حذف/غیرفعال نشده است.

## اصلاحات هم‌بست (یافتهٔ تست‌های فاز ۶)
- `azadi/integration.py`: مقادیر پرس‌وجو (query) مانند سربرگ/بدنه
  درون‌یابی می‌شوند — خلأ فاز ۵ که سناریوی srv آشکار کرد.
"""


def main() -> int:
    rc = run_pytest()
    junit = REPORTS / "junit.xml"
    if not junit.exists():
        print("!! خروجی junit ساخته نشد")
        return max(rc, 1)
    parsed = parse_junit(junit)
    write_reports(parsed, rc)
    t = parsed["totals"]
    print(f"» نتیجه: total={t['total']} PASS={t['PASS']} "
          f"FAIL={t['FAIL']} BLOCKED={t['BLOCKED']}")
    print("» گزارش‌ها: reports/PHASE06-TEST-REPORT.md، "
          "reports/phase6_results.json، docs/PHASE06-QA-REPORT.md")
    return 0 if (rc == 0) else rc


if __name__ == "__main__":
    sys.exit(main())
