# -*- coding: utf-8 -*-
"""api_v2.py — پل یکپارچه‌سازی نهایی محصول (مرحلهٔ پایانی)

تنها نقطهٔ اتصال لایه‌های افزودنی فازهای ۳ تا ۶ به مسیر اجرایی اصلی
(app.py). تا قبل از این فایل، بسته‌های engine2 / azadi / qa کاملاً
مستقل از محصول بودند (ممیزی مرحلهٔ پایانی):

  • استودیوی فاز ۳ (studio.html + static/studio2) سرو نمی‌شد و
    اجرای آزمایشی‌اش فقط موتور Prototype سمت کلاینت بود؛
  • سند PDM 2 هرگز در سرور ذخیره نمی‌شد (فقط کانفیگ v1)؛
  • شبیه‌ساز و دیباگرِ فاز ۶ فقط در pytest زنده بودند؛
  • چرخهٔ انتشار/بازگشت فاز ۶ هیچ مسیر HTTP نداشت؛
  • POST /api/bots/new و مسیرهای assist در snapshot وجود نداشتند (۵ تست BLOCKED).

این فایل همهٔ آن‌ها را «واقعی» به محصول وصل می‌کند — بدون هیچ منطق
اجرای موازی: هر اجرای آزمایشی از همان UniversalEngine + azadi و همان
مسیر dispatch وب‌هوک عبور می‌کند (قرارداد فاز ۶).

مسیرها:
  GET  /studio.html                     صفحهٔ استودیوی فاز ۳ (بدون کش)
  GET  /api/v2/ping                     وضعیت موتورها
  GET  /api/v2/registry                 caps + کاتالوگ engine2 + اظهارنامه‌های azadi
  GET  /api/v2/bots/<id>/pdm            سند PDM 2 ذخیره‌شده
  PUT  /api/v2/bots/<id>/pdm            ذخیرهٔ سند + اعتبارسنجی + بارگذاری در موتور آزمایشی
  POST /api/v2/bots/<id>/test           شبیه‌ساز واقعی (۸ نوع ورودی → engine.dispatch)
  GET  /api/v2/bots/<id>/runs           تاریخچهٔ اجراهای آزمایشی
  POST /api/v2/runs/<run_id>/debug      گام/ادامه/لغو/نقطهٔ شکست (دیباگر فاز ۶)
  POST /api/v2/bots/<id>/publish        چرخهٔ انتشار qa/release روی سند کاندید
  POST /api/v2/bots/<id>/rollback       بازگشت به نسخهٔ منتشرشدهٔ قبلی
  GET  /api/v2/bots/<id>/releases       تاریخچهٔ انتشار
  POST /api/bots/new                    ساخت دستی ربات (رایگان، بدون AI — قبلاً BLOCKED)
  POST /api/bots/<id>/assist[.../apply] دستیار قطعی استودیو (رایگان، بدون LLM)
  hook_v2()                             مسیر وب‌هوک ربات‌های engine=v2 از /hook/<id>

طراحی موتورها: برای هر ربات دو نمونهٔ «همان موتور» ساخته می‌شود:
  • آزمایشی — SQLite مستقل + ترابور ضبط‌کننده + دیباگر (محیط استودیو)؛
  • تولیدی — SQLite مستقل + ترابور واقعی تلگرام با توکن رمزشدهٔ مالک.
جداسازی کامل دادهٔ اجرا (اصل ثابت امنیت) و هر دو از یک کد عبور می‌کنند.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import threading
import time

from flask import Response, jsonify, request

from bson import ObjectId

from core import (APP_DIR, BASE_URL, SECRET_KEY, app, authed, db, dec, get_bot,
                  limits_of, log, max_bots, now, perks_of, public, rate_ok, tg,
                  thash, wallet_info)

import azadi
from azadi import install as azadi_install
from azadi import load_project as azadi_load
from azadi import validate_project as azadi_validate
from azadi.registry import REGISTRY as AZADI_REGISTRY
from azadi.telegram import FakeTelegramTransport, TelegramTransport
from engine2 import UniversalEngine
from engine2.events import from_telegram
from engine2.httpio import SafeHttpClient
from qa.acceptance import Scenario, run_scenario
from qa.debugger import Debugger
from qa.release import ReleasePipeline, ReleaseStore
from qa.reporting import entry_of_error
from qa.simulator import Simulator

BUILD = "1.0.0"

DATA_DIR = os.path.join(APP_DIR, "data", "e2")
os.makedirs(DATA_DIR, exist_ok=True)

# درون‌ریزی تست (فقط pytest): کارخانهٔ ترابور جایگزین برای موتور تولیدی
PROD_TRANSPORT_OVERRIDE = None

PDM_MAX_BYTES = 512 * 1024          # سقف سند جریان
TEST_RATE_PER_MIN = 120             # سقف رویداد شبیه‌ساز در دقیقه برای هر ربات
PDM_HISTORY_CAP = 5                 # آرشیو نسخه‌های ویرایش سند (بازگشتِ تغییر دستی/دستیار AI)


# ═════════════════════════ مدیریت موتورهای هر ربات ═════════════════════════
class _BotRT:
    """زمان‌اجرای هر ربات: یک موتور آزمایشی + یک موتور تولیدی (همان کلاس)."""

    def __init__(self):
        self.lock = threading.RLock()
        self.test = None
        self.prod = None
        self.prod_key = ""


_RT: dict[str, _BotRT] = {}
_RT_LOCK = threading.Lock()


def _rt(bot_id: str) -> _BotRT:
    with _RT_LOCK:
        rt = _RT.get(bot_id)
        if rt is None:
            rt = _RT[bot_id] = _BotRT()
        return rt


def _allow_private_http() -> bool:
    """کلید استقراری AZADI_HTTP_ALLOW_PRIVATE — پیش‌فرض خاموش (امن).

    برخی استقرارهای اختصاصی ربات‌ها را به APIهای «داخلی» شبکه وصل می‌کنند؛
    فقط با این کلید صریح، هاست‌های خصوصی/http در موتور یکپارچه‌سازی مجاز
    می‌شوند. در استقرار عمومی روشن نشود (قاعدهٔ SSRF — IC-1).
    """
    return os.environ.get("AZADI_HTTP_ALLOW_PRIVATE", "").strip().lower() in ("1", "true", "yes", "on")


def _new_engine(path: str, transport) -> UniversalEngine:
    eng = UniversalEngine(db=path, transport=transport,
                          http=SafeHttpClient(timeout_s=8,
                                              allow_private_hosts=_allow_private_http()))
    azadi_install(eng, secret=(SECRET_KEY or "azadi-local-secret"))
    return eng


def test_engine(bot_id: str):
    """موتور آزمایشی استودیو — ضبط‌کننده + دیباگر، SQLite مستقل."""
    rt = _rt(bot_id)
    with rt.lock:
        if rt.test is None:
            rt.test = _new_engine(os.path.join(DATA_DIR, f"{bot_id}.test.db"),
                                  FakeTelegramTransport())
            Debugger(rt.test)
        return rt.test


def prod_engine(bot_id: str, bot: dict):
    """موتور تولیدی ربات — ترابور واقعی با توکن مالک (رمزشده در MongoDB)."""
    token = dec(bot["token_enc"]) if bot.get("token_enc") else ""
    key = thash(token) if token else ""
    rt = _rt(bot_id)
    with rt.lock:
        if rt.prod is not None and rt.prod_key == key:
            return rt.prod
        if rt.prod is not None:
            try:
                rt.prod.store.close()
            except Exception:                       # noqa: BLE001
                pass
            rt.prod = None
        if PROD_TRANSPORT_OVERRIDE is not None:
            transport = PROD_TRANSPORT_OVERRIDE(bot)
        elif token:
            transport = TelegramTransport(token)
        else:
            transport = FakeTelegramTransport()
        eng = _new_engine(os.path.join(DATA_DIR, f"{bot_id}.db"), transport)
        try:
            asyncio.run(eng.recover())
        except Exception:                           # noqa: BLE001
            log.exception("e2 recover %s", bot_id)
        rt.prod = eng
        rt.prod_key = key
        _start_ticker()
        return eng


_TICK = {"thread": None}


def _start_ticker():
    """زمان‌بند انقضای انتظارها/یادآورهای موتورهای تولیدی (هر ۵ ثانیه)."""
    if _TICK["thread"] is not None:
        return

    def loop():
        while True:
            time.sleep(5)
            for bot_id, rt in list(_RT.items()):
                if rt.prod is None:
                    continue
                try:
                    with rt.lock:
                        asyncio.run(rt.prod.tick())
                except Exception:                   # noqa: BLE001
                    log.exception("e2 tick %s", bot_id)

    t = threading.Thread(target=loop, daemon=True, name="e2-ticker")
    _TICK["thread"] = t
    t.start()


def _doc_key(doc) -> str:
    return hashlib.sha1(json.dumps(doc, sort_keys=True,
                                   ensure_ascii=False).encode()).hexdigest()


def _sync_test_doc(bot_id: str, bot: dict) -> dict:
    """سند ذخیره‌شده را در موتور آزمایشی تازه نگه می‌دارد؛ گزارش اعتبارسنجی برمی‌گرداند."""
    doc = bot.get("pdm")
    if not isinstance(doc, dict):
        return {"ok": False, "error": "هنوز جریانی ذخیره نشده است"}
    eng = test_engine(bot_id)
    with _rt(bot_id).lock:
        cur = eng.store.load_project(bot_id)
        if cur is not None and _doc_key(cur) == _doc_key(doc):
            return {"ok": True, "issues": []}
        rep = azadi_load(eng, doc)
        return rep


def _reset_test(bot_id: str):
    """پاک‌سازی دادهٔ آزمایشی ربات (اجرای تکرارپذیر سناریوها)."""
    eng = test_engine(bot_id)
    conn = eng.store.conn
    conn.execute("DELETE FROM runs WHERE bot=?", (bot_id,))
    conn.execute("DELETE FROM uvars WHERE bot=?", (bot_id,))
    conn.execute("DELETE FROM cvars WHERE bot=?", (bot_id,))
    conn.execute("DELETE FROM gvars WHERE bot=?", (bot_id,))
    conn.execute("DELETE FROM recs WHERE bot=?", (bot_id,))
    conn.execute("DELETE FROM timers WHERE bot=?", (bot_id,))
    conn.execute("DELETE FROM seen WHERE bot=?", (bot_id,))
    dbg = getattr(eng, "debugger", None)
    if dbg is not None:
        dbg.records.clear()
        dbg.pauses.clear()


def _masked_view(eng, run_id: str):
    """نمای اجرا + رکورد دیباگر — متغیرها/انتظار/خطا پیش از خروج ماسک می‌شوند."""
    dbg = getattr(eng, "debugger", None)
    view = dbg.view(run_id) if dbg is not None else eng.run_view(run_id)
    if not isinstance(view, dict):
        return None
    masker = getattr(dbg, "masker", None)
    if masker is not None:
        for key in ("waiting", "error"):
            if view.get(key):
                view[key] = masker.mask(view[key])
        if isinstance(view.get("vars"), list):
            view["vars"] = masker.mask(view["vars"])
    return view


def _issues_short(rep: dict) -> list[dict]:
    return [{"code": i.get("code"), "severity": i.get("severity"),
             "msg": i.get("msg"), "node": i.get("node")}
            for i in (rep.get("issues") or [])][:100]


def _jsonable(obj):
    """تبدیل بازگشتی set/tuple به JSON — کاتالوگ موتور همین‌جا تمیز می‌شود."""
    if isinstance(obj, set):
        return sorted(str(x) for x in obj)
    if isinstance(obj, (list, tuple)):
        return [_jsonable(x) for x in obj]
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return str(obj)


# ═════════════════════════ صفحهٔ استودیو و وضعیت ═════════════════════════
@app.get("/studio.html")
def studio_page():
    """استودیوی فاز ۳ — در مسیر اصلی محصول سرو می‌شود (قبلاً 404 بود)."""
    try:
        with open(os.path.join(APP_DIR, "studio.html"), encoding="utf-8") as f:
            html = f.read()
    except OSError:
        return Response("studio.html not found", mimetype="text/plain"), 500
    from core import asset_v
    html = re.sub(r'(src|href)="(static/studio2/[^"?]+)"',
                  lambda m: f'{m.group(1)}="{m.group(2)}?v={asset_v(m.group(2))}"',
                  html)
    resp = Response(html, mimetype="text/html")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.get("/api/v2/ping")
@authed
def api_v2_ping(uid):
    return jsonify(ok=True, api_v2=BUILD, engine2=UniversalEngine.BUILD,
                   azadi=azadi.__version__,
                   registry_entries=AZADI_REGISTRY.catalog()["count"],
                   boot=AZADI_REGISTRY.verify_boot())


# ═════════════════════════ رجیستری (NC-1 + MC-1) ═════════════════════════
_CAT_ENGINE = {"eng": None}


def _catalog_engine() -> UniversalEngine:
    """موتور کاتالوگ — فقط برای خواندن رجیستری/اعتبارسنجی (بدون اجرا)."""
    if _CAT_ENGINE["eng"] is None:
        _CAT_ENGINE["eng"] = _new_engine(":memory:", FakeTelegramTransport())
    return _CAT_ENGINE["eng"]


@app.get("/api/v2/registry")
@authed
def api_v2_registry(uid):
    """منبع یگانهٔ رجیستری برای استودیو: caps + engine2 + azadi (۱۴ عنصر MC-1)."""
    from caps import caps_public
    eng = _catalog_engine()
    return jsonify(_jsonable({
        **caps_public(),
        "v2": {
            "engine2": eng.registry_catalog(),
            "azadi": AZADI_REGISTRY.catalog(),
            "boot": AZADI_REGISTRY.verify_boot(),
        },
    }))


# ═════════════════════════ سند PDM 2 ربات ═════════════════════════
def _own_bot_or_404(uid, bot_id):
    bot = get_bot(bot_id, uid)
    if not bot:
        return None, (jsonify(error="ربات پیدا نشد"), 404)
    return bot, None


@app.get("/api/v2/bots/<bot_id>/pdm")
@authed
def api_v2_pdm_get(uid, bot_id):
    bot, err = _own_bot_or_404(uid, bot_id)
    if err:
        return err
    doc = bot.get("pdm")
    if not isinstance(doc, dict):
        # رباتِ موجودِ بدون سند نسخهٔ ۲ حالت عادی است (ربات تازه) — خطا نیست؛
        # ۲۰۰ + doc=null تا مسیر طبیعی استودیو بدون نویز کنسول بیفتد.
        return jsonify(doc=None, updated=None, issues=[],
                       engine=bot.get("engine") or "v1",
                       published=bool(bot.get("active")))
    rep = azadi_validate(_catalog_engine(), doc)
    return jsonify(doc=doc, updated=bot.get("pdm_updated"),
                   issues=_issues_short(rep), engine=bot.get("engine") or "v1",
                   published=bool(bot.get("active")))


@app.put("/api/v2/bots/<bot_id>/pdm")
@authed
def api_v2_pdm_put(uid, bot_id):
    """ذخیرهٔ سند جریان — منبع یگانهٔ حقیقت نسخهٔ ۲.

    سند همیشه ذخیره می‌شود؛ اما فقط سندِ معتبر در موتور آزمایشی بارگذاری
    می‌شود تا ویرایش میانی کاربر را از اجرا بی‌اندازیم (گزارش شفاف برمی‌گردد).
    منطق ذخیره (دستی و اعمالِ دستیار AI) در _pdm_store مشترک است — بدون مسیر موازی.
    """
    bot, err = _own_bot_or_404(uid, bot_id)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    out = _pdm_store(bot_id, bot, body.get("doc"))
    if out.get("error"):
        return jsonify(error=out["error"]), out["code"]
    return jsonify(ok=out["ok"], loaded=out["loaded"], issues=out["issues"])


def _pdm_fingerprint(doc: dict) -> str:
    """اثر انگشت محتوایی سند (بدون فیلدهای نمایشی) — تشخیص «واقعاً عوض شد؟»"""
    keys = ("workflows", "data", "bot", "events", "settings", "exec", "meta")
    core_doc = {k: doc.get(k) for k in keys if isinstance(doc, dict)}
    return hashlib.sha1(json.dumps(core_doc, sort_keys=True,
                                   ensure_ascii=False).encode()).hexdigest()


def _pdm_store(bot_id: str, bot: dict, doc, *, snapshot: bool = True):
    """مسیر یگانهٔ ذخیرهٔ سند PDM 2 — ذخیرهٔ دستی استودیو و اعمالِ دستیار AI یکی است.

    پیش از تغییرِ واقعی محتوا، نسخهٔ قبلی در pdm_history ربات آرشیو می‌شود
    (حداکثر PDM_HISTORY_CAP نسخه) تا «امکان بازگشت» همیشه برقرار باشد.
    """
    if not isinstance(doc, dict) or not isinstance(doc.get("workflows"), list):
        return {"error": "سند PDM 2 نامعتبر است (workflows لازم است)", "code": 400}
    doc = dict(doc)
    doc["id"] = str(bot["_id"])                     # شناسهٔ ربات = شناسهٔ سند
    doc.setdefault("view", {})                       # پیش‌فرض‌های نمایش استودیو
    doc["view"].setdefault("nodes", {})
    doc["view"].setdefault("groups", [])
    doc.setdefault("data", {})
    doc["data"].setdefault("vars", {})
    doc["data"].setdefault("globals", {})
    doc["data"].setdefault("tables", [])
    doc["data"].setdefault("relations", [])
    if len(json.dumps(doc, ensure_ascii=False)) > PDM_MAX_BYTES:
        return {"error": "حجم سند جریان بیش از حد مجاز است", "code": 413}
    old = bot.get("pdm")
    if (snapshot and isinstance(old, dict) and isinstance(old.get("workflows"), list)
            and _pdm_fingerprint(old) != _pdm_fingerprint(doc)):
        entry = {"at": now(), "name": str(((old.get("meta") or {}).get("name")) or "")[:60],
                 "doc": old}
        db.bots.update_one({"_id": bot["_id"]},
                           {"$push": {"pdm_history": {"$each": [entry],
                                                     "$slice": -PDM_HISTORY_CAP}}})
    upd = {"$set": {"pdm": doc, "pdm_updated": now(), "updated": now()}}
    meta_name = str(((doc.get("meta") or {}).get("name")) or "").strip()
    if meta_name:
        upd["$set"]["name"] = meta_name[:60]
    db.bots.update_one({"_id": bot["_id"]}, upd)
    rep = azadi_validate(_catalog_engine(), doc)
    loaded = False
    if rep.get("ok"):
        sync = _sync_test_doc(bot_id,
                              db.bots.find_one({"_id": bot["_id"]}))
        loaded = bool(sync.get("ok"))
    return {"ok": bool(rep.get("ok")), "loaded": loaded,
            "issues": _issues_short(rep), "doc": doc}


@app.get("/api/v2/bots/<bot_id>/pdm/history")
@authed
def api_v2_pdm_history(uid, bot_id):
    """فهرست نسخه‌های آرشیوشدهٔ ویرایش سند (بدون محتوا) — پیش‌نیاز بازگشت."""
    bot, err = _own_bot_or_404(uid, bot_id)
    if err:
        return err
    hist = bot.get("pdm_history") or []
    return jsonify(history=[{"at": h.get("at"), "name": h.get("name")}
                            for h in hist[-PDM_HISTORY_CAP:][::-1]],
                   current=str(((bot.get("pdm") or {}).get("meta") or {}).get("name") or ""))


@app.post("/api/v2/bots/<bot_id>/pdm/restore")
@authed
def api_v2_pdm_restore(uid, bot_id):
    """بازگشت به آخرین نسخهٔ آرشیوشدهٔ سند (واگرد ویرایش دستی/دستیار AI).

    نسخهٔ فعلی هم پیش از بازگشت آرشیو می‌شود؛ بازگشتِ دوباره ممکن است.
    """
    bot, err = _own_bot_or_404(uid, bot_id)
    if err:
        return err
    hist = bot.get("pdm_history") or []
    if not hist:
        return jsonify(error="نسخهٔ آرشیوشده‌ای برای بازگشت وجود ندارد"), 404
    last = hist[-1]
    db.bots.update_one({"_id": bot["_id"]},
                       {"$pop": {"pdm_history": 1}})
    bot = db.bots.find_one({"_id": bot["_id"]})
    out = _pdm_store(bot_id, bot, last.get("doc"), snapshot=True)
    if out.get("error"):
        return jsonify(error=out["error"]), out["code"]
    return jsonify(ok=out["ok"], loaded=out["loaded"],
                   restored=last.get("at"), issues=out["issues"])


# ═════════════════════════ شبیه‌ساز واقعی (فاز ۶ — بخش ۱) ═════════════════════════
_INPUT_TYPES = ("start", "command", "message", "media", "callback", "user",
                "webhook", "payment_pre", "payment_ok", "sandbox_pay", "update")


@app.post("/api/v2/bots/<bot_id>/test")
@authed
def api_v2_test(uid, bot_id):
    """تزریق ورودی آزمایشی به «همان موتور» تولید (engine2 + azadi).

    شبیه‌ساز موتور جداگانه ندارد (تست ساختاری فاز ۶): فقط EventPacket
    می‌سازد و engine.dispatch — همان مسیر وب‌هوک — صدا زده می‌شود.
    """
    bot, err = _own_bot_or_404(uid, bot_id)
    if err:
        return err
    if not rate_ok(f"v2t:{bot_id}", TEST_RATE_PER_MIN, 60):
        return jsonify(error="نرخ درخواست آزمایشی زیاد است؛ کمی صبر کن"), 429
    body = request.get_json(silent=True) or {}
    inp = body.get("input") or {}
    kind = str(inp.get("type") or "message")
    if kind not in _INPUT_TYPES:
        return jsonify(error=f"نوع ورودی نامعتبر است ({kind})"), 400

    bot = db.bots.find_one({"_id": bot["_id"]})      # سند تازه
    if not isinstance(bot.get("pdm"), dict):
        return jsonify(error="اول جریان ربات را ذخیره کن، بعد آزمایش کن"), 400
    sync = _sync_test_doc(bot_id, bot)
    if not sync.get("ok"):
        return jsonify(error="سند ذخیره‌شده معتبر نیست؛ اول خطاها را اصلاح کن",
                       issues=_issues_short(sync)), 409

    eng = test_engine(bot_id)
    dbg = getattr(eng, "debugger", None)
    if dbg is not None:
        # نقاط شکست حالتِ درخواست‌اند: هر فراخوانی همان را که فرستاده اعمال می‌کند
        # (فهرست خالی = پاک‌سازی) — وضعیت جلسهٔ قبلی به بعدی نشت نمی‌کند
        dbg.breakpoints = {str(x)[:48]
                           for x in (body.get("breakpoints") or [])[:60]}
        if len(dbg.records) > 40:                    # حافظهٔ دیباگر مهار می‌شود
            for k in list(dbg.records.keys())[:-40]:
                dbg.records.pop(k, None)
    if body.get("reset"):
        _reset_test(bot_id)

    user = body.get("user") or {}
    sim = Simulator(
        eng, bot_id,
        chat=str(body.get("chat") if body.get("chat") is not None else 101),
        uid=str(user.get("id") if user.get("id") is not None else 11),
        first_name=str(user.get("first_name") or "کاربر آزمایشی"),
        username=str(user.get("username") or "test_user"),
        chat_type=str(body.get("chat_type") or "private"))

    mark = len(eng.transport.sent) if hasattr(eng.transport, "sent") else 0

    async def _dispatch():
        text = str(inp.get("text") or inp.get("param") or "")
        if kind == "start":
            return await sim.start(str(inp.get("param") or ""))
        if kind == "command":
            cmd = str(inp.get("command") or text).lstrip("/")
            return await sim.command(cmd, str(inp.get("param") or ""))
        if kind == "message":
            return await sim.message(str(inp.get("text") or ""))
        if kind == "media":
            return await sim.media(str(inp.get("media") or "photo"),
                                   str(inp.get("file_id") or "file_1"),
                                   str(inp.get("caption") or ""),
                                   inp.get("file_name"))
        if kind == "callback":
            return await sim.callback(str(inp.get("data") or ""),
                                      str(inp.get("cb_id") or "cb_q1"))
        if kind == "user":
            return None                              # فقط تغییر هویت؛ رویدادی ارسال نمی‌شود
        if kind == "webhook":
            payload = inp.get("payload")
            return await sim.webhook(payload if isinstance(payload, dict)
                                     else {"event": str(payload or "hook")},
                                     valid=bool(inp.get("valid", True)))
        if kind == "payment_pre":
            return await sim.payment_pre(str(inp.get("pre_id") or "pre_1"),
                                         int(inp.get("amount") or 50),
                                         str(inp.get("currency") or "XTR"),
                                         str(inp.get("payload") or ""))
        if kind == "payment_ok":
            return await sim.payment_ok(str(inp.get("charge") or "ch_1"),
                                        int(inp.get("amount") or 50),
                                        str(inp.get("currency") or "XTR"),
                                        str(inp.get("payload") or ""),
                                        verified=bool(inp.get("verified", True)))
        if kind == "sandbox_pay":
            return await sim.sandbox_callback(
                str(inp.get("order_id") or ""), str(inp.get("ref") or ""),
                str(inp.get("status") or "paid"),
                valid_signature=bool(inp.get("valid_signature", True)))
        if kind == "update":
            upd = inp.get("update")
            if not isinstance(upd, dict):
                return None
            return await sim.update(upd)
        return None

    with _rt(bot_id).lock:
        res = asyncio.run(_dispatch())

    sent = eng.transport.sent[mark:] if hasattr(eng.transport, "sent") else []
    run_id = getattr(res, "run_id", None)
    view = _masked_view(eng, run_id) if run_id else None
    report = entry_of_error(view.get("error")) if (view and view.get("error")) else None
    paused = bool(dbg and run_id and run_id in dbg.pauses) if dbg else False
    return jsonify(
        input=kind,
        result={"action": getattr(res, "action", None),
                "detail": getattr(res, "detail", ""), "run_id": run_id},
        run=view,
        paused=paused,
        messages=sent[-30:],
        breakpoints=sorted(dbg.breakpoints) if dbg else [],
        report=report)


# ═════════════════════════ دیباگر و اجراها (فاز ۶ — بخش ۲) ═════════════════════════
def _run_bot_id(run_id: str) -> str:
    return str(run_id).split(":", 1)[0]


@app.get("/api/v2/runs/<run_id>")
@authed
def api_v2_run_view(uid, run_id):
    bot = get_bot(_run_bot_id(run_id), uid)
    if not bot:
        return jsonify(error="اجرا پیدا نشد"), 404
    eng = test_engine(str(bot["_id"]))
    view = _masked_view(eng, run_id)
    if not view:
        return jsonify(error="اجرا پیدا نشد"), 404
    return jsonify(run=view)


@app.post("/api/v2/runs/<run_id>/debug")
@authed
def api_v2_run_debug(uid, run_id):
    """کنترل دیباگر: step (گام) / resume (ادامه) / cancel (لغو) / breakpoints."""
    bot = get_bot(_run_bot_id(run_id), uid)
    if not bot:
        return jsonify(error="اجرا پیدا نشد"), 404
    body = request.get_json(silent=True) or {}
    action = str(body.get("action") or "")
    eng = test_engine(str(bot["_id"]))
    dbg = getattr(eng, "debugger", None)
    if isinstance(body.get("breakpoints"), list) and dbg is not None:
        dbg.breakpoints = {str(x)[:48] for x in body["breakpoints"][:60]}
    with _rt(str(bot["_id"])).lock:
        if action == "step":
            if dbg is None:
                return jsonify(error="دیباگر نصب نیست"), 500
            out = asyncio.run(dbg.step_once(run_id))
        elif action == "resume":
            if dbg is None:
                return jsonify(error="دیباگر نصب نیست"), 500
            out = asyncio.run(dbg.resume(run_id))
        elif action == "cancel":
            out = asyncio.run(eng.cancel_run(run_id, "درخواست استودیو"))
        elif action == "breakpoints":
            out = {"ok": True, "breakpoints": sorted(dbg.breakpoints) if dbg else []}
        else:
            return jsonify(error="action باید step/resume/cancel/breakpoints باشد"), 400
    view = _masked_view(eng, run_id)
    return jsonify({**out, "run": view,
                    "paused": bool(dbg and run_id in dbg.pauses)})


@app.get("/api/v2/bots/<bot_id>/runs")
@authed
def api_v2_runs(uid, bot_id):
    bot, err = _own_bot_or_404(uid, bot_id)
    if err:
        return err
    eng = test_engine(bot_id)
    return jsonify(runs=eng.runs_of(bot_id)[-60:][::-1])


# ═════════════════════════ انتشار و بازگشت (فاز ۶ — بخش ۶) ═════════════════════════
def _smoke_scenarios(doc: dict) -> list:
    """سناریوهای دودی عمومی برای هر ربات — روی موتور واقعیِ ایزوله با سند کاندید.

    «ربات با خطای بحرانی هرگز نسخهٔ موفق نمی‌شود»: اگر /start یا پیام متنی
    اجرای failed بدهد، انتشار بسته می‌شود.
    """
    bot_id = str(doc.get("id"))

    async def _assert_not_failed(ctx, res):
        if not getattr(res, "run_id", None):
            return                                  # رویداد بی‌تطبیق: در سکوت مصرف شد
        row = ctx.engine.store.get_run(res.run_id)
        err = ((row or {}).get("state") or {}).get("error") or {}
        assert row and row["status"] != "failed", \
            f"اجرای {getattr(res, 'run_id', '?')} شکست خورد: {err.get('code')} {err.get('msg')}"

    async def start_ok(ctx):
        await _assert_not_failed(ctx, await ctx.sim.start())

    async def text_ok(ctx):
        await _assert_not_failed(ctx, await ctx.sim.message("سلام"))

    return [Scenario("smoke.start", "اجرای /start روی سند کاندید", bot_id, start_ok),
            Scenario("smoke.text", "پیام متنی روی سند کاندید", bot_id, text_ok)]


@app.post("/api/v2/bots/<bot_id>/publish")
@authed
def api_v2_publish(uid, bot_id):
    """چرخهٔ کامل انتشار: اعتبارسنجی ← مجوز ← اتصال ← بحرانی ← نسخه ← انتشار."""
    bot, err = _own_bot_or_404(uid, bot_id)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    bot = db.bots.find_one({"_id": bot["_id"]})
    doc = bot.get("pdm")
    if not isinstance(doc, dict):
        return jsonify(error="اول جریان ربات را ذخیره کن، بعد منتشر کن"), 400
    eng = prod_engine(bot_id, bot)
    pipeline = ReleasePipeline(eng)
    with _rt(bot_id).lock:
        out = asyncio.run(pipeline.run(
            doc, note=str(body.get("note") or "")[:200],
            scenarios=_smoke_scenarios(doc)))
    if out.get("status") == "published":
        upd = {"$set": {"engine": "v2", "pdm": doc, "updated": now()}}
        if bot.get("token_enc"):
            upd["$set"]["active"] = True
            try:                                     # وبهوک همیشه به /hook/<id> است
                tg(dec(bot["token_enc"]), "setWebhook",
                   url=f"{BASE_URL}/hook/{bot_id}",
                   secret_token=bot["secret"], drop_pending_updates=True)
            except Exception:                        # noqa: BLE001
                log.exception("setWebhook v2 %s", bot_id)
        db.bots.update_one({"_id": bot["_id"]}, upd)
        out["active"] = bool(bot.get("token_enc"))
        if not bot.get("token_enc"):
            out["hint"] = ("انتشار ثبت شد اما ربات هنوز توکن ندارد؛ "
                           "با افزودن توکن و فعال‌سازی، اجرای تلگرام واقعی شروع می‌شود")
    return jsonify(out)


@app.post("/api/v2/bots/<bot_id>/rollback")
@authed
def api_v2_rollback(uid, bot_id):
    bot, err = _own_bot_or_404(uid, bot_id)
    if err:
        return err
    eng = prod_engine(bot_id, db.bots.find_one({"_id": bot["_id"]}))
    pipeline = ReleasePipeline(eng)
    with _rt(bot_id).lock:
        out = pipeline.rollback(bot_id)
    if out.get("ok") and isinstance(out.get("doc"), dict):
        db.bots.update_one({"_id": bot["_id"]},
                           {"$set": {"pdm": out["doc"], "updated": now()}})
        _sync_test_doc(bot_id, db.bots.find_one({"_id": bot["_id"]}))
    return jsonify(out)


@app.get("/api/v2/bots/<bot_id>/releases")
@authed
def api_v2_releases(uid, bot_id):
    bot, err = _own_bot_or_404(uid, bot_id)
    if err:
        return err
    eng = prod_engine(bot_id, db.bots.find_one({"_id": bot["_id"]}))
    return jsonify(releases=ReleaseStore(eng.store).history(bot_id))


# ═════════════════════════ وب‌هوک ربات‌های نسخهٔ ۲ ═════════════════════════
def hook_v2(bot: dict, bot_id: str, upd: dict):
    """مسیر تولیدی ربات‌های engine=v2 — از همان /hook/<bot_id> محصول.

    fail-soft: هیچ استثنایی به تلگرام نمی‌رود؛ خطا ثبت و شمرده می‌شود.
    """
    try:
        if not rate_ok(f"v2h:{bot_id}", 60, 1):
            return "ok"
        eng = prod_engine(bot_id, bot)
        ev = from_telegram(bot_id, upd)
        with _rt(bot_id).lock:
            asyncio.run(eng.dispatch(ev))
    except Exception:                               # noqa: BLE001
        log.exception("hook_v2 %s", bot_id)
    return "ok"


# ═════════════════════════ ساخت دستی ربات (قبلاً BLOCKED) ═════════════════════════
def _manual_skeleton(name: str) -> dict:
    """اسکلت سالم ۳ بخشی: شروع (با مسیر) + درباره + پاسخ پیش‌فرض."""
    return {
        "name": name, "start": "start", "fallback": "fallback", "commands": {},
        "vars": {}, "globals": {},
        "nodes": {
            "start": {"title": "شروع",
                      "text": f"سلام! به ربات «{name}» خوش آمدی.",
                      "buttons": [[{"text": "درباره ربات", "goto": "about"},
                                   {"text": "راهنما", "goto": "fallback"}]]},
            "about": {"title": "درباره",
                      "text": "این ربات با استودیوی آزادی ساخته شده است.",
                      "buttons": [[{"text": "بازگشت", "goto": "start"}]]},
            "fallback": {"title": "راهنما",
                         "text": "متوجه نشدم؛ از دکمه‌های زیر استفاده کن.",
                         "buttons": [[{"text": "بازگشت", "goto": "start"}]]},
        },
    }


@app.post("/api/bots/new")
@authed
def api_bots_new(uid):
    """ساخت دستی ربات — رایگان، بدون هوش مصنوعی، بدون توکن، با رعایت سقف پلن."""
    from ai import sanitize
    from engine_accept import run_acceptance
    from mother import new_bot_doc
    if db.bots.count_documents({"owner": uid}) >= max_bots(uid):
        return jsonify(error=f"به حداکثر {max_bots(uid)} ربات رسیدی؛ "
                             "یکی را حذف کن یا اشتراکت را ارتقا بده",
                       need_plan=True), 400
    d = request.get_json(silent=True) or {}
    name = str(d.get("name") or "ربات تازه").strip()[:30] or "ربات تازه"
    try:
        cfg = sanitize(_manual_skeleton(name), strict=True,
                       nodes_cap=limits_of(uid)["nodes"])
    except ValueError as e:
        log.exception("manual skeleton invalid")
        return jsonify(error=f"خطای داخلی ساخت اسکلت: {str(e)[:140]}"), 500
    if run_acceptance(cfg):
        return jsonify(error="تست پذیرش اسکلت دستی شکست خورد"), 500
    bot = new_bot_doc(uid, cfg, "ساخت دستی در استودیو (بدون هوش مصنوعی و بدون هزینه)")
    return jsonify(cost=0, bot=public(bot), wallet=wallet_info(uid))


# ═════════════════════════ دستیار قطعی استودیو (قبلاً BLOCKED) ═════════════════════════
@app.post("/api/bots/<bot_id>/assist")
@authed
def api_assist(uid, bot_id):
    """پیش‌نمایش پچ قطعی و رایگان روی کانفیگ فعلی — بدون هیچ فراخوانی LLM.

    فقط «افزودن» (ادغام طرح): هیچ بخش/مسیر/متغیر فعلی حذف یا بازنویسی نمی‌شود.
    """
    from ai import sanitize
    from modules import MODULES
    from planner import is_additive, merge_plan, plan_request
    import spec as specmod
    bot, err = _own_bot_or_404(uid, bot_id)
    if err:
        return err
    req = str((request.get_json(silent=True) or {}).get("request") or "")[:6000]
    if not req.strip():
        return jsonify(error="درخواست خالی است"), 400
    if not is_additive(req):
        return jsonify(mode="none",
                       message="این درخواست از نوع ویرایش/تغییر است؛ در مسیر قطعی "
                               "فقط «افزودن قابلیت» پشتیبانی می‌شود. از ویرایش "
                               "دستی استودیو یا ساخت با AI استفاده کن")
    pr = plan_request(req)
    partial = [i for i, s in (pr.scores or {}).items()
               if 0 < s < 1.0 and i not in pr.ids]
    if not (pr.items and pr.confidence >= 0.35 and not partial
            and getattr(pr, "rest_ratio", 1.0) >= 0.4):
        return jsonify(mode="none",
                       message="روتر قطعی مطمئن نیست چه قابلیتی می‌خواهی؛ "
                               "درخواست را مشخص‌تر بنویس یا از ویرایش دستی استفاده کن")
    sp = specmod.spec_from_plan(pr)
    pv = specmod.preview_spec(sp)
    try:
        _thinking, merged, _ideas = merge_plan(bot["config"], pr)
        sanitize(merged, strict=False)
    except Exception as e:                           # noqa: BLE001
        return jsonify(mode="none",
                       message=f"ادغام قطعی ممکن نشد: {str(e)[:140]}")
    new_ids = [nid for nid in merged["nodes"] if nid not in bot["config"]["nodes"]]
    cards = [{"text": f"✔ {MODULES[i].fa} — افزوده می‌شود (ماژول آماده و تست‌شده)"}
             for i, _p in pr.items]
    cards.append({"text": "دکمه‌های تازه خودکار به منوی شروع اضافه می‌شوند و هیچ "
                          "بخش، دکمه یا مسیر فعلی تغییر نمی‌کند"})
    cards += [{"text": f"🟡 {l.get('want', '')}: {l.get('why', '')}"}
              for l in pv.get("engine_limit", [])]
    return jsonify(mode="spec", free=True, spec=sp, preview=cards,
                   count=len(merged["nodes"]), new_nodes=new_ids)


@app.post("/api/bots/<bot_id>/assist/apply")
@authed
def api_assist_apply(uid, bot_id):
    """اعمال Spec اعتبارسنجی‌شده + ثبت نسخهٔ برگشت — همان قرارداد ذخیرهٔ دستی."""
    from ai import lint, sanitize
    from planner import PlanResult, merge_plan
    import spec as specmod
    from modules import MODULES
    bot, err = _own_bot_or_404(uid, bot_id)
    if err:
        return err
    d = request.get_json(silent=True) or {}
    try:
        sp = specmod.validate_spec(d.get("spec"), expected_intent="create")
        items, name, emoji, payments = specmod.spec_to_plan(sp)
        pr = PlanResult()
        pr.items, pr.name, pr.emoji, pr.payments = items, name, emoji, payments
        pr.confidence = 1.0
        _thinking, merged, _ideas = merge_plan(bot["config"], pr)
        cfg = sanitize(merged, strict=False)
    except Exception as e:                                     # noqa: BLE001
        return jsonify(error=f"قابلیت یا پارامتر نامعتبر: {str(e)[:160]}"), 400
    issues = [x for x in lint(cfg)
              if not x.startswith("variables that are read but never set")]
    if issues:
        return jsonify(error="کانفیگ حاصل معتبر نیست: " + issues[0][:160]), 500
    new_ids = [nid for nid in cfg["nodes"] if nid not in bot["config"]["nodes"]]
    upd = {"$set": {"config": cfg, "name": cfg["name"], "thinking": "",
                    "updated": now()},
           "$push": {"versions": {"$each": [bot["config"]],
                                  "$slice": -(10 + perks_of(uid)["ver"])}}}
    db.bots.update_one({"_id": bot["_id"]}, upd)
    from engine import sync_commands
    bot = db.bots.find_one({"_id": bot["_id"]})
    try:
        sync_commands(bot, cfg)
    except Exception:                               # noqa: BLE001
        log.exception("sync after assist apply")
    cards = []
    for mid, _p in items:
        mod = MODULES.get(mid)
        cards.append({"text": f"✔ {(mod.fa if mod else mid)} افزوده شد"})
    cards.append({"text": f"{len(new_ids)} بخش تازه ساخته شد؛ نسخهٔ برگشت ثبت شد "
                          "(از «واگرد» قابل بازگشت است)"})
    return jsonify(cards=cards, new_nodes=new_ids, bot=public(bot))
