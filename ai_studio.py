# -*- coding: utf-8 -*-
"""ai_studio.py — دستیار هوشمند اختیاری استودیو (مرحلهٔ پایانی — بخش ۳)

لایهٔ کمکی روی موتور اصلی؛ نه جایگزین آن و نه موازی با آن:

  • AI فقط «نقشهٔ ساخت» تولید می‌کند (فهرست عملیات روی سند PDM 2) —
    هیچ کد اجرایی تولید و اجرا نمی‌کند؛
  • تطبیق با رجیستریِ واقعی، اعتبارسنجی ساختاری و بررسی اتصال‌ها همگی
    قطعی و سمت سرور انجام می‌شود؛ نود ناشناخته هرگز وارد سند نمی‌شود؛
  • خروجی فقط پس از «پیش‌نمایش قابل ویرایش + تأیید کاربر»، از همان مسیر
    ذخیرهٔ دستی (api_v2._pdm_store) اعمال و روی همان موتور آزمایشی
    (همان مسیر شبیه‌ساز) تست واقعی می‌شود؛
  • قابلیت پشتیبانی‌نشده صریح اعلام و جایگزین واقعی پیشنهاد می‌شود؛
  • خاموش بودن AI هیچ قابلیت اصلی (ساخت/ویرایش/ذخیره/تست/انتشار)
    را مختل نمی‌کند — استقلال کامل موتور از AI.

فرآیند (قرارداد بخش ۳ — به همین ترتیب):
  درخواست کاربر → استخراج نیازمندی‌ها (LLM) → نقشهٔ اولیه (LLM)
  → تطبیق با Registry واقعی (قطعی) → اعتبارسنجی ساختاری (قطعی)
  → بررسی اتصال‌ها (قطعی) → پیش‌نمایش قابل ویرایش (پاسخ plan)
  → تأیید کاربر (frontend) → اعمال از طریق موتور اصلی (pdm_store)
  → تست واقعی موتور (همان Simulator) → اعلام نتیجه (پاسخ apply)

مدیریت ارائه‌دهنده: از همان llm_post محصول (چندمدلی، timeout بودجه‌ای،
retry محدود، backoff خطای مدل) + سقف مصرف روزانه برای هر کاربر +
امکان خاموش‌کردن کامل (env یا تنظیم کاربر).

مسیرها:
  GET  /api/v2/ai/status                 وضعیت AI + مدل‌ها + مصرف
  POST /api/v2/ai/settings               روشن/خاموش و انتخاب مدل (هر کاربر)
  POST /api/v2/bots/<id>/ai/plan         خط‌لولهٔ طرح‌سازی (خروجی = پیش‌نمایش، ذخیره نمی‌شود)
  POST /api/v2/bots/<id>/ai/apply        اعمال سند تأییدشده + تست واقعی موتور
"""
from __future__ import annotations

import asyncio
import copy
import json
import os
import re
import time

from flask import jsonify, request

from core import app, authed, db, log, rate_ok
import api_v2
from api_v2 import (_catalog_engine, _issues_short, _masked_view, _own_bot_or_404,
                    _pdm_store, _rt, test_engine)
from ai import ai_ready, llm_post
from qa.simulator import Simulator

# ───────────────────────── تنظیمات و سقف‌ها ─────────────────────────
AI_PLAN_DAILY = int(os.environ.get("AI_PLAN_DAILY", "25"))     # سقف طرح‌سازی روزانه برای هر کاربر
AI_PLAN_TOKENS = int(os.environ.get("AI_PLAN_TOKENS", "3500")) # سقف توکن خروجی هر فراخوان
AI_PLAN_BUDGET = float(os.environ.get("AI_PLAN_TIMEOUT", "75"))  # بودجهٔ زمانی کل (ثانیه)
MAX_OPS = 30            # حداکثر عملیات هر طرح
MAX_NODES = 60          # حداکثر نود سند
TEXT_CAP = 3500         # سقف هر متن
NODE_ID_RE = re.compile(r"^[a-z0-9_]{1,30}$")
TABLE_FIELD_TYPES = {"text", "number", "phone", "email", "date", "bool", "select", "ref"}

# درون‌ریزی تست (فقط pytest): جایگزین فراخوان LLM — امضا: (messages) → (text, usage)
LLM_OVERRIDE = None


# ───────────────────────── رجیستری واقعی (منبع یگانه) ─────────────────────────
def _registry_types() -> dict:
    """انواع نود مجاز — مستقیم از رجیستری واقعی موتور (هیچ فهرست موازی‌ای ندارد)."""
    cat = _catalog_engine().registry_catalog()
    return {t["id"]: t for t in cat.get("types", [])}


