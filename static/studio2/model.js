/* ═══════════════════════════════════════════════════════════════════
   model.js — مدل پروژه استاندارد (PDM 2) + اعتبارسنجی + مبدل v1
   طبق سند فاز ۲: هر تغییر UI به همین مدل تبدیل می‌شود (هیچ منطق موازی).
   • سند: {pdm, meta, bot.runtime, events[], workflows[], data, view}
   • نود (NC-1): {id, type, title, note, frame, on_entry[], settings{}, outputs[], next?, valid}
   • اعتبارسنجی: کدهای NODE.* (جدول ۹ فاز ۲) با سه وضعیت ok / warn / error
   • مبدل: toV1 برای ذخیره در موتور فعلی (sanitize strict سازگار)؛ fromV1 برای پروژه‌های قدیمی
═══════════════════════════════════════════════════════════════════ */
"use strict";

const STClone = o => (typeof structuredClone === "function" ? structuredClone(o) : JSON.parse(JSON.stringify(o)));
const ST_ID_RE = /^[a-z0-9_]{1,30}$/;
const ST_VAR_RE = /^[a-z][a-z0-9_]{0,29}$/;
const ST_PH_RE = /\{([a-zA-Z_][a-zA-Z0-9_]*)\}/g;

/* ═══════════════ مدل ═══════════════ */
const STModel = {
  doc: null,
  wfId: "wf_main",
  undoStack: [], redoStack: [],
  _listeners: {change:[], mode:[]},

  on(ev, cb){ (this._listeners[ev] || []).push(cb); },
  emit(ev, data){ (this._listeners[ev] || []).forEach(cb => { try{ cb(data); }catch(e){ console.error(e); } }); },

  /* ── ساخت سند خالی ── */
  blank(name){
    return {
      pdm: 2, id: "local_" + Date.now().toString(36),
      meta: {name: name || "ربات تازه", emoji: false, payments: true, source: "manual", created: Date.now(), updated: Date.now()},
      bot: {runtime: {start: null, fallback: null, commands: {}}, publish: {active: false, username: ""}},
      settings: {join: null, desk: null},
      events: [],
      workflows: [{id: "wf_main", title: "جریان اصلی", entry: null, nodes: {}}],
      data: {vars: {}, globals: {}, tables: []},
      view: {nodes: {}, cam: null, groups: []},
      version: {n: 1},
    };
  },
  load(doc){ this.doc = doc; this.undoStack = []; this.redoStack = []; this.wfId = (doc.workflows[0] || {}).id || "wf_main"; this.emit("change", {full:true}); },
  get wf(){ return this.doc.workflows.find(w => w.id === this.wfId) || this.doc.workflows[0]; },
  get nodes(){ return this.wf ? this.wf.nodes : {}; },
  node(id){ return this.nodes[id] || null; },

  nextNodeId(){
    let i = Object.keys(this.nodes).length + 1;
    while(this.nodes["node_" + i]) i++;
    return "node_" + i;
  },

  /* ── فرمان‌ها (Undo/Redo) ── */
  push(cmd){
    cmd.redo();
    this.undoStack.push(cmd);
    if(this.undoStack.length > 120) this.undoStack.shift();
    this.redoStack = [];
    this.touch();
  },
  undo(){
    const c = this.undoStack.pop();
    if(!c) return false;
    c.undo(); this.redoStack.push(c); this.touch(); return true;
  },
  redo(){
    const c = this.redoStack.pop();
    if(!c) return false;
    c.redo(); this.undoStack.push(c); this.touch(); return true;
  },
  touch(){
    this.doc.meta.updated = Date.now();
    this.validate();
    this.emit("change", {});
  },

  /* ── عملیات نود ── */
  addNode(typeId, opts){
    opts = opts || {};
    const T = STReg.type(typeId);
    if(!T) throw new Error("نوع نود ناشناخته: " + typeId);
    const id = opts.id && ST_ID_RE.test(opts.id) && !this.nodes[opts.id] ? opts.id : this.nextNodeId();
    const node = {
      id, type: typeId,
      title: opts.title || T.title,
      note: "", frame: "",
      on_entry: opts.on_entry ? STClone(opts.on_entry) : [],
      settings: Object.assign({}, this.defaultsFor(T, opts.preset)),
      outputs: opts.outputs ? STClone(opts.outputs) : this.defaultPorts(T, opts.preset),
      next: null, valid: {status: "ok", issues: []},
    };
    if(opts.settings) Object.assign(node.settings, STClone(opts.settings));
    const wf = this.wf, doc = this.doc;
    this.push({
      label: "افزودن " + T.title,
      redo(){ wf.nodes[id] = node; if(!wf.entry) wf.entry = id; if(opts.pos) doc.view.nodes[id] = STClone(opts.pos); },
      undo(){ delete wf.nodes[id]; if(wf.entry === id) wf.entry = null; delete doc.view.nodes[id]; },
    });
    return id;
  },
  defaultsFor(T, preset){
    const s = {};
    (T.schema || []).forEach(f => { if(f.def !== undefined) s[f.k] = f.def; });
    return s;
  },
  defaultPorts(T, preset){
    /* گیت عضویت: دکمهٔ بازبینی خودکار اضافه نمی‌شود؛ موتور خودش می‌سازد */
    if(preset === "photo") return [];
    return [];
  },

  removeNodes(ids){
    const wf = this.wf, doc = this.doc;
    ids = ids.filter(id => this.nodes[id]);
    if(!ids.length) return;
    const removed = {}, portsCleared = [], rtBefore = STClone(doc.bot.runtime), entryBefore = wf.entry;
    this.push({
      label: "حذف " + ids.length + " نود",
      redo(){
        const del = new Set(ids);
        ids.forEach(id => { removed[id] = STClone(wf.nodes[id]); delete wf.nodes[id]; delete doc.view.nodes[id]; });
        for(const n of Object.values(wf.nodes)){
          (n.outputs || []).forEach(p => {
            const to = STModel._portTarget(p);
            if(to && del.has(to)){ portsCleared.push({node:n.id, port:p.id, kind:"target", goto:to}); if(p.mode === "user" && p.kind !== "pay") p.target = null; else if(p.mode === "user" && p.kind === "pay") p.pay = Object.assign({}, p.pay, {goto:null}); else p.goto = null; }
          });
          if(n.next && del.has(n.next)){ portsCleared.push({node:n.id, port:"__next", goto:n.next}); n.next = null; }
        }
        const rt = doc.bot.runtime;
        if(rt.start && del.has(rt.start)) rt.start = null;
        if(rt.fallback && del.has(rt.fallback)) rt.fallback = null;
        Object.keys(rt.commands).forEach(c => { if(del.has(rt.commands[c])) delete rt.commands[c]; });
        if(wf.entry && del.has(wf.entry)) wf.entry = Object.keys(wf.nodes)[0] || null;
      },
      undo(){
        Object.assign(wf.nodes, STClone(removed));
        portsCleared.forEach(pc => {
          const n = wf.nodes[pc.node]; if(!n) return;
          if(pc.port === "__next"){ n.next = pc.goto; return; }
          const p = (n.outputs || []).find(x => x.id === pc.port); if(!p) return;
          if(p.mode === "user" && p.kind === "pay") p.pay = Object.assign({}, p.pay, {goto: pc.goto});
          else if(p.mode === "user") p.target = pc.goto;
          else p.goto = pc.goto;
        });
        portsCleared.length = 0;
        doc.bot.runtime = STClone(rtBefore);
        wf.entry = entryBefore;
      },
    });
  },

  updateNode(id, patch){
    const n = this.node(id); if(!n) return;
    const before = {};
    ["title","note","frame","next"].forEach(k => { if(k in patch){ before[k] = n[k]; n[k] = patch[k]; } });
    const settingsBefore = patch.settings ? STClone(n.settings) : null;
    const onEntryBefore = patch.on_entry !== undefined ? STClone(n.on_entry) : null;
    this.push({
      label: "ویرایش " + (patch.title || n.title),
      redo(){
        if(settingsBefore){ Object.keys(patch.settings).forEach(k => n.settings[k] = STClone(patch.settings[k])); }
        if(onEntryBefore !== null) n.on_entry = STClone(patch.on_entry);
      },
      undo(){
        Object.keys(before).forEach(k => { if(before[k] !== undefined) n[k] = before[k]; });
        if(settingsBefore) n.settings = settingsBefore;
        if(onEntryBefore !== null) n.on_entry = onEntryBefore;
      },
    });
  },

  setSetting(id, k, v){
    const n = this.node(id); if(!n) return;
    /* ادغام ویرایش‌های پشت‌سرهم همان فیلد در یک فرمان (تجربهٔ طبیعی Undo) */
    const last = this.undoStack[this.undoStack.length - 1];
    if(last && last._setToken && last._setToken === id + "." + k && Date.now() - last._setAt < 1500 && !this.redoStack.length){
      last._setAt = Date.now();
      const before = STClone(n.settings);
      n.settings[k] = v;
      const after = STClone(n.settings);
      last.redo = () => { n.settings = STClone(after); };
      last.undo = () => { n.settings = STClone(before); };
      this.touch();
      return;
    }
    const before = STClone(n.settings);
    this.push({
      label: "تنظیم " + k,
      _setToken: id + "." + k, _setAt: Date.now(),
      redo(){ n.settings[k] = v; },
      undo(){ n.settings = before; },
    });
  },

  moveNodes(moves){
    const doc = this.doc, before = {};
    moves.forEach(m => { before[m.id] = Object.assign({}, doc.view.nodes[m.id] || {x: 40, y: 40}); });
    this.push({
      label: "جابه‌جایی",
      redo(){ moves.forEach(m => { doc.view.nodes[m.id] = {x: m.x, y: m.y}; }); },
      undo(){ moves.forEach(m => { doc.view.nodes[m.id] = before[m.id]; }); },
    });
  },

  /* ── پورت‌ها ── */
  addPort(nodeId, port){
    const n = this.node(nodeId); if(!n) return;
    n.outputs = n.outputs || [];
    const copy = STClone(port);
    let idx = -1;
    this.push({
      label: "افزودن خروجی",
      redo(){ n.outputs.push(STClone(copy)); idx = n.outputs.length - 1; },
      undo(){ n.outputs.splice(idx, 1); },
    });
  },
  updatePort(nodeId, portId, patch){
    const n = this.node(nodeId); if(!n) return;
    const p = (n.outputs || []).find(x => x.id === portId); if(!p) return;
    const before = STClone(p);
    this.push({
      label: "ویرایش خروجی",
      redo(){ Object.assign(p, STClone(patch)); },
      undo(){ Object.assign(p, before); },
    });
  },
  removePort(nodeId, portId){
    const n = this.node(nodeId); if(!n) return;
    const idx = (n.outputs || []).findIndex(x => x.id === portId); if(idx < 0) return;
    const before = STClone(n.outputs[idx]);
    this.push({
      label: "حذف خروجی",
      redo(){ n.outputs.splice(idx, 1); },
      undo(){ n.outputs.splice(idx, 0, before); },
    });
  },
  connect(nodeId, portId, target){
    const n = this.node(nodeId); if(!n) return false;
    const p = portId === "__next" ? null : (n.outputs || []).find(x => x.id === portId);
    const before = portId === "__next" ? n.next : this._portTarget(p);
    const apply = (t) => {
      if(portId === "__next"){ n.next = t; return; }
      if(!p) return;
      if(p.mode === "user" && p.kind === "pay") p.pay = Object.assign({}, p.pay, {goto: t});
      else if(p.mode === "user") p.target = t;
      else p.goto = t;
    };
    this.push({
      label: "اتصال",
      redo(){ apply(target); },
      undo(){ apply(before); },
    });
    return true;
  },
  _portTarget(p){
    if(!p) return null;
    if(p.mode === "user") return p.kind === "pay" ? (p.pay && p.pay.goto) : p.target;
    return p.goto;
  },
  disconnect(nodeId, portId){
    const n = this.node(nodeId); if(!n) return;
    this.connect(nodeId, portId, null);
    const c = this.undoStack[this.undoStack.length - 1];
    c.label = "قطع اتصال";
  },

  /* ── Binding (رویدادها) ── */
  addBinding(b){
    const doc = this.doc, copy = STClone(b);
    this.push({
      label: "افزودن رویداد",
      redo(){ doc.events.push(STClone(copy)); },
      undo(){ doc.events.pop(); },
    });
  },
  updateBinding(id, patch){
    const b = this.doc.events.find(x => x.id === id); if(!b) return;
    const before = STClone(b);
    this.push({
      label: "ویرایش رویداد",
      redo(){ Object.assign(b, STClone(patch)); },
      undo(){ Object.assign(b, before); },
    });
  },
  removeBinding(id){
    const idx = this.doc.events.findIndex(x => x.id === id); if(idx < 0) return;
    const before = STClone(this.doc.events[idx]);
    this.push({
      label: "حذف رویداد",
      redo(){ this.doc.events.splice(idx, 1); },
      undo(){ this.doc.events.splice(idx, 0, before); },
    });
  },

  /* ── داده و متا ── */
  updateData(patch){
    const d = this.doc.data, before = STClone(d);
    this.push({
      label: "ویرایش داده",
      redo(){ Object.assign(d, STClone(patch)); },
      undo(){ this.doc.data = before; },
    });
  },
  setMeta(patch){
    const m = this.doc.meta, before = STClone(m);
    this.push({
      label: "ویرایش نام ربات",
      redo(){ Object.assign(m, STClone(patch)); },
      undo(){ Object.assign(m, before); },
    });
  },
  setRuntime(patch){
    const rt = this.doc.bot.runtime, before = STClone(rt);
    this.push({
      label: "ویرایش نقاط ورود",
      redo(){ Object.assign(rt, STClone(patch)); },
      undo(){ Object.assign(rt, before); },
    });
  },

  /* جای‌گذاری گروهی (کپی/پیست) */
  pasteNodes(payload){
    const wf = this.wf, doc = this.doc, created = {};
    const idMap = {};
    Object.keys(payload.nodes || {}).forEach(oldId => {
      let nid = oldId + "_c";
      let i = 1;
      while(this.nodes[nid] || idMap[nid]) { nid = oldId + "_c" + (++i); }
      idMap[oldId] = nid;
    });
    const nodes = {};
    Object.entries(payload.nodes || {}).forEach(([oldId, n]) => {
      const copy = STClone(n);
      copy.id = idMap[oldId];
      (copy.outputs || []).forEach(p => {
        const to = STModel._portTarget(p);
        const nt = to && idMap[to] ? idMap[to] : null;
        if(p.mode === "user" && p.kind === "pay"){ if(p.pay) p.pay.goto = nt; }
        else if(p.mode === "user") p.target = nt;
        else p.goto = nt;
      });
      if(copy.next && idMap[copy.next]) copy.next = idMap[copy.next]; else if(copy.next) copy.next = null;
      nodes[copy.id] = copy;
      created[copy.id] = true;
      doc.view.nodes[copy.id] = {x: (payload.pos[oldId] || {x:0,y:0}).x + 40, y: (payload.pos[oldId] || {x:0,y:0}).y + 40};
    });
    this.push({
      label: "جای‌گذاری",
      redo(){ Object.assign(wf.nodes, STClone(nodes)); },
      undo(){ Object.keys(created).forEach(id => { delete wf.nodes[id]; delete doc.view.nodes[id]; }); },
    });
    return Object.keys(created);
  },

  /* گروه بصری */
  addGroup(ids, label){
    const doc = this.doc, g = {id: "g_" + Date.now().toString(36), label: label || "گروه", nodes: [...ids]};
    this.push({
      label: "گروه‌بندی",
      redo(){ doc.view.groups.push(STClone(g)); },
      undo(){ doc.view.groups = doc.view.groups.filter(x => x.id !== g.id); },
    });
    return g.id;
  },
  removeGroup(gid){
    const doc = this.doc, idx = doc.view.groups.findIndex(g => g.id === gid); if(idx < 0) return;
    const before = STClone(doc.view.groups[idx]);
    this.push({
      label: "حذف گروه",
      redo(){ doc.view.groups.splice(idx, 1); },
      undo(){ doc.view.groups.splice(idx, 0, before); },
    });
  },

  /* ── گراف: یال‌ها برای رسم ── */
  edges(){
    const out = [];
    for(const [id, n] of Object.entries(this.nodes)){
      (n.outputs || []).forEach(p => {
        const to = this._portTarget(p);
        if(to) out.push({from: id, port: p.id, portKind: p.kind || (p.mode === "auto" ? "auto" : "user"), to, label: p.mode === "auto" ? STReg.condText(p.when) : (p.label || ""), mode: p.mode});
      });
      if(n.next) out.push({from: id, port: "__next", portKind: "next", to: n.next, label: this.nextLabel(n), mode: "next"});
    }
    return out;
  },
  nextLabel(n){
    const T = STReg.type(n.type) || {};
    return (T.ports && T.ports.next) || "ادامه";
  },

  /* متغیرهای خوانده/نوشته‌شده در متن‌ها */
  placeholders(str){
    const out = new Set();
    (String(str || "").match(ST_PH_RE) || []).forEach(m => { out.add(m.slice(1, -1).split("|")[0]); });
    return [...out];
  },
};

