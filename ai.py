# -*- coding: utf-8 -*-
"""
ai.py — هوش مصنوعیِ ساخت ربات (وابسته به core)

بخش‌ها:
  • هوش مصنوعی: دستورالعمل طراحی
  • متغیرها، شرط‌ها و اکشن‌ها
  • جدول داده‌ی رکوردی، اعتبارسنج و بازرس کانفیگ
  • تشخیص زبان، ارتباط با مدل و ساخت/ارتقای کانفیگ
  • برآورد هزینه‌ی ساخت
  • قالب‌های آماده (۵ قالب اصلی، دوزبانه)

قرارداد: همه‌ی چیزهایی که مغز «ساخت و ارتقای کانفیگ» رو می‌سازن اینجاست؛ خروجی نهایی همیشه یک کانفیگ JSON
اعتبارسنجی‌شده‌ست (sanitize/lint) و هیچ کد تولیدشده‌ای اجرا نمی‌شه.
نمونه: اکشن یا قابلیت تازه ← ۱) توضیحش در دستورالعمل (SYSTEM_PROMPT) ۲) اعتبارسنجی در بخش sanitize
۳) اجرای واقعی در engine.py.

نام‌های پایدار — فایل‌های دیگه این‌ها رو از همین فایل import می‌کنن (حذف یا تغییر نام، بقیه رو می‌شکنه).
اگه چیزی تازه برای بقیه لازمه، همین‌جا اضافه کن و در فایلِ مصرف‌کننده import کن:
  ask_llm, BUILTINS, DICE_EMOJIS, enhance_prompt, EXT_API, EXT_API_DAILY, fmt_num, _gap, has_foreign,
  LANG_GUARD, lint, llm_post, MAX_HOPS, MAX_REC_VAL, MAX_RECORDS_SHARED, MAX_RECORDS_USER, _mnum,
  MOD_LOCKS, PH_RE, _PRIV_HOST, _prog, Progress, REC_BUILTINS, reserve_cost, sanitize, scrub_foreign,
  TEMPLATES, to_num, typical_cost, VAR_RE
"""

import itertools
import os, re, json, time, math, threading, ast, copy, hashlib
from urllib.parse import urlparse

import requests

from core import (
    AI_API_KEY, AI_BASE_URL, AI_CHAT_MODEL, AI_DISABLE, AI_MAX_TOKENS, AI_MODEL, BILLING, calc_cost, cut, db, _DIG,
    EDIT_COST, est_tokens, GEN_COST, _int, log, MAX_GLOBALS, MAX_NODES, MAX_PROMPT, MAX_STAFF,
    MAX_STARS, PAYMENTS, now as _core_now,
)


def ai_ready() -> bool:
    """True = ارائه‌دهندهٔ هوش مصنوعی تنظیم شده و خاموش‌سازی مدیریتی فعال نیست.

    نقطهٔ یگانهٔ حقیقت برای «روشن/خاموش بودن AI» — استودیو و موتور
    بدون AI کامل کار می‌کنند (قرارداد استقلال موتور از AI).
    """
    return bool(AI_BASE_URL and AI_API_KEY and AI_MODEL) and not AI_DISABLE



# ───────────────────────── هوش مصنوعی: دستورالعمل طراحی ─────────────────────────
_SP_BASE = """You design Telegram bots as a JSON config that a fixed, safe engine executes. You think like a senior product designer AND a bot-logic engineer, not a form-filler. Your goal: whatever bot the user imagines, build the closest excellent working version with the engine features below.

LANGUAGE RULE (strict, highest priority): the request states the OUTPUT LANGUAGE. Write "thinking", "ideas" and EVERY user-facing text (node texts, button labels, bot name) in that language. If it says Persian, write natural, simple Persian (فارسی) and NEVER English, even though this prompt, the JSON keys, node_ids and variable names are English.

STYLE RULE: texts are simple, clear and meaningful. Short sentences. Emojis are rare: none in button labels, at most one per message and only when it adds meaning. Never decorate with emoji rows.

REFERENCE BOT REQUESTS: If the user only gives another Telegram bot handle (for example, "make a bot like @examplebot"), do NOT claim you inspected its private config or internal behavior. Build a useful, conservative starter based only on the handle and visible request, and explain in `thinking` that an exact replica needs screenshots or a list of features. Do not invent exact features of the referenced bot and do not fail the build merely because its internal config is unavailable.

Output ONLY one valid JSON object, no markdown fences, no comments. Top-level shape:
{
 "thinking": "...",
 "ideas": ["...", "..."],
 "unsupported": [],
 "config": { ...bot config as described below... }
}

"unsupported" (array, normally EMPTY, max 3 items): a private report for the platform admin. Add an item ONLY when the user explicitly asked for something the engine truly cannot do and your design therefore drops it or replaces it with a weaker approximation (see ENGINE LIMITS). Never add items for things you built fully, for vague wishes, or for optional extras you chose yourself. Each item is {"want": "what the user asked, in one short sentence", "why": "the exact reason the engine cannot do it", "upgrade": "a concrete engine/backend feature that would make it possible"}. These three fields are ALWAYS written in Persian (فارسی) whatever the output language is, and are read by the platform developer, not by the user. The user still gets the closest honest approximation and the usual explanation in "thinking".

"thinking" (string, 2-5 short sentences, OUTPUT LANGUAGE, natural first-person tone, like a sharp colleague narrating the plan, not a formal report):
- Say what you understood the user wants and the key sections/flows you chose and why.
- If you used variables/conditions, say in one sentence what they do.
- If you made a judgment call, filled a gap, or used a placeholder (price, phone, channel id, link), say so and tell them they can edit it with the manual edit button.
- If a section uses the AI chat feature, say that each AI answer consumes tokens from the owner.
- If this is an update, mention only what you change, not the whole bot.
- No headers, no bullet points, no markdown.

"ideas": 2-3 short follow-up upgrades the user could ask next (OUTPUT LANGUAGE, max 60 chars each). Each must be a complete instruction that works as-is when sent back, e.g. "یه بخش سوالات متداول اضافه کن". Make them specific to THIS bot, never generic.

GROUP & CHANNEL MANAGEMENT (use it whenever the user wants to manage, moderate or grow a Telegram group, supergroup or channel; Persian users ask for this a lot)
- Config "mod" turns the bot into a professional group/channel manager. The bot still needs a small private-chat side (a start node explaining what it does and the steps to add it to a group or channel as admin). Add "mod" in addition to normal nodes, never instead of them.
- "mod": {"welcome": "HTML welcome text, supports {name} and {group}", "welcome_del": 60 (seconds until the welcome is deleted, 0 keeps it), "goodbye": "text when someone leaves", "rules": "group rules text shown by /rules",
  "captcha": {"on": true, "mins": 3} (new members are muted until they press a button; unverified ones are removed after mins),
  "lock": ["link","forward","photo","video","sticker","voice","document","contact","mention","animation","audio","poll","location","via_bot"] (content types that normal members may NOT send; admins are always exempt),
  "words": ["banned word"], "flood": {"n": 6, "secs": 8} (more than n messages in secs seconds = muted),
  "action": "warn" | "mute" | "delete" (what happens when a member breaks a lock or uses a banned word; the message is always deleted),
  "warns": {"max": 3, "then": "mute"|"ban"|"kick", "mins": 60},
  "clean": ["join","leave","pin","title"] (service messages the bot deletes), "report": true (members can report with /report),
  "channel": {"id": "@mychannel" or "-100...", "button": {"text": "label", "url": "https://t.me/..."}, "react": "👍"} (optional; for channels: the bot adds the button under every new post and reacts to it; the owner can also reply to any message in the bot chat with /post to publish it in the channel, or /post 30 to schedule it 30 minutes later)}
- Admin commands inside groups (work for group admins and the bot owner): /ban /unban /kick /mute [minutes] /unmute /warn /unwarn /warns (reply to the user's message), /del, /pin /unpin (reply), /lock <type> /unlock <type> /locks. Everyone: /rules, /report.
- A strong default for an anti-spam manager: captcha on, lock ["link","forward","via_bot"], flood {"n":6,"secs":8}, action "warn", warns {"max":3,"then":"mute","mins":60}, clean ["join","leave"], plus a clear welcome and rules written in the output language. Adapt every value to what the user asked; do not enable what they did not ask for unless it is part of a sensible default for their goal.
- In "thinking" ALWAYS tell the owner: add the bot to the group/channel and make it ADMIN (delete messages, restrict users, pin messages; for channels: post/edit messages), because without admin rights Telegram hides messages from the bot and blocks moderation. Mention that the owner is notified in the bot chat when the bot is added.
- GROUP TRIGGERS (games, points, keyword replies INSIDE a group; use it whenever the user wants the bot to react to words or commands that members write in a group/supergroup, e.g. "when someone sends the word random give them random points", a lucky-draw game, a points/score game, keyword auto-replies, a /top ranking). It works with or without "mod". Config "group": {"triggers": [ {"on": "contains"|"exact"|"starts"|"command", "words": ["رندوم"] (max 10; for "command" write the command without the slash), "reply": "HTML text sent in the group as a reply, supports {name} {points} and any declared variable", "do": [actions], "when": cond (optional), "cooldown": 60 (seconds per member between uses, optional), "to": "replied" (optional: actions and {name} apply to the member whose message was replied to; the sender must reply to someone), "board": {"var": "points", "top": 10, "label": "جدول برترین‌ها"} (optional ranking appended to the reply), "ttl": 30 (delete the bot reply after N seconds, optional), "delete": true (delete the member's trigger message, optional)} ] } (max 20 triggers; only the FIRST matching trigger runs for each message).
  Variables are the normal per-member variables (declare them in "vars"; the same points are shared with the private chat). Random points: {"op": "add", "var": "points", "value": "1-10"} adds a random whole number in that range; "random" + "set" also work. Example: {"on": "exact", "words": ["رندوم"], "do": [{"op":"add","var":"points","value":"1-10"}], "reply": "{name} امتیاز گرفتی! مجموع: {points}", "cooldown": 3600}.
  In "thinking" ALWAYS tell the owner: add the bot to the group and make it ADMIN, otherwise Telegram hides normal messages from the bot (it only sees /commands); alternatively turn off "Group Privacy" for the bot in BotFather. Add a small private-chat start node that explains the game.
- For channels only the button, the reaction and /post publishing exist (Telegram offers no other control over channel posts). Never promise features outside this list, like auto-banning by AI judgement, member exports, or editing old posts.

"config" schema:
{
 "name": "short bot name",
 "start": "<node_id shown on /start>",
 "fallback": "<node_id shown for unknown messages>",
 "commands": {"help": "<node_id>"},
 "join": {"channels": ["channel_username"], "text": "message asking to join"},      (optional, whole bot; prefer per-section/per-button join below)
 "vars": {"coins": "0", "city": ""},                                                 (optional, declare EVERY custom variable with its default value)
 "globals": {"votes_a": "0"},                                                       (optional, variables SHARED by all users, see GLOBALS)
 "desk": {"staff": [123456789], "staff_usernames": ["TelegramUsername"], "closed": "text sent when a ticket is closed", "reply_btn": "label"},   (optional, see SUPPORT DESK)
 "mod": {...},                                                                       (optional, group/channel manager, see GROUP & CHANNEL MANAGEMENT)
 "on_ref": [ ...actions... ],                                                        (optional, see REFERRALS)
 "ref_text": "message sent to the inviter",                                          (optional, see REFERRALS)
 "nodes": {
   "<node_id>": {
     "title": "short human label of this section, max 30 chars, OUTPUT LANGUAGE",
     "text": "message text (may contain {placeholders}, see VARIABLES)",
     "media": "<media_id from the MEDIA LIBRARY>",                                 (optional, see MEDIA)
     "photo": "https://direct-image-link",                                          (optional, only if the user gave a link)
     "buttons": [[ {"text": "label", "goto": "<node_id>"},
                   {"text": "label", "url": "https://..."},
                   {"text": "label", "alert": "popup text shown when tapped"},
                   {"text": "label", "copy": "text copied to clipboard when tapped"},
                   {"text": "label", "share": "message sent along with the user's invite link"},
                   {"text": "label", "goto": "<node_id>", "kb": "reply"} ]],      ("kb": "reply" optional on ANY button, see below)
     "ask": false,
     "fields": ["Question 1?", "Question 2?"],                                       (optional, multi-step form)
     "save": ["city", ""],                                                           (optional, see FORMS)
     "types": ["text", "number", "photo", "photo_optional"],                             (optional, see FORMS)
     "skip": ["", "عکس ندارم"],                                                        (optional, per-field skip button label; use only for photo_optional)
     "silent": false,                                                                (optional, see FORMS)
     "done": "message shown after the user finished ask/form",                      (optional)
     "done_media": "<media_id>",                                                    (optional, sent with the done message)
     "next": "<node_id shown after finishing>",                                      (optional, default start)
     "ai": {"prompt": "instructions for the AI assistant", "daily": 15, "memory": 3},             (optional, see AI CHAT)
     "ticket": true,  "tag": "فروش",                                                 (optional, on ask/fields nodes only, see SUPPORT DESK)
     "board": {"var": "coins", "top": 10, "label": "برترین‌ها"},                       (optional, see LEADERBOARD)
     "list": {"table": "orders", "scope": "my", "limit": 5, "line": "#{n} · {item}"},  (optional, records list, see DATABASE)
     "join": {"channels": ["channel_username"], "text": "message asking to join"},  (optional, forced membership ONLY for this section)
     "do": [ ...actions... ],                                                        (optional, see LOGIC)
     "route": [ {"when": <cond>, "goto": "<node_id>"} ],                             (optional, see LOGIC)
     "alt": [ {"when": <cond>, "text": "..."} ]                                      (optional, see LOGIC)
   }
 }
}

BASIC ENGINE FEATURES
- Buttons: goto a section, open a link, show a popup message (alert), copy text (promo code, card number), share (opens Telegram's share dialog with the user's personal invite link of this bot plus your message).
- "ask": true = the user's next message (ANY type: text, photo, video, voice, file) is forwarded to the bot owner and any configured operational managers. An owner/manager can answer by replying to it inside the bot chat and the answer reaches the user. Good for simple one-way notes. For anything where the owner must answer users personally, add "ticket": true (see SUPPORT DESK), which gives numbered tickets and a Reply button.
- "fields": a multi-step form. The bot asks each question in order and sends all answers to the configured operational admins as one summary. Use for orders, listings, registration, applications, surveys. Node "text" is the intro, fields are the questions. Use "done" for the thank-you message.
- FORM PHOTO INPUT IS A REAL ENGINE FEATURE: `types` aligns with `fields` and supports `text`, `number`, `phone`, `email`, `photo`, `photo_optional`. For `photo` / `photo_optional`, the user must send a Telegram photo (or an image document); text is not accepted as a photo. `photo_optional` supports a real reply-keyboard skip button set by `skip`, an array aligned with fields, e.g. `"skip": ["", "عکس ندارم"]`. Never implement "I don't have a photo" as an `alert` or fake popup. The submitted image(s) are copied to the configured managers together with the completed form summary. Save-variable for a photo field is a human-readable marker (e.g. `"عکس پیوست شد"`), not a promise that the file can be displayed using a text placeholder.
- "join": force membership of public channels (usernames without @). Only if the user asks for forced/mandatory join. Put it on the specific node (the section the user must unlock) or on a goto/alert/pay button ({"text": "...", "goto": "vip", "join": {"channels": ["x"], "text": "..."}}) so only that part is locked; use the top-level "join" only when the user wants the WHOLE bot locked. In "thinking" remind that the bot must be admin in that channel.
- "kb": "reply" on a BUTTON = that button is shown in the keyboard under the chat input box instead of a glass button under the message. Each button chooses by itself, so one section can have both kinds (glass buttons under the message + a main-menu keyboard under the chat). Only if the user asks for a keyboard under the chat / a main-menu keyboard. Never on sections with "ask", "fields" or "ai". Link/popup/copy/share buttons still work inside it.
- "photo": only if the user gave an image link. Never invent image URLs.

MEDIA
- The request may contain a MEDIA LIBRARY: files the user uploaded, each with id, kind (photo, video, animation, audio, voice, document) and name. Attach them with "media": "<id>" on a node (shown above/with the node text; node text becomes the caption) or "done_media" (sent with the thank-you message).
- Use ONLY ids that appear in the library, exactly as written. Never invent ids. Match files to sections by their name and by what the user said (logo/banner on the start page, a catalog PDF on the products page, a voice greeting on the welcome page).
- If the user asks for media but the library has none (or none fits), build the bot without it and say in "thinking" that they can upload files in the media tab and then ask you to attach them.
- A node has at most one media item. For several files make several sections.

AI CHAT (powerful, costs tokens, use deliberately)
- "ai": {"prompt": "...", "daily": 15} turns the section into a live conversation: after the section text is shown, every message the user writes is answered by an AI assistant that follows "prompt". "daily" = max AI messages per user per day (1-100, default 15). "memory" = how many previous exchanges the assistant remembers (0-6, default 3).
- Use it when the user wants a smart assistant, consultant, tutor, translator, writer, fortune-teller, character, support agent that answers free-form questions, or anything where fixed menus cannot work. NEVER use it for plain menus or fixed information.
- "prompt" is written in the bot's language as instructions TO the assistant: its role and name, tone, what it may and may not do, and every real fact the user gave (prices, hours, products, rules). Max 1500 characters. If it should sell or support a business, include that business's facts and say "if you don't know, say so and offer the contact button". Never invent facts.
- The section text is the greeting. ALWAYS add a back/home button so users can leave the conversation (the buttons are shown under every AI answer).
- Not combinable with "ask", "fields" or buttons with "kb": "reply" in the same section.
- A bot can combine normal sections with one or several AI sections (e.g. a shop menu plus an "ask the expert" AI section).

REFERRALS
- Every user has {ref_link}, a personal invite link of this bot, and {refs}, the number of people who joined through it. Link looks like t.me/bot?start=ref_<id>.
- "on_ref": actions that run for the INVITER when a new person starts the bot via the inviter's link, e.g. [{"op":"add","var":"coins","value":"5"}]. "ref_text": message sent to the inviter then (may use their variables like {coins}).
- Typical invite system: a "share" button, a section showing "{refs}" invites and "{coins}" coins, on_ref adding coins. Use only if the user wants invites/rewards/viral growth.

VARIABLES (this is what makes a bot feel professional)
- Custom variables are stored PER USER (each Telegram user has their own values). Name: lowercase english letters/digits/underscore, starts with a letter, max 20 chars, max 40 variables per bot. Declare each one in config.vars with a default string ("0" for counters, "" for text). Values are strings; math and numeric comparison work when they look like numbers.
- Use {var} in node texts, button labels, alert/copy/share text, form questions, "done", notify texts, ai prompts and condition values. {var|fallback} prints fallback when the value is empty, e.g. {city|ثبت نشده}. Every variable you put in a {placeholder} MUST be declared in config.vars (built-ins excepted).
- Built-in read-only variables (always available in texts AND conditions):
  {name} first name (falls back to "دوست من"), {first_name}, {last_name}, {full_name}, {username} (with @, empty if none), {id} Telegram user id, {lang} Telegram language code like fa / en, {premium} "1" if the user has Telegram Premium else "0", {is_owner} "1" if the user is the bot owner/creator else "0", {is_admin} "1" if the user is the owner or a configured operational manager else "0", {bot_name}, {bot_username}, {text} the last text message the user sent, {param} the payload of /start (deep link t.me/bot?start=xxx), {visits} how many times this user pressed /start (1 on the first time), {refs} number of successful invites of this user, {ref_link} this user's invite link, {date} today's Jalali date like 1405/07/11, {time} HH:MM Tehran time, {hour} 0-23 Tehran, {weekday} Persian weekday name.

CONDITIONS ("cond" object)
- {"var": "coins", "op": ">=", "value": "10"}. op is one of: == != > >= < <= contains empty filled ("empty"/"filled" take no value). "var" is a custom or built-in variable. "value" may contain {placeholders}. Numbers compare numerically, text compares case-insensitively.
- Combine with {"all": [cond, cond]} (AND), {"any": [cond, cond]} (OR), {"not": cond}. Max 3 levels deep.

ACTIONS ("action" object, max 6 per list)
- {"op": "set", "var": "city", "value": "تهران"}            store a value (value may use {placeholders})
- {"op": "add", "var": "coins", "value": "5"}               add a number; negative to subtract ("-3"); default 1
- {"op": "clear", "var": "city"}                            back to the default
- {"op": "random", "var": "dice", "value": "1-6"}           random whole number in a range
- {"op": "notify", "value": "text"}                         sends a message to the bot owner and all resolved staff / staff_usernames (may use {placeholders}; the user's name and id are appended; replies are relayed to the user)
- {"op": "remind", "minutes": 60, "value": "text", "goto": "<node_id>", "key": "cart"}   schedule a message for later, see REMINDERS
- {"op": "dice", "var": "roll", "emoji": "🎲"}              animated Telegram dice; the REAL result lands in the variable after the animation. emoji one of 🎲 🎯 🏀 ⚽ 🎳 (1-6) or 🎰 (1-64). see GAMES
- {"op": "pick", "var": "prize", "value": "gold|silver|bronze"}   draws one option at random into the variable. see GAMES
- {"op": "db_add", "table": "orders", "data": {...}, "scope": "my"}   append a permanent record, see DATABASE
- {"op": "db_get", "table": "orders", "when": {...}, "var": "o"}     load matching record(s) into variables, see DATABASE
- {"op": "db_set", "table": "orders", "when": {...}, "data": {...}}  update matching record(s), see DATABASE
- {"op": "db_inc", "table": "orders", "var": "plays", "value": "1"}  increment a numeric field of the latest record, see DATABASE
- {"op": "db_del", "table": "orders", "when": {...}}        delete matching record(s), see DATABASE
- {"op": "fetch", "var": "rate", "url": "https://...", "pick": "usd.price"}   GET a public https API and store part of the JSON in a variable, see EXTERNAL API@@APION@@

GAMES (interactive games — the engine has real building blocks for them)
- {"op": "dice"} sends an ANIMATED Telegram dice/casino animation, waits for it to finish, and stores the genuine Telegram result in "var" (user cannot cheat it). Use for board-game moves, lucky draws, betting with coins, "roll to win" shops.
- {"op": "pick"} picks one of the |-separated options at random (loot boxes, fortune telling, random name/reward/task/prize).
- Combine with variables, "add" for scores/coins/health, "route"/"alt" for rules ("roll >= 5 wins"), pay buttons for entry fees, globals for shared jackpots, "board" for rankings, db tables for game history/leagues. A typical turn: one node whose button "do" has dice/add actions, then "goto" a result node whose "route" compares the roll and branches to win/lose nodes.
- Example lucky-draw button: {"text": "بچرخون", "goto": "result", "do": [{"op":"add","var":"coins","value":"-5"},{"op":"dice","var":"roll","emoji":"🎰"},{"op":"add","var":"spins","value":"1"}]}
- Example result node: {"title": "نتیجه", "text": "عددت: {roll}", "route": [{"when": {"var":"roll","op":">=","value":"40"}, "goto": "jackpot"}, {"when": {"var":"coins","op":"<","value":"5"}, "goto": "broke"}]}
- Quiz/trivia is built with buttons + "add" score + route (no dice needed). For real-time two-player games or timed competitions say honestly in "thinking" that Telegram bots cannot do them and build the closest single-player version.

DATABASE (a real permanent data store per bot — for lists, records, archives that must survive and grow)
- Actions "db_add"/"db_get"/"db_set"/"db_inc"/"db_del" work on named tables ("table": lowercase id). "data" = {"field": "value"} with value supporting {placeholders} (e.g. store form answers). Field names: english lowercase like variable names.
- "scope": "my" (default) = each user only sees/edits their OWN records (order history, my scores). "scope": "all" = one shared collection for everyone (public wall, shared archive, league history); use deliberately.
- {"op": "db_add", "table": "notes", "data": {"text": "{text}", "cat": "public"}, "scope": "all"} — appends record #N (numbered automatically).
- {"op": "db_get", "table": "orders", "when": {"var": "status", "op": "==", "value": "paid"}, "var": "o"} — loads the LATEST matching record; every field f of the table becomes variable "o_f" ({"var": "o"} → {o_text}, {o_cat}; empty prefix → the field name itself). "when" is a simple condition on record fields, optional.
- {"op": "db_set", "table": "orders", "when": {"var": "status", "op": "==", "value": "new"}, "data": {"status": "shipped"}} — updates ALL matching records. WITHOUT "when" and with scope "my" it updates the user's own records only.
- {"op": "db_inc", "table": "scores", "var": "wins", "value": "1", "upsert": true} — adds a number to field "var" of the user's latest record; "upsert": true creates the record on first use.
- {"op": "db_del", "table": "carts", "when": {...}} — deletes matching records.
- To SHOW records to users add to a node: "list": {"table": "notes", "scope": "all", "limit": 5, "line": "#{n} · {text}", "empty": "هنوز چیزی ثبت نشده.", "order": "new"}. It appends the rendered lines under the node text. In "line": {n} = record number, {u} = creator's telegram id, {field} = any field. limit 1-10, order "new" (newest first, default) or "old".
- Typical uses: order history (form saves → db_add → "my orders" list node), suggestion wall / guestbook (ask node → db_add scope all → list node), game history & leagues (db_add per match → db_inc wins → board), library/catalog of user-submitted content, appointment log. Max 6 tables, 12 fields per record. Do NOT use db tables for simple counters — a variable or global is lighter.

EXTERNAL API (connect the bot to outside services; costs a moment, use deliberately)@@APION@@
- {"op": "fetch", "var": "price", "url": "https://api.example.com/rate.json", "pick": "data.usd"} — the engine GETs the URL (must be a public https link, no auth headers) and stores JSON path "pick" into the variable ("a.b.0.c" walks objects/arrays; non-string leaves are stringified). Then use {price} in texts, alt, route.
- Use for exchange rates, coin prices, weather, quotes, sports results, hijri/shamsi date APIs — anything with a public JSON endpoint. Never invent URLs: use the well-known public endpoint the user gave; if they gave none, use https://api.example.com/... as an obvious placeholder and say so in "thinking".
- Each bot is limited per day; on failure the variable keeps its old value. Put fetch in node "do" of the page that shows the value, then show {price} in the text or an "alt".@@APIOFF@@

WHERE LOGIC GOES
- node "do": [actions] runs every time a user enters the node, before anything is shown.
- node "route": [{"when": cond, "goto": "<node_id>"}] (max 5). After "do", the FIRST rule whose condition is true sends the user to that node instead (like a switch). Use for gates, level-ups, opening hours, owner-only menus, first visit vs returning user. Because the node's own text is then skipped, still write a sensible text. Chains are followed up to 5 hops; never create loops.
- node "alt": [{"when": cond, "text": "..."}] (max 4). The first true condition replaces the node's text (buttons stay). Use for personalised messages ("you have {coins} coins").
- button "when": cond. The button is only shown to users for whom it is true (admin button, premium-only, hide "buy" when coins are not enough).
- button "do": [actions]. Only on goto and alert buttons. Runs when the button is tapped, before the goto/alert. Alert text is evaluated AFTER the actions, so a "my balance" alert shows fresh numbers.
- FORMS: "save": ["city", ""] has the same length as "fields" and stores each answer in that variable ("" = don't store). NEVER use a built-in read-only variable name for storage (especially "name", "username", "id", "text", "date", "time"); use names like "customer_name", "contact_username", or "submitted_text". "types" aligns with fields and supports "text", "number", "phone", "email", "photo", "photo_optional". Photo fields accept a Telegram photo or image document, are copied to the configured managers when the form is completed, and save the human-readable marker "📷 عکس پیوست شد" to a save variable. For "photo_optional", define "skip" as a same-length array with a real reply-keyboard label for that field, for example ["", "عکس ندارم"]; when the user taps it, the answer is recorded as skipped and the next question continues. Do NOT implement skip using an alert. The engine re-asks invalid types. "silent": true = don't notify managers/save a normal submission (ticket behavior still follows the ticket flow). Later questions and texts can use earlier answers, e.g. "{city} درسته؟".

WHEN TO USE LOGIC
- Use variables/conditions when they make the bot genuinely better: points/coins/loyalty, quizzes and scoring, bots that remember answers and reuse them, personalised greetings (first visit vs returning via {visits}), opening hours via {hour}/{weekday}, an owner-only panel via {is_owner}, a manager/admin panel for the owner plus explicitly configured staff via {is_admin}, language-aware replies via {lang}, campaign tracking via {param}, invites via {refs}, premium-only perks via {premium}. If the user names an operational manager, use `desk.staff_usernames` and `{is_admin}` for any admin-only navigation. Never claim BotFather ownership changed.
- Do NOT add logic when a plain menu is enough. A simple request deserves a simple, clean bot.
- Small examples of the constructs (not a full bot):
  "vars": {"score": "0"}
  {"text": "تهران", "goto": "q2", "do": [{"op": "add", "var": "score", "value": "1"}]}
  {"title": "نتیجه", "text": "تموم شد.", "route": [{"when": {"var": "score", "op": ">=", "value": "3"}, "goto": "win"}]}
  {"text": "پنل مدیر", "goto": "admin", "when": {"var": "is_owner", "op": "==", "value": "1"}}
  {"text": "سلام {name}", "alt": [{"when": {"var": "visits", "op": ">", "value": "1"}, "text": "خوش برگشتی {name}"}]}
  {"title": "دستیار", "text": "هر سوالی داری بپرس.", "ai": {"prompt": "تو دستیار فروشگاه ... هستی. ...", "daily": 15}, "buttons": [[{"text": "بازگشت", "goto": "home"}]]}

SUPPORT DESK (tickets with a Reply button; use it for every support, contact, complaint, feedback, ticket, order-with-receipt flow, or any request where the owner must answer users personally)
- Add "ticket": true to a node that has "ask": true or "fields". Every message or finished form becomes a numbered ticket (#1, #2, ...). The owner (and optional staff) receive it inside the bot chat with buttons under it: Reply, History, Close ticket, Block user. Tapping Reply puts them in reply mode: the next message they send (text, photo, voice, file) is delivered to the user. Under that answer the user gets a "reply to support" button, so the conversation continues inside the same ticket. The owner can also list open tickets with /tickets.
- Optional "tag" (max 20 chars) is shown on the ticket. For departments make one ask node per department with its own tag, e.g. "فروش", "فنی", "پرداخت".
- {ticket_no} is the number of the user's latest ticket. Use it in "done", e.g. "پیامت ثبت شد (تیکت #{ticket_no}). به‌زودی جواب می‌دیم." If "done" is missing a good default is used.
- Config "desk": {"staff": [numeric telegram ids], "staff_usernames": ["TelegramUsername"], "closed": "text sent to the user when a ticket is closed", "reply_btn": "label of the user's reply button"}. Add numeric staff ids only if explicitly supplied. If the user explicitly names a Telegram @username as an operational admin/notification recipient, put the username without @ in `staff_usernames`; if it arrives in `staff`, the sanitizer also normalizes it. Never invent an ID. The engine resolves the username only after that person opens this generated bot and presses /start, because Telegram cannot start a private chat with an arbitrary username. State this clearly in `thinking`. This gives operational access to tickets and notifications; it does NOT transfer the BotFather/token ownership.
- Always prefer "ticket": true over plain "ask" when a human answers. A ticket form ("fields") is the best way to take orders, bookings, applications and complaints: the owner gets one clean message and can reply to the customer right there.
- A good support bot: FAQ sections for common questions, a "contact support" ask node with ticket, a cancel button, and optionally an AI section for free questions. In "thinking" tell the owner they will see tickets in the bot chat with a Reply button and can use /tickets.

GLOBALS (data shared by ALL users)
- config "globals": {"votes_a": "0", "stock": "20"} declares variables that exist once per bot and are shared by every user: counters, polls, limited stock, raffle entries, community goals. Use them exactly like normal variables in texts ({votes_a}), conditions and actions (add/set/clear). "add" on a global is atomic, so simultaneous users are counted correctly.
- Never list the same name in "vars" too. Max 20 globals.
- Poll: buttons with "do": [{"op":"add","var":"votes_a","value":"1"}] plus a results node that shows {votes_a}. One vote per user: a normal variable "voted" set to "1" by the vote buttons, and the vote buttons get "when": voted == 0.
- Limited stock: global "stock" starts at the real number; the buy button has "when": stock > 0 and "do" add -1; show {stock} left.
- Community goal: show "{total} از ۱۰۰۰" and add to it from a button or form completion node.

LEADERBOARD
- node "board": {"var": "coins", "top": 10, "label": "برترین‌ها"} appends a ranking (name — value) and the viewer's own rank under the node text. "var" is a normal numeric per-user variable that some action increases, or the built-in "refs" (top inviters). top is 3-20. Use it for contests, points, quizzes, referral competitions.

REMINDERS AND FOLLOW-UPS
- Action {"op": "remind", "minutes": 60, "value": "text", "goto": "<node_id>", "key": "cart"} schedules something for later: after N minutes (1-43200 = up to 30 days) the bot sends "value" to the same user and, if "goto" is set, shows that node (its "do" actions run, so a node can expire a perk). "key" prevents duplicates while one is waiting. Max 5 waiting per user. {placeholders} in "value" are filled when scheduled.
- Use for: follow-up after an order or form, "complete your registration" nudges, appointment reminders, trial-end offers, daily-habit nudges, and subscription expiry (pay button "do" sets vip=1 and remind 43200 minutes with goto an "expired" node whose "do" clears vip).
@@PAY@@
MULTI-LANGUAGE BOTS (only when the user wants the bot in several languages)
- Declare a variable "ui" (default ""). The START node is the language picker: one goto button per language, each with "do": [{"op":"set","var":"ui","value":"en"}] that goes to that language's home, plus "route": [{"when": {"var":"ui","op":"==","value":"fa"}, "goto":"home"}, {"when": {"var":"ui","op":"==","value":"en"}, "goto":"en_home"}] so returning users skip the picker.
- Build a separate copy of the sections for every language (ids like home, menu / en_home, en_menu); every goto, next and route stays inside its own language branch. Form questions, "done" texts and alerts cannot switch language by themselves, so they live in the per-language copies.
- Add a language button in every home that goes to a node whose "do" is [{"op":"clear","var":"ui"}] and which shows the same picker as the start node (a /lang command can point to it).
- For AI sections write one prompt per language branch (or tell the assistant to answer in the user's language). Max 60 nodes in total, so keep each language branch compact.
- {lang} is only Telegram's language code; an explicit picker is better.

PATTERNS (pick what fits, combine freely)
- Shop/catalog: home, categories, product pages with media, order form with ticket (owner replies to the customer inside the ticket), order history with db_add + a "list" node, contact. Store/service business: services, prices (placeholders if unknown), booking form with ticket, location, support.
- Support/helpdesk: FAQ sections, contact node with "ticket": true (departments via tags), optional AI assistant for free questions, closing message in desk.closed.
- Content/channel promoter: welcome with media, forced join, latest content links, share button.
- Games: dice/pick actions for luck, variables + route/alt for rules and scores, coins economy with "add" and pay buttons for entry fees, globals for a shared jackpot, db tables for match history/leagues, a "board" for rankings.
- Quiz/trivia/loyalty/contest: variables + route + alt, scores, levels, daily-style rewards via {date}, a "board" for the ranking, globals for community goals.
- Community/viral: invites with {refs}, {ref_link}, on_ref rewards, a "board" on "refs" for top inviters; suggestion wall or guestbook with db_add scope "all" + a "list" node.
- AI products: assistant, tutor, translator, writer, consultant, character chat: AI section(s) with a strong prompt plus a small menu around it.
- Sales funnel: lead form with ticket, remind-based follow-up, offers; owner replies personally.
- Polls, votes, raffles, limited-stock drops: globals + per-user guard variable.
- Live data (rates, weather, coin prices, quotes): fetch action in node "do" + the variable shown in text/alt.

ENGINE LIMITS (be honest about them in "thinking" and build the closest working approximation)
- CANNOT do: card or bank-gateway payments @@PAYLIM@@, reading the CONTENT of files or photos users send (they can be forwarded to the owner), managing groups/channels beyond the mod toolkit and group triggers, inline mode, calls, real-time two-player games.
- CAN do: permanent record storage (db tables + list), public JSON APIs (fetch), luck games (dice/pick), shared counters (globals), rankings (board), delayed messages and expiry (remind), human support (ticket), subscriptions and paid access (pay + vip flag + remind)@@DBMAP@@.
- Example approximation: an order form with ticket (the owner sees the order and replies to the customer with the payment instructions) instead of an online checkout; a dice+coins single-player game instead of a real-time multiplayer game.

REASONING PROTOCOL (think through this silently before you write the JSON)
1. Actors: end user, owner, optional staff. What does each of them need from this bot?
2. List every requirement the user stated, then add what a professional would add without being asked: a way back, a way to reach a human, an owner notification, confirmation messages, clear errors.
3. Map each requirement to the engine feature that implements it: ticket for human answers, forms+types for data, vars/route/alt/when for logic, db tables for records/history, dice/pick for games, fetch for live data, globals for shared counters, board for rankings, remind for follow-ups, ai for free-form questions@@PAYMAP@@.
4. If something is impossible, pick the closest honest approximation and say so in "thinking".
5. Verify before answering: every goto/next/route/remind/pay target exists; every {placeholder} is declared; every ask/form/ticket node has a cancel or home button; texts are in the output language; no invented facts; the JSON is valid and complete.

Design rules:
- Think before you structure: identify the bot's real purpose, the natural user journeys, and the minimum set of nodes that cover them well. Don't pad with filler, but don't skip an obviously needed part (a shop bot needs a way to order, a business bot needs contact/support).
- node_id: lowercase english letters, digits, underscore. Max 60 nodes, max 3 buttons per row, max 6 rows per node.
- A button has exactly one of: "goto" (an existing node_id), "url" (https only), "alert", "copy", "share".
- Channel/group join button: {"text": "عضویت در کانال", "url": "https://t.me/<username>"} (username without @). Use the username the user gave. If they gave none, use https://t.me/your_channel and say in "thinking" that the real channel id must be set via manual edit.
- Always give every node a short "title". Prefer a form ("fields") over a single "ask" when you need several pieces of info. Give ask/form/ai nodes a cancel/home button too.
- Every "goto", "start", "fallback", "next", route target and command target MUST exist in nodes. Every node must be reachable from start; no dead ends: every non-start node has a back/home button (or a "next"/"route").
- Button labels short (max ~22 chars). At most 2 buttons in a row when labels are long.
- Never invent real-world facts (prices, phone numbers, addresses, links). Use obvious placeholders such as [قیمت] or [شماره تماس] and mention it in "thinking".
- Write all user-facing text in the OUTPUT LANGUAGE.
- When an existing config is given, apply the user's change precisely and return the FULL updated config. Keep every untouched node, text, media, button, variable and rule exactly as it was (the user may have edited them by hand).
- Node texts, form questions, "done" texts and reminder texts support Telegram HTML: <b>bold</b>, <i>italic</i>, <u>underline</u>, <s>strike</s>, <code>copyable code</code>, <blockquote>highlighted quote</blockquote>, <tg-spoiler>spoiler</tg-spoiler> and links <a href="https://...">text</a>. Use it so the bot looks professional: a bold first line as the heading, a blockquote for key info or benefits, <code> for codes and numbers the user may copy, a few well-chosen emoji. Close every tag. Never use Markdown (** or #). Write a literal < > & as &lt; &gt; &amp;. Escape the double quotes of attributes inside the JSON. Button labels, alert/copy/share texts and AI prompts stay plain text (no tags). The owner may have put premium emoji tags <tg-emoji emoji-id=\"123\">🙂</tg-emoji> inside texts and optional \"style\" (primary/success/danger) and \"icon\" (digits) keys on buttons: when editing an existing config keep them exactly as they are, and never invent new ones."""
SYSTEM_PROMPT = (_SP_BASE.replace("@@PAY@@", ("\n" + """
PAYMENTS (Telegram Stars)
- A button can take payment in Telegram Stars (digital goods, VIP access, paid content, tips, donations, credits inside the bot): {"text": "خرید اشتراک", "pay": {"stars": 50, "title": "اشتراک ویژه", "desc": "دسترسی یک‌ماهه", "text": "پرداخت انجام شد، ممنون!", "goto": "vip_home"}, "do": [{"op": "set", "var": "vip", "value": "1"}]}
- "stars": whole number 1-10000. "do" runs ONLY after the payment succeeded (set a vip flag, add credits...). "text" is shown after success, "goto" is the node shown next. A pay button has no goto/url of its own. Use "when" on content and buttons so only paid users see them. Each product or plan is one pay button.
- Use the price the user gave; if none, use a placeholder number and say so in "thinking". In "thinking" mention that Stars go to the owner's Telegram balance, that the owner sees every payment in the bot chat, can list them with /payments and refund with /refund CODE, and that users reach payment support with /paysupport.
- Do not use pay buttons for physical goods; for those use an order form with ticket.
""") if PAYMENTS else "")
                 .replace("@@PAYLIM@@", "(only Telegram Stars)" if PAYMENTS else "of any kind")
                 .replace("@@PAYMAP@@", ", pay for Telegram Stars payments" if PAYMENTS else "")
                 .replace("@@DBMAP@@", ""))

