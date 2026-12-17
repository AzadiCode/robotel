# -*- coding: utf-8 -*-
"""qa/release.py — چرخه انتشار (فاز ۶، بخش ۶)

گام‌های ثابت:
  ۱) اعتبارسنجی پروژه (engine2 + طرح داده + تنظیمات ماژول‌ها)
  ۲) بررسی مجوزها (نقش عملیات‌ها، پرچم پرداخت، کارکنان/مالک)
  ۳) بررسی اتصال‌ها (دسترس‌پذیری سرویس‌های بیرونی نودهای وب)
  ۴) بررسی خطاهای بحرانی (اجرای سناریوهای پذیرش روی موتور واقعی)
  ۵) ایجاد نسخه (تصویر تغییرناپذیر سند)
  ۶) انتشار (بارگذاری در موتور + نسخهٔ فعال)
  ۷) ثبت وضعیت (تاریخچهٔ انتشار)
  ۸) امکان Rollback (بازگشت به نسخهٔ فعال قبلی)

قاعده محور: «ربات نباید با وجود خطای بحرانی به‌عنوان نسخه موفق منتشر
شود» — هر خطای بحرانی، انتشار را می‌بندد و نسخه‌ای فعال نمی‌شود.
"""
from __future__ import annotations

import json
import time

import azadi
from azadi.registry import REGISTRY

from .acceptance import run_scenario

__all__ = ["ReleasePipeline", "ReleaseStore"]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS qa_releases(
  release_id INTEGER PRIMARY KEY AUTOINCREMENT,
  bot TEXT NOT NULL, version INTEGER NOT NULL,
  doc TEXT NOT NULL, status TEXT NOT NULL,
  checks TEXT NOT NULL DEFAULT '[]', note TEXT DEFAULT '',
  active INTEGER NOT NULL DEFAULT 0,
  created_at REAL);
