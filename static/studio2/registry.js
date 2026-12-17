/* ═══════════════════════════════════════════════════════════════════
   registry.js — رجیستری قراردادی استودیو (منبع یگانه پالت اجزا)
   مطابق قرارداد Node نسخه ۱ (NC-1، بخش ۴ سند فاز ۲):
   هر نوع نود: id، version، title، desc، category، ports (خروجی‌ها)،
   settings_schema (فرم خودکار)، prerequisites، errors، compat، execution.
   برچسب‌های فارسی رویدادها/عملیات/دکمه‌ها از /api/caps واقعی گرفته می‌شود؛
   تصویر داخلی (SNAPSHOT) فقط در حالت نمونه‌اولیه (بدون سرور) به کار می‌رود.
═══════════════════════════════════════════════════════════════════ */
"use strict";

/* ─────────── آیکون‌ها (SVG درون‌خطی، یکدست ۱٫۸px) ─────────── */
const STIC = {
  message: '<path d="M4 6a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3v7a3 3 0 0 1-3 3H9l-4 4v-4H7a3 3 0 0 1-3-3z"/>',
  image:   '<rect x="3.5" y="5" width="17" height="14" rx="2.5"/><circle cx="9" cy="10" r="1.6"/><path d="m4 17 5-4.5 4 3.5 3-2.5 4 3.5"/>',
  form:    '<rect x="4" y="3.5" width="16" height="17" rx="2.5"/><path d="M8 8h8M8 12h8M8 16h4"/>',
  ask:     '<path d="M4.5 6a3 3 0 0 1 3-3h9a3 3 0 0 1 3 3v7a3 3 0 0 1-3 3H10l-4.5 4v-4h1a3 3 0 0 1-2-3z"/><circle cx="9.5" cy="9.5" r=".8" fill="currentColor" stroke="none"/><circle cx="12.5" cy="9.5" r=".8" fill="currentColor" stroke="none"/><circle cx="15.5" cy="9.5" r=".8" fill="currentColor" stroke="none"/>',
  ai:      '<path d="M12 3l1.8 4.6L18.5 9l-4.7 1.4L12 15l-1.8-4.6L5.5 9l4.7-1.4z"/><path d="M18 15.5l.9 2.3 2.3.9-2.3.9-.9 2.3-.9-2.3-2.3-.9 2.3-.9z"/>',
  router:  '<path d="M6 4v6c0 2 1.5 3 3.5 3h9"/><path d="M6 20v-6c0-2 1.5-3 3.5-3"/><path d="M4 4h4M4 20h4M15 10l3 3-3 3M18 13h-6"/>',
  wait:    '<circle cx="12" cy="12" r="8.2"/><path d="M12 7.5V12l3 2.2"/>',
  loop:    '<path d="M17 3.5 20.5 7 17 10.5"/><path d="M3.5 12V9.5A2.5 2.5 0 0 1 6 7h14.5"/><path d="M7 20.5 3.5 17 7 13.5"/><path d="M20.5 12v2.5a2.5 2.5 0 0 1-2.5 2.5H3.5"/>',
  call:    '<rect x="3.5" y="8" width="11" height="8" rx="2"/><path d="M14.5 11h4l3-2.5v7L18.5 13h-4"/>',
  ret:     '<rect x="9.5" y="8" width="11" height="8" rx="2"/><path d="M9.5 11h-4l-3-2.5v7L5.5 13h4"/>',
  gate:    '<path d="M12 3.2 19 6v5c0 4.6-3 7.9-7 9.8-4-1.9-7-5.2-7-9.8V6z"/><path d="m9 12 2.2 2.2L15.5 10"/>',
  data:    '<ellipse cx="12" cy="5.5" rx="7.5" ry="2.8"/><path d="M4.5 5.5v6c0 1.6 3.3 2.8 7.5 2.8s7.5-1.2 7.5-2.8v-6"/><path d="M4.5 11.5v6c0 1.6 3.3 2.8 7.5 2.8s7.5-1.2 7.5-2.8v-6"/>',
  web:     '<circle cx="12" cy="12" r="8.2"/><path d="M3.5 12h17M12 3.8c2.6 2.3 3.9 5 3.9 8.2s-1.3 5.9-3.9 8.2c-2.6-2.3-3.9-5-3.9-8.2s1.3-5.9 3.9-8.2z"/>',
  pay:     '<path d="m12 3.6 2.6 5.3 5.9.9-4.3 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8L3.5 9.8l5.9-.9z"/>',
  user:    '<circle cx="12" cy="8" r="3.6"/><path d="M5 20c.8-3.6 3.6-5.4 7-5.4s6.2 1.8 7 5.4"/>',
  users:   '<circle cx="9" cy="8.5" r="3.1"/><path d="M3.5 19c.6-3 2.9-4.6 5.5-4.6s4.9 1.6 5.5 4.6"/><circle cx="16.5" cy="9.5" r="2.4"/><path d="M15.8 14.6c2.5.1 4.3 1.5 4.9 4"/>',
  gear:    '<circle cx="12" cy="12" r="3"/><path d="M12 3.8v2.4m0 11.6v2.4M4.3 12h2.4m10.6 0h2.4M6.3 6.3l1.7 1.7m8 8 1.7 1.7m0-11.4-1.7 1.7m-8 8-1.7 1.7"/>',
  play:    '<path d="M8 5.5v13l10-6.5z"/>',
  start:   '<path d="M8 5.5v13l10-6.5z"/>',
  cmd:     '<path d="M9 9 4 4m0 0v3.5M4 4h3.5M15 9l5-5m0 0v3.5M20 4h-3.5M9 15l-5 5m0 0v-3.5M4 20h3.5M15 15l5 5m0 0v-3.5M20 20h-3.5"/>',
  word:    '<path d="M5 9h14M5 15h14M10 4l-1.5 16M15.5 4 14 20"/>',
  timer:   '<circle cx="12" cy="13" r="7.5"/><path d="M12 9.5V13l2.5 1.8M9.5 2.5h5"/>',
  search:  '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-3.8-3.8"/>',
  undo:    '<path d="M8.5 8H15a5.5 5.5 0 1 1 0 11h-3"/><path d="M11.5 4.5 8 8l3.5 3.5"/>',
  redo:    '<path d="M15.5 8H9a5.5 5.5 0 1 0 0 11h3"/><path d="M12.5 4.5 16 8l-3.5 3.5"/>',
  trash:   '<path d="M5 7h14M9.5 7V4.8A1.3 1.3 0 0 1 10.8 3.5h2.4A1.3 1.3 0 0 1 14.5 4.8V7m3.5 0-1 12.2a2 2 0 0 1-2 1.8H9a2 2 0 0 1-2-1.8L6 7M10 11v5m4-5v5"/>',
  copy:    '<rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M5 15.5h-.5A2 2 0 0 1 2.5 13.5v-8a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2V6"/>',
  save:    '<path d="M5 3.5h11l3.5 3.5v13a.7.7 0 0 1-.7.7H5a.7.7 0 0 1-.7-.7V4.2A.7.7 0 0 1 5 3.5z"/><path d="M8 3.5V8h7V3.5M8 20.5v-6h8v6"/>',
  down:    '<path d="M12 4v11m0 0 4-4m-4 4-4-4M4.5 19.5h15"/>',
  up:      '<path d="M12 19V8m0 0 4 4m-4-4-4 4M4.5 4.5h15"/>',
  rocket:  '<path d="M12 15.5c4.6-3.3 6.9-7 6.9-10.4-3.4 0-7.1 2.3-10.4 6.9M12 15.5 8.5 12m3.5 3.5-1.8 4-2.2-2.2-2.2-2.2 4-1.8"/><circle cx="8" cy="16" r="2.8"/><path d="M5.5 11.5 4 10m11.5 6.5L17 18M13 5l-1.5-1.5"/>',
  sun:     '<circle cx="12" cy="12" r="4"/><path d="M12 2.5V5m0 14v2.5M4.9 4.9l1.8 1.8m10.6 10.6 1.8 1.8M2.5 12H5m14 0h2.5M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8"/>',
  moon:    '<path d="M20 13.5A8 8 0 1 1 10.5 4 6.5 6.5 0 0 0 20 13.5z"/>',
  x:       '<path d="m6 6 12 12M18 6 6 18"/>',
  chev:    '<path d="m9 6 6 6-6 6"/>',
  check:   '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  alert:   '<path d="M12 4 2.8 19.5h18.4z"/><path d="M12 10v4m0 2.8v.2"/>',
  info:    '<circle cx="12" cy="12" r="8.2"/><path d="M12 11v5m0-8v.2"/>',
  bug:     '<circle cx="12" cy="13" r="5"/><path d="M12 8V5.5m-4 1L10 9m6-2.5L14 9M7 13H4m16 0h-3M8 17l-2.5 2M16 17l2.5 2M12 8v10"/>',
  step:    '<path d="M6 5v14m6-14v14M18 8.5l4 3.5-4 3.5z" transform="scale(-1,1) translate(-24,0)"/>',
  stop:    '<rect x="6" y="6" width="12" height="12" rx="2"/>',
  zin:     '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-3.8-3.8M8.5 11h5M11 8.5v5"/>',
  zout:    '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-3.8-3.8M8.5 11h5"/>',
  fit:     '<path d="M4 9V6a2 2 0 0 1 2-2h3m6 0h3a2 2 0 0 1 2 2v3m0 6v3a2 2 0 0 1-2 2h-3m-6 0H6a2 2 0 0 1-2-2v-3"/><circle cx="12" cy="12" r="2.6"/>',
  note:    '<path d="M4 5.5A1.5 1.5 0 0 1 5.5 4h13A1.5 1.5 0 0 1 20 5.5V13a8.2 8.2 0 0 1-8 8.1 8.2 8.2 0 0 1-8-8.1z"/>',
  board:   '<path d="M5 20V10m7 10V4m7 16v-7"/>',
  list:    '<path d="M8.5 6.5H20M8.5 12H20M8.5 17.5H20M4 6.5h.01M4 12h.01M4 17.5h.01"/>',
  box:     '<path d="M4 7.5 12 4l8 3.5v9L12 20l-8-3.5z"/><path d="M4 7.5 12 11l8-3.5M12 11v9"/>',
  vars:    '<path d="m8 5-4.5 7L8 19m8-14 4.5 7L16 19"/>',
  star:    '<path d="m12 3.6 2.6 5.3 5.9.9-4.3 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8L3.5 9.8l5.9-.9z"/>',
  ticket:  '<path d="M4 8.5A1.5 1.5 0 0 1 5.5 7h13A1.5 1.5 0 0 1 20 8.5v2a2 2 0 0 0 0 3v2a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 15.5v-2a2 2 0 0 0 0-3z"/><path d="M13 7v10" stroke-dasharray="2.5 2.5"/>',
  desk:    '<rect x="3.5" y="5" width="17" height="9" rx="1.5"/><path d="M2 19.5h20M9.5 14v5.5m5-5.5v5.5"/>',
  plus:    '<path d="M12 5v14M5 12h14"/>',
  eye:     '<path d="M2.5 12S6 5.8 12 5.8 21.5 12 21.5 12 18 18.2 12 18.2 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
  game:    '<rect x="3" y="7.5" width="18" height="9.5" rx="4.5"/><path d="M8 10.5v3.5M6.2 12.2h3.6m4.7.3h.01M16.8 14h.01"/>',
  share:   '<circle cx="6" cy="12" r="2.5"/><circle cx="17.5" cy="6" r="2.5"/><circle cx="17.5" cy="18" r="2.5"/><path d="m8.3 10.8 7-3.6m-7 5.6 7 3.6"/>',
  link:    '<path d="M10 14a3.5 3.5 0 0 0 5 0l3-3a3.5 3.5 0 0 0-5-5l-1.5 1.5M14 10a3.5 3.5 0 0 0-5 0l-3 3a3.5 3.5 0 0 0 5 5L12.5 16.5"/>',
  file:    '<path d="M6 3.5h8L19 8.5v12a.5.5 0 0 1-.5.5h-12a.5.5 0 0 1-.5-.5v-17a.5.5 0 0 1 .5-.5z"/><path d="M13.5 3.5v5.5H19"/>',
  grip:    '<path d="M9 6h.01M15 6h.01M9 12h.01M15 12h.01M9 18h.01M15 18h.01"/>',
  bot:     '<rect x="4.5" y="8" width="15" height="10.5" rx="3"/><path d="M12 8V4.8"/><circle cx="12" cy="3.8" r="1.1"/><circle cx="9" cy="13" r="1.3" fill="currentColor" stroke="none"/><circle cx="15" cy="13" r="1.3" fill="currentColor" stroke="none"/>',
  back:    '<path d="M15.5 5 8.5 12l7 7"/>',
  menu:    '<path d="M4 6.5h16M4 12h16M4 17.5h10"/>',
  layers:  '<path d="m12 3.5 8.5 4.5L12 12.5 3.5 8z"/><path d="m3.5 12.5 8.5 4.5 8.5-4.5M3.5 16.5 12 21l8.5-4.5"/>',
  send:    '<path d="M4 11.5 20 4l-7.5 16-2-6.5z"/>',
};