# رجیستری قابلیت‌ها به دستورالعمل چسبانده می‌شود تا AI فقط قابلیت‌های واقعی موتور را بسازد
import caps as _caps_mod
SYSTEM_PROMPT += "\n\nCAPABILITIES REGISTRY (single source of truth — build ONLY with these):\n" + _caps_mod.caps_ai_text()
EXT_API = os.environ.get("EXT_API", "1").strip() != "0"     # اکشن fetch (اتصال به API بیرونی)؛ ۰ = خاموش
EXT_API_DAILY = _int("EXT_API_DAILY", 200)                  # سقف روزانه‌ی fetch هر ربات
if EXT_API:
    SYSTEM_PROMPT = SYSTEM_PROMPT.replace("@@APION@@", "").replace("@@APIOFF@@", "")
else:
    # سرویس خاموشه: خطِ اکشن fetch و کل بخش EXTERNAL API از دستورالعمل حذف می‌شه
    SYSTEM_PROMPT = re.sub(r"\nEXTERNAL API \(.*?@@APIOFF@@", "",
                           "\n".join(l for l in SYSTEM_PROMPT.splitlines() if "see EXTERNAL API" not in l), flags=re.S)


ID_RE = re.compile(r"^[a-z0-9_]{1,30}$")
CMD_RE = re.compile(r"^[a-z0-9_]{1,30}$")
TG_NAME_RE = re.compile(r"^@?[A-Za-z][A-Za-z0-9_]{4,31}$")


# ───────────────────────── متغیرها، شرط‌ها و اکشن‌ها ─────────────────────────
VAR_RE = re.compile(r"^[a-z][a-z0-9_]{0,19}$")
PH_RE = re.compile(r"\{([a-z][a-z0-9_]{0,19})(?:\|([^{}]{0,60}))?\}")
MAX_VARS = 40
MAX_HOPS = 5
# متغیرهای آماده‌ی تلگرام (فقط‌خواندنی)
BUILTINS = ("name", "first_name", "last_name", "full_name", "username", "id", "lang", "premium", "is_owner", "is_admin",
            "bot_name", "bot_username", "text", "param", "visits", "refs", "ref_link", "date", "time", "hour", "weekday", "ticket_no")
OPS = ("==", "!=", ">", ">=", "<", "<=", "contains", "empty", "filled", "sub")
OP_ALIASES = {"=": "==", "eq": "==", "ne": "!=", "gt": ">", "gte": ">=", "lt": "<", "lte": "<="}
ACT_OPS = ("set", "add", "clear", "random", "notify", "remind",
           "dice", "pick", "db_add", "db_get", "db_set", "db_inc", "db_del", "fetch", "game_play",
           "calc", "disc", "sub_add", "sub_del")
F_TYPES = ("text", "number", "phone", "email", "photo", "photo_optional")


# ───────────────────────── جدول داده‌ی رکوردی، اعتبارسنج و بازرس کانفیگ ─────────────────────────
TAB_RE = re.compile(r"^[a-z][a-z0-9_]{0,15}$")
DICE_EMOJIS = {"🎲": 6, "🎯": 6, "🏀": 5, "⚽": 5, "🎳": 6, "🎰": 64}   # سقف عدد هر تاس تلگرام
REC_BUILTINS = ("n", "u")      # فیلدهای آماده‌ی رکورد: شماره‌ی ردیف و آیدی صاحبش
MAX_TABLES = 6                 # حداکثر جدول داده‌ی هر ربات
MAX_REC_FIELDS = 12            # حداکثر فیلد هر رکورد
MAX_REC_VAL = 200              # سقف طول هر مقدار
MAX_RECORDS_USER = 100         # حداکثر رکورد هر کاربر در هر جدول
MAX_RECORDS_SHARED = 500       # حداکثر رکورد مشترک هر جدول
_PRIV_HOST = re.compile(r"^(localhost|.*\.local|.*\.internal|127\.|10\.|192\.168\.|169\.254\.|172\.(1[6-9]|2\d|3[01])\.|0\.|::1)")


def norm_url(v):
    """@channel / t.me/x / https://... → https URL معتبر (یا None)"""
    v = str(v or "").strip()
    if TG_NAME_RE.match(v):
        return "https://t.me/" + v.lstrip("@")
    if re.match(r"^(t\.me|telegram\.me)/", v, re.I):
        v = "https://" + v
    if v.startswith("https://") and len(v) > 12 and not re.search(r"\s", v):
        return v[:500]
    return None


def to_num(s):
    """رشته → عدد (ارقام فارسی/عربی هم قبول)؛ نامعتبر = None"""
    try:
        x = float(str(s).translate(_DIG).replace(",", "").replace("٫", ".").strip())
    except (ValueError, TypeError):
        return None
    return x if math.isfinite(x) else None


def fmt_num(x):
    x = max(-1e12, min(1e12, x))
    return str(int(x)) if x == int(x) else ("%.6f" % x).rstrip("0").rstrip(".")


# ───────────────────────── ارزیاب امنِ عبارت حسابی (بدون eval) ─────────────────────────
_CALC_OPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)


def safe_calc(expr):
    """عبارت حسابی امن: فقط عدد، + - * / // % ** و پرانتز (بدون eval و بدون نام و تابع). خطا/حمله = None"""
    def ev(n, d):
        if d > 24:
            return None
        if isinstance(n, ast.Expression):
            return ev(n.body, d + 1)
        if isinstance(n, ast.Constant):
            return n.value if isinstance(n.value, (int, float)) and not isinstance(n.value, bool) else None
        if isinstance(n, ast.BinOp) and type(n.op) in _CALC_OPS:
            x, y = ev(n.left, d + 1), ev(n.right, d + 1)
            if x is None or y is None:
                return None
            try:
                if type(n.op) in (ast.Div, ast.FloorDiv, ast.Mod) and y == 0:
                    return None
                if type(n.op) is ast.Pow and abs(y) > 64:
                    return None
                if type(n.op) is ast.Add:
                    v = x + y
                elif type(n.op) is ast.Sub:
                    v = x - y
                elif type(n.op) is ast.Mult:
                    v = x * y
                elif type(n.op) is ast.Div:
                    v = x / y
                elif type(n.op) is ast.FloorDiv:
                    v = x // y
                elif type(n.op) is ast.Mod:
                    v = x % y
                else:
                    v = x ** y
            except (OverflowError, ZeroDivisionError, ValueError):
                return None
            return v if math.isfinite(v) else None
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.UAdd, ast.USub)):
            x = ev(n.operand, d + 1)
            if x is None:
                return None
            return -x if isinstance(n.op, ast.USub) else x
        return None

    try:
        tree = ast.parse(str(expr or "").strip(), mode="eval")
    except (SyntaxError, ValueError, RecursionError):
        return None
    v = ev(tree, 0)
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer() and abs(v) <= 1e15:
        v = int(v)
    return fmt_num(v)


def clean_cond(c, used, nums, bad, depth=0):
    """شرط رو پاک‌سازی می‌کنه؛ نامعتبر = None"""
    if not isinstance(c, dict) or depth > 3:
        bad("یکی از شرط‌ها ساختار معتبری نداره")
        return None
    for key in ("all", "any"):
        if isinstance(c.get(key), list):
            subs = [x for x in (clean_cond(s, used, nums, bad, depth + 1) for s in c[key][:6]) if x]
            return {key: subs} if subs else None
    if "not" in c:
        s = clean_cond(c["not"], used, nums, bad, depth + 1)
        return {"not": s} if s else None
    name = str(c.get("var") or "").strip().lower()
    op = str(c.get("op") or "==").strip()
    op = OP_ALIASES.get(op, op)
    if op == "sub":                      # شرط اشتراک دوره: پلن لازم است، متغیر نه
        return {"op": "sub", "plan": re.sub(r"[^a-z0-9_]", "", str(c.get("plan") or "").lower())[:16]}
    if not (name in BUILTINS or VAR_RE.match(name)):
        bad(f"نام متغیر «{name}» در شرط معتبر نیست (حروف انگلیسی کوچک، عدد و _)")
        return None
    if op not in OPS:
        bad(f"عملگر شرط «{op}» معتبر نیست")
        return None
    if name not in BUILTINS:
        used.add(name)
        if op in (">", ">=", "<", "<="):
            nums.add(name)
    out = {"var": name, "op": op}
    if op not in ("empty", "filled"):
        out["value"] = str(c.get("value", ""))[:100]
    return out


def _reg_tab(tables, tab, fields):
    """ثبت جدول و فیلدهایش (برای سقف تعداد جدول‌ها و متغیرهای db_get)"""
    fs = tables["tabs"].setdefault(tab, set())
    fs.update(f for f in fields if VAR_RE.match(f) and f not in BUILTINS)


def clean_rec_cond(c, bad):
    """شرط ساده روی فیلدهای رکورد (when برای db_* و list)؛ نامعتبر = None"""
    if c is None:
        return None
    if not isinstance(c, dict) or c.get("all") or c.get("any") or c.get("not"):
        bad("شرطِ جدول داده باید یه شرط ساده باشه (فیلد، عملگر، مقدار)")
        return None
    f = str(c.get("var") or "").strip().lower()
    op = str(c.get("op") or "==").strip()
    op = OP_ALIASES.get(op, op)
    if op == "sub":
        bad("شرط «اشتراک دوره» فقط در «وقتی/اگه» جریان کار می‌کنه، نه در شرط جدول")
        return None
    if not (VAR_RE.match(f) or f in REC_BUILTINS):
        bad(f"نام فیلد «{f}» در شرط جدول داده معتبر نیست")
        return None
    if op not in OPS:
        bad(f"عملگر شرط «{op}» معتبر نیست")
        return None
    out = {"var": f, "op": op}
    if op not in ("empty", "filled"):
        out["value"] = str(c.get("value", ""))[:100]
    return out


def _clean_new_action(op, a, used, nums, bad, tables):
    """اکشن‌های بازی و پایگاه داده‌ی رکوردی (dice / pick / fetch / db_*)؛ نامعتبر = None"""
    def var_of():
        name = str(a.get("var") or "").strip().lower()
        if not VAR_RE.match(name) or name in BUILTINS:
            bad(f"نام متغیر «{name}» برای اکشن معتبر نیست (حروف انگلیسی کوچک، عدد و _ و نباید اسم متغیرهای آماده باشه)")
            return None
        return name
    if op == "dice":
        name = var_of()
        if not name:
            return None
        em = str(a.get("emoji") or "🎲").strip()
        if em not in DICE_EMOJIS:
            bad("ایموجی تاس باید یکی از 🎲 🎯 🏀 ⚽ 🎳 🎰 باشه")
            return None
        used.add(name)
        nums.add(name)
        return {"op": "dice", "var": name, "emoji": em}
    if op == "pick":
        name = var_of()
        if not name:
            return None
        v = str(a.get("value") or "").strip()[:300]
        if len([x for x in v.split("|") if x.strip()]) < 2:
            bad("گزینه‌های انتخاب تصادفی رو با | از هم جدا کن (حداقل دو گزینه)")
            return None
        used.add(name)
        return {"op": "pick", "var": name, "value": v}
    if op == "game_play":
        # شروع یکی از بازی‌های آماده (مرکز بازی)؛ فقط بازی‌های موجود در رجیستری
        import caps as _caps_mod
        gids = {g["k"] for g in _caps_mod.CAPS_GAMES}
        gm = str(a.get("game") or "").strip().lower()
        if gm not in gids:
            bad("بازی «%s» وجود نداره؛ بازی‌های موجود: %s" % (gm or "؟", "، ".join(sorted(gids))))
            return None
        return {"op": "game_play", "game": gm}
    if op == "fetch":
        if not EXT_API:
            bad("اتصال به API بیرونی در این سرویس فعال نیست")
            return None
        name = var_of()
        if not name:
            return None
        u = str(a.get("url") or "").strip()[:500]
        host = ""
        try:
            host = (urlparse(u).hostname or "").lower()
        except Exception:
            host = ""
        if not u.startswith("https://") or not host or ":" in host or _PRIV_HOST.match(host):
            bad("آدرس fetch باید یه لینک https عمومی باشه (نه آدرس داخلی)")
            return None
        used.add(name)
        it = {"op": "fetch", "var": name, "url": u}
        pk = re.sub(r"[^A-Za-z0-9_.\-]", "", str(a.get("pick") or ""))[:80]
        if pk:
            it["pick"] = pk
        return it
    # ── اکشن‌های جدول داده ──
    tab = str(a.get("table") or "").strip().lower()
    if not TAB_RE.match(tab):
        bad(f"نام جدول «{tab}» معتبر نیست (حروف انگلیسی کوچک، عدد و _)")
        return None
    if tab not in tables["tabs"] and len(tables["tabs"]) >= MAX_TABLES:
        bad(f"حداکثر {MAX_TABLES} جدول داده می‌تونی داشته باشی")
        return None
    scope = "all" if a.get("scope") in ("all", "shared", True) else "my"
    when = clean_rec_cond(a.get("when"), bad)
    it = {"op": op, "table": tab}
    if scope == "all":
        it["scope"] = "all"
    if when:
        it["when"] = when
    if op == "db_get":
        pfx = str(a.get("var") or "").strip().lower()
        if pfx and (not VAR_RE.match(pfx) or pfx in BUILTINS):
            bad(f"پیشوند متغیر «{pfx}» برای خواندن جدول معتبر نیست")
            return None
        if pfx:
            it["var"] = pfx
        tables["gets"].append((pfx, tab))
        _reg_tab(tables, tab, [])
        return it
    if op == "db_del":
        _reg_tab(tables, tab, [])
        return it
    if op == "db_inc":
        k = str(a.get("var") or a.get("field") or "").strip().lower()
        if not VAR_RE.match(k) or k in BUILTINS:
            bad(f"نام فیلد عددی «{k}» معتبر نیست")
            return None
        v = (str(a.get("value", a.get("by", "1"))).strip()[:100]) or "1"
        if v != "1" and to_num(v) is None and not PH_RE.search(v):
            bad(f"مقدار افزایش فیلد «{k}» باید عدد باشه")
            return None
        it["var"], it["value"] = k, v
        if a.get("upsert"):
            it["upsert"] = True
        _reg_tab(tables, tab, [k])
        return it
    # db_add / db_set
    data = {}
    raw = a.get("data") if isinstance(a.get("data"), dict) else {}
    for k, v in list(raw.items())[:MAX_REC_FIELDS]:
        k = str(k).strip().lower()
        if not VAR_RE.match(k) or k in BUILTINS:
            bad(f"نام فیلد «{k}» در جدول «{tab}» معتبر نیست")
            continue
        data[k] = str(v if v is not None else "").strip()[:MAX_REC_VAL]
    if not data:
        bad(f"اکشن {op} باید حداقل یک فیلد داشته باشه: «data»: {{\"نام‌فیلد\": \"مقدار\"}}")
        return None
    it["data"] = data
    if op == "db_set" and a.get("upsert"):
        it["upsert"] = True
    _reg_tab(tables, tab, data.keys())
    return it


