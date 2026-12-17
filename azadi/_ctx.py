# -*- coding: utf-8 -*-
"""azadi/_ctx.py — ساخت زمینه فراخوان (ctx) از یک Run موتور

کنترل دسترسی سه‌لایه Data Engine به نقش فراخوان نیاز دارد؛ نقش از
توکارهای موتور (is_owner/is_admin) خوانده می‌شود — همان منبع واحد
حقیقت، بدون منطق موازی.
"""
from __future__ import annotations


def run_ctx(run):
    """Run → _Ctx برای فراخوانی DataEngine/PaymentEngine."""
    from .data_engine import _Ctx
    g = run.vars.getter()
    if g("is_owner"):
        role = "owner"
    elif g("is_admin"):
        role = "staff"
    else:
        role = "user"
    return _Ctx(bot=run.bot, uid=run.uid, role=role, sandbox=run.sandbox)
