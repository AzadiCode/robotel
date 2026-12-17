# -*- coding: utf-8 -*-
"""engine2/runtime.py — ماشین حالت Run (WC-1 بخش ۵)

چرخه گام، الگوریتم ثابت موتور است (۵.۳) و برای هر نود به‌ترتیب:
  (۱) عملیات on_entry به‌ترتیب ثبت؛
  (۲) رفتار اصلی طبق نوع نود؛
  (۳) پورت‌های خودکار به‌ترتیب اظهار — نخستین شرط برقرار، پرش به مقصد؛
  (۴) اگر پورت خودکاری برقرار نبود و نود خروجی کاربری داشت، نوبت با
      دکمه‌ها به کاربر سپرده می‌شود و Run به waiting می‌رود؛
  (۵) در غیر این صورت next و پایان زنجیره (دور بعدی حلقه / بازگشت
      زیرجریان / پایان جریان).

اجرای هر چت سریال است: حداکثر یک Run فعال در هر چت (۵.۲) و صف رویداد
۳تایی (۵.۹). وضعیت‌ها: pending → running → waiting → running → … →
completed | failed | cancelled.
"""
from __future__ import annotations

import time as _time

from .errors import EngineError, ErrCode
from .lang import eval_cond, interp
from .ops import OpRunner
from .scopes import Sandbox, VarSpace

# نام‌گذاری وضعیت‌ها: فاز ۴ (completed/failed) با نگاشت فاز ۲ (done/error)
STATUS = ("pending", "running", "waiting", "completed", "failed", "cancelled")
ALIASES = {"done": "completed", "error": "failed"}

MAX_WAIT_BUTTONS_S = 24 * 3600      # TTL دکمه‌ها (جدول ۱۱)
MAX_WAIT_FORM_S = 24 * 3600
MAX_WAIT_ASK_S = 24 * 3600


def now() -> float:
    return _time.time()


class ShimEvent:
    """رویداد سبک بازسازی‌شده از تصویر ذخیره‌شده (برای بازیابی پس از restart)."""

    def __init__(self, snap: dict):
        self.type = snap.get("type", "sys.schedule")
        self.payload = dict(snap.get("payload") or {})
        self.user = dict(snap.get("user") or {})
        self.chat = snap.get("chat", "")
        self.uid = snap.get("uid", "")

    def text(self) -> str:
        return str(self.payload.get("text") or "")

    def snapshot(self) -> dict:
        return {"type": self.type, "chat": self.chat, "uid": self.uid,
                "user": dict(self.user), "payload": dict(self.payload),
                "update_id": None, "ts": 0.0}