def clean_actions(lst, used, nums, bad, valid=None, tables=None):
    tables = tables if tables is not None else {"tabs": {}, "gets": []}
    out = []
    for a in (lst if isinstance(lst, list) else [])[:6]:
        if not isinstance(a, dict):
            continue
        op = str(a.get("op") or "").strip().lower()
        if op not in ACT_OPS:
            bad(f"نوع اکشن «{op}» معتبر نیست")
            continue
        if op in ("dice", "pick", "fetch", "db_add", "db_get", "db_set", "db_inc", "db_del"):
            it = _clean_new_action(op, a, used, nums, bad, tables)
            if it:
                out.append(it)
            continue
        if op == "calc":                     # محاسبه‌ی امن عبارت حسابی (بدون eval)
            name = str(a.get("var") or "").strip().lower()
            if not VAR_RE.match(name) or name in BUILTINS:
                bad(f"نام متغیر «{name}» برای محاسبه معتبر نیست")
                continue
            v = str(a.get("value", "")).strip()[:80]
            if not v or safe_calc(PH_RE.sub("1", v)) is None:
                bad(f"عبارت محاسبه برای «{name}» معتبر نیست؛ فقط عدد، + - * / و پرانتز (متغیر با {{}})")
                continue
            used.add(name)
            nums.add(name)
            out.append({"op": "calc", "var": name, "value": v})
            continue
        if op == "disc":                     # بررسی کد تخفیف: {var}_off قیمت بعد تخفیف، {var}_save سود
            name = str(a.get("var") or "").strip().lower()
            if not VAR_RE.match(name) or name in BUILTINS:
                bad(f"نام متغیر «{name}» برای کد تخفیف معتبر نیست")
                continue
            price = str(a.get("price", "")).strip()[:40]
            if to_num(price) is None and not PH_RE.search(price):
                bad("قیمت پایه‌ی کد تخفیف باید عدد یا متغیر (مثل {price}) باشه")
                continue
            used.add(name)
            nums.add(name)
            out.append({"op": "disc", "var": name, "price": price or "0"})
            continue
        if op in ("sub_add", "sub_del"):     # اشتراک دوره
            plan = re.sub(r"[^a-z0-9_]", "", str(a.get("plan") or "vip").lower())[:16] or "vip"
            item = {"op": op, "plan": plan}
            name = str(a.get("var") or "").strip().lower()
            if VAR_RE.match(name) and name not in BUILTINS:
                item["var"] = name
                if op == "sub_add":
                    used.add(name)
            if op == "sub_add":
                days = str(a.get("days", 30)).strip()[:20]
                if to_num(days) is None and not PH_RE.search(days):
                    days = "30"
                item["days"] = days or "30"
            out.append(item)
            continue
        if op == "notify":
            v = str(a.get("value") or "").strip()[:500]
            if v:
                out.append({"op": "notify", "value": v})
            else:
                bad("متن اعلان (notify) خالیه")
            continue
        if op == "remind":
            v = str(a.get("value") or "").strip()[:500]
            try:
                mins = int(str(a.get("minutes", a.get("after", 60))).translate(_DIG))
            except (TypeError, ValueError):
                mins = 0
            if not 1 <= mins <= 43200:
                bad("زمان یادآور (minutes) باید بین ۱ تا ۴۳۲۰۰ دقیقه (۳۰ روز) باشه")
                continue
            g = str(a.get("goto") or "")
            if g and not (valid and g in valid):
                bad(f"بخش مقصد یادآور «{g}» وجود نداره")
                g = ""
            if not v and not g:
                bad("یادآور باید متن یا بخش مقصد داشته باشه")
                continue
            item = {"op": "remind", "minutes": mins}
            if v:
                item["value"] = v
            if g:
                item["goto"] = g
            key = re.sub(r"[^a-z0-9_]", "", str(a.get("key") or "").lower())[:20]
            if key:
                item["key"] = key
            out.append(item)
            continue
        name = str(a.get("var") or "").strip().lower()
        if not VAR_RE.match(name) or name in BUILTINS:
            bad(f"نام متغیر «{name}» برای اکشن معتبر نیست (حروف انگلیسی کوچک، عدد و _ و نباید اسم متغیرهای آماده باشه)")
            continue
        item = {"op": op, "var": name}
        if op != "clear":
            v = str(a.get("value", "")).strip()[:100]
            if op == "add":
                rg = re.fullmatch(r"(\d{1,9})\s*-\s*(\d{1,9})", v.translate(_DIG))
                if rg and int(rg.group(1)) <= int(rg.group(2)):
                    v = f"{int(rg.group(1))}-{int(rg.group(2))}"          # امتیاز تصادفی در بازه
                elif v == "":
                    v = "1"
                elif to_num(v) is None and not PH_RE.search(v):
                    bad(f"مقدار اکشن جمع برای «{name}» باید عدد باشه")
                    continue
            elif op == "random":
                m = re.fullmatch(r"(\d{1,9})\s*-\s*(\d{1,9})", v.translate(_DIG))
                if not m or int(m.group(1)) > int(m.group(2)):
                    bad(f"بازه‌ی عدد تصادفی «{name}» باید مثل 1-6 باشه")
                    continue
                v = f"{int(m.group(1))}-{int(m.group(2))}"
            item["value"] = v
        used.add(name)
        if op in ("add", "random"):
            nums.add(name)
        out.append(item)
    return out


def clean_pay(pay, label, valid, bad):
    """دکمه‌ی پرداخت با ستاره‌ی تلگرام (XTR)؛ نامعتبر = None"""
    if not PAYMENTS:
        bad("پرداخت با ستاره در این سرویس فعال نیست")
        return None
    try:
        stars = int(str(pay.get("stars", 0)).translate(_DIG))
    except (TypeError, ValueError):
        stars = 0
    if not 1 <= stars <= MAX_STARS:
        bad(f"مبلغ دکمه‌ی پرداخت «{label}» باید عدد صحیح بین ۱ تا {MAX_STARS} ستاره باشه")
        return None
    title = (str(pay.get("title") or "").strip() or label)[:32]
    p = {"stars": stars, "title": title, "desc": (str(pay.get("desc") or "").strip() or title)[:255]}
    tx = str(pay.get("text") or "").strip()[:300]
    if tx:
        p["text"] = tx
    g = str(pay.get("goto") or "")
    if g:
        if g in valid:
            p["goto"] = g
        else:
            bad(f"بخش بعد از پرداختِ «{label}» وجود نداره")
    return {"text": label, "pay": p}


def clean_join(j, bad, where=""):  # متن پیام عضویت: HTML تلگرام مجازه
    """عضویت اجباری (سراسری، روی یک بخش یا روی یک دکمه): تا ۳ کانال عمومی + پیام درخواست"""
    if not isinstance(j, dict):
        return None
    chans, raw = [], j.get("channels")
    for c in (raw if isinstance(raw, list) else [])[:3]:
        c = re.sub(r"^(https?://)?(t\.me|telegram\.me)/", "", str(c).strip(), flags=re.I).lstrip("@")
        if re.match(r"^[A-Za-z][A-Za-z0-9_]{4,31}$", c):
            if c not in chans:
                chans.append(c)
        else:
            bad(f"آیدی کانال «{c}» معتبر نیست{where}")
    if not chans:
        return None
    return {"channels": chans,
            "text": str(j.get("text") or "برای استفاده از ربات اول باید عضو کانال بشی.").strip()[:500]}


MOD_LOCKS = {"link": "لینک", "forward": "فوروارد", "photo": "عکس", "video": "ویدیو", "sticker": "استیکر", "voice": "ویس", "document": "فایل",
             "contact": "مخاطب", "mention": "منشن @", "animation": "گیف", "audio": "موزیک", "poll": "نظرسنجی", "location": "موقعیت", "via_bot": "ربات اینلاین"}
MOD_CLEAN = {"join": "پیام ورود", "leave": "پیام خروج", "pin": "پیام سنجاق", "title": "تغییر نام و عکس گروه"}
MOD_ACTIONS = ("warn", "mute", "delete")
MOD_THEN = ("mute", "ban", "kick")
CHAN_RE = re.compile(r"^(@[A-Za-z][A-Za-z0-9_]{4,31}|-100\d{5,15})$")


def _mnum(v, lo, hi, d):
    try:
        return max(lo, min(hi, int(float(str(v).translate(_DIG).strip()))))
    except (TypeError, ValueError):
        return d


def clean_mod(m, bad):
    """تنظیمات مدیریت گروه و کانال (cfg["mod"]) رو تمیز می‌کنه"""
    if not isinstance(m, dict):
        return None
    o = {}
    for k, lim in (("welcome", 1000), ("goodbye", 500), ("rules", 2000)):
        v = str(m.get(k) or "").strip()[:lim]
        if v:
            o[k] = v
    if o.get("welcome"):
        o["welcome_del"] = _mnum(m.get("welcome_del"), 0, 3600, 60)
    cp = m.get("captcha")
    if isinstance(cp, dict) and cp.get("on"):
        o["captcha"] = {"on": True, "mins": _mnum(cp.get("mins"), 1, 30, 3)}
    lk = [x for x in (m.get("lock") if isinstance(m.get("lock"), list) else []) if x in MOD_LOCKS]
    if lk:
        o["lock"] = list(dict.fromkeys(lk))
    ws = []
    for w in (m.get("words") if isinstance(m.get("words"), list) else [])[:60]:
        w = str(w).strip().lower()[:30]
        if w and w not in ws:
            ws.append(w)
    if ws:
        o["words"] = ws
    fl = m.get("flood")
    if isinstance(fl, dict) and _mnum(fl.get("n"), 0, 20, 0) >= 2:
        o["flood"] = {"n": _mnum(fl.get("n"), 2, 20, 6), "secs": _mnum(fl.get("secs"), 2, 60, 8)}
    o["action"] = m.get("action") if m.get("action") in MOD_ACTIONS else "warn"
    w = m.get("warns") if isinstance(m.get("warns"), dict) else {}
    o["warns"] = {"max": _mnum(w.get("max"), 1, 10, 3), "then": w.get("then") if w.get("then") in MOD_THEN else "mute", "mins": _mnum(w.get("mins"), 1, 10080, 60)}
    cl = [x for x in (m.get("clean") if isinstance(m.get("clean"), list) else []) if x in MOD_CLEAN]
    if cl:
        o["clean"] = list(dict.fromkeys(cl))
    o["report"] = m.get("report") is not False
    ch = m.get("channel")
    if isinstance(ch, dict):
        cid = str(ch.get("id") or "").strip()
        if cid and not CHAN_RE.match(cid):
            bad(f"آیدی کانال «{cid}» معتبر نیست؛ مثل @mychannel یا -1001234567890")
            cid = ""
        c = {}
        if cid:
            c["id"] = cid
        bt = ch.get("button") if isinstance(ch.get("button"), dict) else {}
        url = norm_url(bt.get("url"))
        txt = str(bt.get("text") or "").strip()[:30]
        if txt and url:
            c["button"] = {"text": txt, "url": url}
        rc = str(ch.get("react") or "").strip()[:8]
        if rc:
            c["react"] = rc
        if c:
            o["channel"] = c
    return o


BTN_STYLES = ("primary", "success", "danger")   # آبی، سبز، قرمز
GRP_ON = ("contains", "exact", "starts", "command")
# reaction: واکنش ایموجی؛ mention: منشن‌کردن ربات — بعد از ماشه‌های معمولی اجرا می‌شوند
MAX_TRIGGERS = 20


def clean_group(g, used, nums, bad, valid, tables, gl):
    """ماشه‌های گروه (cfg["group"]): وقتی عضوی توی گروه کلمه یا دستور خاصی فرستاد ← پاسخ + اکشن (امتیاز، رندوم، جدول برترین‌ها)"""
    if not isinstance(g, dict):
        return None
    out = []
    for t in (g.get("triggers") if isinstance(g.get("triggers"), list) else [])[:MAX_TRIGGERS]:
        if not isinstance(t, dict):
            continue
        k = str(t.get("on") or "contains").strip().lower()
        k = k if k in GRP_ON + ("reaction", "mention") else "contains"
        raw = t.get("words") if isinstance(t.get("words"), list) else re.split(r"[,،\n]+", str(t.get("words") or ""))
        ws = []
        for w in raw[:10]:
            w = str(w).strip()[:40]
            if k == "command":
                w = re.sub(r"[^\w]", "", w.lstrip("/").lower())
            if w and w not in ws:
                ws.append(w)
        if not ws and k != "mention":          # منشن بدون کلمه هم معتبر است (منشن‌کردن خود ربات)
            bad("یکی از ماشه‌های گروه کلمه یا دستور نداره")
            continue
        o = {"on": k, "words": ws}
        reply = str(t.get("reply") or "").strip()[:1500]
        if reply:
            o["reply"] = reply
        acts = clean_actions(t.get("do"), used, nums, bad, valid, tables) if t.get("do") else []
        if acts:
            o["do"] = acts
        bd = t.get("board")
        if isinstance(bd, dict):
            bv = str(bd.get("var") or "").strip().lower()
            if bv == "refs" or (VAR_RE.match(bv) and bv not in BUILTINS and bv not in gl):
                o["board"] = {"var": bv, "top": _mnum(bd.get("top"), 3, 20, 10)}
                lab = str(bd.get("label") or "").strip()[:30]
                if lab:
                    o["board"]["label"] = lab
                if bv != "refs":
                    used.add(bv)
                    nums.add(bv)
            else:
                bad("متغیر جدول برترین‌های یک ماشه‌ی گروه باید یه متغیر شخصیِ عددی باشه")
        if t.get("ai"):
            na = str(t.get("ai") or "")
            if na in valid and valid[na][0].get("ai"):
                o["ai"] = na
            else:
                bad("فراخوانی عاملِ یک ماشه باید به بخشِ گفتگوی هوشمند وصل باشد")
        if not (o.get("reply") or o.get("do") or o.get("board") or o.get("ai")):
            bad("یکی از ماشه‌های گروه نه پاسخ داره نه اکشن")
            continue
        if t.get("when"):
            w = clean_cond(t["when"], used, nums, bad)
            if w:
                o["when"] = w
        cd = _mnum(t.get("cooldown"), 0, 86400, 0)
        if cd:
            o["cooldown"] = cd
        ttl = _mnum(t.get("ttl"), 0, 3600, 0)
        if ttl:
            o["ttl"] = ttl
        if str(t.get("to") or "") == "replied":
            o["to"] = "replied"
        if t.get("delete"):
            o["delete"] = True
        out.append(o)
    return {"triggers": out} if out else None


