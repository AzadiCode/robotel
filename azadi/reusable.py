# -*- coding: utf-8 -*-
"""azadi/reusable.py — ⑦ قابلیت استفاده مجدد (فاز ۵، بخش ۷)

کاربر می‌تواند جریان یا ماژول را ذخیره و دوباره استفاده کند:

  • نسخه‌بندی semver + انتخاب با شرط نسخه («*»، «1.x»، «≥1.1»)
  • ورودی و خروجی پارامتری (params → متغیرهای اعلان‌شده با پیش‌فرض)
  • وابستگی‌ها (شناسه ماژول‌های لازم — پیش از نصب بررسی می‌شود)
  • سازگاری نسخه‌ها (حداقل نسخه موتور)
  • اعتبارسنجی پیش از استفاده (خشک‌اندیشانه، بدون تغییر سند)

نصب بدون برخورد شناسه: شناسه جریان تازه در صورت تداخل پسوند می‌گیرد
(الگوی merge فاز ۱: بخش‌های قبلی دست‌نخورده می‌مانند).
"""
from __future__ import annotations

import copy
import json
import re
import time

from engine2.errors import EngineError, ErrCode
from engine2.lang import to_num

from .registry import ModuleDecl, semver_satisfies

__all__ = ["BlueprintStore", "save_blueprint", "BLUEPRINT_KIND"]


def _now() -> float:
    return time.time()


BLUEPRINT_KIND = "workflow"
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,30}$")


class BlueprintStore:
    """ذخیره‌گاه دارایی‌های قابل استفاده مجدد روی همان SQLite."""

    def __init__(self, store):
        from ._db import ensure_db
        ensure_db(store)
        self.store = store

    # ── ذخیره ──────────────────────────────────────────────
    def save(self, doc: dict, workflow_id: str, *, blueprint_id: str = "",
             name: str = "", version: str = "1.0.0", params: list | None = None,
             outputs: list | None = None, requires: list | None = None,
             commands: dict | None = None) -> dict:
        """جریان (و داده‌های وابسته‌اش) → دارایی نسخه‌دار.

        جدول‌ها/متغیرهایی که جریان به آن‌ها ارجاع می‌دهد به provides
        می‌روند و هنگام نصب به سند مقصد اضافه می‌شوند.
        """
        if not NAME_RE.match(str(blueprint_id or workflow_id or "")):
            raise EngineError(ErrCode.E_OP_VALIDATION,
                              "شناسه دارایی باید [a-z0-9_] باشد")
        wf = next((w for w in doc.get("workflows") or []
                   if w.get("id") == workflow_id), None)
        if wf is None:
            raise EngineError(ErrCode.E_NODE_NOT_FOUND,
                              f"جریان {workflow_id!r} در سند نیست")

        tables, vars_needed = _scan_dependencies(doc, wf)
        manifest = {
            "id": blueprint_id or workflow_id,
            "name": name or wf.get("title") or workflow_id,
            "kind": BLUEPRINT_KIND,
            "version": version,
            "params": params or [],
            "outputs": outputs or [],
            "requires": requires or [],
            "commands": commands or {},
            "compat": {"engine_min": "2.0.0"},
            "provides": {"tables": [t["name"] for t in tables],
                         "vars": sorted(vars_needed)},
            "workflows": [workflow_id],
            "created": _now(),
        }
        payload = {
            "workflows": [copy.deepcopy(wf)],
            "tables": copy.deepcopy(tables),
            "vars": {k: (doc.get("data") or {}).get("vars", {}).get(k)
                     for k in vars_needed},
            "globals": {},
            "relations": [r for r in (doc.get("data") or {}).get("relations")
                          or [] if isinstance(r, dict)
                          and str(r.get("from", "")).split(".")[0]
                          in {t["name"] for t in tables}],
        }
        self.store.conn.execute(
            "INSERT OR REPLACE INTO blueprints(id, version, kind, manifest,"
            " doc, created) VALUES(?,?,?,?,?,?)",
            (manifest["id"], version, manifest["kind"],
             json.dumps(manifest, ensure_ascii=False),
             json.dumps(payload, ensure_ascii=False), _now()))
        return manifest

    # ── خواندن ─────────────────────────────────────────────
    def get(self, blueprint_id: str, version: str = "*") -> dict:
        """ manifest + payload — نسخه منطبق با شرط؛ تازه‌ترین برنده."""
        rows = self.store.conn.execute(
            "SELECT version, manifest, doc FROM blueprints WHERE id=?"
            " ORDER BY created DESC", (blueprint_id,)).fetchall()
        if not rows:
            raise EngineError(ErrCode.E_NODE_NOT_FOUND,
                              f"دارایی {blueprint_id!r} ثبت نشده است")
        for r in rows:
            if semver_satisfies(r["version"], version):
                return {"manifest": json.loads(r["manifest"]),
                        "payload": json.loads(r["doc"])}
        raise EngineError(ErrCode.E_OP_VALIDATION,
                          f"هیچ نسخه‌ای از {blueprint_id!r} با شرط "
                          f"{version!r} سازگار نیست "
                          f"(نسخه‌ها: {[r['version'] for r in rows]})")

    def list(self) -> list[dict]:
        rows = self.store.conn.execute(
            "SELECT id, version, kind, manifest, created FROM blueprints"
            " ORDER BY id, created DESC").fetchall()
        out = {}
        for r in rows:
            m = json.loads(r["manifest"])
            out.setdefault(r["id"], {"id": r["id"], "versions": []})[
                "versions"].append({"version": r["version"],
                                    "name": m.get("name"),
                                    "requires": m.get("requires")})
        return list(out.values())

    def versions_of(self, blueprint_id: str) -> list[str]:
        rows = self.store.conn.execute(
            "SELECT version FROM blueprints WHERE id=?"
            " ORDER BY created DESC", (blueprint_id,)).fetchall()
        return [r["version"] for r in rows]

    # ── اعتبارسنجی پیش از استفاده (خشک) ────────────────────
    def validate_install(self, doc: dict, blueprint_id: str,
                         version: str = "*", args: dict | None = None,
                         engine_build: str = "2.0.0",
                         registry=None) -> dict:
        try:
            bp = self.get(blueprint_id, version)
        except EngineError as e:
            return {"ok": False, "errors": [e.msg], "warnings": []}
        return _check(doc, bp, args or {}, engine_build, registry=registry)

    # ── نصب ────────────────────────────────────────────────
    def install(self, doc: dict, blueprint_id: str, version: str = "*",
                args: dict | None = None, engine_build: str = "2.0.0",
                registry=None) -> dict:
        """نصب روی سند (کپی عمیق) → {ok, doc, report, warnings}."""
        args = args or {}
        bp = self.get(blueprint_id, version)
        chk = _check(doc, bp, args, engine_build, registry=registry)
        if not chk["ok"]:
            return {"ok": False, "doc": doc, "errors": chk["errors"],
                    "warnings": chk["warnings"], "report": None}
        new_doc, warnings = _merge(doc, bp, args)
        return {"ok": True, "doc": new_doc, "warnings": warnings,
                "errors": [], "report": None,
                "manifest": bp["manifest"]}

    # ── درون‌بری/برون‌بری (بدون هیچ راز) ─────────────────────
    def export(self, blueprint_id: str, version: str = "*") -> str:
        bp = self.get(blueprint_id, version)
        return json.dumps(bp, ensure_ascii=False, indent=1)

    def import_(self, blob: str, *, overwrite: bool = False) -> dict:
        try:
            bp = json.loads(blob)
            manifest, payload = bp["manifest"], bp["payload"]
        except (ValueError, KeyError) as e:
            raise EngineError(ErrCode.E_OP_VALIDATION,
                              f"بسته دارایی نامعتبر است: {e}") from None
        existing = self.versions_of(manifest["id"])
        if manifest["version"] in existing and not overwrite:
            raise EngineError(ErrCode.E_OP_VALIDATION,
                              f"نسخه {manifest['version']} از "
                              f"{manifest['id']} از قبل هست (overwrite=True)")
        self.store.conn.execute(
            "INSERT OR REPLACE INTO blueprints(id, version, kind, manifest,"
            " doc, created) VALUES(?,?,?,?,?,?)",
            (manifest["id"], manifest["version"], manifest.get("kind", "workflow"),
             json.dumps(manifest, ensure_ascii=False),
             json.dumps(payload, ensure_ascii=False), _now()))
        return manifest


