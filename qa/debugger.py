# -*- coding: utf-8 -*-
"""qa/debugger.py — دیباگر اجرا (فاز ۶، بخش ۲)

برای هر اجرا و هر نود، رکورد کامل:
  نود جاری · ورودی نود (تنظیمات + رویداد) · خروجی نود (مقصد، پیام‌های
  ارسالی، نتیجه) · زمان اجرا (ms) · متغیرها (ماسک‌شده) · مسیر
  انتخاب‌شده (پورت/next/پایان) · وضعیت عملیات · خطا

اجرای مرحله‌ای و توقف در نقطه مشخص:
  • نقطه شکست: break_on("n_pay") → اجرا روی آن نود پارک می‌شود
    (انتظار kind=debug، بدون انقضا، بدون بلعیدن رویداد کاربر)؛
  • گام‌به‌گام: step_once(run_id) → دقیقاً یک نود اجرا و دوباره پارک؛
  • ادامه: resume(run_id) → تا نقطه شکست بعدی یا پایان.

اطلاعات حساس (مقادیر گاوصندوق + کلیدهای token/secret/pass/…) پیش از
هر ثبت، ماسک می‌شوند — دیباگر هرگز راز را نشان نمی‌دهد.

نقطه اتصال: هوک خنثی Run.run_loop (engine2/runtime.py) — بدون
دیباگرِ متصل، رفتار موتور ذره‌ای تغییر نمی‌کند.
"""
from __future__ import annotations

import time

from .masking import Masker

__all__ = ["Debugger"]


def _now() -> float:
    return time.time()