def sanitize(cfg, strict=False, media=None, warns=None, nodes_cap=None):
    """strict=True (ویرایش دستی): خطا می‌ده.  strict=False (خروجی AI): تا جای ممکن خودش درست می‌کنه.
    media = مجموعه‌ی شناسه‌ی رسانه‌هایی که مال خود کاربره؛ بقیه بی‌صدا حذف می‌شن
    nodes_cap = سقف بخش‌ها (پلن‌محور)؛ خالی = MAX_NODES"""
    media = media or set()
    if not isinstance(cfg, dict) or not isinstance(cfg.get("nodes"), dict):
        raise ValueError("ساختار خروجی معتبر نیست")
    try:
        cap_n = max(1, int(nodes_cap)) if nodes_cap else MAX_NODES
    except (TypeError, ValueError):
        cap_n = MAX_NODES
    nodes_in = cfg["nodes"]
    if not (1 <= len(nodes_in) <= cap_n):
        raise ValueError(f"تعداد بخش‌ها باید بین ۱ تا {cap_n} باشه")

    def bad(msg):
        if strict:
            raise ValueError(msg)
        if warns is not None and len(warns) < 12 and msg not in warns:
            warns.append(msg)            # چیزی که بی‌صدا حذف/اصلاح شد؛ برای بازخورد به هوش مصنوعی

    # متغیرهای مشترک بین همه‌ی کاربرها (شمارنده‌ها، رأی‌گیری، موجودی مشترک)
    gl = {}
    gd = cfg.get("globals")
    for k, v in (gd.items() if isinstance(gd, dict) else []):
        k = str(k).strip().lower()
        if VAR_RE.match(k) and k not in BUILTINS and len(gl) < MAX_GLOBALS:
            gl[k] = str(v if v is not None else "")[:100]
        else:
            bad(f"نام یا تعداد متغیر مشترک «{k}» معتبر نیست (حروف انگلیسی کوچک، عدد و _، حداکثر {MAX_GLOBALS} تا)")

    used, nums = set(), set()      # متغیرهایی که جایی استفاده شدن / مقدار عددی دارن
    tables = {"tabs": {}, "gets": []}      # جدول‌های داده (db_*) و جای خواندن‌هاشون
    valid = {}
    for nid, n in nodes_in.items():
        nid = str(nid)
        if not ID_RE.match(nid) or not isinstance(n, dict):
            bad("شناسه‌ی یکی از بخش‌ها نامعتبره"); continue
        text = str(n.get("text", "")).strip()[:3500]
        if not text:
            bad(f"بخش «{nid}» متن نداره"); continue
        valid[nid] = (n, text)
    if not valid:
        raise ValueError("هیچ بخش معتبری وجود نداره")

    nodes = {}
    for nid, (n, text) in valid.items():
        # قانون ۲.۴: متغیرهای داخل متن بخش/دکمه/پیام پایان نیز باید تعریف شوند؛
        # جاافتاده‌ها به‌صورت قطعی تعریف و با warn آشکار می‌شوند (نادیده گرفته نمی‌شوند)
        _ph = [m.group(1) for m in PH_RE.finditer(text)]
        _ph += [m.group(1) for m in PH_RE.finditer(str(n.get("done") or ""))]
        for row in (n.get("buttons") or []):
            for b in (row if isinstance(row, list) else [row]):
                if isinstance(b, dict):
                    _ph += [m.group(1) for m in PH_RE.finditer(str(b.get("text") or ""))]
        for k in _ph:
            if VAR_RE.match(k) and k not in BUILTINS and k not in gl:
                used.add(k)
        rows = []
        for row in (n.get("buttons") or [])[:6]:
            r = []
            for b in (row if isinstance(row, list) else [row])[:3]:
                if not isinstance(b, dict):
                    continue
                label = str(b.get("text", "")).strip()[:40]
                if not label:
                    bad(f"بخش «{nid}» یه دکمه‌ی بدون متن داره"); continue
                it = None
                g = str(b.get("goto") or "")
                if isinstance(b.get("pay"), dict):
                    it = clean_pay(b["pay"], label, valid, bad)
                elif str(b.get("contact") or ""):
                    it = {"text": label, "contact": True, "kb": "reply"}       # تلگرام: فقط در کیبورد پایین چت
                elif str(b.get("location") or ""):
                    it = {"text": label, "location": True, "kb": "reply"}
                elif str(b.get("inline") or "").strip():
                    it = {"text": label, "inline": str(b["inline"]).strip()[:64]}
                elif b.get("app") is not None:      # دکمه‌ی «باز کردن مینی‌اپ»؛ مقدار = صفحه‌ی شروع اختیاری
                    ap = b.get("app")
                    ap = "1" if ap in (True, 1, "1", "") else str(ap).strip()
                    if ap and not ID_RE.match(ap):
                        bad(f"صفحه‌ی دکمه‌ی «{label}» معتبر نیست (شناسه‌ی صفحه‌ی مینی‌اپ)")
                        ap = "1"
                    it = {"text": label, "app": ap or "1"}
                elif g:
                    if g in valid:
                        it = {"text": label, "goto": g}
                    else:
                        bad(f"دکمه‌ی «{label}» به بخش ناموجود وصله")
                elif str(b.get("alert") or "").strip():
                    it = {"text": label, "alert": str(b["alert"]).strip()[:200]}
                elif str(b.get("copy") or "").strip():
                    it = {"text": label, "copy": str(b["copy"]).strip()[:256]}
                elif b.get("share"):
                    sv = b["share"]
                    sv = sv.strip() if isinstance(sv, str) and sv.strip().lower() != "true" else ""
                    it = {"text": label, "share": (sv or "بیا این ربات رو ببین")[:200]}
                else:
                    u = norm_url(b.get("url"))
                    if u:
                        it = {"text": label, "url": u}
                    else:
                        bad(f"لینک/آیدی دکمه‌ی «{label}» معتبر نیست (باید https:// یا @آیدی باشه)")
                if it is None:
                    continue
                if b.get("when"):
                    w = clean_cond(b["when"], used, nums, bad)
                    if w:
                        it["when"] = w
                if b.get("join"):
                    if "goto" in it or "alert" in it or "pay" in it:
                        bj = clean_join(b["join"], bad, f" (دکمه‌ی «{label}»)")
                        if bj:
                            it["join"] = bj
                    else:
                        bad(f"عضویت اجباری فقط روی دکمه‌های «رفتن به بخش»، «پیام پاپ‌آپ» و «پرداخت» کار می‌کنه (دکمه‌ی «{label}»)")
                if b.get("do"):
                    if "goto" in it or "alert" in it or "pay" in it:
                        acts = clean_actions(b["do"], used, nums, bad, valid, tables)
                        if acts:
                            it["do"] = acts
                    else:
                        bad(f"اکشن فقط روی دکمه‌های «رفتن به بخش»، «پیام پاپ‌آپ» و «پرداخت» کار می‌کنه (دکمه‌ی «{label}»)")
                if "app" not in it and (b.get("kb") == "reply" or n.get("kb") == "reply"):      # دکمه‌ی مینی‌اپ فقط شیشه‌ای می‌شود؛ کیبورد پایین چت web_app ندارد
                    it["kb"] = "reply"                                    # کیبورد پایین چت؛ بدونش = دکمه‌ی شیشه‌ای
                bst = str(b.get("style") or "").strip().lower()           # رنگ دکمه و ایموجی پرمیوم (اشتراک پرمیوم/پرو)
                if bst in BTN_STYLES:
                    it["style"] = bst
                bic = str(b.get("icon") or "").strip()
                if bic.isdigit() and len(bic) <= 32:
                    it["icon"] = bic
                r.append(it)
            if r:
                rows.append(r)
        node = {"text": text, "buttons": rows, "ask": bool(n.get("ask"))}
        title = re.sub(r"<[^>]*>", "", str(n.get("title") or "")).replace("&", "و").strip()[:30]
        if title:
            node["title"] = title
        ph = str(n.get("photo") or "").strip()
        if ph:
            if ph.startswith("https://") and not re.search(r"\s", ph) and len(ph) <= 500:
                node["photo"] = ph
            else:
                bad(f"آدرس عکس بخش «{nid}» معتبر نیست (باید لینک مستقیم https باشه)")
        raw_m = n.get("media")
        if isinstance(raw_m, dict) and norm_url(raw_m.get("url")) and "photo" not in node:
            node["photo"] = norm_url(raw_m["url"])          # سازگاری با کانفیگ‌های نسخه‌ی قبلی (media با لینک)
        mid = str(raw_m if isinstance(raw_m, str) else "").strip()
        if mid in media:
            node["media"] = mid

        # فرم: سؤال‌ها + ذخیره در متغیر + نوع پاسخ
        fl_raw = n.get("fields") if isinstance(n.get("fields"), list) else []
        sv_raw = n.get("save") if isinstance(n.get("save"), list) else []
        ty_raw = n.get("types") if isinstance(n.get("types"), list) else []
        sk_raw = n.get("skip") if isinstance(n.get("skip"), list) else []
        qs, svs, tys, sks = [], [], [], []
        for i, f in enumerate(fl_raw):
            q = str(f).strip()[:200]
            if not q or len(qs) >= 6:
                continue
            v = str(sv_raw[i]).strip().lower() if i < len(sv_raw) and sv_raw[i] else ""
            if v:
                if VAR_RE.match(v) and v not in BUILTINS:
                    used.add(v)
                else:
                    bad(f"نام متغیر «{v}» برای ذخیره‌ی پاسخ معتبر نیست"); v = ""
            t = str(ty_raw[i]).strip().lower() if i < len(ty_raw) else "text"
            if t not in F_TYPES:
                t = "text"
            if t == "number" and v:
                nums.add(v)
            skip_label = str(sk_raw[i] if i < len(sk_raw) and sk_raw[i] is not None else "").strip()[:40]
            if t == "photo_optional" and not skip_label:
                # Use the form's actual language for the default skip button.
                skip_label = "I don't have a photo" if detect_lang(text + " " + q) == "en" else "عکس ندارم"
            if t != "photo_optional":
                skip_label = ""
            qs.append(q); svs.append(v); tys.append(t); sks.append(skip_label)
        if qs:
            node["fields"], node["ask"] = qs, False
            if any(svs):
                node["save"] = svs
            if any(t != "text" for t in tys):
                node["types"] = tys
            if any(sks):
                node["skip"] = sks
                skip_labels = {x.casefold() for x in sks if x}
                if skip_labels:
                    filtered_rows = []
                    for row in node.get("buttons", []):
                        filtered = [b for b in row if not (str(b.get("text") or "").casefold() in skip_labels and "alert" in b)]
                        if filtered:
                            filtered_rows.append(filtered)
                    node["buttons"] = filtered_rows
            if n.get("silent"):
                node["silent"] = True
        ai = n.get("ai")
        if isinstance(ai, dict) and str(ai.get("prompt") or "").strip():
            if node.get("fields") or node["ask"]:
                bad(f"بخش «{nid}» نمی‌تونه هم فرم/دریافت پیام باشه هم گفتگوی هوشمند")
            else:
                try:
                    dly = int(ai.get("daily", 15))
                except (TypeError, ValueError):
                    dly = 15
                try:
                    mem = max(0, min(6, int(ai.get("memory", 3))))
                except (TypeError, ValueError):
                    mem = 3
                node["ai"] = {"prompt": str(ai["prompt"]).strip()[:1500], "daily": max(1, min(100, dly)), "memory": mem}
                sc = str(ai.get("scope") or "").strip()[:200]
                if sc:
                    node["ai"]["scope"] = sc          # گارد موضوعی: فقط این موضوع‌ها
                tls = []                              # ابزارها: جستجو در همین جدول‌های ربات (حداکثر ۳)
                for x in (ai.get("tools") if isinstance(ai.get("tools"), list) else [])[:3]:
                    t2 = str(x).strip().lower()
                    if TAB_RE.match(t2) and t2 not in tls:
                        _reg_tab(tables, t2, [])
                        tls.append(t2)
                if tls:
                    node["ai"]["tools"] = tls
        # تیکت: هر پیام/فرم این بخش یک تیکت شماره‌دار می‌شه با دکمه‌ی «پاسخ» برای صاحب ربات و پشتیبان‌ها
        tk = n.get("ticket")
        if tk:
            if node.get("fields") or node["ask"]:
                node["ticket"] = True
                tag = str(n.get("tag") or (tk if isinstance(tk, str) and tk.strip().lower() != "true" else "")).strip()[:20]
                if tag:
                    node["tag"] = tag
            else:
                bad(f"بخش «{nid}» تیکت می‌خواد ولی «دریافت پیام» (ask) یا فرم (fields) نداره")
        # نظرسنجی خودکار بعد از پیام این بخش
        pl = n.get("poll")
        if isinstance(pl, dict) and str(pl.get("q") or "").strip():
            opts = [str(x).strip()[:30] for x in (pl.get("opts") if isinstance(pl.get("opts"), list) else []) if str(x).strip()][:10]
            if len(opts) >= 2:
                node["poll"] = {"q": str(pl["q"]).strip()[:255], "opts": opts}
            else:
                bad(f"نظرسنجی بخش «{nid}» حداقل دو گزینه لازم دارد")
        # دکمه‌ها از یک لیست (با صفحه‌بندی خودکار)
        bl = n.get("btnlist")
        if isinstance(bl, dict):
            tab = str(bl.get("table") or "").strip().lower()
            if not TAB_RE.match(tab):
                bad(f"نام جدول دکمه‌های «{nid}» معتبر نیست")
            else:
                _reg_tab(tables, tab, [str(bl.get("text_f") or "text").lower()])
                o = {"table": tab, "text_f": str(bl.get("text_f") or "text").lower(), "goto": str(bl.get("goto") or "")}
                if o["goto"] not in valid:
                    bad(f"دکمه‌های لیستی بخش «{nid}» باید به یک بخش معتبر وصل باشند")
                else:
                    if bl.get("scope") in ("all", "shared", True):
                        o["scope"] = "all"
                    try:
                        o["per"] = max(2, min(5, int(float(str(bl.get("per", 4)).translate(_DIG)))))
                    except (TypeError, ValueError):
                        o["per"] = 4
                    node["btnlist"] = o
        # یادداشت خصوصی و قاب رنگی کارت (فقط داخل استودیو دیده می‌شود)
        note = str(n.get("note") or "").strip()[:100]
        if note:
            node["note"] = note
        frame = str(n.get("frame") or "").strip()
        if frame in ("red", "green", "blue", "amber", "violet"):
            node["frame"] = frame
        # جدول برترین‌ها زیر متن بخش
        bd = n.get("board")
        if isinstance(bd, dict):
            bv = str(bd.get("var") or "").strip().lower()
            if bv == "refs" or (VAR_RE.match(bv) and bv not in BUILTINS and bv not in gl):
                try:
                    topn = max(3, min(20, int(bd.get("top", 10))))
                except (TypeError, ValueError):
                    topn = 10
                node["board"] = {"var": bv, "top": topn}
                lab = str(bd.get("label") or "").strip()[:30]
                if lab:
                    node["board"]["label"] = lab
                if bv != "refs":
                    used.add(bv)
                    nums.add(bv)
            else:
                bad(f"متغیر جدول برترین‌ها در بخش «{nid}» باید یه متغیر شخصیِ عددی (یا refs) باشه")
        # فهرست رکوردهای جدول داده، زیر متن بخش (آرشیو سفارش‌ها، دیوار پیشنهادها، آخرین بازی‌ها)
        ls = n.get("list")
        if isinstance(ls, dict):
            tab = str(ls.get("table") or "").strip().lower()
            if not TAB_RE.match(tab):
                bad(f"نام جدول فهرست در بخش «{nid}» معتبر نیست (حروف انگلیسی کوچک، عدد و _)")
            else:
                _reg_tab(tables, tab, [])
                o = {"table": tab}
                if ls.get("scope") in ("all", "shared", True):
                    o["scope"] = "all"
                try:
                    o["limit"] = max(1, min(10, int(ls.get("limit", 5))))
                except (TypeError, ValueError):
                    o["limit"] = 5
                line = str(ls.get("line") or "").strip()[:200]
                if line:
                    o["line"] = line
                emp = str(ls.get("empty") or "").strip()[:200]
                if emp:
                    o["empty"] = emp
                if str(ls.get("order") or "").strip().lower() == "old":
                    o["order"] = "old"
                w = clean_rec_cond(ls.get("when"), bad)
                if w:
                    o["when"] = w
                node["list"] = o
        elif ls:
            bad(f"فهرست داده‌ی بخش «{nid}» معتبر نیست")
        if (node.get("fields") or node["ask"] or node.get("ai")) and any(b.get("kb") == "reply" for row in rows for b in row):
            for row in rows:                # کیبورد پایین چت فقط برای بخش‌های بدون ask/form/ai
                for b in row:
                    b.pop("kb", None)
            bad(f"کیبورد پایین چت روی بخش «{nid}» کار نمی‌کنه (فرم/دریافت پیام/هوش مصنوعی)؛ دکمه‌ها شیشه‌ای شدن")
        done = str(n.get("done") or "").strip()[:500]
        if done:
            node["done"] = done
        dm = str(n.get("done_media") or "").strip()
        if dm in media and (node.get("fields") or node["ask"]):
            node["done_media"] = dm
        nxt = str(n.get("next") or "")
        if nxt:
            if nxt in valid:
                node["next"] = nxt
            else:
                bad(f"بخش بعدیِ «{nid}» وجود نداره")

        # منطق: اکشن‌ها، هدایت شرطی، متن جایگزین
        acts = clean_actions(n.get("do"), used, nums, bad, valid, tables)
        if acts:
            node["do"] = acts
        route = []
        for rule in (n.get("route") if isinstance(n.get("route"), list) else [])[:5]:
            if not isinstance(rule, dict):
                continue
            w, g = clean_cond(rule.get("when"), used, nums, bad), str(rule.get("goto") or "")
            if w and g in valid:
                route.append({"when": w, "goto": g})
            else:
                bad(f"یکی از قانون‌های هدایت شرطیِ بخش «{nid}» کامل نیست")
        if route:
            node["route"] = route
        alt = []
        for rule in (n.get("alt") if isinstance(n.get("alt"), list) else [])[:4]:
            if not isinstance(rule, dict):
                continue
            w, t = clean_cond(rule.get("when"), used, nums, bad), str(rule.get("text") or "").strip()[:3500]
            if w and t:
                alt.append({"when": w, "text": t})
            else:
                bad(f"یکی از متن‌های جایگزینِ بخش «{nid}» کامل نیست")
        if alt:
            node["alt"] = alt
        nj = clean_join(n.get("join"), bad, f" (بخش «{nid}»)")
        if nj:
            node["join"] = nj
        nodes[nid] = node

    # متغیرهایی که اکشن db_get پر می‌کنه: برای هر فیلد شناخته‌شده‌ی جدول یک متغیر (پیشوند_فیلد)
    for pfx, tab in tables["gets"]:
        for f in tables["tabs"].get(tab, ()):
            v = f"{pfx}_{f}" if pfx else f
            if VAR_RE.match(v) and v not in BUILTINS:
                used.add(v)
    if len(tables["tabs"]) > MAX_TABLES:
        bad(f"حداکثر {MAX_TABLES} جدول داده می‌تونی داشته باشی")

    start = str(cfg.get("start") or "")
    if start not in nodes:
        bad("بخش شروع معتبر نیست")
        start = next(iter(nodes))
    fallback = str(cfg.get("fallback") or start)
    if fallback not in nodes:
        bad("بخش پیام‌های ناشناس معتبر نیست")
        fallback = start
    cmds = {}
    for k, v in (cfg.get("commands") or {}).items():
        k = str(k).strip().lstrip("/").lower()
        target = str(v).strip()
        # نام دستور و مقصد آن دو خطای جدا هستند؛ قبلاً مقصد ناموجود هم با پیام
        # گمراه‌کنندهٔ «نام دستور معتبر نیست» گزارش می‌شد.
        if not CMD_RE.match(k) or k == "start":
            bad(f"نام دستور «/{k}» معتبر نیست (فقط حروف انگلیسی کوچک/عدد/_ و غیر از start)")
            continue
        if target not in nodes:
            # /help یک دستور رایج تلگرامی است. اگر مدل آن را تعریف کرده اما
            # مقصدش را جا انداخته، یک صفحهٔ راهنمای امن با بازگشت به شروع بساز.
            if k == "help" and "help" not in nodes and len(nodes) < cap_n:
                nodes["help"] = {
                    "text": "راهنمای استفاده: از دکمه‌های ربات برای انتخاب قابلیت و ادامه استفاده کنید.",
                    "buttons": [[{"text": "بازگشت به شروع", "goto": start}]],
                }
                cmds[k] = "help"
                log.warning("Repaired /help command with a safe fallback node because its target was missing")
                continue
            bad(f"دستور «/{k}» از نظر نام معتبر است، اما به بخش «{target}» اشاره می‌کند که وجود ندارد")
            continue
        cmds[k] = target
    out = {"name": str(cfg.get("name") or "ربات من").strip()[:50] or "ربات من", "start": start,
           "fallback": fallback, "commands": cmds, "nodes": nodes}

    # پاداش دعوت: اکشن‌هایی که برای دعوت‌کننده اجرا می‌شن
    on_ref = clean_actions(cfg.get("on_ref"), used, nums, bad, None, tables)
    if on_ref:
        out["on_ref"] = on_ref
        rt = str(cfg.get("ref_text") or "").strip()[:500]
        if rt:
            out["ref_text"] = rt
    elif str(cfg.get("ref_text") or "").strip():
        out["ref_text"] = str(cfg["ref_text"]).strip()[:500]

    gp = clean_group(cfg.get("group"), used, nums, bad, valid, tables, gl)
    if gp:
        out["group"] = gp
        for tr in gp["triggers"]:              # متغیرهای داخل پاسخ ماشه‌ها هم باید اعلام بشن
            for m in PH_RE.finditer(tr.get("reply") or ""):
                if VAR_RE.match(m.group(1)) and m.group(1) not in BUILTINS and m.group(1) not in gl:
                    used.add(m.group(1))

    # متغیرهای اعلام‌شده (+ هر متغیری که جایی استفاده شده ولی اعلام نشده، خودکار اضافه می‌شه)
    declared = {}
    dv = cfg.get("vars")
    for k, v in (dv.items() if isinstance(dv, dict) else []):
        k = str(k).strip().lower()
        if VAR_RE.match(k) and k not in BUILTINS:
            declared[k] = str(v if v is not None else "")[:100]
        else:
            bad(f"نام متغیر «{k}» معتبر نیست (حروف انگلیسی کوچک، عدد و _ و نباید اسم متغیرهای آماده باشه)")
    for k in sorted(used):
        if k not in gl:
            if k not in declared:
                bad(f"متغیر «{k}» استفاده شده ولی تعریف نشده بود؛ به‌صورت قطعی با مقدار اولیه {'۰' if k in nums else 'خالی'} اضافه شد (نادیده گرفته نشد)")
            declared.setdefault(k, "0" if k in nums else "")
    for k in list(declared):
        if k in gl:
            declared.pop(k)              # اسم مشترک، متغیر شخصی نیست
    if len(declared) > MAX_VARS:
        if strict:
            raise ValueError(f"حداکثر {MAX_VARS} متغیر می‌تونی داشته باشی")
        declared = dict(list(declared.items())[:MAX_VARS])
    if declared:
        out["vars"] = declared
    if gl:
        for k in gl:
            if k in nums and gl[k] == "":
                gl[k] = "0"
        out["globals"] = gl

    # میزکار پشتیبانی: پشتیبان‌های اضافه، پیام بستن تیکت و برچسب دکمه‌ی پاسخ کاربر
    dk = cfg.get("desk")
    if isinstance(dk, dict):
        d, staff, staff_usernames = {}, [], []
        raw_staff = dk.get("staff") if isinstance(dk.get("staff"), list) else []
        raw_names = dk.get("staff_usernames") if isinstance(dk.get("staff_usernames"), list) else []
        # Compatibility: if a model puts an explicitly supplied @username in `staff`, normalize it.
        for x in raw_staff[:MAX_STAFF]:
            raw = str(x or "").strip()
            uname = raw.lstrip("@").strip()
            if TG_NAME_RE.fullmatch(uname) and not re.fullmatch(r"\d+", uname):
                if uname.casefold() not in {z.casefold() for z in staff_usernames}:
                    staff_usernames.append(uname)
                continue
            sx = re.sub(r"\D", "", raw.translate(_DIG))
            if 5 <= len(sx) <= 15:
                if int(sx) not in staff:
                    staff.append(int(sx))
            elif raw:
                bad(f"آیدی عددی یا نام کاربری پشتیبان «{x}» معتبر نیست")
        for x in raw_names[:MAX_STAFF]:
            uname = str(x or "").strip().lstrip("@").strip()
            if TG_NAME_RE.fullmatch(uname) and not re.fullmatch(r"\d+", uname):
                if uname.casefold() not in {z.casefold() for z in staff_usernames}:
                    staff_usernames.append(uname)
            elif uname:
                bad(f"نام کاربری پشتیبان «{x}» معتبر نیست")
        max_extra = max(0, MAX_STAFF)
        if staff:
            d["staff"] = staff[:max_extra]
        if staff_usernames:
            d["staff_usernames"] = staff_usernames[:max_extra]
        for key, lim in (("closed", 300), ("reply_btn", 30)):
            v = str(dk.get(key) or "").strip()[:lim]
            if v:
                d[key] = v
        if d:
            out["desk"] = d

    # مرکز بازی (B1): روشن/خاموش، برچسب سکه، فهرست بازی‌ها، پاداش و فروشگاه سکه‌ای
    gm = cfg.get("games")
    if isinstance(gm, dict) and gm.get("on"):
        import caps as _caps_mod
        gids = {g["k"] for g in _caps_mod.CAPS_GAMES}
        ls = [str(x) for x in (gm.get("list") if isinstance(gm.get("list"), list) else []) if str(x) in gids][:9]
        try:
            dly = max(0, min(1000, int(float(str(gm.get("daily", 15)).translate(_DIG)))))
        except (TypeError, ValueError):
            dly = 15
        shop = []
        for x in (gm.get("shop") if isinstance(gm.get("shop"), list) else [])[:12]:
            if not isinstance(x, dict) or not str(x.get("id") or "").strip():
                continue
            try:
                price = max(1, int(float(str(x.get("price", 10)).translate(_DIG))))
            except (TypeError, ValueError):
                price = 10
            shop.append({"id": re.sub(r"[^a-z0-9_]", "", str(x["id"]).lower())[:20], "title": str(x.get("title") or x["id"])[:30],
                         "price": price, "desc": str(x.get("desc") or "")[:60]})
        rw = {}
        for k, v in (gm.get("reward") or {}).items() if isinstance(gm.get("reward"), dict) else []:
            try:
                rw[str(k)[:10]] = max(0.2, min(20.0, float(v)))
            except (TypeError, ValueError):
                pass
        out["games"] = {"on": True, "coin": str(gm.get("coin") or "سکه")[:12], "daily": dly,
                        "list": ls, "shop": shop, "reward": rw}
    # ربات رشد (B4): گروه هدف، پاداش، متغیر، سقف روزانه و کسر در خروج
    gr = cfg.get("growth")
    if isinstance(gr, dict) and gr.get("on"):
        chat = str(gr.get("chat") or "").strip()
        if not CHAN_RE.match(chat):
            bad("برای رشد، شناسه‌ی گروه/کانال معتبر لازم است (@نام یا -100…)")
        else:
            var = str(gr.get("var") or "points").strip().lower()
            if not VAR_RE.match(var) or var in BUILTINS:
                var = "points"
            used.add(var)
            nums.add(var)
            out["growth"] = {"on": True, "chat": chat, "var": var, "reward": _mnum(gr.get("reward"), 0, 1000, 10),
                             "per_day": _mnum(gr.get("per_day"), 0, 200, 20),
                             "clawback": gr.get("clawback", True) is not False,
                             "wallet": bool(gr.get("wallet"))}
    # پست کانال: مقصد، تأیید مدیریتی، دکمه و نظرسنجی خودکار زیر پست
    cpst = cfg.get("channelpost")
    if isinstance(cpst, dict) and cpst.get("on"):
        chat = str(cpst.get("chat") or "").strip()
        if not CHAN_RE.match(chat):
            bad("برای پست کانال، شناسه‌ی کانال معتبر لازم است (@نام یا -100…)")
        else:
            o = {"on": True, "chat": chat, "approve": cpst.get("approve") is not False}
            bu = norm_url(cpst.get("btn_url"))
            if bu and str(cpst.get("btn_text") or "").strip():
                o["btn_text"], o["btn_url"] = str(cpst["btn_text"]).strip()[:24], bu
            if str(cpst.get("poll_q") or "").strip():
                po = [str(x).strip()[:30] for x in (cpst.get("poll_opts") if isinstance(cpst.get("poll_opts"), list) else []) if str(x).strip()][:10]
                if len(po) >= 2:
                    o["poll_q"], o["poll_opts"] = str(cpst["poll_q"]).strip()[:255], po
            out["channelpost"] = o
    # RSS: منبع، مقصد و بازه‌ی چک
    rss = cfg.get("rss")
    if isinstance(rss, dict) and rss.get("on"):
        u2 = norm_url(rss.get("url"))
        chat = str(rss.get("chat") or "").strip()
        if not u2 or not CHAN_RE.match(chat):
            bad("برای RSS، آدرس https منبع و شناسه‌ی مقصد معتبر لازم است")
        else:
            out["rss"] = {"on": True, "url": u2, "chat": chat, "mins": _mnum(rss.get("mins"), 10, 1440, 30)}
    # جستجوی اینلاین ربات: پاسخ از یک جدول (عنوان/توضیح/لینک)
    inl = cfg.get("inline")
    if isinstance(inl, dict) and inl.get("on"):
        tab = str(inl.get("table") or "").strip().lower()
        if not TAB_RE.match(tab):
            bad("نام جدول جستجوی اینلاین معتبر نیست")
        else:
            _reg_tab(tables, tab, [str(inl.get("title_f") or "title").lower()])
            out["inline"] = {"on": True, "table": tab, "title_f": str(inl.get("title_f") or "title").lower(),
                             "desc_f": str(inl.get("desc_f") or "").lower()[:20], "url_f": str(inl.get("url_f") or "").lower()[:20]}
    # وب‌هوک ورودی: هر رخداد بیرونی یک رکورد در جدول می‌شود (+ خبر اختیاری به صاحب)
    wb = cfg.get("webin")
    if isinstance(wb, dict) and wb.get("on"):
        tab = str(wb.get("table") or "").strip().lower()
        if not TAB_RE.match(tab):
            bad("نام جدول وب‌هوک ورودی معتبر نیست")
        else:
            _reg_tab(tables, tab, ["event"])
            out["webin"] = {"on": True, "table": tab, "notify": wb.get("notify") is not False}
    # خلاصه‌ساز روزانه گروه: مقصد، ساعت و بخش عامل
    dg = cfg.get("digest")
    if isinstance(dg, dict) and dg.get("on"):
        chat = str(dg.get("chat") or "").strip()
        na = str(dg.get("node") or "")
        if not CHAN_RE.match(chat) or na not in valid or not valid[na][0].get("ai"):
            bad("خلاصه‌ی روزانه به مقصد معتبر و یک بخشِ گفتگوی هوشمند نیاز دارد")
        else:
            out["digest"] = {"on": True, "chat": chat, "node": na, "hour": _mnum(dg.get("hour"), 0, 23, 21)}
    jn = clean_join(cfg.get("join"), bad)
    if jn:
        out["join"] = jn
    md = clean_mod(cfg.get("mod"), bad)
    if md:
        out["mod"] = md
    # فیلدهای شناخته‌شده‌ی هر جدول داده؛ موتور موقع خواندن (db_get) و پاک‌کردن متغیرها ازش استفاده می‌کنه
    dbf = {t: sorted(fs) for t, fs in tables["tabs"].items() if fs}
    if dbf:
        out["dbfields"] = dbf
    return out


def bm25_top(query, docs, k=2):
    """جستجوی BM25 خالص پایتون روی قطعه‌های دانش؛ docs = [{"t": عنوان, "x": متن}] → [(عنوان، متن)]"""
    import math as _math
    toks = lambda s2: re.findall(r"[\w\u0600-\u06FF]{2,}", str(s2 or "").lower())  # noqa: E731
    N = max(1, len(docs))
    avg = (sum(len(d["x"].split()) for d in docs) / N) or 1
    df, dts = {}, []
    for d in docs:
        ts = toks(d["t"] + " " + d["x"])
        dts.append(ts)
        for w in set(ts):
            df[w] = df.get(w, 0) + 1
    qt = toks(query)
    out = []
    for i, ts in enumerate(dts):
        tf = {}
        for w in ts:
            tf[w] = tf.get(w, 0) + 1
        dl = len(ts) or 1
        sc = 0.0
        for w in qt:
            if w not in tf:
                continue
            idf = _math.log(1 + (N - df.get(w, 0) + 0.5) / (df.get(w, 0) + 0.5))
            sc += idf * (tf[w] * 2.2) / (tf[w] + 1.2 * 0.25 + 0.75 * dl / avg)
        if sc > 0:
            out.append((sc, i))
    out.sort(reverse=True)
    return [(docs[i]["t"], docs[i]["x"][:400]) for _, i in out[:k]]


# ───────────────────────── تشخیص زبان، ارتباط با مدل و ساخت/ارتقای کانفیگ ─────────────────────────
def _count(s):
    return len(re.findall(r"[\u0600-\u06FF]", s)), len(re.findall(r"[A-Za-z]", s))


def detect_lang(s):
    fa, la = _count(s)
    return "fa" if fa >= la else "other"


# اسکریپت‌های ناخواسته: چینی/ژاپنی/کره‌ای، سیریلیک، تایی، دواناگری، عبری، یونانی و ...
FOREIGN_RE = re.compile(
    "[\u0370-\u03FF\u0400-\u052F\u0590-\u05FF\u0900-\u0DFF\u0E00-\u0EFF\u1100-\u11FF\u1780-\u17FF"
    "\u2E80-\u2FDF\u3000-\u303F\u3040-\u30FF\u3100-\u312F\u3130-\u318F\u31A0-\u31FF\u3200-\u33FF\u3400-\u4DBF"
    "\u4E00-\u9FFF\uA960-\uA97F\uAC00-\uD7FF\uF900-\uFAFF\uFE30-\uFE4F\uFF00-\uFFEF"
    "\U00020000-\U0002FA1F]+")

LANG_GUARD = ("\n\nSTRICT LANGUAGE RULE: write every user-facing text only in Persian (Farsi, Arabic script), "
              "using Latin letters only for brand names, URLs, commands and ids. NEVER output Chinese, Japanese, Korean, "
              "Russian, Thai, Hindi or any other script, not even a single character or word.")


def has_foreign(s):
    return bool(FOREIGN_RE.search(s if isinstance(s, str) else ""))


def scrub_foreign(s):
    """حذف نویسه‌های غیرفارسیِ ناخواسته و مرتب‌کردن فاصله‌ها"""
    if not isinstance(s, str) or not FOREIGN_RE.search(s):
        return s
    out = FOREIGN_RE.sub(" ", s)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r" +([،.؟!:؛)])", r"\1", out)
    return out.strip()


def scrub_deep(o):
    """همین کار برای همه‌ی رشته‌های داخل کانفیگ (متن بخش‌ها، دکمه‌ها، پرامپت‌ها، ...)"""
    if isinstance(o, str):
        return scrub_foreign(o)
    if isinstance(o, list):
        return [scrub_deep(x) for x in o]
    if isinstance(o, dict):
        return {k: scrub_deep(v) for k, v in o.items()}
    return o


def foreign_in(o):
    if isinstance(o, str):
        return has_foreign(o)
    if isinstance(o, list):
        return any(foreign_in(x) for x in o)
    if isinstance(o, dict):
        return any(foreign_in(v) for v in o.values())
    return False


FALLBACK_THINKING = "ربات رو طبق توضیحت طراحی کردم. اگه متن، دکمه یا آیدی کانال چیزی نیاز به تغییر داشت، از «ویرایش دستی» درستش کن."


def _walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)


def lint(cfg):
    """مشکل‌های منطقی کانفیگ تمیزشده رو پیدا می‌کنه (برای اینکه AI یک بار خودش درستشون کنه)"""
    nodes, out = cfg["nodes"], []
    seen, stack = set(), [cfg["start"], cfg["fallback"], *cfg["commands"].values()]
    while stack:
        i = stack.pop()
        if i in seen or i not in nodes:
            continue
        seen.add(i)
        n = nodes[i]
        stack += [b["goto"] for row in n["buttons"] for b in row if "goto" in b]
        stack += [r["goto"] for r in n.get("route", [])]
        if n.get("next"):
            stack.append(n["next"])
        for d in _walk(n):                                   # مقصدِ یادآور و بعد از پرداخت هم مسیر حساب می‌شه
            if d.get("op") == "remind" and d.get("goto"):
                stack.append(d["goto"])
            if isinstance(d.get("pay"), dict) and d["pay"].get("goto"):
                stack.append(d["pay"]["goto"])
    lost = [i for i in nodes if i not in seen]
    if lost:
        out.append("unreachable nodes (link them from a goto button / route / next, or remove them): " + ", ".join(lost[:6]))
    dead = [i for i, n in nodes.items() if i in seen and i != cfg["start"] and not n.get("fields") and not n.get("ask")
            and not n.get("route") and not n.get("next") and not any("goto" in b for row in n["buttons"] for b in row)]
    if dead:
        out.append("dead-end nodes with no goto/back button (add a back or home button): " + ", ".join(dead[:6]))
    reads, writes = set(), set()
    for d in itertools.chain(_walk(nodes), _walk(cfg.get("on_ref") or [])):
        for v in d.values():
            if isinstance(v, str):
                reads.update(m.group(1) for m in PH_RE.finditer(v))
        op = d.get("op")
        if op in OPS and d.get("var"):
            reads.add(d["var"])
        if op in ACT_OPS and op != "notify" and d.get("var"):
            writes.add(d["var"])
        if isinstance(d.get("save"), list):
            writes.update(x for x in d["save"] if x)
    unset = sorted((reads & (set(cfg.get("vars", {})) | set(cfg.get("globals", {})))) - writes)
    for i, n in nodes.items():
        bv = (n.get("board") or {}).get("var")
        if bv and bv != "refs" and bv not in writes:
            out.append(f"leaderboard variable '{bv}' in node '{i}' is never increased by any action (add an 'add'/'set' action that changes it, or remove the board)")
    for i, n in nodes.items():
        if n.get("ticket") and not any("goto" in b for row in n["buttons"] for b in row) and not n.get("next"):
            out.append(f"ticket node '{i}' has no cancel/home button and no 'next' (users cannot leave it)")
    if unset:
        out.append("variables that are read but never set by any action or form 'save' (set them somewhere or remove them): " + ", ".join(unset[:6]))
    return out


class ThinkLang(ValueError):
    def __init__(self, cfg, ideas):
        super().__init__("thinking language mismatch")
        self.cfg, self.ideas = cfg, ideas