def _catalog_brief() -> str:
    """کاتالوگ فشرده برای پرامپت — انواع نود + عملیات داده + ماژول‌ها + غیرفعال‌ها."""
    cat = _catalog_engine().registry_catalog()
    lines = []
    for tid, t in sorted(_registry_types().items()):
        sch = ", ".join(
            f"{f['k']}" + (f"({','.join(str(o) for o in f['options'])})" if f.get("options") else "")
            + ("*" if f.get("req") else "")
            for f in (t.get("schema") or [])[:10])
        lines.append(f"- {tid} | {t.get('title')} | {t.get('desc', '')[:80]} | fields: {sch or '—'}")
    ops = "\n".join(f"- {o['name']}({','.join(o.get('params', []))})" for o in cat.get("ops", []))
    mods = []
    for kind, items in (api_v2.AZADI_REGISTRY.catalog().get("kinds") or {}).items():
        for m in items:
            mods.append(f"- {m['id']} ({m['name']}): {str(m.get('description') or '')[:70]}")
    disabled = "\n".join(f"- {k}: غیرفعال — استفاده نکن و اگر خواسته شد در unsupported اعلام کن ({v[:60]}…)"
                         for k, v in (cat.get("disabled") or {}).items())
    return ("\nNODE TYPES (the ONLY allowed \"type\" values):\n" + "\n".join(lines)
            + "\n\nDATA OPS (for data.op nodes — settings.ops[]):\n" + ops
            + "\n\nENGINE MODULES (available capabilities):\n" + "\n".join(mods[:60])
            + "\n\nDISABLED TYPES:\n" + (disabled or "—"))


# ───────────────────────── پرامپت‌ها ─────────────────────────
def _system_prompt() -> str:
    return (
        "You are the optional AI assistant of the Azadi BotMaker studio. "
        "You design Telegram bot workflows as DATA, never as code.\n\n"
        "STRICT RULES\n"
        "1. Output exactly ONE valid JSON object and NOTHING else (no markdown fences, no prose).\n"
        "2. You may ONLY use node types from NODE TYPES and ops from DATA OPS below. "
        "Never invent a type, op, port id, or field type.\n"
        "3. If the user asks for a capability that is NOT achievable with this catalog, you MUST "
        "list it in \"unsupported\" with a REAL alternative from the catalog. Never fake success.\n"
        "4. All user-facing texts (title, text, labels, questions, options) MUST be in Persian (فارسی).\n"
        "5. You never write executable code, scripts or expressions — only the JSON data below.\n"
        "6. Variable placeholders inside texts use {name} form, e.g. \"سلام {name}\".\n"
        "7. Node ids: ^[a-z0-9_]{1,30}$ , unique, short (n_start, n_form, n_menu...).\n"
        "8. When modifying an existing bot use surgical ops (set_settings / remove_node / "
        "reconnect) — never recreate unrelated parts; never remove the start node.\n"
        "9. Every goto/target you write MUST reference an id that exists in the plan output or "
        "already exists in the current bot.\n"
        "10. Declare EVERY table you reference in data ops (the 'table' parameter) inside "
        "\"data_model\" with its fields; and every variable you write (form save / ask save / "
        "op var) is better declared via data_model or existing vars.\n"
        "11. The workflow graph must be ACYCLIC: never jump back to a previous node. For "
        "repetition use flow.loop — the runtime iterates it; the graph itself has no back-edge. "
        "For counting/aggregation prefer data.op (data.find + var.calc) over manual loops.\n\n"
        "OUTPUT JSON CONTRACT\n"
        "{\n"
        "  \"name\": \"string or null (new bot name, only when creating)\",\n"
        "  \"requirements\": [\"short extracted requirements\"],\n"
        "  \"capabilities\": [\"catalog capability ids you used\"],\n"
        "  \"unsupported\": [{\"want\": \"...\", \"why\": \"...\", \"alternative\": \"...\"}],\n"
        "  \"data_model\": [{\"table\": \"users\", \"fields\": [{\"name\": \"email\", "
        "\"type\": \"email\", \"required\": true, \"unique\": true}]}],\n"
        "  \"ops\": [\n"
        "    {\"op\": \"add_node\", \"id\": \"n_start\", \"type\": \"ui.message\", \"title\": \"...\", "
        "\"settings\": {\"text\": \"...\"}, \"buttons\": [{\"label\": \"شروع\", \"goto\": \"n_form\"}], "
        "\"branches\": [{\"when\": {\"var\": \"age\", \"op\": \">=\", \"value\": \"18\"}, \"goto\": \"n_ok\"}], "
        "\"next\": \"n_after\", \"on_error\": \"n_err\", \"pos\": [120, 80]},\n"
        "    {\"op\": \"set_settings\", \"id\": \"n_start\", \"settings\": {\"text\": \"...\"}},\n"
        "    {\"op\": \"remove_node\", \"id\": \"n_old\"},\n"
        "    {\"op\": \"reconnect\", \"node\": \"n_start\", \"port\": \"btn_0_0 or next\", \"to\": \"n_new\"},\n"
        "    {\"op\": \"set_start\", \"target\": \"n_start\"},\n"
        "    {\"op\": \"set_command\", \"command\": \"register\", \"target\": \"n_form\"}\n"
        "  ]\n"
        "}\n\n"
        "SEMANTIC NOTES\n"
        "- ui.message: buttons become inline buttons; use branches for conditions.\n"
        "- flow.router: use branches only; \"next\" is its default (else) path.\n"
        "- form.builder: settings {text, fields: [{id, q, type, save, when?, options?, min?, max?}], "
        "timeout_min?}; field types: text, number, phone, email, date, select, confirm, photo; "
        "the submit target goes in \"next\", validation failure target in \"on_error\"; "
        "conditional fields use \"when\": {var, op, value}.\n"
        "- data.op: settings {ops: [...]} with DATA OPS; query results land in variables you name.\n"
        "- integ.request / integ.call: settings {method, url, ...} for external APIs.\n"
        "- pay.charge: settings {amount, currency: XTR|IRT, title, desc?} — payment is always "
        "server-confirmed by the engine.\n"
        "- flow.wait: settings {kind: buttons|text|webhook|payment|reminder, timeout_s?}.\n"
        "- flow.ask: asks one free-text question; save the answer into a variable.\n"
        "- flow.call / flow.return: sub-workflow call and return.\n"
        "- flow.loop: bounded loop over rows; flow.error: error handling path.\n\n"
        + _catalog_brief()
    )