/* ─────────── تصویر داخلی رجیستری — همان caps.py واقعی (BUILD 4.2.0) ─────────── */
const SNAPSHOT = {
  build: "4.2.0",
  events: [
    {k:"start", fa:"شروع ربات (/start)", hint:"اولین برخورد کاربر با ربات", scopes:["pv"]},
    {k:"command", fa:"دستور سفارشی", hint:"مثل /help — دستورها را در تنظیمات ربات می‌سازی", scopes:["pv"]},
    {k:"text", fa:"پیام ناشناخته", hint:"وقتی کاربر پیامی داد که جایی از جریان منتظرش نبود", scopes:["pv"]},
    {k:"button", fa:"کلیک روی دکمه", hint:"هر دکمه می‌تواند کار خودش را داشته باشد", scopes:["pv","group"]},
    {k:"form", fa:"پر شدن فرم", hint:"پاسخ‌ها در متغیر و جدول ذخیره می‌شوند", scopes:["pv"]},
    {k:"join", fa:"عضو جدید گروه", hint:"خوش‌آمد، کپچا و قفل ورود", scopes:["group"]},
    {k:"leave", fa:"ترک گروه", hint:"پیام خروج و پاک‌سازی", scopes:["group"]},
    {k:"channel_post", fa:"پست جدید کانال", hint:"کپی، دکمه یا یادداشت روی پست کانال", scopes:["channel"]},
    {k:"pin", fa:"سنجاق شدن پیام", hint:"اعلام پیام سنجاق‌شده", scopes:["group"]},
    {k:"pay", fa:"پرداخت موفق با ستاره", hint:"بعد از پرداختِ موفق، پاداش یا دسترسی بده", scopes:["pv"]},
    {k:"timer", fa:"رسیدن زمان یادآور", hint:"با عملیات «یادآوری» ساخته می‌شود", scopes:["pv"]},
    {k:"word", fa:"واژه ماشه در گروه", hint:"ماشه‌های گروه: پاسخ، امتیاز و بازی", scopes:["group"]},
    {k:"bot_added", fa:"افزوده شدن ربات به گروه", hint:"خودت خبردار می‌شوی", scopes:["group","channel"]},
    {k:"reaction", fa:"واکنش به پیام", hint:"ایموجی ماشه؛ پاسخ و امتیاز", scopes:["group"]},
    {k:"mention", fa:"منشن شدن ربات", hint:"عامل هوشمند جواب می‌دهد", scopes:["group"]},
    {k:"inline_query", fa:"جستجوی اینلاین", hint:"پاسخ از جدول داده", scopes:["pv"]},
    {k:"webhook", fa:"رسیدن وب‌هوک بیرونی", hint:"رخداد سایت/اپ در جدول ذخیره می‌شود", scopes:["pv"]},
  ],
  if: [
    {k:"==", fa:"برابر بود با"}, {k:"!=", fa:"برابر نبود با"},
    {k:">", fa:"بیشتر بود از"}, {k:">=", fa:"بیشتر یا مساوی بود با"},
    {k:"<", fa:"کمتر بود از"}, {k:"<=", fa:"کمتر یا مساوی بود با"},
    {k:"contains", fa:"شامل این متن بود"}, {k:"empty", fa:"هنوز پر نشده بود"},
    {k:"filled", fa:"پر شده بود"}, {k:"sub", fa:"اشتراک دوره‌اش فعال بود", hint:"اگر پلن را خالی بگذاری هر اشتراکی قبول است"},
  ],
  btns: [
    {k:"goto", fa:"رفتن به یک بخش"}, {k:"channel", fa:"کانال یا گروه تلگرام"},
    {k:"url", fa:"لینک وب"}, {k:"alert", fa:"پیام پاپ‌آپ"},
    {k:"copy", fa:"کپی کردن متن"}, {k:"share", fa:"اشتراک‌گذاری با لینک دعوت"},
    {k:"pay", fa:"پرداخت با ستاره"}, {k:"app", fa:"باز کردن مینی‌اپ"},
    {k:"contact", fa:"درخواست شماره تماس"}, {k:"location", fa:"درخواست موقعیت"},
    {k:"inline", fa:"جستجوی اینلاین"},
  ],
  games: [
    {k:"quiz", fa:"کوییز"}, {k:"memory", fa:"حافظه"}, {k:"tap", fa:"لمس سریع"},
    {k:"wheel", fa:"گردونه"}, {k:"word", fa:"حدس کلمه"}, {k:"xo", fa:"دوئل XO"},
    {k:"typing", fa:"سرعت تایپ"}, {k:"math", fa:"ریاضی سریع"}, {k:"puzzle", fa:"پازل اعداد"},
  ],
};

