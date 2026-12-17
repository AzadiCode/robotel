# -*- coding: utf-8 -*-
"""engine2/nodes.py — رفتار انواع نود و تغذیه انتظارها

هر رفتار یا None برمی‌گرداند (ادامه به پورت‌ها/next)، یا Jump(target)،
یا Return(value)، یا خودش Run را به waiting/پایان می‌برد. چرخه گام و
بودجه‌ها در runtime.py است؛ اینجا فقط «رفتار اصلی» هر نوع (۵.۳ گام ۲).
"""
from __future__ import annotations

import re

from .contracts import IMPLICIT_PORT_IDS
from .errors import EngineError, ErrCode
from .events import TEXT_EVENTS
from .lang import eval_cond, norm_fa, pick_path, to_num, fa_digits


class Jump:
    __slots__ = ("target",)

    def __init__(self, target):
        self.target = target


class Return:
    __slots__ = ("value",)

    def __init__(self, value):
        self.value = value


# ═════ نقاط گسترش ماژول‌ها (فاز ۵ — bootstrap پر می‌کند) ═════
# هسته هیچ ماژولی را نمی‌شناسد؛ این دو دیکشنری تنها محل اتصال‌اند:
# رفتار نودهای ماژولی:      type → async fn(run, node) -> directive
MODULE_BEHAVIORS: dict = {}
# تغذیه انتظارهای ماژولی: wait.kind → async fn(run, node, wait, ev)
#   -> "resumed" | "ignored" | "waiting"   (همان قرارداد feed_event)
MODULE_WAITS: dict = {}


# ═══════════════ کمک‌گرهای پورت ═══════════════
def auto_ports(node: dict) -> list:
    """پورت‌های خودکارِ شرطی به‌ترتیب اظهار؛ پورت بدنه و پورت‌های ضمنی
    (on_error/on_result/…) جدا هستند — مسیرشان را موتور تعیین می‌کند."""
    return [p for p in (node.get("outputs") or [])
            if p.get("mode") == "auto" and p.get("kind") != "body"
            and p.get("when") and p.get("id") not in IMPLICIT_PORT_IDS]


def user_ports(node: dict) -> list:
    return [p for p in (node.get("outputs") or []) if p.get("mode") == "user"]


def body_port(node: dict):
    for p in node.get("outputs") or []:
        if p.get("kind") == "body":
            return p
    return None


def port_by_id(node: dict, pid: str):
    for p in node.get("outputs") or []:
        if p.get("id") == pid:
            return p
    return None


def implicit_target(node: dict, pid: str):
    """مقصد پورت ضمنی (on_error/on_result/on_timeout/on_submit/on_resume)."""
    p = port_by_id(node, pid)
    return p.get("goto") if p else None


def render_buttons(run, node: dict) -> list:
    """دکمه‌های قابل نمایش: when برقرار + درون‌یابی برچسب (۴.۴)."""
    out = []
    for p in user_ports(node):
        if p.get("when") and not eval_cond(p["when"], run.vars.getter()):
            continue
        out.append({"id": p.get("id"), "label": run.interp(p.get("label") or ""),
                    "kind": p.get("kind") or "goto",
                    "url": p.get("target") if p.get("kind") == "url" else None})
    return out


async def send_text(run, text: str, buttons=None, photo=None, silent=False) -> int:
    """ارسال پیام از طریق ترابور با شمارش بودجه تلگرام."""
    msg_id = await run.tg_call(
        lambda: run.transport.send_message(run.chat, text, buttons=buttons,
                                           photo=photo, silent=silent))
    run.scopes["run"]["last_msg_id"] = msg_id
    run.note_sent({"op": "send", "chat": run.chat, "text": text,
                   "buttons": buttons or [], "msg_id": msg_id})
    run.log("msg", "📤 پیام ارسال شد" +
            (f": «{text[:60]}{'…' if len(text) > 60 else ''}»" if text else ""))
    return msg_id