CREATE INDEX IF NOT EXISTS ix_qa_rel ON qa_releases(bot, version);
"""


def _now() -> float:
    return time.time()


class ReleaseStore:
    """تاریخچهٔ انتشار روی همان SQLite موتور."""

    def __init__(self, store):
        store.conn.executescript(_SCHEMA)
        self.conn = store.conn

    def next_version(self, bot: str) -> int:
        r = self.conn.execute(
            "SELECT COALESCE(MAX(version), 0) + 1 AS v FROM qa_releases "
            "WHERE bot=?", (bot,)).fetchone()
        return int(r["v"])

    def save(self, bot, version, doc, status, checks, note="",
             active=False) -> int:
        cur = self.conn.execute(
            "INSERT INTO qa_releases(bot, version, doc, status, checks, "
            "note, active, created_at) VALUES(?,?,?,?,?,?,?,?)",
            (bot, version, json.dumps(doc, ensure_ascii=False), status,
             json.dumps(checks, ensure_ascii=False), note,
             1 if active else 0, _now()))
        return int(cur.lastrowid)

    def set_active(self, bot: str, version: int) -> None:
        self.conn.execute(
            "UPDATE qa_releases SET active=0 WHERE bot=?", (bot,))
        self.conn.execute(
            "UPDATE qa_releases SET active=1 WHERE bot=? AND version=?",
            (bot, version))

    def history(self, bot: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT release_id, version, status, checks, note, active, "
            "created_at FROM qa_releases WHERE bot=? ORDER BY version",
            (bot,)).fetchall()
        return [{"release_id": r["release_id"], "version": r["version"],
                 "status": r["status"],
                 "checks": json.loads(r["checks"] or "[]"),
                 "note": r["note"], "active": bool(r["active"]),
                 "created_at": r["created_at"]} for r in rows]

    def active_doc(self, bot: str) -> dict | None:
        r = self.conn.execute(
            "SELECT doc FROM qa_releases WHERE bot=? AND active=1 "
            "ORDER BY version DESC LIMIT 1", (bot,)).fetchone()
        return json.loads(r["doc"]) if r else None

    def previous_published(self, bot: str, before_version: int) -> dict | None:
        r = self.conn.execute(
            "SELECT version, doc FROM qa_releases WHERE bot=? AND "
            "status='published' AND version<? ORDER BY version DESC LIMIT 1",
            (bot, before_version)).fetchone()
        return (json.loads(r["doc"]), r["version"]) if r else (None, None)


class ReleasePipeline:
    """چرخهٔ کامل انتشار برای یک پروژه روی موتور واقعی."""

    def __init__(self, engine, project_module=None, *,
                 connection_checker=None):
        self.engine = engine
        self.module = project_module
        self.store = ReleaseStore(engine.store)
        self._checker = connection_checker

    # ═══════════════ گام ۲: مجوزها ═══════════════
    def check_permissions(self, doc: dict) -> list[dict]:
        issues: list[dict] = []

        def add(code, msg, sev, node=None):
            issues.append({"code": code, "severity": sev, "msg": msg,
                           "node": node})

        staff = [str(s) for s in
                 ((doc.get("settings") or {}).get("desk") or {}).get("staff")
                 or []]
        owner = str(doc.get("owner") or "")
        payments_on = bool((doc.get("meta") or {}).get("payments"))
        uses_payments = False
        for wf in doc.get("workflows") or []:
            for nid, node in (wf.get("nodes") or {}).items():
                t = node.get("type") or ""
                decl = REGISTRY.try_get("node", t)
                ops = ((node.get("settings") or {}).get("ops") or []) \
                    if t == "data.op" else []
                roles = []
                if decl is not None:
                    roles.append(str((decl.access or {}).get("role") or "user"))
                    if (decl.category or "") == "payment":
                        uses_payments = True
                for o in ops:
                    d2 = REGISTRY.try_get("op", str(o.get("op") or ""))
                    if d2 is not None:
                        roles.append(str((d2.access or {}).get("role")
                                         or "user"))
                        if (d2.category or "") == "payment":
                            uses_payments = True
                if "staff" in roles and not staff and not owner:
                    add("PERM.NO_STAFF",
                        f"{nid}: عملیات نیازمند نقش staff اما نه کارمندی "
                        "تعریف شده و نه مالکی هست", "error", nid)
                elif "staff" in roles and not staff:
                    add("PERM.OWNER_ONLY",
                        f"{nid}: عملیات staff فقط با مالک کار می‌کند "
                        "(کارکنان خالی است)", "warn", nid)
        if uses_payments and not payments_on:
            add("PERM.PAYMENTS_OFF",
                "پرداخت استفاده می‌شود اما meta.payments خاموش است", "error")
        if not (doc.get("bot") or {}).get("publish", {}).get("username"):
            add("PERM.NO_USERNAME", "نام کاربری انتشار تعیین نشده", "warn")
        return issues

    # ═══════════════ گام ۳: اتصال‌ها ═══════════════
    def _integ_urls(self, doc: dict) -> list[str]:
        urls = []
        for wf in doc.get("workflows") or []:
            for node in (wf.get("nodes") or {}).values():
                if node.get("type") in ("integ.request", "integ.call"):
                    u = str((node.get("settings") or {}).get("url") or "")
                    if u:
                        urls.append(u.split("{", 1)[0].split("?", 1)[0])
        return sorted(set(urls))

    async def check_connections(self, doc: dict) -> list[dict]:
        issues = []
        for url in self._integ_urls(doc):
            ok, detail = await self._ping(url)
            if not ok:
                issues.append({"code": "CONN.DOWN",
                               "severity": "error",
                               "msg": f"سرویس بیرونی در دسترس نیست: {url}",
                               "node": None})
        return issues

    async def _ping(self, url: str) -> tuple[bool, str]:
        if self._checker is not None:
            try:
                return bool(await self._checker(url)), "checker"
            except Exception as e:                      # noqa: BLE001
                return False, repr(e)
        try:
            res = await self.engine.http.get(url)
            return res.status < 500, f"HTTP {res.status}"
        except Exception as e:                          # noqa: BLE001
            return False, repr(e)

    # ═══════════════ گام ۴: خطاهای بحرانی ═══════════════
    async def check_critical(self, doc: dict, scenarios=None) -> list[dict]:
        """اجرای سناریوهای پذیرش روی موتور واقعیِ تازه — با سند کاندید."""
        if scenarios is None:
            scenarios = getattr(self.module, "SCENARIOS", None) or []
        issues = []
        for scn in scenarios:
            if scn.requires is not None:
                continue                        # BLOCKED برای انتشار بحرانی نیست
            out = await run_scenario(self.module, scn, doc=doc)
            if out["status"] == "FAIL":
                issues.append({
                    "code": "CRIT.SCENARIO_FAILED", "severity": "critical",
                    "msg": f"سناریوی پذیرش «{scn.id}» شکست خورد: "
                           f"{out['error']}", "node": None})
        return issues

    # ═══════════════ چرخهٔ کامل ═══════════════
    async def run(self, doc: dict, *, note: str = "",
                  scenarios="default", skip_scenarios=False) -> dict:
        steps: list[dict] = []

        def step(name, ok, detail=""):
            steps.append({"step": name, "ok": bool(ok), "detail": detail})
            return ok

        # ۱) اعتبارسنجی
        rep = azadi.validate_project(self.engine, doc)
        errs = [i for i in rep.get("issues", [])
                if i.get("severity") == "error"]
        if not step("validate", rep.get("ok"),
                    f"{len(errs)} خطا" if errs else "ساختار و طرح معتبر"):
            return self._blocked(doc, steps, errs, note)

        # ۲) مجوزها
        perm = self.check_permissions(doc)
        perm_err = [i for i in perm if i["severity"] == "error"]
        if not step("permissions", not perm_err,
                    "; ".join(i["msg"] for i in perm_err) or
                    f"{len(perm)} هشدار" if perm else "مجوزها کامل"):
            return self._blocked(doc, steps, perm_err, note)

        # ۳) اتصال‌ها
        conn = await self.check_connections(doc)
        if not step("connections", not conn,
                    "; ".join(i["msg"] for i in conn) or
                    "همهٔ سرویس‌ها در دسترس‌اند"):
            return self._blocked(doc, steps, conn, note)

        # ۴) خطاهای بحرانی — اجرای واقعی سناریوها
        if skip_scenarios:
            step("critical", True, "صرف‌نظر صریح (فراخوان تست)")
        else:
            scns = scenarios if scenarios != "default" else None
            crit = await self.check_critical(doc, scns)
            if not step("critical", not crit,
                        "; ".join(i["msg"] for i in crit) or
                        "همهٔ سناریوهای پذیرش سبز"):
                return self._blocked(doc, steps, crit, note)

        # ۵) ایجاد نسخه
        bot = str(doc.get("id"))
        version = self.store.next_version(bot)
        step("version", True, f"نسخهٔ v{version} ساخته شد")

        # ۶) انتشار — بارگذاری در موتور و فعال‌سازی
        loaded = self.engine.load_project(doc)
        ok_pub = bool(loaded.get("ok"))
        step("publish", ok_pub, "سند در موتور بارگذاری و فعال شد"
             if ok_pub else "بارگذاری موتور ناموفق")
        if not ok_pub:
            self.store.save(bot, version, doc, "failed", steps, note)
            return {"ok": False, "status": "failed", "version": version,
                    "steps": steps, "issues": errs}

        # ۷) ثبت وضعیت
        self.store.save(bot, version, doc, "published", steps, note,
                        active=True)
        self.store.set_active(bot, version)
        step("record", True, "وضعیت انتشار ثبت شد")

        return {"ok": True, "status": "published", "version": version,
                "steps": steps, "issues": perm}

    def _blocked(self, doc, steps, issues, note) -> dict:
        """خطای بحرانی → انتشار بسته می‌شود؛ نسخه‌ای فعال نمی‌شود."""
        bot = str(doc.get("id"))
        version = self.store.next_version(bot)
        self.store.save(bot, version, doc, "blocked", steps, note)
        steps.append({"step": "publish", "ok": False,
                      "detail": "انتشار با خطای بحرانی بسته شد"})
        return {"ok": False, "status": "blocked", "version": version,
                "steps": steps, "issues": issues}

    # ═══════════════ گام ۸: بازگشت ═══════════════
    def rollback(self, bot: str, *, reason: str = "") -> dict:
        cur = self.conn_active(bot)
        if cur is None:
            return {"ok": False, "error": "نسخهٔ فعالی برای بازگشت نیست"}
        cur_version = cur
        prev_doc, prev_version = self.store.previous_published(bot, cur_version)
        if prev_doc is None:
            return {"ok": False, "error":
                    "نسخهٔ منتشرشدهٔ قبلی‌ای برای بازگشت وجود ندارد"}
        loaded = self.engine.load_project(prev_doc)
        if not loaded.get("ok"):
            return {"ok": False, "error": "بازگشت ناموفق: سند قبلی نامعتبر"}
        self.store.set_active(bot, prev_version)
        self.store.save(bot, self.store.next_version(bot), prev_doc,
                        "rolled_back",
                        [{"step": "rollback", "ok": True,
                          "detail": f"از v{cur_version} به v{prev_version}"}],
                        note=reason)
        return {"ok": True, "from": cur_version, "to": prev_version,
                "doc": prev_doc}

    def conn_active(self, bot: str) -> int | None:
        r = self.store.conn.execute(
            "SELECT version FROM qa_releases WHERE bot=? AND active=1 "
            "ORDER BY version DESC LIMIT 1", (bot,)).fetchone()
        return int(r["version"]) if r else None

    # سازگاری نام قدیمی
    def history(self, bot: str):
        return self.store.history(bot)