def _doc_brief(doc: dict) -> str:
    wf = doc["workflows"][0]
    nodes = []
    for nid, n in list((wf.get("nodes") or {}).items())[:MAX_NODES]:
        nodes.append({"id": nid, "type": n.get("type"), "title": n.get("title"),
                      "settings": n.get("settings"),
                      "outputs": n.get("outputs") or [], "next": n.get("next")})
    parts = ["CURRENT BOT (workflow nodes — ids are fixed, reuse them for edits):",
             json.dumps(nodes, ensure_ascii=False)[:9000],
             "runtime: " + json.dumps(doc.get("bot", {}).get("runtime", {}),
                                      ensure_ascii=False)[:800]]
    if (doc.get("data") or {}).get("tables"):
        parts.append("tables: " + json.dumps(doc["data"]["tables"],
                                             ensure_ascii=False)[:1500])
    return "\n".join(parts)


def _user_prompt(req: str, doc: dict, mode: str) -> str:
    head = {
        "create": "MODE: design a NEW workflow from scratch for this request.",
        "add": "MODE: ADD capabilities to the existing bot below (never delete unrelated parts).",
        "fix": "MODE: FIX/ADJUST the existing bot below (surgical changes only).",
    }.get(mode, "MODE: design the workflow for this request.")
    return (head + "\n\nUSER REQUEST (Persian):\n" + req
            + "\n\n" + _doc_brief(doc)
            + "\n\nRemember: ONLY the JSON object; only catalog node types/ops; Persian texts.")


# ───────────────────────── ابزارهای قطعی (بدون LLM) ─────────────────────────
def _extract_json(text):
    """استخراج JSON از پاسخ مدل — بدون هیچ تفسیر آزاد."""
    if not isinstance(text, str):
        return None
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    try:
        return json.loads(s)
    except Exception:
        pass
    a, b = s.find("{"), s.rfind("}")
    if a >= 0 and b > a:
        try:
            return json.loads(s[a:b + 1])
        except Exception:
            return None
    return None


def _cap_settings(v, depth=0):
    """سقف‌گذاری امن روی تنظیمات — بدون اجرای هیچ کد، فقط داده."""
    if depth > 5:
        return None
    if isinstance(v, str):
        return v[:TEXT_CAP]
    if v is None or isinstance(v, (int, float, bool)):
        return v
    if isinstance(v, list):
        return [_cap_settings(x, depth + 1) for x in v[:16]]
    if isinstance(v, dict):
        return {str(k)[:40]: _cap_settings(val, depth + 1)
                for k, val in list(v.items())[:24]}
    return str(v)[:200]


def _blank_doc(bot: dict, uid) -> dict:
    """سند خالی سرور — هم‌شکل blank استودیو + پیش‌فرض‌های معتبر موتور."""
    return {
        "pdm": 2, "id": str(bot["_id"]), "owner": uid,
        "meta": {"name": str(bot.get("name") or "ربات تازه")[:60], "payments": True,
                 "source": "ai", "created": int(time.time()), "updated": int(time.time())},
        "bot": {"runtime": {"start": None, "fallback": None, "commands": {},
                            "allowed_updates": ["message", "callback_query"]},
                 "publish": {"active": False, "username": ""}},
        "settings": {"desk": {"staff": [], "closed": "", "reply_btn": ""}},
        "events": [],
        "workflows": [{"id": "wf_main", "title": "جریان اصلی", "entry": None, "nodes": {}}],
        "data": {"vars": {}, "globals": {}, "tables": [], "relations": []},
        "exec": {"error_policy": "stop", "cancel_command": "cancel"},
        "version": {"pdm": 2, "n": 1, "history": []},
        "view": {"nodes": {}, "cam": None, "groups": []},
    }


def _ensure_wf_shape(doc: dict) -> None:
    """تضمین شکل حداقلی سند — روی سند ذخیره‌شده و سند تازه یکسان."""
    if not isinstance(doc.get("workflows"), list) or not doc["workflows"]:
        doc["workflows"] = [{"id": "wf_main", "title": "جریان اصلی",
                             "entry": None, "nodes": {}}]
    wf = doc["workflows"][0]
    wf.setdefault("id", "wf_main")
    wf.setdefault("title", "جریان اصلی")
    wf.setdefault("entry", None)
    wf.setdefault("nodes", {})
    doc.setdefault("view", {"nodes": {}, "cam": None, "groups": []})
    doc.setdefault("data", {})
    doc["data"].setdefault("vars", {})
    doc["data"].setdefault("globals", {})
    doc["data"].setdefault("tables", [])
    doc["data"].setdefault("relations", [])
    doc.setdefault("bot", {})
    doc["bot"].setdefault("runtime", {"start": None, "fallback": None, "commands": {}})
    doc["bot"]["runtime"].setdefault("commands", {})
    doc.setdefault("meta", {"name": "ربات تازه", "payments": True,
                            "source": "ai", "created": 0, "updated": 0})