/* متغیرهای توکار (۲۲ مورد کد فعلی + invite_link و invites که فاز ۲ ترمیمشان می‌کند) */
const ST_BUILTINS = ["name","first_name","last_name","full_name","username","id","lang","premium","is_owner","is_admin",
  "bot_name","bot_username","text","param","ticket_no","visits","refs","ref_link","invite_link","invites","date","time","hour","weekday"];

/* سقف‌های قراردادی (جدول ۱۹ سند فاز ۲ + سقف‌های v1) */
const ST_LIMITS = {
  nodes: {free: 200, premium: 400, pro: 800},        // سقف نود کل پروژه
  buttons: [6, 3],                                    // حداکثر ۶ ردیف × ۳ دکمه
  route: 5,                                           // حداکثر ۵ پورت خودکار هر نود
  ops: 6,                                             // حداکثر ۶ عملیات ورودی/پورت
  fields: 10,                                         // حداکثر سؤال فرم
  vars: 40, globals: 20, tables: 6,
  cond_depth: 3, cond_list: 6,
  loops: 50, subflow_depth: 3,
  hops: 20, run_ops: 60, tg_calls: 30, run_ms: 10000,
  stars: 10000, reminders: 43200,
};

/* ─────────── عملیات (جدول ۸ سند فاز ۲: v2 ← v1 + کلاس idempotency) ─────────── */
const ST_OPS = {
  set:     {v2:"var.set",   fa:"یک اطلاعات را ذخیره کن", args:["var","value"], cls:"pure"},
  add:     {v2:"var.add",   fa:"امتیاز یا سکه اضافه/کم کن", hint:"عدد بده یا بازه مثل 5-10", args:["var","value"], cls:"natural"},
  clear:   {v2:"var.clear", fa:"یک اطلاعات را پاک کن", args:["var"], cls:"pure"},
  random:  {v2:"var.random",fa:"عدد تصادفی بساز", hint:"مثل 1-6", args:["var","value"], cls:"natural"},
  pick:    {v2:"var.pick",  fa:"یکی از چند گزینه را تصادفی انتخاب کن", hint:"گزینه‌ها با | جدا می‌شوند", args:["var","value"], cls:"natural"},
  dice:    {v2:"game.dice", fa:"تاس بینداز", args:["var","emoji"], cls:"natural"},
  calc:    {v2:"var.calc",  fa:"یک عبارت حسابی را حساب کن", hint:"مثل {price} * {qty} یا (5+3)*2", args:["var","value"], cls:"pure"},
  notify:  {v2:"notify.staff", fa:"به من خبر بده", args:["value"], cls:"natural"},
  remind:  {v2:"schedule.remind", fa:"یادآوری زمان‌دار بساز", args:["minutes","value","goto"], cls:"keyed"},
  db_add:  {v2:"table.insert", fa:"یک ردیف به لیست اضافه کن", args:["table","data"], cls:"natural"},
  db_get:  {v2:"table.get", fa:"از لیست بخوان", args:["table","var"], cls:"pure"},
  db_set:  {v2:"table.update", fa:"یک ردیف لیست را ویرایش کن", args:["table","data"], cls:"natural"},
  db_inc:  {v2:"table.inc", fa:"یک عدد در لیست زیاد کن", args:["table","var","value"], cls:"atomic"},
  db_del:  {v2:"table.remove", fa:"از لیست حذف کن", args:["table"], cls:"natural"},
  db_search:{v2:"table.search", fa:"در لیست جستجو کن", args:["table","query","fields"], cls:"pure", compat:"pdm2"},
  fetch:   {v2:"http.request", fa:"از یک سایت عدد یا متن بگیر", args:["url","var"], cls:"keyed"},
  game_play:{v2:"game.play", fa:"یک بازی را شروع کن", hint:"بازی‌های مرکز بازی", args:["game"], cls:"natural"},
  disc:    {v2:"commerce.disc", fa:"کد تخفیف را بررسی و اعمال کن", hint:"بعدش: {code_off} قیمت پس از تخفیف، {code_save} سود، {code_err} دلیل رد", args:["var","price"], cls:"atomic"},
  sub_add: {v2:"sub.grant", fa:"اشتراک دورهٔ کاربر را فعال/تمدید کن", hint:"پلن مثل vip؛ بعدش شرط «اشتراک فعال بود» کار می‌کند", args:["plan","days","var"], cls:"keyed"},
  sub_del: {v2:"sub.revoke", fa:"اشتراک دورهٔ کاربر را لغو کن", args:["plan"], cls:"pure"},
  cset:    {v2:"chat.set", fa:"اطلاعات چت را ذخیره کن (دامنهٔ چت)", args:["var","value"], cls:"natural", compat:"pdm2"},
  cadd:    {v2:"chat.add", fa:"عدد چت را زیاد کن", args:["var","value"], cls:"natural", compat:"pdm2"},
  cclear:  {v2:"chat.clear", fa:"اطلاعات چت را پاک کن", args:["var"], cls:"pure", compat:"pdm2"},
};