# ═══════════════ رفتار نودها ═══════════════
async def run_behavior(run, node: dict):
    """رفتار اصلی نود — گام ۲ چرخه WC-1."""
    t = node.get("type")
    s = node.get("settings") or {}
    if t in ("ui.message", "flow.error"):
        return await _behavior_message(run, node, s)
    if t == "flow.form":
        return await _behavior_form(run, node, s)
    if t == "flow.ask":
        return await _behavior_ask(run, node, s)
    if t in ("flow.router", "data.op"):
        if t == "data.op":
            for o in (s.get("ops") or []):
                run.op_tick()
                await run.ops.execute(o)
        return None                      # پورت‌ها/next در چرخه گام
    if t == "flow.wait":
        return await _behavior_wait(run, node, s)
    if t == "flow.loop":
        return None                      # در چرخه گام مدیریت می‌شود
    if t == "flow.call":
        return _behavior_call(run, node, s)
    if t == "flow.return":
        return Return(s.get("value") or "")
    if t == "integ.call":
        return await _behavior_integ(run, node, s)
    if t in MODULE_BEHAVIORS:                     # نودهای ماژولی (فاز ۵)
        return await MODULE_BEHAVIORS[t](run, node)
    raise EngineError(ErrCode.E_NODE_EXEC,
                      f"رفتار نود {t!r} در این موتور فعال نیست", node=node.get("id"))


async def _behavior_message(run, node, s) -> None:
    op = s.get("op") or "send"
    if op == "edit":
        mid = to_num(run.interp(str(s.get("edit_id") or
                                    "{run.last_msg_id}")))
        if mid is None:
            raise EngineError(ErrCode.E_NODE_EXEC,
                              "شناسه پیام برای ویرایش نامعتبر است",
                              node=node.get("id"))
        await run.tg_call(lambda: run.transport.edit_message_text(
            run.chat, int(mid), run.interp(s.get("text") or ""),
            buttons=render_buttons(run, node)))
        run.note_sent({"op": "edit", "chat": run.chat, "msg_id": int(mid),
                       "text": run.interp(s.get("text") or "")})
        return
    if op == "delete":
        mid = to_num(run.interp(str(s.get("delete_id") or
                                    "{run.last_msg_id}")))
        if mid is None:
            raise EngineError(ErrCode.E_NODE_EXEC,
                              "شناسه پیام برای حذف نامعتبر است",
                              node=node.get("id"))
        await run.tg_call(lambda: run.transport.delete_message(
            run.chat, int(mid)))
        run.note_sent({"op": "delete", "chat": run.chat, "msg_id": int(mid)})
        return
    # ارسال — متن شرطی alt (رفتار v1): نخستین شرط برقرار، متن جایگزین
    text = run.interp(s.get("text") or "")
    for alt in (s.get("alt") or []):
        if isinstance(alt, dict) and eval_cond(alt.get("when"),
                                               run.vars.getter()):
            text = run.interp(str(alt.get("text") or ""))
            break
    await send_text(run, text, buttons=render_buttons(run, node),
                    photo=s.get("photo"), silent=bool(s.get("silent")))


async def _behavior_form(run, node, s) -> None:
    from .runtime import now
    fields = [f for f in (s.get("fields") or []) if isinstance(f, dict)]
    if not fields:
        raise EngineError(ErrCode.E_NODE_EXEC, "فرم بدون سؤال است",
                          node=node.get("id"))
    await send_text(run, run.interp(s.get("text") or ""),
                    silent=bool(s.get("silent")))
    await send_text(run, "❓ " + run.interp(str(fields[0].get("q") or "")),
                    silent=bool(s.get("silent")))
    run.park_wait({"kind": "form", "node_id": node["id"], "capture": "all",
                   "q": 0, "answers": [],
                   "expires_at": now() + 24 * 3600},
                  f"فرم شروع شد؛ سؤال ۱ از {len(fields)}")


async def _behavior_ask(run, node, s) -> None:
    from .runtime import now
    await send_text(run, run.interp(s.get("text") or ""))
    run.park_wait({"kind": "ask", "node_id": node["id"], "capture": "all",
                   "expires_at": now() + 24 * 3600},
                  "منتظر پاسخ کاربر…")


