# -*- coding: utf-8 -*-
"""engine2 — Universal Workflow Engine (نسخه ۲ — فاز ۴)

موتور واقعی اجرای جریان‌های قابل ترکیب، دقیقاً مطابق قراردادهای
تأییدشده سند فاز ۲ (NC-1، WC-1، موتور رویداد ۶، موتور داده ۷، PDM 2)
و سازگار با استودیوی فاز ۳ (همان سند پروژه، همان رجیستری، همان
وضعیت‌ها).

بدون AI، بدون قالب از پیش ساخته — منطق از ترکیب نودها ساخته می‌شود.
"""
from .contracts import (REGISTRY, OPS, V1_OPS, NodeSpec, Field,
                        validate_project, ValidationReport, Issue,
                        KNOWN_BUT_DISABLED)
from .errors import EngineError, ErrCode, Severity
from .events import EventPacket, from_telegram, EVENT_TYPES
from .engine import UniversalEngine
from .httpio import SafeHttpClient, HttpResponse
from .limits import Limits, tighten
from .runtime import Run, STATUS, ALIASES
from .store import Store
from .transport import FakeTransport, HttpTelegramTransport, Transport

__version__ = "2.0.0"

__all__ = [
    "UniversalEngine", "Run", "Store", "Limits", "tighten",
    "EventPacket", "from_telegram", "EVENT_TYPES",
    "EngineError", "ErrCode", "Severity",
    "SafeHttpClient", "HttpResponse",
    "FakeTransport", "HttpTelegramTransport", "Transport",
    "REGISTRY", "OPS", "V1_OPS", "NodeSpec", "Field",
    "validate_project", "ValidationReport", "Issue", "KNOWN_BUT_DISABLED",
    "STATUS", "ALIASES", "__version__",
]
