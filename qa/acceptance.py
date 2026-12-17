# -*- coding: utf-8 -*-
"""qa/acceptance.py — گرداننده سناریوهای پذیرش (فاز ۶، بخش ۴)

هر سناریو روی یک موتور واقعیِ تازه (SQLite حافظه‌ای + ترابور آزمایشی
تلگرام + azadi.install + سرور HTTP محلی) اجرا می‌شود — نه mock، نه
بررسی اسمی: همان مسیر تولید، همان اعتبارسنجی، همان حذف تکراری.

وضعیت هر سناریو:
  PASS    — کل سناریو بدون خطا اجرا شد؛
  FAIL    — ادعای سناریو برقرار نبود (AssertionError/خطا)؛
  BLOCKED — پیش‌نیاز خارجی (توکن واقعی/شبکه) موجود نیست — شفاف، نه حذف.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from types import SimpleNamespace

import azadi
from engine2 import SafeHttpClient, UniversalEngine
from engine2.httpio import SafeHttpClient as _SHC          # noqa: F401
from azadi.telegram import FakeTelegramTransport

from .httpstub import HttpStub
from .simulator import Simulator

__all__ = ["Scenario", "run_scenario", "run_all", "make_engine"]


@dataclass
class Scenario:
    id: str
    title: str
    bot: str
    fn: object                       # async fn(ctx) → None (ادعا داخلش)
    description: str = ""
    critical: bool = True            # شکستش انتشار را می‌بندد
    requires: object = None          # () → دلیل BLOCKED یا None


def make_engine(db=":memory:", *, http_timeout=3) -> UniversalEngine:
    """موتور واقعی آزمایشی — فاز ۵ نصب، ترابور تله‌گرام آزمایشی."""
    eng = UniversalEngine(
        db=db, transport=FakeTelegramTransport(),
        http=SafeHttpClient(allow_private_hosts=True, timeout_s=http_timeout))
    azadi.install(eng, secret="qa-phase6-secret")
    return eng


async def run_scenario(module, scn: Scenario, *,
                       engine: UniversalEngine | None = None,
                       http: HttpStub | None = None,
                       reports=None, doc: dict | None = None) -> dict:
    """اجرای یک سناریو روی موتور واقعی؛ خروجی وضعیت شفاف.

    doc=None → سند از module.build ساخته می‌شود؛ doc مشخص → همان سند
    کاندید (مسیر چرخهٔ انتشار) اجرا می‌شود.
    """
    out = {"id": scn.id, "title": scn.title, "bot": scn.bot,
           "critical": scn.critical, "status": None, "error": None,
           "ms": 0.0}
    reason = None
    if scn.requires is not None:
        try:
            reason = scn.requires()
        except Exception as e:                              # noqa: BLE001
            reason = repr(e)
    if reason:
        out.update(status="BLOCKED", error=reason)
        return out

    t0 = time.time()
    own = engine is None
    try:
        if own:
            engine = make_engine()
        http = http if http is not None else HttpStub()
        http_started = http._srv is None
        if http_started:
            http.start()
        try:
            if doc is None:
                doc = module.build(base_url=http.url(""))
            rep = azadi.load_project(engine, doc)
            if not rep.get("ok"):
                raise AssertionError(
                    "سند پروژه اعتبارسنجی نشد: " +
                    "; ".join(i.get("msg", "") for i in rep.get("issues", [])
                              if i.get("severity") == "error"))
            sim = Simulator(engine, doc["id"])
            ctx = SimpleNamespace(engine=engine, sim=sim, doc=doc,
                                  http=http, scenario=scn)
            await scn.fn(ctx)
        finally:
            if http_started:
                http.stop()
        out["status"] = "PASS"
    except AssertionError as e:
        out.update(status="FAIL", error=str(e) or repr(e))
    except Exception as e:                                  # noqa: BLE001
        out.update(status="FAIL", error=repr(e))
    finally:
        if own and engine is not None:
            try:
                engine.store.close()
            except Exception:                              # noqa: BLE001
                pass
    out["ms"] = round((time.time() - t0) * 1000, 1)
    if reports is not None and out["status"] == "FAIL":
        reports.record_scenario_failure(scn, out)
    return out


async def run_all(module, scenarios: list[Scenario] | None = None,
                  *, reports=None) -> dict:
    """اجرای همه سناریوهای یک پروژه پذیرش — گزارش شفاف."""
    scns = scenarios if scenarios is not None else module.SCENARIOS
    results = []
    for scn in scns:
        results.append(await run_scenario(module, scn, reports=reports))
    passed = [r for r in results if r["status"] == "PASS"]
    failed = [r for r in results if r["status"] == "FAIL"]
    blocked = [r for r in results if r["status"] == "BLOCKED"]
    return {
        "bot": getattr(module, "BOT", ""),
        "name": getattr(module, "NAME", ""),
        "total": len(results), "passed": len(passed),
        "failed": len(failed), "blocked": len(blocked),
        "results": results,
        "ok": not failed,
    }