/* ─────────── انواع نود — قرارداد NC-1 ───────────
   هر نوع: id, version, title, desc, cat, icon, color,
            ports: {auto:bool, user:bool, next:label|false, implicit:[...]},
            schema: [فیلدهای فرم خودکار],
            defaults: مقدار پیش‌فرض تنظیمات/پورت‌ها,
            v1: {keys: نگاشت مستقیم, needs_text: آیا v1 متن می‌خواهد, block: غیرقابل ذخیره در v1} */
const ST_NODE_TYPES = {
  "ui.message": {
    id:"ui.message", version:"1.0.0", cat:"ui", icon:"message", color:"#4da3ff",
    title:"پیام", desc:"ارسال متن، تصویر و دکمه به کاربر",
    ports:{auto:true, user:true, next:false, implicit:["on_error"]},
    schema:[
      {k:"text", label:"متن پیام", type:"textarea", req:true, max:3500,
       help:"می‌توانی از متغیرها با شکل {نام} استفاده کنی؛ مثل «سلام {name}»"},
      {k:"photo", label:"نشانی تصویر (اختیاری)", type:"url", help:"لینک مستقیم تصویر با https"},
      {k:"media", label:"رسانه از کتابخانه (اختیاری)", type:"media", max:64,
       help:"رسانه را از کتابخانهٔ خودت انتخاب کن؛ متن پیام به‌عنوان توضیحِ زیر آن فرستاده می‌شود"},
      {k:"board", label:"پیوست جدول برترین‌ها (اختیاری)", type:"board"},
      {k:"list",  label:"پیوست فهرست داده (اختیاری)", type:"listattach"},
    ],
    v1:{keys:["title","text","photo","media","board","list","alt"]},
  },
  "flow.form": {
    id:"flow.form", version:"1.0.0", cat:"flow", icon:"form", color:"#7c5cff",
    title:"فرم چندسؤالی", desc:"چند سؤال پشت‌سرهم؛ پاسخ‌ها در متغیر ذخیره می‌شوند",
    ports:{auto:false, user:false, next:"پس از تکمیل فرم", implicit:["on_submit","on_error"]},
    schema:[
      {k:"text", label:"متن پیش از فرم", type:"textarea", req:true, max:3500, help:"این پیام پیش از سؤال اول ارسال می‌شود"},
      {k:"fields", label:"سؤال‌های فرم", type:"fields", req:true,
       help:"برای هر سؤال مشخص کن پاسخ در کدام متغیر ذخیره شود"},
      {k:"done", label:"پیام پایان (اختیاری)", type:"textarea", max:3500, help:"پس از تکمیل فرم ارسال می‌شود؛ خالی = بدون پیام"},
      {k:"silent", label:"بدون صدای اعلان", type:"bool", def:false, help:"پیام‌های فرم بی‌صدا ارسال شوند"},
    ],
    v1:{keys:["title","text","fields","save","types","skip","silent","done","done_media","next"]},
  },
  "flow.ask": {
    id:"flow.ask", version:"1.0.0", cat:"flow", icon:"ask", color:"#e58a3a",
    title:"پرسش آزاد", desc:"منتظر پیام بعدی کاربر بمان و در متغیر ذخیره کن",
    ports:{auto:false, user:false, next:"پس از پاسخ کاربر", implicit:["on_submit","on_error"]},
    schema:[
      {k:"text", label:"متن پرسش", type:"textarea", req:true, max:3500},
      {k:"save", label:"ذخیرهٔ پاسخ در متغیر (اختیاری)", type:"var", help:"خالی = فقط خواندن و ادامه"},
      {k:"done", label:"پیام پایان (اختیاری)", type:"textarea", max:3500},
      {k:"ticket", label:"حالت تیکت پشتیبانی", type:"bool", def:false,
       help:"پاسخ کاربر به کارکنان میز پشتیبانی می‌رسد و پاسخ آن‌ها به کاربر"},
      {k:"tag", label:"برچسب تیکت", type:"text", max:30, show_if:"ticket", help:"مثل «فروش»"},
    ],
    v1:{keys:["title","text","ask","save","done","done_media","next","ticket","tag"]},
  },
  "flow.router": {
    id:"flow.router", version:"1.0.0", cat:"flow", icon:"router", color:"#e5b356",
    title:"مسیر شرطی", desc:"بدون پیام، بر اساس شرط شاخه می‌زند",
    ports:{auto:true, user:false, next:false, implicit:["on_error"]},
    schema:[
      {k:"text", label:"متن هنگام عدم تطبیق هیچ شرطی", type:"textarea", max:3500,
       def:"گزینه‌ای برای شما پیدا نشد؛ دوباره تلاش کنید.", help:"موتور فعلی برای هر بخش متنی لازم دارد"},
    ],
    v1:{keys:["title","text","route"], needs_text:true},
  },
  "flow.wait": {
    id:"flow.wait", version:"1.0.0", cat:"flow", icon:"wait", color:"#5fa8d3",
    title:"انتظار", desc:"توقف جریان تا رویداد یا انقضا",
    ports:{auto:false, user:false, next:"پس از رویداد", implicit:["on_resume","on_timeout","on_error"]},
    schema:[
      {k:"pattern", label:"الگوی انتظار (اختیاری)", type:"text", max:120, help:"فقط پیام منطبق با این الگو جریان را ادامه می‌دهد"},
      {k:"timeout", label:"انقضا (دقیقه)", type:"number", def:60, min:1, max:43200},
    ],
    compat:"pdm2", v1:{block:"این نود در موتور نسخهٔ فعلی (v1) وجود ندارد؛ پس از ارتقای موتور (فاز ۴B) قابل ذخیره است. در محیط نمونه‌اولیه اجرا می‌شود."},
  },
  "flow.loop": {
    id:"flow.loop", version:"1.0.0", cat:"flow", icon:"loop", color:"#3ecf8e",
    title:"حلقهٔ محدود", desc:"تکرار کراندار با شرط توقف",
    ports:{auto:false, user:false, next:"پایان حلقه", implicit:["on_error"]},
    schema:[
      {k:"max_iter", label:"حداکثر تکرار", type:"number", def:5, min:1, max:50},
      {k:"break_when", label:"توقف وقتی… (اختیاری)", type:"condition"},
    ],
    compat:"pdm2", v1:{block:"حلقه در موتور نسخهٔ فعلی وجود ندارد (فاز ۴B). در محیط نمونه‌اولیه اجرا می‌شود."},
  },
  "flow.call": {
    id:"flow.call", version:"1.0.0", cat:"flow", icon:"call", color:"#9b6bd3",
    title:"فراخوانی زیرجریان", desc:"اجرای یک جریان دیگر و بازگشت",
    ports:{auto:false, user:false, next:"پس از بازگشت", implicit:["on_error"]},
    schema:[
      {k:"text", label:"متن هنگام عدم تطبیق (سازگاری v1)", type:"textarea", max:3500, def:"…"},
      {k:"call", label:"جریان مقصد", type:"workflow"},
      {k:"args", label:"آرگومان‌ها (اختیاری)", type:"text", max:200, help:"مثل: item=قهوه,qty=2"},
    ],
    compat:"pdm2", v1:{block:"زیرجریان در موتور نسخهٔ فعلی وجود ندارد (فاز ۴B). در محیط نمونه‌اولیه اجرا می‌شود."},
  },
  "flow.return": {
    id:"flow.return", version:"1.0.0", cat:"flow", icon:"ret", color:"#9b6bd3",
    title:"بازگشت از زیرجریان", desc:"پایان زیرجریان و بازگشت به جریان والد",
    ports:{auto:false, user:false, next:false, implicit:[]},
    schema:[{k:"value", label:"مقدار بازگشتی (اختیاری)", type:"text", max:200, help:"در {run.result} قابل خواندن است"}],
    compat:"pdm2", v1:{block:"بازگشت در موتور نسخهٔ فعلی وجود ندارد (فاز ۴B). در محیط نمونه‌اولیه اجرا می‌شود."},
  },
  "ai.chat": {
    id:"ai.chat", version:"1.0.0", cat:"ai", icon:"ai", color:"#d35fb7",
    title:"گفتگوی هوشمند", desc:"دستیار هوش مصنوعی با دانش خودتان",
    ports:{auto:false, user:true, next:false, implicit:["on_error"]},
    schema:[
      {k:"text", label:"متن معرفی (اختیاری)", type:"textarea", max:3500, help:"نخستین پیامِ پیش از گفتگو"},
      {k:"ai_prompt", label:"دستورالعمل دستیار", type:"textarea", req:true, max:1500,
       help:"نقش و قواعد پاسخ؛ مثل «تو کارشناس قهوه هستی و کوتاه جواب می‌دهی»"},
      {k:"ai_daily", label:"سقف گفتگوی روزانه (اختیاری)", type:"number", def:15, min:1, max:200},
      {k:"ai_memory", label:"حافظهٔ گفتگو (تعداد نوبت)", type:"number", def:3, min:0, max:12},
      {k:"ai_tools", label:"ابزار جستجو در جداول (اختیاری)", type:"tables", max:3,
       help:"عامل می‌تواند در این جدول‌های ربات جستجو کند و پاسخ را بر پایهٔ دانش بدهد"},
    ],
    v1:{keys:["title","text","ai"]},
  },
  "game.launch": {
    id:"game.launch", version:"1.0.0", cat:"game", icon:"game", color:"#e58a3a",
    title:"شروع بازی", desc:"راه‌اندازی یکی از ۹ بازی مرکز بازی",
    ports:{auto:false, user:true, next:false, implicit:["on_error"]},
    schema:[
      {k:"text", label:"متن معرفی بازی", type:"textarea", req:true, max:3500, def:"بازی شروع شد! 🎮"},
      {k:"game", label:"بازی", type:"select", req:true, options:[], src:"games"},
    ],
    v1:{keys:["title","text","do"], needs_do_game:true},
  },
  "gate.join": {
    id:"gate.join", version:"1.0.0", cat:"gate", icon:"gate", color:"#46b39d",
    title:"گیت عضویت", desc:"ادامه فقط پس از عضویت در کانال‌ها",
    ports:{auto:true, user:true, next:false, implicit:["on_error"]},
    schema:[
      {k:"text", label:"متن درخواست عضویت", type:"textarea", req:true, max:3500,
       def:"برای ادامه، اول عضو کانال شو:", help:"دکمهٔ بررسی عضویت خودکار اضافه می‌شود"},
      {k:"join_channels", label:"کانال‌ها", type:"channels", req:true, help:"تا ۳ کانال عمومی؛ مثل @channel"},
    ],
    v1:{keys:["title","text","join"]},
  },
  "data.op": {
    id:"data.op", version:"1.0.0", cat:"data", icon:"data", color:"#3ecf8e",
    title:"عملیات داده", desc:"ذخیره، محاسبه و کار با لیست‌ها بدون پیام",
    ports:{auto:true, user:false, next:false, implicit:["on_error"]},
    schema:[
      {k:"text", label:"متن هنگام عدم تطبیق (سازگاری v1)", type:"textarea", max:3500, def:"انجام شد."},
      {k:"ops", label:"عملیات", type:"ops", req:true, help:"به‌ترتیب اجرا می‌شوند"},
    ],
    v1:{keys:["title","text","do","route"], needs_text:true},
  },
  "integ.call": {
    id:"integ.call", version:"1.0.0", cat:"integration", icon:"web", color:"#4da3ff",
    title:"درخواست وب", desc:"فراخوانی یک نشانی اینترنتی و برداشت نتیجه",
    ports:{auto:false, user:false, next:"پس از نتیجه", implicit:["on_result","on_error"]},
    schema:[
      {k:"text", label:"متن هنگام خطا (سازگاری v1)", type:"textarea", max:3500, def:"خطا در دریافت اطلاعات."},
      {k:"url", label:"نشانی درخواست (https)", type:"url", req:true},
      {k:"pick", label:"مسیر نتیجه در پاسخ (اختیاری)", type:"text", max:120, help:"مثل data.0.price — با نقطه جدا می‌شود"},
      {k:"var", label:"ذخیرهٔ نتیجه در متغیر", type:"var", req:true},
    ],
    v1:{keys:["title","text","do","route"], needs_text:true},
  },
};

