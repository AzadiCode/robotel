/* ═══════════════════════════════════════════════════════════════════
   engine.js — موتور اجرای آزمایشی (محیط Prototype؛ بدون سرور)
   جانشین سمت کلاینتِ مسیر «/api/v2/project/<id>/test» سند فاز ۲ تا زمان
   پیاده‌سازی موتور v2: همان چرخهٔ گام WC-1 (on_entry → رفتار → پورت‌های
   خودکار → پورت‌های کاربری → انتظار)، همان بودجه‌ها (۲۰ پرش، ۶۰ عملیات،
   ۳۰ فراخوانی، ۱۰ ثانیه) و همان کدهای خطا (E_RUN_*، جدول ۱۲ فاز ۲).
   ⚠ این موتور فقط دادهٔ آزمایشی می‌بیند و هرگز به سرور وصل نمی‌شود.
═══════════════════════════════════════════════════════════════════ */
"use strict";

const STEngine = {
  BUDGET: {hops: 20, ops: 60, tg: 30, ms: 10000, loop: 50},

  /* ─────────── ساخت اجرای تازه از رویداد ─────────── */
  start(doc, ev){
    const run = {
      doc, status: "running", node: null, event: ev,
      hops: 0, ops: 0, tg: 0, t0: Date.now(),
      scopes: {
        user: {}, chat: {},
        global: Object.assign({}, doc.data.globals || {}),
        run: {}, args: {}, result: "",
      },
      waiting: null, stack: [], log: [], trace: [], sent: [],
      tables: {}, subs: {}, history: [],
    };
    this.log(run, "ev", "رویداد ورودی: " + ev.type + (ev.payload && ev.payload.text ? " «" + ev.payload.text + "»" : ""));
    const entry = this.pickEntry(run);
    if(!entry){
      run.status = "done";
      this.log(run, "info", "هیچ نقطهٔ ورودی با این رویداد مطابق نیست؛ رویداد در سکوت مصرف شد.");
      return run;
    }
    run.node = entry;
    return run;
  },

  /* انتخاب نقطهٔ ورود مطابق توزیع‌کنندهٔ فاز ۲ (بخش ۶.۴) */
  pickEntry(run){
    const doc = run.doc, ev = run.event, rt = doc.bot.runtime;
    const wf = doc.workflows.find(w => w.id === "wf_main") || doc.workflows[0];
    const nodes = wf.nodes;
    switch(ev.type){
      case "tg.start":
        return (rt.start && nodes[rt.start]) ? rt.start : (wf.entry && nodes[wf.entry] ? wf.entry : null);
      case "tg.command": {
        const cmd = (ev.payload.command || "").replace(/^\//, "").toLowerCase();
        return (rt.commands && nodes[rt.commands[cmd]]) ? rt.commands[cmd] : null;
      }
      case "tg.message.text":
        return (rt.fallback && nodes[rt.fallback]) ? rt.fallback : null;
      case "tg.member_join":
      case "tg.reaction":
      case "sys.webhook": {
        const b = (doc.events || []).find(x => x.enabled !== false && x.workflow === "wf_main" && this.matchBinding(x, ev));
        return b ? (wf.entry || null) : null;
      }
      default: return null;
    }
  },
  matchBinding(b, ev){
    if(b.kind !== "word") return false;
    const m = b.match || {}, text = String((ev.payload && ev.payload.text) || "");
    const words = m.words || [];
    if(!words.length) return false;
    return words.some(w => m.on === "exact" ? text.trim() === w : m.on === "starts" ? text.startsWith(w) : text.includes(w));
  },

  /* ─────────── یک گام: اجرای کامل یک نود ─────────── */
  step(run){
    if(run.status !== "running") return {done: true};
    const wf = this.curWf(run);
    const node = wf.nodes[run.node];
    if(!node){ this.fail(run, "E_NODE_EXEC", "نود «" + run.node + "» پیدا نشد"); return {done: true}; }
    /* بودجه پرش */
    if(++run.hops > this.BUDGET.hops) return this.fail(run, "E_RUN_BUDGET_HOPS", "بودجهٔ پرش تمام شد (۲۰ پرش)"), {done: true};
    if(Date.now() - run.t0 > this.BUDGET.ms) return this.fail(run, "E_RUN_TIMEOUT", "دیوار زمانی ۱۰ ثانیه"), {done: true};

    run.trace.push({node: node.id, ts: Date.now()});
    run.current = node.id;
    this.log(run, "op", "▶ نود «" + node.title + "» اجرا می‌شود (" + node.type + ")");

    /* ۱) عملیات ورودی */
    for(const o of (node.on_entry || [])){
      if(++run.ops > this.BUDGET.ops) return this.fail(run, "E_RUN_BUDGET_OPS", "بودجهٔ عملیات تمام شد (۶۰)"), {done: true};
      this.execOp(run, o, node);
    }

    /* ۲) رفتار اصلی بر اساس نوع */
    const behavior = this.behavior(run, node);
    if(run.status !== "running") return {done: run.status !== "waiting", wait: run.waiting};

    /* ۳) پورت‌های خودکار به‌ترتیب */
    const autos = (node.outputs || []).filter(p => p.mode === "auto" && p.kind !== "body" && p.when);
    for(const p of autos){
      if(this.evalCond(run, p.when)){
        this.log(run, "op", "شرط برقرار شد → " + (p.goto || "پایان"));
        return this.jump(run, p.goto);
      }
    }
    /* حلقه: پورت بدنه */
    const body = (node.outputs || []).find(p => p.kind === "body");
    if(node.type === "flow.loop" && body && body.goto){
      return this.loopIter(run, node, body);
    }
    /* ۴) پورت‌های کاربری → انتظار */
    const users = (node.outputs || []).filter(p => p.mode === "user");
    if(users.length){
      run.status = "waiting";
      run.waiting = {kind: "buttons", nodeId: node.id, ports: users.map(p => p.id)};
      this.log(run, "info", "منتظر کلیک کاربر…");
      return {done: false, wait: run.waiting};
    }
    /* ۵) next یا پایان */
    if(node.next && wf.nodes[node.next]) return this.jump(run, node.next);
    /* پایان زنجیره: اگر داخل حلقه‌ایم، دور بعدی */
    if(run.loopFrame){ return this.loopNext(run); }
    /* پایان زنجیره: اگر داخل زیرجریانیم، بازگشت */
    if(run.stack.length){ return this.doReturn(run, ""); }
    this.end(run, "جریان تمام شد");
    return {done: true};
  },

  curWf(run){
    const f = run.stack[run.stack.length - 1];
    const id = f ? f.workflow : "wf_main";
    return run.doc.workflows.find(w => w.id === id) || run.doc.workflows[0];
  },

  jump(run, target){
    const wf = this.curWf(run);
    if(!target || !wf.nodes[target]){
      if(run.loopFrame) return this.loopNext(run);
      if(run.stack.length) return this.doReturn(run, "");
      this.end(run, "پایان جریان");
      return {done: true};
    }
    run.node = target;
    return {done: false};
  },

  /* ─────────── رفتار نودها ─────────── */
  behavior(run, node){
    const s = node.settings || {};
    switch(node.type){
      case "ui.message": case "gate.join": {
        this.send(run, node);
        if(node.type === "gate.join"){
          const chs = (s.join_channels || []).filter(Boolean);
          this.log(run, "info", "بررسی عضویت در: " + (chs.join("، ") || "—") + " (شبیه‌سازی: عضو است)");
        }
        break;
      }
      case "flow.form": {
        this.send(run, node, {introOnly: true});
        run.status = "waiting";
        run.waiting = {kind: "form", nodeId: node.id, q: 0, answers: []};
        this.log(run, "info", "فرم شروع شد؛ سؤال ۱ از " + ((s.fields || []).length) + ": " + ((s.fields || [])[0] || {}).q);
        this.sendQ(run, ((s.fields || [])[0] || {}).q);
        break;
      }
      case "flow.ask": {
        this.send(run, node, {introOnly: true});
        run.status = "waiting";
        run.waiting = {kind: "ask", nodeId: node.id};
        if(s.ticket) this.log(run, "info", "تیکت ثبت شد و به کارکنان اطلاع داده شد (شبیه‌سازی)");
        break;
      }
      case "ai.chat": {
        this.send(run, node);
        this.sendText(run, "🤖 (پاسخ هوش مصنوعی — شبیه‌سازی): سلام " + this.getVar(run, "name", "کاربر") + "! من دستیار «" + (run.doc.meta.name || "") + "» هستم. چه کاری برایت انجام دهم؟");
        run.status = "waiting";
        run.waiting = {kind: "ai", nodeId: node.id, turns: 0, memory: []};
        break;
      }
      case "game.launch": {
        this.send(run, node);
        const g = STReg.game(s.game);
        this.sendText(run, "🎮 بازی «" + (g ? g.fa : s.game) + "» شروع شد (شبیه‌سازی).");
        break;
      }
      case "data.op": case "flow.router": break; /* فقط عملیات و پورت‌ها */
      case "integ.call": {
        if(!/^https:\/\//.test(String(s.url || ""))){
          const errPort = (node.outputs || []).find(p => p.id === "on_error");
          this.log(run, "error", "E_CONN_HOST: نشانی درخواست معتبر نیست");
          if(errPort && errPort.goto) return this.jump(run, errPort.goto);
          this.send(run, node);
          break;
        }
        this.log(run, "info", "درخواست وب: GET " + s.url + " (شبیه‌سازی — مقدار نمونه)");
        run.scopes.run["__fetch"] = "42";
        if(s.var) run.scopes.user[s.var] = "42";
        this.log(run, "op", "نتیجه در {" + (s.var || "?") + "} ذخیره شد: 42");
        break;
      }
      case "flow.wait": {
        run.status = "waiting";
        run.waiting = {kind: "wait", nodeId: node.id, pattern: s.pattern || "", left: s.timeout || 60};
        this.log(run, "info", "جریان متوقف شد؛ منتظر رویداد" + (s.pattern ? " منطبق با «" + s.pattern + "»" : "") + " یا انقضا (" + (s.timeout || 60) + " دقیقه)");
        break;
      }
      case "flow.call": {
        const target = run.doc.workflows.find(w => w.id === s.call);
        if(!target || !target.entry){ this.fail(run, "E_NODE_EXEC", "جریان مقصد پیدا نشد"); break; }
        if(run.stack.length >= STReg.limits.subflow_depth){ this.fail(run, "E_SUBFLOW_DEPTH", "عمق زیرجریان بیش از ۳"); break; }
        (s.args || "").split(",").map(x => x.trim()).filter(Boolean).forEach(pair => {
          const [k, v] = pair.split("=");
          if(k) run.scopes.args[k.trim()] = (v || "").trim();
        });
        run.stack.push({workflow: s.call, continueNode: node.next, caller: node.id});
        this.log(run, "op", "ورود به زیرجریان «" + target.title + "»");
        run.node = target.entry;
        break;
      }
      case "flow.return": {
        this.doReturn(run, s.value || "");
        break;
      }
      case "flow.loop": break; /* در step مدیریت می‌شود */
    }
    return true;
  },

  doReturn(run, value){
    const f = run.stack.pop();
    run.scopes.run.result = this.interp(run, value);
    this.log(run, "op", "بازگشت از زیرجریان؛ نتیجه: " + (run.scopes.run.result || "—"));
    if(!f){ this.end(run, "جریان تمام شد"); return {done: true}; }
    run.node = f.continueNode;
    const wf = this.curWf(run);
    if(!run.node || !wf.nodes[run.node]){ this.end(run, "پایان جریان (بدون ادامهٔ فراخوانی)"); return {done: true}; }
    return {done: false};
  },

  loopIter(run, node, body){
    const s = node.settings || {};
    const maxIter = Math.min(Number(s.max_iter) || 5, this.BUDGET.loop);
    if(!run.loopFrame) run.loopFrame = {node: node.id, i: 0};
    const f = run.loopFrame;
    if(f.i >= maxIter || (s.break_when && this.evalCond(run, s.break_when))){
      this.log(run, "op", "حلقه پس از " + f.i + " دور تمام شد");
      run.loopFrame = null;
      return this.jump(run, node.next);
    }
    run.scopes.run.i = f.i;
    this.log(run, "op", "دور " + (f.i + 1) + " حلقه");
    f.i++;
    return this.jump(run, body.goto);
  },
  loopNext(run){
    /* پایان زنجیرهٔ بدنه → دور بعدی */
    const f = run.loopFrame;
    const node = this.curWf(run).nodes[f.node];
    run.node = f.node;
    /* دوباره رفتار/پورت‌ها را دور می‌زنیم؛ مستقیم به loopIter */
    return this.step(run);
  },

  /* ─────────── ادامهٔ اجرای منتظر ─────────── */
  feed(run, ev){
    if(run.status !== "waiting"){ return {ignored: true}; }
    const w = run.waiting, wf = this.curWf(run);
    const node = wf.nodes[w.nodeId];
    if(!node){ run.status = "error"; return {done: true}; }
    run.event = ev;

    if(ev.type === "sys.timeout"){
      const to = (node.outputs || []).find(p => p.id === "on_timeout");
      this.log(run, "error", "E_WAIT_EXPIRED: انتظار منقضی شد");
      if(to && to.goto){ run.status = "running"; run.waiting = null; return this.jump(run, to.goto); }
      run.status = "error";
      this.log(run, "info", "سیاست خطای جریان: توقف");
      return {done: true};
    }
    if(ev.type === "tg.callback" && w.kind === "buttons"){
      const port = (node.outputs || []).find(p => p.id === ev.payload.data);
      if(!port){ this.log(run, "info", "callback ناشناخته نادیده گرفته شد"); return {ignored: true}; }
      this.log(run, "op", "کاربر روی «" + (port.label || "دکمه") + "» کلیک کرد");
      for(const o of (port.ops || [])) this.execOp(run, o, node);
      run.status = "running"; run.waiting = null;
      if(port.kind === "pay"){
        this.log(run, "info", "پرداخت " + ((port.pay || {}).stars || 0) + " ستاره‌ای موفق بود (شبیه‌سازی)");
        if((port.pay || {}).goto) return this.jump(run, port.pay.goto);
        return this.jump(run, port.target || null);
      }
      if(port.kind === "alert"){ this.sendText(run, "💬 پاپ‌آپ: " + (port.target || "")); return this.step(run); }
      if(port.kind === "goto") return this.jump(run, port.target);
      if(port.kind === "url"){ this.sendText(run, "🔗 باز شدن لینک: " + (port.target || "")); return this.step(run); }
      return this.step(run);
    }
    if(w.kind === "form" && (ev.type === "tg.message.text" || ev.type === "tg.message.media")){
      const s = node.settings || {};
      const fields = s.fields || [];
      const q = fields[w.q] || {};
      const text = String((ev.payload && ev.payload.text) || "عکس ارسال شد");
      const ok = this.checkAnswer(q, text, ev.type);
      if(!ok){
        this.sendText(run, "⛔ پاسخ نامعتبر است؛ دوباره تلاش کن: " + (q.q || ""));
        return {done: false};
      }
      if(q.save) run.scopes.user[q.save] = text;
      w.answers.push(text);
      this.log(run, "op", "پاسخ " + (w.q + 1) + " ذخیره شد" + (q.save ? " در {" + q.save + "}" : ""));
      w.q++;
      if(w.q < fields.length){
        this.sendQ(run, fields[w.q].q);
        return {done: false};
      }
      if(s.done) this.sendText(run, this.interp(run, s.done));
      run.status = "running"; run.waiting = null;
      return this.jump(run, node.next);
    }
    if(w.kind === "ask"){
      const s = node.settings || {};
      if(s.save) run.scopes.user[s.save] = String((ev.payload && ev.payload.text) || "");
      this.log(run, "op", "پاسخ آزاد ذخیره شد");
      if(s.ticket) this.sendText(run, "🎫 تیکت شما ثبت شد؛ کارکنان به‌زودی پاسخ می‌دهند.");
      if(s.done) this.sendText(run, this.interp(run, s.done));
      run.status = "running"; run.waiting = null;
      return this.jump(run, node.next);
    }
    if(w.kind === "ai"){
      const reply = "🤖 (شبیه‌سازی) دریافت شد: «" + ((ev.payload && ev.payload.text) || "").slice(0, 60) + "» — بر اساس دستورالعملِ «" + String(node.settings.ai_prompt || "").slice(0, 40) + "…» پاسخ می‌دهم.";
      this.sendText(run, reply);
      w.turns = (w.turns || 0) + 1;
      return {done: false};
    }
    if(w.kind === "wait"){
      const text = String((ev.payload && ev.payload.text) || "");
      if(!w.pattern || text.includes(w.pattern) || text === w.pattern){
        run.status = "running"; run.waiting = null;
        this.log(run, "op", "انتظار پایان یافت؛ ادامهٔ جریان");
        return this.jump(run, node.next);
      }
      this.log(run, "info", "پیام با الگوی انتظار منطبق نبود؛ نادیده گرفته شد");
      return {ignored: true};
    }
    return {ignored: true};
  },
  checkAnswer(q, text, evType){
    const t = q.type || "text";
    if(t === "photo" || t === "photo_optional"){
      if(q.skip && text === q.skip) return true;
      return evType === "tg.message.media" || t === "photo_optional";
    }
    if(q.skip && text === q.skip) return true;
    const digits = text.replace(/[۰-۹]/g, d => "۰۱۲۳۴۵۶۷۸۹".indexOf(d));
    if(t === "number") return /^-?\d+(\.\d+)?$/.test(digits.trim());
    if(t === "phone") return /^\+?\d[\d\s-]{7,14}$/.test(digits.trim());
    if(t === "email") return /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(text.trim());
    return text.trim().length > 0;
  },

  /* ─────────── عملیات ─────────── */
  execOp(run, o, node){
    const R = ST_OPS[o.op] || {};
    const num = v => { const n = Number(String(v === undefined ? "" : v).replace(/[۰-۹]/g, d => "۰۱۲۳۴۵۶۷۸۹".indexOf(d))); return isNaN(n) ? null : n; };
    const rng = v => {
      const m = /^(\d+)\s*-\s*(\d+)$/.exec(String(v || ""));
      if(m) return Math.floor(+m[1] + Math.random() * (+m[2] - +m[1] + 1));
      return num(v);
    };
    const S = run.scopes;
    const setU = (k, v) => { S.user[k] = String(v); };
    try{
      switch(o.op){
        case "set": setU(o.var, this.interp(run, o.value)); break;
        case "cset": S.chat[o.var] = this.interp(run, o.value); break;
        case "add": case "cadd": {
          const scope = o.op === "add" ? S.user : S.chat;
          const d = rng(o.value); if(d === null) break;
          scope[o.var] = String((num(scope[o.var]) || 0) + d);
          break;
        }
        case "clear": delete S.user[o.var]; break;
        case "cclear": delete S.chat[o.var]; break;
        case "random": { const v = rng(o.value); if(v !== null) setU(o.var, v); break; }
        case "pick": { const opts = String(o.value || "").split("|").filter(Boolean); if(opts.length) setU(o.var, opts[Math.floor(Math.random() * opts.length)]); break; }
        case "dice": { setU(o.var, 1 + Math.floor(Math.random() * 6)); this.sendText(run, (o.emoji || "🎲") + " تاس: " + S.user[o.var]); run.tg++; break; }
        case "calc": {
          const expr = String(o.value || "").replace(/\{([a-zA-Z_][a-zA-Z0-9_]*)\}/g, (_, k) => String(num(this.getVar(run, k, "0")) || 0));
          if(/^[0-9+\-*/().\s]+$/.test(expr)){
            const val = Function('"use strict";return (' + expr + ")")();
            if(typeof val === "number" && isFinite(val)) setU(o.var, val);
          } else this.log(run, "error", "عبارت محاسبه معتبر نیست: " + o.value);
          break;
        }
        case "notify": this.log(run, "info", "🔔 به مالک اطلاع داده شد: " + this.interp(run, o.value)); break;
        case "remind": this.log(run, "info", "⏰ یادآور " + o.minutes + " دقیقه‌ای ثبت شد (شبیه‌سازی)"); break;
        case "db_add": {
          const t = run.tables[o.table] = run.tables[o.table] || [];
          const row = {n: t.length + 1, u: run.event.user.id};
          if(typeof o.data === "object" && o.data) Object.entries(o.data).forEach(([k, v]) => row[k] = this.interp(run, String(v)));
          else if(o.data) String(o.data).split("|").forEach((v, i) => row["f" + (i + 1)] = this.interp(run, v));
          t.push(row);
          this.log(run, "op", "ردیف " + row.n + " به «" + o.table + "» اضافه شد");
          break;
        }
        case "db_get": {
          const t = run.tables[o.table] || [];
          const row = t[t.length - 1];
          if(row) Object.entries(row).forEach(([k, v]) => { if(k !== "n" && k !== "u") setU(o.var + "_" + k, v); });
          else this.log(run, "info", "جدول «" + o.table + "» خالی است");
          break;
        }
        case "db_set": {
          const t = run.tables[o.table] || [];
          const row = t[t.length - 1];
          if(row && typeof o.data === "object") Object.entries(o.data).forEach(([k, v]) => row[k] = this.interp(run, String(v)));
          break;
        }
        case "db_inc": {
          const t = run.tables[o.table] = run.tables[o.table] || [];
          let row = t[t.length - 1];
          if(!row && o.upsert){ row = {n: t.length + 1, u: run.event.user.id}; t.push(row); }
          if(row){ const d = rng(o.value); row[o.var] = String((num(row[o.var]) || 0) + (d || 0)); }
          break;
        }
        case "db_del": { const t = run.tables[o.table]; if(t) t.pop(); break; }
        case "fetch": {
          if(!/^https:\/\//.test(String(o.url || ""))) this.log(run, "error", "E_CONN_HOST: نشانی معتبر نیست");
          else { setU(o.var, "42"); this.log(run, "info", "درخواست وب شبیه‌سازی شد؛ {" + o.var + "} = 42"); }
          break;
        }
        case "game_play": { const g = STReg.game(o.game); this.sendText(run, "🎮 بازی «" + (g ? g.fa : o.game) + "» شروع شد (شبیه‌سازی)"); run.tg++; break; }
        case "disc": {
          const ok = Math.random() < 0.5;
          const price = num(this.interp(run, o.price)) || 0;
          if(ok){ setU(o.var + "_off", Math.round(price * 0.9)); setU(o.var + "_save", Math.round(price * 0.1)); setU(o.var + "_err", ""); }
          else { setU(o.var + "_off", price); setU(o.var + "_save", 0); setU(o.var + "_err", "کد نامعتبر"); }
          this.log(run, "op", "کد تخفیف بررسی شد: " + (ok ? "معتبر" : "نامعتبر") + " (شبیه‌سازی)");
          break;
        }
        case "sub_add": { run.subs[o.plan] = "active:" + (o.days || 30) + "d"; if(o.var) setU(o.var, "1"); this.log(run, "op", "اشتراک «" + o.plan + "» فعال شد"); break; }
        case "sub_del": { delete run.subs[o.plan]; this.log(run, "op", "اشتراک «" + o.plan + "» لغو شد"); break; }
        default: this.log(run, "error", "عملیات ناشناخته: " + o.op);
      }
      this.log(run, "op", "· " + (R.fa || o.op));
    }catch(err){
      this.log(run, "error", "E_NODE_EXEC: خطا در عملیات " + o.op + " — " + err.message);
    }
  },

  /* ─────────── شرط‌ها و متغیرها ─────────── */
  evalCond(run, c){
    if(!c) return false;
    if(c.all) return c.all.slice(0, STReg.limits.cond_list).every(x => this.evalCond(run, x));
    if(c.any) return c.any.slice(0, STReg.limits.cond_list).some(x => this.evalCond(run, x));
    if(c.not) return !this.evalCond(run, c.not);
    const val = String(this.getVar(run, c.var, ""));
    const cv = String(c.value === undefined ? "" : this.interp(run, String(c.value)));
    const nv = Number(String(val).replace(/[۰-۹]/g, d => "۰۱۲۳۴۵۶۷۸۹".indexOf(d)));
    const cn = Number(cv.replace(/[۰-۹]/g, d => "۰۱۲۳۴۵۶۷۸۹".indexOf(d)));
    switch(c.op){
      case "==": return val === cv;
      case "!=": return val !== cv;
      case ">": return nv > cn;
      case ">=": return nv >= cn;
      case "<": return nv < cn;
      case "<=": return nv <= cn;
      case "contains": return val.includes(cv);
      case "empty": return val.trim() === "";
      case "filled": return val.trim() !== "";
      case "sub": return !!(run.subs[cv || c.value] || run.subs[cv]);
      default: return false;
    }
  },
  getVar(run, name, def){
    if(!name) return def;
    if(name.startsWith("run.")) return run.scopes.run[name.slice(4)] ?? def;
    if(name.startsWith("args.")) return run.scopes.args[name.slice(5)] ?? def;
    if(name.startsWith("event.text")) return (run.event.payload && run.event.payload.text) ?? def;
    const S = run.scopes;
    if(name in S.user) return S.user[name];
    if(name in S.chat) return S.chat[name];
    if(name in S.global) return S.global[name];
    const b = this.builtin(run, name);
    if(b !== undefined) return b;
    const declared = (run.doc.data.vars || {})[name];
    return declared !== undefined ? declared : def;
  },
  builtin(run, k){
    const ev = run.event, u = ev.user || {};
    const d = new Date();
    const map = {
      name: u.first_name || "کاربر", first_name: u.first_name || "", last_name: "", full_name: u.first_name || "کاربر",
      username: u.username || "", id: String(u.id || 1), lang: "fa", premium: u.premium ? "1" : "",
      is_owner: u.sim_owner ? "1" : "", is_admin: "",
      bot_name: run.doc.meta.name || "ربات", bot_username: "azadi_bot",
      text: (ev.payload && ev.payload.text) || "", param: (ev.payload && ev.payload.param) || "",
      ticket_no: "1024", visits: "1", refs: "0", ref_link: "https://t.me/azadi_bot?start=ref1",
      invite_link: "https://t.me/azadi_bot?start=inv1", invites: "0",
      date: d.toLocaleDateString("fa-IR"), time: d.toLocaleTimeString("fa-IR", {hour: "2-digit", minute: "2-digit"}),
      hour: String(d.getHours()), weekday: d.toLocaleDateString("fa-IR", {weekday: "long"}),
    };
    return map[k];
  },
  interp(run, text){
    return String(text === undefined || text === null ? "" : text)
      .replace(/\{([a-zA-Z_][a-zA-Z0-9_]*)(\|[^}]*)?\}/g, (m, k, dflt) => {
        const v = this.getVar(run, k, undefined);
        if(v === undefined) return dflt !== undefined ? dflt.slice(1) : m;   /* ناشناخته دست‌نخورده می‌ماند (رفتار v1) */
        return String(v);
      });
  },

  /* ─────────── خروجی تلگرام (شبیه‌سازی) ─────────── */
  send(run, node, opts){
    const s = node.settings || {};
    let text = this.interp(run, s.text || "");
    if(opts && opts.introOnly) text = this.interp(run, s.text || "");
    const btns = (node.outputs || []).filter(p => p.mode === "user");
    if(++run.tg > this.BUDGET.tg){ this.fail(run, "E_RUN_TG_QUOTA", "سقف فراخوانی تلگرام (۳۰)"); return; }
    run.sent.push({
      node: node.id, text,
      photo: s.photo || null,
      board: s.board && s.board.var ? {label: s.board.label || "برترین‌ها", rows: [["۱", "کاربر نمونه", "120"]]} : null,
      list: s.list && s.list.table ? {line: s.list.line || "#{n}", rows: (run.tables[s.list.table] || []).slice(0, 5)} : null,
      buttons: btns.map(p => ({id: p.id, label: this.interp(run, p.label || ""), kind: p.kind, when: p.when ? this.evalCond(run, p.when) : true})),
    });
    this.log(run, "msg", "📤 پیام ارسال شد" + (text ? ": «" + text.slice(0, 60) + (text.length > 60 ? "…" : "") + "»" : ""));
  },
  sendText(run, text){ run.sent.push({node: run.node, text, buttons: []}); run.tg++; },
  sendQ(run, q){ if(q) this.sendText(run, "❓ " + this.interp(run, q)); },
  log(run, kind, msg){ run.log.push({t: Date.now() - run.t0, kind, msg}); if(run.log.length > 300) run.log.shift(); },
  fail(run, code, msg){
    run.status = "error";
    this.log(run, "error", code + ": " + msg);
    return {done: true, error: code};
  },
  end(run, msg){
    run.status = "done";
    this.log(run, "info", "✓ " + msg);
  },
  cancel(run){
    run.status = "cancelled";
    this.log(run, "info", "اجرا لغو شد");
  },

  /* متغیرها برای نمایش */
  varsView(run){
    const S = run.scopes;
    const rows = [];
    Object.entries(S.user).forEach(([k, v]) => rows.push({scope: "user", k, v}));
    Object.entries(S.chat).forEach(([k, v]) => rows.push({scope: "chat", k, v}));
    Object.entries(S.global).forEach(([k, v]) => rows.push({scope: "global", k, v}));
    Object.entries(S.run).forEach(([k, v]) => rows.push({scope: "run", k, v}));
    Object.entries(run.subs || {}).forEach(([k, v]) => rows.push({scope: "sub", k, v}));
    return rows;
  },
};
