# -*- coding: utf-8 -*-
"""qa/reporting.py — گزارش خطا (فاز ۶، بخش ۷)

برای هر خطا، هشت عنصر الزامی:
  عنوان · دسته · مرحله · Node · علت · شدت · راهکار · امکان تکرار تست

«امکان تکرار تست»: هر گزارش یا به سناریوی پذیرش وصل است (بازاجرای
سناریو) یا به رویداد آغازگر اجرا (بازتزریق همان رویداد با update_id
تازه به همان موتور) — retest نتیجهٔ جدید را ثبت می‌کند.
"""
from __future__ import annotations

import json
import time
import uuid

from engine2.errors import ErrCode

__all__ = ["ErrorReports", "SOLUTIONS", "entry_of_error"]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS qa_errors(
  eid TEXT PRIMARY KEY, bot TEXT, run_id TEXT, node TEXT,
  code TEXT, title TEXT, category TEXT, stage TEXT, cause TEXT,
  severity TEXT, solution TEXT, retest TEXT,
  retest_count INTEGER DEFAULT 0, retest_last TEXT DEFAULT '',
  created_at REAL);
CREATE INDEX IF NOT EXISTS ix_qa_err ON qa_errors(bot, created_at);
"""

# ── دسته/مرحله بر پایهٔ کد ──────────────────────────────────
_CATEGORIES = {
    "E_RUN_": ("engine", "execution"),
    "E_WAIT_": ("engine", "execution"),
    "E_QUEUE_": ("engine", "dispatch"),
    "E_DUPLICATE": ("engine", "dispatch"),
    "E_NODE_": ("engine", "execution"),
    "E_OP_": ("data", "validation"),
    "E_CONN_": ("integration", "integration"),
    "E_HTTP_": ("integration", "integration"),
    "E_ACCESS_": ("security", "security"),
    "E_SUBFLOW": ("engine", "execution"),
    "E_CANCELLED": ("engine", "execution"),
    "NODE.": ("engine", "validation"),
    "OP.": ("data", "validation"),
}

# ── راهکار عملی برای هر کد (فارسی) ─────────────────────────
SOLUTIONS = {
    ErrCode.E_RUN_BUDGET_HOPS:
        "جریان را کوتاه‌تر کنید یا حلقه‌ها را بشکنید؛ سقف پرش هر اجرا ۲۰ است.",
    ErrCode.E_RUN_BUDGET_OPS:
        "تعداد عملیات هر نود/پورت را کم کنید (سقف ۶۰ عملیات در هر اجرا).",
    ErrCode.E_RUN_TIMEOUT:
        "کارهای طولانی را به flow.wait یا تایمر بسپارید؛ دیوار همگن ۱۰ ثانیه است.",
    ErrCode.E_RUN_TG_QUOTA:
        "تعداد پیام‌های هر اجرا را کم کنید (سقف ۳۰ فراخوانی تلگرام).",
    ErrCode.E_WAIT_EXPIRED:
        "برای انتظارها پورت on_timeout تعریف کنید یا مهلت را افزایش دهید.",
    ErrCode.E_OP_RETRY_EXHAUSTED:
        "سرویس بیرونی را بررسی کنید؛ تلاش مجدد و مسیر on_error را در نود تنظیم کنید.",
    ErrCode.E_CONN_TIMEOUT:
        "مهلت درخواست را بالا ببرید (تا ۸ ثانیه) یا سرویس مقصد را سریع‌تر کنید.",
    ErrCode.E_CONN_HOST:
        "نشانی را بررسی کنید: فقط HTTPS روی هاست عمومی مجاز است (SSRF).",
    ErrCode.E_SUBFLOW_DEPTH:
        "عمق فراخوانی زیرجریان‌ها را به کمتر از ۳ کاهش دهید.",
    ErrCode.E_NODE_EXEC:
        "تنظیمات نود را بررسی کنید؛ جزئیات در فیلد علت و رکورد اجرا هست.",
    ErrCode.E_QUEUE_OVERFLOW:
        "صف رویداد چت پر است (۳)؛ اجرای فعال را ببندید یا رویدادها را کمتر کنید.",
    ErrCode.E_CANCELLED:
        "اجرا با درخواست کاربر/ادمین لغو شد؛ نیازی به اصلاح نیست.",
    ErrCode.E_DUPLICATE_EVENT:
        "رویداد تکراری رد شد — رفتار سالم موتور است.",
    ErrCode.E_OP_VALIDATION:
        "مقدار ورودی را با طرح جدول/فیلد هم‌خوان کنید (نوع/الگو/یکتایی).",
    ErrCode.E_ACCESS_DENIED:
        "نقش فراخوان کافی نیست؛ کاربر را به کارکنان اضافه کنید یا دستور را محدود کنید.",
    ErrCode.E_NODE_NOT_FOUND:
        "گراف جریان خراب است؛ نود/جریان مقصد را بسازید یا یال را اصلاح کنید.",
    ErrCode.E_HTTP_QUOTA:
        "سهمیه روزانهٔ درخواست بیرونی (۲۰۰) پر شده؛ فردا یا با سهمیهٔ بیشتر.",
    ErrCode.NODE_TYPE_UNKNOWN:
        "نوع نود در رجیستری فعال نیست؛ نوع مجاز را از کاتالوگ انتخاب کنید.",
    ErrCode.NODE_SETTING_INVALID:
        "تنظیمات نود را مطابق schema همان نوع اصلاح کنید.",
    ErrCode.NODE_DANGLING_TARGET:
        "یال به نود ناموجود اشاره می‌کند؛ مقصد را بسازید یا یال را پاک کنید.",
    ErrCode.NODE_VAR_UNDECLARED:
        "متغیر را در data.vars پروژه اعلان کنید.",
    ErrCode.NODE_LIMIT_EXCEEDED:
        "سقف ساخت پروژه (نود/پورت/دکمه) رعایت نشده؛ پروژه را سبک‌تر کنید.",
    ErrCode.NODE_PORT_CONFLICT:
        "شناسه پورت‌ها تکراری است؛ شناسه‌های یکتا بدهید.",
    ErrCode.NODE_PREREQ_MISSING:
        "پیش‌نیاز نوع نود (مثل external_http) فعال نیست.",
    ErrCode.NODE_LOOP_ORPHAN:
        "پرش بازگشتی غیررسمی به حلقه؛ از پورت بدنهٔ flow.loop استفاده کنید.",
    ErrCode.NODE_SUBFLOW_RECURSION:
        "فراخوانی بازگشتی جریان‌ها مجاز نیست.",
    ErrCode.NODE_UNREACHABLE:
        "نود از نقطهٔ ورود در دسترس نیست؛ یال ورودی اضافه کنید.",
    ErrCode.NODE_DEAD_END:
        "نود بدون خروجی است؛ next یا پورت تعریف کنید.",
    ErrCode.NODE_VAR_READ_NEVER_SET:
        "متغیری خوانده می‌شود که هیچ‌جا نوشته نمی‌شود؛ مقدار اولیه بدهید.",
}


def _classify(code: str) -> tuple[str, str]:
    for prefix, pair in _CATEGORIES.items():
        if code.startswith(prefix):
            return pair
    return "engine", "execution"


def entry_of_error(rec: dict, *, bot="", run_id="", node=None,
                   scenario_id=None) -> dict:
    """رکورد خطا (ErrCode.record یا دیکشنری مشابه) → عنصر گزارش ۸فیلدی."""
    code = str(rec.get("code") or "E_NODE_EXEC")
    category, stage = _classify(code)
    try:
        solution = SOLUTIONS.get(ErrCode(code),
                                 "جزئیات را در رکورد اجرا و لاگ موتور ببینید.")
    except ValueError:
        solution = "جزئیات را در رکورد اجرا و لاگ موتور ببینید."
    return {
        "id": "err_" + uuid.uuid4().hex[:10],
        "title": f"{code} — {rec.get('msg', '')[:80]}",
        "category": category,
        "stage": stage if not scenario_id else "acceptance",
        "node": node or rec.get("node"),
        "cause": str(rec.get("msg") or "")[:300],
        "severity": str(rec.get("severity") or "error"),
        "solution": solution,
        "retest": {"available": True,
                   "scenario": scenario_id,
                   "run_id": run_id},
        "bot": bot, "run_id": run_id, "code": code,
        "diag": rec.get("diag") or {},
        "ts": round(time.time(), 3),
    }


class ErrorReports:
    """گزارش خطای موتور — ثبت/پرس‌وجو/تکرار تست."""

    def __init__(self, engine):
        self.engine = engine
        engine.store.conn.executescript(_SCHEMA)
        self.conn = engine.store.conn
        self._retests: dict[str, object] = {}    # eid → closure

    # ═══════════════ ثبت ═══════════════
    def record(self, rec: dict, *, bot="", run_id="", node=None,
               scenario_id=None, retest_fn=None) -> dict:
        entry = entry_of_error(rec, bot=bot, run_id=run_id, node=node,
                               scenario_id=scenario_id)
        self.conn.execute(
            "INSERT OR REPLACE INTO qa_errors(eid, bot, run_id, node, code, "
            "title, category, stage, cause, severity, solution, retest, "
            "retest_count, retest_last, created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,0,'',?)",
            (entry["id"], bot, run_id, entry["node"], entry["code"],
             entry["title"], entry["category"], entry["stage"],
             entry["cause"], entry["severity"], entry["solution"],
             json.dumps(entry["retest"], ensure_ascii=False),
             entry["ts"]))
        if retest_fn is not None:
            self._retests[entry["id"]] = retest_fn
        return entry

    def from_run(self, run_row: dict) -> dict | None:
        """اجرای failed → عنصر گزارش (اگر خطا داشته باشد)."""
        err = (run_row.get("state") or {}).get("error")
        if not err:
            return None
        return self.record(err, bot=run_row.get("bot"),
                           run_id=run_row.get("run_id"))

    def scan(self, bot: str | None = None) -> list[dict]:
        """همهٔ اجراهای failed موتور → گزارش."""
        out = []
        for row in self.engine.store.all_runs(bot):
            if row.get("status") == "failed":
                e = self.from_run(row)
                if e:
                    out.append(e)
        return out

    def record_scenario_failure(self, scn, result: dict) -> dict:
        """شکست سناریوی پذیرش → گزارش با تکرارِ همان سناریو."""
        async def _retest():
            from .acceptance import run_scenario
            from . import projects as _pj
            mod = _pj.PROJECTS.get(scn.bot)
            out = await run_scenario(mod, scn)
            return {"status": out["status"], "error": out["error"]}
        rec = {"code": "CRIT.SCENARIO_FAILED", "msg":
               f"سناریوی «{scn.id} — {scn.title}» شکست خورد: "
               f"{result.get('error')}", "severity": "critical"}
        return self.record(rec, bot=scn.bot, node=None,
                           scenario_id=scn.id, retest_fn=_retest)

    # ═══════════════ پرس‌وجو ═══════════════
    def entries(self, bot: str | None = None) -> list[dict]:
        q = ("SELECT * FROM qa_errors" +
             (" WHERE bot=?" if bot else "") + " ORDER BY created_at")
        rows = self.conn.execute(q, (bot,) if bot else ()).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["retest"] = json.loads(d.get("retest") or "{}")
            out.append(d)
        return out

    def summary(self, bot: str | None = None) -> dict:
        es = self.entries(bot)
        by_sev: dict[str, int] = {}
        by_cat: dict[str, int] = {}
        for e in es:
            by_sev[e["severity"]] = by_sev.get(e["severity"], 0) + 1
            by_cat[e["category"]] = by_cat.get(e["category"], 0) + 1
        return {"total": len(es), "by_severity": by_sev,
                "by_category": by_cat}

    # ═══════════════ تکرار تست ═══════════════
    async def retest(self, eid: str) -> dict:
        """بازاجرای سناریو/رویداد آغازگر — نتیجهٔ تازه ثبت می‌شود."""
        rows = self.conn.execute(
            "SELECT * FROM qa_errors WHERE eid=?", (eid,)).fetchall()
        if not rows:
            return {"ok": False, "error": "گزارشی با این شناسه نیست"}
        e = dict(rows[0])
        fn = self._retests.get(eid)
        if fn is not None:
            try:
                res = await fn()
                status = res.get("status", "?")
            except Exception as ex:                        # noqa: BLE001
                res, status = {"error": repr(ex)}, "FAIL"
        elif e.get("run_id"):
            res = await self._redispatch(e)
            status = res.get("status", "?")
        else:
            return {"ok": False, "error": "تکرار تست برای این گزارش "
                                          "تعریف نشده است"}
        self.conn.execute(
            "UPDATE qa_errors SET retest_count=retest_count+1, "
            "retest_last=? WHERE eid=?",
            (json.dumps({"at": round(time.time(), 3), "status": status},
                        ensure_ascii=False), eid))
        return {"ok": True, "eid": eid, "result": res, "status": status}

    async def _redispatch(self, e: dict) -> dict:
        """اجرای دوبارهٔ همان رویداد آغازگر با update_id تازه."""
        row = self.engine.store.get_run(e["run_id"])
        if not row:
            return {"status": "ERROR", "error": "اجرای مبدأ پاک شده است"}
        from engine2.events import EventPacket
        snap = row.get("trigger_event") or {}
        ev = EventPacket(
            type=row.get("trigger_type") or snap.get("type") or "tg.start",
            bot=row["bot"], chat=row["chat"], uid=row["uid"],
            user=snap.get("user") or {}, payload=snap.get("payload") or {},
            source="tg", update_id=int(time.time()) % 1_000_000_000,
            auth={"verified": True, "method": "secret"})
        res = await self.engine.dispatch(ev)
        new_run = self.engine.store.get_run(res.run_id) if res.run_id else None
        return {"status": new_run["status"] if new_run else res.action,
                "run_id": res.run_id, "action": res.action}
