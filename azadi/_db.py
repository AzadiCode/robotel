# -*- coding: utf-8 -*-
"""azadi/_db.py — جداول فاز ۵ روی همان ذخیره‌گاه engine2

همه جداول «افزودنی»اند (CREATE TABLE IF NOT EXISTS)؛ طرح موجود Store
دست نمی‌خورد. مالکیت طرح این جداول با بسته azadi است:

  vault          — گاوصندوق اعتبارنامه (بخش ۵ دستور فاز ۵ / §۸.۳ فاز ۲)
  pay_orders     — سفارش‌های پرداخت (§۶)
  pay_payments   — پرداخت‌ها با یکتایی (gateway, gateway_ref)
  pay_txns       — دفتر تراکنش فقط‌الحاقی با یکتایی (bot, kind, ref)
  blueprints     — دارایی‌های قابل استفاده مجدد (§۷)
  recs_archive   — بایگانی مهاجرت داده (§۷.۵ فاز ۲ — هیچ داده‌ای بدون رد بایگانی حذف نمی‌شود)
"""
from __future__ import annotations

_SCHEMA = """
CREATE TABLE IF NOT EXISTS vault(
  id TEXT PRIMARY KEY,
  owner TEXT, bots TEXT, connector TEXT, label TEXT,
  fields_enc TEXT NOT NULL,
  fingerprint TEXT,
  created REAL, rotated REAL, last_used REAL);

CREATE TABLE IF NOT EXISTS pay_orders(
  order_id TEXT PRIMARY KEY,
  bot TEXT NOT NULL, uid TEXT, chat TEXT,
  title TEXT, amount INTEGER, currency TEXT DEFAULT 'XTR',
  payload TEXT, status TEXT NOT NULL DEFAULT 'draft',
  meta TEXT, created REAL, updated REAL);
CREATE INDEX IF NOT EXISTS ix_pay_orders ON pay_orders(bot, uid, status);

CREATE TABLE IF NOT EXISTS pay_payments(
  pay_id TEXT PRIMARY KEY,
  order_id TEXT NOT NULL, bot TEXT NOT NULL,
  gateway TEXT NOT NULL,
  gateway_ref TEXT,
  status TEXT NOT NULL DEFAULT 'created',
  amount INTEGER, currency TEXT,
  created REAL, verified_at REAL, captured_at REAL, meta TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS ux_pay_ref
  ON pay_payments(gateway, gateway_ref) WHERE gateway_ref IS NOT NULL;

CREATE TABLE IF NOT EXISTS pay_txns(
  txn_id INTEGER PRIMARY KEY AUTOINCREMENT,
  bot TEXT NOT NULL, order_id TEXT, pay_id TEXT,
  kind TEXT NOT NULL,               -- capture | refund | cancel
  amount INTEGER, currency TEXT, ref TEXT, note TEXT, ts REAL);
CREATE UNIQUE INDEX IF NOT EXISTS ux_pay_txn
  ON pay_txns(bot, kind, ref) WHERE ref IS NOT NULL;

CREATE TABLE IF NOT EXISTS blueprints(
  id TEXT NOT NULL, version TEXT NOT NULL,
  kind TEXT, manifest TEXT NOT NULL, doc TEXT NOT NULL,
  created REAL,
  PRIMARY KEY(id, version));

CREATE TABLE IF NOT EXISTS recs_archive(
  aid INTEGER PRIMARY KEY AUTOINCREMENT,
  bot TEXT, t TEXT, u TEXT, n INTEGER, d TEXT, ct REAL,
  archived_at REAL, reason TEXT);
CREATE INDEX IF NOT EXISTS ix_recs_arch ON recs_archive(bot, t, n);
"""


def ensure_db(store) -> None:
    """ایجاد جداول فاز ۵ روی اتصال موجود Store (یدک‌شونده و بی‌خطر)."""
    store.conn.executescript(_SCHEMA)
