# -*- coding: utf-8 -*-
"""qa/masking.py — ماسک‌کردن اطلاعات حساس (فاز ۶، بخش ۲)

هر خروجی دیباگر/گزارش از این ماسک عبور می‌کند:
  • مقادیر واقعی رازهای گاوصندوق (به‌جز fingerprint) هرگز دیده نمی‌شوند؛
  • کلیدهای حساس (token/secret/pass/authorization/…) مستقل از مقدار
    ماسک می‌شوند؛
  • ماسک بازگشتی است و ساختار داده را دست‌نخورده نگه می‌دارد.
"""
from __future__ import annotations

import re

SENSITIVE_KEY_RE = re.compile(
    r"(token|secret|pass|authorization|api_?key|credential|cookie)", re.I)
MASK = "••••••"


class Masker:
    """ماسک‌کننده حساس — مقادیر راز از گاوصندوقِ همان موتور خوانده می‌شود."""

    def __init__(self, engine):
        self.engine = engine

    # ── مقادیر راز (بدون ذخیره‌سازی) ────────────────────────
    def secret_values(self) -> list[str]:
        m5 = getattr(self.engine, "m5", None)
        if m5 is None or getattr(m5, "vault", None) is None:
            return []
        out: list[str] = []
        try:
            for meta in m5.vault.list():
                vid = meta.get("id") or meta.get("vault_id") or ""
                if not vid:
                    continue
                try:
                    fields = m5.vault.get(vid, touch=False) or {}
                except Exception:                          # noqa: BLE001
                    continue
                out.extend(str(v) for v in fields.values()
                           if isinstance(v, str) and len(v) >= 6)
        except Exception:                                  # noqa: BLE001
            return out
        return out

    # ── ماسک بازگشتی ────────────────────────────────────────
    def mask(self, obj):
        secrets = [s for s in self.secret_values() if s]
        return self._walk(obj, secrets)

    def _walk(self, obj, secrets):
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                if SENSITIVE_KEY_RE.search(str(k)) and v not in (None, ""):
                    out[str(k)] = MASK
                else:
                    out[str(k)] = self._walk(v, secrets)
            return out
        if isinstance(obj, (list, tuple)):
            return [self._walk(x, secrets) for x in obj]
        if isinstance(obj, str):
            s = obj
            for sec in secrets:
                if sec and sec in s:
                    s = s.replace(sec, MASK)
            return s
        return obj


def assert_no_secret(obj, secrets: list[str]) -> None:
    """ابزار تست: هیچ مقدار رازی نباید در خروجی دیده شود."""
    import json
    blob = json.dumps(obj, ensure_ascii=False, default=str) \
        if not isinstance(obj, str) else obj
    for sec in secrets:
        if sec and sec in blob:
            raise AssertionError(
                f"نشت اطلاعات حساس: مقدار راز در خروجی پیدا شد ({sec[:4]}…)")
