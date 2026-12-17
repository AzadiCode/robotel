/* ═══════════════════════════════════════════════════════════════════
   canvas.js — بوم بصری پیشرفته (حالت پیشرفته)
   جابه‌جایی نودها، اتصال ورودی/خروجی با کشیدن سیم، شاخه‌های شرطی،
   بزرگ‌نمایی و حرکت روی بوم (ماوس + لمس)، انتخاب چندگانه (کشویی و Shift)،
   کپی/جای‌گذاری، گروه‌بندی بصری، نمایش خطا روی نود، رهاکردن اجزای پالت.
═══════════════════════════════════════════════════════════════════ */
"use strict";

const STCanvas = {
  root: null, world: null, svg: null, ctx: null,
  cam: {x: 60, y: 40, z: 1},
  sel: new Set(), selWire: null,
  runStates: {},        /* debug: id → run|done|error|waiting */
  curNode: null,
  _drag: null, _connect: null, _pan: null, _pinch: null, _band: null,
  _clipboard: null,
  GRID: 8,

  init(root, ctx){
    this.root = root; this.ctx = ctx;
    root.innerHTML = "";
    this.world = document.createElement("div");
    this.world.className = "st-world";
    this.svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    this.svg.classList.add("st-wires");
    const defs = document.createElementNS("http://www.w3.org/2000/svg", "defs");
    defs.innerHTML = '<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="currentColor"/></marker>';
    this.svg.appendChild(defs);
    this.world.appendChild(this.svg);
    root.appendChild(this.world);

    /* لایه‌های کنترل */
    this.ctlBox = document.createElement("div");
    this.ctlBox.className = "zoomctl";
    const mkBtn = (icon, title, fn) => {
      const b = document.createElement("button");
      b.innerHTML = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">' + STIC[icon] + "</svg>";
      b.title = title; b.setAttribute("aria-label", title);
      b.onclick = fn;
      return b;
    };
    this.zLabel = document.createElement("div");
    this.zLabel.className = "zl";
    this.ctlBox.appendChild(mkBtn("zin", "بزرگ‌نمایی", () => this.zoomBy(1.2)));
    this.ctlBox.appendChild(this.zLabel);
    this.ctlBox.appendChild(mkBtn("zout", "کوچک‌نمایی", () => this.zoomBy(1 / 1.2)));
    this.ctlBox.appendChild(mkBtn("fit", "نمایش کل نقشه", () => this.fit()));
    this.ctlBox.appendChild(mkBtn("layers", "چیدمان خودکار (مرتب‌سازی ستونی)", () => this.autoLayout()));
    root.appendChild(this.ctlBox);
    /* جستجوی نود — نوار مستقل زیر کنترل‌های بزرگ‌نمایی */
    this.searchBox = document.createElement("div");
    this.searchBox.className = "cv-search";
    this.searchBox.innerHTML = '<input type="search" placeholder="جستجوی کارت…" aria-label="جستجوی کارت">';
    const sIn = this.searchBox.querySelector("input");
    sIn.addEventListener("input", () => this.searchNodes(sIn.value));
    sIn.addEventListener("keydown", e => {
      if(e.key === "Enter"){
        const first = this._searchHits && this._searchHits[0];
        if(first){ this.ctx.select([first]); this.focusNode(first); }
        e.preventDefault();
      }
      if(e.key === "Escape"){ sIn.value = ""; this.searchNodes(""); sIn.blur(); e.stopPropagation(); }
    });
    root.appendChild(this.searchBox);

    this.hint = document.createElement("div");
    this.hint.className = "canvas-hint";
    this.hint.textContent = "کشیدن پس‌زمینه: حرکت · چرخ ماوس: بزرگ‌نمایی · Ctrl+کشیدن: انتخاب گروهی";
    root.appendChild(this.hint);

    this.emptyBox = document.createElement("div");
    this.emptyBox.className = "st-canvas-empty";
    this.emptyBox.innerHTML = '<div class="in"><h2>بوم خالی است</h2><p>از پالت سمت راست یک جزء را بکشید و اینجا رها کنید؛ یا در «حالت ساده» با چند کلیک جریان بسازید.</p></div>';
    root.appendChild(this.emptyBox);

    this.bindEvents();
    this.applyCam();
  },

  /* ─────────── رویدادها ─────────── */
  bindEvents(){
    const r = this.root;
    r.addEventListener("pointerdown", e => this.onDown(e));
    window.addEventListener("pointermove", e => this.onMove(e));
    window.addEventListener("pointerup", e => this.onUp(e));
    r.addEventListener("wheel", e => {
      e.preventDefault();
      const f = e.deltaY < 0 ? 1.12 : 1 / 1.12;
      this.zoomAt(e.clientX, e.clientY, f);
    }, {passive: false});
    r.addEventListener("keydown", e => this.onKey(e));
    /* رها کردن از پالت */
    r.addEventListener("dragover", e => { e.preventDefault(); r.classList.add("connecting"); });
    r.addEventListener("dragleave", () => r.classList.remove("connecting"));
    r.addEventListener("drop", e => {
      e.preventDefault(); r.classList.remove("connecting");
      const kind = e.dataTransfer.getData("text/pal-kind");
      if(!kind) return;
      const p = this.toWorld(e.clientX, e.clientY);
      this.ctx.onPaletteDrop(kind, e.dataTransfer.getData("text/pal-data"), p);
    });
    /* لمس دواندی برای بزرگ‌نمایی */
    r.addEventListener("touchstart", e => {
      if(e.touches.length === 2){
        this._pinch = {d: this.tDist(e), z: this.cam.z,
          cx: (e.touches[0].clientX + e.touches[1].clientX) / 2,
          cy: (e.touches[0].clientY + e.touches[1].clientY) / 2};
      }
    }, {passive: true});
    r.addEventListener("touchmove", e => {
      if(this._pinch && e.touches.length === 2){
        e.preventDefault();
        const f = this.tDist(e) / this._pinch.d;
        this.setZoom(this._pinch.z * f, this._pinch.cx, this._pinch.cy);
      }
    }, {passive: false});
    r.addEventListener("touchend", () => { this._pinch = null; });
  },
  tDist(e){
    const a = e.touches[0], b = e.touches[1];
    return Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
  },

  onDown(e){
    if(e.button !== 0 && e.pointerType === "mouse") return;
    const portEl = e.target.closest(".p-dot");
    const pinEl = e.target.closest(".n-pin");
    const nodeEl = e.target.closest(".node");
    const r = this.root.getBoundingClientRect();

    if(portEl){
      const node = nodeEl && nodeEl.dataset.id;
      const port = portEl.closest(".port").dataset.port;
      this._connect = {from: node, port, x: e.clientX, y: e.clientY};
      this.root.classList.add("connecting");
      this.drawTemp(e.clientX - r.left, e.clientY - r.top);
      e.preventDefault();
      return;
    }
    if(pinEl && nodeEl){
      /* از ورودی هم می‌شود سیم را شروع کرد (برای تغییر مقصد) */
      const id = nodeEl.dataset.id;
      const edge = STModel.edges().find(ed => ed.to === id);
      if(edge){ this._connect = {from: edge.from, port: edge.port, x: e.clientX, y: e.clientY, reroute: true}; this.root.classList.add("connecting"); }
      e.preventDefault();
      return;
    }
    if(nodeEl){
      const id = nodeEl.dataset.id;
      if(e.shiftKey || e.ctrlKey || e.metaKey){
        if(this.sel.has(id)) this.sel.delete(id); else this.sel.add(id);
      } else if(!this.sel.has(id)){
        this.sel = new Set([id]);
      }
      this.selWire = null;
      this.ctx.onSelect([...this.sel]);
      /* شروع کشیدن */
      const pos = this.posOf(id);
      this._drag = {start: {x: e.clientX, y: e.clientY}, orig: {}, moved: false,
        orig: {}};
      [...this.sel].forEach(nid => { this._drag.orig[nid] = Object.assign({x: 40, y: 40}, this.posOf(nid)); });
      nodeEl.classList.add("dragging");
      e.preventDefault();
      return;
    }
    /* پس‌زمینه */
    const wireHit = e.target.closest("path.hit");
    if(wireHit){
      this.selWire = wireHit.dataset.key;
      this.sel.clear();
      this.ctx.onSelect([]);
      this.renderWires();
      return;
    }
    this.selWire = null;
    if(e.ctrlKey || e.metaKey || e.shiftKey){
      /* انتخاب کشویی */
      this._band = {x0: e.clientX - r.left, y0: e.clientY - r.top, x1: 0, y1: 0};
      this.bandBox = document.createElement("div");
      this.bandBox.className = "st-selbox";
      this.root.appendChild(this.bandBox);
      e.preventDefault();
      return;
    }
    this._pan = {x: e.clientX, y: e.clientY, cx: this.cam.x, cy: this.cam.y};
    this.root.classList.add("panning");
    if(!e.shiftKey){ this.sel.clear(); this.ctx.onSelect([]); }
  },

  onMove(e){
    const r = this.root.getBoundingClientRect();
    if(this._connect){
      this._connect.x = e.clientX; this._connect.y = e.clientY;
      this.drawTemp(e.clientX - r.left, e.clientY - r.top);
      /* برجسته‌سازی نود مقصد */
      this.world.querySelectorAll(".node").forEach(n => n.classList.toggle("hot", !!e.target.closest && e.target.closest(".node") === n));
      return;
    }
    if(this._drag){
      const dx = (e.clientX - this._drag.start.x) / this.cam.z;
      const dy = (e.clientY - this._drag.start.y) / this.cam.z;
      if(Math.abs(dx) + Math.abs(dy) > 3) this._drag.moved = true;
      [...this.sel].forEach(id => {
        const o = this._drag.orig[id];
        this.setPos(id, Math.round((o.x + dx) / this.GRID) * this.GRID, Math.round((o.y + dy) / this.GRID) * this.GRID);
      });
      this.renderNodePositions();
      this.renderWires();
      return;
    }
    if(this._band && this.bandBox){
      this._band.x1 = e.clientX - r.left; this._band.y1 = e.clientY - r.top;
      const x = Math.min(this._band.x0, this._band.x1), y = Math.min(this._band.y0, this._band.y1);
      this.bandBox.style.cssText = "left:" + x + "px;top:" + y + "px;width:" + Math.abs(this._band.x1 - this._band.x0) + "px;height:" + Math.abs(this._band.y1 - this._band.y0) + "px";
      return;
    }
    if(this._pan){
      this.cam.x = this._pan.cx + (e.clientX - this._pan.x);
      this.cam.y = this._pan.cy + (e.clientY - this._pan.y);
      this.applyCam();
    }
  },

  onUp(e){
    const r = this.root.getBoundingClientRect();
    if(this._connect){
      this.root.classList.remove("connecting");
      this.svg.querySelector(".temp") && this.svg.querySelector(".temp").remove();
      const nodeEl = e.target.closest && e.target.closest(".node");
      const from = STModel.node(this._connect.from);
      if(nodeEl && from){
        const target = nodeEl.dataset.id;
        const portId = this._connect.port;
        const isNext = portId === "__next";
        const p = isNext ? null : (from.outputs || []).find(x => x.id === portId);
        const valid = isNext ? true : !!(p && (p.mode === "auto" ? p.when : p.label !== undefined));
        if(!valid){
          this.ctx.toast("این خروجی هنوز تنظیم نیست؛ اول شرط یا برچسبش را کامل کن", "err");
        } else if(target === this._connect.from && !isNext && p && p.mode === "user" && p.kind === "goto"){
          this.ctx.toast("اتصال به خودِ نود بی‌معناست", "err");
        } else {
          if(p && p.kind === "pay" && !isNext){
            /* پرداخت: مقصد = مسیر پس از پرداخت */
            const pay = Object.assign({}, p.pay || {}, {goto: target});
            STModel.updatePort(this._connect.from, portId, {pay});
          } else {
            STModel.connect(this._connect.from, portId, target);
          }
        }
      }
      this.world.querySelectorAll(".node.hot").forEach(n => n.classList.remove("hot"));
      this._connect = null;
      return;
    }
    if(this._drag){
      if(this._drag.moved){
        const moves = [...this.sel].map(id => ({id, x: this.posOf(id).x, y: this.posOf(id).y}));
        /* ثبت فرمان جابه‌جایی (undo) — موقعیت‌ها هم‌اکنون اعمال شده‌اند؛ فرمان معکوس می‌سازیم */
        const before = this._drag.orig;
        const doc = STModel.doc;
        const after = {};
        moves.forEach(m => after[m.id] = {x: m.x, y: m.y});
        STModel.undoStack.push({
          label: "جابه‌جایی",
          redo(){ Object.entries(after).forEach(([id, p]) => doc.view.nodes[id] = STClone(p)); },
          undo(){ Object.entries(before).forEach(([id, p]) => doc.view.nodes[id] = STClone(p)); },
        });
        STModel.redoStack = [];
        STModel.touch();
      }
      this._drag = null;
      return;
    }
    if(this._band && this.bandBox){
      const b = this._band;
      const w0 = this.toWorld(b.x0 + r.left, b.y0 + r.top), w1 = this.toWorld(b.x1 + r.left, b.y1 + r.top);
      const x0 = Math.min(w0.x, w1.x), x1 = Math.max(w0.x, w1.x), y0 = Math.min(w0.y, w1.y), y1 = Math.max(w0.y, w1.y);
      this.sel.clear();
      Object.keys(STModel.nodes).forEach(id => {
        const p = this.posOf(id);
        if(p.x >= x0 - 40 && p.x <= x1 + 40 && p.y >= y0 - 20 && p.y <= y1 + 20) this.sel.add(id);
      });
      this.bandBox.remove(); this.bandBox = null; this._band = null;
      this.ctx.onSelect([...this.sel]);
      this.renderSel();
      return;
    }
    if(this._pan){ this._pan = null; this.root.classList.remove("panning"); this.ctx.saveCam(this.cam); }
  },

  onKey(e){
    const mod = e.ctrlKey || e.metaKey;
    if(mod && e.key.toLowerCase() === "z" && !e.shiftKey){ e.preventDefault(); this.ctx.app.undo(); return; }
    if(mod && (e.key.toLowerCase() === "y" || (e.key.toLowerCase() === "z" && e.shiftKey))){ e.preventDefault(); this.ctx.app.redo(); return; }
    if(mod && e.key.toLowerCase() === "c"){ this.copySel(); return; }
    if(mod && e.key.toLowerCase() === "v"){ this.paste(); return; }
    if(mod && e.key.toLowerCase() === "a"){ e.preventDefault(); this.sel = new Set(Object.keys(STModel.nodes)); this.ctx.onSelect([...this.sel]); this.renderSel(); return; }
    if(e.key === "Delete" || e.key === "Backspace"){
      e.preventDefault();
      if(this.selWire){
        const [from, port] = this.selWire.split("::");
        STModel.disconnect(from, port);
        this.selWire = null;
        return;
      }
      if(this.sel.size){ this.ctx.app.deleteNodes([...this.sel]); return; }
    }
    if(e.key === "Escape"){ this.sel.clear(); this.selWire = null; this.ctx.onSelect([]); this.renderSel(); this.renderWires(); }
    if(e.key.startsWith("Arrow") && this.sel.size){
      e.preventDefault();
      const d = this.GRID * (e.shiftKey ? 3 : 1);
      const moves = [...this.sel].map(id => {
        const p = this.posOf(id);
        const np = {id, x: p.x + (e.key === "ArrowLeft" ? -d : e.key === "ArrowRight" ? d : 0), y: p.y + (e.key === "ArrowUp" ? -d : e.key === "ArrowDown" ? d : 0)};
        return np;
      });
      STModel.moveNodes(moves);
      this.renderNodePositions(); this.renderWires();
    }
  },

  /* ─────────── کپی/جای‌گذاری ─────────── */
  copySel(){
    if(!this.sel.size) return;
    const nodes = {};
    const pos = {};
    [...this.sel].forEach(id => { nodes[id] = STClone(STModel.node(id)); pos[id] = this.posOf(id); });
    this._clipboard = {nodes, pos};
    this.ctx.toast(this.sel.size + " نود کپی شد", "ok");
  },
  paste(){
    if(!this._clipboard || !Object.keys(this._clipboard.nodes).length) return;
    const ids = STModel.pasteNodes(this._clipboard);
    this.sel = new Set(ids);
    this.ctx.onSelect(ids);
    this.render();
  },

  /* ─────────── دوربین ─────────── */
  applyCam(){
    this.world.style.transform = "translate(" + this.cam.x + "px," + this.cam.y + "px) scale(" + this.cam.z + ")";
    this.root.style.setProperty("--tx", this.cam.x + "px");
    this.root.style.setProperty("--ty", this.cam.y + "px");
    this.root.style.setProperty("--tz", this.cam.z);
    this.zLabel.textContent = Math.round(this.cam.z * 100) + "%";
  },
  setZoom(z, cx, cy){
    z = Math.min(2, Math.max(0.16, z));
    const r = this.root.getBoundingClientRect();
    cx = cx === undefined ? r.width / 2 : cx - r.left;
    cy = cy === undefined ? r.height / 2 : cy - r.top;
    const k = z / this.cam.z;
    this.cam.x = cx - (cx - this.cam.x) * k;
    this.cam.y = cy - (cy - this.cam.y) * k;
    this.cam.z = z;
    this.applyCam();
  },
  zoomBy(f){ this.setZoom(this.cam.z * f); },
  zoomAt(cx, cy, f){ this.setZoom(this.cam.z * f, cx, cy); },
  toWorld(clientX, clientY){
    const r = this.root.getBoundingClientRect();
    return {x: (clientX - r.left - this.cam.x) / this.cam.z, y: (clientY - r.top - this.cam.y) / this.cam.z};
  },
  posOf(id){ return Object.assign({x: 60, y: 60}, (STModel.doc.view.nodes || {})[id]); },
  setPos(id, x, y){ STModel.doc.view.nodes[id] = {x, y}; },
  fit(){
    const ids = Object.keys(STModel.nodes);
    if(!ids.length) return;
    let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    ids.forEach(id => {
      const p = this.posOf(id), el = this.world.querySelector('.node[data-id="' + id + '"]');
      const w = el ? el.offsetWidth : 230, h = el ? el.offsetHeight : 100;
      x0 = Math.min(x0, p.x); y0 = Math.min(y0, p.y);
      x1 = Math.max(x1, p.x + w); y1 = Math.max(y1, p.y + h);
    });
    const r = this.root.getBoundingClientRect();
    const z = Math.min(1.2, Math.max(0.16, Math.min((r.width - 80) / (x1 - x0), (r.height - 80) / (y1 - y0))));
    this.cam.z = z;
    this.cam.x = (r.width - (x1 - x0) * z) / 2 - x0 * z + 20;
    this.cam.y = (r.height - (y1 - y0) * z) / 2 - y0 * z + 20;
    this.applyCam();
    this.ctx.saveCam(this.cam);
  },
  loadCam(cam){ if(cam && typeof cam.z === "number"){ this.cam = {x: cam.x || 0, y: cam.y || 0, z: Math.min(1.5, Math.max(0.16, cam.z))}; this.applyCam(); } },

  /* ─────────── جستجوی نود: برجسته‌سازی + پرش با Enter ─────────── */
  searchNodes(q){
    q = String(q || "").trim().toLowerCase();
    this._searchHits = [];
    if(!this.world) return;
    const hits = new Set();
    if(q){
      for(const [id, n] of Object.entries(STModel.nodes)){
        const T = STReg.type(n.type) || {};
        const hay = ((n.title || "") + " " + id + " " + (T.title || "") + " " + (n.settings && (n.settings.text || n.settings.ai_prompt || "") || "")).toLowerCase();
        if(hay.includes(q)){ hits.add(id); this._searchHits.push(id); }
      }
    }
    this.world.querySelectorAll(".node").forEach(el => el.classList.toggle("hit", hits.has(el.dataset.id)));
  },

  /* ─────────── پرش و مرکزکردن یک نود ─────────── */
  focusNode(id){
    const p = this.posOf(id); if(!p) return;
    const el = this.world.querySelector('.node[data-id="' + id + '"]');
    const r = this.root.getBoundingClientRect();
    const w = el ? el.offsetWidth : 230, h = el ? el.offsetHeight : 110;
    this.cam.z = Math.max(this.cam.z, .8);
    this.cam.x = r.width / 2 - (p.x + w / 2) * this.cam.z;
    this.cam.y = r.height / 2 - (p.y + h / 2) * this.cam.z;
    this.applyCam();
    this.ctx.saveCam(this.cam);
    if(el){ el.classList.add("hit"); setTimeout(() => el.classList.remove("hit"), 1600); }
  },

  /* ─────────── چیدمان خودکار ستونی (منتقل از استودیو قدیمی) ─────────── */
  autoLayout(){
    const doc = STModel.doc, wf = STModel.wf;
    if(!wf || !Object.keys(wf.nodes).length) return;
    const rt = doc.bot.runtime;
    const cols = new Map();
    const visit = (id, depth, seen) => {
      if(!id || !wf.nodes[id] || (seen && seen.has(id)) || depth > 8) return;
      seen = seen || new Set(); seen.add(id);
      const d = Math.min(depth, 8);
      if(!cols.has(d)) cols.set(d, []);
      if(!cols.get(d).includes(id)) cols.get(d).push(id);
      const n = wf.nodes[id];
      (n.outputs || []).forEach(p => { const to = STModel._portTarget(p); if(to) visit(to, d + 1, new Set(seen)); });
      if(n.next) visit(n.next, d + 1, new Set(seen));
    };
    if(wf.id === "wf_main" || doc.workflows.length === 1){
      visit(rt.start || wf.entry, 0);
      if(rt.fallback) visit(rt.fallback, 0);
      Object.values(rt.commands || {}).forEach(x => visit(x, 0));
    } else {
      visit(wf.entry, 0);
    }
    /* نودهای بی‌راه: به ستون آخر */
    const placed = new Set([...cols.values()].flat());
    const rest = Object.keys(wf.nodes).filter(id => !placed.has(id));
    if(rest.length) cols.set((Math.max(-1, ...cols.keys()) + 1), rest);
    const X0 = 80, Y0 = 60, DX = 320, DY = 190;
    const moves = [];
    for(const [d, ids] of [...cols.entries()].sort((a, b) => a[0] - b[0])){
      ids.forEach((id, i) => moves.push({id, x: X0 + d * DX, y: Y0 + i * DY}));
    }
    if(!moves.length) return;
    const before = {};
    moves.forEach(m => before[m.id] = Object.assign({}, this.posOf(m.id)));
    STModel.push({
      label: "چیدمان خودکار",
      redo(){ moves.forEach(m => { doc.view.nodes[m.id] = {x: m.x, y: m.y}; }); },
      undo(){ moves.forEach(m => { doc.view.nodes[m.id] = STClone(before[m.id]); }); },
    });
    this.render();
    setTimeout(() => this.fit(), 30);
  },

  /* ─────────── رندر ─────────── */
  render(){
    if(!this.world) return;
    const nodes = STModel.nodes;
    /* گروه‌ها */
    this.world.querySelectorAll(".st-group").forEach(g => g.remove());
    (STModel.doc.view && STModel.doc.view.groups || []).forEach(g => {
      const members = (g.nodes || []).filter(id => nodes[id]);
      if(members.length < 1) return;
      let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
      members.forEach(id => {
        const p = this.posOf(id), el = this.world.querySelector('.node[data-id="' + id + '"]');
        const w = el ? el.offsetWidth : 230, h = el ? el.offsetHeight : 100;
        x0 = Math.min(x0, p.x - 16); y0 = Math.min(y0, p.y - 26);
        x1 = Math.max(x1, p.x + w + 16); y1 = Math.max(y1, p.y + h + 16);
      });
      const d = document.createElement("div");
      d.className = "st-group";
      d.style.cssText = "left:" + x0 + "px;top:" + y0 + "px;width:" + (x1 - x0) + "px;height:" + (y1 - y0) + "px";
      d.innerHTML = '<span class="g-lb">' + STForms.esc(g.label) + "</span>";
      this.world.insertBefore(d, this.world.firstChild);
    });

    /* نودها */
    const existing = new Map();
    this.world.querySelectorAll(".node").forEach(n => existing.set(n.dataset.id, n));
    let idx = 0, autoY = 40;
    for(const [id, n] of Object.entries(nodes)){
      let el = existing.get(id);
      if(!STModel.doc.view.nodes[id]){
        const used = Object.values(STModel.doc.view.nodes);
        this.setPos(id, 60 + (idx % 4) * 300, 40 + Math.floor(idx / 4) * 190 + (used.length ? 0 : 0));
      }
      if(!el){
        el = document.createElement("div");
        el.dataset.id = id;
        this.world.appendChild(el);
        existing.set(id, el);
        this.bindNodeEl(el);
      }
      this.renderNodeContent(el, n);
      idx++;
    }
    existing.forEach((el, id) => { if(!nodes[id]){ el.remove(); existing.delete(id); } });
    this.renderNodePositions();
    this.renderWires();
    this.renderSel();
    this.emptyBox.style.display = Object.keys(nodes).length ? "none" : "grid";
  },

  bindNodeEl(el){
    el.addEventListener("dblclick", e => {
      const id = el.dataset.id;
      this.ctx.onOpenNode(id);
      e.preventDefault();
    });
  },

  renderNodeContent(el, n){
    const T = STReg.type(n.type) || {};
    const st = (n.valid && n.valid.status) || "ok";
    el.className = "node" + (n.frame ? " fr-" + n.frame : "");
    el.dataset.st = st;
    if(this.runStates[n.id]) el.dataset.run = this.runStates[n.id];
    else delete el.dataset.run;
    if(this.curNode === n.id) el.classList.add("cur");
    const portsHtml = [];
    (n.outputs || []).forEach(p => {
      if(p.mode === "user"){
        const to = p.kind === "pay" ? (p.pay && p.pay.goto) : p.target;
        const kd = {goto:"برو به بخش", url:"لینک", alert:"پاپ‌آپ", pay:"پرداخت ستاره‌ای", app:"مینی‌اپ", copy:"کپی", share:"هم‌رسانی", contact:"شماره تماس", location:"موقعیت", inline:"اینلاین", channel:"کانال"}[p.kind] || "";
        portsHtml.push('<div class="port' + (to || p.kind !== "goto" ? "" : " err") + '" data-port="' + STForms.esc(p.id) + '" data-k="user" title="بکش و به نود دیگری وصل کن"><span class="p-lb">' + (p.kind === "pay" ? "⭑ " : "") + STForms.esc(p.label || "دکمه") + '</span><span class="p-gate">' + STForms.esc(kd) + '</span><span class="p-dot"></span></div>');
      } else if(p.kind === "body"){
        portsHtml.push('<div class="port" data-port="' + STForms.esc(p.id) + '" data-k="next" title="بدنهٔ حلقه"><span class="p-lb">بدنهٔ حلقه</span><span class="p-dot"></span></div>');
      } else {
        portsHtml.push('<div class="port' + (p.goto ? "" : " err") + '" data-port="' + STForms.esc(p.id) + '" data-k="auto" title="' + STForms.esc(STReg.condText(p.when)) + '"><span class="p-lb">' + STForms.esc(STReg.condText(p.when)) + '</span><span class="p-dot"></span></div>');
      }
    });
    if(T.ports && T.ports.next && n.next !== null && n.next !== undefined)
      portsHtml.push('<div class="port" data-port="__next" data-k="next" title="' + STForms.esc(STModel.nextLabel(n)) + '"><span class="p-lb">' + STForms.esc(STModel.nextLabel(n)) + '</span><span class="p-dot"></span></div>');
    else if(T.ports && T.ports.next)
      portsHtml.push('<div class="port addport" data-port="__next" data-k="next">خروجی «' + STForms.esc(T.ports.next) + '» را وصل کنید</div>');

    el.innerHTML =
      '<div class="n-head"><span class="n-ic" style="background:' + (T.color || "#4da3ff") + '">' + STForms.ic(T.icon || "box", 13) + '</span>' +
      '<span class="n-t"><b>' + STForms.esc(n.title || T.title || n.id) + "</b><small>" + STForms.esc(T.title || "") + " · " + n.id + "</small></span>" +
      '<span class="n-badge" data-st="' + st + '" title="' + (n.valid && n.valid.issues.length ? STForms.esc(n.valid.issues[0].msg) : "بدون مشکل") + '"></span></div>' +
      '<span class="n-pin" title="ورودی"></span>' +
      '<div class="n-body">' + (STForms.previewOf(n) || '<span style="opacity:.55">' + STForms.esc((n.settings && n.settings.ai_prompt) || (n.on_entry && n.on_entry.length ? n.on_entry.map(o => (ST_OPS[o.op] || {}).fa).join(" + ") : "…")) + "</span>") + "</div>" +
      (portsHtml.length ? '<div class="n-ports">' + portsHtml.join("") + "</div>" : "");
  },

  renderNodePositions(){
    this.world.querySelectorAll(".node").forEach(el => {
      const p = this.posOf(el.dataset.id);
      el.style.left = p.x + "px";
      el.style.top = p.y + "px";
    });
  },
  renderSel(){
    this.world.querySelectorAll(".node").forEach(el => el.classList.toggle("sel", this.sel.has(el.dataset.id)));
  },
  select(ids){
    this.sel = new Set(ids.filter(id => STModel.nodes[id]));
    this.selWire = null;
    this.renderSel();
    this.renderWires();
  },

  /* ─────────── سیم‌ها ─────────── */
  portAnchor(nodeId, portId){
    const el = this.world.querySelector('.node[data-id="' + nodeId + '"]');
    if(!el) return null;
    const p = this.posOf(nodeId);
    if(portId === "__next" || portId === "body"){
      const row = el.querySelector('.port[data-port="__next"], .port[data-port="body"]');
      if(!row) return null;
      return {x: p.x + row.offsetLeft + 8, y: p.y + row.offsetTop + row.offsetHeight / 2};
    }
    const row = el.querySelector('.port[data-port="' + portId + '"]');
    if(!row) return null;
    return {x: p.x + row.offsetLeft + 8, y: p.y + row.offsetTop + row.offsetHeight / 2};
  },
  inAnchor(nodeId){
    const el = this.world.querySelector('.node[data-id="' + nodeId + '"]');
    if(!el) return null;
    const p = this.posOf(nodeId);
    return {x: p.x + el.offsetWidth - 6, y: p.y + 40};
  },
  renderWires(){
    if(!this.svg) return;
    this.svg.querySelectorAll("path:not(.temp)").forEach(p => p.remove());
    /* مرکر رنگی */
    const edges = STModel.edges();
    const bad = new Set();
    STModel.issues().forEach(i => { if(i.code === "NODE.DANGLING_TARGET" && i.node) bad.add(i.node); });
    edges.forEach(ed => {
      const a = this.portAnchor(ed.from, ed.port);
      const b = this.inAnchor(ed.to);
      if(!a || !b) return;
      const isSel = this.selWire === ed.from + "::" + ed.port;
      const isErr = bad.has(ed.from) || !STModel.nodes[ed.to];
      const d = this.bezier(a, b);
      const hit = document.createElementNS("http://www.w3.org/2000/svg", "path");
      hit.setAttribute("d", d);
      hit.setAttribute("class", "hit");
      hit.dataset.key = ed.from + "::" + ed.port;
      const vis = document.createElementNS("http://www.w3.org/2000/svg", "path");
      vis.setAttribute("d", d);
      vis.setAttribute("class", (isSel ? "sel " : "") + (isErr ? "err" : ""));
      vis.setAttribute("marker-end", "url(#arrow)");
      if(ed.mode === "user") vis.setAttribute("stroke-dasharray", "0"); /* دکمه‌ها صاف */
      else if(ed.mode === "auto") vis.setAttribute("stroke-dasharray", "7 5");
      else if(ed.mode === "next") vis.setAttribute("stroke-dasharray", "2 4");
      this.svg.appendChild(hit);
      this.svg.appendChild(vis);
    });
  },
  bezier(a, b){
    const dx = Math.max(30, Math.abs(b.x - a.x) * 0.45);
    return "M" + a.x + " " + a.y + " C" + (a.x - dx) + " " + a.y + " " + (b.x + dx) + " " + b.y + " " + b.x + " " + b.y;
  },
  drawTemp(px, py){
    let t = this.svg.querySelector(".temp");
    if(!t){
      t = document.createElementNS("http://www.w3.org/2000/svg", "path");
      t.setAttribute("class", "temp");
      t.setAttribute("stroke", "var(--wire-sel)");
      t.setAttribute("stroke-width", "2");
      t.setAttribute("fill", "none");
      t.setAttribute("stroke-dasharray", "6 4");
      this.svg.appendChild(t);
    }
    const w = this.toWorldTemp(px, py);
    const a = this.portAnchor(this._connect.from, this._connect.port) || {x: w.x, y: w.y};
    t.setAttribute("d", this.bezier(a, w));
  },
  toWorldTemp(px, py){
    return {x: (px - this.cam.x) / this.cam.z, y: (py - this.cam.y) / this.cam.z};
  },

  /* حالت اجرا (خطایابی) */
  setRunState(id, state){ if(state) this.runStates[id] = state; else delete this.runStates[id]; this.render(); },
  setCur(id){ this.curNode = id; this.render(); },
  clearRun(){ this.runStates = {}; this.curNode = null; this.render(); },
};