class Debugger:
    """دیباگر موتور — به‌صورت engine.debugger نصب می‌شود."""

    def __init__(self, engine, *, masker: Masker | None = None):
        self.engine = engine
        engine.debugger = self
        self.enabled = True
        self.masker = masker or Masker(engine)
        self.breakpoints: set[str] = set()
        self.records: dict[str, list[dict]] = {}
        self.pauses: dict[str, str] = {}          # run_id → node
        self._pending: dict[str, dict] = {}
        self._skip_once: set[str] = set()         # عبور یک‌باره از نقطهٔ شکست فعلی

    # ═══════════════ کنترل ═══════════════
    def break_on(self, *node_ids: str) -> "Debugger":
        self.breakpoints.update(node_ids)
        return self

    def clear_breakpoints(self) -> None:
        self.breakpoints.clear()

    def attach(self) -> "Debugger":
        self.enabled = True
        return self

    def detach(self) -> None:
        """خاموش‌کردن ثبت — موتور به مسیر عادی برمی‌گردد."""
        self.enabled = False
        if getattr(self.engine, "debugger", None) is self:
            del self.engine.debugger

    # ═══════════════ هوک‌های چرخه گام ═══════════════
    def before_step(self, run) -> bool:
        """پیش از اجرای نود — True یعنی توقف (نقطه شکست)."""
        if not self.enabled:
            return False
        node = run.node_obj()
        if not node:
            return False
        if run.run_id in self._skip_once:
            self._skip_once.discard(run.run_id)   # عبور از همان نقطهٔ فعلی
        elif node.get("id") in self.breakpoints:
            self._park(run, node, f"نقطه شکست روی «{node.get('title') or node['id']}»")
            return True
        self._begin(run, node)
        return False

    def after_step(self, run) -> None:
        """پس از اجرای نود — رکورد کامل گام."""
        if not self.enabled:
            return
        self._end(run)

    def _begin(self, run, node) -> None:
        sent_before = len(run.sent)
        via = self._entered_via(run, node)
        self._pending[run.run_id] = {
            "node": node.get("id"), "type": node.get("type"),
            "title": node.get("title") or node.get("id"),
            "settings": self.masker.mask(node.get("settings") or {}),
            "event": {"type": run.event.type if run.event else "",
                      "text": (run.event.text()[:80] if run.event else "")},
            "t0": _now(), "sent_before": sent_before, "via": via,
        }

    def _entered_via(self, run, node) -> str | None:
        """چگونه به این نود رسیدیم؟ (دکمهٔ کاربر/پورت خودکار/next/…)"""
        recs = self.records.get(run.run_id) or []
        if not recs:
            return None
        prev_node = ((run.current_wf().get("nodes") or {})
                     .get(recs[-1]["node"]) or {})
        for p in (prev_node.get("outputs") or []):
            tgt = p.get("goto") or p.get("target")
            if tgt == node.get("id"):
                if p.get("kind") == "body":
                    return "loop:body"
                if p.get("mode") == "user":
                    return f"user:{p.get('id')}"
                if p.get("id") in ("on_result", "on_error", "on_submit",
                                   "on_timeout", "on_resume"):
                    return f"implicit:{p.get('id')}"
                return f"port:{p.get('id')}"
        if prev_node.get("next") == node.get("id"):
            return "next"
        return None

    def _end(self, run) -> None:
        p = self._pending.pop(run.run_id, None)
        if not p:
            return
        node_id = p["node"]
        wf = run.current_wf()
        node = (wf.get("nodes") or {}).get(node_id) or {}
        rec = {
            "seq": len(self.records.get(run.run_id, [])) + 1,
            "run_id": run.run_id,
            "node": node_id,
            "node_type": p["type"],
            "title": p["title"],
            "via": p.get("via"),
            "input": {"settings": p["settings"], "event": p["event"]},
            "output": {
                "next_node": run.node if run.status == "running" else None,
                "sent": run.sent[p["sent_before"]:],
                "result": run.scopes.get("result", ""),
            },
            "duration_ms": round((_now() - p["t0"]) * 1000, 1),
            "status": run.status,
            "path": self._chosen_path(run, node),
            "wait": self.masker.mask(run.wait) if run.wait else None,
            "error": self.masker.mask(run.error) if run.error else None,
            "variables": self._vars_snapshot(run),
            "ts": round(p["t0"], 3),
        }
        self.records.setdefault(run.run_id, []).append(rec)

    def _chosen_path(self, run, node: dict) -> str:
        """مسیر انتخاب‌شده پس از این نود: پورت خودکار / next / بدنه حلقه /
        انتظار / خطا / پایان."""
        if run.status == "failed":
            return "error"
        if run.status == "waiting":
            return f"waiting:{(run.wait or {}).get('kind', '?')}"
        if run.status in ("completed", "cancelled"):
            return "end"
        for p in (node.get("outputs") or []):
            if p.get("goto") == run.node:
                if p.get("kind") == "body":
                    return "loop:body"
                if p.get("mode") == "auto":
                    return f"port:{p.get('id')}"
                if p.get("id") in ("on_result", "on_error", "on_submit",
                                   "on_timeout", "on_resume"):
                    return f"implicit:{p.get('id')}"
                return f"user:{p.get('id')}"
        if run.node == node.get("next"):
            return "next"
        if run.node is None:
            return "end"
        return "jump"

    def _vars_snapshot(self, run) -> dict:
        snap: dict = {}
        if run.sandbox is not None:
            snap["user"] = {k: v for (u, k), v in
                            run.sandbox.uvars.items() if u == run.uid}
            snap["chat"] = {k: v for (c, k), v in
                            run.sandbox.cvars.items() if c == run.chat}
            snap["global"] = dict(run.sandbox.gvars)
        else:
            snap["user"] = run.store.uall(run.bot, run.uid)
            snap["chat"] = run.store.call_(run.bot, run.chat)
            snap["global"] = {r["k"]: r["v"] for r in
                              run.store.conn.execute(
                                  "SELECT k, v FROM gvars WHERE bot=?",
                                  (run.bot,))}
        snap["run"] = dict(run.scopes.get("run") or {})
        snap["args"] = dict(run.scopes.get("args") or {})
        snap["result"] = run.scopes.get("result", "")
        return self.masker.mask(snap)

    def _park(self, run, node, reason: str) -> None:
        run.park_wait({"kind": "debug", "node_id": node.get("id"),
                       "capture": "none"}, f"⏸ دیباگر: {reason}")
        self.pauses[run.run_id] = node.get("id")

    # ═══════════════ کنترل اجرای پارک‌شده ═══════════════
    def _load(self, run_id: str):
        row = self.engine.store.get_run(run_id)
        if row is None:
            return None
        from engine2.runtime import Run
        try:
            return Run.from_row(self.engine, row)
        except Exception:                                  # noqa: BLE001
            return None

    def _unpark(self, run_id: str):
        run = self._load(run_id)
        if run is None:
            return None, "اجرای دیباگری با این شناسه پیدا نشد"
        if run.status != "waiting" or (run.wait or {}).get("kind") != "debug":
            return None, "اجرا در توقف دیباگر نیست"
        self.pauses.pop(run.run_id, None)
        run.status = "running"
        run.wait = None
        run._seg_start = _now()
        return run, None

    async def resume(self, run_id: str) -> dict:
        """ادامه تا نقطه شکست بعدی یا پایان اجرا (عبور از نقطهٔ فعلی)."""
        run, err = self._unpark(run_id)
        if run is None:
            return {"ok": False, "error": err}
        self._skip_once.add(run_id)
        run.save()
        await run.run_loop()
        await self.engine.drain_chat(run.bot, run.chat)
        return {"ok": True, "run_id": run_id, "status": run.status,
                "node": run.node,
                "paused": run.run_id in self.pauses}

    async def step_once(self, run_id: str) -> dict:
        """اجرا دقیقاً یک نود؛ سپس دوباره پارک (حالت مرحله‌ای)."""
        run, err = self._unpark(run_id)
        if run is None:
            return {"ok": False, "error": err}
        node = run.node_obj()
        if node is None:
            return {"ok": False, "error": "نود جاری پیدا نشد"}
        self._begin(run, node)
        try:
            await run.step()
        finally:
            self._end(run)
        if run.status == "running":
            nxt = run.node_obj()
            if nxt is not None:
                self._park(run, nxt, f"گام بعدی: «{nxt.get('title') or nxt['id']}»")
        await self.engine.drain_chat(run.bot, run.chat)
        return {"ok": True, "run_id": run_id, "status": run.status,
                "node": run.node, "records": self.records.get(run_id, [])}

    # ═══════════════ مشاهده ═══════════════
    def trace(self, run_id: str) -> list[dict]:
        return self.records.get(run_id, [])

    def view(self, run_id: str) -> dict:
        run = self._load(run_id)
        base = run.view() if run is not None else {"run_id": run_id}
        base["debug"] = {
            "paused": run_id in self.pauses,
            "paused_at": self.pauses.get(run_id),
            "breakpoints": sorted(self.breakpoints),
            "steps": self.trace(run_id),
        }
        return base