def _normalize_node(raw: dict, types: dict):
    """تبدیل نود طرح به شکل استاندارد سند + پالایش نوع — خروجی قطعی.

    برگشت: (node | None, reason | None) — نوع ناشناخته هرگز عبور نمی‌کند.
    """
    tid = str(raw.get("type") or "")
    if tid not in types:
        return None, f"نوع نود «{tid}» در رجیستری موتور نیست"
    nid = str(raw.get("id") or "")
    if not NODE_ID_RE.match(nid):
        return None, f"شناسهٔ نود نامعتبر: {nid!r}"
    settings = raw.get("settings") if isinstance(raw.get("settings"), dict) else {}
    node = {"id": nid, "type": tid,
            "title": str(raw.get("title") or nid)[:60],
            "note": "", "frame": "", "on_entry": [],
            "settings": _cap_settings(settings), "outputs": [],
            "next": None, "on_error": {}}

    outputs = []
    for i, b in enumerate((raw.get("buttons") or [])[:8]):
        if not isinstance(b, dict):
            continue
        label = str(b.get("label") or b.get("text") or "").strip()[:40]
        target = str(b.get("goto") or b.get("target") or "").strip()
        if not label or not NODE_ID_RE.match(target or ""):
            continue
        outputs.append({"id": f"btn_{i}_0", "mode": "user", "kind": "goto",
                        "label": label, "target": target, "ops": []})
    for i, br in enumerate((raw.get("branches") or [])[:6]):
        if not isinstance(br, dict):
            continue
        w = br.get("when") if isinstance(br.get("when"), dict) else {}
        target = str(br.get("goto") or br.get("target") or "").strip()
        when = {"var": str(w.get("var") or "")[:30],
                "op": str(w.get("op") or "==")[:4],
                "value": str(w.get("value") or "")[:120]}
        if not when["var"] or not NODE_ID_RE.match(target or ""):
            continue
        slug = re.sub(r"[^a-z0-9_]", "", f"{when['var']}_{when['op']}".lower())[:16] or str(i)
        outputs.append({"id": f"p_{slug}", "mode": "auto", "kind": "goto",
                        "when": when, "goto": target})
    nxt = str(raw.get("next") or "").strip()
    err = str(raw.get("on_error") or "").strip()
    if tid == "form.builder":
        # فرم: مقصدِ ثبت موفق = پورت ضمنی on_submit؛ خطا = on_error
        if NODE_ID_RE.match(nxt or ""):
            outputs.append({"id": "on_submit", "mode": "auto", "kind": "goto", "goto": nxt})
        if NODE_ID_RE.match(err or ""):
            outputs.append({"id": "on_error", "mode": "auto", "kind": "goto", "goto": err})
    else:
        if NODE_ID_RE.match(nxt or ""):
            node["next"] = nxt
        if NODE_ID_RE.match(err or ""):
            node["on_error"] = {"goto": err}
    node["outputs"] = outputs
    return node, None