async def _behavior_wait(run, node, s) -> None:
    pattern = str(s.get("pattern") or "")
    capture = s.get("capture") or ("pattern" if pattern else "all")
    timeout_min = float(to_num(s.get("timeout")) or 60)
    from .runtime import now
    run.park_wait({"kind": "wait", "node_id": node["id"],
                   "capture": capture, "pattern": pattern,
                   "expires_at": now() + timeout_min * 60},
                  "جریان متوقف شد؛ منتظر رویداد" +
                  (f" منطبق با «{pattern}»" if pattern else "") +
                  f" یا انقضا ({timeout_min} دقیقه)")


def _behavior_call(run, node, s) -> Jump:
    target_id = s.get("call")
    wfs = run.workflows()
    target = wfs.get(target_id)
    if not target or not target.get("entry"):
        raise EngineError(ErrCode.E_NODE_NOT_FOUND,
                          f"جریان مقصد پیدا نشد: {target_id!r}",
                          node=node.get("id"))
    if len(run.stack) >= run.limits.subflow_depth:
        raise EngineError(ErrCode.E_SUBFLOW_DEPTH,
                          f"عمق زیرجریان بیش از {run.limits.subflow_depth}")
    # آرگومان‌ها: «item=قهوه,qty=2» (شکل استودیو)
    args = dict(run.scopes["args"])
    for pair in str(s.get("args") or "").split(","):
        pair = pair.strip()
        if not pair or "=" not in pair:
            continue
        k, _, v = pair.partition("=")
        args[k.strip()] = run.interp(v.strip())
    run.scopes["args"] = args
    run.stack.append({"workflow": target_id,
                      "continue_node": node.get("next"),
                      "caller": node.get("id"),
                      "caller_workflow": run.current_wf().get("id")})
    run.log("op", f"ورود به زیرجریان «{target.get('title') or target_id}»")
    return Jump(target["entry"])


async def _behavior_integ(run, node, s) -> Jump | None:
    """درخواست وب: HTTPS، مهلت ۸ ثانیه، تلاش‌مجدد یک‌باره (شبکه و 5xx)،
    پورت‌های on_result/on_error مسیر ادامه را تعیین می‌کنند."""
    url = run.interp(str(s.get("url") or ""))
    try:
        res = await run.http_fetch(url)
        if res.status >= 500:                     # گذرا: یک تلاش مجدد
            run.log("warn", f"HTTP {res.status}؛ تلاش مجدد…")
            res = await run.http_fetch(url)
            if res.status >= 500:
                raise EngineError(
                    ErrCode.E_OP_RETRY_EXHAUSTED,
                    f"پاسخ ناموفق پس از تلاش مجدد: HTTP {res.status}",
                    node=node.get("id"), diag={"status": res.status})
    except EngineError as e:
        if e.retryable:                           # خطای شبکه: یک تلاش مجدد
            run.log("warn", f"{e.code.value}؛ تلاش مجدد…")
            try:
                res = await run.http_fetch(url)
            except EngineError as e2:
                e2.code = ErrCode.E_OP_RETRY_EXHAUSTED
                raise e2
        else:
            raise
    run.scopes["run"]["http_status"] = res.status
    if not res.ok():
        raise EngineError(ErrCode.E_NODE_EXEC,
                          f"پاسخ ناموفق: HTTP {res.status}", node=node.get("id"),
                          diag={"status": res.status})
    val = pick_path(res.json, str(s.get("pick") or "")) \
        if res.json is not None else None
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        val = _fmt(val)
    run.vars.set_user(str(s.get("var") or ""), str(val if val is not None
                                                   else "")[:200])
    run.log("op", f"نتیجه در {{{s.get('var')}}} ذخیره شد: "
                  f"{str(val)[:40] if val is not None else '—'}")
    tgt = implicit_target(node, "on_result")
    return Jump(tgt) if tgt else None