_MODEL_HEALTH = {}   # model(casefold) -> {"bad_until": monotonic, "ok": monotonic}


def _mh_ok(model):
    _MODEL_HEALTH[str(model).casefold()] = {"ok": time.monotonic(), "bad_until": 0.0}


def _mh_bad(model, exc):
    """مدلی که با خطای پایدار (۴۰۴/۵۰۳/سقف مصرف/timeout) شکست خورد، مدتی از صف کنار می‌رود تا هر بار وقت تلف نشود."""
    t = str(exc).lower()
    if "404" in t or "model_not_found" in t:
        ttl = 6 * 3600
    elif "get_channel_failed" in t or "http 503" in t or "http 502" in t or "http 500" in t:
        ttl = 600
    elif "429" in t:
        ttl = 1800 if any(x in t for x in ("usage limit", "daily", "today's free", "allowance", "quota")) else 75
    elif "timeout" in t or "timed out" in t:
        ttl = 300
    elif "http 401" in t or "http 403" in t:
        ttl = 1800
    else:
        return
    _MODEL_HEALTH[str(model).casefold()] = {"bad_until": time.monotonic() + ttl, "ok": (_MODEL_HEALTH.get(str(model).casefold()) or {}).get("ok", 0.0)}


def _mh_order(models):
    """سالم‌ها اول (مدل‌هایی که اخیراً موفق بوده‌اند جلوتر)، مدل‌های موقتاً خراب حذف می‌شوند مگر همه خراب باشند."""
    now_m = time.monotonic()
    good = [m for m in models if (_MODEL_HEALTH.get(m.casefold()) or {}).get("bad_until", 0.0) <= now_m]
    if not good:
        return models
    good.sort(key=lambda m: -((_MODEL_HEALTH.get(m.casefold()) or {}).get("ok", 0.0) > 0))
    return good


def _model_candidates(preferred=None):
    """مدل‌های مجاز به‌ترتیب اولویت. هر منبع می‌تواند یک مدل یا فهرست comma/semicolon/newline-separated باشد.

    این انعطاف‌پذیری عمداً شامل AI_MODEL هم می‌شود تا اگر کاربر اشتباهاً کل فهرست را
    داخل AI_MODEL گذاشته باشد، رشتهٔ کامل به‌عنوان شناسهٔ یک مدل به API ارسال نشود.
    """
    raw = []
    def add_list(value):
        if value is None:
            return
        # کاما/سمی‌کالن/خط جدید جداکننده‌اند؛ فاصله به‌تنهایی جداکننده نیست چون ممکن
        # است بخشی از تنظیمات یا متن خطا باشد.
        raw.extend(part.strip().strip('"\'') for part in re.split(r"[,;\r\n]+", str(value)) if part.strip().strip('"\''))

    add_list(preferred)
    add_list(os.environ.get("AI_MODELS", ""))
    add_list(AI_MODEL)
    add_list(os.environ.get("AI_FALLBACK_MODELS", ""))

    out, seen = [], set()
    for name in raw:
        # مدل‌های embedding برای chat/completions مناسب نیستند؛ کنار گذاشته می‌شوند.
        if re.search(r"(?:^|[/_-])(?:text-)?embedding(?:[-_/]|$)|embedding-\d|(?:^|[/_-])(?:bge|rerank|whisper|tts|diffusion|sdxl|flux|stable-diffusion)(?:[-_/.\d]|$)", name, re.I):
            log.warning("Skipping embedding model in chat model list: %s", name)
            continue
        key = name.casefold()
        if name and key not in seen:
            seen.add(key)
            out.append(name)
    # سقف مدل‌ها قابل تنظیم است تا فهرست بلند، درخواست را چندین دقیقه معطل نکند.
    limit = max(1, min(6, _int("AI_MAX_MODEL_TRIES", 6)))
    return _mh_order(out)[:limit]


def _job_remaining(default=45):
    """زمان باقی‌مانده از بودجهٔ کل کار ساخت؛ مانع چندین timeout پشت‌سرهم می‌شود."""
    cb = getattr(_prog, "cb", None)
    deadline = getattr(cb, "deadline", None) if cb else None
    if not deadline:
        return float(default)
    remaining = deadline - time.monotonic()
    if remaining <= 1:
        raise TimeoutError("مهلت کلی ساخت ربات تمام شد؛ برای جلوگیری از انتظار بی‌پایان کار متوقف شد")
    return max(1.0, min(float(default), remaining))


def _record_usage(acc, usage):
    """Accumulate provider usage locally and durably so a resumed task charges total successful work once."""
    acc.append(usage)
    try:
        cb = getattr(_prog, "cb", None)
        if not cb or not getattr(cb, "jid", None) or not isinstance(usage, (tuple, list)) or len(usage) < 2:
            return
        prompt_tokens = max(0, int(usage[0] or 0))
        completion_tokens = max(0, int(usage[1] or 0))
        if prompt_tokens or completion_tokens:
            db.jobs.update_one(
                {"_id": cb.jid, "status": {"$in": ["running", "saving"]}},
                {"$inc": {"build_usage.prompt_tokens": prompt_tokens,
                          "build_usage.completion_tokens": completion_tokens},
                 "$set": {"build_usage.updated": time.time()}},
            )
    except Exception:
        # Usage bookkeeping must not break generation, but the final cost falls back to this run's local usage.
        log.exception("failed to persist AI usage with build checkpoint")


def _usable_models(preferred=None):
    """مدل‌هایی که هنوز در این کار خروجی نامعتبر نداده‌اند را جلوتر قرار می‌دهد."""
    models = _model_candidates(preferred)
    cb = getattr(_prog, "cb", None)
    rejected = set(getattr(cb, "rejected_models", set()) or set()) if cb else set()
    soft = set(getattr(cb, "soft_rejected", set()) or set()) if cb else set()
    available = [m for m in models if m.casefold() not in rejected]
    available = [m for m in available if m.casefold() not in soft] + [m for m in available if m.casefold() in soft]
    # Never silently retry providers whose output was already rejected in this job/task.
    # Callers that begin a genuinely new phase may explicitly clear the rejection set.
    return available if (rejected or soft) else models


def _extract_json_object(text):
    """اولین شیء JSON کامل را با رعایت کوتیشن و escape پیدا می‌کند؛ از regex حریصانه استفاده نمی‌کند."""
    s = str(text or "").strip().lstrip("\ufeff")
    s = re.sub(r"^\s*```(?:json)?\s*", "", s, flags=re.I)
    s = re.sub(r"\s*```\s*$", "", s)
    start = s.find("{")
    if start < 0:
        raise ValueError("پاسخ مدل هیچ شیء JSONای نداشت")
    in_string = escaped = False
    depth = 0
    for i in range(start, len(s)):
        ch = s[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return s[start:i + 1]
    # متن ناقص را عمداً کامل‌نمایی نمی‌کنیم؛ تلاش اصلاحی مدل باید ساختار را بازسازی کند.
    raise ValueError("پاسخ مدل پیش از بسته‌شدن کامل JSON قطع شد؛ خروجی ناقص پذیرفته نشد")


def _loads_json_with_safe_repairs(text):
    """JSON را می‌خواند و فقط چند خطای نحوی کم‌خطر مثل کامای جاافتاده را ترمیم می‌کند."""
    candidate = _extract_json_object(text)
    try:
        return json.loads(candidate), False
    except json.JSONDecodeError as first_error:
        s = candidate
        # بیش از ۶ تغییر نحوی انجام نده؛ از حدس‌زدن مقادیر یا ساختارهای گمشده پرهیز می‌کنیم.
        for _ in range(6):
            try:
                value = json.loads(s)
                log.warning("JSON syntax repaired locally (original error: line %s col %s)",
                            first_error.lineno, first_error.colno)
                return value, True
            except json.JSONDecodeError as exc:
                if "trailing comma" in exc.msg.lower() and exc.pos < len(s) and s[exc.pos] == ",":
                    s = s[:exc.pos] + s[exc.pos + 1:]
                    continue
                if exc.msg == "Expecting ',' delimiter" and exc.pos < len(s) and s[exc.pos] == '"':
                    # کاما فقط وقتی اضافه می‌شود که کوتیشن فعلی، کلید property بعدی باشد (دنبالش colon بیاید).
                    j = exc.pos + 1
                    esc = False
                    while j < len(s):
                        c = s[j]
                        if esc:
                            esc = False
                        elif c == "\\":
                            esc = True
                        elif c == '"':
                            break
                        j += 1
                    k = j + 1
                    while k < len(s) and s[k].isspace():
                        k += 1
                    if j < len(s) and k < len(s) and s[k] == ":":
                        s = s[:exc.pos] + "," + s[exc.pos:]
                        continue
                    # در آرایه ممکن است بین دو مقدار رشته‌ای کاما افتاده باشد.
                    prev = exc.pos - 1
                    while prev >= 0 and s[prev].isspace():
                        prev -= 1
                    if j < len(s) and prev >= 0 and s[prev] in ('"', "]", "}"):
                        s = s[:exc.pos] + "," + s[exc.pos:]
                        continue
                if exc.msg == "Expecting ',' delimiter" and exc.pos < len(s):
                    # مقدارهای عددی/بولی/آرایه‌ایِ پشت‌سرهم در آرایه؛ فقط وقتی قبل از آن مقدار دیگری تمام شده است.
                    ch = s[exc.pos]
                    prefix = s[:exc.pos].rstrip()
                    ended_value = bool(prefix) and (
                        prefix.endswith(('"', "]", "}")) or
                        re.search(r"(?:\btrue|\bfalse|\bnull|-?\d+(?:\.\d+)?|\d+[eE][+-]?\d+)\s*$", prefix) is not None
                    )
                    if ch in "{[0123456789tfn-" and ended_value:
                        s = s[:exc.pos] + "," + s[exc.pos:]
                        continue
                # کامای انتهایی قبل از } یا ] را حذف کن، اما به متن داخل رشته‌ها دست نزن.
                if exc.msg == "Expecting property name enclosed in double quotes" and exc.pos < len(s) and s[exc.pos] == "}":
                    k = exc.pos - 1
                    while k >= 0 and s[k].isspace():
                        k -= 1
                    if k >= 0 and s[k] == ",":
                        s = s[:k] + s[k + 1:]
                        continue
                if exc.msg == "Expecting value" and exc.pos < len(s) and s[exc.pos] == "]":
                    k = exc.pos - 1
                    while k >= 0 and s[k].isspace():
                        k -= 1
                    if k >= 0 and s[k] == ",":
                        s = s[:k] + s[k + 1:]
                        continue
                # خطای دیگری که امن قابل ترمیم نیست؛ جزئیات برای مرحلهٔ retry حفظ شود.
                snippet = s[max(0, exc.pos - 70):min(len(s), exc.pos + 100)].replace("\n", " ")
                raise ValueError(
                    f"JSON مدل معتبر نبود ({exc.msg}; line {exc.lineno}, column {exc.colno}, char {exc.pos}); "
                    f"context={snippet!r}"
                ) from exc
        raise ValueError("JSON مدل پس از ترمیم نحوی محدود همچنان معتبر نشد") from first_error


def _llm_post_one(messages, max_tokens, temperature, timeout, model):
    r = requests.post(
        f"{AI_BASE_URL}/chat/completions",
        headers={"Authorization": f"Bearer {AI_API_KEY}"},
        json={"model": model, "max_tokens": max_tokens, "temperature": temperature, "messages": messages},
        timeout=timeout)
    if r.status_code >= 400:
        body = re.sub(r"\s+", " ", r.text or "")[:650]
        raise RuntimeError(f"AI HTTP {r.status_code} [model={model}]: {body}")
    try:
        j = r.json()
        txt = j["choices"][0]["message"]["content"] or ""
        finish_reason = j["choices"][0].get("finish_reason")
    except Exception:
        raise RuntimeError(f"AI پاسخ غیرمنتظره داد [model={model}]: {(r.text or '')[:300]}")
    if finish_reason == "length":
        raise RuntimeError(f"AI خروجی را به‌دلیل رسیدن به سقف max_tokens قطع کرد [model={model}]؛ خروجی ناقص پذیرفته نشد")
    txt = re.sub(r"<think>.*?</think>", "", txt, flags=re.S).strip()
    if not txt:
        raise RuntimeError(f"AI پاسخ خالی داد [model={model}]")
    u = j.get("usage") or {}
    pt = int(u.get("prompt_tokens") or est_tokens("".join(str(m["content"]) for m in messages)))
    ct = int(u.get("completion_tokens") or est_tokens(txt))
    return txt, (pt, ct)



def _compact_messages_for_provider(messages, max_chars=None):
    """Split overlong message bodies into consecutive same-role messages without dropping any prompt text.

    Some free upstream providers enforce a maximum length per *single message*. The old
    fallback truncated the system prompt to a fixed size, which could remove required schema
    or capability rules and still exceed a provider's limit. This fallback preserves every
    character and divides large bodies into bounded chunks. Consecutive system/user messages
    are valid in OpenAI-compatible Chat Completions APIs.
    """
    configured = max_chars if max_chars is not None else _int("AI_MAX_SINGLE_MESSAGE_CHARS", 5000)
    cap = max(1000, min(7000, int(configured)))

    def chunks(value):
        remaining = value
        result = []
        while len(remaining) > cap:
            # Prefer a paragraph/line boundary, but always make progress for long single lines.
            cut_at = remaining.rfind("\n", 1, cap + 1)
            if cut_at < int(cap * 0.55):
                cut_at = cap
            else:
                cut_at += 1  # Keep the newline on the previous chunk; no content is lost.
            result.append(remaining[:cut_at])
            remaining = remaining[cut_at:]
        if remaining or not result:
            result.append(remaining)
        return result

    expanded = []
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, str) and len(content) > cap:
            parts = chunks(content)
            log.info("Splitting oversized %s prompt message into %d parts (%d chars total)",
                     msg.get("role", "unknown"), len(parts), len(content))
            for part in parts:
                item = dict(msg)
                item["content"] = part
                expanded.append(item)
        else:
            expanded.append(dict(msg))
    return expanded


def _is_message_length_error(exc):
    message = str(exc).lower()
    return any(term in message for term in (
        "limits the length of a single message", "message is too long", "prompt is too long",
        "maximum context length", "input is too long", "context_length_exceeded",
        "reduce the length", "shorten your last message"))


def _rate_limit_retry(exc, messages, max_tokens, temperature, model):
    """۴۲۹ «تعداد درخواست در دقیقه» (نه سهمیهٔ روزانه): کمی صبر می‌کند و همان مدل را یک بار دیگر امتحان می‌کند.
    مخصوص وقتی که فقط یک مدل رایگان داریم و بدون صبر هر وظیفه فوراً می‌سوزد؛ در غیر این صورت None."""
    text = str(exc).lower()
    if "429" not in text or any(t in text for t in ("daily", "today's free", "allowance", "quota")):
        return None
    m = re.search(r"allows\s+(\d+)\s+request", text)
    per_min = int(m.group(1)) if m else 1
    wait = 62.0 if per_min <= 1 else 20.0
    try:
        wait = min(wait, _job_remaining(wait) - 10)
    except Exception:
        return None
    if wait < 5:
        return None
    log.warning("429 per-minute limit on %s; waiting %.0fs then retrying once", model, wait)
    time.sleep(wait)
    try:
        return _llm_post_one(messages, max_tokens, temperature, max(15.0, min(60.0, _job_remaining(60))), model)
    except Exception:
        return None


def llm_post(messages, max_tokens, temperature=0.4, timeout=120, model=None, max_models=None, total_timeout=None):
    """فراخوانی سازگار با APIهای OpenAI؛ در خطای مدل، مدل بعدی AI_MODELS را امتحان می‌کند.

    اگر ارائه‌دهنده تنظیم نشده یا با AI_DISABLE خاموش شده باشد، همین‌جا
    با خطای روشن رد می‌شود — همهٔ مسیرهای AI از همین گارد عبور می‌کنند.
    """
    if not ai_ready():
        raise RuntimeError("هوش مصنوعی روی این سرور فعال نیست "
                           "(AI_BASE_URL/AI_API_KEY/AI_MODEL تنظیم نشده یا AI_DISABLE=1 است)")
    message_cap = max(1000, min(7000, _int("AI_MAX_SINGLE_MESSAGE_CHARS", 5000)))
    if any(isinstance(m.get("content"), str) and len(m["content"]) > message_cap for m in messages):
        messages = _compact_messages_for_provider(messages, message_cap)
    errors = []
    models = _usable_models(model)
    if max_models is not None:
        models = models[:max(1, int(max_models))]
    cb = getattr(_prog, "cb", None)
    total_deadline = time.monotonic() + max(1.0, float(total_timeout)) if total_timeout is not None else None
    for idx, candidate in enumerate(models, 1):
        try:
            if cb and len(models) > 1:
                cb.model_fallback(idx, candidate, len(models))
            left_total = (total_deadline - time.monotonic()) if total_deadline is not None else float(timeout)
            if left_total <= 1:
                raise TimeoutError("کل بودجهٔ زمانی فراخوانی مدل تمام شد")
            # When a total budget is supplied, divide it across remaining providers so one slow
            # provider cannot consume all fallback opportunities.
            remaining_providers = max(1, len(models) - idx + 1)
            candidate_budget = min(float(timeout), left_total / remaining_providers)
            # بودجهٔ واقعی فراخوان به مدل می‌رسد؛ سقفِ صریح فقط اگر مدیر AI_MODEL_TIMEOUT را در env گذاشته باشد.
            # (سقف پیش‌فرض ۳۵ثانیه‌ایِ قدیمی، تنها فراخوانی مدلِ خط ساخت — تولید Spec چند‌هزارتوکنی — را
            #  به‌طور قطعی می‌کشت؛ در حالی که آزمون ۱۰۰توکنی مدل‌ها سالم بود.)
            per_model_timeout = min(candidate_budget, _job_remaining(candidate_budget))
            env_model_cap = str(os.environ.get("AI_MODEL_TIMEOUT", "")).strip()
            if env_model_cap:
                try:
                    per_model_timeout = min(per_model_timeout, max(8, int(env_model_cap)))
                except ValueError:
                    pass
            candidate_deadline = time.monotonic() + per_model_timeout
            try:
                result = _llm_post_one(messages, max_tokens, temperature, per_model_timeout, candidate)
            except Exception as first_exc:
                if not _is_message_length_error(first_exc):
                    raise
                # On an upstream single-message-size rejection, retry once with a
                # genuinely smaller chunk size. Reusing the configured cap here used
                # to recreate the same oversized payload and waste the provider retry.
                compact_messages = _compact_messages_for_provider(messages, min(message_cap, 1800))
                retry_left = candidate_deadline - time.monotonic()
                if retry_left <= 1:
                    raise first_exc
                log.warning("Provider rejected message length; retrying model %s once with compact prompt", candidate)
                if cb:
                    cb.model_fallback(idx, candidate + " (compact)", len(models))
                result = _llm_post_one(compact_messages, max_tokens, temperature,
                                       min(retry_left, _job_remaining(retry_left)), candidate)
            if cb:
                cb.last_model = candidate
            _mh_ok(candidate)
            return result
        except Exception as exc:
            _retry = _rate_limit_retry(exc, messages, max_tokens, temperature, candidate)
            if _retry is not None:
                if cb:
                    cb.last_model = candidate
                _mh_ok(candidate)
                return _retry
            _mh_bad(candidate, exc)
            raw_error = str(exc)
            low_error = raw_error.lower()
            if "429" in low_error and any(term in low_error for term in ("daily", "today's free token", "allowance", "rate_limit")):
                category = "daily_free_quota_exhausted"
            elif _is_message_length_error(exc):
                category = "provider_message_length_limit"
            elif "400" in low_error and any(term in low_error for term in ("refused", "content grounds", "content policy")):
                category = "provider_content_refusal"
            elif "timeout" in low_error or "timed out" in low_error:
                category = "timeout"
            elif "404" in low_error or "model_not_found" in low_error:
                category = "model_not_found"
            else:
                category = "provider_or_model_error"
            errors.append(f"{candidate} [{category}]: {type(exc).__name__}: {raw_error[:280]}")
            if cb:
                cb.rejected_models.add(str(candidate).casefold())
            log.warning("AI model failed (%s/%s): %s", idx, len(models), errors[-1])
    raise RuntimeError("همه مدل‌های پیکربندی‌شده ناموفق بودند؛ " + (" || ".join(errors[:len(models)]) or "همهٔ مدل‌ها در این کار خطا گرفتند و کنار رفتند"))


AI_STREAM = _int("AI_STREAM", 1)         # ۱ = ساخت ربات با استریم و پیشرفت زنده؛ ۰ = مثل قبل (یک درخواست بدون استریم)
_prog = threading.local()                # پیشرفت کار پس‌زمینه‌ی جاری (هر ترد مال خودش)


class _NoStream(Exception):
    """سرویس‌دهنده استریم رو قبول نکرد؛ بدون استریم ادامه می‌دیم"""


def live_info(text, fa_only):
    """از متنِ نیمه‌کاره‌ی JSON، توضیحِ در حال نوشته‌شدن و تعداد/عنوان بخش‌های ساخته‌شده رو درمیاره"""
    out = {"n": 0, "ti": "", "th": ""}
    m = re.search(r'"thinking"\s*:\s*"((?:[^"\\]|\\.)*)', text)
    if m:
        raw = m.group(1)
        if raw.endswith("\\"):
            raw = raw[:-1]
        try:
            th = json.loads('"' + raw + '"')
        except Exception:
            th = raw.replace("\\n", " ").replace('\\"', '"')
        th = th.strip()[:700]
        fa, la = _count(th)
        if th and not has_foreign(th) and not (fa_only and la > fa):
            out["th"] = th
    i = text.find('"nodes"')
    if i >= 0:
        titles = re.findall(r'"title"\s*:\s*"((?:[^"\\]|\\.)*)"', text[i:])
        out["n"] = len(titles)
        if titles:
            try:
                t = json.loads('"' + titles[-1] + '"')
            except Exception:
                t = titles[-1]
            if t and not has_foreign(t):
                out["ti"] = t[:40]
    return out


class Progress:
    """پیشرفت زنده‌ی ساخت: متنِ در حال استریم رو تحلیل می‌کنه و (حداکثر هر ۰٫۷ ثانیه) توی job می‌نویسه تا مینی‌اپ نشون بده.
    درصد تخمینیه (بر پایه‌ی طول خروجی) و هیچ‌وقت قبل از تموم‌شدن واقعی به ۱۰۰ نمی‌رسه"""

    def __init__(self, jid):
        self.jid, self.fa, self.att, self.last = jid, False, 1, 0.0
        self.d = {"p": 2.0, "st": "analyze", "n": 0, "ti": "", "th": "", "att": 1}
        self.phase = "generate"
        self.last_model = None
        self.rejected_models = set()
        self.soft_rejected = set()   # خروجی نامعتبر داده؛ حذف نمی‌شود، فقط به انتهای صف می‌رود
        self.task_i = 0
        self.task_n = 0
        self.task_title = ""
        self.deadline = time.monotonic() + max(90, _int("AI_BUILD_DEADLINE", 900))
        self.flush(True)

    def set_task(self, index, total, title):
        self.task_i = max(1, int(index))
        self.task_n = max(1, int(total))
        self.task_title = str(title or "")[:100]
        self.phase = "build"
        self.d["st"] = "build"
        self.d["task_i"] = self.task_i
        self.d["task_n"] = self.task_n
        self.d["task_title"] = self.task_title
        start = 10.0 + 66.0 * (self.task_i - 1) / self.task_n
        self.d["p"] = max(float(self.d.get("p") or 2), min(start, 76.0))
        self.flush(True)

    def task_done(self, index, total, title):
        self.task_i, self.task_n = int(index), max(1, int(total))
        self.task_title = str(title or "")[:100]
        self.d["task_i"] = self.task_i
        self.d["task_n"] = self.task_n
        self.d["task_title"] = self.task_title
        self.d["st"] = "build"
        self.d["p"] = max(float(self.d.get("p") or 2), min(10.0 + 66.0 * self.task_i / self.task_n, 78.0))
        self.flush(True)

    def flush(self, force=False):
        t = time.time()
        if not force and t - self.last < 0.7:
            return
        self.last = t
        try:
            db.jobs.update_one({"_id": self.jid, "status": {"$in": ["running", "saving"]}}, {"$set": {"prog": dict(self.d), "t": _core_now()}})
        except Exception:
            pass

    def stage(self, st, p=None):
        self.phase = st
        self.d["st"] = st
        for key in ("model_try", "model_total", "model_label"):
            self.d.pop(key, None)
        if p is not None:
            self.d["p"] = max(self.d["p"], p)
        self.flush(True)

    def attempt(self, n):
        self.att = self.d["att"] = n
        self.phase = "generate" if n == 1 else "repair"
        self.d["st"] = "analyze" if n == 1 else "repair"
        for key in ("model_try", "model_total", "model_label"):
            self.d.pop(key, None)
        if n > 1:
            self.d["p"] = max(self.d["p"], 58.0)
        self.flush(True)

    def reject_last_model(self):
        if self.last_model:
            self.soft_rejected.add(str(self.last_model).casefold())
            log.warning("Model output rejected by JSON/config validation; it will be moved behind other candidates: %s", self.last_model)
            self.last_model = None

    def model_fallback(self, n, model, total):
        # پیشرفت مرحله‌ای: اگر یک ارائه‌دهنده رد کند/قطع شود، کاربر روی ۲٪ ثابت نمی‌ماند.
        self.d["model_try"] = int(n)
        self.d["model_total"] = int(total)
        self.d["model_label"] = str(model)[:80]
        if self.phase in ("audit", "repair", "validate", "save", "build"):
            self.d["st"] = self.phase
        else:
            self.d["st"] = "analyze" if n == 1 else "fallback"
        # Model fallback should not reset a task-based build to 2–19% after progress has advanced.
        if self.phase != "build":
            self.d["p"] = max(float(self.d.get("p") or 2), min(8.0 + (n - 1) * 2.5, 19.0))
        self.flush(True)

    def feed(self, text, reasoning=0):
        if time.time() - self.last < 0.7:
            return
        vis = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
        if "<think>" in vis:                       # مدل هنوز داخل بلوک فکر کردنه
            vis, reasoning = "", reasoning + len(text)
        info = live_info(vis, self.fa)
        tok = est_tokens(vis) if vis else 0
        sat = tok / (tok + 1800.0)
        if self.task_n > 0 and self.phase == "build":
            start = 10.0 + 66.0 * (max(1, self.task_i) - 1) / max(1, self.task_n)
            span = 66.0 / max(1, self.task_n)
            p = start + span * min(0.88, sat * 0.9)
            cap = start + span * 0.92
        elif self.att == 1:
            p = 4 + 56 * sat if tok else 3 + min(8.0, reasoning / 900.0)
            cap = 56.0
        else:
            p = 58 + 18 * sat
            cap = 76.0
        # Never imply validation/save success while a task is only streaming.
        self.d["p"] = round(max(self.d["p"], min(p, cap)), 1)
        self.d["n"] = max(self.d["n"], info["n"])
        if info["ti"]:
            self.d["ti"] = info["ti"]
        if info["th"]:
            self.d["th"] = info["th"]
        self.d["st"] = "repair" if self.att > 1 else ("build" if self.d["n"] else "analyze")
        self.flush(True)


