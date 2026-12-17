# -*- coding: utf-8 -*-
"""azadi/registry.py — ① رجیستری مرکزی قابلیت‌ها (فاز ۵، بخش ۱)

منبع یگانه قابلیت‌ها (بخش ۹ سند فاز ۲): هر آنچه موتور می‌شناسد —
ماژول، نوع نود، عملیات، کانکتور، درگاه پرداخت، نوع فیلد فرم و
دارایی قابل استفاده مجدد — اینجا ثبت شده وگرنه وجود ندارد.

قرارداد MC-1 (دستور فاز ۵): هر ماژول باید هر ۱۴ عنصر اظهارنامه را
بدهد و ثبتِ ناقص رد می‌شود:

    id, name, category, version, description,
    input_schema, output_schema, permissions, dependencies,
    compatibility, validator, executor, acceptance_tests
    (+ kind که نوع ثبت را تعیین می‌کند)

قاعده کلیدی «افزودن بدون دست‌زدن به هسته»: هسته engine2 فقط سه نقطه
گسترش ثابت دارد (MODULE_BEHAVIORS / MODULE_OPS / MODULE_WAITS) که
پر کردنشان فقط از همین‌جا انجام می‌شود؛ بنابراین افزودن ماژول جدید
یک فایل اظهارنامه + یک ثبت است — بدون تغییر پراکنده در موتور.

بوت بدون پذیرش سبز کامل نمی‌شود: هر ورودی باید شناسه سناریوی پذیرش
داشته باشد و SCENARIOS باید آن را بشناسد (§۹.۱ فاز ۲).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

__all__ = ["ModuleDecl", "FieldSchema", "Registry", "REGISTRY",
           "RegistrationError", "UnknownEntryError", "SCENARIOS",
           "register_scenario", "semver_parse", "semver_cmp",
           "semver_satisfies"]

# ═══════════════════════ طرح اظهارنامه ═══════════════════════
# ۱۴ عنصر الزامی دستور فاز ۵ (kind پانزدهم و تشخیصی است)
REQUIRED_DECL = (
    "id", "name", "category", "version", "description",
    "input_schema", "output_schema", "permissions", "dependencies",
    "compatibility", "validator", "executor", "acceptance_tests",
)

KINDS = ("module", "node", "op", "connector", "gateway",
         "form_field", "blueprint")

SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


@dataclass(frozen=True)
class FieldSchema:
    """یک فیلد ورودی/خروجی ماژول — همان شکل فرم خودکار استودیو."""
    k: str
    label: str
    type: str = "text"          # text|textarea|number|bool|select|var|url|list
    req: bool = False
    max: int | None = None
    min: float | None = None
    default: object = None
    options: tuple = ()
    help: str = ""

    def as_dict(self) -> dict:
        return {"k": self.k, "label": self.label, "type": self.type,
                "req": self.req, "max": self.max, "min": self.min,
                "default": self.default, "options": list(self.options),
                "help": self.help}


@dataclass
class ModuleDecl:
    """اظهارنامه ماژول (MC-1) — همه عناصر الزامی باید پر باشند."""
    # ── ۱۴ عنصر الزامی ───────────────────────────────────────
    id: str
    name: str                                # نام نمایشی فارسی
    category: str                            # telegram|data|form|integration|payment|flow|utility
    version: str                             # semver
    description: str
    input_schema: tuple                      # (FieldSchema, ...)
    output_schema: tuple                     # (FieldSchema, ...)
    permissions: tuple                       # مجوزهای لازم (مثل "group_admin")
    dependencies: tuple                      # شناسه ماژول‌های وابسته
    compatibility: str                       # حداقل نسخه موتور (مثل "2.0.0")
    validator: object                        # fn(settings) -> list[str]
    executor: object                         # async fn(run, settings|args)
    acceptance_tests: tuple                  # شناسه سناریوها (اجباری، غیرخالی)
    # ── تشخیصی/تکمیلی ────────────────────────────────────────
    kind: str = "module"                     # از KINDS
    limits: tuple = ()                       # محدودیت‌های API واقعی (تلگرام/HTTP)
    access: dict = field(default_factory=dict)   # {role, bot_rights, ...}
    engine_key: str = ""                     # کلید ثبت در engine2 (نوع نود/نام op)
    rate_class: str = ""                     # کلاس نرخ (IC-1)
    idem_class: str = "natural"              # pure|natural|keyed|atomic

    def declaration(self) -> dict:
        """کاتالوگ عمومی برای استودیو / API رجیستری."""
        return {
            "id": self.id, "name": self.name, "kind": self.kind,
            "category": self.category, "version": self.version,
            "description": self.description,
            "input_schema": [f.as_dict() for f in self.input_schema],
            "output_schema": [f.as_dict() for f in self.output_schema],
            "permissions": list(self.permissions),
            "dependencies": list(self.dependencies),
            "compatibility": self.compatibility,
            "acceptance_tests": list(self.acceptance_tests),
            "limits": list(self.limits),
            "access": dict(self.access),
            "engine_key": self.engine_key,
            "rate_class": self.rate_class,
            "idem_class": self.idem_class,
        }


# ═══════════════════════ خطاها ═══════════════════════
class RegistrationError(Exception):
    """ثبت رد شد — اظهارنامه ناقص یا نامعتبر است."""


class UnknownEntryError(Exception):
    """ورودی رجیستری پیدا نشد."""


# ═══════════════════════ semver ═══════════════════════
def semver_parse(v: str) -> tuple[int, int, int]:
    m = SEMVER_RE.match(str(v or ""))
    if not m:
        raise ValueError(f"نسخه semver نامعتبر: {v!r}")
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def semver_cmp(a: str, b: str) -> int:
    x, y = semver_parse(a), semver_parse(b)
    return (x > y) - (x < y)


def semver_satisfies(version: str, spec: str) -> bool:
    """پشتیبانی از *, 1.2.3, >=1.0, <2, ترکیب با کاما.

    ارجاع‌های ناقص (1، 1.2) به فرم کامل تکمیل می‌شوند.
    """
    spec = str(spec or "*").strip()
    if spec in ("*", ""):
        return True
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^(>=|<=|>|<|=)?\s*(.+)$", part)
        op, ref = (m.group(1) or "="), m.group(2).strip()
        if re.fullmatch(r"\d+", ref):
            ref += ".0.0"
        elif re.fullmatch(r"\d+\.\d+", ref):
            ref += ".0"
        # پشتیبانی از wildcards: 1.x / 1.0.x / x
        if "x" in ref:
            seg = ref.split(".")
            if seg[0] in ("x", "*"):
                continue                        # هر نسخه‌ای
            if len(seg) >= 2 and seg[1] in ("x", "*"):
                lo = f"{seg[0]}.0.0"
                hi = f"{int(seg[0]) + 1}.0.0"
            else:
                lo = f"{seg[0]}.{seg[1]}.0"
                hi = f"{seg[0]}.{int(seg[1]) + 1}.0"
            ok = semver_cmp(version, lo) >= 0 and semver_cmp(version, hi) < 0
            if not ok:
                return False
            continue
        c = semver_cmp(version, ref)
        ok = {"=": c == 0, "==": c == 0, ">": c > 0, ">=": c >= 0,
              "<": c < 0, "<=": c <= 0}.get(op, False)
        if not ok:
            return False
    return True


# ═══════════════════════ رجیستری ═══════════════════════
class Registry:
    """رجیستری مرکزی — ثبت فقط معتبر است اگر اظهارنامه کامل باشد."""

    def __init__(self):
        self._entries: dict[tuple[str, str], ModuleDecl] = {}
        self._history: dict[tuple[str, str], list[str]] = {}

    # ── ثبت ───────────────────────────────────────────────
    def register(self, decl: ModuleDecl, *, replace: bool = False) -> ModuleDecl:
        self._assert_complete(decl)
        key = (decl.kind, decl.id)
        if key in self._entries and not replace:
            old = self._entries[key]
            if semver_cmp(decl.version, old.version) <= 0:
                raise RegistrationError(
                    f"{decl.kind}‌ی با شناسه {decl.id!r} و نسخه {decl.version} "
                    f"قبلاً ثبت شده ({old.version})؛ نسخه باید بالاتر باشد یا replace=True")
        # وابستگی‌ها باید خودشان قابل حل باشند (چرخه/شناسه غلط در ثبت گیر می‌افتد)
        self._entries[key] = decl
        self._history.setdefault(key, []).append(decl.version)
        return decl

    def _assert_complete(self, decl: ModuleDecl) -> None:
        if decl.kind not in KINDS:
            raise RegistrationError(f"نوع ثبت ناشناخته: {decl.kind!r}")
        # عناصر هویتی/قراردادی باید پُر باشند
        _must_be_non_empty = ("id", "name", "category", "version",
                              "description", "compatibility",
                              "input_schema", "output_schema",
                              "acceptance_tests")
        missing = [k for k in _must_be_non_empty
                   if getattr(decl, k) is None or getattr(decl, k) == ""
                   or getattr(decl, k) == ()]
        if missing:
            raise RegistrationError(
                f"اظهارنامه {decl.kind}‌ی {getattr(decl, 'id', '?')!r} ناقص است — "
                f"عناصر الزامی خالی: {', '.join(missing)}")
        # permissions/dependencies الزامی‌اند اما «()» یعنی اظهار آگاهانه
        # «هیچ» — None یعنی اصلاً داده نشده (رد)
        for k in ("permissions", "dependencies"):
            if not isinstance(getattr(decl, k), tuple):
                raise RegistrationError(
                    f"{decl.id}: {k} باید به‌صورت تاپل اظهار شود")
        try:
            semver_parse(decl.version)
        except ValueError as e:
            raise RegistrationError(
                f"{decl.id}: {e}") from None
        if not callable(decl.validator):
            raise RegistrationError(f"{decl.id}: validator باید فراخوانی‌پذیر باشد")
        if not callable(decl.executor):
            raise RegistrationError(f"{decl.id}: executor باید فراخوانی‌پذیر باشد")
        for t in decl.acceptance_tests:
            if t not in SCENARIOS:
                raise RegistrationError(
                    f"{decl.id}: سناریوی پذیرش {t!r} ثبت نشده است "
                    f"(SCENARIOS) — بوت بدون پذیرش سبز کامل نمی‌شود")
        for dep in decl.dependencies:
            kind, _, did = dep.partition(":")
            if kind not in KINDS:
                raise RegistrationError(
                    f"{decl.id}: وابستگی {dep!r} باید به شکل «kind:id» باشد")
            if (kind, did) not in self._entries:
                raise RegistrationError(
                    f"{decl.id}: وابستگی {dep!r} هنوز ثبت نشده است")

    # ── خواندن ────────────────────────────────────────────
    def get(self, kind: str, id_: str) -> ModuleDecl:
        key = (kind, id_)
        if key not in self._entries:
            raise UnknownEntryError(f"{kind}‌ی با شناسه {id_!r} ثبت نشده است")
        return self._entries[key]

    def try_get(self, kind: str, id_: str) -> ModuleDecl | None:
        return self._entries.get((kind, id_))

    def resolve(self, kind: str, id_: str, version: str = "*") -> ModuleDecl:
        """گرفتن ورودی با شرط نسخه — سازگاری پیش از استفاده (§۷ فاز ۵)."""
        e = self.get(kind, id_)
        if not semver_satisfies(e.version, version):
            raise UnknownEntryError(
                f"{kind}:{id_} نسخه {e.version} با شرط {version!r} سازگار نیست")
        return e

    def all(self, kind: str | None = None, category: str | None = None) -> list:
        out = [e for e in self._entries.values()
               if (kind is None or e.kind == kind)
               and (category is None or e.category == category)]
        return sorted(out, key=lambda e: (e.kind, e.category, e.id))

    def versions_of(self, kind: str, id_: str) -> list[str]:
        return list(self._history.get((kind, id_), []))

    def catalog(self) -> dict:
        """کاتالوگ عمومی برای استودیو — همان شکل /api/v2/registry."""
        return {
            "registry": "azadi",
            "count": len(self._entries),
            "kinds": {k: [e.declaration() for e in self.all(k)]
                      for k in KINDS},
        }

    # ── بوت‌چک (§۹.۱ فاز ۲) ────────────────────────────────
    def verify_boot(self) -> dict:
        """همه ورودی‌ها باید سناریوی پذیرش معتبر داشته باشند."""
        missing = []
        for key, e in self._entries.items():
            if not e.acceptance_tests:
                missing.append(f"{key[0]}:{key[1]} (بدون سناریو)")
            for t in e.acceptance_tests:
                if t not in SCENARIOS:
                    missing.append(f"{key[0]}:{key[1]} → {t}")
        return {"ok": not missing, "entries": len(self._entries),
                "problems": missing}

    def clear(self) -> None:
        self._entries.clear()
        self._history.clear()


# ═══════════════════════ سناریوهای پذیرش ═══════════════════════
SCENARIOS: dict[str, object] = {}


def register_scenario(sid: str, fn) -> None:
    """ثبت سناریوی پذیرش — امضا: async fn(ctx) -> bool."""
    SCENARIOS[sid] = fn


# ═══════════════════════ نمونه مرکزی ═══════════════════════
REGISTRY = Registry()
