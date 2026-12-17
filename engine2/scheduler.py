# -*- coding: utf-8 -*-
"""engine2/scheduler.py — زمان‌بند

دو منبع زمان دارند:
  • انقضای انتظارها: تیک، اجراهای waiting با wait_expire سررسیده را با
    رویداد داخلی sys.timeout ازسرگیری می‌کند (رویداد از توزیع‌کننده
    عبور نمی‌کند — حذف تکراری ندارد)؛
  • یادآورها (schedule.remind): برای هر تایمر سررسیده، رویداد
    sys.schedule «تازه» ساخته و از توزیع‌کننده رسمی عبور داده می‌شود
    (۶.۴). تایمرها keyed هستند؛ ثبت تکراری بی‌اثر است.
"""
from __future__ import annotations


class Scheduler:
    def __init__(self, engine):
        self.engine = engine

    async def tick(self) -> dict:
        """یک تیک: انقضای انتظارها + یادآورهای سررسیده. تعداد را برمی‌گرداند."""
        from .runtime import now
        eng = self.engine
        t = now()
        stats = {"timeouts": 0, "reminders": 0}

        # ── انقضای انتظار ────────────────────────────────────────
        for row in eng.store.due_wait_runs(t):
            run = self._load(row)
            if run is None or run.status != "waiting":
                continue
            from .events import EventPacket
            ev = EventPacket(type="sys.timeout", bot=run.bot, chat=run.chat,
                             uid=run.uid, source="internal",
                             payload={"run_id": run.run_id})
            from .nodes import feed_event
            await feed_event(run, ev)
            stats["timeouts"] += 1
            await eng.drain_chat(run.bot, run.chat)

        # ── یادآورها (sys.schedule — اجرای تازه) ────────────────
        for tm in eng.store.due_timers(t):
            p = tm.get("payload") or {}
            goto = p.get("goto")
            if goto:
                from .events import EventPacket
                ev = EventPacket(
                    type="sys.schedule", bot=tm.get("bot", ""),
                    chat=str(p.get("chat", "")), uid=str(p.get("uid", "")),
                    source="schedule",
                    payload={"text": p.get("text", ""), "goto": goto,
                             "timer_kind": "remind"})
                res = await eng.dispatcher.dispatch(ev)
                stats["reminders"] += 1 if res.action in ("started", "queued") else 0
            elif p.get("text"):
                # یادآور پیام‌ساده: بدون Run جدید، مستقیم پیام (رفتار v1)
                await eng.raw_send(str(tm.get("bot", "")),
                                   str(p.get("chat", "")),
                                   str(p.get("text", "")))
                stats["reminders"] += 1
        return stats

    def _load(self, row):
        from .runtime import Run
        try:
            return Run.from_row(self.engine, row)
        except Exception as e:                          # noqa: BLE001
            self.engine.metrics["recover_errors"] += 1
            self.engine.log("error", f"بازسازی اجرای زمان‌بند: {e}")
            return None