/* ─────────── دسته‌های پالت (۹ دسته طبق مصوبهٔ فاز ۳) ─────────── */
const ST_PALETTE = [
  {id:"events", title:"رویدادها", icon:"start", items:[
    {kind:"binding", ev:"start",  title:"شروع ربات", desc:"وقتی کاربر /start بزند یا ربات را باز کند"},
    {kind:"binding", ev:"command",title:"دستور سفارشی", desc:"مثل /help — دستور جدید تعریف کن"},
    {kind:"binding", ev:"text",   title:"پیام ناشناخته", desc:"وقتی پیام کاربر به جایی وصل نبود"},
    {kind:"binding", ev:"word",   title:"واژه ماشه در گروه", desc:"وقتی عضوی واژه‌ای نوشت؛ پاسخ، امتیاز یا بازی"},
    {kind:"binding", ev:"webhook",title:"وب‌هوک بیرونی", desc:"رخداد سایت/سرویس بیرونی", compat:"pdm2"},
    {kind:"binding", ev:"timer",  title:"یادآور زمان‌دار", desc:"با عملیات «یادآوری» ساخته می‌شود"},
  ]},
  {id:"messages", title:"پیام‌ها", icon:"message", items:[
    {kind:"node", type:"ui.message", title:"پیام", desc:"متن، تصویر و دکمه"},
    {kind:"node", type:"ui.message", preset:"photo", title:"پیام با تصویر", desc:"تصویر با متن و دکمه"},
    {kind:"node", type:"ui.message", preset:"menu", title:"پیام منو", desc:"پیام با دکمه‌های منوی چندمسیری"},
    {kind:"node", type:"ui.message", preset:"board", title:"پیام با جدول برترین‌ها", desc:"نمایش رتبه بر اساس یک متغیر"},
    {kind:"node", type:"ui.message", preset:"list",  title:"پیام با فهرست داده", desc:"ردیف‌های یک لیست/جدول"},
    {kind:"node", type:"flow.form", title:"فرم چندسؤالی", desc:"چند سؤال پشت‌سرهم"},
    {kind:"node", type:"flow.ask",  title:"پرسش آزاد", desc:"انتظار برای پیام بعدی کاربر"},
    {kind:"node", type:"ai.chat",   title:"گفتگوی هوشمند", desc:"دستیار هوش مصنوعی"},
  ]},
  {id:"logic", title:"منطق", icon:"router", items:[
    {kind:"node", type:"flow.router", title:"مسیر شرطی", desc:"شاخه‌بندی بر اساس شرط"},
    {kind:"node", type:"flow.wait",  title:"انتظار", desc:"توقف تا رویداد یا انقضا", compat:"pdm2"},
    {kind:"node", type:"flow.loop",  title:"حلقهٔ محدود", desc:"تکرار کراندار", compat:"pdm2"},
    {kind:"node", type:"flow.call",  title:"زیرجریان", desc:"اجرای جریان دیگر و بازگشت", compat:"pdm2"},
    {kind:"node", type:"flow.return",title:"بازگشت", desc:"پایان زیرجریان", compat:"pdm2"},
    {kind:"node", type:"gate.join",  title:"گیت عضویت", desc:"ادامه فقط با عضویت در کانال"},
  ]},
  {id:"data", title:"داده", icon:"data", items:[
    {kind:"node", type:"data.op", preset:"set",  title:"ذخیرهٔ اطلاعات", desc:"یک متغیر را پر کن"},
    {kind:"node", type:"data.op", preset:"add",  title:"امتیاز و سکه", desc:"افزایش/کاهش عددی"},
    {kind:"node", type:"data.op", preset:"db_add", title:"افزودن به لیست", desc:"یک ردیف به جدول داده"},
    {kind:"node", type:"data.op", preset:"db_get", title:"خواندن از لیست", desc:"آخرین ردیف منطبق"},
    {kind:"action", act:"data", title:"متغیرها و جداول", desc:"مدیریت متغیرها، جداول و روابط"},
    {kind:"action", act:"tables", title:"رکوردهای جداول", desc:"مشاهده و ویرایش دادهٔ ثبت‌شده (مثل اکسل)"},
  ]},
  {id:"actions", title:"عملیات", icon:"gear", items:[
    {kind:"node", type:"data.op", preset:"random", title:"عدد تصادفی", desc:"مثل تاس ۱ تا ۶"},
    {kind:"node", type:"data.op", preset:"pick",   title:"انتخاب تصادفی", desc:"یکی از چند گزینه"},
    {kind:"node", type:"data.op", preset:"calc",   title:"محاسبه", desc:"عبارت حسابی با متغیرها"},
    {kind:"node", type:"data.op", preset:"remind", title:"یادآوری", desc:"پیام زمان‌دار برای کاربر"},
    {kind:"node", type:"data.op", preset:"notify", title:"خبر به من", desc:"اعلان برای مالک ربات"},
    {kind:"node", type:"game.launch", title:"شروع بازی", desc:"۹ بازی آماده"},
  ]},
  {id:"integrations", title:"اتصال‌ها", icon:"link", items:[
    {kind:"node", type:"integ.call", title:"درخواست وب", desc:"گرفتن عدد/متن از یک سایت"},
    {kind:"node", type:"data.op", preset:"fetch", title:"دریافت از سایت", desc:"نسخهٔ سادهٔ درخواست وب"},
    {kind:"action", act:"integrations", title:"اعتبارنامه‌ها", desc:"گاوصندوق کلیدهای سرویس‌ها (فاز ۶)"},
    {kind:"action", act:"media", title:"کتابخانهٔ رسانه", desc:"تصاویر و فایل‌های قابل استفاده در پیام‌ها"},
  ]},
  {id:"payments", title:"پرداخت‌ها", icon:"pay", items:[
    {kind:"port", port:"pay", title:"دکمهٔ پرداخت", desc:"پرداخت با ستارهٔ تلگرام روی نود انتخابی"},
    {kind:"node", type:"data.op", preset:"disc", title:"کد تخفیف", desc:"بررسی و اعمال کد تخفیف"},
    {kind:"node", type:"data.op", preset:"sub_add", title:"فعال‌سازی اشتراک", desc:"تمدید/فعال‌سازی دورهٔ کاربر"},
    {kind:"node", type:"data.op", preset:"sub_del", title:"لغو اشتراک", desc:"لغو دورهٔ کاربر"},
    {kind:"action", act:"discs", title:"مدیریت کدهای تخفیف", desc:"ساخت و حذف کدهای تخفیف ربات"},
  ]},
  {id:"users", title:"مدیریت کاربر", icon:"users", items:[
    {kind:"node", type:"flow.ask", preset:"ticket", title:"میز پشتیبانی", desc:"تیکت بین کاربر و کارکنان"},
    {kind:"action", act:"staff", title:"کارکنان میز", desc:"افزودن حداکثر ۵ کارمند پشتیبانی"},
    {kind:"node", type:"ui.message", preset:"share", title:"دعوت دوستان", desc:"دکمهٔ اشتراک‌گذاری لینک دعوت"},
    {kind:"action", act:"broadcast", title:"پیام همگانی", desc:"ارسال پیام به همهٔ کاربران ربات"},
  ]},
  {id:"bot", title:"تنظیمات ربات", icon:"bot", items:[
    {kind:"action", act:"settings", title:"تنظیمات ربات", desc:"نام، عضویت اجباری، پشتیبانی و پاداش دعوت"},
    {kind:"action", act:"group", title:"مدیریت گروه و کانال", desc:"خوش‌آمد، کپچا، قفل‌ها، ضداسپم، کانال"},
    {kind:"action", act:"growth", title:"ربات رشد", desc:"لینک دعوت اختصاصی و پاداش عضویت"},
    {kind:"action", act:"agent", title:"عامل هوشمند", desc:"شخصیت، دانش و تست گفتگوهای هوشمند"},
  ]},
  {id:"utils", title:"ابزارها", icon:"note", items:[
    {kind:"action", act:"health", title:"سلامت ربات", desc:"بررسی مسیرها، بن‌بست‌ها و متغیرها"},
    {kind:"action", act:"versions", title:"نسخه‌ها", desc:"تاریخچه و بازگشت به نسخهٔ پیشین"},
    {kind:"action", act:"export", title:"خروجی گرفتن", desc:"دانلود فایل پروژه برای پشتیبان"},
  ]},
];