async def router_no_match(run, node) -> None:
    """متن عدم تطبیق مسیر شرطی — فقط وقتی هیچ پورت خودکاری برقرار نبود."""
    text = run.interp((node.get("settings") or {}).get("text") or "")
    if text:
        await send_text(run, text)


# ═══════════════ تغذیه انتظارها (ازسرگیری ۵.۵) ═══════════════
async def feed_event(run, ev) -> str:
    """رویداد ورودی به Run در انتظار — خروجی: resumed|ignored|waiting.
    پوشش متریک: پایان‌های پایانی از این مسیر هم شمرده و ثبت می‌شوند."""
    res = await _feed_event_impl(run, ev)
    eng = getattr(run, "engine", None)
    if eng is not None:
        eng._observe_run_end(run)
    return res


async def _feed_event_impl(run, ev) -> str:
    if run.status != "waiting" or not run.wait:
        return "ignored"
    w = run.wait
    node = run.node_obj(w.get("node_id"))
    if not node:
        run.fail(EngineError(ErrCode.E_NODE_EXEC, "نود انتظار پیدا نشد"))
        return "resumed"
    # زمینه درون‌یابی از این لحظه رویداد فعلی است (مثل {event.charge} در
    # عملیات‌های دکمه پرداخت)
    run.set_event(ev)

    # ── انقضای انتظار ────────────────────────────────────────
    if ev.type == "sys.timeout":
        return await _feed_timeout(run, node, ev)

    # ── انتظارهای ماژولی (فاز ۵: formx/payx/…) ───────────────
    # رویدادهای باقی‌مانده (متن/رسانه/callback/پرداخت/وب‌هوک) به
    # گرداننده‌ی همان نوع انتظار سپرده می‌شود؛ تصمیم ادامه با ماژول است.
    mw = MODULE_WAITS.get(w.get("kind"))
    if mw is not None:
        return await mw(run, node, w, ev)

    # ── مسیر سریع callback (قاعده ۵ توزیع ۶.۴) ───────────────
    if ev.type == "tg.callback" and w.get("kind") == "buttons":
        return await _feed_callback(run, node, w, ev)

    # ── پرداخت ───────────────────────────────────────────────
    if ev.type == "tg.payment.pre":
        await run.transport.answer_pre_checkout(ev.payload.get("pre_id"), ok=True)
        run.log("op", "پیش‌پرداخت تأیید شد (زیر مهلت ۱۰ ثانیه)")
        return "waiting"
    if ev.type == "tg.payment.ok":
        return await _feed_payment_ok(run, node, w, ev)

    # ── فرم چندسؤالی ─────────────────────────────────────────
    if w.get("kind") == "form" and ev.type in TEXT_EVENTS:
        return await _feed_form(run, node, w, ev)

    # ── پرسش آزاد ────────────────────────────────────────────
    if w.get("kind") == "ask" and ev.type in TEXT_EVENTS:
        return await _feed_ask(run, node, w, ev)

    # ── انتظار صریح (capture=all|pattern|none) ───────────────
    if w.get("kind") == "wait" and ev.type in TEXT_EVENTS:
        text = ev.text()
        pat = w.get("pattern") or ""
        ok = (w.get("capture") == "all" and ev.type in
              ("tg.message.text", "tg.message.media"))
        if w.get("capture") == "pattern" and pat:
            ok = norm_fa(pat) in norm_fa(text) or norm_fa(text) == norm_fa(pat)
        if ok:
            run.log("op", "انتظار پایان یافت؛ ادامه جریان")
            tgt = implicit_target(node, "on_resume") or node.get("next")
            await run.resume(ev, tgt)
            return "resumed"
        run.log("info", "پیام با الگوی انتظار منطبق نبود؛ نادیده گرفته شد")
        return "ignored"

    return "ignored"


async def _feed_timeout(run, node, ev) -> str:
    to = implicit_target(node, "on_timeout")
    if to:
        run.log("warn", "انتظار منقضی شد → مسیر on_timeout")
        await run.resume(ev, to)
        return "resumed"
    err = EngineError(ErrCode.E_WAIT_EXPIRED, "انتظار منقضی شد",
                      node=node.get("id"))
    run.status = "running"
    run.wait = None
    run.set_event(ev)
    from .runtime import now
    run._seg_start = now()
    run._handle_error(err, node)
    return "resumed"


