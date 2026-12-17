# -*- coding: utf-8 -*-
"""azadi/vault.py — ⑤/§۸.۳ گاوصندوق اعتبارنامه

اعتبارنامه‌ها (توکن API، رمز درگاه، کلید امضا) هرگز داخل سند جریان
ذخیره نمی‌شوند؛ جریان فقط ارجاع «vault:شناسه» می‌دهد و مقدار در
لحظه فراخوانی حل می‌شود. سه پیامد امنیتی مستقیم (سند فاز ۲ §۸.۳):

  • خروجی‌گیری/اشتراک‌گذاری پروژه هرگز راز ندارد؛
  • چرخش کلید بدون دست‌زدن به جریان انجام می‌شود؛
  • لاگ‌ها فقط اثر انگشت (fingerprint) را می‌بینند — نه خود راز.

رمزنگاری: در محیط تولید Fernet (کلید مشتق از AZADI_SECRET_KEY با
PBKDF2)؛ در نبود کتابخانه cryptography، ساخت استاندارد جایگزین
HMAC-SHA256-CTR + Encrypt-then-MAC از همان stdlib.

فرمت توکن: AZD1 ‖ salt(16) ‖ nonce(16) ‖ ciphertext ‖ tag(32) — base64.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time

from ._db import ensure_db

__all__ = ["Vault", "VaultError", "vault_ref"]

_PBKDF2_ITERS = 120_000
_PREFIX = b"AZD1"


class VaultError(Exception):
    """خطای گاوصندوق: شناسه ناموجود، توکن خراب یا کلید نادرست."""


def vault_ref(vault_id: str, fieldname: str) -> dict:
    """ارجاع استاندارد به راز — تنها شکل مجاز اشاره در جریان."""
    return {"vault": str(vault_id), "field": str(fieldname)}


# ═══════════════════ رمزنگاری (Fernet یا جایگزین stdlib) ═══════════════════
def _derive_keys(secret: str, salt: bytes) -> tuple[bytes, bytes]:
    """PBKDF2 → (کلید رمز، کلید MAC) — دو مشتق مستقل."""
    base = hashlib.pbkdf2_hmac("sha256", secret.encode("utf-8"), salt,
                               _PBKDF2_ITERS, dklen=64)
    return base[:32], base[32:]


def _hmac_ctr(key: bytes, nonce: bytes, n: int) -> bytes:
    """جریان کلید PRF حالت شمارنده — خروجی قطعی و امن مثل HMAC."""
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out += hmac.new(key, nonce + ctr.to_bytes(8, "big"),
                        hashlib.sha256).digest()
        ctr += 1
    return bytes(out[:n])


class _Cipher:
    """LWW: اگر cryptography موجود بود Fernet؛ وگرنه HMAC-CTR + EtM."""

    def __init__(self, key32: bytes):
        try:
            from cryptography.fernet import Fernet
            self._f = Fernet(base64.urlsafe_b64encode(key32))
        except Exception:                                  # noqa: BLE001
            self._f = None
            self._k = key32

    def seal(self, plaintext: bytes, nonce: bytes) -> bytes:
        if self._f is not None:
            return base64.urlsafe_b64decode(self._f.encrypt(plaintext))
        ct = bytes(a ^ b for a, b in zip(
            plaintext, _hmac_ctr(self._k, nonce, len(plaintext))))
        return ct

    def open(self, blob: bytes, nonce: bytes) -> bytes:
        if self._f is not None:
            try:
                return self._f.decrypt(base64.urlsafe_b64encode(blob))
            except Exception:                          # noqa: BLE001
                raise VaultError(
                    "رمزگشایی ناموفق — کلید گاوصندوق نادرست یا توکن خراب است")
        return bytes(a ^ b for a, b in zip(
            blob, _hmac_ctr(self._k, nonce, len(blob))))


def _seal_etm(enc_key: bytes, mac_key: bytes, plaintext: bytes) -> bytes:
    nonce = secrets.token_bytes(16)
    ctr = _hmac_ctr(enc_key, nonce, len(plaintext))
    ct = bytes(a ^ b for a, b in zip(plaintext, ctr))
    tag = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()[:32]
    return _PREFIX + nonce + ct + tag


def _open_etm(enc_key: bytes, mac_key: bytes, blob: bytes) -> bytes:
    if blob[:4] != _PREFIX or len(blob) < 4 + 16 + 32:
        raise VaultError("توکن گاوصندوق خراب است")
    nonce, ct, tag = blob[4:20], blob[20:-32], blob[-32:]
    if not hmac.compare_digest(
            tag, hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()[:32]):
        raise VaultError("برچسب یکپارچگی گاوصندوق نادرست است (کلید عوض شده؟)")
    ctr = _hmac_ctr(enc_key, nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ctr))


# ═══════════════════════ گاوصندوق ═══════════════════════
class Vault:
    """ذخیره‌گاه رمزنگاری‌شده اعتبارنامه روی همان SQLite موتور."""

    def __init__(self, store, secret: str | None = None):
        ensure_db(store)
        self.store = store
        secret = secret or os.environ.get("AZADI_SECRET_KEY") or ""
        if not secret:
            # محیط تست/توسعه: کلید مشتق ثابت + هشدار یک‌باره در گزارش
            secret = "azadi-dev-insecure-key"
            self.insecure_key = True
        else:
            self.insecure_key = False
        self._secret = secret
        self._fp_key = hmac.new(secret.encode(), b"fingerprint",
                                hashlib.sha256).digest()

    # ── رمزنگاری ──────────────────────────────────────────
    def _enc(self, fields: dict, salt: bytes) -> bytes:
        ek, mk = _derive_keys(self._secret, salt)
        pt = json.dumps(fields, ensure_ascii=False,
                        sort_keys=True).encode("utf-8")
        nonce = secrets.token_bytes(16)
        try:
            from cryptography.fernet import Fernet            # noqa: F401
            # Fernet کلید خودش را از key32 می‌سازد؛ salt صرفاً برای یکتایی
            c = _Cipher(ek)
            return b"FRN1" + salt + c.seal(pt, nonce)
        except Exception:                                      # noqa: BLE001
            ek2, mk2 = ek, mk
            return _seal_etm(ek2, mk2, pt)

    def _dec(self, blob: bytes, salt: bytes) -> dict:
        if blob[:4] == b"FRN1":
            ek, _mk = _derive_keys(self._secret, salt)
            pt = _Cipher(ek).open(blob[20:], b"")
        else:
            ek, mk = _derive_keys(self._secret, salt)
            pt = _open_etm(ek, mk, blob)
        return json.loads(pt.decode("utf-8"))

    @staticmethod
    def _salt_of(blob: bytes) -> bytes:
        return blob[4:20] if blob[:4] in (b"FRN1",) else b""

    # ── API عمومی ─────────────────────────────────────────
    def put(self, fields: dict, *, label: str = "", connector: str = "",
            owner: str = "", bots: list | None = None,
            entry_id: str | None = None) -> str:
        """ثبت/به‌روزرسانی راز → شناسه. راز هرگز در سند پروژه نمی‌نشیند."""
        vid = entry_id or ("v_" + secrets.token_hex(8))
        salt = secrets.token_bytes(16)
        enc = b"AZS1" + salt + self._enc(fields, salt)
        fp = self.fingerprint_of(fields)
        t = time.time()
        self.store.conn.execute(
            "INSERT INTO vault(id, owner, bots, connector, label, fields_enc,"
            " fingerprint, created, rotated, last_used) VALUES(?,?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(id) DO UPDATE SET fields_enc=excluded.fields_enc,"
            " fingerprint=excluded.fingerprint, label=excluded.label,"
            " connector=excluded.connector, bots=excluded.bots,"
            " rotated=excluded.rotated",
            (vid, owner, json.dumps(bots or []), connector, label,
             base64.urlsafe_b64encode(enc).decode(), fp, t, t, None))
        return vid

    def rotate(self, vid: str, fields: dict) -> None:
        """چرخش: فقط fields_enc و fingerprint عوض می‌شوند؛ ارجاع‌های جریان زنده‌اند."""
        self.put(fields, entry_id=vid)

    def get(self, vid: str, *, touch: bool = True) -> dict:
        row = self.store.conn.execute(
            "SELECT fields_enc FROM vault WHERE id=?", (vid,)).fetchone()
        if not row:
            raise VaultError(f"اعتبارنامه {vid!r} در گاوصندوق نیست")
        blob = base64.urlsafe_b64decode(row["fields_enc"])
        if blob[:4] != b"AZS1":
            raise VaultError("قالب گاوصندوق ناشناخته است")
        salt = blob[4:20]
        fields = self._dec(blob[20:], salt)
        if touch:
            self.store.conn.execute(
                "UPDATE vault SET last_used=? WHERE id=?", (time.time(), vid))
        return fields

    def resolve(self, ref: dict | str) -> str:
        """حل ارجاع {vault, field} → مقدار راز — تنها مسیر خواندن راز."""
        if isinstance(ref, str):
            ref = json.loads(ref) if ref.startswith("{") else {"vault": ref,
                                                               "field": "token"}
        vid = str((ref or {}).get("vault") or "")
        fld = str((ref or {}).get("field") or "token")
        if not vid:
            raise VaultError("ارجاع گاوصندوق بدون شناسه است")
        fields = self.get(vid)
        if fld not in fields:
            raise VaultError(f"فیلد {fld!r} در اعتبارنامه {vid!r} نیست")
        return str(fields[fld])

    def delete(self, vid: str) -> bool:
        cur = self.store.conn.execute("DELETE FROM vault WHERE id=?", (vid,))
        return cur.rowcount > 0

    def fingerprint(self, vid: str) -> str:
        row = self.store.conn.execute(
            "SELECT fingerprint FROM vault WHERE id=?", (vid,)).fetchone()
        if not row:
            raise VaultError(f"اعتبارنامه {vid!r} در گاوصندوق نیست")
        return row["fingerprint"]

    def fingerprint_of(self, fields: dict) -> str:
        """تشخیص تغییر بدون رمزگشایی — HMAC روی شکل استاندارد فیلدها."""
        canon = json.dumps(fields, ensure_ascii=False, sort_keys=True)
        return hmac.new(self._fp_key, canon.encode(), hashlib.sha256)\
            .hexdigest()[:16]

    def list(self, connector: str | None = None) -> list[dict]:
        """فهرست فراداده — هیچ‌گاه خود رازها برگردانده نمی‌شوند."""
        rows = self.store.conn.execute(
            "SELECT id, owner, bots, connector, label, fingerprint,"
            " created, rotated, last_used FROM vault"
            + (" WHERE connector=?" if connector else ""),
            ((connector,) if connector else ())).fetchall()
        return [dict(r) for r in rows]
