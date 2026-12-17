/* ═══════════════════════════════════════════════════════════════════
   app.js — پوستهٔ استودیو (فاز ۳)
   سه حالت در یک محیط: ساده / بصری پیشرفته / توسعه و خطایابی.
   نوار بالا (نام، وضعیت ذخیره، انتشار) + پالت (رجیستری) + بوم/فهرست +
   اینسپکتور (فرم Schema) + نوار پایین (خطاها و اجرای آزمایشی).
   قاعده: هیچ منطق اجرایی موازی — همهٔ تغییرات به مدل پروژه (PDM 2)
   تبدیل و برای ذخیره به کانفیگ v1 ترجمه می‌شود.
═══════════════════════════════════════════════════════════════════ */
"use strict";

const STApp = {
  root: null, mode: "visual", sel: [],
  botId: null, live: false,
  _saveT: null, _dirty: false, _saved: true,
  run: null,           /* اجرای آزمایشی جاری */
  runTimer: null,

  /* ═══════════ راه‌اندازی ═══════════ */
  async boot(root){
    this.root = root;
    this.top = root.querySelector("#stTop");
    this.palette = root.querySelector("#stPalette");
    this.main = root.querySelector("#stMain");
    this.canvasWrap = root.querySelector("#stCanvasWrap");
    this.canvasEl = root.querySelector("#stCanvas");
    this.simpleEl = root.querySelector("#stSimple");
    this.inspector = root.querySelector("#stInspector");
    this.consoleEl = root.querySelector("#stConsole");
    this.toastEl = root.querySelector("#stToast");
    this.scrim = root.querySelector("#stScrim");

    /* تم */
    const savedTheme = localStorage.getItem("azadi.studio2.theme");
    const tgTheme = window.Telegram && window.Telegram.WebApp && window.Telegram.WebApp.colorScheme;
    document.documentElement.dataset.theme = savedTheme || (tgTheme === "light" ? "light" : "dark");

    await STReg.load();
    this.live = STReg.live;
    this.botId = new URLSearchParams(location.search).get("bot");

    STCanvas.init(this.canvasEl, {
      app: this,
      onSelect: ids => this.select(ids),
      onOpenNode: id => { this.select([id]); this.openInspector(); },
      onPaletteDrop: (kind, data, pos) => this.onPaletteDrop(kind, data, pos),
      toast: (m, k) => this.toast(m, k),
      saveCam: cam => { if(STModel.doc){ STModel.doc.view.cam = {x: cam.x, y: cam.y, z: cam.z}; this.markDraft(); } },
    });

    this.renderTop();
    this.renderPalette();
    this.renderConsole();

    /* بارگذاری پروژه */
    let doc = null;
    if(this.botId && this.live){
      doc = await this.loadFromServer(this.botId);
    }
    if(!doc){
      const draft = this.readDraft();
      if(draft){ doc = draft; this.toast("پیش‌نویس ذخیره‌شده بازیابی شد", "ok"); }
    }
    if(!doc) doc = STModel.blank("ربات تازه");
    STModel.load(doc);
    if(doc.view && doc.view.cam) STCanvas.loadCam(doc.view.cam);
    else if(Object.keys(doc.workflows[0].nodes).length) setTimeout(() => STCanvas.fit(), 50);

    STModel.on("change", () => this.onModelChange());
    this.bindGlobalKeys();
    this.scrim.onclick = () => { if(Date.now() - (this._openedAt || 0) > 280) this.closeDrawers(); };
    this.renderAll();
    if(!Object.keys(STModel.nodes).length && !doc._restored) setTimeout(() => this.showWelcome(), 300);
  },

  /* ═══════════ نوار بالا ═══════════ */
  renderTop(){
    const t = this.top;
    t.innerHTML = "";
    const mk = (html, cls, title) => {
      const b = document.createElement("button");
      b.className = cls; b.innerHTML = html; b.title = title || "";
      b.setAttribute("aria-label", title || "");
      return b;
    };
    /* برند */
    const brand = document.createElement("div");
    brand.className = "brand";
    brand.innerHTML = '<span class="logo"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="#fff" stroke-width="2"><path d="M4 7a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3v8a3 3 0 0 1-3 3H9l-4 4v-4h1a3 3 0 0 1-3-3z"/></svg></span><span>استودیو<small>آزادی</small></span>';
    t.appendChild(brand);

    /* نام پروژه */
    this.nameInput = document.createElement("input");
    this.nameInput.className = "proj-name";
    this.nameInput.value = STModel.doc ? STModel.doc.meta.name : "";
    this.nameInput.setAttribute("aria-label", "نام ربات");
    this.nameInput.onchange = () => { STModel.setMeta({name: this.nameInput.value.trim() || "ربات تازه"}); };
    t.appendChild(this.nameInput);

    /* وضعیت ذخیره */
    this.saveState = document.createElement("span");
    this.saveState.className = "save-state";
    this.saveState.dataset.s = "saved";
    t.appendChild(this.saveState);

    const sp = document.createElement("span");
    sp.className = "spacer";
    t.appendChild(sp);

    /* سوییچ حالت */
    this.segMode = document.createElement("div");
    this.segMode.className = "seg";
    this.segMode.setAttribute("role", "group");
    this.segMode.setAttribute("aria-label", "حالت استودیو");
    [["simple", "ساده"], ["visual", "پیشرفته"], ["debug", "خطایابی"]].forEach(([k, lb]) => {
      const b = document.createElement("button");
      b.textContent = lb;
      b.dataset.mode = k;
      b.setAttribute("aria-pressed", String(this.mode === k));
      b.onclick = () => this.setMode(k);
      this.segMode.appendChild(b);
    });
    t.appendChild(this.segMode);

    /* ابزارها */
    this.btnUndo = mk(STForms.ic("undo", 15), "iconbtn desk-only", "واگرد (Ctrl+Z)");
    this.btnUndo.onclick = () => this.undo();
    this.btnRedo = mk(STForms.ic("redo", 15), "iconbtn desk-only", "بازانجام (Ctrl+Shift+Z)");
    this.btnRedo.onclick = () => this.redo();
    this.btnUndo.style.marginInlineStart = "10px";
    t.appendChild(this.btnUndo); t.appendChild(this.btnRedo);

    this.btnEvents = mk(STForms.ic("timer", 15) + '<b class="cs-count" data-s="ok" style="position:absolute;transform:translate(14px,-10px);font-size:9px">0</b>', "iconbtn t-optional", "رویدادها و ماشه‌ها");
    this.btnEvents.style.position = "relative";
    this.btnEvents.onclick = () => this.showEvents();
    t.appendChild(this.btnEvents);
    this.btnData = mk(STForms.ic("vars", 15), "iconbtn t-optional", "متغیرها و جداول");
    this.btnData.onclick = () => this.showData();
    t.appendChild(this.btnData);
    this.btnAI = mk(STForms.ic("ai", 15), "iconbtn t-optional", "دستیار هوشمند (اختیاری)");
    this.btnAI.onclick = () => this.aiPanel();
    t.appendChild(this.btnAI);
    this.btnImport = mk(STForms.ic("down", 15), "iconbtn t-optional", "بارگذانی پروژه (فایل)");
    this.btnImport.onclick = () => this.importFile();
    t.appendChild(this.btnImport);
    this.btnExport = mk(STForms.ic("up", 15), "iconbtn t-optional", "خروجی گرفتن از پروژه");
    this.btnExport.onclick = () => this.exportFile();
    t.appendChild(this.btnExport);
    this.btnTheme = mk(STForms.ic(document.documentElement.dataset.theme === "dark" ? "sun" : "moon", 15), "iconbtn", "تغییر روشن/تاریک");
    this.btnTheme.onclick = () => {
      const cur = document.documentElement.dataset.theme;
      const next = cur === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = next;
      localStorage.setItem("azadi.studio2.theme", next);
      this.btnTheme.innerHTML = STForms.ic(next === "dark" ? "sun" : "moon", 15);
    };
    t.appendChild(this.btnTheme);

    /* انتشار */
    this.btnPublish = document.createElement("button");
    this.btnPublish.className = "btn btn-primary";
    this.btnPublish.innerHTML = STForms.ic("rocket", 14) + '<span class="lbl">انتشار</span>';
    this.btnPublish.onclick = () => this.publish();
    t.appendChild(this.btnPublish);

    /* دکمه‌های موبایل */
    this.btnPal = mk(STForms.ic("search", 15), "iconbtn mob-only", "اجزا");
    this.btnPal.onclick = () => this.toggleDrawer("pal");
    this.btnPal.style.gridArea = "auto";
    this.btnIns = mk(STForms.ic("gear", 15), "iconbtn mob-only", "تنظیمات");
    this.btnIns.onclick = () => this.toggleDrawer("ins");
    t.appendChild(this.btnPal); t.appendChild(this.btnIns);
    /* نمایش/پنهان‌سازی دکمه‌های موبایل با CSS (media query) مدیریت می‌شود */

    this.refreshTop();
  },
  refreshTop(){
    if(!this.saveState) return;
    const s = this._saved ? (this._dirty ? "dirty" : "saved") : "saving";
    this.saveState.dataset.s = this._saveErr ? "error" : (this._dirty ? "dirty" : "saved");
    this.saveState.innerHTML = '<span class="dot"></span><span class="lbl">' + ({
      saved: this.live ? "ذخیره‌شده در سرور" : "ذخیره‌شده (محلی)",
      dirty: "در حال ذخیره…", saving: "در حال ذخیره…", error: "خطا در ذخیره",
    })[this._saveErr ? "error" : (this._dirty ? "dirty" : "saved")] + "</span>";
    this.btnUndo.disabled = !STModel.undoStack.length;
    this.btnRedo.disabled = !STModel.redoStack.length;
    const nEv = (STModel.doc ? STModel.doc.events : []).length + (STModel.doc && STModel.doc.bot.runtime.start ? 1 : 0);
    this.btnEvents.querySelector(".cs-count").textContent = String(nEv);
    if(this.nameInput && STModel.doc && this.nameInput.value !== STModel.doc.meta.name && document.activeElement !== this.nameInput)
      this.nameInput.value = STModel.doc.meta.name;
  },

  setMode(m){
    this.mode = m;
    this.root.dataset.mode = m;
    this.segMode.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.mode === m)));
    this.canvasWrap.hidden = m === "simple";
    this.simpleEl.hidden = m !== "simple";
    if(m !== "simple") setTimeout(() => STCanvas.render(), 20);
    if(m === "debug") this.ensureTestUI();
    this.renderAll();
  },

  /* ═══════════ پالت ═══════════ */
  renderPalette(){
    const pal = this.palette;
    pal.innerHTML = "";
    const head = document.createElement("div");
    head.className = "pal-head";
    head.innerHTML = '<div class="pal-search"><span class="ic">' + STForms.ic("search", 14) + "</span>" +
      '<input type="text" placeholder="جستجوی جزء… (Ctrl+F)" aria-label="جستجوی اجزا"></div>';
    const inp = head.querySelector("input");
    inp.oninput = () => this.filterPalette(inp.value.trim());
    pal.appendChild(head);
    this.palList = document.createElement("div");
    this.palList.className = "pal-list";
    pal.appendChild(this.palList);
    this.buildPaletteItems("");

    const hint = document.createElement("div");
    hint.className = "pal-drop-hint";
    hint.textContent = "جزء را بکشید و روی بوم رها کنید؛ یا کلیک کنید تا افزوده شود.";
    pal.appendChild(hint);
  },
  buildPaletteItems(q){
    const list = this.palList;
    list.innerHTML = "";
    const ql = q.toLowerCase();
    let any = false;
    STReg.palette.forEach(cat => {
      const items = cat.items.filter(it => !q || it.title.toLowerCase().includes(ql) || it.desc.toLowerCase().includes(ql) || (STReg.type(it.type || "") || {}).title?.toLowerCase().includes(ql));
      if(!items.length) return;
      any = true;
      const box = document.createElement("div");
      box.className = "pal-cat";
      box.innerHTML = "<h3>" + STForms.ic(cat.icon, 13) + STForms.esc(cat.title) + '<span class="cnt">' + items.length + "</span></h3>";
      items.forEach(it => {
        const el = document.createElement("div");
        el.className = "pal-item";
        el.tabIndex = 0;
        el.setAttribute("role", "button");
        const T = it.type ? STReg.type(it.type) : null;
        el.innerHTML = '<span class="p-ic">' + STForms.ic(it.icon || (T ? T.icon : "box"), 16) + "</span>" +
          "<span><b>" + STForms.esc(it.title) + (it.compat === "pdm2" ? ' <span class="badge-new">نسخه ۲</span>' : "") + "</b><span>" + STForms.esc(it.desc) + "</span></span>";
        el.draggable = true;
        el.addEventListener("dragstart", e => {
          e.dataTransfer.setData("text/pal-kind", it.kind);
          e.dataTransfer.setData("text/pal-data", JSON.stringify(it));
          e.dataTransfer.effectAllowed = "copy";
        });
        el.addEventListener("click", () => this.onPaletteClick(it));
        el.addEventListener("keydown", e => { if(e.key === "Enter" || e.key === " ") { e.preventDefault(); this.onPaletteClick(it); } });
        box.appendChild(el);
      });
      list.appendChild(box);
    });
    if(!any) list.innerHTML = '<div class="pal-empty">چیزی پیدا نشد؛ عبارت دیگری امتحان کنید.</div>';
  },
  filterPalette(q){ this.buildPaletteItems(q); },

  onPaletteClick(it){
    if(it.kind === "node"){
      let pos = {x: 80, y: 60};
      if(this.mode !== "simple") pos = this.freePos();
      this.addNodeFromItem(it, pos);
    } else if(it.kind === "binding"){
      this.showEvents(it.ev);
    } else if(it.kind === "port"){
      if(!this.sel.length){ this.toast("اول یک نود روی بوم انتخاب کن", "err"); return; }
      this.addPortToNode(this.sel[0], it.port);
    } else if(it.kind === "action"){
      this.runAction(it.act);
    }
    this.closeDrawers();
  },
  /* یافتن جای خالی بدون همپوشانی با نودهای موجود (جستجوی حلقه‌ای) */
  freePos(){
    const r = this.canvasEl.getBoundingClientRect();
    const c = STCanvas.toWorld(r.left + r.width * 0.5, r.top + 90);
    let x = Math.round(c.x - 115), y = Math.round(c.y);
    const collides = (px, py) => Object.keys(STModel.nodes).some(id => {
      const p = STCanvas.posOf(id);
      const el = STCanvas.world.querySelector('.node[data-id="' + id + '"]');
      const w = el ? el.offsetWidth : 230, h = el ? el.offsetHeight : 130;
      return Math.abs(p.x - px) < w + 36 && Math.abs(p.y - py) < h + 28;
    });
    if(!collides(x, y)) return {x, y};
    for(let ring = 1; ring < 9; ring++){
      for(let i = -ring; i <= ring; i++){
        const cands = [
          {x: x + i * 285, y: y - ring * 205}, {x: x + i * 285, y: y + ring * 205},
          {x: x - ring * 285, y: y + i * 205}, {x: x + ring * 285, y: y + i * 205},
        ];
        for(const cd of cands) if(!collides(cd.x, cd.y)) return cd;
      }
    }
    return {x: x + 46, y: y + 42};
  },
  onPaletteDrop(kind, data, pos){
    let it;
    try{ it = JSON.parse(data); }catch(_){ return; }
    if(kind === "node") this.addNodeFromItem(it, pos);
    else this.onPaletteClick(it);
  },
  addNodeFromItem(it, pos){
    const T = STReg.type(it.type);
    if(!T) return;
    const preset = it.preset;
    const settings = {}, on_entry = [];
    if(preset === "photo") settings.photo = "";
    if(preset === "board") settings.board = {var: "", top: 10, label: "برترین‌ها"};
    if(preset === "list") settings.list = {table: null, scope: "my", limit: 5, line: "#{n} · {item}"};
    if(preset === "share"){ /* دکمهٔ دعوت روی نود تازه */ }
    if(preset === "ticket") settings.ticket = true;
    if(["set","add","random","pick","calc","remind","notify","fetch","db_add","db_get","disc","sub_add","sub_del"].includes(preset))
      on_entry.push(STForms.newOp(preset));
    const id = STModel.addNode(it.type, {
      title: it.title || T.title, preset, settings: Object.keys(settings).length ? settings : undefined,
      on_entry: on_entry.length ? on_entry : undefined, pos,
    });
    /* دکمهٔ دعوت برای پریست share */
    if(preset === "share"){
      STModel.addPort(id, {id: "btn_0_0", mode: "user", kind: "share", label: "دعوت دوستان", target: "", ops: []});
    }
    /* حالت ساده: اتصال خودکار به انتهای زنجیره */
    if(this.mode === "simple") this.autoConnectEnd(id);
    this.select([id]);
    if(this.mode === "simple") this.openInspector();
    this.toast(T.title + " افزوده شد", "ok");
  },
  autoConnectEnd(id){
    const chain = this.simpleChain();
    const last = chain[chain.length - 1];
    if(!last || last === id) return;
    const n = STModel.node(last);
    const T = STReg.type(n.type);
    if(!T) return;
    if(T.ports.next && !n.next){ STModel.updateNode(last, {next: id}); return; }
    if(T.ports.user){
      const free = (n.outputs || []).find(p => p.mode === "user" && !p.target && p.kind === "goto" && !p.pay);
      if(free){ STModel.updatePort(last, free.id, {target: id}); return; }
      const btns = (n.outputs || []).filter(p => p.mode === "user");
      if(btns.length < 18){ STModel.addPort(last, {id: "btn_0_" + (btns.length + 1), mode: "user", kind: "goto", label: "ادامه", target: id, ops: []}); return; }
    }
  },

  addPortToNode(nodeId, portKind){
    const n = STModel.node(nodeId);
    if(!n) return;
    if(portKind === "pay"){
      STModel.addPort(nodeId, {id: "btn_9_0", mode: "user", kind: "pay", label: "پرداخت", target: null, ops: [], pay: {stars: 50, title: "", desc: "", text: "", goto: null}});
      this.toast("دکمهٔ پرداخت افزوده شد — جزئیاتش را در همین فرم کامل کن", "ok");
    } else {
      STForms.addUserPort(n, this);
    }
    this.renderInspector();
  },

  runAction(act){
    if(act === "health"){
      this.openConsole("issues");
      this.toast(STModel.issues().length ? STModel.issues().length + " مورد پیدا شد (پایین صفحه)" : "هیچ مشکلی پیدا نشد", "ok");
    } else if(act === "export"){
      this.exportFile();
    } else if(act === "versions"){
      this.toast(this.live ? "تاریخچه نسخه‌ها در حالت زنده از سرور خوانده می‌شود (PUT/versions)" : "در محیط نمونه‌اولیه، از خروجی فایل برای نگه‌داشتن نسخه استفاده کن", "");
    } else if(act === "data"){
      this.showData();
    } else if(act === "staff"){
      this.showStaff();
    } else if(act === "integrations"){
      this.toast("گاوصندوق اعتبارنامه‌ها در فاز ۶ سند معماری فعال می‌شود؛ الان اعتبارنامه‌ای در ساختار جریان ذخیره نمی‌شود", "");
    }
  },

  /* ═══════════ حالت ساده ═══════════ */
  simpleChain(){
    /* زنجیرهٔ خطی اصلی به‌ترتیب طبیعی */
    const nodes = STModel.nodes;
    const order = [];
    const seen = new Set();
    const rt = STModel.doc.bot.runtime;
    const start = (rt.start && nodes[rt.start]) ? rt.start : STModel.wf.entry;
    const visit = id => {
      if(!id || !nodes[id] || seen.has(id)) return;
      seen.add(id);
      order.push(id);
      const n = nodes[id];
      if(n.next) visit(n.next);
      else {
        const first = (n.outputs || []).find(p => p.goto || (p.pay && p.pay.goto));
        if(first) visit(first.kind === "pay" ? first.pay.goto : first.goto);
      }
    };
    visit(start);
    Object.keys(nodes).forEach(id => { if(!seen.has(id)) visit(id); });
    return order;
  },
  renderSimple(){
    const box = this.simpleEl.querySelector(".wrap");
    if(!box){ this.simpleEl.innerHTML = '<div class="wrap"></div>'; }
    const wrap = this.simpleEl.querySelector(".wrap");
    wrap.innerHTML = "";
    const chain = this.simpleChain();
    const h = document.createElement("h2");
    h.textContent = "مراحل ربات به ترتیب اجرا — با کلیک ویرایش کن؛ با «+» مرحلهٔ تازه اضافه کن";
    wrap.appendChild(h);
    if(!chain.length){
      const e = document.createElement("div");
      e.className = "cs-empty";
      e.textContent = "هنوز مرحله‌ای نیست. با دکمهٔ زیر اولین پیام را بساز.";
      wrap.appendChild(e);
    }
    chain.forEach((id, i) => {
      const n = STModel.node(id);
      const T = STReg.type(n.type) || {};
      const step = document.createElement("div");
      step.className = "step" + (this.sel.includes(id) ? " sel" : "");
      step.tabIndex = 0;
      step.setAttribute("role", "button");
      step.setAttribute("aria-label", "مرحله " + (i + 1) + ": " + (n.title || ""));
      const desc = (n.settings && n.settings.text) || (n.on_entry && n.on_entry.length ? n.on_entry.map(o => (ST_OPS[o.op] || {}).fa).join(" + ") : "") || "…";
      const branches = (n.outputs || []).filter(p => STModel._portTarget(p) || ["alert","copy","share","url","channel","app","contact","location","inline"].includes(p.kind));
      step.innerHTML =
        '<span class="s-n">' + (i + 1) + '</span>' +
        '<span class="s-ic" style="background:' + (T.color || "#4da3ff") + '">' + STForms.ic(T.icon || "box", 15) + "</span>" +
        '<span class="s-b"><b>' + STForms.esc(n.title || T.title || id) + "</b><span>" + STForms.esc(String(desc).slice(0, 90)) + "</span>" +
        (n.valid && n.valid.status !== "ok" ? '<span class="ins-status" data-st="' + n.valid.status + '" style="margin-top:4px">' + (n.valid.status === "error" ? "نیاز به اصلاح" : "هشدار") + "</span>" : "") +
        (branches.length ? '<span class="s-branch">' + branches.map(p =>
          '<span class="chip" data-goto="' + STForms.esc(STModel._portTarget(p) || "") + '"><span class="k" style="background:' + (p.mode === "user" ? "var(--accent)" : "var(--warn)") + '"></span>' + STForms.esc(p.label || STReg.condText(p.when) || "شاخه") + "</span>").join("") + "</span>" : "") +
        "</span>";
      step.onclick = e => {
        if(e.target.closest(".chip")){ const g = e.target.closest(".chip").dataset.goto; if(g) this.select([g]); return; }
        this.select([id]); this.openInspector();
      };
      wrap.appendChild(step);
      /* + بین مراحل */
      const add = document.createElement("button");
      add.className = "step-add";
      add.textContent = "+ افزودن مرحله بعد از «" + (n.title || id) + "»";
      add.onclick = () => { this._simpleAfter = id; this.openDrawer("pal"); this.palette.querySelector("input").focus(); };
      wrap.appendChild(add);
    });
    if(!chain.length){
      const add = document.createElement("button");
      add.className = "step-add";
      add.textContent = "+ افزودن اولین مرحله";
      add.onclick = () => { this._simpleAfter = null; this.openDrawer("pal"); };
      wrap.appendChild(add);
    }
    /* پیش‌نمایش */
    const selNode = this.sel.length ? STModel.node(this.sel[0]) : STModel.node(chain[0]);
    if(selNode){
      const pv = document.createElement("div");
      pv.className = "simple-preview";
      const T = STReg.type(selNode.type) || {};
      pv.innerHTML = '<div class="pv-hd">' + STForms.ic("eye", 13) + " پیش‌نمایش نتیجه — " + STForms.esc(selNode.title || T.title) + '<button class="x iconbtn" aria-label="بستن">' + STForms.ic("x", 13) + "</button></div>";
      const b = document.createElement("div");
      b.className = "pv-b";
      const photo = selNode.settings && selNode.settings.photo;
      if(photo) b.innerHTML += '<div class="pv-media">تصویر</div>';
      b.innerHTML += '<div class="pv-msg">' + (STForms.previewOf(selNode) || "…") + "</div>";
      const btns = (selNode.outputs || []).filter(p => p.mode === "user");
      if(btns.length){
        const bb = document.createElement("div");
        bb.className = "pv-btns";
        btns.forEach(p => bb.appendChild(Object.assign(document.createElement("span"), {className: "pv-btn", textContent: p.label || "دکمه"})));
        b.appendChild(bb);
      }
      pv.appendChild(b);
      pv.querySelector(".x").onclick = () => pv.remove();
      wrap.appendChild(pv);
    }
  },

  /* ═══════════ اینسپکتور ═══════════ */
  renderInspector(){
    const ins = this.inspector;
    ins.innerHTML = "";
    if(!this.sel.length || !STModel.node(this.sel[0])){
      const e = document.createElement("div");
      e.className = "ins-empty";
      e.innerHTML = STForms.ic("gear", 34) + "<p>یک نود را انتخاب کن تا تنظیماتش همین‌جا باز شود.</p>";
      ins.appendChild(e);
      return;
    }
    const id = this.sel[0];
    const n = STModel.node(id);
    const T = STReg.type(n.type) || {};
    const head = document.createElement("div");
    head.className = "ins-head";
    head.innerHTML =
      '<div class="row"><span class="t-ic" style="background:' + (T.color || "#4da3ff") + '">' + STForms.ic(T.icon || "box", 15) + "</span>" +
      '<input class="t-in" value="' + STForms.esc(n.title || "") + '" aria-label="عنوان نود"></div>' +
      '<div class="meta"><span class="ins-type">' + STForms.esc(n.type) + '</span><span class="ins-id">' + STForms.esc(n.id) + "</span>" +
      '<span class="ins-status" data-st="' + ((n.valid && n.valid.status) || "ok") + '">' + ({ok: "سالم", warn: "هشدار", error: "خطا"})[(n.valid && n.valid.status) || "ok"] + "</span></div>";
    const ti = head.querySelector(".t-in");
    ti.onchange = () => STModel.updateNode(id, {title: ti.value.trim() || T.title || id});
    ins.appendChild(head);

    const body = document.createElement("div");
    body.className = "ins-body";
    ins.appendChild(body);
    STForms.render(n, body, {app: this, nodeId: id, toast: (m, k) => this.toast(m, k), pickOp: cb => this.pickOp(cb)});
    STForms.refreshErrors(n, body);

    const foot = document.createElement("div");
    foot.className = "ins-foot";
    if(this.live){
      const bBp = document.createElement("button");
      const has = this._bps && this._bps.has(id);
      bBp.className = "btn btn-sm" + (has ? " btn-danger" : "");
      bBp.innerHTML = STForms.ic("timer", 13) + (has ? " حذف نقطهٔ شکست" : " نقطهٔ شکست");
      bBp.title = "اجرای آزمایشی روی همین نود متوقف می‌شود (دیباگر)";
      bBp.onclick = () => this.toggleBp(id);
      foot.appendChild(bBp);
    }
    const bDup = document.createElement("button");
    bDup.className = "btn btn-sm";
    bDup.innerHTML = STForms.ic("copy", 13) + " کپی نود";
    bDup.onclick = () => {
      const copy = STClone(n);
      STModel.pasteNodes({nodes: {[id]: copy}, pos: {[id]: STCanvas.posOf(id)}});
    };
    const bDel = document.createElement("button");
    bDel.className = "btn btn-sm btn-danger";
    bDel.innerHTML = STForms.ic("trash", 13) + " حذف";
    bDel.onclick = () => this.deleteNodes([id]);
    foot.appendChild(bDup); foot.appendChild(bDel);
    ins.appendChild(foot);
  },

  /* ═══════════ کنسول پایین ═══════════ */
  renderConsole(){
    const cs = this.consoleEl;
    cs.innerHTML =
      '<div class="cs-hd" role="button" tabindex="0" aria-label="باز/بسته کردن بخش پایین">' +
        "<h3>پایین‌سند</h3>" +
        '<div class="cs-tabs">' +
          '<button data-tab="issues" aria-pressed="true">خطاها</button>' +
          '<button data-tab="test" aria-pressed="false">اجرای آزمایشی</button>' +
          '<button data-tab="hist" aria-pressed="false">تاریخچه</button>' +
        "</div>" +
        '<span class="cs-count" data-s="ok">۰</span>' +
        '<span style="margin-inline-start:auto" class="cs-chev">' + STForms.ic("chev", 14) + "</span>" +
      '</div><div class="cs-body" hidden></div>';
    this.csBody = cs.querySelector(".cs-body");
    this.csCount = cs.querySelector(".cs-count");
    this.csTab = "issues";
    this.csOpen = false;
    cs.querySelector(".cs-hd").onclick = () => this.toggleConsole();
    cs.querySelectorAll(".cs-tabs button").forEach(b => b.onclick = e => { e.stopPropagation(); this.openConsole(b.dataset.tab); });
    this.renderConsoleTab();
  },
  toggleConsole(){
    this.csOpen = !this.csOpen;
    this.consoleEl.querySelector(".cs-chev").style.transform = this.csOpen ? "rotate(180deg)" : "";
    this.csBody.hidden = !this.csOpen;
  },
  openConsole(tab){
    this.csOpen = true;
    this.csTab = tab || this.csTab;
    this.consoleEl.querySelector(".cs-chev").style.transform = "rotate(180deg)";
    this.csBody.hidden = false;
    this.consoleEl.querySelectorAll(".cs-tabs button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.tab === this.csTab)));
    this.renderConsoleTab();
  },
  renderConsoleTab(){
    if(!this.csBody) return;
    const issues = STModel.issues();
    const errs = issues.filter(i => i.sev === "error").length, warns = issues.filter(i => i.sev === "warn").length;
    this.csCount.dataset.s = errs ? "error" : warns ? "warn" : "ok";
    this.csCount.textContent = String(errs + warns);
    const b = this.csBody;
    b.innerHTML = "";
    if(this.csTab === "issues"){
      if(!issues.length){ b.innerHTML = '<div class="cs-empty">هیچ خطا یا هشداری نیست. ✓</div>'; return; }
      issues.sort((a, x) => (a.sev === "error" ? -1 : 1) - (x.sev === "error" ? -1 : 1));
      issues.slice(0, 60).forEach(i => {
        const it = document.createElement("div");
        it.className = "iss";
        it.dataset.s = i.sev;
        it.innerHTML = '<span class="i-i">' + STForms.ic(i.sev === "error" ? "alert" : "info", 11) + "</span>" +
          '<span class="i-b"><b>' + STForms.esc(i.msg) + (i.node ? '<span class="goto">نمایش نود ←</span>' : "") + '</b><span>' + STForms.esc(i.code) + (i.node ? " · " + STForms.esc(i.node) : "") + "</span></span>";
        const g = it.querySelector(".goto");
        if(g) g.onclick = () => { this.select([i.node]); if(this.mode === "simple") this.openInspector(); else STCanvas.fit(); };
        b.appendChild(it);
      });
    } else if(this.csTab === "test"){
      this.renderTestPanel(b);
    } else {
      /* تاریخچه */
      if(this.live && this.botId){
        b.innerHTML = '<div class="cs-empty">در حال دریافت…</div>';
        fetch("api/v2/bots/" + encodeURIComponent(this.botId) + "/runs", {headers: STReg._headers()})
          .then(r => r.json()).then(d => {
            const runs = (d && d.runs) || [];
            if(!runs.length){ b.innerHTML = '<div class="cs-empty">هنوز اجرایی ثبت نشده. از تب «اجرای آزمایشی» شروع کن.</div>'; return; }
            b.innerHTML = "";
            runs.forEach(h => {
              const it = document.createElement("div");
              it.className = "hist-it";
              it.style.cursor = "pointer";
              const st = {completed: "✓ پایان", failed: "✕ خطا", waiting: "⏳ در انتظار", cancelled: "لغو شد", running: "در اجرا", pending: "در صف"}[h.status] || h.status;
              it.innerHTML = "<span class=\"t\">" + new Date((h.created_at || 0) * 1000).toLocaleTimeString("fa-IR") + "</span><span>" +
                STForms.esc(h.trigger || "—") + "</span><span>→ " + st + "</span><span style=\"color:var(--tx3)\">" + STForms.esc(String(h.run_id || "").split(":").pop()) + "</span>";
              it.onclick = () => this.showRunDetail(h.run_id);
              b.appendChild(it);
            });
          }).catch(() => { b.innerHTML = '<div class="cs-empty">خطا در دریافت تاریخچه.</div>'; });
        return;
      }
      if(!this._history || !this._history.length){ b.innerHTML = '<div class="cs-empty">هنوز اجرایی ثبت نشده. از تب «اجرای آزمایشی» شروع کن.</div>'; return; }
      this._history.slice().reverse().forEach(h => {
        const it = document.createElement("div");
        it.className = "hist-it";
        const st = {done: "✓ پایان", error: "✕ خطا", waiting: "⏳ در انتظار", cancelled: "لغو شد"}[h.status] || h.status;
        it.innerHTML = '<span class="t">' + new Date(h.at).toLocaleTimeString("fa-IR") + "</span><span>" + STForms.esc(h.event) + "</span><span>→ " + st + " (" + h.hops + " پرش، " + h.ops + " عملیات)</span>";
        b.appendChild(it);
      });
    }
  },
  async showRunDetail(runId){
    if(!runId) return;
    try{
      const r = await fetch("api/v2/runs/" + encodeURIComponent(runId), {headers: STReg._headers()});
      const d = await r.json();
      if(d && d.run){
        this._liveRun = {run: d.run, messages: [], paused: false, result: {run_id: runId}};
        this.openConsole("test");
        this.updateLivePanel();
      }
    }catch(_){ this.toast("دریافت جزئیات اجرا ناموفق بود", "err"); }
  },
  ensureTestUI(){ this.openConsole("test"); },

  renderTestPanel(b){
    b.innerHTML = "";
    const live = !!(this.live && this.botId);
    const bar = document.createElement("div");
    bar.className = "test-bar";
    const evs = live ? [
      ["start", "شروع (/start)"], ["message", "پیام متنی"], ["command", "دستور"],
      ["callback", "کلیک دکمهٔ درخط"], ["media", "رسانه (عکس/فایل)"],
      ["user", "تغییر کاربر آزمایشی"], ["webhook", "نتیجهٔ API (وب‌هوک امضاشده)"],
      ["payment_ok", "پرداخت موفق تلگرام"], ["sandbox_pay", "بازگشت درگاه آزمایشی"],
      ["update", "آپدیت خام تلگرام"],
    ] : [
      ["tg.start", "شروع (/start)"], ["tg.message.text", "پیام متنی"],
      ["tg.command", "دستور"], ["sys.timeout", "انقضای انتظار"],
    ];
    bar.innerHTML =
      '<div class="fld"><label>رویداد</label><select class="t-ev">' +
        evs.map(function(x){ return '<option value="' + x[0] + '">' + x[1] + "</option>"; }).join("") +
      "</select></div>" +
      '<div class="fld"><label>متن / پارامتر / داده</label><input class="t-txt" type="text" placeholder="مثلاً: سلام، /help یا دادهٔ دکمه"></div>' +
      '<div class="fld"><label>نام کاربر آزمایشی</label><input class="t-user" type="text" value="کاربر نمونه"></div>' +
      (live
        ? '<div class="fld" style="max-width:90px"><label>شناسهٔ کاربر</label><input class="t-uid" type="number" value="11"></div>'
        : '<div class="fld" style="flex:0"><label>&nbsp;</label><label class="switch t-owner"><input type="checkbox"><span class="tr"></span>مالک</label></div>') +
      '<button class="btn btn-primary t-run">' + STForms.ic("play", 13) + ' اجرا</button>' +
      (live ? '<button class="btn t-resume" disabled>' + STForms.ic("step", 13) + ' ادامه</button>' : "") +
      '<button class="btn t-step">' + STForms.ic("step", 13) + ' گام به گام</button>' +
      '<button class="btn t-stop" disabled>' + STForms.ic("stop", 13) + " توقف</button>" +
      (live ? '<button class="btn t-reset">شروع دوبارهٔ گفتگو</button>' : "") +
      '<span class="help-t" style="flex-basis:100%">' + (live
        ? '<span class="live-badge">● موتور واقعی (engine2 + ماژول‌ها) — از سرور، همان مسیر وب‌هوک؛ دادهٔ آزمایشی کاملاً جدا از تولیدی است</span>'
        : "محیط Prototype — فقط دادهٔ آزمایشی؛ هیچ سرور و دادهٔ واقعی در کار نیست. (جانشین موقت /api/v2 …/test)") + "</span>" +
      '<div class="t-bps" style="flex-basis:100%"></div>';
    b.appendChild(bar);
    const out = document.createElement("div");
    out.className = "test-out";
    out.innerHTML = '<div class="t-log"><div class="cs-empty">خروجی اجرا همین‌جا نمایش داده می‌شود.</div></div><div class="t-vars"></div>';
    b.appendChild(out);
    bar.querySelector(".t-run").onclick = () => this.testRun(false);
    bar.querySelector(".t-step").onclick = () => (this.live && this.botId) ? this.liveStep() : this.testRun(true);
    const rb = bar.querySelector(".t-resume");
    if(rb) rb.onclick = () => this.liveResume();
    bar.querySelector(".t-stop").onclick = () => this.testStop();
    const rs = bar.querySelector(".t-reset");
    if(rs) rs.onclick = () => { this._liveRun = null; STCanvas.clearRun(); this.liveSend({type: "start"}, {reset: true}); };
    this.testEls = {bar, out: out.querySelector(".t-log"), vars: out.querySelector(".t-vars")};
    this.refreshBpChips();
    this.updateTestPanel();
  },
  testEvent(){
    const el = this.consoleEl;
    const type = el.querySelector(".t-ev").value;
    const txt = el.querySelector(".t-txt").value;
    const user = el.querySelector(".t-user").value || "کاربر نمونه";
    const owner = el.querySelector(".t-owner input") ? el.querySelector(".t-owner input").checked : false;
    const ev = {
      id: "evt_" + Math.random().toString(16).slice(2, 8), type, source: "tg",
      chat_type: "private", chat: 1,
      user: {id: 777, first_name: user, username: "test_user", premium: false, sim_owner: owner},
      payload: {}, ts: Date.now(),
    };
    if(type === "tg.start") ev.payload.param = txt;
    else if(type === "tg.command") ev.payload.command = txt.startsWith("/") ? txt.slice(1) : txt;
    else if(type === "tg.message.text") ev.payload.text = txt;
    return ev;
  },

  /* ═══════════ شبیه‌ساز زنده: ورودی → /api/v2/…/test → موتور واقعی ═══════════ */
  liveInput(){
    const el = this.consoleEl;
    const type = el.querySelector(".t-ev").value;
    const txt = (el.querySelector(".t-txt") || {value: ""}).value || "";
    const inp = {type};
    if(type === "start") inp.param = txt.trim();
    else if(type === "command"){ const parts = txt.trim().replace(/^\//, "").split(/\s+/); inp.command = parts[0] || "help"; inp.param = parts.slice(1).join(" "); }
    else if(type === "message") inp.text = txt;
    else if(type === "callback") inp.data = txt.trim() || "btn_0_0";
    else if(type === "media"){ inp.kind = "photo"; inp.caption = txt; }
    else if(type === "user"){}
    else if(type === "webhook"){ try{ inp.payload = JSON.parse(txt || "{}"); }catch(_){ inp.payload = {event: txt}; } }
    else if(type === "payment_ok"){ inp.charge = txt.trim() || "ch_1"; inp.amount = 50; }
    else if(type === "sandbox_pay"){ const t = txt.trim().split(/\s+/); inp.order_id = t[0] || ""; inp.ref = t[1] || "ref_1"; }
    else if(type === "update"){ try{ inp.update = JSON.parse(txt); }catch(_){ inp.update = null; } }
    return inp;
  },
  liveUser(){
    const el = this.consoleEl;
    const uid = parseInt((el.querySelector(".t-uid") || {value: "11"}).value, 10) || 11;
    return {id: uid, first_name: (el.querySelector(".t-user") || {value: "کاربر نمونه"}).value || "کاربر نمونه", username: "test_user"};
  },
  async liveSend(inp, opts){
    if(!this.botId) return null;
    let input = inp || this.liveInput();
    const lr = this._liveRun;
    const waiting = lr && lr.run && lr.run.status === "waiting";
    if(waiting && ["start", "command"].includes(input.type)){
      const txt = (this.consoleEl.querySelector(".t-txt") || {value: ""}).value || "";
      input = {type: "message", text: txt};
    }
    const body = Object.assign({input, user: this.liveUser(),
      breakpoints: Array.from(this._bps || [])}, opts || {});
    const r = await fetch("api/v2/bots/" + encodeURIComponent(this.botId) + "/test", {
      method: "POST", headers: STReg._headers(), body: JSON.stringify(body)});
    const d = await r.json().catch(() => ({}));
    if(!r.ok){ this.toast(d.error || ("HTTP " + r.status), "err"); return null; }
    this._liveRun = d;
    this._history = this._history || [];
    this._history.push({at: Date.now(), event: d.input + (input && input.text ? " «" + input.text + "»" : ""),
      hops: (d.run && d.run.steps) || 0, ops: (d.run && d.run.ops) || 0, status: (d.run && d.run.status) || "—", run_id: d.result && d.result.run_id});
    this.updateLivePanel();
    this.renderConsoleTab2();
    return d;
  },
  async liveDebug(action){
    const rid = this._liveRun && this._liveRun.result && this._liveRun.result.run_id;
    if(!rid){ this.toast("اجرایی برای کنترل نیست؛ اول «اجرا» را بزن", ""); return; }
    const r = await fetch("api/v2/runs/" + encodeURIComponent(rid) + "/debug", {
      method: "POST", headers: STReg._headers(), body: JSON.stringify({action})});
    const d = await r.json().catch(() => ({}));
    if(!r.ok || !d.ok){ this.toast((d && d.error) || "کنترل دیباگر ناموفق بود", "err"); return; }
    this._liveRun = Object.assign({}, this._liveRun, {run: d.run, paused: d.paused, result: {run_id: rid, action: action, detail: ""}});
    this.updateLivePanel();
  },
  liveStep(){ return this.liveDebug("step"); },
  liveResume(){ return this.liveDebug("resume"); },
  toggleBp(id){
    this._bps = this._bps || new Set();
    this._bps.has(id) ? this._bps.delete(id) : this._bps.add(id);
    this.applyBpMarks();
    this.refreshBpChips();
    this.renderInspector();
  },
  applyBpMarks(){
    if(!STCanvas.world) return;
    const self = this;
    STCanvas.world.querySelectorAll(".node").forEach(function(el){
      el.classList.toggle("has-bp", !!(self._bps && self._bps.has(el.dataset.id)));
    });
  },
  refreshBpChips(){
    const box = this.consoleEl.querySelector(".t-bps");
    if(!box) return;
    const bps = this._bps || new Set();
    if(!bps.size){ box.innerHTML = '<span style="font-size:10.5px;color:var(--tx3)">نقطهٔ شکست: از تنظیمات هر نود (دکمهٔ «نقطهٔ شکست») اضافه کن؛ اجرا همان‌جا متوقف می‌شود.</span>'; return; }
    box.innerHTML = "";
    const lbl = id => { const n = STModel.node(id); return (n && n.title ? n.title : id) + " (" + id + ")"; };
    bps.forEach(id => {
      const chip = document.createElement("span");
      chip.className = "chip";
      chip.innerHTML = '<span class="k" style="background:var(--err)"></span>' + STForms.esc(lbl(id)) + " ×";
      chip.style.cursor = "pointer";
      chip.title = "حذف نقطهٔ شکست";
      chip.onclick = () => this.toggleBp(id);
      box.appendChild(chip);
    });
  },

  testRun(stepping){
    if(this.live && this.botId){
      const lr = this._liveRun;
      if(lr && lr.run && lr.run.status === "waiting"){ this.liveSend(); return; }
      STCanvas.clearRun();
      this._liveRun = null;
      this.liveSend();
      return;
    }
    if(this.run && this.run.status === "waiting"){ this.testFeed(); return; }
    STCanvas.clearRun();
    const ev = this.testEvent();
    this.run = STEngine.start(STModel.doc, ev);
    this._history = this._history || [];
    this._history.push({at: Date.now(), event: ev.type + (ev.payload.text ? " «" + ev.payload.text + "»" : ""), hops: 0, ops: 0, status: "running"});
    if(stepping){ this.testStep(); } else { this.testLoop(); }
  },
  testLoop(){
    clearTimeout(this.runTimer);
    const tick = () => {
      const r = STEngine.step(this.run);
      this.updateTestPanel();
      if(this.run.status === "running" && !r.done) this.runTimer = setTimeout(tick, 160);
      else this.testFinish();
    };
    tick();
  },
  testStep(){
    clearTimeout(this.runTimer);
    STEngine.step(this.run);
    this.updateTestPanel();
    if(this.run.status !== "running") this.testFinish();
  },
  testFeed(){
    if(!this.run || this.run.status !== "waiting") return;
    const ev = this.testEvent();
    const w = this.run.waiting;
    /* هوشمندی ادامه: در انتظار فرم/پرسش/گفتگو/الگو، متن نوشته‌شده به‌عنوان پیام کاربر ارسال می‌شود */
    if(w && ["form", "ask", "ai", "wait"].includes(w.kind) && ev.type !== "tg.message.text" && ev.type !== "sys.timeout"){
      ev.type = "tg.message.text";
      ev.payload = {text: (this.consoleEl.querySelector(".t-txt") || {}).value || ""};
    }
    STEngine.feed(this.run, ev);
    this.updateTestPanel();
    if(this.run.status === "running") this.testLoop();
    else if(this.run.status !== "waiting") this.testFinish();
  },
  testStop(){
    clearTimeout(this.runTimer);
    if(this.live && this.botId){ this.liveDebug("cancel"); return; }
    if(this.run){ STEngine.cancel(this.run); this.testFinish(); }
  },
  testFinish(){
    if(!this.run) return;
    const h = this._history[this._history.length - 1];
    if(h){ h.status = this.run.status; h.hops = this.run.hops; h.ops = this.run.ops; }
    this.updateTestPanel();
    this.renderConsoleTab2();
  },
  renderConsoleTab2(){ if(this.csTab === "hist") this.renderConsoleTab(); },
  updateTestPanel(){
    if(this.live && this.botId){ this.updateLivePanel(); return; }
    if(!this.testEls || !this.run) return;
    const run = this.run;
    /* برچسب دکمهٔ اجرا در حالت انتظار */
    const runBtn = this.consoleEl.querySelector(".t-run");
    if(runBtn) runBtn.innerHTML = STForms.ic("play", 13) + (run.status === "waiting" && run.waiting && run.waiting.kind !== "buttons" ? " ادامه (ارسال متن)" : " اجرا");
    /* وضعیت نودها روی بوم */
    STCanvas.clearRun();
    run.trace.forEach(t => STCanvas.setRunState(t.node, run.status === "error" && t.node === run.current ? "error" : "done"));
    if(run.status === "waiting" && run.waiting) STCanvas.setRunState(run.waiting.nodeId, "waiting");
    if(run.status === "running" && run.current) STCanvas.setRunState(run.current, "run");
    STCanvas.setCur(run.current);

    /* خروجی */
    const out = this.testEls.out;
    out.innerHTML = "";
    const head = document.createElement("div");
    head.className = "tl-ev";
    head.textContent = "status=" + run.status + " · hops=" + run.hops + "/20 · ops=" + run.ops + "/60 · tg=" + run.tg + "/30";
    out.appendChild(head);
    run.sent.forEach(m => {
      const d = document.createElement("div");
      d.className = "tl-msg";
      d.innerHTML = '<div class="who">' + STForms.ic("message", 11) + (m.photo ? " تصویر + " : "") + "پیام ربات</div>" +
        '<div class="txt">' + (STForms.esc(m.text) || "…") + "</div>";
      if(m.board) d.innerHTML += '<div class="txt" style="color:var(--tx2);font-size:10.5px">📊 ' + STForms.esc(m.board.label) + "</div>";
      if(m.list && m.list.rows.length) m.list.rows.forEach(r => {
        const line = String(m.list.line).replace(/\{(\w+)\}/g, (_, k) => r[k] !== undefined ? r[k] : "{" + k + "}");
        d.innerHTML += '<div class="txt" style="color:var(--tx2);font-size:10.5px">· ' + STForms.esc(line) + "</div>";
      });
      const visBtns = (m.buttons || []).filter(x => x.when !== false);
      if(visBtns.length){
        const bb = document.createElement("div");
        bb.className = "btns";
        visBtns.forEach(x => {
          const s = document.createElement("button");
          s.className = "pv-btn";
          s.textContent = (x.kind === "pay" ? "⭑ " : "") + x.label;
          s.onclick = () => {
            if(run.status === "waiting"){
              STEngine.feed(run, {id: "e", type: "tg.callback", source: "tg", chat_type: "private", chat: 1,
                user: run.event.user, payload: {data: x.id}, ts: Date.now()});
              this.updateTestPanel();
              if(run.status === "running") this.testLoop(); else this.testFinish();
            }
          };
          bb.appendChild(s);
        });
        d.appendChild(bb);
      }
      out.appendChild(d);
    });
    /* لاگ */
    run.log.slice(-14).forEach(l => {
      const d = document.createElement("div");
      d.className = "hist-it";
      const color = l.kind === "error" ? "var(--err)" : l.kind === "msg" ? "var(--accent)" : "var(--tx2)";
      d.innerHTML = '<span class="t">' + (l.t / 1000).toFixed(1) + 's</span><span style="color:' + color + '">' + STForms.esc(l.msg) + "</span>";
      out.appendChild(d);
    });
    /* متغیرها */
    const vars = this.testEls.vars;
    const rows = STEngine.varsView(run);
    vars.innerHTML = "<table class='vars-t'><tr><th>دامنه</th><th>نام</th><th>مقدار</th></tr>" +
      rows.map(r => "<tr><td>" + r.scope + "</td><td>" + STForms.esc(r.k) + '</td><td class="v">' + STForms.esc(String(r.v)) + "</td></tr>").join("") +
      (rows.length ? "" : "<tr><td colspan='3' style='color:var(--tx3)'>متغیری تغییر نکرده</td></tr>") + "</table>";
    /* اسکرول خودکار خروجی به آخرین رخداد */
    const scroller = out.closest(".cs-body") || out;
    scroller.scrollTop = scroller.scrollHeight;
  },

  /* ═══════════ نمای زندهٔ اجرای واقعی (engine2 از سرور) ═══════════ */
  updateLivePanel(){
    if(!this.testEls) return;
    const d = this._liveRun;
    if(!d){ return; }
    const run = d.run || {};
    const waiting = run.status === "waiting";
    const runBtn = this.consoleEl.querySelector(".t-run");
    if(runBtn) runBtn.innerHTML = STForms.ic("play", 13) + (waiting ? " ادامه (ارسال پاسخ)" : " اجرا");
    const stepBtn = this.consoleEl.querySelector(".t-step");
    if(stepBtn) stepBtn.disabled = !(d.paused || waiting);
    const resBtn = this.consoleEl.querySelector(".t-resume");
    if(resBtn) resBtn.disabled = !d.paused;
    const stopBtn = this.consoleEl.querySelector(".t-stop");
    if(stopBtn) stopBtn.disabled = ["completed", "failed", "cancelled"].includes(run.status);
    /* وضعیت نودها روی بوم از رد گام دیباگر */
    STCanvas.clearRun();
    const steps = (run.debug && run.debug.steps) || [];
    steps.forEach(s => STCanvas.setRunState(s.node, s.error ? "error" : "done"));
    if(waiting && run.node) STCanvas.setRunState(run.node, "waiting");
    if(d.paused && run.node) STCanvas.setRunState(run.node, "run");
    STCanvas.setCur(run.node);
    /* سربرگ وضعیت */
    const out = this.testEls.out;
    out.innerHTML = "";
    const head = document.createElement("div");
    head.className = "tl-ev";
    head.innerHTML = "status=<b>" + STForms.esc(run.status || "—") + "</b>" +
      " · گام‌ها=" + (run.steps || 0) + " · عملیات=" + (run.ops || 0) + " · تلگرام=" + (run.tg_calls || 0) +
      " · زمان=" + (run.active_ms || 0) + "ms" +
      (d.paused ? ' · <span style="color:var(--warn)">⏸ توقف دیباگر روی «' + STForms.esc(run.node || "?") + "»</span>" : "") +
      (waiting && run.waiting ? ' · <span style="color:var(--accent)">منتظر ورودی کاربر (' + STForms.esc(String(run.waiting.kind || "?")) + ")</span>" : "");
    out.appendChild(head);
    /* پیام‌های ضبط‌شدهٔ ربات */
    (d.messages || []).forEach(m => {
      if(m.op === "delete") return;
      const dv = document.createElement("div");
      dv.className = "tl-msg";
      dv.innerHTML = '<div class="who">' + STForms.ic("message", 11) + (m.photo ? " تصویر + " : "") + (m.op === "edit" ? "ویرایش پیام" : "پیام ربات") + "</div>" +
        '<div class="txt">' + (STForms.esc(m.text) || "…") + "</div>";
      const visBtns = (m.buttons || []).filter(x => x.when !== false);
      if(visBtns.length && (waiting || d.paused)){
        const bb = document.createElement("div");
        bb.className = "btns";
        visBtns.forEach(x => {
          const s = document.createElement("button");
          s.className = "pv-btn";
          s.textContent = (x.kind === "pay" ? "⭑ " : "") + (x.label || x.id);
          s.onclick = () => this.liveSend({type: "callback", data: x.id});
          bb.appendChild(s);
        });
        dv.appendChild(bb);
      }
      out.appendChild(dv);
    });
    /* رد گام دیباگر: نود، مسیر، زمان، خطا */
    steps.slice(-12).forEach(s => {
      const row = document.createElement("div");
      row.className = "tl-step" + (s.error ? " err" : "");
      const st_fa = {done: "✓", error: "✕"}[s.status] || "";
      row.innerHTML = "<b>" + (s.seq || "·") + ". " + STForms.esc(s.title || s.node) + "</b>" +
        '<span style="color:var(--tx3)">' + STForms.esc(s.node_type || "") + "</span>" +
        "<span>مسیر: " + STForms.esc(s.path || "—") + "</span>" +
        "<span>" + (s.duration_ms || 0) + "ms</span>" +
        (s.error ? '<span style="color:var(--err)">' + STForms.esc((s.error.code || "") + " " + (s.error.msg || "")) + "</span>" : "");
      out.appendChild(row);
    });
    /* گزارش ساخت‌یافتهٔ خطا (۸ عنصر) */
    const err = d.report || null;
    if(err){
      const rep = document.createElement("div");
      rep.className = "rep";
      rep.innerHTML = "<h5>✕ " + STForms.esc(err.title || "خطای اجرا") + "</h5>" +
        "<div>دسته: " + STForms.esc(err.category || "—") + " · شدت: " + STForms.esc(err.severity || "—") + " · مرحله: " + STForms.esc(err.stage || "—") +
        (err.node ? " · نود: " + STForms.esc(err.node) : "") + "</div>" +
        "<div>علت: " + STForms.esc(err.reason || "—") + "</div>" +
        '<div class="sol">راهکار: ' + STForms.esc(err.solution || "—") + "</div>" +
        (err.retry_hint ? "<div>تکرار تست: " + STForms.esc(err.retry_hint) + "</div>" : "");
      out.appendChild(rep);
    }
    /* متغیرها (ماسک‌شده در سرور) */
    const vars = this.testEls.vars;
    const rows = (run.vars || []).map(v => ({scope: v.scope, k: v.k, v: v.v}));
    vars.innerHTML = "<table class='vars-t'><tr><th>دامنه</th><th>نام</th><th>مقدار</th></tr>" +
      rows.map(r => "<tr><td>" + STForms.esc(r.scope) + "</td><td>" + STForms.esc(r.k) + '</td><td class="v">' + STForms.esc(String(r.v)) + "</td></tr>").join("") +
      (rows.length ? "" : "<tr><td colspan='3' style='color:var(--tx3)'>متغیری ثبت نشده</td></tr>") + "</table>";
    const scroller = out.closest(".cs-body") || out;
    scroller.scrollTop = scroller.scrollHeight;
  },

  /* ═══════════ انتخاب و تغییرات ═══════════ */
  select(ids){
    this.sel = ids;
    STCanvas.select(ids);
    this.renderInspector();
    if(this.mode === "simple") this.renderSimple();
    /* در موبایل، انتخاب یک نود تنظیماتش را به‌صورت کشویی باز می‌کند */
    if(window.innerWidth <= 920 && ids.length === 1) this.openDrawer("ins");
  },
  openInspector(){ this.openDrawer("ins"); },
  deleteNodes(ids){
    STModel.removeNodes(ids);
    this.sel = [];
    STCanvas.select([]);
    this.renderInspector();
    this.toast(ids.length > 1 ? ids.length + " نود حذف شد" : "نود حذف شد", "ok");
  },
  undo(){ if(STModel.undo()){ this.toast("واگرد: " + (STModel.undoStack.length ? "آماده" : "پایان"), ""); this.afterUndoRedo(); } },
  redo(){ if(STModel.redo()){ this.afterUndoRedo(); } },
  afterUndoRedo(){
    /* نودهای انتخابی حذف‌شده را پاک کن */
    this.sel = this.sel.filter(id => STModel.nodes[id]);
    this.renderAll();
  },
  onModelChange(){
    this._dirty = true;
    this.renderAll();
    this.scheduleSave();
  },
  renderAll(){
    if(this.mode === "simple") this.renderSimple();
    else STCanvas.render();
    this.applyBpMarks();
    if(this.sel.length && !STModel.node(this.sel[0])){ this.sel = []; }
    this.renderInspector();
    this.renderConsoleTab();
    this.refreshTop();
  },

  /* ═══════════ ذخیره‌سازی ═══════════ */
  scheduleSave(){
    clearTimeout(this._saveT);
    this._saveT = setTimeout(() => this.saveNow(), 900);
  },
  markDraft(){ this._dirty = true; this.refreshTop(); },
  readDraft(){
    try{
      const d = JSON.parse(localStorage.getItem("azadi.studio2.draft") || "null");
      if(d && d.doc && d.doc.workflows) return d.doc;
    }catch(_){}
    return null;
  },
  async saveNow(){
    if(!STModel.doc) return;
    this._dirty = false;
    /* پیش‌نویس محلی همیشه */
    try{ localStorage.setItem("azadi.studio2.draft", JSON.stringify({doc: STModel.doc, ts: Date.now(), botId: this.botId})); }catch(_){}
    this._saveErr = false;
    if(this.live && this.botId){
      this._saved = false; this.refreshTop();
      /* ۱) کانفیگ v1 (سازگار با موتور قدیمی و واگرد) — فقط اگر سند v1-سازگار باشد.
         ادغام حفظ‌کار: قابلیت‌های فقط-v1 (تیکت/تگ/board/list/join/desk/…) که در PDM
         بازنمایی ندارند، از کانفیگ فعلی سرور بازمی‌گردند — هرگز بی‌صدا حذف نمی‌شوند. */
      let v1ok = true;
      let curCfg = null;
      try{
        const er = await fetch("api/bots/" + encodeURIComponent(this.botId) + "/export", {headers: STReg._headers()});
        if(er.ok){ const ed = await er.json(); curCfg = ed.config || null; }
      }catch(_e){ /* بدون کانفیگ فعلی: ادغام به fresh محدود می‌شود */ }
      try{
        const merged = STV1.toV1Merged(STModel.doc, curCfg);
        if(merged.keptNodeKeys.length || merged.keptTop.length)
          this.toast("حفظ شد: " + merged.keptNodeKeys.slice(0, 4).join("، ")
                     + (merged.keptNodeKeys.length > 4 ? " و…" : "")
                     + " (قابلیت‌های فقط-نسخهٔ-۱ از کانفیگ فعلی بازگردانده شدند)", "ok");
        const r = await fetch("api/bots/" + encodeURIComponent(this.botId) + "/config", {
          method: "PUT", headers: STReg._headers(), body: JSON.stringify({config: merged.cfg}),
        });
        if(!r.ok){
          const e = await r.json().catch(() => ({}));
          throw new Error(e.error || ("HTTP " + r.status));
        }
      }catch(_err){ v1ok = false; }
      /* ۲) سند PDM 2 — منبع یگانهٔ حقیقت نسخهٔ ۲ و مبنای موتور واقعی */
      try{
        const r = await fetch("api/v2/bots/" + encodeURIComponent(this.botId) + "/pdm", {
          method: "PUT", headers: STReg._headers(), body: JSON.stringify({doc: STModel.doc}),
        });
        const d = await r.json().catch(() => ({}));
        if(!r.ok) throw new Error(d.error || ("HTTP " + r.status));
        this._saved = true;
        this._lastIssues = d.issues || [];
        const errs = (d.issues || []).filter(i => i.severity === "error");
        if(!d.ok) this.toast("ذخیره شد اما " + errs.length + " خطای اعتبارسنجی داری — تا اصلاحش، اجرا و انتشار ممکن نیست", "err");
        if(!v1ok && d.ok) this.toast("ذخیرهٔ نسخهٔ ۲ کامل شد؛ بخش‌های نسخهٔ ۲ فقط روی موتور جدید اجرا می‌شوند", "");
      }catch(err){
        this._saveErr = true; this._saved = false;
        this.toast("ذخیره در سرور ناموفق: " + err.message, "err");
      }
    } else {
      this._saved = true;
    }
    this.refreshTop();
  },
  async loadFromServer(botId){
    /* اول سند PDM 2 (منبع حقیقت نسخهٔ ۲)؛ بعد کانفیگ v1 قدیمی */
    try{
      const r = await fetch("api/v2/bots/" + encodeURIComponent(botId) + "/pdm", {headers: STReg._headers()});
      if(r.ok){
        const d = await r.json();
        if(d.doc && d.doc.workflows){
          if(d.engine === "v2" && d.published) this.toast("این ربات روی موتور جریان (نسخهٔ ۲) فعال است", "ok");
          return d.doc;
        }
      }
    }catch(_){}
    try{
      const r = await fetch("api/bots/" + encodeURIComponent(botId) + "/export", {headers: STReg._headers()});
      if(!r.ok) throw new Error("HTTP " + r.status);
      const d = await r.json();
      if(d.config) return STV1.fromV1(d.config);
    }catch(err){
      this.toast("بارگذاری از سرور ناموفق: " + err.message, "err");
    }
    return null;
  },
  exportFile(){
    let payload;
    try{
      const cfg = STV1.toV1(STModel.doc);
      payload = {format: "botmaker/2", exported_at: new Date().toISOString(), config: cfg, project: STModel.doc};
    }catch(err){
      /* نودهای v2: خروجی کامل مدل + کانفیگ تا جای ممکن */
      payload = {format: "botmaker/2-prototype", exported_at: new Date().toISOString(), project: STModel.doc,
        note: "شامل نودهای نسخهٔ ۲ است که در موتور فعلی قابل انتشار نیست: " + err.message};
    }
    const blob = new Blob([JSON.stringify(payload, null, 2)], {type: "application/json"});
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = (STModel.doc.meta.name || "project").replace(/\s+/g, "-") + ".azadi.json";
    a.click();
    this.toast("فایل پروژه دانلود شد", "ok");
  },
  importFile(){
    const inp = document.createElement("input");
    inp.type = "file";
    inp.accept = ".json,application/json";
    inp.onchange = () => {
      const f = inp.files[0];
      if(!f) return;
      const rd = new FileReader();
      rd.onload = () => {
        try{
          const d = JSON.parse(rd.result);
          let doc = null;
          if(d.project && d.project.workflows) doc = d.project;
          else if(d.config) doc = STV1.fromV1(d.config);
          else if(d.workflows) doc = d;
          else if(d.nodes) doc = STV1.fromV1(d);
          if(!doc) throw new Error("ساختار فایل شناخته نشد");
          STModel.load(doc);
          this.sel = [];
          setTimeout(() => STCanvas.fit(), 60);
          this.toast("پروژه بارگذاری شد" + (doc.meta.source === "import" ? " (سازگار با پروژه‌های قدیمی)" : ""), "ok");
          this.renderAll();
        }catch(err){ this.toast("خطا در خواندن فایل: " + err.message, "err"); }
      };
      rd.readAsText(f);
    };
    inp.click();
  },
  async publish(){
    const issues = STModel.issues();
    const errs = issues.filter(i => i.sev === "error");
    if(errs.length){
      this.openConsole("issues");
      this.toast("تا زمان رفع " + errs.length + " خطا، انتشار ممکن نیست", "err");
      return;
    }
    if(this.live && this.botId){
      await this.saveNow();
      this.toast("چرخهٔ انتشار روی موتور واقعی اجرا می‌شود…", "");
      let d = await this._publishCall();
      /* اگر پرداخت استفاده شده ولی پرچمش خاموش است، پیشنهاد روشن‌کردن شفاف */
      if(d && d.status === "blocked"){
        const pay = (d.issues || []).find(i => i.code === "PERM.PAYMENTS_OFF");
        if(pay && !STModel.doc.meta.payments){
          this._offerPayments(() => this.publish());
          return;
        }
      }
      this.showPublishResult(d);
    } else {
      this.toast("در محیط نمونه‌اولیه انتشار واقعی انجام نمی‌شود؛ خروجی فایل را نگه دار", "");
    }
  },
  async _publishCall(){
    try{
      const r = await fetch("api/v2/bots/" + encodeURIComponent(this.botId) + "/publish", {
        method: "POST", headers: STReg._headers(), body: JSON.stringify({note: "انتشار از استودیو"}),
      });
      return await r.json();
    }catch(_){ return {ok: false, status: "failed", steps: [], issues: [{msg: "خطای شبکه"}]}; }
  },
  _offerPayments(retry){
    const body = document.createElement("div");
    body.innerHTML = "<p style='line-height:2;color:var(--tx2)'>در جریان این ربات «دریافت پرداخت» استفاده شده اما پرداخت در تنظیمات پروژه فعال نیست. چرخهٔ انتشار تا روشن‌شدنش باز است.</p>";
    const foot = document.createElement("div");
    foot.style.display = "flex"; foot.style.gap = "8px";
    const yes = document.createElement("button");
    yes.className = "btn btn-primary"; yes.textContent = "پرداخت را فعال کن و دوباره منتشر کن";
    yes.onclick = () => { STModel.setMeta({payments: true}); this.closeModal(); this.saveNow().then(retry); };
    const no = document.createElement("button");
    no.className = "btn"; no.textContent = "فعلاً نه";
    no.onclick = () => this.closeModal();
    foot.appendChild(yes); foot.appendChild(no);
    this.modal("فعال‌سازی پرداخت", body, foot);
  },
  showPublishResult(d){
    if(!d) return;
    const ok = d.status === "published";
    const body = document.createElement("div");
    const steps = (d.steps || []).map(s =>
      "<div class='tl-step" + (s.ok ? "'" : " err'") + "'><b>" + STForms.esc(s.step) + "</b><span>" +
      (s.ok ? "✓" : "✕") + " " + STForms.esc(s.detail || "") + "</span></div>").join("");
    const issues = (d.issues || []).map(i =>
      "<div class='iss' data-s='" + (i.severity === "error" ? "error" : "warn") + "'><span class='i-b'><b>" +
      STForms.esc(i.msg || "") + "</b><span>" + STForms.esc(i.code || "") + "</span></span></div>").join("");
    body.innerHTML =
      "<div style='font-weight:700;color:" + (ok ? "var(--ok,#3fb26f)" : "var(--err)") + ";margin-bottom:8px'>" +
      (ok ? "✔ نسخهٔ v" + (d.version || "?") + " منتشر شد" + (d.active ? " — ربات فعال است" : "") :
        "✕ انتشار باز شد (" + STForms.esc(d.status || "?") + ")") + "</div>" +
      (d.hint ? "<div class='help-t' style='margin-bottom:8px'>" + STForms.esc(d.hint) + "</div>" : "") +
      steps + (issues ? "<div style='margin-top:8px'><b style='font-size:12px'>بررسی‌ها:</b>" + issues + "</div>" : "");
    const foot = document.createElement("div");
    foot.style.display = "flex"; foot.style.gap = "8px";
    if(ok){
      const hist = document.createElement("button");
      hist.className = "btn"; hist.textContent = "تاریخچهٔ نسخه‌ها و بازگشت";
      hist.onclick = () => { this.closeModal(); this.showReleases(); };
      foot.appendChild(hist);
    }
    const close = document.createElement("button");
    close.className = "btn btn-primary"; close.textContent = "بستن";
    close.onclick = () => this.closeModal();
    foot.appendChild(close);
    this.modal("نتیجهٔ انتشار", body, foot);
  },
  async showReleases(){
    const body = document.createElement("div");
    body.innerHTML = '<div class="cs-empty">در حال دریافت…</div>';
    this.modal("تاریخچهٔ انتشار", body);
    try{
      const r = await fetch("api/v2/bots/" + encodeURIComponent(this.botId) + "/releases", {headers: STReg._headers()});
      const d = await r.json();
      const rel = d.releases || [];
      body.innerHTML = rel.length ? "" : '<div class="cs-empty">هنوز نسخه‌ای منتشر نشده.</div>';
      rel.reverse().forEach(x => {
        const row = document.createElement("div");
        row.className = "li";
        row.style.cssText = "display:flex;gap:8px;align-items:center;padding:8px 10px;border:1px solid var(--line);border-radius:8px;margin-bottom:6px;background:var(--bg2)";
        const st = {published: "منتشرشده", blocked: "مسدود", failed: "ناموفق", rolled_back: "بازگشته"}[x.status] || x.status;
        row.innerHTML = "<b>v" + x.version + "</b><span style='font-size:11px;color:var(--tx2)'>" + STForms.esc(st) +
          (x.note ? " · " + STForms.esc(x.note) : "") + " · " + new Date((x.created_at || 0) * 1000).toLocaleString("fa-IR") + "</span>" +
          (x.active ? " <span class='badge-new'>فعال</span>" : "");
        body.appendChild(row);
      });
      const foot = document.createElement("div");
      foot.style.display = "flex"; foot.style.gap = "8px"; foot.style.marginTop = "10px";
      const back = document.createElement("button");
      back.className = "btn btn-danger"; back.textContent = "بازگشت به نسخهٔ فعال قبلی";
      back.onclick = async () => {
        const r = await fetch("api/v2/bots/" + encodeURIComponent(this.botId) + "/rollback", {
          method: "POST", headers: STReg._headers(), body: JSON.stringify({reason: "بازگشت از استودیو"})});
        const d = await r.json().catch(() => ({}));
        if(d.ok){
          this.toast("به v" + d.to + " برگشتیم", "ok");
          this.closeModal();
          const doc = await this.loadFromServer(this.botId);
          if(doc){ STModel.load(doc); this.sel = []; this.renderAll(); setTimeout(() => STCanvas.fit(), 60); }
        } else { this.toast((d && d.error) || "بازگشت ممکن نشد", "err"); }
      };
      foot.appendChild(back);
      body.appendChild(foot);
    }catch(_){
      body.innerHTML = '<div class="cs-empty">خطا در دریافت تاریخچه.</div>';
    }
  },

  /* ═══════════ مودال‌ها ═══════════ */
  modal(title, bodyEl, footEl){
    this.closeModal();
    const sc = document.createElement("div");
    sc.className = "st-scrim";
    sc.onclick = () => this.closeModal();
    const m = document.createElement("div");
    m.className = "st-modal";
    m.setAttribute("role", "dialog");
    m.setAttribute("aria-modal", "true");
    m.setAttribute("aria-label", title);
    m.innerHTML = '<div class="m-hd"><h3>' + STForms.esc(title) + '</h3><button class="iconbtn m-x" aria-label="بستن">' + STForms.ic("x", 15) + "</button></div>";
    const bd = document.createElement("div");
    bd.className = "m-bd";
    if(typeof bodyEl === "string") bd.innerHTML = bodyEl; else bd.appendChild(bodyEl);
    m.appendChild(bd);
    if(footEl){ const ft = document.createElement("div"); ft.className = "m-ft"; ft.appendChild(footEl); m.appendChild(ft); }
    m.querySelector(".m-x").onclick = () => this.closeModal();
    document.body.appendChild(sc);
    document.body.appendChild(m);
    this._modal = [sc, m];
    const fi = m.querySelector("input,select,textarea,button");
    if(fi) fi.focus();
    return m;
  },
  closeModal(){ if(this._modal){ this._modal.forEach(x => x.remove()); this._modal = null; } },

  /* ═══════════ دستیار هوشمند اختیاری (لایهٔ کمکی — موتور مستقل از AI) ═══════════ */
  async aiStatus(){
    if(this._aiStatus && Date.now() - (this._aiStatusAt || 0) < 15000) return this._aiStatus;
    try{
      const r = await fetch("api/v2/ai/status", {headers: STReg._headers()});
      if(!r.ok) return null;
      this._aiStatus = await r.json(); this._aiStatusAt = Date.now();
      return this._aiStatus;
    }catch(_){ return null; }
  },
  async aiPanel(){
    const body = document.createElement("div");
    body.className = "ai-panel";
    body.innerHTML = '<div class="ai-load">در حال بررسی وضعیت دستیار…</div>';
    this.modal("دستیار هوشمند (اختیاری)", body);
    const st = await this.aiStatus(true);
    if(!st){ body.innerHTML = '<div class="ai-msg err">وضعیت دستیار در دسترس نیست؛ اتصال سرور را بررسی کن. ساخت دستی استودیو کامل کار می‌کند.</div>'; return; }
    this._aiStatus = st; this._aiStatusAt = Date.now();
    const head = document.createElement("div");
    head.className = "ai-head";
    if(!st.configured){
      head.innerHTML = '<div class="ai-msg">🟡 ارائه‌دهندهٔ هوش مصنوعی روی این سرور تنظیم نشده است — '
        + 'همهٔ قابلیت‌های استودیو (ساخت، ویرایش، شبیه‌سازی، دیباگ، انتشار) <b>بدون AI</b> کامل در دسترس‌اند.</div>';
      body.innerHTML = ""; body.appendChild(head); return;
    }
    /* تنظیمات: مدل + روشن/خاموش */
    const models = st.models && st.models.length ? st.models : ["(پیش‌فرض سرور)"];
    head.innerHTML =
      '<div class="ai-row"><span class="ai-dot ok"></span><b>فعال</b>'
      + '<label class="ai-toggle"><input type="checkbox" class="ai-en"' + (st.enabled ? " checked" : "") + '> روشن برای من</label>'
      + '<select class="ai-model" aria-label="مدل">' + models.map(m => '<option value="' + STForms.esc(m) + '"' + (m === st.model ? " selected" : "") + '>' + STForms.esc(m) + "</option>").join("") + "</select>"
      + '<span class="ai-usage">مصرف امروز: ' + (st.usage ? st.usage.count : 0) + "/" + (st.usage ? st.usage.limit : "?") + "</span></div>"
      + '<div class="ai-help">درخواستت را به زبان خودت بنویس؛ دستیار فقط «نقشهٔ ساخت» می‌دهد — پیش‌نمایش قابل ویرایش می‌گیری، پس از تأییدت از مسیر همان موتور اصلی اعمال و تست می‌شود. قابلیت پشتیبانی‌نشده صادقانه اعلام می‌شود.</div>';
    body.innerHTML = ""; body.appendChild(head);
    if(!st.enabled){
      const off = document.createElement("div");
      off.className = "ai-msg";
      off.innerHTML = 'دستیار از تنظیمات تو خاموش است. با فعال‌کردن «روشن برای من» دوباره در دسترس می‌شود؛ بقیهٔ استودیو بی‌تأثیر است.';
      body.appendChild(off);
    }
    const ta = document.createElement("textarea");
    ta.className = "ai-req"; ta.rows = 3;
    ta.placeholder = "مثلاً: یک ربات ثبت‌نام بساز که نام و شماره و ایمیل بگیرد، ایمیل تکراری نپذیرد و بعد از ثبت، رسید بفرستد…";
    body.appendChild(ta);
    const modeRow = document.createElement("div");
    modeRow.className = "ai-row ai-modes";
    modeRow.innerHTML = ['["add","افزودن قابلیت"]', '["fix","اصلاح ربات فعلی"]', '["create","طراحی از صفر"]']
      .map((x, i) => '<button type="button" class="btn btn-sm ai-mode" data-m="' + JSON.parse(x)[0] + '"' + (i === 0 ? " data-on=\"1\"" : "") + ">" + JSON.parse(x)[1] + "</button>").join("");
    body.appendChild(modeRow);
    const go = document.createElement("button");
    go.className = "btn btn-primary"; go.style.width = "100%";
    go.innerHTML = STForms.ic("ai", 14) + "طراحی کن";
    body.appendChild(go);
    const out = document.createElement("div");
    out.className = "ai-out"; body.appendChild(out);
    /* واگرد آخرین تغییر (دستی یا AI) */
    if(this.live && this.botId){
      const undo = document.createElement("button");
      undo.className = "btn btn-sm"; undo.style.cssText = "width:100%;margin-top:10px";
      undo.innerHTML = STForms.ic("undo", 13) + "بازگشت آخرین تغییر ذخیره‌شده";
      undo.onclick = async () => {
        try{
          const r = await fetch("api/v2/bots/" + encodeURIComponent(this.botId) + "/pdm/restore", {method: "POST", headers: STReg._headers()});
          const d = await r.json().catch(() => ({}));
          if(!r.ok){ this.toast(d.error || "بازگشت ناموفق بود", "err"); return; }
          const doc = await this.loadFromServer(this.botId);
          if(doc){ STModel.load(doc); this.renderAll(); setTimeout(() => STCanvas.fit(), 40); }
          this.toast("به نسخهٔ قبلی برگشت شد", "ok"); this.closeModal();
        }catch(_){ this.toast("خطای شبکه در بازگشت", "err"); }
      };
      body.appendChild(undo);
    }
    modeRow.querySelectorAll(".ai-mode").forEach(b => b.onclick = () => {
      modeRow.querySelectorAll(".ai-mode").forEach(x => x.removeAttribute("data-on"));
      b.setAttribute("data-on", "1");
    });
    head.querySelector(".ai-en").onchange = async e => {
      const r = await fetch("api/v2/ai/settings", {method: "POST", headers: STReg._headers(),
        body: JSON.stringify({enabled: e.target.checked})});
      if(r.ok){ this._aiStatus = null; this.aiPanel(); } else this.toast("تغییر تنظیم ناموفق بود", "err");
    };
    head.querySelector(".ai-model").onchange = async e => {
      const r = await fetch("api/v2/ai/settings", {method: "POST", headers: STReg._headers(),
        body: JSON.stringify({model: e.target.value})});
      if(r.ok) this.toast("مدل دستیار: " + e.target.value, "ok"); else this.toast("انتخاب مدل ناموفق بود", "err");
    };
    go.onclick = async () => {
      const req = ta.value.trim();
      if(!req){ this.toast("درخواست را بنویس", "err"); return; }
      const mode = (modeRow.querySelector('.ai-mode[data-on]') || {}).dataset?.m || "add";
      go.disabled = true; go.innerHTML = 'در حال طراحی…';
      out.innerHTML = '<div class="ai-load">دستیار در حال تحلیل درخواست و تطبیق با رجیستری واقعی است…</div>';
      try{
        const r = await fetch("api/v2/bots/" + encodeURIComponent(this.botId || "") + "/ai/plan", {method: "POST",
          headers: STReg._headers(), body: JSON.stringify({request: req, mode})});
        const d = await r.json().catch(() => ({}));
        go.disabled = false; go.innerHTML = STForms.ic("ai", 14) + "طراحی کن";
        if(!r.ok){ out.innerHTML = '<div class="ai-msg err">' + STForms.esc(d.error || "طرح‌سازی ناموفق بود") + "</div>"; return; }
        this.aiRenderResult(out, d);
      }catch(_){
        go.disabled = false; go.innerHTML = STForms.ic("ai", 14) + "طراحی کن";
        out.innerHTML = '<div class="ai-msg err">خطای شبکه در گفتگو با دستیار</div>';
      }
    };
  },
  aiRenderResult(out, d){
    out.innerHTML = "";
    this._aiDoc = d.doc || null;
    const sec = (cls, html) => { const el = document.createElement("div"); el.className = cls; el.innerHTML = html; out.appendChild(el); return el; };
    if(d.requirements && d.requirements.length)
      sec("ai-sec", "<b>نیازمندی‌های استخراج‌شده:</b> " + d.requirements.map(x => '<span class="chip">' + STForms.esc(x) + "</span>").join(""));
    if(d.ops && d.ops.applied && d.ops.applied.length){
      const counts = d.ops.applied.reduce((m, o) => { m[o.op] = (m[o.op] || 0) + 1; return m; }, {});
      const labels = {add_node: "نود تازه", set_settings: "ویرایش تنظیم", remove_node: "حذف",
                      reconnect: "تغییر اتصال", set_start: "تعیین شروع", set_command: "دستور"};
      sec("ai-sec", "<b>عملیات طرح:</b> " + Object.entries(counts).map(([k, v]) =>
        '<span class="chip ok">' + (labels[k] || k) + " ×" + v + "</span>").join(""));
    }
    if(d.data_model && d.data_model.length)
      sec("ai-sec", "<b>مدل داده:</b> " + d.data_model.map(t => '<span class="chip">جدول ' + STForms.esc(t.table || "") + " (" + (t.fields || []).length + " فیلد)</span>").join(""));
    (d.unsupported || []).forEach(u => sec("ai-warn", "🟡 <b>" + STForms.esc(u.want) + "</b> — " + STForms.esc(u.why) + (u.alternative && u.alternative !== "—" ? " · جایگزین: " + STForms.esc(u.alternative) : "")));
    if(d.ops && d.ops.rejected && d.ops.rejected.length)
      d.ops.rejected.forEach(x => sec("ai-warn", "🟠 بخشی از طرح رد شد: " + STForms.esc(x.reason || "")));
    (d.issues || []).forEach(i => sec("ai-err", "🔴 <b>" + STForms.esc(i.title || i.msg || "خطا") + "</b>" + (i.node ? " (نود " + STForms.esc(i.node) + ")" : "") + (i.hint ? " — " + STForms.esc(i.hint) : "")));
    if(d.message) sec("ai-msg", STForms.esc(d.message));
    if(d.ai) sec("ai-meta", "فراخوان مدل: " + (d.ai.calls || 1) + " · " + ((d.ai.elapsed_ms || 0) / 1000).toFixed(1) + " ثانیه" + (typeof d.ai.daily_left === "number" ? " · باقی‌ماندهٔ امروز: " + d.ai.daily_left : ""));
    if(d.ok && d.doc){
      const acts = document.createElement("div");
      acts.className = "ai-acts";
      const b1 = document.createElement("button");
      b1.className = "btn"; b1.innerHTML = "باز کردن پیش‌نمایش در بوم (قابل ویرایش)";
      b1.onclick = () => {
        STModel.load(JSON.parse(JSON.stringify(d.doc)));
        this._saved = false; this._dirty = true; this.renderAll();
        setTimeout(() => STCanvas.fit(), 40);
        this.closeModal(); this.toast("پیش‌نمایش دستیار در بوم باز شد — آزادانه ویرایش کن، بعد «اعمال و تست» یا ذخیرهٔ معمول", "ok");
      };
      const b2 = document.createElement("button");
      b2.className = "btn btn-primary"; b2.innerHTML = STForms.ic("play", 13) + "اعمال و اجرای آزمایشی";
      b2.onclick = () => this.aiApply(d.doc);
      acts.appendChild(b1); acts.appendChild(b2); out.appendChild(acts);
      if((d.issues || []).length) sec("ai-msg", "خطاها تا وقتی رفع نشوند، اعمال صورت نمی‌گیرد (جلوگیری از ذخیره/انتشار پروژهٔ ناقص).");
    }
  },
  async aiApply(doc){
    /* اعمال = همان مسیر ذخیرهٔ اصلی + تست واقعی موتور — پس از تأیید کاربر */
    const send = doc || STModel.doc;
    if(!send){ this.toast("سندی برای اعمال نیست", "err"); return; }
    this.toast("در حال اعمال و تست واقعی…", "");
    try{
      const r = await fetch("api/v2/bots/" + encodeURIComponent(this.botId) + "/ai/apply", {method: "POST",
        headers: STReg._headers(), body: JSON.stringify({doc: send})});
      const d = await r.json().catch(() => ({}));
      if(!r.ok){
        this.toast(d.error || "اعمال ناموفق بود", "err");
        if(d.issues && d.issues.length) this.aiPanel();
        return;
      }
      const fresh = await this.loadFromServer(this.botId);
      if(fresh){ STModel.load(fresh); this._dirty = false; this._saved = true; this.renderAll(); }
      this.closeModal();
      this.toast("اعمال شد و روی موتور واقعی تست شد — وضعیت: " + (d.run && d.run.status ? d.run.status : "؟"), "ok");
      this.openConsole("test");
    }catch(_){ this.toast("خطای شبکه در اعمال", "err"); }
  },

  showWelcome(){
    const body = document.createElement("div");
    body.innerHTML = "<p style='line-height:2;color:var(--tx2);margin-bottom:12px'>به استودیوی جدید خوش آمدی. سه راه برای شروع داری:</p>";
    const mk = (t, d, fn) => {
      const b = document.createElement("button");
      b.className = "btn";
      b.style.cssText = "display:flex;flex-direction:column;gap:2px;width:100%;text-align:start;padding:12px;margin-bottom:8px;align-items:flex-start";
      b.innerHTML = "<b style='font-size:13px'>" + t + "</b><span style='font-size:11px;color:var(--tx2);font-weight:400'>" + d + "</span>";
      b.onclick = fn;
      return b;
    };
    body.appendChild(mk("شروع خالی", "یک ربات خالی با یک پیام شروع بساز", () => {
      const id = STModel.addNode("ui.message", {title: "پیام خوش‌آمد", settings: {text: "سلام {name}! به ربات خوش آمدی."}, pos: {x: 100, y: 80}});
      STModel.setRuntime({start: id});
      this.closeModal(); this.select([id]); this.renderAll();
    }));
    body.appendChild(mk("نمونهٔ آموزشی (قهوه‌خانه)", "یک ربات کامل فروشگاهی با فرم، پرداخت و مسیر شرطی ببین", () => {
      STModel.load(STV1.fromV1(this.sampleConfig()));
      setTimeout(() => STCanvas.fit(), 60);
      this.closeModal(); this.renderAll();
      this.toast("نمونه بارگذاری شد؛ حالت خطایابی را امتحان کن", "ok");
    }));
    body.appendChild(mk("بارگذاری فایل پروژه", "فایل پشتیبان یا پروژهٔ قدیمی (فرمت v1) را باز کن", () => { this.closeModal(); this.importFile(); }));
    body.appendChild(mk("طراحی با دستیار هوشمند (اختیاری)", "درخواستت را به زبان خودت بنویس؛ پیش‌نمایش قابل ویرایش می‌گیری (نیاز به تنظیم ارائه‌دهندهٔ AI روی سرور)", () => { this.closeModal(); this.aiPanel(); }));
    if(this.live){
      body.appendChild(mk("ربات تازه (بدون هوش مصنوعی)", "یک پروژهٔ خالی رایگان بساز و همین‌جا در استودیو توسعه‌اش بده", async () => {
        const name = prompt("نام ربات:", "ربات تازه");
        if(name === null) return;
        try{
          const r = await fetch("api/bots/new", {method: "POST", headers: STReg._headers(),
            body: JSON.stringify({name: (name || "ربات تازه").slice(0, 30)})});
          const d = await r.json().catch(() => ({}));
          if(!r.ok){ this.toast(d.error || "ساخت ربات ناموفق بود", "err"); return; }
          const u = new URL(location.href);
          u.searchParams.set("bot", d.bot.id);
          location.href = u.toString();
        }catch(_){ this.toast("خطای شبکه در ساخت ربات", "err"); }
      }));
    }
    this.modal("شروع کار", body);
  },

  showEvents(pref){
    const body = document.createElement("div");
    const rt = STModel.doc.bot.runtime;
    /* فهرست رویدادهای فعلی */
    const list = document.createElement("div");
    list.className = "ledit";
    const addRow = (title, desc, onEdit, onDel) => {
      const li = document.createElement("div");
      li.className = "li";
      li.innerHTML = '<div class="c"><div class="li-t"><b>' + STForms.esc(title) + "</b></div><div class='li-d'>" + STForms.esc(desc) + "</div></div>";
      const ed = document.createElement("button");
      ed.className = "btn btn-sm"; ed.textContent = "ویرایش";
      ed.onclick = onEdit;
      const rm = document.createElement("button");
      rm.className = "rm"; rm.innerHTML = STForms.ic("trash", 13);
      rm.onclick = onDel;
      li.appendChild(ed); li.appendChild(rm);
      list.appendChild(li);
    };
    const nodeLabel = id => (STModel.node(id) ? STModel.node(id).title + " (" + id + ")" : "—");
    const rebuild = () => {
      list.innerHTML = "";
      addRow("شروع (/start)", rt.start ? nodeLabel(rt.start) : "تعیین نشده", () => editBinding("start"), () => STModel.setRuntime({start: null}));
      Object.entries(rt.commands).forEach(([cmd, id]) =>
        addRow("دستور /" + cmd, nodeLabel(id), () => editBinding("command", cmd), () => { const c = STClone(rt.commands); delete c[cmd]; STModel.setRuntime({commands: c}); }));
      if(rt.fallback) addRow("پیام ناشناخته", nodeLabel(rt.fallback), () => editBinding("text"), () => STModel.setRuntime({fallback: null}));
      STModel.doc.events.forEach(b => addRow(
        b.kind === "word" ? "ماشهٔ واژه‌ای" : b.kind,
        b.kind === "word" ? "«" + (b.match.words || []).join("، ") + "» در گروه" + (b.reply ? " → " + b.reply.slice(0, 40) : "") : "",
        () => editBinding(b.kind, b),
        () => STModel.removeBinding(b.id)));
      if(!rt.start && !Object.keys(rt.commands).length && !rt.fallback && !STModel.doc.events.length)
        list.innerHTML = '<div class="cs-empty">هیچ رویدادی تعریف نشده. با فرم زیر اضافه کن.</div>';
    };
    const editBinding = (kind, existing) => {
      this.closeModal();
      const b = existing && typeof existing === "object" ? existing : null;
      const cmdName = typeof existing === "string" ? existing : "";
      const box = document.createElement("div");
      const sel = STForms.nodeSelect(null, () => {}, {app: this}, "— انتخاب نود —");
      const fields = [];
      let html = "";
      if(kind === "start" || kind === "text"){
        html = '<div class="fld"><label>' + (kind === "start" ? "نود پذیرش /start" : "نود پاسخ به پیام ناشناخته") + ' <span class="req">*</span></label></div>';
      } else if(kind === "command"){
        html = '<div class="fld"><label>نام دستور (بدون /) <span class="req">*</span></label><input class="c-name" type="text" dir="ltr" value="' + STForms.esc(cmdName) + '" placeholder="help"></div>' +
          '<div class="fld"><label>نود مقصد <span class="req">*</span></label></div>';
      } else if(kind === "word"){
        html = '<div class="fld"><label>واژه‌ها (با کاما جدا کن؛ حداکثر ۱۰) <span class="req">*</span></label><input class="c-words" type="text" value="' + STForms.esc(b ? (b.match.words || []).join(", ") : "") + '" placeholder="رندوم, شانس"></div>' +
          '<div class="fld"><label>نوع تطبیق</label><select class="c-on"><option value="contains">شامل واژه</option><option value="exact">دقیقاً برابر</option><option value="starts">شروع با</option><option value="command">دستور گروهی</option></select></div>' +
          '<div class="fld"><label>پاسخ ربات در گروه (اختیاری)</label><textarea class="c-reply" rows="2">' + STForms.esc(b ? b.reply || "" : "{name} امتیاز گرفتی! مجموع: {points}") + "</textarea></div>" +
          '<div class="fld"><label>فاصلهٔ مجدد بین هر استفاده (ثانیه)</label><input class="c-cd" type="number" value="' + (b ? b.cooldown || 0 : 60) + '"></div>' +
          '<div class="fld"><label>عملیات هنگام ماشه</label><div class="c-ops"></div></div>' +
          '<div class="help-t">ماشهٔ گروهی روی پیام‌های اعضای گروه کار می‌کند؛ ربات باید ادمین گروه باشد یا Group Privacy خاموش باشد.</div>';
      } else if(kind === "webhook"){
        html = '<div class="help-t" style="margin-bottom:10px">وب‌هوک بیرونی در موتور نسخهٔ ۲ (فاز ۴B) به‌صورت Binding رسمی فعال می‌شود؛ فعلاً از تنظیمات اتصال‌های ربات فعلی استفاده می‌شود.</div>';
      }
      box.innerHTML = html + (kind !== "word" && kind !== "webhook" ? "" : "");
      /* جایگاه انتخاب نود */
      const selWrap = box.querySelector(".fld label") && (kind === "start" || kind === "text" || kind === "command") ? box.querySelectorAll(".fld")[kind === "command" ? 1 : 0] : null;
      if(selWrap){
        const s2 = STForms.nodeSelect(kind === "start" ? rt.start : kind === "text" ? rt.fallback : null, () => {}, {app: this}, "— انتخاب نود —");
        selWrap.appendChild(s2);
        fields.sel = s2;
      }
      if(kind === "word"){
        if(b){ box.querySelector(".c-on").value = b.match.on; }
        const opsBox = box.querySelector(".c-ops");
        opsBox.appendChild(STForms.opsEditor(b ? b.do : [], ops => { box._ops = ops; }, {app: this, toast: m => this.toast(m), pickOp: cb => this.pickOp(cb)}));
      }
      const foot = document.createElement("div");
      foot.style.display = "flex"; foot.style.gap = "8px";
      const save = document.createElement("button");
      save.className = "btn btn-primary"; save.textContent = "ذخیره رویداد";
      save.onclick = () => {
        if(kind === "start" || kind === "text"){
          const v = fields.sel.value;
          if(!v){ this.toast("یک نود انتخاب کن", "err"); return; }
          STModel.setRuntime(kind === "start" ? {start: v} : {fallback: v});
        } else if(kind === "command"){
          const name = box.querySelector(".c-name").value.trim().toLowerCase().replace(/[^a-z0-9_]/g, "");
          if(!name || !fields.sel.value){ this.toast("نام دستور و نود مقصد را کامل کن", "err"); return; }
          const c = STClone(STModel.doc.bot.runtime.commands); c[name] = fields.sel.value;
          STModel.setRuntime({commands: c});
        } else if(kind === "word"){
          const words = box.querySelector(".c-words").value.split(/[,،]+/).map(x => x.trim()).filter(Boolean).slice(0, 10);
          if(!words.length){ this.toast("حداقل یک واژه لازم است", "err"); return; }
          const payload = {
            id: b ? b.id : "bd_" + Date.now().toString(36), kind: "word", event: "tg.message.text",
            match: {on: box.querySelector(".c-on").value, words},
            workflow: "wf_main", priority: 50, cooldown: Number(box.querySelector(".c-cd").value) || 0, enabled: true,
            reply: box.querySelector(".c-reply").value, do: box._ops || [], filter: null, extras: {},
          };
          if(b) STModel.updateBinding(b.id, payload); else STModel.addBinding(payload);
        }
        this.closeModal();
        this.showEvents();
      };
      foot.appendChild(save);
      this.modal(({start: "رویداد شروع", command: "دستور سفارشی", text: "پیام ناشناخته", word: "ماشهٔ واژه‌ای گروه", webhook: "وب‌هوک بیرونی"})[kind] || "رویداد", box, foot);
    };
    rebuild();
    body.appendChild(list);
    /* افزودن */
    const addRow2 = document.createElement("div");
    addRow2.style.cssText = "display:flex;gap:8px;flex-wrap:wrap;margin-top:12px";
    [["start", "شروع"], ["command", "دستور"], ["text", "پیام ناشناخته"], ["word", "ماشهٔ گروه"], ["webhook", "وب‌هوک"]].forEach(([k, t]) => {
      const b = document.createElement("button");
      b.className = "btn btn-sm"; b.textContent = "+ " + t;
      b.onclick = () => editBinding(k);
      addRow2.appendChild(b);
    });
    body.appendChild(addRow2);
    this.modal("رویدادها و ماشه‌ها", body);
    if(pref) setTimeout(() => editBinding(pref), 30);
  },

  showData(){
    const d = STModel.doc.data;
    const body = document.createElement("div");
    const mk = (title, rowsHtml) => "<h4 style='font-size:12px;margin:12px 0 6px;color:var(--tx2)'>" + title + "</h4>" + rowsHtml;
    body.innerHTML =
      mk("متغیرهای کاربر (حداکثر ۴۰)", "") + '<div class="d-vars"></div><button class="btn btn-sm d-addv" style="margin-top:6px">+ متغیر</button>' +
      mk("متغیرهای مشترک همهٔ کاربران (حداکثر ۲۰)", "") + '<div class="d-globs"></div><button class="btn btn-sm d-addg" style="margin-top:6px">+ متغیر مشترک</button>' +
      mk("جداول داده (حداکثر ۶)", "") + '<div class="d-tabs"></div><button class="btn btn-sm d-addt" style="margin-top:6px">+ جدول</button>';
    const redraw = () => {
      const rv = body.querySelector(".d-vars");
      rv.innerHTML = Object.keys(d.vars).length ? "" : '<div class="help-t">متغیری اعلام نشده (هنگام ذخیره، متغیرهای استفاده‌شده خودکار اعلام می‌شوند).</div>';
      Object.entries(d.vars).forEach(([k, v]) => {
        const f = document.createElement("div");
        f.className = "fld";
        f.innerHTML = '<label>' + STForms.esc(k) + '</label>';
        const i = document.createElement("input"); i.type = "text"; i.value = v;
        i.onchange = () => { const nv = STClone(d.vars); nv[k] = i.value; STModel.updateData({vars: nv}); };
        f.appendChild(i);
        const rm = document.createElement("button");
        rm.className = "btn btn-sm btn-danger"; rm.textContent = "حذف"; rm.style.marginTop = "4px";
        rm.onclick = () => { const nv = STClone(d.vars); delete nv[k]; STModel.updateData({vars: nv}); setTimeout(() => this.showData(), 50); };
        f.appendChild(rm);
        rv.appendChild(f);
      });
      const rg = body.querySelector(".d-globs");
      rg.innerHTML = Object.keys(d.globals).length ? "" : '<div class="help-t">برای شمارنده‌های مشترک (رأی‌گیری، موجودی).</div>';
      Object.entries(d.globals).forEach(([k, v]) => {
        const f = document.createElement("div");
        f.className = "fld";
        f.innerHTML = "<label>" + STForms.esc(k) + "</label>";
        const i = document.createElement("input"); i.type = "text"; i.value = v;
        i.onchange = () => { const nv = STClone(d.globals); nv[k] = i.value; STModel.updateData({globals: nv}); };
        f.appendChild(i);
        rg.appendChild(f);
      });
      const rt = body.querySelector(".d-tabs");
      rt.innerHTML = d.tables.length ? "" : '<div class="help-t">جدولی نیست. جدول برای فرم‌ها، لیست‌ها و جستجو استفاده می‌شود.</div>';
      d.tables.forEach((t, ti) => {
        const li = document.createElement("div");
        li.className = "li";
        li.style.cssText = "display:flex;gap:8px;align-items:center;padding:8px 10px;border:1px solid var(--line);border-radius:8px;margin-bottom:6px;background:var(--bg2)";
        li.innerHTML = "<b>" + STForms.esc(t.title || t.name) + "</b><span style='font-size:10.5px;color:var(--tx3)'>" + STForms.esc(t.name) + " · " + (t.scope === "shared" ? "مشترک" : "کاربر") + " · " + (t.fields || []).length + " فیلد</span>";
        const rm = document.createElement("button");
        rm.className = "rm"; rm.innerHTML = STForms.ic("trash", 13);
        rm.onclick = () => { const nt = STClone(d.tables); nt.splice(ti, 1); STModel.updateData({tables: nt}); setTimeout(() => this.showData(), 50); };
        li.appendChild(rm);
        rt.appendChild(li);
      });
    };
    redraw();
    body.querySelector(".d-addv").onclick = () => {
      const k = prompt("نام متغیر (انگلیسی کوچک و _):", "");
      if(!k) return;
      if(!ST_VAR_RE.test(k) || STReg.builtins.includes(k)){ this.toast("نام متغیر معتبر نیست", "err"); return; }
      const nv = STClone(d.vars); nv[k] = ""; STModel.updateData({vars: nv}); setTimeout(() => this.showData(), 50);
    };
    body.querySelector(".d-addg").onclick = () => {
      const k = prompt("نام متغیر مشترک:", "");
      if(!k) return;
      if(!ST_VAR_RE.test(k)){ this.toast("نام متغیر معتبر نیست", "err"); return; }
      const nv = STClone(d.globals); nv[k] = "0"; STModel.updateData({globals: nv}); setTimeout(() => this.showData(), 50);
    };
    body.querySelector(".d-addt").onclick = () => {
      if(d.tables.length >= STReg.limits.tables){ this.toast("سقف جدول‌های پلن فعلی پر است", "err"); return; }
      const name = prompt("نام انگلیسی جدول (مثل orders):", "");
      if(!name || !ST_ID_RE.test(name)){ this.toast("نام جدول معتبر نیست", "err"); return; }
      const title = prompt("عنوان فارسی جدول:", name) || name;
      const nt = STClone(d.tables);
      nt.push({name, title, scope: "user", fields: [{name: "item", type: "text", required: true, max: 200}]});
      STModel.updateData({tables: nt}); setTimeout(() => this.showData(), 50);
    };
    this.modal("متغیرها و جداول داده", body);
  },

  showStaff(){
    const s = STModel.doc.settings;
    const body = document.createElement("div");
    body.innerHTML = '<div class="fld"><label>شناسه‌های عددی کارکنان (با کاما؛ حداکثر ۵)</label><input class="s-staff" type="text" dir="ltr" value="' + STForms.esc((((s.desk || {}).staff) || []).join(", ")) + '" placeholder="123456789, 987654321"></div>' +
      '<div class="fld"><label>پیام بستن تیکت</label><textarea class="s-closed" rows="2">' + STForms.esc((s.desk || {}).closed || "تیکت شما بسته شد. ممنون!") + "</textarea></div>" +
      '<div class="help-t">پاسخ کاربران از نودهای «میز پشتیبانی» به کارکنان می‌رسد و پاسخ آن‌ها به کاربر برمی‌گردد.</div>';
    const foot = document.createElement("button");
    foot.className = "btn btn-primary"; foot.textContent = "ذخیره";
    foot.onclick = () => {
      const staff = body.querySelector(".s-staff").value.split(/[,،]+/).map(x => x.trim()).filter(Boolean).slice(0, 5);
      STModel.doc.settings.desk = {staff, closed: body.querySelector(".s-closed").value};
      this.markDraft(); this.closeModal(); this.toast("کارکنان ذخیره شد", "ok");
    };
    this.modal("میز پشتیبانی — کارکنان", body, foot);
  },

  pickOp(cb){
    const body = document.createElement("div");
    body.style.cssText = "display:grid;grid-template-columns:1fr 1fr;gap:8px";
    Object.entries(ST_OPS).forEach(([k, o]) => {
      const b = document.createElement("button");
      b.className = "btn";
      b.style.cssText = "flex-direction:column;gap:1px;align-items:flex-start;padding:9px";
      b.innerHTML = "<b style='font-size:12px'>" + STForms.esc(o.fa) + "</b><span style='font-size:10px;color:var(--tx2);font-weight:400'>" + (o.v2 || k) + (o.compat === "pdm2" ? " · نسخه ۲" : "") + "</span>";
      b.onclick = () => { this.closeModal(); cb(k); };
      body.appendChild(b);
    });
    this.modal("انتخاب عملیات", body);
  },

  /* ═══════════ موبایل و عمومی ═══════════ */
  toggleDrawer(which){ this.root.dataset.panel === which ? this.closeDrawers() : this.openDrawer(which); },
  openDrawer(which){
    this.closeDrawers();
    this._openedAt = Date.now();
    this.root.dataset.panel = which;
    this.scrim.hidden = false;
    const el = which === "pal" ? this.palette : this.inspector;
    el.dataset.open = "true";
  },
  closeDrawers(){
    if(!this.root.dataset.panel) return;
    this.root.dataset.panel = "";
    this.scrim.hidden = true;
    this.palette.dataset.open = "false";
    this.inspector.dataset.open = "false";
  },
  toast(msg, kind){
    const t = document.createElement("div");
    t.className = "t";
    t.dataset.k = kind || "";
    t.textContent = msg;
    this.toastEl.appendChild(t);
    setTimeout(() => { t.style.opacity = "0"; t.style.transition = "opacity .3s"; setTimeout(() => t.remove(), 320); }, 2600);
    while(this.toastEl.children.length > 3) this.toastEl.firstChild.remove();
  },
  bindGlobalKeys(){
    window.addEventListener("keydown", e => {
      const mod = e.ctrlKey || e.metaKey;
      if(mod && e.key.toLowerCase() === "s"){ e.preventDefault(); this.saveNow(); this.toast(this.live ? "در سرور ذخیره شد" : "به‌صورت محلی ذخیره شد", "ok"); }
      if(mod && e.key.toLowerCase() === "f" && this.mode !== "simple"){ e.preventDefault(); (this.palette.querySelector("input") || {}).focus?.(); this.openDrawer("pal"); }
      if(e.key === "Escape"){ this.closeModal(); this.closeDrawers(); }
    });
    window.addEventListener("beforeunload", e => {
      if(this._dirty){ e.preventDefault(); e.returnValue = ""; }
    });
  },

  /* ═══════════ نمونهٔ آموزشی — پروژهٔ v1 واقعی (تست سازگاری قدیمی) ═══════════ */
  sampleConfig(){
    return {
      name: "قهوه‌خانه آزادی",
      start: "welcome",
      fallback: "help",
      commands: {menu: "welcome", help: "help"},
      vars: {city: "", points: "0", coffee: "", size: "", name2: ""},
      globals: {votes: "0"},
      nodes: {
        welcome: {
          title: "منوی خوش‌آمد",
          text: "سلام {name}! ☕ به قهوه‌خانه آزادی خوش آمدی.\nبرای شروع یکی از گزینه‌ها را انتخاب کن:",
          buttons: [[{text: "سفارش قهوه", goto: "order"}, {text: "منو و قیمت‌ها", goto: "menu"}], [{text: "پشتیبانی", goto: "support"}]],
        },
        menu: {
          title: "منو و قیمت‌ها",
          text: "📋 منوی امروز:\n· اسپرسو ۲۵ هزار تومان\n· لاته ۳۵ هزار تومان\n· کاپوچینو ۳۰ هزار تومان\n\nامتیاز شما: {points}",
          buttons: [[{text: "سفارش می‌دهم", goto: "order"}], [{text: "بازگشت", goto: "welcome"}]],
        },
        order: {
          title: "فرم سفارش",
          text: "لطفاً سفارشت را کامل کن:",
          fields: ["اسمت چیه؟", "چه قهوه‌ای می‌خوری؟ (اسپرسو/لاته/کاپوچینو)", "شهرت برای ارسال؟"],
          save: ["name2", "coffee", "city"],
          types: ["text", "text", "text"],
          done: "عالی {name2}! سفارش «{coffee}» ثبت شد و به شهر {city} ارسال می‌شود. 🚚",
          next: "pay",
        },
        pay: {
          title: "پرداخت و ثبت",
          text: "سفارش آماده است. با پرداخت ستاره‌ای تلگرام نهایی کن یا امتیاز بگیر:",
          buttons: [[{text: "⭑ پرداخت ۵۰ ستاره", pay: {stars: 50, title: "سفارش قهوه", desc: "پرداخت سفارش {coffee}", goto: "done_pay"}}, {text: "فعلاً نه", goto: "welcome"}]],
          do: [{op: "add", var: "points", value: "1-5"}],
        },
        done_pay: {
          title: "پرداخت موفق",
          text: "پرداختت انجام شد {name2}! ☕ سفارشت در راه است.\nامتیاز فعلی: {points}",
          buttons: [[{text: "بازگشت به منو", goto: "welcome"}]],
        },
        support: {
          title: "پشتیبانی",
          text: "سؤال یا مشکلی داری؟ همین‌جا بنویس تا تیم پشتیبانی جواب بده:",
          ask: true, ticket: true, tag: "فروش",
          done: "تیکتت ثبت شد! به‌زودی پاسخ می‌گیری. 🎫",
          next: "welcome",
        },
        help: {
          title: "راهنما",
          text: "این ربات نمونهٔ آموزشی استودیوی آزادی است.\n/start شروع · /menu منو · /help راهنما",
          buttons: [[{text: "شروع", goto: "welcome"}]],
        },
      },
      group: {triggers: [
        {on: "contains", words: ["رندوم"], do: [{op: "add", var: "points", value: "1-10"}], reply: "{name} امتیاز شانسی گرفتی! مجموع: {points}", cooldown: 60},
      ]},
    };
  },
};

/* سند مدل برای موتور آزمایشی (همان STModel.doc؛ تابع جدا برای شفافیت قرارداد) */
function STV1safeDoc(){ return STModel.doc; }
