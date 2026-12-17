# -*- coding: utf-8 -*-
"""qa/projects/_base.py — سازنده‌های مشترک اسناد پذیرش فاز ۶"""
from __future__ import annotations


def node(nid, type_, *, title="", settings=None, on_entry=None,
         outputs=None, next=None, on_error=None) -> dict:
    return {"id": nid, "type": type_, "title": title or nid, "note": "",
            "frame": "", "on_entry": on_entry or [],
            "settings": settings or {}, "outputs": outputs or [],
            "next": next, "on_error": on_error or {}}


def auto(pid, when, goto) -> dict:
    return {"id": pid, "mode": "auto", "kind": "goto", "when": when,
            "goto": goto}


def user(pid, label, target, *, ops=None, pay=None) -> dict:
    p = {"id": pid, "mode": "user", "kind": "goto", "label": label,
         "target": target, "ops": ops or []}
    if pay:
        p["pay"] = pay
    return p


def implicit(pid, goto) -> dict:
    """پورت ضمنی (on_result/on_error/…) — mode=auto بدون شرط؛ مسیر را
    موتور رویداد تعیین می‌کند (NC-1 ۴.۴)."""
    return {"id": pid, "mode": "auto", "kind": "goto", "goto": goto}


def body_port(goto) -> dict:
    return {"id": "body", "mode": "auto", "kind": "body", "goto": goto}


def cond(var, op, value) -> dict:
    return {"var": var, "op": op, "value": value}


def doc(bot, owner, *, name, workflows, commands=None, start="n_start",
        vars_=None, tables=None, staff=None, events=None, payments=True,
        allowed=("message", "callback_query", "chat_join_request",
                 "chat_member")) -> dict:
    return {
        "pdm": 2, "id": bot, "owner": owner,
        "meta": {"name": name, "payments": payments, "source": "manual",
                 "created": 0, "updated": 0},
        "bot": {
            "runtime": {"start": start, "fallback": None,
                        "commands": commands or {},
                        "allowed_updates": list(allowed)},
            "publish": {"active": True, "username": bot + "_bot"},
        },
        "settings": {"desk": {"staff": staff or [], "closed": "",
                              "reply_btn": ""}},
        "events": events or [],
        "workflows": workflows,
        "data": {"vars": vars_ or {}, "globals": {}, "tables": tables or [],
                 "relations": []},
        "exec": {"error_policy": "stop", "cancel_command": "cancel"},
        "version": {"pdm": 2, "n": 1, "history": []},
    }