async def _feed_callback(run, node, w, ev) -> str:
    port = port_by_id(node, str(ev.payload.get("data") or ""))
    if not port or port.get("id") not in (w.get("ports") or []):
        run.log("info", "callback ناشناخته نادیده گرفته شد")
        return "ignored"
    cb_id = ev.payload.get("cb_id")
    if cb_id:
        await run.transport.answer_callback(cb_id)
    run.log("op", f"کاربر روی «{port.get('label') or 'دکمه'}» کلیک کرد")
    kind = port.get("kind") or "goto"
    if kind != "pay":                     # عملیات پرداخت با رویداد charge اجرا می‌شود
        try:
            for o in (port.get("ops") or []):
                run.op_tick()
                await run.ops.execute(o)
        except EngineError as e:
            e.node = e.node or node.get("id")
            run.status = "running"
            run.wait = None
            run.set_event(ev)
            from .runtime import now
            run._seg_start = now()
            run._handle_error(e, node)
            return "resumed"
    if kind == "pay":
        # عملیات دکمه پرداخت فقط با رویداد پرداخت موفق اجرا می‌شود (charge
        # معتبر است)؛ کلیک فقط صورتحساب می‌سازد
        pay = port.get("pay") or {}
        await run.tg_call(lambda: run.transport.send_invoice(
            run.chat, port.get("label") or "پرداخت",
            int(to_num(pay.get("stars")) or 0), payload=port.get("id") or ""))
        run.log("info", f"صورتحساب {pay.get('stars') or 0} ستاره‌ای ارسال شد")
        run.save()
        return "waiting"
    if kind == "alert":
        if cb_id:
            await run.transport.answer_callback(
                cb_id, port.get("target") or "", show_alert=True)
        await run.resume(ev, node.get("next"))
        return "resumed"
    if kind == "url":
        await run.resume(ev, node.get("next"))
        return "resumed"
    if kind == "copy":
        if cb_id:
            await run.transport.answer_callback(cb_id, port.get("target") or "")
        await run.resume(ev, node.get("next"))
        return "resumed"
    # goto (و انواع نمایشی دیگر): ادامه از مقصد پورت
    await run.resume(ev, port.get("target"))
    return "resumed"


async def _feed_payment_ok(run, node, w, ev) -> str:
    """پرداخت موفق — idempotency روی charge؛ دوباره‌ثبت غیرممکن (۶.۴)."""
    charge = str(ev.payload.get("charge") or "")
    key = f"pay:{run.bot}:{charge}"
    if charge and not run.store.idem_once(key, "1", 86400 * 30):
        run.log("warn", "پرداخت تکراری رد شد (idempotency روی charge)")
        run.save()
        return "waiting"
    payload_pid = str(ev.payload.get("invoice_payload") or "")
    pay_port = None
    for pid in (w.get("ports") or []):
        p = port_by_id(node, pid)
        if p and p.get("kind") == "pay" and (not payload_pid or
                                             p.get("id") == payload_pid):
            pay_port = p
            break
    if not pay_port:
        run.log("info", "پرداخت بدون پورت فعال؛ نادیده گرفته شد")
        return "waiting"
    run.log("op", f"پرداخت {ev.payload.get('amount')} "
                  f"{ev.payload.get('currency') or 'XTR'} موفق بود")
    try:
        for o in (pay_port.get("ops") or []):
            run.op_tick()
            await run.ops.execute(o)
    except EngineError as e:
        e.node = e.node or node.get("id")
        run.status = "running"
        run.wait = None
        run.set_event(ev)
        from .runtime import now
        run._seg_start = now()
        run._handle_error(e, node)
        return "resumed"
    goto = (pay_port.get("pay") or {}).get("goto") or pay_port.get("target")
    await run.resume(ev, goto)
    return "resumed"