def _apply_plan(base: dict, plan: dict):
    """اعمال قطعی طرح روی رونوشت سند — با گاردهای امنیتی و گزارش شفاف.

    برگشت: (doc, applied[], rejected[], unsupported[]) — هیچ عملیات نامعتبری
    بی‌صدا حذف نمی‌شود؛ همه در rejected/unsupported گزارش می‌شوند.
    """
    types = _registry_types()
    _ensure_wf_shape(base)
    wf = base["workflows"][0]
    rejected, unsupported = [], []
    for u in (plan.get("unsupported") or []):
        if isinstance(u, dict) and u.get("want"):
            unsupported.append({"want": str(u.get("want"))[:80],
                                "why": str(u.get("why") or "در رجیستری موتور وجود ندارد")[:160],
                                "alternative": str(u.get("alternative") or "—")[:160]})
    applied = []
    ops = [o for o in (plan.get("ops") or []) if isinstance(o, dict)][:MAX_OPS]

    for raw in ops:
        op = str(raw.get("op") or "")
        if op == "add_node":
            node, why = _normalize_node(raw, types)
            if node is None:
                rejected.append({"op": "add_node", "id": str(raw.get("id") or ""),
                                 "reason": why})
                if "در رجیستری موتور نیست" in (why or ""):
                    unsupported.append({"want": f"نوع نود {raw.get('type')}",
                                        "why": "این نوع نود در رجیستری موتور وجود ندارد",
                                        "alternative": "از انواع موجود در پالت استودیو استفاده کن"})
                continue
            if node["id"] in wf["nodes"]:
                k = 2
                while f"{node['id'][:26]}_{k}" in wf["nodes"]:
                    k += 1
                node["id"] = f"{node['id'][:26]}_{k}"
            if len(wf["nodes"]) >= MAX_NODES:
                rejected.append({"op": "add_node", "id": node["id"],
                                 "reason": f"سقف {MAX_NODES} نود"})
                continue
            wf["nodes"][node["id"]] = node
            pos = raw.get("pos")
            if isinstance(pos, (list, tuple)) and len(pos) == 2:
                try:
                    base["view"]["nodes"][node["id"]] = {"x": int(pos[0]), "y": int(pos[1])}
                except (TypeError, ValueError):
                    pass
            applied.append({"op": "add_node", "id": node["id"], "type": node["type"]})

        elif op == "set_settings":
            nid = str(raw.get("id") or "")
            node = wf["nodes"].get(nid)
            if node is None:
                rejected.append({"op": op, "id": nid, "reason": "نود وجود ندارد"})
                continue
            if isinstance(raw.get("settings"), dict):
                node["settings"].update(_cap_settings(raw["settings"]))
                applied.append({"op": "set_settings", "id": nid})

        elif op == "remove_node":
            nid = str(raw.get("id") or "")
            if nid not in wf["nodes"]:
                rejected.append({"op": op, "id": nid, "reason": "نود وجود ندارد"})
                continue
            if nid == (base["bot"]["runtime"].get("start")) or len(wf["nodes"]) <= 1:
                rejected.append({"op": op, "id": nid,
                                 "reason": "نود شروع یا آخرین نود حذف نمی‌شود"})
                continue
            del wf["nodes"][nid]
            base["view"]["nodes"].pop(nid, None)
            applied.append({"op": "remove_node", "id": nid})

        elif op == "reconnect":
            nid = str(raw.get("node") or "")
            port = str(raw.get("port") or "")
            to = str(raw.get("to") or "")
            node = wf["nodes"].get(nid)
            if node is None or not NODE_ID_RE.match(to or ""):
                rejected.append({"op": op, "id": nid, "reason": "نود یا مقصد نامعتبر"})
                continue
            if port == "next":
                node["next"] = to
            else:
                p = next((x for x in node["outputs"] if x.get("id") == port), None)
                if p is None:
                    rejected.append({"op": op, "id": nid,
                                     "reason": f"پورت {port} روی این نود وجود ندارد"})
                    continue
                if p.get("mode") == "auto":
                    p["goto"] = to
                else:
                    p["target"] = to
            applied.append({"op": "reconnect", "id": nid, "port": port})

        elif op == "set_start":
            to = str(raw.get("target") or "")
            if to not in wf["nodes"]:
                rejected.append({"op": op, "id": to, "reason": "نود مقصد وجود ندارد"})
                continue
            base["bot"]["runtime"]["start"] = to
            wf["entry"] = to
            applied.append({"op": "set_start", "id": to})

        elif op == "set_command":
            cmd = re.sub(r"[^a-z0-9_]", "", str(raw.get("command") or "").lower())[:24]
            to = str(raw.get("target") or "")
            if not cmd or to not in wf["nodes"]:
                rejected.append({"op": op, "command": cmd, "reason": "دستور یا مقصد نامعتبر"})
                continue
            base["bot"]["runtime"]["commands"][cmd] = to
            applied.append({"op": "set_command", "command": cmd})

        else:
            rejected.append({"op": op, "reason": "عملیات ناشناخته"})

    name = str(plan.get("name") or "").strip()
    if name:
        base["meta"]["name"] = name[:60]

    # مدل داده — فقط با نوع‌های مجاز جدول
    for t in (plan.get("data_model") or [])[:16]:
        if not isinstance(t, dict):
            continue
        tname = re.sub(r"[^a-z0-9_]", "", str(t.get("table") or "").lower())[:30]
        if not tname:
            continue
        fields = []
        for f in (t.get("fields") or [])[:12]:
            if not isinstance(f, dict):
                continue
            fname = re.sub(r"[^a-z0-9_]", "", str(f.get("name") or "").lower())[:30]
            ftype = str(f.get("type") or "text")
            if not fname or ftype not in TABLE_FIELD_TYPES:
                continue
            fld = {"name": fname, "type": ftype}
            if f.get("required"):
                fld["required"] = True
            if f.get("unique"):
                fld["unique"] = "table"
            fields.append(fld)
        if fields and not any(x.get("name") == tname for x in base["data"]["tables"]):
            base["data"]["tables"].append({"name": tname, "fields": fields})

    # اگر شروع خالی است و نودی هست، اولین نود شروع می‌شود (سندِ همیشه قابل اجرا)
    if not base["bot"]["runtime"].get("start") and wf["nodes"]:
        first = next(iter(wf["nodes"]))
        base["bot"]["runtime"]["start"] = first
        wf["entry"] = first
    _declare_written_vars(base)
    _declare_used_tables(base)
    _break_cycles(base, rejected)
    base["meta"]["updated"] = int(time.time())
    return base, applied, rejected, unsupported[:12]