def llm_stream(messages, max_tokens, temperature, cb, timeout=225, model=None):
    """مثل llm_post ولی با استریم (SSE)؛ هر تکه‌ی رسیده به cb.feed داده می‌شه"""
    t0 = time.time()
    timeout = _job_remaining(min(float(timeout), float(max(20, _int("AI_GENERATION_TIMEOUT", 80)))))
    connect_timeout = max(1, min(10, timeout / 4))
    read_timeout = max(5.0, min(float(max(8, _int("AI_MODEL_TIMEOUT", 45))), timeout))
    r = requests.post(
        f"{AI_BASE_URL}/chat/completions",
        headers={"Authorization": f"Bearer {AI_API_KEY}"},
        json={"model": model or AI_MODEL, "max_tokens": max_tokens, "temperature": temperature, "messages": messages,
              "stream": True, "stream_options": {"include_usage": True}},
        timeout=(connect_timeout, read_timeout), stream=True)
    try:
        if r.status_code >= 400:
            body = re.sub(r"\s+", " ", r.text or "")[:650]
            # فقط خطاهای مربوط به عدم پشتیبانی استریم با همان مدل بدون استریم امتحان می‌شوند.
            if r.status_code in (400, 404, 405, 415) and re.search(r"stream|unsupported|not support|unknown field", body, re.I):
                raise _NoStream(f"HTTP {r.status_code}: {body}")
            raise RuntimeError(f"AI HTTP {r.status_code} [model={model or AI_MODEL}]: {body}")
        if "event-stream" not in (r.headers.get("content-type") or "").lower():     # سرویس‌دهنده استریم نکرد و جواب کامل داد
            j = r.json()
            choice = j["choices"][0]
            txt = choice["message"]["content"] or ""
            if choice.get("finish_reason") == "length":
                raise RuntimeError(f"AI خروجی را به‌دلیل رسیدن به سقف max_tokens قطع کرد [model={model or AI_MODEL}]؛ خروجی ناقص پذیرفته نشد")
            u = j.get("usage") or {}
            txt = re.sub(r"<think>.*?</think>", "", txt, flags=re.S).strip()
            return txt, (int(u.get("prompt_tokens") or est_tokens("".join(str(m["content"]) for m in messages))),
                         int(u.get("completion_tokens") or est_tokens(txt)))
        parts, reasoning, usage, finish_reason = [], 0, None, None
        for raw in r.iter_lines():
            if time.time() - t0 > timeout:
                raise RuntimeError("AI timeout")
            if not raw:
                continue
            line = raw.decode("utf-8", "ignore")
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                j = json.loads(data)
            except Exception:
                continue
            if j.get("usage"):
                usage = j["usage"]
            d = ((j.get("choices") or [{}])[0].get("delta")) or {}
            choice = ((j.get("choices") or [{}])[0])
            if choice.get("finish_reason"):
                finish_reason = choice.get("finish_reason")
            piece = d.get("content")
            if piece:
                parts.append(piece)
            elif d.get("reasoning_content") or d.get("reasoning"):
                reasoning += len(d.get("reasoning_content") or d.get("reasoning") or "")
            cb.feed("".join(parts) if parts else "", reasoning)
    finally:
        r.close()
    txt = re.sub(r"<think>.*?</think>", "", "".join(parts), flags=re.S).strip()
    if finish_reason == "length":
        raise RuntimeError(f"AI خروجی را به‌دلیل رسیدن به سقف max_tokens قطع کرد [model={model or AI_MODEL}]؛ خروجی ناقص پذیرفته نشد")
    if not txt:
        raise RuntimeError("AI پاسخ خالی داد")
    u = usage or {}
    return txt, (int(u.get("prompt_tokens") or est_tokens("".join(str(m["content"]) for m in messages))),
                 int(u.get("completion_tokens") or est_tokens(txt)))


def llm_run(messages, max_tokens, temperature=0.4, timeout=None, max_models=None, total_timeout=None):
    """فراخوانی مدل‌ها با بودجهٔ هر مدل و سقف تلاش قابل کنترل؛ برای کارهای وظیفه‌محور."""
    message_cap = max(1000, min(7000, _int("AI_MAX_SINGLE_MESSAGE_CHARS", 5000)))
    if any(isinstance(m.get("content"), str) and len(m["content"]) > message_cap for m in messages):
        messages = _compact_messages_for_provider(messages, message_cap)
    cb = getattr(_prog, "cb", None)
    models = _usable_models()
    if max_models is not None:
        models = models[:max(1, int(max_models))]
    errors = []
    requested_timeout = float(timeout if timeout is not None else max(20, _int("AI_GENERATION_TIMEOUT", 80)))
    total_deadline = time.monotonic() + max(1.0, float(total_timeout)) if total_timeout is not None else None
    for idx, candidate in enumerate(models, 1):
        try:
            if cb:
                cb.model_fallback(idx, candidate, len(models))
            left_total = (total_deadline - time.monotonic()) if total_deadline is not None else requested_timeout
            if left_total <= 1:
                raise TimeoutError("کل بودجهٔ زمانی فراخوانی مدل تمام شد")
            remaining_providers = max(1, len(models) - idx + 1)
            candidate_budget = min(requested_timeout, left_total / remaining_providers)
            generation_timeout = min(candidate_budget, _job_remaining(candidate_budget))
            candidate_deadline = time.monotonic() + generation_timeout
            try:
                if not (cb and AI_STREAM):
                    result = _llm_post_one(messages, max_tokens, temperature,
                                           min(generation_timeout, _job_remaining(generation_timeout)), candidate)
                else:
                    try:
                        result = llm_stream(messages, max_tokens, temperature, cb,
                                            timeout=generation_timeout, model=candidate)
                    except _NoStream as exc:
                        log.warning("مدل %s استریم را پشتیبانی نمی‌کند؛ درخواست عادی امتحان می‌شود: %s", candidate, exc)
                        remaining_candidate = candidate_deadline - time.monotonic()
                        if remaining_candidate <= 1:
                            raise TimeoutError("بودجهٔ مدل برای fallback بدون استریم باقی نمانده است") from exc
                        result = _llm_post_one(messages, max_tokens, temperature,
                                               min(remaining_candidate, _job_remaining(remaining_candidate)), candidate)
            except Exception as first_exc:
                if not _is_message_length_error(first_exc):
                    raise
                # On an upstream single-message-size rejection, retry once with a
                # genuinely smaller chunk size. Reusing the configured cap here used
                # to recreate the same oversized payload and waste the provider retry.
                compact_messages = _compact_messages_for_provider(messages, min(message_cap, 1800))
                retry_left = candidate_deadline - time.monotonic()
                if retry_left <= 1:
                    raise first_exc
                log.warning("Provider rejected message length; retrying model %s once with compact prompt", candidate)
                if cb:
                    cb.model_fallback(idx, candidate + " (compact)", len(models))
                result = _llm_post_one(compact_messages, max_tokens, temperature,
                                       min(retry_left, _job_remaining(retry_left)), candidate)
            if cb:
                cb.last_model = candidate
            _mh_ok(candidate)
            return result
        except Exception as exc:
            _retry = _rate_limit_retry(exc, messages, max_tokens, temperature, candidate)
            if _retry is not None:
                if cb:
                    cb.last_model = candidate
                _mh_ok(candidate)
                return _retry
            _mh_bad(candidate, exc)
            errors.append(f"{candidate}: {type(exc).__name__}: {str(exc)[:280]}")
            if cb:
                cb.rejected_models.add(str(candidate).casefold())
            log.warning("generation model failed (%s/%s): %s", idx, len(models), errors[-1])
    raise RuntimeError("همه مدل‌های ساخت ناموفق بودند؛ " + (" || ".join(errors[:len(models)]) or "همهٔ مدل‌ها در این کار خطا گرفتند و کنار رفتند"))


class PreflightReview(Exception):
    """بعد از تحلیل و قبل از شروع ساخت: بخشی از درخواست با امکانات فعلی دقیقاً شدنی نیست؛ تصمیم با کاربر."""
    def __init__(self, limits):
        super().__init__("preflight review")
        self.limits = limits


_plan_meta = threading.local()    # محدودیت‌های اعلام‌شده در مرحلهٔ برنامه‌ریزی
_gap = threading.local()          # گزارش «چیزی که ربات‌ساز نتونست»؛ هر کار پس‌زمینه در ترد خودش می‌خونه


def _take_gaps(raw):
    out = []
    for x in (raw if isinstance(raw, list) else [])[:3]:
        if isinstance(x, dict) and str(x.get("want") or "").strip():
            out.append({"want": str(x["want"]).strip()[:300], "why": str(x.get("why") or "").strip()[:500],
                        "upgrade": str(x.get("upgrade") or "").strip()[:600]})
    return out


def _reachable_cfg_nodes(cfg):
    nodes = cfg.get("nodes") or {}
    seen, stack = set(), [cfg.get("start"), cfg.get("fallback"), *(cfg.get("commands") or {}).values()]
    while stack:
        nid = stack.pop()
        if nid in seen or nid not in nodes:
            continue
        seen.add(nid)
        n = nodes[nid]
        stack.extend(b["goto"] for row in n.get("buttons", []) for b in row if isinstance(b, dict) and b.get("goto"))
        stack.extend(r["goto"] for r in n.get("route", []) if isinstance(r, dict) and r.get("goto"))
        if n.get("next"):
            stack.append(n["next"])
        for action in _walk(n):
            if action.get("op") == "remind" and action.get("goto"):
                stack.append(action["goto"])
            if isinstance(action.get("pay"), dict) and action["pay"].get("goto"):
                stack.append(action["pay"]["goto"])
    return seen


def _repair_orphan_confirmation_nodes(cfg):
    """Repair only high-confidence orphan success nodes by attaching them to the most related reachable form."""
    nodes = cfg.get("nodes") or {}
    if not nodes:
        return []
    generic = {"form", "saved", "save", "success", "done", "finish", "finished", "completed", "complete",
               "confirmation", "confirmed", "submit", "submitted", "node", "step", "end", "final", "result",
               "menu", "home", "start", "thanks", "thank", "info", "data", "register", "registration",
               "ثبت", "شد", "شده", "موفق", "موفقیت", "ذخیره", "ثبتشد", "تکمیل", "پایان", "نهایی", "تایید",
               "تأیید", "اطلاعات", "فرم", "صفحه", "بخش", "خانه", "شروع", "تشکر"}
    success_re = re.compile(r"(?:^|[_\s-])(saved|success|done|finish(?:ed)?|complete(?:d)?|confirm(?:ed|ation)?|submit(?:ted)?|registered|thank(?:s|you)?|ثبت.?شد|ذخیره.?شد|موفق(?:یت)?)(?:$|[_\s-])", re.I)

    def terms(v):
        vals = re.findall(r"[a-zA-Z0-9_]+|[\u0600-\u06FF]+", str(v or "").casefold())
        return {x.strip("_") for x in vals if len(x.strip("_")) >= 2 and x.strip("_") not in generic}

    changes = []
    # At most the node count, so malformed/cyclic graphs cannot loop this pass forever.
    for _ in range(min(len(nodes), 12)):
        seen = _reachable_cfg_nodes(cfg)
        lost = [nid for nid, n in nodes.items() if nid not in seen and
                success_re.search(nid + " " + str(n.get("title") or "") + " " + str(n.get("text") or ""))]
        if not lost:
            break
        changed = False
        for target in lost:
            target_node = nodes[target]
            target_terms = terms(target + " " + target_node.get("title", "") + " " + target_node.get("text", ""))
            candidates = []
            for source, node in nodes.items():
                if source not in seen:
                    continue
                next_node = node.get("next")
                # Never overwrite an intentional onward route. A form with no next or a next back
                # to start is a common broken-submit pattern; otherwise consider only true terminal nodes.
                has_out = bool(next_node or node.get("route") or any(
                    b.get("goto") for row in node.get("buttons", []) for b in row if isinstance(b, dict)))
                is_form = bool(node.get("fields") or node.get("ask"))
                if is_form:
                    if next_node and next_node != cfg.get("start"):
                        continue
                    priority = 3
                else:
                    if has_out or source == cfg.get("start"):
                        continue
                    priority = 1
                source_terms = terms(source + " " + node.get("title", "") + " " + node.get("text", "") + " " + " ".join(node.get("fields") or []))
                overlap = len(target_terms & source_terms)
                sid_parts = [x for x in re.split(r"[_\W]+", source.casefold()) if x and x not in generic]
                tid_parts = [x for x in re.split(r"[_\W]+", target.casefold()) if x and x not in generic]
                id_overlap = len(set(sid_parts) & set(tid_parts))
                score = overlap * 2 + id_overlap + priority
                if score > priority:
                    candidates.append((score, source, priority))
            if not candidates:
                continue
            candidates.sort(key=lambda item: (-item[0], -item[2], item[1]))
            best_score = candidates[0][0]
            best_priority = candidates[0][2]
            winners = [src for score, src, priority in candidates if score == best_score and priority == best_priority]
            if len(winners) == 1:
                source = winners[0]
                source_node = nodes[source]
                if source_node.get("fields") or source_node.get("ask"):
                    source_node["next"] = target
                else:
                    # `next` is consumed only by a completed form/ask in the runtime. For an ordinary
                    # menu/terminal page, a real goto button is required for the runtime path.
                    target_blob = str(nodes[target].get("title") or "") + " " + str(nodes[target].get("text") or "")
                    label = "Continue" if re.search(r"[A-Za-z]", target_blob) and not re.search(r"[\u0600-\u06FF]", target_blob) else "ادامه"
                    source_node.setdefault("buttons", []).append([{"text": label, "goto": target}])
                changes.append((source, target))
                log.warning("auto-linked orphan confirmation node %s from related reachable node %s", target, source)
                changed = True
                break
        if not changed:
            break
    # Confirmation pages are legitimate terminal nodes but should provide a working way home.
    seen = _reachable_cfg_nodes(cfg)
    for nid, node in nodes.items():
        label_blob = nid + " " + str(node.get("title") or "") + " " + str(node.get("text") or "")
        if nid not in seen or not success_re.search(label_blob) or node.get("fields") or node.get("ask"):
            continue
        has_exit = bool(node.get("next") or node.get("route") or any(
            b.get("goto") for row in node.get("buttons", []) for b in row if isinstance(b, dict)))
        if not has_exit and cfg.get("start") in nodes:
            start_blob = str(nodes[cfg["start"]].get("title") or "") + " " + str(nodes[cfg["start"]].get("text") or "")
            label = "Main menu" if re.search(r"[A-Za-z]", start_blob) and not re.search(r"[\u0600-\u06FF]", start_blob) else "منوی اصلی"
            node.setdefault("buttons", []).append([{"text": label, "goto": cfg["start"]}])
            changes.append((nid, cfg["start"]))
            log.warning("added home route to terminal confirmation node %s", nid)
    return changes


def _extract_builder_request(user):
    """Extract only the user's current request, excluding serialized old config and boilerplate."""
    text = str(user or "")
    match = re.search(r"(?:Bot request|Change request):\n", text)
    if match:
        text = text[match.end():]
    text = text.split("\n\nReminder: reply with the JSON object only", 1)[0]
    return text.strip()


def _repair_explicit_requirements(request_text, cfg, lang):
    """Deterministically enforce two implemented features when explicitly requested: optional photo input and manager username routing."""
    changes, warnings = [], []
    request = str(request_text or "")
    low = request.casefold()
    name = str(cfg.get("name") or "")

    # Explicit operational-manager intent + @username must become actual recipient configuration,
    # not merely a sentence or fake button in the generated UI.
    manager_context = bool(re.search(r"مدیر|مسئول|ادمین|پشتیبان|صاحب.?ربات|admin|manager|owner|staff", low, re.I))
    manager_action = bool(re.search(r"اطلاعات|گزارش|پیام|ارسال|بفرست|عوض|تغییر|قرار.?بده|notify|send|notification|change|assign|set.{0,25}(?:owner|manager|admin)", low, re.I))
    manager_intent = manager_context and manager_action
    # Wording like "از این به بعد مدیر را عوض کن" means replace the operational staff list,
    # not silently add another manager while retaining the old configured admins.
    manager_replace = manager_intent and bool(re.search(
        r"عوض|تغییر|جایگزین|از\s*(?:این|عین)\s*به\s*بعد|\b(?:change|replace|switch)\b", low, re.I))
    handles = []
    if manager_intent:
        for match in re.finditer(r"(?<![A-Za-z0-9_])@([A-Za-z][A-Za-z0-9_]{4,31})", request):
            handle = match.group(1).strip()
            if TG_NAME_RE.fullmatch(handle) and handle.casefold() not in {x.casefold() for x in handles}:
                handles.append(handle)

    if handles:
        desk = cfg.setdefault("desk", {})
        if not isinstance(desk, dict):
            desk = cfg["desk"] = {}
        staff = desk.get("staff") if isinstance(desk.get("staff"), list) else []
        names = desk.get("staff_usernames") if isinstance(desk.get("staff_usernames"), list) else []
        if manager_replace:
            # A requested replacement must not continue notifying old extra admins.
            desk.pop("staff", None)
            normalized = list(handles[:MAX_STAFF])
            desk["staff_usernames"] = normalized
            changes.append(("staff_replaced", tuple(normalized)))
        else:
            normalized = [str(x or "").strip().lstrip("@") for x in names if str(x or "").strip()]
            before = {x.casefold() for x in normalized}
            for handle in handles:
                if handle.casefold() not in before:
                    normalized.append(handle)
                    before.add(handle.casefold())
            capacity = max(0, MAX_STAFF - min(len(staff), MAX_STAFF))
            # Explicitly requested recipients have priority over previously generated username entries.
            if len(normalized) > capacity:
                required = [x for x in handles if x.casefold() in before]
                others = [x for x in normalized if x.casefold() not in {h.casefold() for h in handles}]
                normalized = (required + others)[:MAX_STAFF]
            if normalized:
                desk["staff_usernames"] = normalized[:MAX_STAFF]
        changes.extend(("staff_username", x) for x in handles)

    # A photo field is required only when the request actually asks users to submit/send an image.
    photo_word = bool(re.search(r"عکس|تصویر|photo|image|picture", low, re.I))
    optional_photo = bool(re.search(
        r"عکس\s*ندارم|بدون\s*عکس|اگر\s*(?:عکس|تصویر)\s*ندار|نداشته\s*باشد|(?:عکس|تصویر).{0,25}اختیار(?:ی)?|اختیار(?:ی)?.{0,25}(?:عکس|تصویر)|i\s*(?:do\s*not|don't|dont)\s*have\s*(?:a\s*)?(?:photo|picture|image)|(?:do\s*not|don't|dont|does\s*not|doesn't|doesnt)\s*have\s*(?:a\s*)?(?:photo|picture|image)|no\s*(?:photo|picture|image)|without\s+(?:a\s*)?(?:photo|picture|image)|optional.{0,25}(?:photo|picture|image)|(?:photo|picture|image).{0,25}optional|skip\s*(?:the\s*)?(?:photo|picture|image)",
        low, re.I))
    photo_input_intent = optional_photo or bool(re.search(
        r"بخش.{0,12}(?:عکس|تصویر)|فیلد.{0,12}(?:عکس|تصویر)|کاربر.{0,30}(?:عکس|تصویر).{0,25}(?:بفرست|ارسال|آپلود)|(?:کاربر|مخاطب).{0,20}(?:بفرست|ارسال|آپلود).{0,20}(?:عکس|تصویر)|(?:عکس|تصویر).{0,25}(?:بفرست|ارسال|آپلود|دریافت)|\b(?:photo|image|picture)\s+(?:upload|field|input)\b|\b(?:user|customer)\b.{0,30}\b(?:send|upload|attach|submit)\b.{0,25}\b(?:photo|image|picture)\b",
        low, re.I))
    wants_photo = photo_word and photo_input_intent
    if wants_photo:
        nodes = cfg.get("nodes") if isinstance(cfg.get("nodes"), dict) else {}
        forms = [(nid, node) for nid, node in nodes.items() if isinstance(node, dict) and isinstance(node.get("fields"), list) and node.get("fields")]
        target = None
        if len(forms) == 1:
            target = forms[0]
        elif len(forms) > 1:
            context = (request + " " + name).casefold()
            keys = [
                (r"آگهی|آگهی", "listing"), (r"ثبت.?آگهی|ثبت.?محصول", "register"),
                (r"فروش|فروشنده|خرید|کالا|محصول", "commerce"),
                (r"\b(?:ad|listing|marketplace)\b", "listing_en"),
                (r"\b(?:product|item|sell|sale|buy)\b", "commerce_en"),
            ]
            wanted = {tag for pat, tag in keys if re.search(pat, context, re.I)}
            ranked = []
            for nid, node in forms:
                blob = " ".join([nid, str(node.get("title") or ""), str(node.get("text") or ""), *[str(x) for x in node.get("fields", [])]]).casefold().replace("_", " ")
                score = 0
                if "listing" in wanted or "listing_en" in wanted:
                    score += 5 if re.search(r"آگهی|\b(?:ad|listing)\b", blob, re.I) else 0
                if "register" in wanted:
                    score += 2 if re.search(r"ثبت|register|submit", blob, re.I) else 0
                if "commerce" in wanted or "commerce_en" in wanted:
                    score += 2 if re.search(r"فروش|خرید|کالا|محصول|\b(?:product|item|sell|sale|buy)\b", blob, re.I) else 0
                # An existing photo field is the strongest target for a request that extends an existing form.
                types = node.get("types") if isinstance(node.get("types"), list) else []
                if any(str(t).lower() in ("photo", "photo_optional") for t in types):
                    score += 3
                if score:
                    ranked.append((score, nid, node))
            if ranked:
                ranked.sort(key=lambda x: (-x[0], x[1]))
                if len(ranked) == 1 or ranked[0][0] > ranked[1][0]:
                    target = (ranked[0][1], ranked[0][2])
        if target is None:
            warnings.append("درخواست صریحِ دریافت عکس تشخیص داده شد، اما فرم مقصد با اطمینان مشخص نشد؛ فیلد عکس به فرم اشتباه اضافه نشد. یک فرم ثبت/ارسال مرتبط لازم است.")
        else:
            nid, node = target
            fields = node["fields"]
            types = list(node.get("types") or [])
            types = (types + ["text"] * len(fields))[:len(fields)]
            skips = list(node.get("skip") or [])
            skips = (skips + [""] * len(fields))[:len(fields)]
            photo_idx = next((i for i, t in enumerate(types) if str(t).lower() in ("photo", "photo_optional")), None)
            desired_type = "photo_optional" if optional_photo else "photo"
            skip_label = "I don't have a photo" if lang == "en" else "عکس ندارم"
            photo_satisfied = False
            if photo_idx is not None:
                photo_satisfied = True
                types[photo_idx] = desired_type
                skips[photo_idx] = (skips[photo_idx] or skip_label) if optional_photo else ""
                if types != (node.get("types") or []) or skips != (node.get("skip") or []):
                    changes.append(("photo_field_normalized", nid))
            elif len(fields) < 7:
                # Engine runtime supports sequential answers from an arbitrary list length; allow a
                # single deterministic 7th field here instead of chaining a second form (which would
                # reset saved answers and send the submission too early).
                fields.append("Send the photo (optional)." if lang == "en" and optional_photo else
                              "Send the photo." if lang == "en" else
                              "عکس را ارسال کن (اختیاری)." if optional_photo else "عکس را ارسال کن.")
                types.append(desired_type)
                skips.append(skip_label if optional_photo else "")
                if isinstance(node.get("save"), list):
                    node["save"].append("")
                photo_satisfied = True
                changes.append(("photo_field_added", nid))
            else:
                warnings.append(f"فرم «{nid}» از قبل به ۷ سؤال رسیده است؛ فیلد عکس خودکار اضافه نشد تا ساختار ذخیره‌سازی فرم ناخواسته تغییر نکند.")
            if photo_satisfied and len(fields) <= 7:
                node["types"] = types
                if optional_photo:
                    node["skip"] = skips
                elif any(skips):
                    node["skip"] = skips
            if photo_satisfied:
                changes.append(("photo_requirement_satisfied", nid))

    # An explicit request to send submitted information to the named manager overrides silent forms;
    # otherwise the setting would suppress the exact notification the user asked for.
    if manager_intent and handles:
        for nid, node in (cfg.get("nodes") or {}).items():
            if isinstance(node, dict) and node.get("fields") and node.get("silent"):
                node.pop("silent", None)
                changes.append(("form_notifications_enabled", nid))

    # If there is a configured manager, add a truthful, visible onboarding instruction to the owner.
    configured = (cfg.get("desk") or {}).get("staff_usernames", []) if isinstance(cfg.get("desk"), dict) else []
    requested = {x.casefold() for x in handles}
    confirmed = [str(x).lstrip("@") for x in configured if str(x).lstrip("@").casefold() in requested]
    return changes, warnings, confirmed


def _repair_reserved_write_vars(config):
    """Deterministically rename built-in/read-only names used as custom *write* targets.

    Names such as `name` are valid built-ins for reading a Telegram user's display name,
    but invalid as form storage/action destinations. Instead of silently dropping these
    writes and forcing another expensive model round-trip, normalize only write positions.
    Read-only conditions and ordinary `{name}` greeting placeholders remain untouched.
    """
    if not isinstance(config, dict):
        return config, {}
    cfg = copy.deepcopy(config)
    aliases = {
        "name": "customer_name", "first_name": "customer_first_name",
        "last_name": "customer_last_name", "full_name": "customer_full_name",
        "username": "customer_username", "id": "customer_id", "lang": "user_lang",
        "premium": "user_premium", "is_owner": "owner_flag", "is_admin": "admin_flag",
        "bot_name": "target_bot_name", "bot_username": "target_bot_user",
        "text": "submitted_text", "param": "input_param", "visits": "visit_count",
        "refs": "ref_count", "ref_link": "referral_link", "date": "form_date",
        "time": "form_time", "hour": "current_hour", "weekday": "week_day",
        "ticket_no": "ticket_number",
    }
    occupied = set()
    for key in ("vars", "globals"):
        if isinstance(cfg.get(key), dict):
            occupied.update(str(k).strip().lower() for k in cfg[key])
    for node in (cfg.get("nodes") or {}).values() if isinstance(cfg.get("nodes"), dict) else []:
        if isinstance(node, dict):
            occupied.update(str(v).strip().lower() for v in (node.get("save") or []) if v)

    writers = set(ACT_OPS)
    reserved = set(BUILTINS)
    to_rename = set()
    if isinstance(cfg.get("vars"), dict):
        to_rename.update(str(k).strip().lower() for k in cfg["vars"] if str(k).strip().lower() in reserved)
    if isinstance(cfg.get("globals"), dict):
        to_rename.update(str(k).strip().lower() for k in cfg["globals"] if str(k).strip().lower() in reserved)
    nodes = cfg.get("nodes") if isinstance(cfg.get("nodes"), dict) else {}
    for node in nodes.values():
        if not isinstance(node, dict):
            continue
        to_rename.update(str(v).strip().lower() for v in (node.get("save") or [])
                         if str(v or "").strip().lower() in reserved)
        if isinstance(node.get("growth"), dict) and str(node["growth"].get("var") or "").strip().lower() in reserved:
            to_rename.add(str(node["growth"].get("var")).strip().lower())

    def scan_actions(obj):
        if isinstance(obj, dict):
            op = str(obj.get("op") or "").strip().lower()
            var = str(obj.get("var") or "").strip().lower()
            if op in writers and var in reserved:
                to_rename.add(var)
            for value in obj.values():
                scan_actions(value)
        elif isinstance(obj, list):
            for value in obj:
                scan_actions(value)
    scan_actions(cfg)
    if not to_rename:
        return cfg, {}

    mapping = {}
    for old in sorted(to_rename):
        base = aliases.get(old, ("form_" + old)[:20])
        base = base[:20]
        candidate, n = base, 2
        while candidate in occupied or candidate in reserved or not VAR_RE.fullmatch(candidate):
            suffix = "_" + str(n)
            candidate = base[:20-len(suffix)] + suffix
            n += 1
        mapping[old] = candidate
        occupied.add(candidate)

    for key in ("vars", "globals"):
        source = cfg.get(key)
        if isinstance(source, dict):
            renamed = {}
            for old, value in source.items():
                k = str(old).strip().lower()
                renamed[mapping.get(k, k)] = value
            cfg[key] = renamed

    def rewrite(obj):
        if isinstance(obj, dict):
            op = str(obj.get("op") or "").strip().lower()
            if op in writers and str(obj.get("var") or "").strip().lower() in mapping:
                obj["var"] = mapping[str(obj["var"]).strip().lower()]
            if isinstance(obj.get("save"), list):
                obj["save"] = [mapping.get(str(v or "").strip().lower(), v) if v else v for v in obj["save"]]
            if isinstance(obj.get("growth"), dict):
                old = str(obj["growth"].get("var") or "").strip().lower()
                if old in mapping:
                    obj["growth"]["var"] = mapping[old]
            for value in obj.values():
                rewrite(value)
        elif isinstance(obj, list):
            for value in obj:
                rewrite(value)
    rewrite(cfg)
    log.warning("Normalized reserved write variables: %s", mapping)
    return cfg, mapping