class Run:
    """یک اجرای جریان — از رویداد ورودی ساخته می‌شود و تا پایان/انتظار می‌رود."""

    def __init__(self, engine, run_id: str, bot: str, chat: str, uid: str,
                 event, doc: dict, workflow_id: str, entry_node: str,
                 sandbox: Sandbox | None = None):
        self.engine = engine
        self.run_id = run_id
        self.bot, self.chat, self.uid = str(bot), str(chat), str(uid)
        self.doc = doc
        self.limits = engine.limits
        self.store = engine.store
        self.transport = engine.transport_for(self, sandbox)
        self.http = engine.http
        self.sandbox = sandbox
        self.dry_run = sandbox is not None

        self.status = "pending"
        self.workflow = workflow_id
        self.node = entry_node
        self.trigger_type = event.type
        self.trigger_event = event.snapshot()
        self.event = event
        self.scopes = {"run": {}, "args": {}, "result": ""}
        self.stack: list[dict] = []
        self.loop_frame: dict | None = None
        self.wait: dict | None = None
        self.budget = {"hops": 0, "ops": 0, "tg": 0, "active_ms": 0.0}
        self._seg_start = now()
        self.trace: list[dict] = []
        self.logs: list[dict] = []
        self.sent: list[dict] = []
        self.error: dict | None = None
        self.cancel_requested = False
        self.started_at = now()
        self.ended_at: float | None = None

        self.vars = VarSpace(self.store, doc, self.bot, self.uid, self.chat,
                             self.scopes, event, sandbox)
        self.ops = OpRunner(self)

    # ═══════════════ کمک‌گرهای گراف ═══════════════
    def workflows(self) -> dict:
        return {w.get("id"): w for w in (self.doc.get("workflows") or [])}

    def current_wf(self) -> dict:
        wfs = self.workflows()
        if self.stack:
            return wfs.get(self.stack[-1]["workflow"]) or next(iter(wfs.values()))
        return wfs.get(self.workflow) or next(iter(wfs.values()), {})

    def node_obj(self, node_id: str | None = None):
        nid = node_id or self.node
        return ((self.current_wf().get("nodes") or {}).get(nid))

    # ═══════════════ بودجه‌ها (جدول ۱۳) ═══════════════
    def hop(self) -> None:
        self.budget["hops"] += 1
        if self.budget["hops"] > self.limits.hops:
            raise EngineError(ErrCode.E_RUN_BUDGET_HOPS,
                              f"بودجه پرش تمام شد ({self.limits.hops})")

    def op_tick(self) -> None:
        self.budget["ops"] += 1
        if self.budget["ops"] > self.limits.ops:
            raise EngineError(ErrCode.E_RUN_BUDGET_OPS,
                              f"بودجه عملیات تمام شد ({self.limits.ops})")

    async def tg_call(self, fn):
        self.budget["tg"] += 1
        if self.budget["tg"] > self.limits.tg_calls:
            raise EngineError(ErrCode.E_RUN_TG_QUOTA,
                              f"سقف فراخوانی تلگرام ({self.limits.tg_calls})")
        return await fn()

    def check_time(self) -> None:
        active = self.budget["active_ms"] + (now() - self._seg_start) * 1000
        if active > self.limits.sync_ms:
            raise EngineError(ErrCode.E_RUN_TIMEOUT,
                              f"دیوار زمانی همگن ({self.limits.sync_ms}ms)")

    async def http_fetch(self, url: str):
        day = _time.strftime("%Y-%m-%d", _time.gmtime(now() + 3.5 * 3600))
        allowed, used = self.store.http_use(self.bot, day,
                                            self.limits.http_daily)
        if not allowed:
            raise EngineError(ErrCode.E_HTTP_QUOTA,
                              f"سهمیه روزانه درخواست برون‌مرزی "
                              f"({self.limits.http_daily}) تمام شد")
        return await self.http.get(url)

    # ═══════════════ گزارش اجرا ═══════════════
    def log(self, kind: str, msg: str) -> None:
        t = round((now() - self.started_at) * 1000)
        self.logs.append({"t": t, "kind": kind, "msg": msg})
        if len(self.logs) > self.limits.log_max:
            del self.logs[:len(self.logs) - self.limits.log_max]

    def trace_push(self) -> None:
        self.trace.append({"node": self.node, "ts": round(now(), 3)})
        if len(self.trace) > self.limits.trace_max:
            del self.trace[:len(self.trace) - self.limits.trace_max]

    def note_sent(self, entry: dict) -> None:
        self.sent.append(entry)
        if len(self.sent) > self.limits.sent_max:
            del self.sent[:len(self.sent) - self.limits.sent_max]

    # ═══════════════ ماندگاری ═══════════════
    def state_dict(self) -> dict:
        sb = None
        if self.sandbox is not None:
            sb = {"uvars": [[u, k, v] for (u, k), v in
                            self.sandbox.uvars.items()],
                  "cvars": [[c, k, v] for (c, k), v in
                            self.sandbox.cvars.items()],
                  "gvars": dict(self.sandbox.gvars),
                  "recs": {t: rows for t, rows in self.sandbox.recs.items()},
                  "rec_seq": dict(self.sandbox.rec_seq)}
        return {
            "scopes": self.scopes, "stack": self.stack,
            "loop_frame": self.loop_frame, "wait": self.wait,
            "budget": self.budget, "trace": self.trace, "log": self.logs,
            "sent": self.sent, "error": self.error, "workflow": self.workflow,
            "cancel_requested": self.cancel_requested,
            "event": self.event.snapshot() if self.event else None,
            "dry_run": self.dry_run, "sandbox": sb,
        }

    def save(self) -> None:
        wait = self.wait or {}
        self.store.update_run(
            self.run_id, node=self.node, status=self.status,
            workflow=self.workflow,
            wait_kind=wait.get("kind"), wait_expire=wait.get("expires_at"),
            state=self.state_dict(),
            started_at=self.started_at, ended_at=self.ended_at)

    @classmethod
    def from_row(cls, engine, row: dict) -> "Run":
        """بازسازی Run از سند ذخیره‌شده (بازیابی پس از راه‌اندازی مجدد)."""
        st = row.get("state") or {}
        doc = engine.doc_for(row["bot"])
        ev = ShimEvent(st.get("event") or row.get("trigger_event") or {})
        run = cls(engine, row["run_id"], row["bot"], row["chat"], row["uid"],
                  ev, doc, row.get("workflow") or "wf_main",
                  row.get("node") or "")
        run.status = row["status"]
        run.trigger_type = row.get("trigger_type") or ""
        run.trigger_event = row.get("trigger_event") or {}
        run.scopes = st.get("scopes") or run.scopes
        run.stack = st.get("stack") or []
        run.loop_frame = st.get("loop_frame")
        run.wait = st.get("wait")
        run.budget = st.get("budget") or run.budget
        run.trace = st.get("trace") or []
        run.logs = st.get("log") or []
        run.sent = st.get("sent") or []
        run.error = st.get("error")
        run.cancel_requested = bool(st.get("cancel_requested"))
        run.dry_run = bool(st.get("dry_run"))
        if run.dry_run:
            run.sandbox = Sandbox()
            sb = st.get("sandbox") or {}
            run.sandbox.uvars = {(u, k): v for u, k, v in (sb.get("uvars") or [])}
            run.sandbox.cvars = {(c, k): v for c, k, v in (sb.get("cvars") or [])}
            run.sandbox.gvars = dict(sb.get("gvars") or {})
            run.sandbox.recs = {t: [dict(r) for r in rows]
                                for t, rows in (sb.get("recs") or {}).items()}
            run.sandbox.rec_seq = dict(sb.get("rec_seq") or {})
            run.transport = engine.transport_for(run, run.sandbox)
        run.started_at = row.get("started_at") or now()
        run.ended_at = row.get("ended_at")
        run.vars = VarSpace(run.store, doc, run.bot, run.uid, run.chat,
                            run.scopes, run.event, run.sandbox)
        run.ops = OpRunner(run)
        return run

    # ═══════════════ چرخه اجرا ═══════════════
    async def start(self) -> None:
        """pending → running و اجرای کامل تا وضعیت پایه (waiting/پایانی)."""
        self.status = "running"
        self.started_at = now()
        self._seg_start = now()
        self.log("ev", f"رویداد ورودی: {self.trigger_type}" +
                 (f" «{self.event.text()[:60]}»" if self.event and self.event.text() else ""))
        self.save()
        await self.run_loop()

    async def run_loop(self) -> None:
        dbg = getattr(self.engine, "debugger", None)
        if dbg is None:                           # مسیر عادی (بدون دیباگر)
            while self.status == "running":
                await self.step()
            return
        # حالت دیباگر (فاز ۶): نقطه گسترش خنثی — قبل/بعد هر گام
        # ثبت رکورد و توقف روی نقطهٔ شکست؛ بدون دیباگر صفر اثر.
        while self.status == "running":
            if dbg.before_step(self):
                return                            # پارک روی breakpoint
            try:
                await self.step()
            finally:
                dbg.after_step(self)

    async def step(self) -> None:
        """یک گام کامل WC-1 — اجرای یک نود."""
        if self.status != "running":
            return
        node = self.node_obj()
        if not node:
            return self.fail(EngineError(ErrCode.E_NODE_EXEC,
                                         f"نود «{self.node}» پیدا نشد"))
        try:
            self.hop()
            self.check_time()
            if self.cancel_requested:
                return self._cancelled("درخواست لغو در میانه اجرا")
            self.trace_push()
            self.log("op", f"▶ نود «{node.get('title') or node.get('id')}» "
                            f"اجرا می‌شود ({node.get('type')})")

            # (۱) عملیات ورودی
            for o in (node.get("on_entry") or []):
                self.op_tick()
                await self.ops.execute(o)

            # (۲) رفتار اصلی
            from .nodes import run_behavior, Jump, Return
            directive = await run_behavior(self, node)
            if self.status != "running":
                return
            if isinstance(directive, Jump):
                return self.jump(directive.target)
            if isinstance(directive, Return):
                return self.do_return(directive.value)

            # (۳) پورت‌های خودکار — نخستین شرط برقرار برنده است
            from .nodes import auto_ports, router_no_match
            matched = False
            for p in auto_ports(node):
                if eval_cond(p.get("when"), self.vars.getter(),
                             max_depth=self.limits.cond_depth,
                             list_cap=self.limits.cond_list,
                             sub_check=lambda plan: self.store.sub_active(
                                 self.bot, self.uid, plan)):
                    matched = True
                    self.log("op", f"شرط برقرار شد → {p.get('goto') or 'پایان'}")
                    return self.jump(p.get("goto"))
            # مسیر شرطی بدون تطبیق: متن عدم تطبیق (رفتار v1)
            if not matched and node.get("type") == "flow.router":
                await router_no_match(self, node)

            # حلقه: پورت بدنه
            if node.get("type") == "flow.loop":
                from .nodes import body_port
                body = body_port(node)
                if body and body.get("goto"):
                    return self.loop_iter(node, body)

            # (۴) پورت‌های کاربری → انتظار
            from .nodes import user_ports
            users = user_ports(node)
            if users:
                return self.park_wait({
                    "kind": "buttons", "node_id": node["id"],
                    "capture": "callback",
                    "ports": [p["id"] for p in users],
                    "expires_at": now() + MAX_WAIT_BUTTONS_S,
                }, "منتظر کلیک کاربر…")

            # (۵) next یا پایان زنجیره
            if node.get("next"):
                return self.jump(node["next"])
            if self.loop_frame:
                return self.loop_next()
            if self.stack:
                return self.do_return("")
            self.end("جریان تمام شد")
        except EngineError as e:
            e.node = e.node or self.node
            self._handle_error(e, node)

    # ═══════════════ پرش و پایان زنجیره ═══════════════
    def jump(self, target: str | None) -> None:
        wf = self.current_wf()
        if not target or target not in (wf.get("nodes") or {}):
            if self.loop_frame:
                return self.loop_next()
            if self.stack:
                return self.do_return("")
            self.end("پایان جریان")
            return
        self.node = target
        self.save()

    def loop_iter(self, node: dict, body: dict) -> None:
        """تکرار کراندار: سقف سخت ۵۰ + break_when + شمارنده run.i (۵.۴)."""
        s = node.get("settings") or {}
        max_iter = min(int(s.get("max_iter") or self.limits.loop_default),
                       self.limits.loop_hard)
        if not self.loop_frame:
            self.loop_frame = {"node": node["id"], "i": 0}
        f = self.loop_frame
        if f["i"] >= max_iter or (s.get("break_when") and eval_cond(
                s["break_when"], self.vars.getter())):
            self.log("op", f"حلقه پس از {f['i']} دور تمام شد")
            self.loop_frame = None
            return self.jump(node.get("next"))
        self.scopes["run"]["i"] = f["i"]
        self.log("op", f"دور {f['i'] + 1} حلقه")
        f["i"] += 1
        self.jump(body.get("goto"))

    def loop_next(self) -> None:
        """پایان زنجیره بدنه → دور بعدی حلقه."""
        f = self.loop_frame
        if not f:
            return self.end("پایان جریان")
        self.node = f["node"]
        self.save()

    def do_return(self, value) -> None:
        """بازگشت از زیرجریان (۵.۶) — نتیجه در run.result."""
        frame = self.stack.pop() if self.stack else None
        self.scopes["result"] = self.interp(str(value or ""))
        self.log("op", f"بازگشت از زیرجریان؛ نتیجه: {self.scopes['result'] or '—'}")
        if not frame:
            return self.end("جریان تمام شد")
        self.workflow = frame.get("caller_workflow") or self.workflow
        self.node = frame.get("continue_node")
        wf = self.current_wf()
        if not self.node or self.node not in (wf.get("nodes") or {}):
            return self.end("پایان جریان (بدون ادامه فراخوانی)")
        self.save()

    def interp(self, text) -> str:
        return interp(text, self.vars.getter())

    def set_event(self, ev) -> None:
        """تعویض رویداد جاری — زمینه درون‌یابی (event.*) هم‌زمان می‌شود."""
        self.event = ev
        self.vars.event = ev

    # ═══════════════ انتظار و ازسرگیری ═══════════════
    def park_wait(self, wait: dict, msg: str = "") -> None:
        """ورود به waiting: وضعیت کامل ماندگار می‌شود (۵.۵)."""
        self.budget["active_ms"] += (now() - self._seg_start) * 1000
        wait["uid"] = self.uid
        wait["chat"] = self.chat
        self.wait = wait
        self.status = "waiting"
        if msg:
            self.log("info", msg)
        self.save()

    async def resume(self, ev, port_target: str | None = None) -> None:
        """ازسرگیری: waiting → running؛ port_target=None یعنی پایان زنجیره."""
        if self.status != "waiting":
            return
        self.status = "running"
        self.wait = None
        self.set_event(ev)
        self._seg_start = now()
        self.jump(port_target)          # مقصد یا منطق پایان زنجیره
        await self.run_loop()

    # ═══════════════ پایان‌ها ═══════════════
    def end(self, msg: str) -> None:
        self.status = "completed"
        self.ended_at = now()
        self.budget["active_ms"] += (now() - self._seg_start) * 1000
        self.log("info", f"✓ {msg}")
        self.save()

    def fail(self, err: EngineError) -> None:
        self.status = "failed"
        self.ended_at = now()
        self.error = err.record()
        self.log("error", f"{err.code.value}: {err.msg}")
        self.save()

    def _cancelled(self, reason: str) -> None:
        self.status = "cancelled"
        self.ended_at = now()
        self.wait = None
        self.log("info", f"اجرا لغو شد — {reason}")
        self.save()

    async def cancel(self, reason: str = "درخواست کاربر/ادمین") -> None:
        if self.status in ("completed", "failed", "cancelled"):
            return
        if self.status in ("pending", "waiting"):
            self._cancelled(reason)
        else:
            self.cancel_requested = True
            self.save()

    # ═══════════════ مدیریت خطا (۵.۷) ═══════════════
    def _handle_error(self, err: EngineError, node: dict) -> None:
        """سه سطح: عملیات → نود (پورت ضمنی on_error یا سیاست) → جریان."""
        self.log("error", f"{err.code.value}: {err.msg}")
        if err.fatal:
            return self.fail(err)
        # پورت ضمنی on_error (اعلان‌شده در اظهارنامه نوع — NC-1 ۴.۴)
        from .contracts import REGISTRY
        from .nodes import implicit_target
        spec = REGISTRY.get(node.get("type"))
        if spec and "on_error" in (spec.ports.get("implicit") or []):
            tgt = implicit_target(node, "on_error")
            if tgt:
                return self._goto_error_path(err, tgt)
        oe = node.get("on_error") or {}
        if oe.get("policy") == "goto" and oe.get("goto"):
            return self._goto_error_path(err, oe["goto"])
        if oe.get("policy") == "continue":
            self.log("info", "سیاست on_error نود: ادامه از خروجی پیش‌فرض")
            return self.jump(node.get("next"))
        # سیاست جریان
        ex = self.doc.get("exec") or {}
        policy = ex.get("error_policy") or "stop"
        if policy == "fallback" and ex.get("fallback_node"):
            return self._goto_error_path(err, ex["fallback_node"])
        if policy == "continue":
            self.log("info", "سیاست خطای جریان: ادامه")
            return self.jump(node.get("next"))
        return self.fail(err)

    def _goto_error_path(self, err: EngineError, target: str) -> None:
        self.scopes["run"]["error_code"] = err.code.value
        self.scopes["run"]["error_msg"] = err.msg[:120]
        wf = self.current_wf()
        if target in (wf.get("nodes") or {}):
            self.jump(target)
        else:
            self.fail(err)

    # ═══════════════ نمای استودیو (حالت توسعه/اشکال‌زدایی) ═══════════
    def view(self) -> dict:
        rows = []
        if self.sandbox is not None:
            for (uid, k), val in self.sandbox.uvars.items():
                if uid == self.uid:
                    rows.append({"scope": "user", "k": k, "v": val})
            for (chat, k), val in self.sandbox.cvars.items():
                if chat == self.chat:
                    rows.append({"scope": "chat", "k": k, "v": val})
            for k, val in self.sandbox.gvars.items():
                rows.append({"scope": "global", "k": k, "v": val})
        else:
            for k, val in self.store.uall(self.bot, self.uid).items():
                rows.append({"scope": "user", "k": k, "v": val})
            for k, val in self.store.call_(self.bot, self.chat).items():
                rows.append({"scope": "chat", "k": k, "v": val})
        for k, val in self.scopes["run"].items():
            rows.append({"scope": "run", "k": k, "v": str(val)})
        for k, val in self.scopes["args"].items():
            rows.append({"scope": "args", "k": k, "v": str(val)})
        rows.append({"scope": "run", "k": "result", "v": str(self.scopes["result"])})
        return {
            "run_id": self.run_id, "status": self.status,
            "workflow": self.workflow, "node": self.node,
            "trigger": self.trigger_type, "steps": self.budget["hops"],
            "ops": self.budget["ops"], "tg_calls": self.budget["tg"],
            "active_ms": round(self.budget["active_ms"]),
            "waiting": self.wait, "error": self.error,
            "vars": rows, "trace": self.trace[-20:],
            "log": self.logs[-60:], "sent": self.sent[-20:],
            "started_at": self.started_at, "ended_at": self.ended_at,
        }