def _break_cycles(doc: dict, rejected: list) -> None:
    """گراف جریان بی‌چرخه است (قانون موتور — LOOP_ORPHAN): رانتایم خودش حلقه می‌چرخاند.

    هر یال بازگشتی که طرح بسازد، قطعی و بی‌صدا-حذف‌نشدنی قطع می‌شود؛
    گزارشش در rejected می‌آید تا کاربر بداند چه شد.
    """
    wf = doc["workflows"][0]
    for _round in range(12):
        nodes = wf.get("nodes") or {}
        color: dict[str, int] = {}          # 0=سفید 1=خاکستری 2=سیاه
        broke = {"v": False}

        def _edges(nid):
            n = nodes.get(nid) or {}
            out = []
            if n.get("next"):
                out.append(("next", n["next"]))
            for p in (n.get("outputs") or []):
                if p.get("mode") == "user":
                    if p.get("kind") == "pay":
                        if (p.get("pay") or {}).get("goto"):
                            out.append((p["id"], p["pay"]["goto"]))
                    elif p.get("target"):
                        out.append((p["id"], p["target"]))
                elif p.get("mode") == "auto" and p.get("goto"):
                    out.append((p["id"], p["goto"]))
            oe = (n.get("on_error") or {}).get("goto")
            if oe:
                out.append(("on_error", oe))
            return out

        def _cut(node, pid, tgt):
            if pid == "next":
                node["next"] = None
            elif pid == "on_error":
                node["on_error"] = {}
            else:
                for p in (node.get("outputs") or []):
                    if p.get("id") == pid:
                        if p.get("mode") == "user":
                            p.pop("target", None)
                        else:
                            p.pop("goto", None)
            rejected.append({"op": "cycle-guard", "id": pid,
                             "reason": f"پرش بازگشتی به «{tgt}» حذف شد — گراف جریان "
                                       "باید بی‌چرخه باشد (حلقهٔ رسمی: نود flow.loop)"})

        def dfs(nid):
            color[nid] = 1
            node = nodes.get(nid) or {}
            for pid, tgt in _edges(nid):
                if tgt not in nodes:
                    continue
                c = color.get(tgt, 0)
                if c == 1:                       # یال بسته‌کنندهٔ چرخه
                    _cut(node, pid, tgt)
                    broke["v"] = True
                    break
                if c == 0:
                    dfs(tgt)
                    if broke["v"]:
                        break
            color[nid] = 2

        for nid in list(nodes):
            if color.get(nid, 0) == 0:
                dfs(nid)
                if broke["v"]:
                    break
        if not broke["v"]:
            return


def _declare_used_tables(doc: dict) -> None:
    """اعلان خودکار جداولِ ارجاع‌شده در عملیات داده — قانون موتور: جدول باید اعلان شود.

    قطعی و بدون LLM: فیلدهای جدول از خودِ عملیات نوشتنی (keys/data) استخراج
    می‌شود؛ جدول فقط‌خواندنی با طرح حداقلی اعلان می‌شود.
    """
    tables = {t.get("name"): t for t in (doc["data"].get("tables") or [])
              if isinstance(t, dict) and t.get("name")}
    for wf in doc.get("workflows", []):
        for n in (wf.get("nodes") or {}).values():
            if n.get("type") != "data.op":
                continue
            for o in ((n.get("settings") or {}).get("ops") or []):
                if not isinstance(o, dict):
                    continue
                tname = re.sub(r"[^a-z0-9_]", "", str(o.get("table") or "").lower())[:30]
                if not tname or tname in tables:
                    continue
                fields = []
                for k in list(o.get("keys") or [])[:12]:
                    if isinstance(k, str) and k.strip():
                        fields.append({"name": re.sub(r"[^a-z0-9_]", "", k.lower())[:30] or "k",
                                       "type": "text"})
                data = o.get("data")
                if isinstance(data, dict):
                    for k in list(data.keys())[:12]:
                        fname = re.sub(r"[^a-z0-9_]", "", str(k).lower())[:30]
                        if fname and not any(f["name"] == fname for f in fields):
                            fields.append({"name": fname, "type": "text"})
                if not fields:
                    fields = [{"name": "value", "type": "text"}]
                tables[tname] = {"name": tname, "fields": fields[:12]}
                doc["data"].setdefault("tables", []).append(tables[tname])


def _declare_written_vars(doc: dict) -> None:
    """اعلان خودکار متغیرهای نوشتنی طرح — قانون موتور: نوشتن فقط در متغیر معلن.

    قطعی و بدون LLM: هر متغیری که فرم/پرسش/عملیات داده رویش می‌نویسد،
    اگر هنوز در data.vars اعلان نشده و builtin هم نیست، اعلان می‌شود.
    """
    from engine2.scopes import BUILTINS
    wrote = set()
    for wf in doc.get("workflows", []):
        for n in (wf.get("nodes") or {}).values():
            s = n.get("settings") or {}
            t = n.get("type")
            if t == "form.builder":
                for f in (s.get("fields") or []):
                    if isinstance(f, dict) and f.get("save"):
                        wrote.add(str(f["save"]))
            elif t == "flow.ask":
                if s.get("save"):
                    wrote.add(str(s["save"]))
            if t == "data.op":
                for o in (s.get("ops") or []):
                    if isinstance(o, dict) and o.get("var"):
                        wrote.add(str(o["var"]))
    vars_ = doc.setdefault("data", {}).setdefault("vars", {})
    for v in wrote:
        if v and v not in BUILTINS and v not in vars_:
            vars_[v] = ""


def _llm_json(messages, max_tokens, model=None):
    """فراخوان یگانهٔ LLM — در تست قابل جایگزینی (LLM_OVERRIDE)."""
    if LLM_OVERRIDE is not None:
        return LLM_OVERRIDE(messages)
    return llm_post(messages, max_tokens, temperature=0.2,
                    timeout=AI_PLAN_BUDGET, model=model or None,
                    total_timeout=AI_PLAN_BUDGET)


def _models_list() -> list:
    try:
        from ai import _usable_models
        return [m for m in _usable_models(None) if m][:10]
    except Exception:                                   # noqa: BLE001
        return []