/* ═══════════════ اعتبارسنجی (کدهای جدول ۹ فاز ۲) ═══════════════ */
const STValidate = {
  run(doc, wfId){
    if(!doc || !Array.isArray(doc.workflows) || !doc.workflows.length) return [];
    const wf = doc.workflows.find(w => w.id === wfId) || doc.workflows[0];
    const issues = [];                       // همهٔ مشکل‌ها + status روی هر نود
    const nodes = wf.nodes;
    const declared = new Set([...Object.keys(doc.data.vars || {}), ...Object.keys(doc.data.globals || {}), ...STReg.builtins]);

    for(const n of Object.values(nodes)){
      const T = STReg.type(n.type);
      n.valid = {status: "ok", issues: []};
      const add = (code, msg, sev) => n.valid.issues.push({code, msg, sev: sev || (code.startsWith("NODE.") ? "error" : "warn")});
      if(!T){ add("NODE.TYPE_UNKNOWN", "نوع این نود در رجیستری نیست", "error"); continue; }

      /* شِمای تنظیمات */
      (T.schema || []).forEach(f => {
        if(f.req){
          const v = n.settings[f.k];
          const empty = v === undefined || v === null || String(v).trim() === "" || (Array.isArray(v) && !v.length) ||
                        (f.type === "fields" && (!v || !v.length));
          if(empty) add("NODE.SETTING_INVALID", "«" + f.label + "» الزامی است", "error");
        }
        if(f.max && typeof n.settings[f.k] === "string" && n.settings[f.k].length > f.max)
          add("NODE.SETTING_INVALID", "«" + f.label + "» بلندتر از سقف " + f.max + " نویسه است", "error");
        if(f.type === "number" && n.settings[f.k] !== "" && n.settings[f.k] !== undefined){
          const num = Number(String(n.settings[f.k]).replace(/[۰-۹]/g, d => "۰۱۲۳۴۵۶۷۸۹".indexOf(d)));
          if(isNaN(num)) add("NODE.SETTING_INVALID", "«" + f.label + "» باید عدد باشد", "error");
          else if(f.min !== undefined && num < f.min) add("NODE.SETTING_INVALID", "«" + f.label + "» کمتر از " + f.min + " نیست", "error");
          else if(f.max !== undefined && num > f.max) add("NODE.SETTING_INVALID", "«" + f.label + "» بیشتر از " + f.max + " است", "error");
        }
        if(f.type === "url" && n.settings[f.k]){
          if(!/^https:\/\//.test(String(n.settings[f.k]).trim())) add("NODE.SETTING_INVALID", "«" + f.label + "» باید با https:// شروع شود", "error");
        }
        if(f.type === "var" && n.settings[f.k]){
          const v = String(n.settings[f.k]).trim();
          if(v && (!ST_VAR_RE.test(v) || STReg.builtins.includes(v))) add("NODE.SETTING_INVALID", "نام متغیر باید حروف انگلیسی کوچک/عدد/_ باشد و توکار نباشد", "error");
        }
        if(f.type === "fields" && Array.isArray(n.settings[f.k])){
          if(n.settings[f.k].length > STReg.limits.fields) add("NODE.LIMIT_EXCEEDED", "بیشتر از " + STReg.limits.fields + " سؤال مجاز نیست", "error");
          n.settings[f.k].forEach((q, i) => {
            if(!q.q || !q.q.trim()) add("NODE.SETTING_INVALID", "متن سؤال " + (i+1) + " خالی است", "error");
            if(q.save && (!ST_VAR_RE.test(q.save) || STReg.builtins.includes(q.save))) add("NODE.SETTING_INVALID", "نام متغیر سؤال " + (i+1) + " معتبر نیست", "error");
          });
        }
        if(f.type === "channels" && Array.isArray(n.settings[f.k])){
          const chs = n.settings[f.k].filter(c => c && c.trim());
          if(!chs.length) add("NODE.SETTING_INVALID", "حداقل یک کانال لازم است", "error");
          if(chs.length > 3) add("NODE.LIMIT_EXCEEDED", "حداکثر ۳ کانال مجاز است", "error");
        }
      });

      /* سازگاری v1 */
      if(T.compat === "pdm2" && doc._target === "v1")
        add("NODE.PREREQ_MISSING", T.v1 && T.v1.block ? T.v1.block : "این نود در موتور فعلی پشتیبانی نمی‌شود", "error");

      /* عملیات ورودی */
      if((n.on_entry || []).length > STReg.limits.ops) add("NODE.LIMIT_EXCEEDED", "بیشتر از " + STReg.limits.ops + " عملیات ورودی مجاز نیست", "error");
      (n.on_entry || []).forEach((o, i) => {
        const R = STReg.ops[o.op];
        if(!R){ add("NODE.TYPE_UNKNOWN", "عملیات «" + o.op + "» در رجیستری نیست", "error"); return; }
        if(R.compat === "pdm2" && doc._target === "v1") add("NODE.PREREQ_MISSING", "عملیات «" + R.fa + "» در موتور فعلی ذخیره نمی‌شود (فاز ۴B)", "error");
        (R.args || []).forEach(a => {
          if(a === "var" && o.var && (!ST_VAR_RE.test(o.var) || STReg.builtins.includes(o.var)))
            add("NODE.SETTING_INVALID", "نام متغیر عملیات " + (i+1) + " معتبر نیست", "error");
        });
        if(o.op === "remind"){
          const m = Number(o.minutes);
          if(!(m >= 1 && m <= STReg.limits.reminders)) add("NODE.SETTING_INVALID", "زمان یادآوری باید بین ۱ تا " + STReg.limits.reminders + " دقیقه باشد", "error");
        }
        if(o.op === "game_play" && !STReg.game(o.game)) add("NODE.SETTING_INVALID", "بازی انتخاب‌شده معتبر نیست", "error");
      });

      /* پورت‌ها */
      const seen = new Set();
      let rows = new Map();
      (n.outputs || []).forEach(p => {
        if(seen.has(p.id)) add("NODE.PORT_CONFLICT", "خروجی تکراری: " + p.id, "error");
        seen.add(p.id);
        const to = STModel._portTarget(p);
        if(to && !nodes[to]) add("NODE.DANGLING_TARGET", (p.label || "خروجی") + " به نود حذف‌شده وصل است", "error");
        if(p.mode === "user"){
          const m = /^btn_(\d+)_(\d+)$/.exec(p.id);
          if(m){
            const r = +m[1], c = +m[2];
            if(!rows.has(r)) rows.set(r, []);
            rows.get(r).push(c);
            if(r >= STReg.limits.buttons[0] || c >= STReg.limits.buttons[1])
              add("NODE.LIMIT_EXCEEDED", "چیدمان دکمه‌ها بیش از ۶ ردیف × ۳ دکمه است", "error");
          }
          if(!p.label || !p.label.trim()) add("NODE.SETTING_INVALID", "برچسب دکمه خالی است", "error");
          if(p.kind === "pay"){
            if(!doc.meta.payments) add("NODE.PREREQ_MISSING", "پرداخت در این سرویس فعال نیست", "error");
            const s = Number(p.pay && p.pay.stars);
            if(!(s >= 1 && s <= STReg.limits.stars)) add("NODE.SETTING_INVALID", "مبلغ پرداخت باید بین ۱ تا " + STReg.limits.stars + " ستاره باشد", "error");
            if(p.pay && p.pay.goto && !nodes[p.pay.goto]) add("NODE.DANGLING_TARGET", "مسیر پس از پرداخت به نود حذف‌شده وصل است", "error");
          }
          if((p.ops || []).length > STReg.limits.ops) add("NODE.LIMIT_EXCEEDED", "بیشتر از " + STReg.limits.ops + " عملیات روی یک دکمه مجاز نیست", "error");
        }
        if(p.mode === "auto" && p.kind !== "body" && !p.when)
          add("NODE.SETTING_INVALID", "پورت خودکار بدون شرط", "warn");
      });
      if((n.outputs || []).filter(p => p.mode === "auto" && p.kind !== "body").length > STReg.limits.route)
        add("NODE.LIMIT_EXCEEDED", "بیشتر از " + STReg.limits.route + " مسیر شرطی مجاز نیست", "error");
      if(n.next && !nodes[n.next]) add("NODE.DANGLING_TARGET", "ادامهٔ جریان به نود حذف‌شده وصل است", "error");

      /* متغیرهای خوانده‌شده در متن‌ها */
      const texts = [n.settings.text, n.settings.done];
      (n.outputs || []).forEach(p => { if(p.label) texts.push(p.label); if(p.pay) texts.push(p.pay.text, p.pay.desc); });
      let readVars = [];
      texts.forEach(t => { readVars = readVars.concat(STModel.placeholders(t)); });
      (n.on_entry || []).forEach(o => { readVars = readVars.concat(STModel.placeholders(o.value)).concat(STModel.placeholders(o.price)); });
      readVars.forEach(v => {
        if(!declared.has(v) && ST_VAR_RE.test(v)) add("NODE.VAR_READ_NEVER_SET", "متغیر «" + v + "» خوانده می‌شود ولی اعلام نشده (هنگام ذخیره با مقدار خالی اعلام می‌شود)", "warn");
      });

      /* تیکت بدون خروج */
      if(n.type === "flow.ask" && n.settings.ticket && !n.next)
        add("NODE.TICKET_NO_EXIT", "تیکت بدون مسیر ادامه؛ پاسخ کارکنان به بن‌بست می‌رسد", "warn");

      /* تعیین وضعیت نهایی */
      const errs = n.valid.issues.filter(i => i.sev === "error").length;
      const warns = n.valid.issues.filter(i => i.sev === "warn").length;
      n.valid.status = errs ? "error" : (warns ? "warn" : "ok");
      if(n.valid.status !== "ok") n.valid.issues.forEach(i => issues.push(Object.assign({node: n.id, nodeTitle: n.title}, i)));
    }

    /* بررسی گرافی: دسترس‌پذیری و بن‌بست */
    const entries = new Set();
    const rt = doc.bot.runtime;
    if(rt.start && nodes[rt.start]) entries.add(rt.start);
    if(rt.fallback && nodes[rt.fallback]) entries.add(rt.fallback);
    Object.values(rt.commands || {}).forEach(x => { if(nodes[x]) entries.add(x); });
    if(wf.entry && nodes[wf.entry]) entries.add(wf.entry);
    const seen = new Set(), stack = [...entries];
    while(stack.length){
      const id = stack.pop();
      if(seen.has(id) || !nodes[id]) continue;
      seen.add(id);
      const n = nodes[id];
      (n.outputs || []).forEach(p => { const to = STModel._portTarget(p); if(to) stack.push(to); });
      if(n.next) stack.push(n.next);
    }
    for(const id of Object.keys(nodes)){
      if(!seen.has(id)){
        nodes[id].valid.issues.push({code:"NODE.UNREACHABLE", msg:"این نود از هیچ مسیر ورودی در دسترس نیست", sev:"warn"});
        issues.push({node:id, nodeTitle:nodes[id].title, code:"NODE.UNREACHABLE", msg:"از هیچ مسیر ورودی در دسترس نیست", sev:"warn"});
        if(nodes[id].valid.status === "ok") nodes[id].valid.status = "warn";
      }
      const n = nodes[id];
      const hasOut = (n.outputs || []).some(p => STModel._portTarget(p)) || !!n.next;
      const T = STReg.type(n.type);
      if(!hasOut && T && T.ports && (T.ports.user || T.ports.auto || T.ports.next) && n.type !== "flow.return"){
        n.valid.issues.push({code:"NODE.DEAD_END", msg:"این نود هیچ خروجی ندارد؛ جریان همین‌جا تمام می‌شود", sev:"warn"});
        issues.push({node:id, nodeTitle:n.title, code:"NODE.DEAD_END", msg:"هیچ خروجی ندارد؛ جریان همین‌جا تمام می‌شود", sev:"warn"});
        if(n.valid.status === "ok") nodes[id].valid.status = "warn";
      }
    }

    /* سقف کل نود */
    if(Object.keys(nodes).length > (STReg.limits.nodes.free))
      issues.push({node:null, code:"NODE.LIMIT_EXCEEDED", msg:"تعداد نودها از سقف پلن فعلی (" + STReg.limits.nodes.free + ") گذشته است", sev:"error"});

    return issues;
  },
};

/* ═══════════════ مبدل v1 (sanitize strict سازگار) ═══════════════ */
const STV1 = {
  /* PDM 2 → کانفیگ v1؛ اگر نود/رویداد ناسازگار باشد خطا می‌دهد */
  toV1(doc){
    const wf = doc.workflows.find(w => w.id === "wf_main") || doc.workflows[0];
    const blocked = [];
    for(const n of Object.values(wf.nodes)){
      const T = STReg.type(n.type);
      if(T && T.compat === "pdm2") blocked.push(n.title + " (" + T.title + ")");
    }
    if(blocked.length)
      throw new Error("این نودها در موتور نسخهٔ فعلی قابل ذخیره نیستند: " + blocked.join("، ") + " — آن‌ها را حذف کن یا در محیط نمونه‌اولیه بمان.");
    const nodes = {};
    for(const n of Object.values(wf.nodes)) nodes[n.id] = this.nodeToV1(n, wf, doc);
    /* اعلام متغیرهای استفاده‌شده (رفتار sanitize: اعلام خودکار با مقدار خالی) */
    const vars = STClone(doc.data.vars || {});
    const globals = STClone(doc.data.globals || {});
    for(const n of Object.values(wf.nodes)){
      const all = [n.settings.text, n.settings.done, n.settings.ai_prompt]
        .concat((n.on_entry||[]).map(o => o.value))
        .concat((n.outputs||[]).map(p => p.label));
      all.forEach(t => STModel.placeholders(t).forEach(v => {
        if(ST_VAR_RE.test(v) && !STReg.builtins.includes(v) && !(v in globals)) vars[v] = vars[v] !== undefined ? vars[v] : "";
      }));
    }
    const cfg = {
      name: doc.meta.name || "ربات",
      start: doc.bot.runtime.start && nodes[doc.bot.runtime.start] ? doc.bot.runtime.start : Object.keys(nodes)[0],
      fallback: doc.bot.runtime.fallback && nodes[doc.bot.runtime.fallback] ? doc.bot.runtime.fallback : undefined,
      commands: STClone(doc.bot.runtime.commands || {}),
      vars, globals,
      nodes,
    };
    if(!Object.keys(cfg.commands).length) delete cfg.commands;
    if(!Object.keys(globals).length) delete cfg.globals;
    if(!Object.keys(vars).length) delete cfg.vars;
    if(!cfg.fallback) delete cfg.fallback;
    const trigs = doc.events.filter(b => b.kind === "word").map(b => this.bindingToV1Trigger(b));
    if(trigs.length) cfg.group = {triggers: trigs};
    return cfg;
  },

  /* ═══════════ ادغام حفظ‌کار با کانفیگ v1 موجود (رفع حذف بی‌صدا) ═══════════
     سند PDM بازنمایی کامل v1 نیست؛ قابلیت‌های فقط-v1 (تیکت، تگ، board،
     list، media، join، desk، on_ref و…) در PDM جایی ندارند.
     این متد خروجی toV1 را «روی» کانفیگ فعلی سرور سوار می‌کند تا:
       ۱) کلیدهای سطح-بالای ناشناخته (desk/join/ref_text/on_ref/…) حفظ شوند؛
       ۲) کلیدهای ناشناختهٔ هر نود مشترک (ticket/tag/board/list/…) حفظ شوند.
     نودهای حذف‌شدهٔ کاربر حذف می‌مانند (فقط کلیدهای نود بازسازی‌شده کامل می‌شوند). */
  toV1Merged(doc, cur){
    const fresh = this.toV1(doc);              // ممکن است برای نودهای فقط-pdm2 خطا بدهد
    if(!cur || typeof cur !== "object" || !cur.nodes){
      return {cfg: fresh, keptTop: [], keptNodeKeys: []};
    }
    const out = STClone(fresh);
    const keptTop = [], keptNodeKeys = [];
    /* ۱) کلیدهای سطح-بالا که استودیو نمی‌سازد */
    for(const k of Object.keys(cur)){
      if(!(k in out)){ out[k] = STClone(cur[k]); keptTop.push(k); }
    }
    /* ۲) کلیدهای ناشناختهٔ هر نود مشترک — رفتارهای فقط-v1 همان نود برمی‌گردند */
    for(const [id, nNew] of Object.entries(out.nodes || {})){
      const nOld = cur.nodes[id];
      if(!nOld || typeof nOld !== "object") continue;
      for(const k of Object.keys(nOld)){
        if(!(k in nNew)){ nNew[k] = STClone(nOld[k]); keptNodeKeys.push(id + "." + k); }
      }
    }
    /* نکته: نودهایی که کاربر در استودیو حذف کرده در out نیستند و برنمی‌گردند. */
    return {cfg: out, keptTop, keptNodeKeys};
  },

  nodeToV1(n, wf, doc){
    const T = STReg.type(n.type) || {};
    const s = n.settings || {};
    const out = {title: n.title || T.title || ""};
    const defText = (T.schema || []).find(f => f.k === "text");
    out.text = (s.text !== undefined && String(s.text).trim() !== "") ? String(s.text) : ((defText && defText.def) || "…");

    /* رفتار اصلی بر اساس نوع */
    if(n.type === "flow.form"){
      out.fields = (s.fields || []).map(f => f.q);
      out.save = (s.fields || []).map(f => f.save || "");
      out.types = (s.fields || []).map(f => f.type || "text");
      const skips = (s.fields || []).map(f => f.skip || "");
      if(skips.some(Boolean)) out.skip = skips;
      if(s.silent) out.silent = true;
      if(s.done) out.done = s.done;
      if(n.next) out.next = n.next;
    } else if(n.type === "flow.ask"){
      out.ask = true;
      if(s.save) out.save = s.save;
      if(s.done) out.done = s.done;
      if(n.next) out.next = n.next;
      if(s.ticket){ out.ticket = true; if(s.tag) out.tag = s.tag; }
    } else if(n.type === "ai.chat"){
      out.ai = {prompt: s.ai_prompt || "", daily: s.ai_daily || 15, memory: s.ai_memory === undefined ? 3 : s.ai_memory};
    } else if(n.type === "game.launch"){
      out.do = (n.on_entry && n.on_entry.length ? STClone(n.on_entry) : []).concat([{op: "game_play", game: s.game}]);
    } else if(n.type === "gate.join"){
      out.join = {channels: (s.join_channels || []).filter(Boolean), text: ""};
    } else if(n.type === "integ.call"){
      const fetchOp = {op: "fetch", url: s.url, var: s.var};
      if(s.pick) fetchOp.pick = s.pick;
      out.do = [{op: "fetch", url: s.url, var: s.var}].concat(n.on_entry || []);
      if(s.var && n.next){ out.route = [{when: {var: s.var, op: "filled"}, goto: n.next}]; }
      /* نکته: pick در v1 از طریق کلید pick پاس داده می‌شود اگر موتور بشناسد؛ در غیر این صورت هشدار مهاجرت */
      if(s.pick) out.do[0].pick = s.pick;
    } else if(n.type === "data.op" || n.type === "flow.router"){
      if(n.on_entry && n.on_entry.length) out.do = STClone(n.on_entry);
    } else { /* ui.message */
      if(s.photo) out.photo = s.photo;
      if(s.media) out.media = s.media;
      if(s.board && s.board.var) out.board = STClone(s.board);
      if(s.list && s.list.table) out.list = STClone(s.list);
      if(n.on_entry && n.on_entry.length) out.do = STClone(n.on_entry);
    }

    /* پورت‌ها: خودکار → route، کاربری → buttons */
    const routes = (n.outputs || []).filter(p => p.mode === "auto" && p.kind !== "body" && p.when);
    if(routes.length) out.route = routes.map(p => ({when: STClone(p.when), goto: p.goto})).filter(r => r.goto);
    const btns = (n.outputs || []).filter(p => p.mode === "user");
    if(btns.length){
      const rows = new Map();
      btns.forEach(p => {
        const m = /^btn_(\d+)_(\d+)$/.exec(p.id) || [null, 0, 0];
        const r = +m[1], c = +m[2];
        if(!rows.has(r)) rows.set(r, new Map());
        rows.get(r).set(c, this.portToV1Button(p));
      });
      out.buttons = [...rows.entries()].sort((a, b) => a[0] - b[0]).map(([, cols]) => [...cols.entries()].sort((a, b) => a[0] - b[0]).map(([, b]) => b));
    }
    if(n.frame) out.frame = n.frame;
    if(n.note) out.note = n.note;
    return out;
  },

  portToV1Button(p){
    const b = {text: p.label || "دکمه"};
    switch(p.kind){
      case "goto": b.goto = p.target; break;
      case "url": case "channel": b.url = p.target; break;
      case "alert": b.alert = p.target; break;
      case "copy": b.copy = p.target; break;
      case "share": b.share = p.target || true; break;
      case "app": b.app = p.target || "1"; break;
      case "contact": b.contact = true; break;
      case "location": b.location = true; break;
      case "inline": b.inline = p.target; break;
      case "pay": b.pay = {stars: Number(p.pay.stars) || 1, title: p.pay.title || p.label, desc: p.pay.desc || p.label};
        if(p.pay.text) b.pay.text = p.pay.text;
        if(p.pay.goto) b.pay.goto = p.pay.goto;
        break;
    }
    if(p.when) b.when = STClone(p.when);
    if(p.kb === "reply") b.kb = "reply";
    if(p.gate && p.gate.channels && p.gate.channels.length && ["goto","alert","pay"].includes(p.kind)) b.join = {channels: p.gate.channels.filter(Boolean), text: ""};
    if(p.ops && p.ops.length && ["goto","alert","pay"].includes(p.kind)) b.do = STClone(p.ops);
    return b;
  },

  bindingToV1Trigger(b){
    const t = {on: b.match.on, words: STClone(b.match.words || [])};
    if(b.reply) t.reply = b.reply;
    if(b.do && b.do.length) t.do = STClone(b.do);
    if(b.filter) t.when = STClone(b.filter);
    if(b.cooldown) t.cooldown = b.cooldown;
    if(b.extras && b.extras.to) t.to = b.extras.to;
    if(b.extras && b.extras.board) t.board = STClone(b.extras.board);
    if(b.extras && b.extras.ttl) t.ttl = b.extras.ttl;
    if(b.extras && b.extras.delete) t.delete = true;
    return t;
  },

  /* کانفیگ v1 → PDM 2 (بارگذاری پروژه‌های قدیمی) */
  fromV1(cfg, view){
    const doc = STModel.blank((cfg && cfg.name) || "ربات واردشده");
    doc.meta.source = "import";
    doc.data.vars = STClone(cfg.vars || {});
    doc.data.globals = STClone(cfg.globals || {});
    const nodes = {};
    for(const [id, n] of Object.entries(cfg.nodes || {})){
      const type = this.guessType(n);
      const node = {
        id, type, title: n.title || id, note: n.note || "", frame: n.frame || "",
        on_entry: this.extractOps(n, type), settings: {}, outputs: [], next: n.next || null,
        valid: {status: "ok", issues: []},
      };
      this.fillSettings(node, n, type);
      /* دکمه‌ها → پورت‌های کاربری */
      (n.buttons || []).forEach((row, r) => (row || []).forEach((b, c) => {
        node.outputs.push(this.v1ButtonToPort(b, r, c));
      }));
      /* route → پورت‌های خودکار */
      (n.route || []).forEach((ru, i) => {
        node.outputs.push({id: "r_" + i, mode: "auto", kind: "goto", when: STClone(ru.when || null), goto: ru.goto || null});
      });
      nodes[id] = node;
    }
    doc.workflows[0].nodes = nodes;
    doc.workflows[0].entry = cfg.start || Object.keys(nodes)[0] || null;
    doc.bot.runtime.start = cfg.start || null;
    doc.bot.runtime.fallback = cfg.fallback || null;
    doc.bot.runtime.commands = STClone(cfg.commands || {});
    (cfg.group && cfg.group.triggers || []).forEach((t, i) => {
      doc.events.push(this.v1TriggerToBinding(t, i));
    });
    if(view) doc.view = view;
    else doc.view = this.autoLayout(doc);
    return doc;
  },

  guessType(n){
    if(n.fields) return "flow.form";
    if(n.ask) return "flow.ask";
    if(n.ai) return "ai.chat";
    if(n.join) return "gate.join";
    if((n.do || []).some(o => o.op === "game_play")) return "game.launch";
    if((n.do || []).some(o => o.op === "fetch") && !n.buttons && !(n.route || []).length) return "integ.call";
    if(n.do && n.do.length && !n.buttons && !n.photo && !n.media && !n.board && !n.list && !(n.ai)) return "data.op";
    return "ui.message";
  },
  extractOps(n, type){
    const doList = (n.do || []).filter(o => o.op !== "game_play" && o.op !== "fetch" || type === "data.op" || type === "flow.router");
    if(type === "ui.message" || type === "gate.join" || type === "ai.chat") return STClone(doList);
    if(type === "integ.call") return STClone(doList.filter(o => o.op !== "fetch"));
    if(type === "game.launch") return STClone(doList.filter(o => o.op !== "game_play"));
    return STClone(doList);
  },
  fillSettings(node, n, type){
    const s = node.settings;
    s.text = n.text || "";
    if(type === "ui.message"){
      if(n.photo) s.photo = n.photo;
      if(n.media) s.media = n.media;
      if(n.board) s.board = STClone(n.board);
      if(n.list) s.list = STClone(n.list);
    }
    if(type === "flow.form"){
      s.fields = (n.fields || []).map((q, i) => ({
        q, save: (n.save || [])[i] || "", type: (n.types || [])[i] || "text", skip: (n.skip || [])[i] || "",
      }));
      if(n.done) s.done = n.done;
      if(n.silent) s.silent = true;
    }
    if(type === "flow.ask"){
      if(n.save) s.save = n.save;
      if(n.done) s.done = n.done;
      if(n.ticket){ s.ticket = true; if(n.tag) s.tag = n.tag; }
    }
    if(type === "ai.chat"){
      s.ai_prompt = (n.ai && n.ai.prompt) || "";
      s.ai_daily = (n.ai && n.ai.daily) || 15;
      s.ai_memory = (n.ai && n.ai.memory === undefined) ? 3 : (n.ai && n.ai.memory);
    }
    if(type === "game.launch"){
      const g = (n.do || []).find(o => o.op === "game_play");
      s.game = g ? g.game : "quiz";
    }
    if(type === "gate.join"){
      s.join_channels = (n.join && n.join.channels) || [];
    }
    if(type === "integ.call"){
      const f = (n.do || []).find(o => o.op === "fetch");
      s.url = f ? f.url : "";
      s.var = f ? f.var : "";
      if(f && f.pick) s.pick = f.pick;
    }
  },
  v1ButtonToPort(b, r, c){
    const p = {id: "btn_" + r + "_" + c, mode: "user", label: b.text || "دکمه", kind: "goto", target: null, ops: []};
    if(b.goto !== undefined){ p.kind = "goto"; p.target = b.goto; }
    else if(b.pay){ p.kind = "pay"; p.target = null; p.pay = {stars: b.pay.stars, title: b.pay.title, desc: b.pay.desc, text: b.pay.text || "", goto: b.pay.goto || null}; }
    else if(b.contact){ p.kind = "contact"; }
    else if(b.location){ p.kind = "location"; }
    else if(b.app !== undefined){ p.kind = "app"; p.target = String(b.app); }
    else if(b.inline){ p.kind = "inline"; p.target = b.inline; }
    else if(b.alert){ p.kind = "alert"; p.target = b.alert; }
    else if(b.copy){ p.kind = "copy"; p.target = b.copy; }
    else if(b.share){ p.kind = "share"; p.target = typeof b.share === "string" ? b.share : ""; }
    else if(b.url){ p.kind = (String(b.url).startsWith("@") ? "channel" : "url"); p.target = b.url; }
    if(b.when) p.when = STClone(b.when);
    if(b.kb === "reply") p.kb = "reply";
    if(b.join) p.gate = {channels: STClone(b.join.channels || [])};
    if(b.do) p.ops = STClone(b.do);
    return p;
  },
  v1TriggerToBinding(t, i){
    return {
      id: "bd_" + (i + 1), kind: "word", event: "tg.message.text",
      match: {on: t.on || "contains", words: STClone(t.words || [])},
      workflow: "wf_main", priority: 50, cooldown: t.cooldown || 0, enabled: true,
      reply: t.reply || "", do: STClone(t.do || []), filter: t.when ? STClone(t.when) : null,
      extras: {to: t.to || null, board: t.board ? STClone(t.board) : null, ttl: t.ttl || null, delete: !!t.delete},
    };
  },

  /* چیدمان خودکار برای پروژه‌های واردشده (ستونی با شاخه‌ها) */
  autoLayout(doc){
    const view = {nodes: {}, cam: null, groups: []};
    const wf = doc.workflows[0];
    const cols = new Map();
    const visit = (id, depth, seen) => {
      if(!id || !wf.nodes[id] || (seen && seen.has(id))) return;
      seen = seen || new Set(); seen.add(id);
      const d = Math.min(depth, 6);
      if(!cols.has(d)) cols.set(d, []);
      cols.get(d).push(id);
      const n = wf.nodes[id];
      (n.outputs || []).forEach(p => { if(p.goto) visit(p.goto, d + 1, new Set(seen)); if(p.pay && p.pay.goto) visit(p.pay.goto, d + 1, new Set(seen)); });
      if(n.next) visit(n.next, d + 1, new Set(seen));
    };
    const rt = doc.bot.runtime;
    visit(rt.start || wf.entry, 0);
    for(const id of Object.keys(wf.nodes)) if(!Object.values(view.nodes).length || ![...cols.values()].flat().includes(id)) visit(id, 0);
    /* ردیف‌های بدون ستون را به آخرین ستون بچسبان */
    const placed = new Set([...cols.values()].flat());
    const rest = Object.keys(wf.nodes).filter(id => !placed.has(id));
    if(rest.length) cols.set(0, (cols.get(0) || []).concat(rest));
    const X0 = 80, Y0 = 60, DX = 300, DY = 170;
    for(const [d, ids] of [...cols.entries()].sort((a, b) => a[0] - b[0])){
      ids.forEach((id, i) => { view.nodes[id] = {x: X0 + d * DX, y: Y0 + i * DY}; });
    }
    return view;
  },
};

/* مدل: اجرای اعتبارسنجی پس از هر تغییر */
STModel.validate = function(){
  this._issues = (this.doc && this.doc.workflows && this.doc.workflows.length) ? STValidate.run(this.doc, this.wfId) : [];
  return this._issues;
};
STModel.issues = function(){ return this._issues || (this._issues = ((this.doc && this.doc.workflows && this.doc.workflows.length) ? STValidate.run(this.doc, this.wfId) : [])); };