/* ─────────── رجیستری اجرایی ─────────── */
const STReg = {
  BUILD: SNAPSHOT.build,
  live: false,            // true = از سرور واقعی برچسب‌ها گرفته شد
  caps: null,             // پاسخ /api/caps (در حالت زنده)
  types: ST_NODE_TYPES,
  palette: ST_PALETTE,
  limits: ST_LIMITS,
  builtins: ST_BUILTINS,
  ops: ST_OPS,

  /* بارگذاری: /api/v2/registry (آینده) → /api/caps (امروز) → تصویر داخلی */
  async load(fetchImpl){
    const f = fetchImpl || (typeof fetch === "function" ? fetch.bind(window) : null);
    if(f){
      try{
        const r = await f("api/v2/registry", {headers:this._headers()});
        if(r.ok){ this.caps = await r.json(); this.live = true; this._merge(this.caps); return; }
      }catch(_){}
      try{
        const r = await f("api/caps", {headers:this._headers()});
        if(r.ok){ this.caps = await r.json(); this.live = true; this._merge(this.caps); return; }
      }catch(_){}
    }
    this._merge(null);
  },
  _headers(){
    const h = {"Content-Type":"application/json"};
    const init = (window.Telegram && window.Telegram.WebApp && window.Telegram.WebApp.initData) || "";
    if(init) h["X-Init-Data"] = init;
    /* ورود ادمین از مرورگر: کلید در localStorage «wk» (الگوی app.js) یا پارامتر key */
    let wk = null;
    try{ wk = localStorage.getItem("wk") || null; }catch(_){}
    wk = wk || new URLSearchParams(location.search).get("key");
    if(wk) h["X-Admin-Key"] = wk;
    return h;
  },
  /* ادغام برچسب‌های زنده سرور با تصویر داخلی — منبع یگانه می‌ماند رجیستری */
  _merge(caps){
    const ev = caps && (caps.events || caps.caps && caps.caps.events);
    if(Array.isArray(ev) && ev.length) SNAPSHOT.events = ev;
    const iff = caps && (caps.if || caps.caps && caps.caps.if);
    if(Array.isArray(iff) && iff.length) SNAPSHOT.if = iff;
    const bt = caps && (caps.buttons || caps.caps && caps.caps.buttons);
    if(Array.isArray(bt) && bt.length) SNAPSHOT.btns = bt;
    const gm = caps && (caps.games || caps.caps && caps.caps.games);
    if(Array.isArray(gm) && gm.length) SNAPSHOT.games = gm;
    if(caps && caps.build) this.BUILD = caps.build;
    if(caps && caps.limits) Object.assign(this.limits, caps.limits);
    /* گزینهٔ بازی‌ها در شمای نوع game.launch */
    const t = this.types["game.launch"];
    const fs = t.schema.find(s => s.k === "game");
    fs.options = SNAPSHOT.games.map(g => ({v:g.k, t:g.fa}));
  },

  type(id){ return this.types[id] || null; },
  event(k){ return SNAPSHOT.events.find(e => e.k === k) || null; },
  condOp(k){ return SNAPSHOT.if.find(o => o.k === k) || null; },
  btnKind(k){ return SNAPSHOT.btns.find(b => b.k === k) || null; },
  game(k){ return SNAPSHOT.games.find(g => g.k === k) || null; },

  /* برچسب فارسی شرط برای نمایش روی سیم/نود */
  condText(c){
    if(!c) return "…";
    if(c.all || c.any){
      const list = c.all || c.any;
      return (c.all ? "همهٔ" : "هرکدام از") + " " + list.length + " شرط";
    }
    if(c.not) return "نه: " + this.condText(c.not);
    const op = this.condOp(c.op);
    if(!op) return "شرط";
    if(c.op === "empty" || c.op === "filled") return "{" + (c.var||"?") + "} " + op.fa;
    return "{" + (c.var||"?") + "} " + op.fa + " «" + (c.value ?? "") + "»";
  },
  /* رنگ نوع برای آیکون نود */
  colorOf(typeId){ return (this.types[typeId] || {}).color || "#4da3ff"; },
  iconOf(typeId){ return (this.types[typeId] || {}).icon || "box"; },
};