# ───────────────────────── وضعیت و تنظیمات AI ─────────────────────────
def _user_ai_state(uid) -> dict:
    u = db.users.find_one({"_id": uid}) or {}
    st = u.get("ai") or {}
    usage = u.get("ai_usage") or {}
    return {"enabled": bool(st.get("enabled", True)),
            "model": str(st.get("model") or ""),
            "usage": {"day": usage.get("day"),
                      "count": int(usage.get("count") or 0),
                      "limit": AI_PLAN_DAILY}}


@app.get("/api/v2/ai/status")
@authed
def api_ai_status(uid):
    """وضعیت شفاف AI: پیکربندی سرور + فعال‌بودن برای این کاربر + مدل‌ها + مصرف."""
    return jsonify(configured=ai_ready(), engine_independent=True,
                   models=_models_list() if ai_ready() else [],
                   **_user_ai_state(uid))


@app.post("/api/v2/ai/settings")
@authed
def api_ai_settings(uid):
    """تنظیم کاربر: روشن/خاموش کردن دستیار و انتخاب مدل — موتور بی‌تأثیر می‌ماند."""
    d = request.get_json(silent=True) or {}
    upd = {}
    if "enabled" in d:
        upd["ai.enabled"] = bool(d.get("enabled"))
    if "model" in d:
        m = str(d.get("model") or "").strip()
        if m and m not in _models_list():
            return jsonify(error="مدل انتخابی در فهرست مدل‌های فعال سرور نیست"), 400
        upd["ai.model"] = m
    if upd:
        db.users.update_one({"_id": uid}, {"$set": upd}, upsert=True)
    return jsonify(ok=True, **_user_ai_state(uid))


# ───────────────────────── خط‌لولهٔ طرح‌سازی ─────────────────────────
def _provider_fail(e) -> tuple:
    return (jsonify(error=f"خطای ارائه‌دهندهٔ هوش مصنوعی: {str(e)[:180]}",
                    provider_error=True), 502)


@app.post("/api/v2/bots/<bot_id>/ai/plan")
@authed
def api_ai_plan(uid, bot_id):
    """درخواست طبیعی → پیش‌نمایش قابل ویرایش. هیچ چیزی ذخیره نمی‌شود."""
    bot, err = _own_bot_or_404(uid, bot_id)
    if err:
        return err
    if not ai_ready():
        return jsonify(error="دستیار هوشمند فعال نیست — ارائه‌دهندهٔ AI روی سرور تنظیم "
                             "نشده است؛ ساخت دستی استودیو کامل در دسترس است",
                       configured=False), 503
    st = _user_ai_state(uid)
    if not st["enabled"]:
        return jsonify(error="دستیار هوشمند از تنظیمات شما خاموش است",
                       disabled_by_user=True), 503
    day = time.strftime("%Y-%m-%d")
    u = db.users.find_one({"_id": uid}) or {}
    usage = u.get("ai_usage") or {}
    used = int(usage.get("count") or 0) if usage.get("day") == day else 0
    if used >= AI_PLAN_DAILY:
        return jsonify(error=f"سقف روزانهٔ طرح‌سازی با AI ({AI_PLAN_DAILY}) پر شده است؛ "
                             "از ساخت دستی استفاده کن یا فردا دوباره بیا"), 429

    d = request.get_json(silent=True) or {}
    req_text = str(d.get("request") or "").strip()[:4000]
    if not req_text:
        return jsonify(error="درخواست خالی است"), 400
    mode = d.get("mode") if d.get("mode") in ("create", "add", "fix") else \
        ("add" if isinstance(bot.get("pdm"), dict) else "create")

    current = bot.get("pdm") if isinstance(bot.get("pdm"), dict) else None
    base_doc = copy.deepcopy(current) if current else _blank_doc(bot, uid)
    _ensure_wf_shape(base_doc)

    t0 = time.monotonic()
    messages = [{"role": "system", "content": _system_prompt()},
                {"role": "user", "content": _user_prompt(req_text, base_doc, mode)}]
    model = st.get("model") or None
    calls = 0
    try:
        raw, _usage = _llm_json(messages, AI_PLAN_TOKENS, model)
        calls += 1
    except Exception as e:                              # noqa: BLE001
        return _provider_fail(e)
    plan = _extract_json(raw)
    if plan is None:
        messages += [{"role": "assistant", "content": str(raw)[:1200]},
                     {"role": "user", "content":
                      "Your previous reply was not valid JSON. Reply again with ONLY "
                      "the JSON object, nothing else."}]
        try:
            raw, _usage = _llm_json(messages, AI_PLAN_TOKENS, model)
            calls += 1
        except Exception as e:                          # noqa: BLE001
            return _provider_fail(e)
        plan = _extract_json(raw)
        if plan is None:
            return jsonify(error="پاسخ ارائه‌دهنده قابل تفسیر نبود؛ درخواست را "
                                "ساده‌تر بنویس یا دوباره تلاش کن",
                           provider_error=True), 502

    if not isinstance(plan.get("ops"), list) or not plan.get("ops"):
        if plan.get("unsupported"):
            # همهٔ خواسته‌ها پشتیبانی‌نشده — صادقانه و بدون سند جعلی
            _, _a, _r, unsupported = _apply_plan(copy.deepcopy(base_doc), plan)
            return jsonify(ok=False, requirements=[str(x)[:120] for x in
                                                   (plan.get("requirements") or [])[:12]],
                           unsupported=unsupported, ops=[], issues=[], doc=None,
                           message="هیچ قابلیت قابل اجرایی از این درخواست استخراج نشد",
                           ai={"calls": calls,
                               "elapsed_ms": int((time.monotonic() - t0) * 1000)})
        return jsonify(error="طرح خروجی خالی بود؛ درخواست را مشخص‌تر بنویس"), 422

    candidate, applied, rejected, unsupported = _apply_plan(copy.deepcopy(base_doc), plan)
    rep = api_v2.azadi_validate(_catalog_engine(), candidate)
    issues = _issues_short(rep)

    fixed = False
    if not rep.get("ok") and calls < 3:
        # یک دور اصلاح محدود: خطاها به مدل داده می‌شود؛ دوباره قطعی اعمال/اعتبارسنجی
        fix_messages = messages + [
            {"role": "assistant",
             "content": json.dumps({"ops": plan.get("ops")}, ensure_ascii=False)[:6000]},
            {"role": "user", "content":
             "Engine validation rejected the plan with these issues:\n"
             + json.dumps(issues, ensure_ascii=False)[:2000]
             + "\nReply with the FULL corrected \"ops\" list (same JSON contract). "
               "Only JSON."}]
        try:
            raw2, _usage2 = _llm_json(fix_messages, AI_PLAN_TOKENS, model)
            calls += 1
        except Exception:                               # noqa: BLE001
            raw2 = None
        plan2 = _extract_json(raw2) if raw2 else None
        if plan2 and isinstance(plan2.get("ops"), list) and plan2.get("ops"):
            cand2, applied2, rejected2, unsupported2 = _apply_plan(
                copy.deepcopy(base_doc), plan2)
            rep2 = api_v2.azadi_validate(_catalog_engine(), cand2)
            issues2 = _issues_short(rep2)
            if rep2.get("ok") or len(issues2) < len(issues):
                candidate, applied, rejected = cand2, applied2, rejected2
                unsupported = (unsupported2 or unsupported)[:12]
                rep, issues = rep2, issues2
                fixed = True

    db.users.update_one({"_id": uid},
                        {"$set": {"ai_usage": {"day": day, "count": used + 1}}},
                        upsert=True)
    return jsonify(
        ok=True, mode=mode, fixed=fixed,
        requirements=[str(x)[:120] for x in (plan.get("requirements") or [])[:12]],
        capabilities=[str(x)[:60] for x in (plan.get("capabilities") or [])[:12]],
        unsupported=unsupported,
        data_model=[{"table": t.get("name"), "fields": [f.get("name") for f in t.get("fields", [])]}
                    for t in candidate.get("data", {}).get("tables", [])[:12]],
        ops={"applied": applied, "rejected": rejected},
        doc=candidate, issues=issues,
        ai={"calls": calls, "elapsed_ms": int((time.monotonic() - t0) * 1000),
            "daily_left": max(0, AI_PLAN_DAILY - used - 1)})


