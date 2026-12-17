# -*- coding: utf-8 -*-
"""qa/projects/__init__.py — رجیستری پروژه‌های پذیرش فاز ۶

پنج ربات پذیرش — فقط نمونه‌اند، نه محدودیت سیستم به پنج قالب.
"""
from __future__ import annotations

from . import (group_management, registration_forms, services_api,
               shop_payment, support_ticketing)

PROJECTS = {
    support_ticketing.BOT: support_ticketing,
    shop_payment.BOT: shop_payment,
    group_management.BOT: group_management,
    registration_forms.BOT: registration_forms,
    services_api.BOT: services_api,
}

__all__ = ["PROJECTS", "support_ticketing", "shop_payment",
           "group_management", "registration_forms", "services_api"]