# ═══════════════════════ کمکی‌ها ═══════════════════════
_VAR_RE = re.compile(r"\{([a-z][a-z0-9_]{0,19})\}")


def _scan_dependencies(doc: dict, wf: dict) -> tuple[list, set]:
    """جریان → جداول/متغیرهای ارجاع‌شده (برای provides و انتقال)."""
    body = json.dumps(wf, ensure_ascii=False)
    vars_used = set(_VAR_RE.findall(body))
    # متغیرهای نوشتنی هم جزو وابستگی‌اند (save/var) نه فقط جای‌نگاشت‌ها
    vars_used |= set(re.findall(
        r'"(?:save|var)"\s*:\s*"([a-z][a-z0-9_]{0,19})"', body))
    # ارجاع جدول: کلید table (عملیات‌های داده) یا save_table (فرم‌ساز)
    table_names = set(re.findall(
        r'"(?:table|save_table)"\s*:\s*"([a-z0-9_]+)"', body))
    data = doc.get("data") or {}
    tables = [t for t in data.get("tables") or []
              if t.get("name") in table_names]
    declared = {k for k in (data.get("vars") or {}) if k in vars_used}
    return tables, declared


def _check(doc: dict, bp: dict, args: dict, engine_build: str,
           registry=None) -> dict:
    manifest = bp["manifest"]
    errors, warnings = [], []
    # سازگاری موتور
    emin = (manifest.get("compat") or {}).get("engine_min", "2.0.0")
    if not semver_satisfies(engine_build, f">={emin}"):
        errors.append(f"موتور {engine_build} قدیمی‌تر از حد لازم دارایی "
                      f"است (≥{emin})")
    # وابستگی‌ها
    for dep in manifest.get("requires") or []:
        kind, _, did = str(dep).partition(":")
        if registry is not None:
            entry = registry.try_get(kind, did)
            if entry is None:
                errors.append(f"وابستگی {dep!r} در رجیستری نیست")
        else:
            warnings.append(f"وابستگی {dep!r} بدون رجیستری بررسی نشد")
    # پارامترها
    for p in manifest.get("params") or []:
        k = p.get("k")
        if p.get("req") and k not in args:
            if p.get("default") is None:
                errors.append(f"پارامتر {k} الزامی است")
        if k in args:
            t = p.get("type", "text")
            v = args[k]
            if t == "number" and to_num(v) is None:
                errors.append(f"پارامتر {k} باید عدد باشد")
            if t == "bool" and not isinstance(v, bool):
                errors.append(f"پارامتر {k} باید بولی باشد")
    # تداخل شناسه جریان — با پسوند حل می‌شود (هشدار، نه خطا)
    wf_ids = {w.get("id") for w in doc.get("workflows") or []}
    for wid in manifest.get("workflows") or []:
        if wid in wf_ids:
            warnings.append(f"جریان {wid} از قبل هست؛ نسخه نصب با پسوند "
                            f"جدا می‌شود")
    return {"ok": not errors, "errors": errors, "warnings": warnings}