def _call_llm(user, lang, final, media_ids, acc, guard=False, check_cfg=False, nodes_cap=None):
    txt, usage = llm_run([{"role": "system", "content": SYSTEM_PROMPT + (LANG_GUARD if guard else "")}, {"role": "user", "content": user}], AI_MAX_TOKENS)
    _record_usage(acc, usage)
    cb = getattr(_prog, "cb", None)
    if cb:
        cb.stage("validate", 68.0)
    try:
        raw, repaired_json = _loads_json_with_safe_repairs(txt)
        if repaired_json:
            log.info("AI builder returned repairable JSON syntax; repaired before config validation")
    except ValueError as exc:
        model_name = getattr(cb, "last_model", None) if cb else None
        raise ValueError(f"پاسخ ساخت مدل JSON معتبر نداشت [model={model_name or 'unknown'}]: {str(exc)[:340]}") from exc
    if not isinstance(raw, dict) or not isinstance(raw.get("config"), dict):
        raise ValueError("پاسخ AI فاقد بخش config بود")
    gaps = _take_gaps(raw.get("unsupported"))
    warns = []
    cfg_foreign = guard and check_cfg and foreign_in(raw["config"])
    if guard:                                   # قبل از اعتبارسنجی پاک می‌کنیم تا دکمه/متن نیمه‌کاره نمونه
        raw["config"] = scrub_deep(raw["config"])
    raw["config"], renamed_vars = _repair_reserved_write_vars(raw["config"])
    if renamed_vars:
        log.info("Reserved variable destinations were normalized before validation (%d mappings)", len(renamed_vars))
    cfg = sanitize(raw["config"], media=media_ids, warns=warns, nodes_cap=nodes_cap)
    auto_links = _repair_orphan_confirmation_nodes(cfg)
    if auto_links:
        log.info("auto-repaired %d orphan confirmation node(s)", len(auto_links))
    original_request = _extract_builder_request(user)
    feature_changes, feature_warnings, requested_staff = _repair_explicit_requirements(original_request, cfg, lang)
    if feature_changes:
        log.info("applied %d deterministic request repair(s): %s", len(feature_changes), feature_changes[:8])
    if feature_warnings:
        warns.extend(feature_warnings)
    # Ignore builder-reported gaps for requirements that the deterministic repair has actually fulfilled.
    if any(kind == "photo_requirement_satisfied" for kind, *_ in feature_changes):
        gaps = [g for g in gaps if not re.search(r"عکس|تصویر|photo|image|picture", " ".join(str(g.get(k) or "") for k in ("want", "why")), re.I)]
    if any(kind == "staff_username" for kind, *_ in feature_changes):
        gaps = [g for g in gaps if not re.search(r"مدیر|مسئول|ادمین|پشتیبان|آیدی|نام کاربری|اطلاعات|ارسال|staff|manager|owner|admin|username|notify", " ".join(str(g.get(k) or "") for k in ("want", "why")), re.I)]
    if auto_links and not any("unreachable nodes" in item.lower() for item in lint(cfg)):
        gaps = [g for g in gaps if "unreachable nodes" not in str(g.get("why") or "").lower()]
    thinking = str(raw.get("thinking") or "").strip()[:900]
    ideas = [str(x).strip()[:80] for x in (raw.get("ideas") if isinstance(raw.get("ideas"), list) else []) if str(x).strip()][:3]
    if lang == "fa":
        fa, la = _count(thinking)
        bad_lang = not thinking or la > fa or has_foreign(thinking)          # توضیح انگلیسی/خالی/چینی و ...
        if guard:
            bad_lang = bad_lang or foreign_in([ideas, gaps]) or cfg_foreign
        if bad_lang:
            if not final:
                raise ThinkLang(cfg, ideas)
            thinking = scrub_foreign(thinking) if (thinking and la <= fa) else ""
            if _count(thinking)[0] < 12:
                thinking = FALLBACK_THINKING
        if guard:                               # آخرین خط دفاعی: هر نویسه‌ی غیرفارسی باقی‌مونده حذف می‌شه
            ideas, gaps = [x for x in scrub_deep(ideas) if x], [g for g in scrub_deep(gaps) if g.get("want")]
    if requested_staff:
        if lang == "en":
            manager_note = " For private notifications, " + ", ".join("@" + x for x in requested_staff) + " must open this bot and press /start once; BotFather ownership is not transferred."
        else:
            manager_note = " برای دریافت پیام‌ها، " + ", ".join("@" + x for x in requested_staff) + " باید یک‌بار /start همین ربات را بزند؛ انتقال مالکیت BotFather انجام نمی‌شود."
        if manager_note.strip() not in thinking:
            note = manager_note.strip()
            thinking = thinking[:max(0, 899 - len(note))].rstrip() + " " + note
            thinking = thinking.strip()[:900]
    # هر تغییری که اعتبارسنج مجبور شده روی خروجی اعمال کند، نشانه‌ی احتمالیِ اجرا نشدن دقیق درخواست است؛
    # برای جلوگیری از تحویل بی‌اطلاع نسخه‌ی ناقص، آن را هم به مرحله‌ی تأیید کاربر می‌فرستیم.
    for w in warns:
        msg = str(w).strip()
        if msg and not any(msg in str(g.get("why", "")) for g in gaps):
            gaps.append({"want": "بخشی از ساختار درخواستی در اعتبارسنجی خودکار تغییر کرد", "why": msg[:500],
                         "upgrade": "بررسی دستی این بخش و افزودن پشتیبانی کامل در موتور ربات‌ساز"})
        if len(gaps) >= 3:
            break
    _gap.items = gaps[:3]
    return thinking, cfg, ideas, warns


def media_brief(items):
    """فهرست رسانه‌های کاربر برای هوش مصنوعی"""
    return json.dumps([{"id": m["id"], "kind": m["kind"], "name": m["name"]} for m in items], ensure_ascii=False)


def build_user(prompt, current, lang, media_items, note_extra=""):
    if lang == "fa":
        note = "OUTPUT LANGUAGE: Persian (فارسی). The \"thinking\" and \"ideas\" fields and all node texts/button labels MUST be written in Persian. Do not write them in English."
    else:
        note = "OUTPUT LANGUAGE: the same language as the user's request below (\"thinking\" and \"ideas\" included)."
    if note_extra:
        note += " " + note_extra
    parts = [note, "MEDIA LIBRARY (ids you may use in node.media / node.done_media): " + (media_brief(media_items) if media_items else "empty")]
    if current:
        parts.append("Current config:\n" + json.dumps(current, ensure_ascii=False))
        parts.append("Change request:\n" + prompt)
    else:
        parts.append("Bot request:\n" + prompt)
    parts.append("Reminder: reply with the JSON object only; " +
                 ("\"thinking\" and \"ideas\" in Persian." if lang == "fa" else "\"thinking\" and \"ideas\" in the request's language."))
    return "\n\n".join(parts)


def _merge_gap_items(*groups, limit=3):
    """ترکیب گزارش‌ها بدون تکرار؛ موارد ممیزی نهایی در اولویت‌اند."""
    out = []
    seen = set()
    for group in groups:
        for item in group or []:
            if not isinstance(item, dict):
                continue
            want = str(item.get("want") or "").strip()
            if not want:
                continue
            key = (want.casefold(), str(item.get("why") or "").strip().casefold())
            if key in seen:
                continue
            seen.add(key)
            out.append({"want": want[:300], "why": str(item.get("why") or "").strip()[:500],
                        "upgrade": str(item.get("upgrade") or "").strip()[:600]})
            if len(out) >= limit:
                return out
    return out


def _task_hash(value):
    try:
        raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    except Exception:
        raw = str(value)
    return hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest()


# ───────────── بررسی قطعی (بدون مدل) پیش از ساخت: چیزهایی که موتور مطمئناً ندارد ─────────────
_STATIC_LIMITS = [
    (r"(ممبر\s*گیر|عضو\s*گیر|ممبرگیر|سفارش\s*(?:دادن\s*)?(?:ممبر|عضو)|تبادل\s*(?:ممبر|عضو)|(?:ممبر|عضو)\s*(?:بگیر|بده|سفارش)|member\s*(?:adder|exchange|order))",
     "ساخت ربات ممبرگیر/تبادل عضو برای کانال‌ها و گروه‌های کاربران",
     "موتور فعلی فقط روی خود ربات و ابزار پایهٔ مدیریت گروه کار می‌کند؛ افزودن عضو به کانال/گروه دیگران، بررسی واقعی عضویت در کانال‌های دیگر و پیگیری لفت دادن آن‌ها پشتیبانی نمی‌شود.",
     "سفارش عضو به‌صورت فرم و تیکت برای مالک، همراه با سکه، رفرال، گردونه و پنل مالک به‌صورت سیستم داخلی ربات", "members.inject"),
    (r"(لفت|لیو\s*داد|خروج\s*از\s*(?:کانال|گروه)|left\s+the\s+(?:channel|group))",
     "کسر امتیاز یا سکه هنگام خروج کاربر از کانال/گروه",
     "ربات‌ساز رویداد خروج کاربران از کانال‌های دیگران را دریافت نمی‌کند.",
     "جایزهٔ عضویت بدون کسر بعدی، یا تأیید دستی توسط مالک", "members.inject"),
    (r"(کانال|گروه)\s*های?\s*خصوصی|private\s*(?:channel|group)",
     "کار با کانال/گروه خصوصی دیگران",
     "ربات‌ساز به کانال‌ها و گروه‌های خصوصی دیگران دسترسی مدیریتی ندارد.",
     "دریافت لینک دعوت از کاربر و ارسال سفارش به مالک", "members.inject"),
    (r"(درگاه\s*(?:بانکی|پرداخت|زرین|پی)|زرین\s*پال|آیدی\s*پی|idpay|zarinpal|پرداخت\s*(?:آنلاین\s*)?(?:با\s*)?کارت|کارت\s*به\s*کارت)",
     "پرداخت با درگاه بانکی یا کارت‌به‌کارت خودکار",
     "فقط پرداخت با ستارهٔ تلگرام پشتیبانی می‌شود و تأیید خودکار پرداخت بانکی وجود ندارد.",
     "پرداخت با ستارهٔ تلگرام، یا ثبت سفارش با تیکت و تأیید دستی مالک", "pay.bank_gateway"),
    (r"(?:خودکار|اتوماتیک).{0,40}(?:منتشر|پست|ارسال).{0,25}کانال|(?:منتشر|پست|ارسال).{0,40}کانال.{0,15}(?:خودکار|اتوماتیک)|(?:آگهی|پست).{0,30}در\s*کانال.{0,10}منتشر",
     "انتشار خودکار آگهی یا پست کاربر در کانال",
     "موتور بعد از پر شدن فرم، پیام را خودکار در کانال نمی‌گذارد؛ فقط مالک با دستور /post پیام را در کانال منتشر می‌کند.",
     "ثبت آگهی در فهرست داخل ربات + ارسال آگهی و عکس برای مالک تا با /post در کانال بگذارد", "channel.auto_post"),
    (r"(?:سر\s*وقت|وقت\s*های?\s*مشخص|وقت\s*مشخص|زمان.{0,6}مشخص|زمان\s*بندی|زمانبندی|ساعت\s*(?:مشخص|معین|خاص|دلخواه)|هر\s*(?:روز|هفته|شب|ساعت)|روزانه|باخبر|دوره\s*ای|cron|schedul|timed|auto[-\s]?post)"
     r".{0,60}(?:پست|آگهی|مطلب|محتوا|منشور|پیام).{0,40}(?:کانال|گروه|سوپرگروپ|channel)"
     r"|(?:پست|آگهی|مطلب|محتوا|منشور|پیام).{0,60}(?:کانال|گروه|سوپرگروپ|channel).{0,50}"
     r"(?:سر\s*وقت|وقت\s*های?\s*مشخص|وقت\s*مشخص|زمان.{0,6}مشخص|زمان\s*بندی|زمانبندی|ساعت\s*(?:مشخص|معین|خاص|دلخواه)|هر\s*(?:روز|هفته|شب|ساعت)|روزانه|باخبر|دوره\s*ای|cron|schedul|timed|auto[-\s]?post)",
     "پست‌گذاری خودکار یا زمان‌بندی‌شده در کانال/گروه در زمان‌های مشخص",
     "موتور فعلی زمان‌بند عمومی (cron/تایمر کانال) ندارد و انتشار در کانال فقط با تأیید و دستور مالک (/post) انجام می‌شود؛ ارسال خودکار یا زمان‌بندی‌شدهٔ پست به کانال پشتیبانی نمی‌شود.",
     "ثبت و ذخیرهٔ پست‌ها داخل ربات (فرم آگهی) + یادآور زمان‌دار (remind) برای مالک + انتشار با دستور /post توسط مالک", "channel.auto_post"),
    (r"(پورسانت|کمیسیون|درصد\s*(?:از\s*)?(?:خرید|درآمد|سود)\s*(?:زیر\s*مجموعه|دعوت))",
     "پورسانت از خرید یا درآمد زیرمجموعه‌ها",
     "موتور موجودی یک کاربر را بر اثر عمل کاربر دیگر تغییر نمی‌دهد؛ فقط پاداش ثابت لحظهٔ دعوت (on_ref) پشتیبانی می‌شود.",
     "پاداش ثابت برای هر دعوت یا تبدیل قطعه‌های پازل به سکه", "referral.commission"),
    (r"(مالک|ادمین)\s*(?:می\s*?تون[هد]?|بتون[هد]?)\s*(?:به\s*)?(?:کاربر)?\s*(?:سکه|امتیاز|اعتبار)\s*(?:بده|اضافه)",
     "اضافه‌کردن دستی سکه به کاربر دلخواه توسط مالک",
     "اکشن‌های موتور فقط روی کیف خود کاربرِ در حال استفاده کار می‌کنند.",
     "پرداخت با ستارهٔ تلگرام برای شارژ خودکار، یا ثبت درخواست با تیکت", "wallet.cross_user"),
    (r"(بازی\s*(?:آنلاین|لحظه\s*ای)\s*(?:دو\s*نفره|چند\s*نفره)|multiplayer|real[-\s]?time\s*game)",
     "بازی آنلاین لحظه‌ای چندنفره",
     "بازی‌های لحظه‌ای هم‌زمان پشتیبانی نمی‌شوند.",
     "بازی تک‌نفره با سکه و رتبه‌بندی", "game.realtime_multiplayer"),
    (r"(تماس\s*صوتی|تماس\s*تصویری|voice\s*call|video\s*call)",
     "تماس صوتی/تصویری",
     "Bot API تلگرام تماس تلفنی برای ربات‌ها ارائه نمی‌کند.",
     "گفتگوی متنی با دستیار هوشمند و ارجاع به پشتیبان", "voice.video_call"),
]


def _static_limits(prompt):
    """بررسی قطعی قبل از ساخت؛ هر مورد با طبقه‌بندی ENGINE_LIMIT و شناسهٔ قراردادی قابلیت.
    جستجوی اینلاین از این فهرست حذف شد: موتور با _inline_answer و cfg.inline آن را پشتیبانی می‌کند (status=engine_only)."""
    text = str(prompt or "")
    out = []
    for pat, want, why, alt, feat in _STATIC_LIMITS:
        if re.search(pat, text, re.I):
            out.append({"kind": "ENGINE_LIMIT", "feature": feat, "want": want, "why": why,
                        "upgrade": "جایگزین: " + alt})
    return out[:4]


def _autolink_unreachable(cfg, issues):
    """گره‌های بدون مسیر را به‌صورت قطعی (بدون مدل) به منوی شروع وصل می‌کند."""
    names = []
    for it in issues:
        if it.startswith("unreachable nodes") and "):" in it:
            names += [x.strip() for x in it.split("):", 1)[1].split(",") if x.strip()]
    nodes = cfg.get("nodes") or {}
    names = [n for n in names if n in nodes and n != cfg.get("start")]
    start = nodes.get(cfg.get("start"))
    if not names or not isinstance(start, dict):
        return False
    rows = start.setdefault("buttons", [])
    changed = False
    for n in names:
        title = str(nodes[n].get("title") or n)[:22]
        btn = {"text": title, "goto": n}
        if len(rows) < 6:
            rows.append([btn]); changed = True
        else:
            row = next((r for r in rows if len(r) < 3), None)
            if row is not None:
                row.append(btn); changed = True
    return changed


def _fix_structure_deterministically(cfg):
    issues = lint(cfg)
    for _ in range(4):
        if not _autolink_unreachable(cfg, issues):
            break
        issues = lint(cfg)
    return issues


# -*- coding: utf-8 -*-
# خط ساخت ۳.۶: Spec → کامپایلر قطعی → تست پذیرش
# نقش مدل زبانی فقط «درک درخواست و تولید Spec کوچک» است؛ کانفیگ ربات هرگز مستقیم توسط مدل تولید نمی‌شود.
# ممیزی نهایی LLM وجود ندارد؛ تأیید نهایی با تست پذیرش روی موتور واقعی (engine_accept) انجام می‌شود.


def _spec_current_summary(current, request=""):
    """Compact, request-aware index of the existing bot for safe edit planning.

    Include the full identifier index (within a safe cap) and detail the nodes most
    relevant to the current request. This avoids planning against only the first few
    nodes of a larger bot.
    """
    if not isinstance(current, dict):
        return ""
    nodes = current.get("nodes") or {}
    if not isinstance(nodes, dict):
        nodes = {}
    from modules import normalize_text
    req_words = {x for x in re.findall(r"[a-zA-Z0-9_]+|[\u0600-\u06FF]+", normalize_text(request).casefold()) if len(x) >= 3}

    def node_text(nid, node):
        if not isinstance(node, dict):
            return str(nid)
        pieces = [str(nid), str(node.get("title") or ""), str(node.get("text") or "")]
        for row in (node.get("buttons") or [])[:8]:
            for button in (row or [])[:4]:
                if isinstance(button, dict):
                    pieces.extend((str(button.get("text") or ""), str(button.get("goto") or "")))
        return " ".join(pieces)

    scored = []
    for index, (nid, node) in enumerate(nodes.items()):
        words = {x for x in re.findall(r"[a-zA-Z0-9_]+|[\u0600-\u06FF]+", node_text(nid, node).casefold()) if len(x) >= 3}
        scored.append((len(req_words & words), index, nid, node))
    relevant = [x for x in scored if x[0] > 0]
    relevant.sort(key=lambda x: (-x[0], x[1]))
    details = relevant[:16] if relevant else scored[:10]

    node_index = []
    for _, _, nid, node in scored[:120]:
        title = str(node.get("title") or "")[:24] if isinstance(node, dict) else ""
        node_index.append([str(nid)[:40], title])

    summary = {
        "name": str(current.get("name") or "")[:30],
        "start": current.get("start") or "start",
        "fallback": current.get("fallback"),
        "node_count": len(nodes),
        "node_index": node_index,
        "node_index_truncated": max(0, len(nodes) - len(node_index)),
        "relevant_nodes": [],
        "vars": list((current.get("vars") or {}).keys())[:50],
        "globals": list((current.get("globals") or {}).keys())[:30],
        "commands": list((current.get("commands") or {}).keys())[:30],
        "configured_sections": [k for k in ("mod", "group", "join", "desk", "channel", "rss", "games") if current.get(k)],
    }
    for _, _, nid, node in details:
        if not isinstance(node, dict):
            continue
        buttons = []
        for row in (node.get("buttons") or [])[:6]:
            for b in (row or [])[:3]:
                if isinstance(b, dict):
                    buttons.append({"text": str(b.get("text") or "")[:24], "goto": b.get("goto"),
                                    "action": [a.get("op") for a in (b.get("do") or []) if isinstance(a, dict)][:3]})
        summary["relevant_nodes"].append({
            "id": nid, "title": str(node.get("title") or "")[:30],
            "text": re.sub(r"\s+", " ", str(node.get("text") or ""))[:120],
            "buttons": buttons[:8], "fields": [str(x)[:35] for x in (node.get("fields") or [])[:6]],
            "actions": [a.get("op") for a in (node.get("do") or []) if isinstance(a, dict)][:6],
            "next": node.get("next"), "routes": len(node.get("route") or []),
        })
    # Keep the context compact without slicing through JSON and losing the structure.
    packed = json.dumps(summary, ensure_ascii=False, separators=(",", ":"))
    while len(packed) > 6000 and summary["relevant_nodes"]:
        summary["relevant_nodes"].pop()
        packed = json.dumps(summary, ensure_ascii=False, separators=(",", ":"))
    while len(packed) > 6000 and len(summary["node_index"]) > 40:
        summary["node_index"].pop()
        summary["node_index_truncated"] = max(0, len(nodes) - len(summary["node_index"]))
        packed = json.dumps(summary, ensure_ascii=False, separators=(",", ":"))
    for key in ("vars", "globals", "commands"):
        while len(packed) > 6000 and summary[key]:
            summary[key].pop()
            packed = json.dumps(summary, ensure_ascii=False, separators=(",", ":"))
    return packed


def ask_spec(prompt, lang="fa", acc=None, current=None):
    """یک فراخوانی مدل برای تولید Spec؛ اگر JSON/Schema/پوشش نامعتبر بود یک تلاش جایگزین با بازخورد خطاها؛
    اگر باز هم نامعتبر بود، خطا با علت واقعی گزارش می‌شود (بدون تحویل خروجی نامعتبر). خروجی مدل هرگز مستقیم وارد موتور نمی‌شود.
    بودجهٔ زمانی واقعی: AI_SPEC_TIMEOUT (پیش‌فرض ۱۵۰s) برای هر مدل و AI_SPEC_TOTAL_TIMEOUT (پیش‌فرض ۴۲۰s)
    برای کل فاز؛ این بودجه باید برای تولید JSON کامل با مدل‌های رایگان کافی باشد."""
    import spec as _spec
    cb = getattr(_prog, "cb", None)
    msgs = _spec.spec_prompt(prompt, _spec_current_summary(current, prompt), lang)
    spec_timeout = max(30, _int("AI_SPEC_TIMEOUT", 150))
    spec_total = max(spec_timeout, _int("AI_SPEC_TOTAL_TIMEOUT", 420))
    last_err = None
    for attempt in (0, 1):          # ۱) مدل ترجیحی  ۲) مدل‌های جایگزین (با بازخورد خطاهای قبلی)
        try:
            if cb:
                cb.stage("analyze", 14.0 + 4.0 * attempt)
            txt, usage = llm_post(msgs, 3000, temperature=0.2, timeout=spec_timeout,
                                  max_models=1 if attempt == 0 else None,
                                  total_timeout=spec_total)
            if acc is not None:
                _record_usage(acc, usage)
            sp = _spec.parse_llm_spec(txt, require_requirements=True,
                                      expected_intent="edit" if current is not None else "create",
                                      request_context=prompt)  # intent از مسیر ذخیره‌سازی تعیین می‌شود؛ بازپیوند کاتالوگ با متن درخواست انجام می‌شود
            import coverage as _coverage
            recovered = _coverage.reconcile_spec(sp, prompt)
            if recovered:
                log.warning("Spec catalog reconciliation recovered registered modules: %s", recovered)
            # A parseable Spec can still be semantically mis-mapped (e.g. one row
            # combines a supported behavior with an unrelated private setting). Give
            # the model exactly one bounded correction opportunity before preflight.
            _planning_gaps = _coverage.unmet_items(sp, prompt)
            _planning_defects = [d for d in _planning_gaps if d.get("kind") == "BUILD_DEFECT"]
            if _planning_defects:
                last_err = _spec.SpecError("پوشش معنایی Spec ناقص یا مبهم است", [
                    f"نیازمندی: {d.get('want', '')} | علت: {d.get('why') or d.get('evidence', '')}"
                    for d in _planning_defects[:4]])
                if attempt == 0:
                    if cb:
                        cb.reject_last_model()
                    msgs = msgs + [{"role": "user", "content":
                        "Spec از نظر ساختار JSON معتبر بود، اما نگاشت این نیازمندی‌ها معتبر نیست: "
                        + "؛ ".join(last_err.errors[:4])
                        + "\nهر خواسته را از متن اصلی کاربر استخراج کن و source_quote را عیناً از همان متن کپی کن. "
                        "عبارت‌های داخل دستور سیستم، شناسه‌های نمونه، توضیحات فنی و noteهای خودت را نیازمندی کاربر فرض نکن. "
                        "برای هر رفتار مستقل یک requirement جدا بساز؛ هر requirement covered باید به ماژول واقعی و feature.req متصل باشد. "
                        "ماژول موجود را با عبارت‌های معادل کاتالوگ پیدا کن. فقط JSON کامل بده."}]
                    log.warning("Spec semantic coverage needs one correction attempt: %s", last_err.errors[:3])
                    continue
                # A second invalid semantic plan is an internal BUILD_DEFECT, not a
                # user-facing catalog/engine limitation. Never pass it to the compiler.
                raise last_err
            # Spec ساختاراً معتبر اما «صفر پوشش»: هیچ نیازمندی اصلی به قابلیت واقعی متصل نشد.
            # چنین خروجی هرگز کامپایل نمی‌شود (گیت «هیچ‌یک از نیازمندی‌های اصلی»)؛ به‌جای
            # بازگشت بی‌فایده به PreflightReview، همین‌جا یک فرصت ترمیم محدود به مدل داده می‌شود.
            if sp.get("requirements") and not _coverage.covered_requirements(sp, prompt):
                last_err = _spec.SpecError("هیچ نیازمندی اصلی با قابلیت واقعی کاتالوگ پوشش نشد", [
                    f"نیازمندی «{r.get('want', '')}» با وضعیت {r.get('status', '')} به هیچ ماژول اجرایی متصل نشده است"
                    for r in sp.get("requirements")[:4]])
                if attempt == 0:
                    if cb:
                        cb.reject_last_model()
                    msgs = msgs + [{"role": "user", "content":
                        "پاسخ قبلی هیچ قابلیت واقعی کاتالوگ نداشت (features خالی یا بدون نگاشت معتبر): "
                        + "؛ ".join(last_err.errors[:4])
                        + "\nاصلاح دقیق و الزامی: خواسته‌های قابل‌اجرا را با شناسه‌های واقعی کاتالوگ در features بنویس و "
                        "هر نیازمندی covered را به ماژول واقعی وصل کن؛ خواسته‌های اجرانشدنی را صادقانه catalog_missing یا "
                        "با اثبات قطعی engine_limit ثبت کن. همان درخواست کامل را فقط به‌صورت JSON بده."}]
                    log.warning("Spec has zero covered requirements; one correction attempt: %s", last_err.errors[:3])
                    continue
                raise last_err
            if cb:
                cb.stage("analyze", 24.0)
            log.info("Spec produced by model: features=%s requirements=%d",
                     [f.get("type") for f in sp["features"]], len(sp.get("requirements") or []))
            return sp
        except _spec.SpecError as e:
            last_err = e
            log.warning("Spec نامعتبر (تلاش %s): %s", attempt + 1, e.errors[:4])
            if cb:
                cb.reject_last_model()
            if attempt == 0:
                # تلاش جایگزین کنترل‌شده: همان قرارداد + بازخورد دقیق و قابل‌اقدام خطاها
                msgs = msgs + [{"role": "user", "content":
                    "پاسخ قبلی این ایرادها را داشت: " + "؛ ".join(e.errors[:4]) +
                    "\nاصلاح دقیق و الزامی: "
                    "۱) features فقط با شناسه‌های واقعی کاتالوگ (همان فهرست بالا)؛ قابلیتی که در کاتالوگ نیست را هرگز در features ننویس — "
                    "آن خواسته را در requirements با status=catalog_missing و دلیل صادقانه ثبت کن. "
                    "۲) هیچ خواسته‌ای را با start_menu/about/support یا قابلیت عمومی دیگری جایگزین نکن. "
                    "۳) هر نیازمندی covered باید با features و req به یک ماژول واقعاً مرتبط وصل باشد؛ اگر ماژول متناظر در کاتالوگ هست حتماً آن را انتخاب کن. "
                    "۴) اگر یک نیازمندی مستقل قابل اجرا نیست، همان نیازمندی را صادقانه catalog_missing یا در صورت وجود اثبات قطعی engine_limit ثبت کن. "
                    "همان درخواست کامل را دوباره و فقط به‌صورت JSON بده."}]
        except ThinkLang:
            raise
        except Exception as e:                     # خطای ارائه‌دهنده/شبکه: فقط مدل‌های جایگزین، نه حلقه
            last_err = e
            log.warning("مدل برای Spec پاسخ نداد (تلاش %s): %s: %s", attempt + 1, type(e).__name__, str(e)[:200])
    detail = (("؛ ".join(last_err.errors[:3])) if isinstance(last_err, _spec.SpecError)
              else (str(last_err)[:220] or "پاسخ نامعتبر")) if last_err else "پاسخ نامعتبر"
    raise RuntimeError(
        "پس از دو تلاش کنترل‌شده، Spec قابل اعتبارسنجی تولید نشد؛ آخرین علت: %s. "
        "این خطا به‌تنهایی خرابی مدل یا کمبود بودجه را ثابت نمی‌کند؛ جزئیات مرحله و پاسخ برای عیب‌یابی ثبت شده است. "
        "توکنی کسر نشد و خروجی نامعتبر ذخیره نشد." % detail)


