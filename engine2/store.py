# -*- coding: utf-8 -*-
"""engine2/store.py — ذخیره‌گاه ماندگار (SQLite / WAL)

سند Run (۵.۱۰): وضعیت کامل هر اجرا شامل نود، پورت انتظار، داده‌ها،
بودجه باقی‌مانده و رد گام — با نمایه (bot, status, wait_expire) برای
تیک انقضا و (bot, chat) برای قفل/جستجو. مجموعه‌های داده همان‌های
امروزند: uvars (کلید bot:uid)، cvars (bot:chat)، gvars، recs {bot,t,u,n,d,ct}.

TTL آرشیو هفت روز برای Runهای پایانی و ۳۰ روز برای انتظارهای طولانی
(پاک‌سازی دوره‌ای purge_expired).
"""
from __future__ import annotations

import json
import sqlite3
import time
from typing import Any, Optional

_SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(
  bot TEXT PRIMARY KEY, doc TEXT NOT NULL, version INTEGER DEFAULT 1,
  updated_at REAL);
CREATE TABLE IF NOT EXISTS runs(
  run_id TEXT PRIMARY KEY,
  bot TEXT NOT NULL, chat TEXT NOT NULL, uid TEXT NOT NULL,
  workflow TEXT, node TEXT,
  status TEXT NOT NULL DEFAULT 'pending',
  wait_kind TEXT, wait_expire REAL,
  seq INTEGER NOT NULL,
  trigger_type TEXT, trigger_event TEXT,
  state TEXT NOT NULL DEFAULT '{}',
  created_at REAL, updated_at REAL, started_at REAL, ended_at REAL);
CREATE INDEX IF NOT EXISTS ix_runs_chat ON runs(bot, chat, status, seq);
CREATE INDEX IF NOT EXISTS ix_runs_wait ON runs(status, wait_expire);
CREATE TABLE IF NOT EXISTS uvars(
  bot TEXT, uid TEXT, k TEXT, v TEXT, t REAL,
  PRIMARY KEY(bot, uid, k));
CREATE TABLE IF NOT EXISTS cvars(
  bot TEXT, chat TEXT, k TEXT, v TEXT, t REAL,
  PRIMARY KEY(bot, chat, k));
CREATE TABLE IF NOT EXISTS gvars(
  bot TEXT, k TEXT, v TEXT, t REAL,
  PRIMARY KEY(bot, k));
CREATE TABLE IF NOT EXISTS recs(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  bot TEXT, t TEXT, u TEXT, n INTEGER, d TEXT, ct REAL);
CREATE INDEX IF NOT EXISTS ix_recs ON recs(bot, t, u, n);
CREATE TABLE IF NOT EXISTS idem(
  key TEXT PRIMARY KEY, val TEXT, t REAL, expires REAL);
CREATE TABLE IF NOT EXISTS seen(
  bot TEXT, evt_key TEXT, t REAL,
  PRIMARY KEY(bot, evt_key));