def _merge(doc: dict, bp: dict, args: dict) -> tuple[dict, list]:
    manifest, payload = bp["manifest"], bp["payload"]
    new_doc = copy.deepcopy(doc)
    warnings = []
    data = new_doc.setdefault("data", {})
    # متغیرها: پارامترها → متغیر اعلان‌شده با مقدار آرگومان/پیش‌فرض
    for p in manifest.get("params") or []:
        k = p["k"]
        val = args.get(k, p.get("default", ""))
        data.setdefault("vars", {})[k] = val
    for k, v in (payload.get("vars") or {}).items():
        if k in (data.get("vars") or {}):
            warnings.append(f"متغیر {k} از قبل اعلان شده؛ مقدار قبلی ماند")
        else:
            data.setdefault("vars", {})[k] = v
    # جداول
    have = {t.get("name") for t in data.get("tables") or []}
    for t in payload.get("tables") or []:
        if t.get("name") in have:
            warnings.append(f"جدول {t['name']} از قبل هست؛ دست نخورد")
        else:
            data.setdefault("tables", []).append(copy.deepcopy(t))
    # روابط
    for rel in payload.get("relations") or []:
        data.setdefault("relations", []).append(copy.deepcopy(rel))
    # جریان‌ها — با پسوند بدون برخورد
    wf_ids = {w.get("id") for w in new_doc.get("workflows") or []}
    for wf in payload.get("workflows") or []:
        new_wf = copy.deepcopy(wf)
        if new_wf["id"] in wf_ids:
            n = 2
            while f"{new_wf['id']}{n}" in wf_ids:
                n += 1
            new_wf["id"] = f"{wf['id']}{n}"
            warnings.append(f"جریان با شناسه {new_wf['id']} نصب شد "
                            f"(برخورد با نسخه قبلی)")
        new_doc["workflows"].append(new_wf)
        wf_ids.add(new_wf["id"])
    # دستورات
    cmds = ((new_doc.get("bot") or {}).get("runtime") or {}) \
        .setdefault("commands", {})
    for cmd, node in (manifest.get("commands") or {}).items():
        if cmd in cmds:
            warnings.append(f"دستور /{cmd} از قبل ثبت است؛ دست نخورد")
        else:
            cmds[cmd] = node
    return new_doc, warnings


# ── ماژول رجیستری «استفاده مجدد» ────────────────────────────
def reusable_module() -> ModuleDecl:
    from .registry import FieldSchema
    return ModuleDecl(
        id="reusable.assets", name="استفاده مجدد", kind="module",
        category="utility", version="1.0.0",
        description="ذخیره جریان/ماژول به‌شکل دارایی نسخه‌دار با پارامتر، "
                    "وابستگی، سازگاری و اعتبارسنجی پیش از استفاده",
        input_schema=(
            FieldSchema("blueprint_id", "شناسه دارایی", "text", req=True),
            FieldSchema("version", "شرط نسخه", "text", default="*"),
            FieldSchema("args", "مقدار پارامترها", "text"),
        ),
        output_schema=(FieldSchema("workflows", "جریان‌های نصب‌شده"),),
        permissions=(), dependencies=(),
        compatibility="2.0.0",
        validator=lambda s: ([] if str(s.get("blueprint_id") or "").strip()
                             else ["شناسه دارایی الزامی است"]),
        executor=_reusable_marker,
        acceptance_tests=("accept:reusable.assets",),
        limits=("نصب بدون برخورد شناسه (پسوند خودکار)",
                "هیچ رازی داخل بسته دارایی نمی‌نشیند"),
        access={"role": "user", "bot_rights": "—"},
        engine_key="reusable.assets",
    )


async def _reusable_marker(run, a):
    run.log("op", "دارایی‌های قابل استفاده مجدد از مسیر استودیو/API "
                  "نصب می‌شوند (blueprints)")