# ───────────────────────── اعمال تأییدشده + تست واقعی ─────────────────────────
@app.post("/api/v2/bots/<bot_id>/ai/apply")
@authed
def api_ai_apply(uid, bot_id):
    """اعمال سند تأییدشدهٔ کاربر از «همان مسیر ذخیرهٔ دستی» + تست واقعی موتور.

    سند نامعتبر هرگز اعمال نمی‌شود (جلوگیری از انتشار پروژهٔ ناقص)؛
    نسخهٔ قبلی به‌صورت خودکار آرشیو می‌شود (بازگشت از pdm/restore).
    """
    bot, err = _own_bot_or_404(uid, bot_id)
    if err:
        return err
    d = request.get_json(silent=True) or {}
    doc = d.get("doc")
    if not isinstance(doc, dict) or not isinstance(doc.get("workflows"), list):
        return jsonify(error="سند ارسالی معتبر نیست"), 400
    rep = api_v2.azadi_validate(_catalog_engine(), doc)
    if not rep.get("ok"):
        return jsonify(error="سند معتبر نیست؛ اعمال نشد. خطاها را در پیش‌نمایش اصلاح کن",
                       issues=_issues_short(rep)), 409
    out = _pdm_store(bot_id, bot, doc)
    if out.get("error"):
        return jsonify(error=out["error"]), out["code"]

    # تست واقعی روی همان موتور آزمایشی — همان مسیر شبیه‌ساز استودیو
    eng = test_engine(bot_id)
    sim = Simulator(eng, bot_id, chat="9101", uid=str(uid),
                    first_name="دستیار", username="ai_studio", chat_type="private")
    run_id = None
    try:
        with _rt(bot_id).lock:
            res = asyncio.run(sim.start(""))
        run_id = getattr(res, "run_id", None)
    except Exception:                                   # noqa: BLE001
        log.exception("ai apply smoke %s", bot_id)
    view = _masked_view(eng, run_id) if run_id else None
    sent = list(getattr(eng.transport, "sent", []))[-20:]
    return jsonify(ok=True, saved=True, loaded=out["loaded"], issues=out["issues"],
                   run={"id": run_id, "status": (view or {}).get("status"),
                        "steps": len(((view or {}).get("debug") or {}).get("steps") or [])},
                   messages=sent,
                   note="نسخهٔ قبلی آرشیو شد؛ با «بازگشت آخرین تغییر» می‌توانی واگرد کنی")