CREATE TABLE IF NOT EXISTS timers(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  bot TEXT, kind TEXT, fire_at REAL, payload TEXT, done INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_timers ON timers(done, fire_at);
CREATE TABLE IF NOT EXISTS cooldowns(
  bot TEXT, binding TEXT, chat TEXT, t REAL,
  PRIMARY KEY(bot, binding, chat));
CREATE TABLE IF NOT EXISTS httpuse(
  bot TEXT, day TEXT, n INTEGER DEFAULT 0,
  PRIMARY KEY(bot, day));
"""


def _now() -> float:
    return time.time()


class Store:
    """ذخیره‌گاه SQLite — همه فراخوانی‌ها همگام و کوتاه‌اند (WAL)."""

    def __init__(self, path: str = ":memory:"):
        self.conn = sqlite3.connect(path, check_same_thread=False,
                                    isolation_level=None, timeout=15)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.executescript(_SCHEMA)

    def close(self) -> None:
        self.conn.close()

    # ═══════════════ پروژه‌ها ═══════════════
    def save_project(self, bot: str, doc: dict) -> int:
        row = self.conn.execute(
            "SELECT version FROM projects WHERE bot=?", (bot,)).fetchone()
        ver = (row["version"] + 1) if row else 1
        self.conn.execute(
            "INSERT INTO projects(bot, doc, version, updated_at) VALUES(?,?,?,?) "
            "ON CONFLICT(bot) DO UPDATE SET doc=excluded.doc, "
            "version=excluded.version, updated_at=excluded.updated_at",
            (bot, json.dumps(doc, ensure_ascii=False), ver, _now()))
        return ver

    def load_project(self, bot: str) -> Optional[dict]:
        row = self.conn.execute(
            "SELECT doc FROM projects WHERE bot=?", (bot,)).fetchone()
        return json.loads(row["doc"]) if row else None

    # ═══════════════ سند Run ═══════════════
    def next_seq(self, bot: str, chat: str) -> int:
        row = self.conn.execute(
            "SELECT COALESCE(MAX(seq), 0) + 1 AS n FROM runs WHERE bot=? AND chat=?",
            (bot, chat)).fetchone()
        return int(row["n"])

    def create_run(self, run_id, bot, chat, uid, workflow, node, status,
                   trigger_type, trigger_event, state: dict) -> None:
        t = _now()
        self.conn.execute(
            "INSERT INTO runs(run_id, bot, chat, uid, workflow, node, status, "
            "seq, trigger_type, trigger_event, state, created_at, updated_at, started_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, bot, chat, uid, workflow, node, status,
             self.next_seq(bot, chat), trigger_type,
             json.dumps(trigger_event, ensure_ascii=False),
             json.dumps(state, ensure_ascii=False), t, t,
             t if status == "running" else None))

    def get_run(self, run_id: str) -> Optional[dict]:
        row = self.conn.execute(
            "SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["state"] = json.loads(d["state"] or "{}")
        d["trigger_event"] = json.loads(d["trigger_event"] or "null")
        return d

    def update_run(self, run_id: str, **fields: Any) -> None:
        if not fields:
            return
        if "state" in fields and isinstance(fields["state"], dict):
            fields["state"] = json.dumps(fields["state"], ensure_ascii=False)
        if "trigger_event" in fields and isinstance(fields["trigger_event"], dict):
            fields["trigger_event"] = json.dumps(fields["trigger_event"],
                                                 ensure_ascii=False)
        fields["updated_at"] = _now()
        cols = ", ".join(f"{k}=?" for k in fields)
        self.conn.execute(f"UPDATE runs SET {cols} WHERE run_id=?",
                          (*fields.values(), run_id))

    def active_run(self, bot: str, chat: str) -> Optional[dict]:
        """حداکثر یک Run فعال (running|waiting) در هر چت (۵.۲)."""
        row = self.conn.execute(
            "SELECT run_id FROM runs WHERE bot=? AND chat=? "
            "AND status IN ('running','waiting') ORDER BY seq ASC LIMIT 1",
            (bot, chat)).fetchone()
        return self.get_run(row["run_id"]) if row else None

    def pending_runs(self, bot: str, chat: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT run_id FROM runs WHERE bot=? AND chat=? AND status='pending' "
            "ORDER BY seq ASC", (bot, chat)).fetchall()
        return [self.get_run(r["run_id"]) for r in rows]

    def waiting_event_runs(self, bot: str, chat: str, uid: str) -> list[dict]:
        """اجراهای waiting که پیام کاربر را می‌بلعند (قاعده ۴ توزیع ۶.۴):
        capture=all (فرم/پرسش) یا capture=pattern (انتظار الگویی)."""
        rows = self.conn.execute(
            "SELECT run_id FROM runs WHERE bot=? AND chat=? AND status='waiting' "
            "ORDER BY seq ASC", (bot, chat)).fetchall()
        out = []
        for r in rows:
            run = self.get_run(r["run_id"])
            wait = (run["state"] or {}).get("wait") or {}
            if wait.get("capture") in ("all", "pattern") and \
                    wait.get("uid") in (None, uid):
                out.append(run)
        return out

    def due_wait_runs(self, now: float) -> list[dict]:
        rows = self.conn.execute(
            "SELECT run_id FROM runs WHERE status='waiting' AND wait_expire "
            "IS NOT NULL AND wait_expire <= ?", (now,)).fetchall()
        return [self.get_run(r["run_id"]) for r in rows]

    def all_runs(self, bot: Optional[str] = None) -> list[dict]:
        if bot:
            rows = self.conn.execute(
                "SELECT run_id FROM runs WHERE bot=? ORDER BY created_at",
                (bot,)).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT run_id FROM runs ORDER BY created_at").fetchall()
        return [self.get_run(r["run_id"]) for r in rows]

    # ═══════════════ متغیرها ═══════════════
    def uget(self, bot, uid, k):
        r = self.conn.execute(
            "SELECT v FROM uvars WHERE bot=? AND uid=? AND k=?",
            (bot, uid, k)).fetchone()
        return r["v"] if r else None

    def uset(self, bot, uid, k, v):
        self.conn.execute(
            "INSERT INTO uvars(bot, uid, k, v, t) VALUES(?,?,?,?,?) "
            "ON CONFLICT(bot, uid, k) DO UPDATE SET v=excluded.v, t=excluded.t",
            (bot, uid, k, str(v)[:200], _now()))

    def udel(self, bot, uid, k):
        self.conn.execute("DELETE FROM uvars WHERE bot=? AND uid=? AND k=?",
                          (bot, uid, k))

    def uall(self, bot, uid) -> dict:
        rows = self.conn.execute(
            "SELECT k, v FROM uvars WHERE bot=? AND uid=?", (bot, uid)).fetchall()
        return {r["k"]: r["v"] for r in rows}

    def cget(self, bot, chat, k):
        r = self.conn.execute(
            "SELECT v FROM cvars WHERE bot=? AND chat=? AND k=?",
            (bot, chat, k)).fetchone()
        return r["v"] if r else None

    def cset(self, bot, chat, k, v):
        self.conn.execute(
            "INSERT INTO cvars(bot, chat, k, v, t) VALUES(?,?,?,?,?) "
            "ON CONFLICT(bot, chat, k) DO UPDATE SET v=excluded.v, t=excluded.t",
            (bot, chat, k, str(v)[:200], _now()))

    def cdel(self, bot, chat, k):
        self.conn.execute("DELETE FROM cvars WHERE bot=? AND chat=? AND k=?",
                          (bot, chat, k))

    def call_(self, bot, chat) -> dict:
        rows = self.conn.execute(
            "SELECT k, v FROM cvars WHERE bot=? AND chat=?",
            (bot, chat)).fetchall()
        return {r["k"]: r["v"] for r in rows}

    def gget(self, bot, k):
        r = self.conn.execute(
            "SELECT v FROM gvars WHERE bot=? AND k=?", (bot, k)).fetchone()
        return r["v"] if r else None

    def gset(self, bot, k, v):
        self.conn.execute(
            "INSERT INTO gvars(bot, k, v, t) VALUES(?,?,?,?) "
            "ON CONFLICT(bot, k) DO UPDATE SET v=excluded.v, t=excluded.t",
            (bot, k, str(v)[:200], _now()))

    # ── افزایش اتمیک سمت سرور (کلاس atomic — جدول ۸؛ با upsert) ──
    def _atomic_upsert_add(self, table: str, cols: tuple, conflict: str,
                           params: tuple) -> None:
        """درج با مقدار delta و در تداخل، افزایش اتمیک — یک عبارت، بی‌رقابت."""
        qs = ",".join(["?"] * (len(cols) + 2))     # کلیدها + v + t
        self.conn.execute(
            f"INSERT INTO {table}({','.join(cols)}, v, t) VALUES({qs}) "
            f"ON CONFLICT({conflict}) DO UPDATE SET "
            f"v = CAST(CAST(v AS REAL) + excluded.v AS TEXT), t = excluded.t",
            params)

    def uadd(self, bot, uid, k, delta) -> None:
        self._atomic_upsert_add("uvars", ("bot", "uid", "k"),
                                "bot, uid, k",
                                (bot, uid, k, str(delta), _now()))

    def cadd(self, bot, chat, k, delta) -> None:
        self._atomic_upsert_add("cvars", ("bot", "chat", "k"),
                                "bot, chat, k",
                                (bot, chat, k, str(delta), _now()))

    def gadd(self, bot, k, delta) -> None:
        self._atomic_upsert_add("gvars", ("bot", "k"), "bot, k",
                                (bot, k, str(delta), _now()))

    # ═══════════════ رکوردهای جداول سفارشی ═══════════════
    def rec_count(self, bot, table, uid=None) -> int:
        if uid is None:
            r = self.conn.execute(
                "SELECT COUNT(*) AS n FROM recs WHERE bot=? AND t=?",
                (bot, table)).fetchone()
        else:
            r = self.conn.execute(
                "SELECT COUNT(*) AS n FROM recs WHERE bot=? AND t=? AND u=?",
                (bot, table, uid)).fetchone()
        return int(r["n"])

    def rec_insert(self, bot, table, uid, data: dict) -> int:
        """درج با شماره اتمیک n — شماره‌گذاری مثل v1: بیشینه n در دامنه +۱."""
        row = self.conn.execute(
            "SELECT COALESCE(MAX(n), 0) AS m FROM recs WHERE bot=? AND t=? AND u=?",
            (bot, table, uid)).fetchone()
        n = int(row["m"]) + 1
        self.conn.execute(
            "INSERT INTO recs(bot, t, u, n, d, ct) VALUES(?,?,?,?,?,?)",
            (bot, table, uid, n, json.dumps(data, ensure_ascii=False), _now()))
        return n

    def rec_rows(self, bot, table, uid=None, order_desc=True) -> list[dict]:
        """ردیف‌ها به‌ترتیب شماره؛ d تجزیه می‌شود."""
        q = "SELECT id, u, n, d, ct FROM recs WHERE bot=? AND t=?"
        args: list = [bot, table]
        if uid is not None:
            q += " AND u=?"
            args.append(uid)
        q += " ORDER BY n %s" % ("DESC" if order_desc else "ASC")
        out = []
        for r in self.conn.execute(q, args):
            d = dict(r)
            d["d"] = json.loads(d["d"] or "{}")
            out.append(d)
        return out

    def rec_update(self, row_id: int, data: dict) -> None:
        self.conn.execute(
            "UPDATE recs SET d=?, ct=? WHERE id=?",
            (json.dumps(data, ensure_ascii=False), _now(), row_id))

    def rec_delete(self, row_ids: list[int]) -> None:
        self.conn.executemany("DELETE FROM recs WHERE id=?",
                              [(i,) for i in row_ids])

    # ═══════════════ حذف تکراری رویداد ═══════════════
    def claim_event(self, bot: str, evt_key: str) -> bool:
        """True = نخستین بار (پردازش کن)؛ False = تکراری (رد بی‌صدا).
        هر update_id در پنجره ۴۸ ساعته فقط یک‌بار پردازش می‌شود (۵.۸)."""
        try:
            self.conn.execute(
                "INSERT INTO seen(bot, evt_key, t) VALUES(?,?,?)",
                (bot, evt_key, _now()))
            return True
        except sqlite3.IntegrityError:
            return False

    # ═══════════════ یکتایی عملیات حساس (keyed) ═══════════════
    def idem_once(self, key: str, val: str = "1", ttl: float = 86400 * 7) -> bool:
        """اجرای فقط‌یک‌بار عملیات keyed: نخستین فراخوانی True."""
        try:
            self.conn.execute(
                "INSERT INTO idem(key, val, t, expires) VALUES(?,?,?,?)",
                (key, val, _now(), _now() + ttl))
            return True
        except sqlite3.IntegrityError:
            return False

    def idem_get(self, key: str) -> Optional[str]:
        r = self.conn.execute(
            "SELECT val FROM idem WHERE key=? AND expires > ?",
            (key, _now())).fetchone()
        return r["val"] if r else None

    # ═══════════════ زمان‌بند (یادآورها) ═══════════════
    def add_timer(self, bot, kind, fire_at, payload: dict, key=None) -> bool:
        """ثبت تایمر؛ با key یکتا، ثبت تکراری بی‌اثر است (keyed)."""
        if key and not self.idem_once(f"timer:{key}", "1", 86400 * 30):
            return False
        self.conn.execute(
            "INSERT INTO timers(bot, kind, fire_at, payload) VALUES(?,?,?,?)",
            (bot, kind, fire_at, json.dumps(payload, ensure_ascii=False)))
        return True

    def due_timers(self, now: float) -> list[dict]:
        rows = self.conn.execute(
            "SELECT id, bot, kind, payload FROM timers WHERE done=0 AND fire_at<=?",
            (now,)).fetchall()
        out = []
        for r in rows:
            self.conn.execute("UPDATE timers SET done=1 WHERE id=?", (r["id"],))
            out.append({"bot": r["bot"], "kind": r["kind"],
                        "payload": json.loads(r["payload"])})
        return out

    # ═══════════════ کول‌داون Binding ═══════════════
    def cooldown_passes(self, bot, binding, chat, cooldown_s) -> bool:
        if not cooldown_s or cooldown_s <= 0:
            return True
        r = self.conn.execute(
            "SELECT t FROM cooldowns WHERE bot=? AND binding=? AND chat=?",
            (bot, binding, chat)).fetchone()
        if r and _now() - r["t"] < cooldown_s:
            return False
        self.conn.execute(
            "INSERT INTO cooldowns(bot, binding, chat, t) VALUES(?,?,?,?) "
            "ON CONFLICT(bot, binding, chat) DO UPDATE SET t=excluded.t",
            (bot, binding, chat, _now()))
        return True

    # ═══════════════ سهمیه روزانه HTTP ═══════════════
    def http_use(self, bot: str, day: str, cap: int) -> tuple[bool, int]:
        """یک واحد مصرف؛ (مجاز؟، مصرف‌شده). سقف ۲۰۰ در روز/بات (IC-1)."""
        self.conn.execute(
            "INSERT INTO httpuse(bot, day, n) VALUES(?,?,1) "
            "ON CONFLICT(bot, day) DO UPDATE SET n = n + 1", (bot, day))
        r = self.conn.execute(
            "SELECT n FROM httpuse WHERE bot=? AND day=?", (bot, day)).fetchone()
        n = int(r["n"])
        return (n <= cap, n)

    # ═══════════════ اشتراک‌ها (شرط sub) ═══════════════
    def sub_set(self, bot, uid, plan, days):
        self.conn.execute(
            "INSERT INTO idem(key, val, t, expires) VALUES(?,?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET val=excluded.val, "
            "expires=excluded.expires",
            (f"sub:{bot}:{uid}:{plan}",
             json.dumps({"plan": plan, "until": _now() + days * 86400}),
             _now(), _now() + days * 86400))

    def sub_active(self, bot, uid, plan) -> bool:
        v = self.idem_get(f"sub:{bot}:{uid}:{plan}")
        if not v:
            return False
        try:
            return json.loads(v)["until"] > _now()
        except (ValueError, KeyError, TypeError):
            return False

    # ═══════════════ پاک‌سازی دوره‌ای (TTL) ═══════════════
    def purge_expired(self) -> dict:
        t = _now()
        cur1 = self.conn.execute(
            "DELETE FROM runs WHERE status IN ('completed','failed','cancelled') "
            "AND ended_at IS NOT NULL AND ended_at < ?", (t - 7 * 86400,))
        cur2 = self.conn.execute(
            "DELETE FROM runs WHERE status='waiting' AND wait_expire IS NOT NULL "
            "AND wait_expire < ?", (t - 30 * 86400,))
        self.conn.execute("DELETE FROM seen WHERE t < ?", (t - 48 * 3600,))
        self.conn.execute("DELETE FROM idem WHERE expires < ?", (t,))
        self.conn.execute("DELETE FROM timers WHERE done=1 AND fire_at < ?",
                          (t - 7 * 86400,))
        return {"runs_archived_purged": cur1.rowcount + cur2.rowcount}
