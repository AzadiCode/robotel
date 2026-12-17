# -*- coding: utf-8 -*-
"""qa/stability.py — ابزارهای تست پایداری (فاز ۶، بخش ۵)

چند کاربر هم‌زمان · قطع/وصل سرویس (ری‌استارت موتور روی همان DB) ·
خطای دیتابیس (تزریق عیب) · بار زیاد — همه روی موتور واقعی.
"""
from __future__ import annotations

import asyncio
import sqlite3

import azadi
from engine2 import SafeHttpClient, UniversalEngine
from azadi.telegram import FakeTelegramTransport

from .simulator import Simulator

__all__ = ["make_engine", "restart_engine", "db_fault", "flood"]


def make_engine(db=":memory:") -> UniversalEngine:
    eng = UniversalEngine(
        db=db, transport=FakeTelegramTransport(),
        http=SafeHttpClient(allow_private_hosts=True, timeout_s=3))
    azadi.install(eng, secret="qa-stability-secret")
    return eng


def restart_engine(old: UniversalEngine, db_path: str) -> UniversalEngine:
    """قطع و وصل سرویس: موتور قبلی بسته می‌شود؛ موتور تازه همان DB را
    باز می‌کند و recover() اجراهای متروکه/درصف را ادامه می‌دهد."""
    old.store.close()
    eng = UniversalEngine(
        db=db_path, transport=old.transport,
        http=old.http)
    azadi.install(eng, secret="qa-stability-secret")
    return eng


class db_fault:
    """تزریق عیب دیتابیس — rec_insert خطای sqlite می‌دهد (مثل قطع DB)."""

    def __init__(self, engine, times: int = 1):
        self.engine = engine
        self.times = times
        self._orig = engine.store.rec_insert

    def _broken(self, *a, **kw):
        if self.times > 0:
            self.times -= 1
            raise sqlite3.OperationalError("شبیه‌سازی قطع دیتابیس")
        return self._orig(*a, **kw)

    def __enter__(self):
        self.engine.store.rec_insert = self._broken
        return self

    def __exit__(self, *exc):
        self.engine.store.rec_insert = self._orig
        return False


async def flood(module, n_users: int, *, commands=("register",),
                per_user: int = 1, answers=None, base_url: str = "") -> dict:
    """بار هم‌زمان: n_users کاربر مستقل؛ answers(uid) → پیام‌های بعدی."""
    engine = make_engine()
    doc = module.build(base_url=base_url)
    azadi.load_project(engine, doc)

    async def one(uid: int):
        sim = Simulator(engine, doc["id"], chat=1000 + uid, uid=uid,
                        first_name=f"کاربر{uid}")
        out = []
        for i in range(per_user):
            cmd = commands[i % len(commands)]
            if cmd == "start":
                out.append(await sim.start())
            else:
                out.append(await sim.command(cmd))
        if answers is not None:
            for text in answers(uid):
                out.append(await sim.message(text))
        return sim, out

    sims = await asyncio.gather(*(one(u) for u in range(1, n_users + 1)))
    runs = engine.runs_of(doc["id"])
    stats = {
        "users": n_users,
        "events": n_users * per_user,
        "runs": len(runs),
        "completed": sum(1 for r in runs if r["status"] == "completed"),
        "waiting": sum(1 for r in runs if r["status"] == "waiting"),
        "failed": sum(1 for r in runs if r["status"] == "failed"),
        "sims": sims,
        "engine": engine,
        "doc": doc,
    }
    return stats