def _check_answer(q: dict, text: str, ev_type: str) -> bool:
    """اعتبارسنجی نوع پاسخ فرم — همان قواعد v1/پروتوتایپ."""
    t = q.get("type") or "text"
    if t in ("photo", "photo_optional"):
        if q.get("skip") and text == q["skip"]:
            return True
        return ev_type == "tg.message.media" or t == "photo_optional"
    if q.get("skip") and text == q["skip"]:
        return True
    digits = fa_digits(text)
    if t == "number":
        return bool(re.match(r"^-?\d+(\.\d+)?$", digits.strip()))
    if t == "phone":
        return bool(re.match(r"^\+?\d[\d\s-]{7,14}$", digits.strip()))
    if t == "email":
        return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", text.strip()))
    return text.strip() != ""


async def _feed_form(run, node, w, ev) -> str:
    s = node.get("settings") or {}
    fields = [f for f in (s.get("fields") or []) if isinstance(f, dict)]
    q = fields[w.get("q", 0)] if w.get("q", 0) < len(fields) else {}
    text = ev.text() or "عکس ارسال شد"
    if not _check_answer(q, text, ev.type):
        await run.tg_call(lambda: run.transport.send_message(
            run.chat, "⛔ پاسخ نامعتبر است؛ دوباره تلاش کن: " +
            run.interp(str(q.get("q") or ""))))
        run.save()
        return "waiting"
    if q.get("save"):
        run.vars.set_user(str(q["save"]), text)
    w.setdefault("answers", []).append(text)
    run.log("op", f"پاسخ {w['q'] + 1} ذخیره شد" +
            (f" در {{{q.get('save')}}}" if q.get("save") else ""))
    w["q"] = w.get("q", 0) + 1
    if w["q"] < len(fields):
        await run.tg_call(lambda: run.transport.send_message(
            run.chat, "❓ " + run.interp(str(fields[w["q"]].get("q") or "")),
            silent=bool(s.get("silent"))))
        run.save()
        return "waiting"
    if s.get("done"):
        await run.tg_call(lambda: run.transport.send_message(
            run.chat, run.interp(s["done"])))
    tgt = implicit_target(node, "on_submit") or node.get("next")
    await run.resume(ev, tgt)
    return "resumed"


async def _feed_ask(run, node, w, ev) -> str:
    s = node.get("settings") or {}
    text = ev.text()
    if s.get("save"):
        run.vars.set_user(str(s["save"]), text)
    run.log("op", "پاسخ آزاد ذخیره شد")
    if s.get("ticket"):
        n = _next_ticket_no(run)
        tag = run.interp(str(s.get("tag") or ""))
        who = run.vars.getter()
        body = (f"🎫 تیکت #{n}" + (f" [{tag}]" if tag else "") +
                f" از {who('name')} (@{who('username') or '—'}):\n{text}")
        await _notify_staff(run, body)
        await run.tg_call(lambda: run.transport.send_message(
            run.chat, f"🎫 تیکت شما به شماره {n} ثبت شد؛ "
                      f"کارکنان به‌زودی پاسخ می‌دهند."))
    if s.get("done"):
        await run.tg_call(lambda: run.transport.send_message(
            run.chat, run.interp(s["done"])))
    tgt = implicit_target(node, "on_submit") or node.get("next")
    await run.resume(ev, tgt)
    return "resumed"


def _next_ticket_no(run) -> int:
    if run.sandbox is not None:
        return 0
    cur = to_num(run.store.gget(run.bot, "_ticket_seq")) or 0
    run.store.gset(run.bot, "_ticket_seq", str(int(cur) + 1))
    return int(cur) + 1


async def _notify_staff(run, text: str) -> None:
    desk = (run.doc.get("settings") or {}).get("desk") or {}
    staff = [str(x) for x in (desk.get("staff") or [])]
    owner = str(run.doc.get("owner") or "")
    for t in dict.fromkeys(staff + [owner]):
        if t:
            await run.tg_call(lambda t=t: run.transport.send_message(t, text))


def _fmt(v) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)