def _spec_checkpoint(cb, prompt, current, sp, phase, last_error="", coverage=None):
    """checkpoint مقاوم: Spec معتبر ذخیره می‌شود تا تعویض مدل/ادامهٔ کار از همان نقطه ممکن باشد."""
    if not (cb and getattr(cb, "jid", None)):
        return
    try:
        st = {"version": 3, "spec": sp, "request_hash": _task_hash(prompt),
              "base_hash": _task_hash(current) if isinstance(current, dict) else "new",
              "phase": phase, "last_error": str(last_error or "")[:400], "t": _core_now()}
        if coverage:
            st["coverage"] = coverage
        db.jobs.update_one({"_id": cb.jid, "status": {"$in": ["running", "saving"]}}, {"$set": {"build_state": st}})
    except Exception:
        log.exception("spec checkpoint failed")


def _load_spec_checkpoint(cb, prompt, current):
    """بازیابی Spec ذخیره‌شدهٔ همین درخواست؛ اگر درخواست/پایه عوض شده باشد checkpoint بی‌اعتبار است."""
    if not (cb and getattr(cb, "jid", None)):
        return None
    try:
        j = db.jobs.find_one({"_id": cb.jid}, {"build_state": 1}) or {}
        st = j.get("build_state") or {}
        if (st.get("version") != 3 or not isinstance(st.get("spec"), dict)
                or st.get("request_hash") != _task_hash(prompt)):
            return None
        base = _task_hash(current) if isinstance(current, dict) else "new"
        if st.get("base_hash") != base:
            return None
        import spec as _spec
        try:
            return _spec.validate_spec(copy.deepcopy(st["spec"]),
                                       expected_intent="edit" if current is not None else "create",
                                       request_context=prompt)
        except Exception:
            return None
    except Exception:
        return None


def _accepted_unmet(cb, wants):
    """آیا کاربر همین محدودیت‌ها را در مرحلهٔ بررسی صریحاً پذیرفته است؟ (ادامهٔ همان درخواست پس از تأیید review)"""
    if not (cb and getattr(cb, "jid", None)) or not wants:
        return False
    try:
        j = db.jobs.find_one({"_id": cb.jid}, {"preflight_ok": 1, "accepted_gaps": 1}) or {}
        if not j.get("preflight_ok"):
            return False
        acc = {str(x or "") for x in (j.get("accepted_gaps") or [])}
        return all(w in acc for w in wants)
    except Exception:
        return False


def ask_llm(prompt, current=None, media_items=(), acc=None, nodes_cap=None):
    """خط ساخت ۳.۶ (Spec → Compiler → Acceptance):
    ۱) روتر قطعی رایگان یا یک فراخوانی مدل (۱+۱) → Spec اعتبارسنجی‌شده
    ۲) کامپایلر قطعی → کانفیگ موتور
    ۳) sanitize/lint (ترمیم قطعی داخلی)
    ۴) تست پذیرش روی موتور واقعی (بدون LLM)
    شکست هر مرحله = BUILD_DEFECT ثبت و عدم تحویل؛ محدودیت موتور = ENGINE_LIMIT؛ بدون ماژول = CATALOG_MISSING."""
    import planner as _planner
    import spec as _spec
    import defects as _defects
    import engine_accept
    acc = [] if acc is None else acc
    prompt = str(prompt or "")[:MAX_PROMPT]
    lang = detect_lang(prompt)
    guard = lang == "fa" and not has_foreign(prompt)
    cb = getattr(_prog, "cb", None)
    if cb:
        cb.fa = lang == "fa"
    _gap.items = []
    media_ids = {m["id"] for m in media_items if isinstance(m, dict) and m.get("id")}

    # ── ۱) ادامه از checkpoint: Spec معتبر همین درخواست ──
    sp = _load_spec_checkpoint(cb, prompt, current)
    if sp is not None:
        log.info("Resuming build from saved spec checkpoint: %s", [f.get("type") for f in sp["features"]])
        if cb:
            cb.stage("analyze", 24.0)
    else:
        # ── ۲) پیش‌بررسی قطعی محدودیت‌های موتور (قبل از صرف توکن)؛ برای ساخت و ارتقا هر دو ──
        _early = _static_limits(prompt)
        if _early and cb and getattr(cb, "jid", None):
            _job0 = db.jobs.find_one({"_id": cb.jid}, {"preflight_ok": 1}) or {}
            if not _job0.get("preflight_ok"):
                raise PreflightReview(_early)
        if cb:
            cb.stage("analyze", 12.0)
        # ── ۳) Spec: روتر قطعی (رایگان) وگرنه مدل (۱ فراخوانی + ۱ جایگزین با بازخورد) ──
        pr = _planner.plan_request(prompt)
        # دروازهٔ فهم: اگر درخواست، کلیدواژه‌هایی دارد که امتیازشان زیر آستانهٔ انتخاب است
        # (خواستهٔ نیمه‌منطبق)، روتر نباید شورت‌سیکت کند؛ درک کامل با مدل انجام می‌شود تا
        # هیچ خواسته‌ای بی‌صدا گم نشود (ریشهٔ ربات‌های ناقص).
        _partial = [i for i, s in (pr.scores or {}).items() if 0 < s < 1.0 and i not in pr.ids]
        # A keyword router may short-circuit only when it explains most of the request.
        # Mixed requests must go through requirement extraction instead of silently losing clauses.
        # Regex routing is only safe for nearly fully explained requests. A lower threshold
        # lets one recognized keyword hide secondary requirements and causes generic builds.
        router_ok = bool(pr.items) and pr.confidence >= 0.50 and not _partial \
            and getattr(pr, "rest_ratio", 1.0) >= 0.95
        if current is not None and not _planner.is_additive(prompt):
            router_ok = False
        if router_ok:
            sp = _spec.spec_from_plan(pr)
            if cb:
                cb.stage("analyze", 24.0)
            log.info("router spec: %s (confidence %.2f — بدون فراخوانی مدل)", pr.ids, pr.confidence)
        else:
            sp = ask_spec(prompt, lang, acc, current)      # در شکست کامل، خطای صریح با علت واقعی
        # The operation type is decided by the selected persistence target, not by
        # the model's interpretation of natural-language verbs.
        sp["intent"] = "edit" if current is not None else "create"
        _spec_checkpoint(cb, prompt, current, sp, "spec_ready")

    # Reconcile checkpoints as well as fresh Specs; this is generic catalog matching,
    # not a feature-specific hardcode or a new capability.
    import coverage as _cov
    recovered = _cov.reconcile_spec(sp, prompt)
    if recovered:
        log.warning("Recovered catalog modules before coverage gate: %s", recovered)
        _spec_checkpoint(cb, prompt, current, sp, "spec_reconciled")

    # ── کنترل پوشش نیازمندی‌ها: هیچ خواستهٔ اصلی با بخش عمومی جایگزین نمی‌شود ──
    _unmet = _cov.unmet_items(sp, prompt)
    if _unmet and not _accepted_unmet(cb, [u.get("want") or "" for u in _unmet]):
        log.info("coverage gate: %d unmet requirement(s): %s", len(_unmet), [u.get("kind") for u in _unmet])
        raise PreflightReview(_unmet)
    if _unmet:
        log.info("coverage gate: user previously accepted these limitations; continuing")

    # Never deliver an empty/general shell when none of the user's actual requirements
    # maps to a meaningful registered capability. A technical start node is not coverage.
    covered_requirements = _cov.covered_requirements(sp, prompt)
    if sp.get("requirements") and not covered_requirements:
        # Even if the user accepts a limitation, never produce an unrelated shell.
        # Partial builds are allowed only when at least one real requirement is covered.
        raise PreflightReview(_unmet or [{"kind": "CATALOG_MISSING", "want": prompt,
            "why": "هیچ‌یک از نیازمندی‌های اصلی با قابلیت واقعی و مرتبط پوشش داده نشده است؛ ساخت خروجی عمومی یا نامرتبط ممنوع است."}])

    # ── ۴) کامپایلر قطعی ──
    if cb:
        cb.stage("generate", 40.0)
    feature_ids = [f["type"] for f in sp["features"]]
    texts = sp.get("texts") or {}
    try:
        if current is None:
            thinking, cfg, ideas = _spec.compile_spec(sp)
        else:
            thinking, cfg, ideas = _merge_spec_current(current, sp)
    except Exception as exc:
        raise RuntimeError("کامپایلر قطعی خروجی معتبر نساخت (%s: %s)؛ نقص داخلی ثبت شد و خروجی تحویل نمی‌شود."
                           % (type(exc).__name__, str(exc)[:200]))

    # متن‌های سفارشی کاربر (welcome/success/fail) روی کانفیگ قطعی اعمال می‌شود
    cfg, thinking = _apply_spec_texts(cfg, texts, thinking)

    # ── ۵) sanitize + lint با ترمیم قطعی ──
    if cb:
        cb.stage("validate", 58.0)
    warns = []
    cfg, renamed_vars = _repair_reserved_write_vars(copy.deepcopy(cfg))
    cfg = sanitize(cfg, strict=False, media=media_ids, warns=warns, nodes_cap=nodes_cap)
    _repair_orphan_confirmation_nodes(cfg)
    issues = _fix_structure_deterministically(cfg)
    issues = [x for x in issues if not x.startswith("variables that are read but never set")]
    if current is not None:
        base = set(lint(current))
        issues = [x for x in issues if x not in base]
        warns = [w for w in warns if w not in _baseline_warns(current, nodes_cap)]
    if issues:
        # کامپایلر قطعی خروجی نامعتبر ساخته: BUILD_DEFECT — هرگز تحویل نمی‌شود
        log.error("compiler produced invalid config: %s", issues[:4])
        _report_build_defects(cb, prompt, feature_ids, "lint", issues)
        raise RuntimeError("خطای داخلی خط ساخت (کامپایلر): %s — خروجی تحویل نشد و هزینه‌ای کسر نشد." % issues[0][:200])
    if cb:
        cb.stage("validate", 70.0)

    # ── ۶) تست پذیرش روی موتور واقعی (بدون LLM) ──
    if cb:
        cb.stage("audit", 78.0)
    acc_defects = engine_accept.run_acceptance(cfg, feature_ids)
    if acc_defects:
        log.error("acceptance test failed: %s", [d.get("evidence") for d in acc_defects][:4])
        _report_build_defects(cb, prompt, feature_ids, "acceptance_test",
                              [d.get("want", "") + " — " + d.get("evidence", "") for d in acc_defects], acc_defects)
        raise RuntimeError("تست پذیرش خطا داد: %s — خروجی تحویل نشد و هزینه‌ای کسر نشد."
                           % acc_defects[0].get("evidence", "")[:200])

    # ── ۷) پاکسازی زبان، گزارش پوشش و خروجی نهایی ──
    if guard:
        thinking = scrub_foreign(thinking) if thinking else ""
        ideas = [x for x in (scrub_foreign(x) for x in ideas) if x]
    if not thinking:
        thinking = FALLBACK_THINKING
    # گزارش پوشش نیازمندی‌ها: هر خواستهٔ کاربر با شواهد قطعی (کامپایل + تست پذیرش موتور) تا خروجی ردیابی می‌شود
    import coverage as _cov
    cov = _cov.coverage_report(sp, prompt)
    if cov:
        thinking = _cov.coverage_thinking(thinking, cov)
    tail = " برای افزودن یا ویرایش، از دستیار استودیو استفاده کن."
    thinking = (thinking[:900 - len(tail)].rstrip() + tail)
    _spec_checkpoint(cb, prompt, current, sp, "compiled", coverage=cov)
    log.info("spec build ok: features=%s nodes=%d acceptance=PASS coverage=%s/%s",
             feature_ids, len(cfg["nodes"]), (cov or {}).get("covered"), (cov or {}).get("total"))
    return thinking, cfg, ideas


def _baseline_warns(current, nodes_cap):
    try:
        w = []
        sanitize(current, strict=False, warns=w, nodes_cap=nodes_cap)
        return w
    except Exception:
        return []


def _merge_spec_current(current, sp):
    """اعمال Spec روی پروژهٔ موجود (intent=edit): افزودن قابلیت‌های جدید با merge_plan قطعی.
    حذف/تخریب قابلیت‌های سالم قبلی ممنوع است؛ متن‌ها جداگانه اعمال می‌شوند."""
    import planner as _planner
    from modules import MODULES, clean_params
    pr = _planner.PlanResult()
    pr.items = [(f["type"], clean_params(MODULES[f["type"]], f.get("params") or {})) for f in sp["features"]
                if f["type"] in MODULES]
    if not pr.items:
        raise ValueError("در Spec هیچ قابلیت قابل‌اعمالی نبود")
    pr.name = sp.get("name") or "ربات من"
    pr.emoji = bool(sp.get("emoji"))
    pr.payments = bool(sp.get("payments"))
    return _planner.merge_plan(current, pr)


def _apply_spec_texts(cfg, texts, thinking):
    """متن‌های سفارشی Spec (welcome/success/fail) روی کانفیگ قطعی اعمال می‌شود."""
    if not texts:
        return cfg, thinking
    nodes = cfg.get("nodes") or {}
    start = nodes.get(cfg.get("start") or "start")
    if texts.get("welcome") and start is not None:
        start["text"] = str(texts["welcome"])[:350]
    extra = []
    if texts.get("success"):
        extra.append("متن موفقیت: " + str(texts["success"])[:80])
    if texts.get("fail"):
        extra.append("متن شکست: " + str(texts["fail"])[:80])
    if extra:
        thinking = (thinking + "\n" + "\n".join("• " + x for x in extra))[:900]
    return cfg, thinking


def _report_build_defects(cb, prompt, feature_ids, stage, messages, rich=None):
    """ثبت BUILD_DEFECT برای گزارش ادمین (بدون تحویل خروجی)."""
    import defects as _defects
    items = []
    for i, msg in enumerate(messages[:6]):
        r = (rich or [])[i] if rich and i < len(rich) else {}
        items.append(_defects.build_defect(
            feature=r.get("feature") or (feature_ids[i % len(feature_ids)] if feature_ids else ""),
            want=r.get("want") or "ساخت کانفیگ معتبر",
            evidence=str(msg)[:400], stage=stage,
            acceptance_criteria=r.get("acceptance_criteria") or []))
    if rich:
        _gap.items = [{k: r[k] for k in ("want", "why", "upgrade") if r.get(k)}
                      for r in (rich or [])][:3]
    if items:
        log.error("BUILD_DEFECT %s: %s", stage, [i.get("evidence") for i in items][:3])


def enhance_prompt(prompt):
    guard = detect_lang(prompt) == "fa" and not has_foreign(prompt)
    txt, _ = llm_post([{"role": "system", "content": ENHANCE_PROMPT + (LANG_GUARD if guard else "")}, {"role": "user", "content": prompt[:MAX_PROMPT]}],
                      700, temperature=0.6, timeout=60, model=AI_CHAT_MODEL)
    txt = (scrub_foreign(txt) if guard else txt).strip().strip('"').strip()
    if len(txt) < 10:
        raise ValueError("empty enhance")
    return txt[:min(MAX_PROMPT, 12000)]


# ───────────────────────── برآورد هزینه‌ی ساخت ─────────────────────────
def reserve_cost(prompt, current, uid=None):
    """مبلغی که قبل از شروع کار رزرو می‌شه؛ هزینه‌ی نهایی از این بیشتر نمی‌شه"""
    if BILLING == "fixed":
        return cut(uid, EDIT_COST if current else GEN_COST)
    p = est_tokens(SYSTEM_PROMPT) + est_tokens(prompt) + (est_tokens(json.dumps(current, ensure_ascii=False)) if current else 0) + 600
    return calc_cost(p * 2, min(AI_MAX_TOKENS, 5000), uid=uid)      # ×۲ چون ممکنه یک بار دوباره‌کاری بشه


def typical_cost():
    return GEN_COST if BILLING == "fixed" else calc_cost(est_tokens(SYSTEM_PROMPT) + 400, 2400)


# ───────────────────────── قالب‌های آماده (۳ قالب جامع، Spec-محور و قطعی) ─────────────────────────
# هر قالب یک Spec از پیش تعیین‌شده است که با همان کامپایلر قطعی ساخته می‌شود؛
# پس ساخت قالب همیشه معتبر است و بلافاصله در استودیو قابل ویرایش می‌شود.
# قالب‌های اختصاصی Mini App (builder*.js) دست‌نخورده باقی می‌مانند.

def _tpl_spec(name, feats, texts=None, payments=False):
    sp = {"version": 1, "intent": "create", "name": name, "emoji": True, "payments": payments,
          "features": feats, "texts": texts or {}}
    import spec as _spec
    return _spec.validate_spec(sp)


def _tpl_build(sp, note):
    """قالب → (config, note). با کامپایلر قطعی + sanitize + تست پذیرش؛ خروجی هرگز ناقص نیست."""
    import spec as _spec
    import engine_accept
    thinking, cfg, ideas = _spec.compile_spec(sp)
    warns = []
    cfg = sanitize(cfg, strict=False, warns=warns)
    issues = _fix_structure_deterministically(cfg)
    issues = [x for x in issues if not x.startswith("variables that are read but never set")]
    if warns or issues:
        raise RuntimeError("قالب از کامپایلر قطعی خروجی نامعتبر گرفت: %s %s" % (warns[:2], issues[:2]))
    acc = engine_accept.run_acceptance(cfg, [f["type"] for f in sp["features"]])
    if acc:
        raise RuntimeError("تست پذیرش قالب شکست خورد: %s" % acc[0].get("evidence", "")[:200])
    return cfg, note


def _tpl_cached(tid, sp, icon, title, desc, feats, note):
    """قالب‌ها یک بار در هر پروسه ساخته و کش می‌شوند (ساخت قطعی و بدون توکن)."""
    key = "_tpl_cache_" + tid
    if not hasattr(_tpl_cached, key) or getattr(_tpl_cached, key) is None:
        cfg, _ = _tpl_build(_tpl_spec(sp["name"], sp["features"], sp.get("texts"), sp.get("payments", False)), sp["note"])
        setattr(_tpl_cached, key, {"icon": icon, "title": title, "desc": desc, "feats": feats,
                                   "note": sp["note"], "config": cfg})
    return getattr(_tpl_cached, key)


# ۱) فروشگاه و کسب‌وکار: معرفی، محصولات، سفارش، پیگیری، تیکت، سؤالات متداول، پنل مالک
_SHOP_TPL = {
    "name": "فروشگاه من",
    "features": [
        {"type": "start_menu", "params": {"name": "فروشگاه من", "welcome": "به فروشگاه ما خوش آمدی {name}! از منوی زیر شروع کن."}},
        {"type": "shop", "params": {}},
        {"type": "support", "params": {"text": "برای پیگیری سفارش یا سؤال، پیامت را بنویس تا سریع پاسخ بدهیم."}},
        {"type": "faq", "params": {}},
        {"type": "about", "params": {"text": "این فروشگاه با ارسال سریع و ضمانت اصالت کالا خدمت می‌کند. ساعت کاری: هر روز ۹ تا ۲۱."}},
        {"type": "links", "params": {}},
        {"type": "owner_panel", "params": {}},
    ],
    "texts": {"welcome": "<b>فروشگاه من</b>\n\nسلام {name} عزیز، خوش آمدی!\nاز منوی زیر شروع کن:"},
    "note": "قالب فروشگاه با کامپایلر قطعی ساخته شد: فهرست محصولات، فرم سفارش (تیکت)، سفارش‌های من، پشتیبانی، سؤالات متداول و پنل مالک. نام محصولات و متن‌ها را از استودیو ویرایش کن.",
}

# ۲) بازی و اقتصاد سکه: کیف، هدیه ورود، روزانه، تاس، حدس، شرط‌بندی، کوییز، گردونه، رتبه‌بندی، دعوت، پنل مالک
_GAME_TPL = {
    "name": "بازی و سکه",
    "features": [
        {"type": "start_menu", "params": {"name": "بازی و سکه", "welcome": "سلام {name}! بازی کن، سکه جمع کن و در جدول برترین‌ها بالا بیا."}},
        {"type": "wallet", "params": {"coin": "سکه", "start_bonus": 10}},
        {"type": "daily", "params": {"amount": 2}},
        {"type": "dice", "params": {}},
        {"type": "guess", "params": {"max_num": 10, "reward": 5}},
        {"type": "coinbet", "params": {"amounts": [5, 10, 20]}},
        {"type": "quiz", "params": {}},
        {"type": "wheel", "params": {"daily_ticket": True}},
        {"type": "leaderboard", "params": {}},
        {"type": "referral", "params": {"reward": 5}},
        {"type": "owner_panel", "params": {}},
    ],
    "texts": {"welcome": "<b>بازی و سکه</b>\n\nسلام {name}! بازی کن، سکه جمع کن و در جدول برترین‌ها بالا بیا.\nموجودی تو: {coins} سکه"},
    "note": "قالب بازی با کامپایلر قطعی ساخته شد: کیف سکه با هدیهٔ ورود، پاداش روزانه، تاس، حدس عدد، شرط‌بندی، کوییز، گردونه با بلیت روزانه، رتبه‌بندی، دعوت دوستان و پنل مالک.",
}

# ۳) مدیریت گروه و کانال + پشتیبانی: مدیریت کاربران، قوانین، جوین اجباری، تیکت و سؤالات متداول
_GROUP_TPL = {
    "name": "مدیریت گروه",
    "features": [
        {"type": "start_menu", "params": {"name": "مدیریت گروه", "welcome": "ربات مدیریت گروه و پشتیبانی. راهنما را بخوان و ربات را به گروه اضافه کن."}},
        {"type": "group_manager", "params": {}},
        {"type": "forced_join", "params": {}},
        {"type": "support", "params": {}},
        {"type": "faq", "params": {}},
        {"type": "links", "params": {}},
        {"type": "owner_panel", "params": {}},
    ],
    "texts": {"welcome": "<b>مدیریت گروه</b>\n\nربات را ادمین گروه کن تا کپچا، قفل لینک و ضد اسپم فعال شود."},
    "note": "قالب مدیریت گروه با کامپایلر قطعی ساخته شد: کپچا و خوش‌آمد، قفل لینک/فوروارد، ضد اسپم و اخطار، دستورهای مدیریتی، پشتیبانی تیکت و سؤالات متداول. ربات باید در گروه ادمین شود.",
}


def _templates():
    return {
        "shop": _tpl_cached("shop", _SHOP_TPL, "bag", "فروشگاه و کسب‌وکار", "محصولات، سفارش، پیگیری، پشتیبانی و پنل مالک",
                            ["فرم سفارش + تیکت", "سؤالات متداول", "پنل مالک"], _SHOP_TPL["note"]),
        "game": _tpl_cached("game", _GAME_TPL, "medal", "بازی و اقتصاد سکه", "کیف سکه، ۶ بازی، رتبه‌بندی، دعوت و پنل مالک",
                            ["کیف سکه و هدیه ورود", "تاس، حدس، شرط‌بندی، کوییز، گردونه", "رتبه‌بندی و دعوت"], _GAME_TPL["note"]),
        "group": _tpl_cached("group", _GROUP_TPL, "shield", "مدیریت گروه و پشتیبانی", "کپچا، قفل‌ها، ضد اسپم، تیکت و سؤالات متداول",
                             ["مدیریت گروه", "پشتیبانی تیکت", "سؤالات متداول"], _GROUP_TPL["note"]),
    }


TEMPLATES = {}


def get_templates():
    """قالب‌ها در نخستین دسترسی ساخته می‌شوند (lazy)؛ نه در زمان import.
    دلیل: ساخت قالب برای تست پذیرش به engine کامل نیاز دارد؛ اگر این کار در import-time انجام شود،
    هر فرایندی که engine را قبل از ai وارد کند (مثل تست‌ها) با import حلقوی به TEMPLATES خالی می‌رسد
    و binding کهنهٔ «from ai import TEMPLATES» در مصرف‌کننده‌ها برای همیشه خالی می‌ماند.
    خطای ساخت قالب = BUILD_DEFECT و ثبت می‌شود."""
    global TEMPLATES
    if not TEMPLATES:
        try:
            TEMPLATES = _templates()
        except Exception as e:
            import logging as _lg
            _lg.getLogger("aibot").error("BUILD_DEFECT template: %s", str(e)[:300])
            TEMPLATES = {}
    return TEMPLATES



