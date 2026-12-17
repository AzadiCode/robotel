# -*- coding: utf-8 -*-
"""engine2/engine.py — نمای یکپارچه Universal Workflow Engine

مصرف‌کننده‌ها (وب‌هوک، API نسخه ۲، تست‌ها) فقط با این کلاس کار می‌کنند:

    engine = UniversalEngine(db="azadi.db", transport=FakeTransport())
    report = engine.load_project(pdm2_doc)          # اعتبارسنجی + ذخیره
    res    = await engine.dispatch(update, bot="b1")  # توزیع و اجرا
    await engine.tick()                               # انقضای انتظارها
    engine.run_view(res.run_id)                       # نمای اشکال‌زدایی

اجرای رویداد درخواست HTTP را مسدود نمی‌کند: چرخه گام حداکثر ۱۰ ثانیه
همگن است و انتظارهای بلند به وضعیت waiting ماندگار می‌روند (فاز ۴،
بخش ۵ — مدیریت اجرای طولانی).
"""
from __future__ import annotations

import logging
from collections import defaultdict

from . import contracts
from .contracts import REGISTRY, OPS, validate_project
from .events import EventPacket, from_telegram
from .httpio import SafeHttpClient
from .limits import Limits, tighten
from .runtime import Run, now
from .scopes import Sandbox
from .store import Store
from .transport import FakeTransport, Transport

log = logging.getLogger("engine2")


