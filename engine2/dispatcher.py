# -*- coding: utf-8 -*-
"""engine2/dispatcher.py — توزیع‌کننده رویداد (بخش ۶.۴)

ترتیب ثابت ارزیابی:
  (۱) حذف تکراری update_id (پنجره ۴۸ ساعت)؛
  (۲) نرخ‌ها و سقف‌های روزانه؛
  (۳) گیت‌های سراسری؛
  (۴) اگر Run در انتظار با capture=all از همان کاربر/چت است، رویداد به
      ازسرگیری همان Run می‌رود — نه Bindingها؛
  (۵) callback همیشه مسیر سریع به پورت نود خودش دارد؛
  (۶) در غیر این صورت انتخاب Binding (اولویت ≥) و ساخت Run؛ اگر Binding
      نبود، نقاط استاندارد (start/دستورات/fallback) و در نهایت مصرف در سکوت.

اجرای هر چت سریال است (۵.۲): حداکثر یک Run فعال؛ رویدادهای بعدی صف
۳تایی می‌شوند و سرریز با E_QUEUE_OVERFLOW رد بی‌صداست (شمارش‌شده).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .errors import ErrCode
from .events import EventPacket
from .lang import norm_fa


@dataclass
class DispatchResult:
    action: str                 # started|resumed|duplicate|rejected|ignored|queued
    run_id: str | None = None
    detail: str = ""
    issues: list = field(default_factory=list)


class EventDispatcher:
    def __init__(self, engine):
        self.engine = engine

    # ═══════════════ ورودی اصلی وب‌هوک ═══════════════
    async def dispatch(self, ev: EventPacket, dry_run: bool = False) -> DispatchResult:
        eng = self.engine
        eng.metrics["events_total"] += 1

        # (۰) اعتبارسنجی داده ورودی
        problems = ev.validate()
        if problems:
            eng.metrics["events_invalid"] += 1
            return DispatchResult("rejected", detail="; ".join(problems),
                                  issues=problems)

        # (۱) حذف تکراری — هر update_id فقط یک‌بار (۴۸ ساعت)
        if ev.source in ("tg", "webhook") and ev.type != "sys.timeout":
            if not eng.store.claim_event(ev.bot, ev.dedupe_key):
                eng.metrics["events_deduped"] += 1
                eng.metrics[f"dedup:{ev.type}"] = \
                    eng.metrics.get(f"dedup:{ev.type}", 0) + 1
                return DispatchResult("duplicate",
                                      detail="رویداد تکراری رد شد "
                                             "(حذف تکراری update_id)")

        doc = eng.doc_for(ev.bot)
        if doc is None:
            return DispatchResult("ignored", detail="پروژه‌ای بارگذاری نشده است")

        # دستور لغو کاربر (۵.۸) — پیش از هر مسیریابی
        cancel_cmd = (doc.get("exec") or {}).get("cancel_command")
        if (ev.type == "tg.command" and cancel_cmd
                and ev.payload.get("command") == cancel_cmd):
            run = eng.store.active_run(ev.bot, ev.chat)
            if run:
                await eng.cancel_run(run["run_id"], "دستور کاربر")
                return DispatchResult("resumed", run_id=run["run_id"],
                                      detail="اجرا لغو شد")
            return DispatchResult("ignored", detail="اجرایی برای لغو نبود")

        # (۴) ازسرگیری Run در انتظار — پیش از Bindingها (قاعده ۴ توزیع ۶.۴):
        # capture=all → رویداد بلعیده و اجرا ادامه می‌یابد؛ capture=pattern →
        # فقط پیام منطبق؛ غیرمنطبق در سکوت مصرف می‌شود (رفتار v1)
        if ev.type not in ("tg.callback", "tg.payment.pre", "tg.payment.ok"):
            for run_row in eng.store.waiting_event_runs(ev.bot, ev.chat, ev.uid):
                wait = (run_row["state"] or {}).get("wait") or {}
                if wait.get("capture") == "pattern" and wait.get("pattern"):
                    from .lang import norm_fa
                    text = norm_fa(ev.text())
                    pat = norm_fa(wait["pattern"])
                    if pat not in text and text != pat:
                        return DispatchResult(
                            "ignored", run_id=run_row["run_id"],
                            detail="پیام با الگوی انتظار منطبق نبود؛ مصرف شد")
                run = self._load_run(run_row)
                if run is not None:
                    from .nodes import feed_event
                    res = await feed_event(run, ev)
                    if res == "resumed":
                        eng.metrics["runs_resumed"] += 1
                        await eng.drain_chat(ev.bot, ev.chat)
                        return DispatchResult("resumed", run_id=run.run_id)
                    if res == "waiting":
                        return DispatchResult("resumed", run_id=run.run_id,
                                              detail="منتظر ماند (رویداد بلعیده نشد)")
                    return DispatchResult("ignored", run_id=run.run_id)

        # (۵) مسیر سریع callback
        if ev.type == "tg.callback":
            return await self._fast_callback(ev, doc)

        # پرداخت: مسیر مستقیم به Run در انتظار
        if ev.type in ("tg.payment.pre", "tg.payment.ok"):
            run_row = eng.store.active_run(ev.bot, ev.chat)
            if run_row and run_row["status"] == "waiting":
                run = self._load_run(run_row)
                if run is not None:
                    from .nodes import feed_event
                    res = await feed_event(run, ev)
                    if res in ("resumed", "waiting"):
                        if res == "resumed":
                            eng.metrics["runs_resumed"] += 1
                        await eng.drain_chat(ev.bot, ev.chat)
                        return DispatchResult("resumed", run_id=run.run_id)
            return DispatchResult("ignored",
                                  detail="پرداخت بدون اجرای فعال")

        # (۶) انتخاب Binding / نقاط استاندارد
        entry_wf, entry_node, why = self._pick_entry(doc, ev)
        if entry_wf is None:
            return DispatchResult("ignored", detail=why or
                                  "رویداد در سکوت مصرف شد")

        # صف چت: حداکثر یک Run فعال + ۳ رویداد در انتظار (۵.۲/۵.۹)
        active = eng.store.active_run(ev.bot, ev.chat)
        if active is not None:
            pending = eng.store.pending_runs(ev.bot, ev.chat)
            if len(pending) >= eng.limits.queue_per_chat:
                eng.metrics["queue_overflow"] += 1
                return DispatchResult(
                    "rejected",
                    detail=f"{ErrCode.E_QUEUE_OVERFLOW.value}: صف چت پر است")
            run_id = eng.new_run_id(ev.bot, ev.chat)
            eng.store.create_run(run_id, ev.bot, ev.chat, ev.uid, entry_wf,
                                 entry_node, "pending", ev.type,
                                 ev.snapshot(), {})
            eng.metrics["runs_queued"] += 1
            return DispatchResult("queued", run_id=run_id,
                                  detail="در صف پشت اجرای فعال چت")

        # اجرای فوری (بدون await بین بررسی و ایجاد → اتمیک در حلقه رویداد)
        run = await eng.create_and_run(ev, doc, entry_wf, entry_node,
                                       dry_run=dry_run)
        await eng.drain_chat(ev.bot, ev.chat)
        return DispatchResult("started", run_id=run.run_id,
                              detail="اجراهای جدید" if not dry_run else "اجرای آزمایشی")

    # ═══════════════ مسیر سریع callback ═══════════════
    async def _fast_callback(self, ev: EventPacket, doc: dict) -> DispatchResult:
        eng = self.engine
        run_row = eng.store.active_run(ev.bot, ev.chat)
        if not run_row or run_row["status"] != "waiting":
            eng.metrics["callbacks_stale"] += 1
            return DispatchResult("ignored",
                                  detail="callback بدون اجرای در انتظار")
        run = self._load_run(run_row)
        if run is None:
            return DispatchResult("ignored", detail="اجرای در انتظار بازسازی نشد")
        from .nodes import feed_event
        res = await feed_event(run, ev)
        if res in ("resumed", "waiting"):
            if res == "resumed":
                eng.metrics["runs_resumed"] += 1
            await eng.drain_chat(ev.bot, ev.chat)
            return DispatchResult("resumed", run_id=run.run_id)
        return DispatchResult("ignored", run_id=run.run_id)

    def _load_run(self, row: dict):
        from .runtime import Run
        try:
            return Run.from_row(self.engine, row)
        except Exception as e:                      # noqa: BLE001 — گزارش و ادامه
            self.engine.metrics["recover_errors"] += 1
            self.engine.log("error", f"بازسازی اجرای {row.get('run_id')}: {e}")
            return None

    # ═══════════════ انتخاب نقطه ورود (۶.۳) ═══════════════
    def _pick_entry(self, doc: dict, ev: EventPacket):
        """(جریان، نود ورودی، دلیل رد) — Bindingها به‌ترتیب اولویت."""
        rt = (doc.get("bot") or {}).get("runtime") or {}
        wfs = {w.get("id"): w for w in (doc.get("workflows") or [])}
        main = wfs.get("wf_main") or next(iter(wfs.values()), None)
        if main is None:
            return None, None, "جریانی تعریف نشده است"
        scope = ev.scope()

        # Bindingها: enabled + نوع رویداد + دامنه → اولویت نزولی؛
        # تساوی اولویت با ترتیب ثبت شکسته می‌شود (۶.۳)
        bindings = [b for b in (doc.get("events") or [])
                    if isinstance(b, dict) and b.get("enabled", True)
                    and b.get("event") == ev.type]
        for b in sorted(bindings, key=lambda x: -(x.get("priority") or 50)):
            if b.get("scope", "any") not in ("any", scope):
                continue
            if not self._match_binding(b, ev):
                continue
            if not self.engine.store.cooldown_passes(
                    ev.bot, b.get("id") or b.get("event"), ev.chat,
                    b.get("cooldown") or 0):
                self.engine.metrics["cooldown_skips"] += 1
                continue
            wf = wfs.get(b.get("workflow")) or main
            entry = wf.get("entry") or main.get("entry")
            if entry:
                return wf.get("id"), entry, None

        # نقاط استاندارد توکار (اولویت ۱۰۰)
        nodes = main.get("nodes") or {}
        if ev.type == "tg.start":
            tgt = rt.get("start") or main.get("entry")
            if tgt and tgt in nodes:
                return main.get("id"), tgt, None
        if ev.type == "tg.command":
            cmd = str(ev.payload.get("command") or "")
            tgt = (rt.get("commands") or {}).get(cmd)
            if tgt and tgt in nodes:
                return main.get("id"), tgt, None
            return None, None, f"دستور /{cmd} ثبت نشده است"
        # فرو (اولویت -۱۰۰۰): پیام متنی خصوصی بدون تطبیق → fallback
        if ev.type == "tg.message.text" and scope == "private":
            tgt = rt.get("fallback")
            if tgt and tgt in nodes:
                return main.get("id"), tgt, None
        return None, None, None

    def _match_binding(self, b: dict, ev: EventPacket) -> bool:
        """تطبیق واژه‌ای با نرمال‌سازی فارسی (رفتار v1 — norm_fa)."""
        m = b.get("match") or {}
        if not m:
            return b.get("filter") is None or self._filter_ok(b, ev)
        text = norm_fa(ev.text())
        words = [norm_fa(w) for w in (m.get("words") or []) if w]
        if not words:
            return False
        on = m.get("on", "contains")
        if on == "exact":
            return any(text == w for w in words)
        if on == "starts":
            return any(text.startswith(w) for w in words)
        if on == "command":
            return str(ev.payload.get("command") or "") in \
                [w.lstrip("/") for w in words]
        if on == "mention":
            return any(w in text for w in words) and "@" in ev.text()
        return any(w in text for w in words)     # contains (پیش‌فرض)

    def _filter_ok(self, b: dict, ev: EventPacket) -> bool:
        from .lang import eval_cond
        cond = b.get("filter")
        if not cond:
            return True
        user = dict(ev.user or {})

        def getter(name):
            if name.startswith("event."):
                return str(ev.payload.get(name[6:], ""))
            if name == "text":
                return ev.text()
            if name in ("id", "uid"):
                return str(ev.uid)
            if name == "chat":
                return str(ev.chat)
            if name == "username":
                return str(user.get("username", ""))
            if name == "lang":
                return str(user.get("language_code", ""))
            return ""

        return eval_cond(cond, getter)