class UniversalEngine:
    BUILD = "2.0.0"

    def __init__(self, db: str = ":memory:", transport: Transport | None = None,
                 http: SafeHttpClient | None = None, limits: Limits | None = None,
                 recorder=None):
        self.store = Store(db)
        self.transport = transport or FakeTransport()
        self.http = http or SafeHttpClient(
            timeout_s=limits.http_timeout_s if limits else 8)
        self.limits = limits or Limits()
        self._recorder_factory = recorder or FakeTransport
        self.dispatcher = None           # پس از ساخت، تزریق می‌شود
        from .dispatcher import EventDispatcher
        from .scheduler import Scheduler
        self.dispatcher = EventDispatcher(self)
        self.scheduler = Scheduler(self)
        self.metrics: dict = defaultdict(int)
        self._docs: dict[str, dict] = {}

    # ═══════════════ بارگذاری پروژه ═══════════════
    def load_project(self, doc: dict, validate: bool = True) -> dict:
        """اعتبارسنجی PDM 2 + ذخیره؛ گزارش کامل برمی‌گردد (جدول ۹)."""
        bot = str(doc.get("id") or doc.get("bot") or "")
        if not bot:
            return {"ok": False, "issues": [{"code": "NODE.SETTING_INVALID",
                    "severity": "error", "msg": "شناسه پروژه (id) الزامی است",
                    "node": None, "path": "id"}], "nodes": {}}
        report = validate_project(doc, self.limits) if validate else \
            type("R", (), {"ok": True, "as_dict": lambda s: {"ok": True,
             "issues": [], "nodes": {}}})()
        if report.ok:
            # exec پروژه فقط می‌تواند سقف‌ها را پایین بیاورد (۳.۶)
            self.limits = tighten(self.limits, doc.get("exec"))
            self.store.save_project(bot, doc)
            self._docs[bot] = doc
            log.info("پروژه %s بارگذاری شد (%d نود)", bot,
                     sum(len(w.get("nodes") or {}) for w in
                         doc.get("workflows") or []))
        return report.as_dict()

    def doc_for(self, bot: str) -> dict | None:
        bot = str(bot)
        if bot not in self._docs:
            d = self.store.load_project(bot)
            if d is not None:
                self._docs[bot] = d
        return self._docs.get(bot)

    def _observe_run_end(self, run) -> None:
        """ثبت شناسه اجرا و رویداد sys.error برای مشاهده‌پذیری (۶.۴) —
        هر اجرا فقط یک‌بار و فقط در وضعیت پایانی شمرده می‌شود."""
        if getattr(run, "_counted_end", False):
            return
        if run.status not in ("completed", "failed", "cancelled"):
            return
        run._counted_end = True
        self.metrics[f"runs_{run.status}"] += 1
        self.log("info", f"اجرای {run.run_id} → {run.status} "
                          f"({run.budget['hops']} گام، {run.budget['ops']} عملیات)")
        if run.status == "failed":
            self.metrics["sys_error"] += 1
            self.log("error", f"sys.error | run={run.run_id} "
                               f"code={(run.error or {}).get('code')} "
                               f"node={(run.error or {}).get('node')}")

    def log(self, kind: str, msg: str) -> None:
        (log.info if kind == "info" else log.error)("%s", msg)

    # ═══════════════ توزیع رویداد ═══════════════
    async def dispatch(self, event, bot: str | None = None,
                       dry_run: bool = False) -> object:
        """event: EventPacket | آپدیت خام تلگرام | دیکشنری پاکت‌مانند.

        مرز fail-soft (۵.۷): هیچ استثنای مدیریت‌نشده‌ای از این مرز بیرون
        نمی‌رود — پاسخ وب‌هوک همیشه موفق است؛ خطا ثبت و شمرده می‌شود."""
        try:
            ev = self._coerce_event(event, bot)
            if isinstance(ev, str):                      # خطای تبدیل
                from .dispatcher import DispatchResult
                self.metrics["events_invalid"] += 1
                return DispatchResult("rejected", detail=ev)
            return await self.dispatcher.dispatch(ev, dry_run=dry_run)
        except Exception as e:                            # noqa: BLE001
            self.metrics["dispatch_errors"] += 1
            self.log("error", f"خطای مدیریت‌نشده توزیع: {e!r}")
            from .dispatcher import DispatchResult
            return DispatchResult("rejected",
                                  detail=f"خطای داخلی توزیع‌کننده: {e}")

    def _coerce_event(self, event, bot):
        if isinstance(event, EventPacket):
            return event
        if not isinstance(event, dict):
            return "ورودی رویداد باید EventPacket یا دیکشنری باشد"
        if "type" in event and ("update_id" not in event or
                                not any(k in event for k in
                                        ("message", "callback_query",
                                         "pre_checkout_query"))):
            keep = ("type", "bot", "chat", "chat_type", "uid", "user",
                    "payload", "source", "update_id", "ts")
            return EventPacket(bot=str(event.get("bot") or bot or ""),
                               **{k: event[k] for k in keep if k in event})
        return from_telegram(str(bot or event.get("bot") or ""), event)

    # ═══════════════ اجرا و صف ═══════════════
    def new_run_id(self, bot: str, chat: str) -> str:
        return f"{bot}:{chat}:{self.store.next_seq(bot, chat)}"

    def transport_for(self, run, sandbox) -> Transport:
        """در حالت آزمایشی، پیام‌ها به ضبط‌کننده می‌روند نه تلگرام (۵.۸)."""
        return self.transport if sandbox is None else self._recorder_factory()

    async def create_and_run(self, ev, doc, wf_id, entry_node,
                             dry_run: bool = False) -> Run:
        run_id = self.new_run_id(ev.bot, ev.chat)
        sandbox = Sandbox() if dry_run else None
        run = Run(self, run_id, ev.bot, ev.chat, ev.uid, ev, doc,
                  wf_id, entry_node, sandbox)
        self.store.create_run(run_id, ev.bot, ev.chat, ev.uid, wf_id,
                              entry_node, "pending", ev.type, ev.snapshot(),
                              {})
        self.metrics["runs_total"] += 1
        await run.start()
        self._observe_run_end(run)
        return run

    async def drain_chat(self, bot: str, chat: str) -> None:
        """اجرای صف چت تا زمانی که اجرای فعال یا صف خالی باشد (۵.۲)."""
        guard = 0
        while guard < 50:
            guard += 1
            if self.store.active_run(bot, chat) is not None:
                return
            pending = self.store.pending_runs(bot, chat)
            if not pending:
                return
            row = pending[0]
            run = self._load_row(row)
            if run is None:
                self.store.update_run(row["run_id"], status="failed",
                                      ended_at=now())
                self.metrics["recover_errors"] += 1
                continue
            run.status = "running"
            run._seg_start = now()
            run.save()
            await run.run_loop()
            self._observe_run_end(run)

    def _load_row(self, row) -> Run | None:
        try:
            return Run.from_row(self, row)
        except Exception as e:                          # noqa: BLE001
            log.error("بازسازی اجرا %s: %s", row.get("run_id"), e)
            return None

    # ═══════════════ زمان‌بند و بازیابی ═══════════════
    async def tick(self) -> dict:
        return await self.scheduler.tick()

    async def recover(self) -> dict:
        """بازیابی پس از راه‌اندازی مجدد:
        • اجراهای runningِ متروکه (کرش میانه گام) → صف مجدد و ادامه از
          آخرین ایست بازرسی — اجرای دست‌کم یک‌بار؛ عملیات‌های keyed با
          کلید یکتا بی‌اثرند (۵.۸)؛
        • waitingها ماندگارند و با رویداد/تایمر بعدی ازسرگیری می‌شوند؛
        • pendingها اجرا می‌شوند.
        """
        stats = {"requeued": 0, "pending": 0, "failed_load": 0}
        rows = sorted(self.store.all_runs(), key=lambda r: r["created_at"] or 0)
        for row in rows:
            if row["status"] == "running":
                self.store.update_run(row["run_id"], status="pending")
                stats["requeued"] += 1
        seen_chats = set()
        for row in sorted(self.store.all_runs(),
                          key=lambda r: (r["bot"], r["chat"], r["seq"] or 0)):
            if row["status"] == "pending":
                stats["pending"] += 1
                key = (row["bot"], row["chat"])
                if key in seen_chats:
                    continue
                seen_chats.add(key)
                await self.drain_chat(row["bot"], row["chat"])
        return stats

    # ═══════════════ لغو و مشاهده ═══════════════
    async def cancel_run(self, run_id: str, reason: str = "درخواست ادمین") -> dict:
        row = self.store.get_run(run_id)
        if not row:
            return {"ok": False, "error": "اجرایی با این شناسه نیست"}
        run = self._load_row(row)
        if run is None:
            return {"ok": False, "error": "اجرا بازسازی نشد"}
        await run.cancel(reason)
        self.metrics["runs_cancelled"] += 1
        await self.drain_chat(run.bot, run.chat)
        return {"ok": True, "status": run.status, "run_id": run_id}

    def run_view(self, run_id: str) -> dict | None:
        row = self.store.get_run(run_id)
        if not row:
            return None
        run = self._load_row(row)
        return run.view() if run else {"run_id": run_id,
                                       "status": row["status"],
                                       "error": "بازسازی نشد"}

    def runs_of(self, bot: str, chat: str | None = None) -> list[dict]:
        out = []
        for row in self.store.all_runs(bot):
            if chat is None or row["chat"] == str(chat):
                out.append({"run_id": row["run_id"], "status": row["status"],
                            "node": row["node"], "workflow": row["workflow"],
                            "trigger": row["trigger_type"],
                            "created_at": row["created_at"],
                            "ended_at": row["ended_at"]})
        return out

    # ═══════════════ ابزارها ═══════════════
    async def raw_send(self, bot: str, chat: str, text: str) -> None:
        """ارسال مستقیم بیرون از Run (مسیر ساده یادآور) — بدون بودجه Run."""
        await self.transport.send_message(chat, text)

    def registry_catalog(self) -> dict:
        """کاتالوگ رجیستری برای API استودیو (/api/v2/registry)."""
        return {
            "build": self.BUILD, "engine": "engine2",
            "types": [REGISTRY[t].catalog() for t in sorted(REGISTRY)],
            "ops": [{"name": s.name, "v1": s.v1, "idem": s.idem,
                     "role": s.role, "params": list(s.params)}
                    for s in OPS.values()],
            "limits": self.limits.as_dict(),
            "disabled": dict(contracts.KNOWN_BUT_DISABLED),
        }

    def metrics_snapshot(self) -> dict:
        return dict(self.metrics)

    def close(self) -> None:
        self.store.close()
