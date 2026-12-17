/* ═══════════════════════════════════════════════════════════════════
   forms.js — فرم پویای تنظیمات نود بر اساس settings_schema رجیستری
   ویژگی‌های الزامی فاز ۳: فرم پویا، توضیحات قابل فهم، مقادیر پیش‌فرض
   معتبر، اعتبارسنجی فوری، نمایش اجباری‌ها، وابستگی تنظیمات (show_if)،
   راهنمای کوتاه، پیش‌نمایش.
═══════════════════════════════════════════════════════════════════ */
"use strict";

const STForms = {
  _focused: null,   /* حفظ فوکوس هنگام به‌روزرسانی */

  el(tag, cls, html){
    const e = document.createElement(tag);
    if(cls) e.className = cls;
    if(html !== undefined) e.innerHTML = html;
    return e;
  },
  ic(name, size){
    const s = size || 16;
    return '<svg viewBox="0 0 24 24" width="' + s + '" height="' + s + '" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + (STIC[name] || STIC.box) + "</svg>";
  },
  esc(s){ return String(s === undefined || s === null ? "" : s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c])); },

  /* ─────────── رندر کل اینسپکتور نود ─────────── */
  render(node, root, ctx){
    root.innerHTML = "";
    const T = STReg.type(node.type);
    if(!T){ root.appendChild(this.el("div", "ins-empty", "<p>نوع نود ناشناخته است.</p>")); return; }

    /* بخش تنظیمات بر اساس شِما */
    if((T.schema || []).length){
      const sec = this.el("div", "ins-sec");
      sec.appendChild(this.el("h4", null, this.ic("gear", 13) + "تنظیمات"));
      (T.schema || []).forEach(f => sec.appendChild(this.field(node, f, ctx)));
      root.appendChild(sec);
    }

    /* عملیات ورودی (on_entry) */
    const secOps = this.el("div", "ins-sec");
    secOps.appendChild(this.el("h4", null, this.ic("play", 13) + "عملیات پیش از اجرا" + '<span class="h-int">اختیاری</span>'));
    secOps.appendChild(this.opsEditor(node.on_entry || [], ops => {
      STModel.updateNode(node.id, {on_entry: ops});
    }, ctx));
    root.appendChild(secOps);

    /* خروجی‌ها */
    const secOut = this.el("div", "ins-sec");
    secOut.appendChild(this.el("h4", null, this.ic("router", 13) + "خروجی‌ها"));
    if(T.ports.auto){
      const routes = (node.outputs || []).filter(p => p.mode === "auto" && p.kind !== "body");
      const box = this.el("div", "ledit");
      routes.forEach((p, i) => box.appendChild(this.portRow(node, p, i, ctx)));
      const add = this.el("button", "add", this.ic("plus", 12) + " مسیر شرطی جدید");
      add.onclick = () => {
        if((node.outputs || []).filter(p => p.mode === "auto" && p.kind !== "body").length >= STReg.limits.route){
          ctx.toast("حداکثر " + STReg.limits.route + " مسیر شرطی مجاز است", "err"); return;
        }
        STModel.addPort(node.id, {id: "r_" + Date.now().toString(36), mode: "auto", kind: "goto", when: {var: "", op: "==", value: ""}, goto: null});
      };
      box.appendChild(add);
      secOut.appendChild(this.el("div", "fld", '<label>مسیرهای خودکار <span class="opt">به‌ترتیب ارزیابی می‌شوند</span></label>'));
      secOut.appendChild(box);
    }
    if(T.ports.user){
      const btns = (node.outputs || []).filter(p => p.mode === "user");
      const box = this.el("div", "ledit");
      btns.forEach((p, i) => box.appendChild(this.portRow(node, p, i, ctx)));
      const add = this.el("button", "add", this.ic("plus", 12) + " دکمهٔ جدید");
      add.onclick = () => this.addUserPort(node, ctx);
      box.appendChild(add);
      secOut.appendChild(this.el("div", "fld", '<label>دکمه‌ها <span class="opt">حداکثر ۶ ردیف × ۳ دکمه</span></label>'));
      secOut.appendChild(box);
    }
    if(T.ports.next){
      const f = this.el("div", "fld");
      f.innerHTML = '<label>' + this.esc(T.ports.next) + '</label>';
      f.appendChild(this.nodeSelect(node.next, v => STModel.updateNode(node.id, {next: v || null}), ctx, "— پایان جریان —"));
      secOut.appendChild(f);
    }
    if(!T.ports.auto && !T.ports.user && !T.ports.next)
      secOut.appendChild(this.el("div", "help-t", "این نود خروجی ندارد؛ جریان پس از آن پایان می‌یابد."));
    root.appendChild(secOut);

    /* ظاهر استودیو (تجملی؛ در خروجی پروژه می‌ماند) */
    const secC = this.el("div", "ins-sec");
    secC.appendChild(this.el("h4", null, this.ic("note", 13) + "یادداشت و قاب"));
    const fnote = this.el("div", "fld");
    fnote.innerHTML = '<label>یادداشت <span class="opt">فقط در استودیو</span></label>';
    const inNote = this.el("textarea");
    inNote.rows = 2; inNote.value = node.note || "";
    inNote.oninput = () => { this._deb(node.id, "note", () => STModel.updateNode(node.id, {note: inNote.value})); };
    fnote.appendChild(inNote);
    secC.appendChild(fnote);
    const ff = this.el("div", "fld");
    ff.innerHTML = "<label>رنگ قاب</label>";
    const segc = this.el("div", "seg2");
    ["", "red", "green", "blue", "amber", "violet"].forEach(c => {
      const b = this.el("button", null, c === "" ? "بدون رنگ" : {red:"قرمز",green:"سبز",blue:"آبی",amber:"کهربایی",violet:"بنفش"}[c]);
      b.setAttribute("aria-pressed", String(node.frame === c));
      b.onclick = () => { STModel.updateNode(node.id, {frame: c}); };
      segc.appendChild(b);
    });
    ff.appendChild(segc);
    secC.appendChild(ff);
    root.appendChild(secC);

    /* پیش‌نمایش */
    const pv = this.previewOf(node);
    if(pv){
      const secP = this.el("div", "ins-sec");
      secP.appendChild(this.el("h4", null, this.ic("eye", 13) + "پیش‌نمایش"));
      const pvb = this.el("div", "pv-msg");
      pvb.innerHTML = pv;
      secP.appendChild(pvb);
      const btns = (node.outputs || []).filter(p => p.mode === "user");
      if(btns.length){
        const bb = this.el("div", "pv-btns");
        btns.forEach(p => bb.appendChild(this.el("span", "pv-btn", this.esc(p.label))));
        secP.appendChild(bb);
      }
      root.appendChild(secP);
    }
  },

  /* متن پیش‌نمایش با متغیرهای رنگی */
  previewOf(node){
    const t = node.settings && node.settings.text;
    if(!t) return null;
    return this.esc(t).replace(/\{([a-zA-Z_][a-zA-Z0-9_]*(\|[^}]*)?)\}/g, '<span class="ph">{$1}</span>');
  },

  /* ─────────── فیلد بر اساس شِما ─────────── */
  field(node, f, ctx){
    const wrap = this.el("div", "fld");
    wrap.dataset.k = f.k;
    if(f.show_if && !node.settings[f.show_if]) wrap.dataset.dep = "off";
    const lb = '<label>' + this.esc(f.label) + (f.req ? ' <span class="req" title="الزامی">*</span>' : ' <span class="opt">(اختیاری)</span>') + "</label>";
    wrap.innerHTML = lb;
    const ctl = this.el("div", "ctl");
    const v = node.settings[f.k];
    const set = val => { this._deb(node.id + "." + f.k, null, () => STModel.setSetting(node.id, f.k, val)); };

    switch(f.type){
      case "textarea": {
        const ta = this.el("textarea");
        ta.value = v === undefined ? "" : v;
        ta.oninput = () => set(ta.value);
        ctl.appendChild(ta);
        break;
      }
      case "number": {
        const i = this.el("input");
        i.type = "number"; i.value = v === undefined ? (f.def !== undefined ? f.def : "") : v;
        if(f.min !== undefined) i.min = f.min;
        if(f.max !== undefined) i.max = f.max;
        i.oninput = () => set(i.value === "" ? "" : Number(i.value));
        ctl.appendChild(i);
        break;
      }
      case "bool": {
        const sw = this.el("label", "switch");
        const cb = document.createElement("input");
        cb.type = "checkbox"; cb.checked = !!v;
        cb.onchange = () => STModel.setSetting(node.id, f.k, cb.checked);
        sw.appendChild(cb);
        sw.appendChild(this.el("span", "tr"));
        sw.appendChild(document.createTextNode(f.help || ""));
        ctl.appendChild(sw);
        break;
      }
      case "select": {
        const s = this.el("select");
        const opts = f.src === "games" ? STReg._gamesOpts() : (f.options || []);
        if(!f.req) s.appendChild(new Option("— انتخاب کنید —", ""));
        opts.forEach(o => s.appendChild(new Option(o.t, o.v)));
        s.value = v || "";
        s.onchange = () => STModel.setSetting(node.id, f.k, s.value);
        ctl.appendChild(s);
        break;
      }
      case "fields": {
        ctl.appendChild(this.fieldsEditor(Array.isArray(v) ? v : [], fields => STModel.setSetting(node.id, f.k, fields), ctx));
        break;
      }
      case "ops": {
        ctl.appendChild(this.opsEditor(Array.isArray(v) ? v : [], ops => STModel.setSetting(node.id, f.k, ops), ctx));
        break;
      }
      case "channels": {
        const chs = Array.isArray(v) ? v : ["", "", ""];
        const box = this.el("div");
        const redraw = () => {
          box.innerHTML = "";
          chs.forEach((c, i) => {
            const r = this.el("div", "fld");
            r.innerHTML = '<label>کانال ' + (i + 1) + ' <span class="opt">مثل @channel</span></label>';
            const inp = this.el("input"); inp.type = "text"; inp.value = c;
            inp.oninput = () => { chs[i] = inp.value.trim(); set(chs.slice()); };
            r.appendChild(inp);
            box.appendChild(r);
          });
        };
        redraw();
        ctl.appendChild(box);
        break;
      }
      case "board": {
        const b = v && typeof v === "object" ? v : {};
        const r1 = this.el("div", "fld");
        r1.innerHTML = "<label>متغیر رتبه‌بندی</label>";
        const i1 = this.el("input"); i1.type = "text"; i1.value = b.var || "";
        i1.oninput = () => { b.var = i1.value.trim(); set(Object.keys(b).length ? b : null); };
        r1.appendChild(i1);
        const r2 = this.el("div", "fld");
        r2.innerHTML = "<label>تعداد برترین‌ها</label>";
        const i2 = this.el("input"); i2.type = "number"; i2.value = b.top || 10;
        i2.oninput = () => { b.top = Number(i2.value) || 10; set(b); };
        r2.appendChild(i2);
        ctl.appendChild(r1); ctl.appendChild(r2);
        break;
      }
      case "listattach": {
        const b = v && typeof v === "object" ? v : {};
        const tables = (STModel.doc.data.tables || []).map(t => ({v: t.name, t: t.title || t.name}));
        const r1 = this.el("div", "fld");
        r1.innerHTML = "<label>جدول داده</label>";
        const s1 = this.el("select");
        s1.appendChild(new Option("— بدون پیوست —", ""));
        tables.forEach(t => s1.appendChild(new Option(t.t, t.v)));
        if(!tables.length) s1.appendChild(new Option("(اول یک جدول بسازید — بخش داده)", "__none__"));
        s1.value = b.table || "";
        s1.onchange = () => { if(s1.value === "__none__") return; b.table = s1.value || null; if(!b.table) set(null); else set(b); };
        r1.appendChild(s1);
        const r2 = this.el("div", "fld");
        r2.innerHTML = "<label>قالب هر ردیف</label>";
        const i2 = this.el("input"); i2.type = "text"; i2.value = b.line || "#{n} · {item}";
        i2.oninput = () => { b.line = i2.value; if(b.table) set(b); };
        r2.appendChild(i2);
        const r3 = this.el("div", "fld");
        r3.innerHTML = "<label>دامنه</label>";
        const s3 = this.el("select");
        s3.appendChild(new Option("فقط ردیف‌های خود کاربر", "my"));
        s3.appendChild(new Option("همهٔ ردیف‌های مشترک", "all"));
        s3.value = b.scope || "my";
        s3.onchange = () => { b.scope = s3.value; if(b.table) set(b); };
        r3.appendChild(s3);
        ctl.appendChild(r1); ctl.appendChild(r2); ctl.appendChild(r3);
        break;
      }
      case "workflow": {
        const s = this.el("select");
        s.appendChild(new Option("— انتخاب جریان —", ""));
        STModel.doc.workflows.forEach(w => { if(w.id !== STModel.wfId) s.appendChild(new Option(w.title + " (" + w.id + ")", w.id)); });
        s.value = v || "";
        s.onchange = () => STModel.setSetting(node.id, f.k, s.value || null);
        ctl.appendChild(s);
        if(STModel.doc.workflows.length < 2){
          const h = this.el("div", "help-t", "هنوز زیرجریانی نداری؛ از نوار «جریان‌ها» بالای بوم یکی بساز تا اینجا انتخاب شود.");
          ctl.appendChild(h);
        }
        break;
      }
      case "tables": {
        /* فهرست سفید جداول برای ابزارهای عامل هوشمند */
        const cur = Array.isArray(v) ? v.slice() : [];
        const box = this.el("div", "tbl-chips");
        const redraw = () => {
          box.innerHTML = "";
          const tables = (STModel.doc.data.tables || []).map(t => t.name);
          if(!tables.length){ box.appendChild(this.el("div", "help-t", "جدولی در سند نیست؛ در «متغیرها و جداول» بساز. جدول‌های موجود در سرور را هم می‌توانی دستی تایپ کنی.")); }
          tables.forEach(t => {
            const on = cur.includes(t);
            const chip = this.el("button", "chip" + (on ? " on" : ""), this.esc(t));
            chip.type = "button";
            chip.onclick = () => {
              const i = cur.indexOf(t);
              if(i >= 0) cur.splice(i, 1);
              else if(cur.length < (f.max || 3)){ cur.push(t); }
              else { ctx.toast("حداکثر " + (f.max || 3) + " جدول مجاز است", "err"); return; }
              STModel.setSetting(node.id, f.k, cur.slice());
              redraw();
            };
            box.appendChild(chip);
          });
        };
        redraw();
        ctl.appendChild(box);
        break;
      }
      case "media": {
        const row = this.el("div");
        row.style.cssText = "display:flex;gap:6px;align-items:center";
        const i = this.el("input");
        i.type = "text"; i.dir = "ltr"; i.value = v === undefined || v === null ? "" : v;
        i.placeholder = "شناسهٔ رسانه از کتابخانه";
        i.oninput = () => set(i.value);
        const pick = this.el("button", "btn btn-sm", this.ic("image", 12) + " از کتابخانه");
        pick.type = "button";
        pick.onclick = () => this.mediaModal(id => { i.value = id; STModel.setSetting(node.id, f.k, id); });
        row.appendChild(i); row.appendChild(pick);
        ctl.appendChild(row);
        break;
      }
      default: { /* text / url / var */
        const i = this.el("input");
        i.type = "text";
        if(f.type === "url") i.dir = "ltr";
        i.value = v === undefined || v === null ? "" : v;
        i.oninput = () => set(i.value);
        ctl.appendChild(i);
      }
    }
    wrap.appendChild(ctl);
    if(f.help) wrap.appendChild(this.el("div", "help-t", this.esc(f.help)));
    const err = this.el("div", "err-t");
    err.hidden = true;
    wrap.appendChild(err);
    wrap._showErr = msg => { err.textContent = msg; err.hidden = !msg; wrap.classList.toggle("invalid", !!msg); };
    return wrap;
  },

  /* به‌روزرسانی خطاهای فیلدها پس از اعتبارسنجی */
  refreshErrors(node, root){
    (root.querySelectorAll(".fld[data-k]")).forEach(w => {
      const k = w.dataset.k;
      const f = ((STReg.type(node.type) || {}).schema || []).find(x => x.k === k);
      const err = (node.valid && node.valid.issues || []).find(i => i.sev === "error" && i.field === k);
      if(w._showErr) w._showErr(err ? err.msg : "");
      if(f && f.show_if) w.dataset.dep = node.settings[f.show_if] ? "on" : "off";
    });
  },

  /* ─────────── ویرایشگر سؤال‌های فرم ─────────── */
  fieldsEditor(fields, onChange, ctx){
    const box = this.el("div", "ledit");
    const redraw = () => {
      box.innerHTML = "";
      if(!fields.length) box.appendChild(this.el("div", "cs-empty", "هنوز سؤالی نیست."));
      fields.forEach((q, i) => {
        const it = this.el("div", "li");
        const head = this.el("div", "li-t");
        head.appendChild(this.el("span", "grip", "⋮⋮"));
        head.appendChild(this.el("b", null, "سؤال " + (i + 1)));
        const del = this.el("button", "rm", this.ic("trash", 13));
        del.onclick = () => { fields.splice(i, 1); onChange(fields); };
        const x = this.el("div", "li-x");
        const fq = this.el("div", "fld");
        fq.innerHTML = "<label>متن سؤال</label>";
        const iq = this.el("input"); iq.type = "text"; iq.value = q.q || "";
        iq.oninput = () => { q.q = iq.value; this._deb("f" + i, null, () => onChange(fields)); };
        fq.appendChild(iq);
        const fsave = this.el("div", "fld");
        fsave.innerHTML = '<label>ذخیره در متغیر <span class="opt">مثل city</span></label>';
        const isv = this.el("input"); isv.type = "text"; isv.dir = "ltr"; isv.value = q.save || "";
        isv.oninput = () => { q.save = isv.value.trim(); this._deb("fs" + i, null, () => onChange(fields)); };
        fsave.appendChild(isv);
        const fty = this.el("div", "fld");
        fty.innerHTML = "<label>نوع پاسخ</label>";
        const st = this.el("select");
        [["text","متن"],["number","عدد"],["phone","شماره تماس"],["email","ایمیل"],["photo","عکس (الزامی)"],["photo_optional","عکس (اختیاری)"]]
          .forEach(([v, t]) => st.appendChild(new Option(t, v)));
        st.value = q.type || "text";
        st.onchange = () => { q.type = st.value; onChange(fields); };
        fty.appendChild(st);
        const updn = this.el("div", null);
        updn.style.cssText = "display:flex;gap:6px;margin-top:4px";
        const up = this.el("button", "btn btn-sm", "بالا");
        up.disabled = i === 0;
        up.onclick = () => { [fields[i-1], fields[i]] = [fields[i], fields[i-1]]; onChange(fields); };
        const dn = this.el("button", "btn btn-sm", "پایین");
        dn.disabled = i === fields.length - 1;
        dn.onclick = () => { [fields[i+1], fields[i]] = [fields[i], fields[i+1]]; onChange(fields); };
        updn.appendChild(up); updn.appendChild(dn);
        x.appendChild(fq); x.appendChild(fsave); x.appendChild(fty); x.appendChild(updn);
        it.appendChild(head); it.appendChild(del); it.appendChild(this.el("div", "c", null));
        it.querySelector(".c").appendChild(x);
        box.appendChild(it);
      });
      const add = this.el("button", "add", this.ic("plus", 12) + " سؤال جدید");
      add.onclick = () => {
        if(fields.length >= STReg.limits.fields){ ctx.toast("حداکثر " + STReg.limits.fields + " سؤال مجاز است", "err"); return; }
        fields.push({q: "", save: "", type: "text", skip: ""});
        onChange(fields);
      };
      box.appendChild(add);
    };
    redraw();
    box._refresh = redraw;
    return box;
  },

  /* ─────────── ویرایشگر عملیات (ops) ─────────── */
  opsEditor(ops, onChange, ctx){
    const box = this.el("div", "ledit");
    const redraw = () => {
      box.innerHTML = "";
      if(!ops.length) box.appendChild(this.el("div", "cs-empty", "عملیاتی تعریف نشده."));
      ops.forEach((o, i) => {
        const R = STReg.ops[o.op] || {};
        const it = this.el("div", "li");
        const head = this.el("div", "li-t");
        head.appendChild(this.el("span", "grip", "⋮⋮"));
        head.appendChild(this.el("b", null, this.esc(R.fa || o.op)));
        if(R.compat === "pdm2") head.appendChild(this.el("span", "badge-new", "نسخه ۲"));
        head.appendChild(this.el("span", "kdot", null)).style.background = {pure:"#3ecf8e",natural:"#e5b356",keyed:"#4da3ff",atomic:"#7c5cff"}[R.cls] || "#999";
        const del = this.el("button", "rm", this.ic("trash", 13));
        del.onclick = () => { ops.splice(i, 1); onChange(ops); };
        const x = this.el("div", "li-x");
        /* آرگومان‌ها بر اساس نوع عملیات */
        (R.args || []).forEach(a => {
          const f = this.el("div", "fld");
          let lb = {var: "متغیر", value: "مقدار", table: "جدول", game: "بازی", minutes: "زمان (دقیقه)", url: "نشانی https", emoji: "ایموجی تاس", price: "قیمت پایه", plan: "پلن (مثل vip)", days: "روزها", data: "دادهٔ ردیف"}[a] || a;
          f.innerHTML = "<label>" + this.esc(lb) + "</label>";
          let inp;
          if(a === "game"){
            inp = this.el("select");
            STReg._gamesOpts().forEach(g => inp.appendChild(new Option(g.t, g.v)));
            inp.value = o.game || "quiz";
            inp.onchange = () => { o.game = inp.value; onChange(ops); };
          } else if(a === "table"){
            inp = this.el("select");
            (STModel.doc.data.tables || []).forEach(t => inp.appendChild(new Option(t.title || t.name, t.name)));
            if(!(STModel.doc.data.tables || []).length) inp.appendChild(new Option("(جدولی نیست)", ""));
            inp.value = o.table || "";
            inp.onchange = () => { o.table = inp.value; onChange(ops); };
          } else if(a === "var"){
            inp = this.el("input"); inp.type = "text"; inp.dir = "ltr"; inp.value = o[a] || "";
            inp.oninput = () => { o[a] = inp.value.trim(); this._deb("op" + i + a, null, () => onChange(ops)); };
          } else {
            inp = a === "data" ? this.el("textarea") : this.el("input");
            if(a === "url") inp.dir = "ltr";
            inp.value = o[a] !== undefined ? (typeof o[a] === "object" ? JSON.stringify(o[a]) : o[a]) : "";
            inp.oninput = () => { o[a] = inp.value; this._deb("op" + i + a, null, () => onChange(ops)); };
          }
          f.appendChild(inp);
          x.appendChild(f);
        });
        if(o.op === "remind"){
          const f = this.el("div", "fld");
          f.innerHTML = "<label>پس از یادآوری برو به</label>";
          f.appendChild(this.nodeSelect(o.goto, v => { o.goto = v || null; onChange(ops); }, ctx, "— بدون پرش —"));
          x.appendChild(f);
        }
        it.appendChild(head); it.appendChild(del);
        const c = this.el("div", "c"); c.appendChild(x);
        it.appendChild(c);
        box.appendChild(it);
      });
      const add = this.el("button", "add", this.ic("plus", 12) + " عملیات جدید");
      add.onclick = () => {
        if(ops.length >= STReg.limits.ops){ ctx.toast("حداکثر " + STReg.limits.ops + " عملیات مجاز است", "err"); return; }
        ctx.pickOp(kind => { ops.push(this.newOp(kind)); onChange(ops); });
      };
      box.appendChild(add);
    };
    redraw();
    box._refresh = redraw;
    return box;
  },

  newOp(kind){
    const o = {op: kind};
    (ST_OPS[kind].args || []).forEach(a => { if(a === "days") o.days = 30; else if(a === "minutes") o.minutes = 60; });
    return o;
  },

  /* ─────────── ردیف پورت (دکمه/مسیر) ─────────── */
  portRow(node, port, idx, ctx){
    const it = this.el("div", "li");
    const isUser = port.mode === "user";
    const head = this.el("div", "li-t");
    head.appendChild(this.el("span", "grip", "⋮⋮"));
    const kd = isUser
      ? '<span class="kdot" style="background:var(--accent)"></span>'
      : '<span class="kdot" style="background:var(--warn)"></span>';
    head.innerHTML += kd + "<b>" + this.esc(isUser ? (port.label || "دکمه") : "شرط " + (idx + 1)) + "</b>";
    head.appendChild(this.el("span", "li-d", isUser
      ? (STReg.btnKind(port.kind) || {fa: port.kind}).fa + (port.target ? " → " + port.target : "")
      : STReg.condText(port.when)));
    const del = this.el("button", "rm", this.ic("trash", 13));
    del.onclick = () => STModel.removePort(node.id, port.id);
    const c = this.el("div", "c");
    const x = this.el("div", "li-x"); x.hidden = true;
    const tog = this.el("button", "btn btn-sm", "ویرایش");
    let open = false;
    tog.onclick = () => { open = !open; x.hidden = !open; tog.textContent = open ? "بستن" : "ویرایش"; };
    c.appendChild(tog);

    if(isUser){
      /* برچسب */
      const fl = this.el("div", "fld");
      fl.innerHTML = "<label>برچسب دکمه <span class=\"req\">*</span></label>";
      const il = this.el("input"); il.type = "text"; il.value = port.label || "";
      il.oninput = () => { this._deb("pl" + port.id, null, () => STModel.updatePort(node.id, port.id, {label: il.value})); };
      fl.appendChild(il);
      x.appendChild(fl);
      /* نوع دکمه */
      const fk = this.el("div", "fld");
      fk.innerHTML = "<label>عملکرد</label>";
      const sk = this.el("select");
      STReg.btnsSnapshot().forEach(b => sk.appendChild(new Option(b.fa, b.k)));
      sk.value = port.kind || "goto";
      sk.onchange = () => STModel.updatePort(node.id, port.id, {kind: sk.value, target: null});
      fk.appendChild(sk);
      x.appendChild(fk);
      /* مقصد بر اساس نوع */
      const ft = this.el("div", "fld");
      const kind = port.kind;
      if(kind === "goto"){
        ft.innerHTML = "<label>برو به بخش</label>";
        ft.appendChild(this.nodeSelect(port.target, v => STModel.updatePort(node.id, port.id, {target: v || null}), ctx, "— انتخاب نود —"));
      } else if(kind === "pay"){
        ft.innerHTML = "<label>تنظیمات پرداخت</label>";
        const pay = port.pay || {stars: 1, title: "", desc: "", text: "", goto: null};
        const g = (lb, key, type) => {
          const r = this.el("div", "fld");
          r.innerHTML = "<label>" + lb + "</label>";
          const i2 = this.el("input"); i2.type = type || "text"; i2.value = pay[key] !== undefined ? pay[key] : "";
          i2.oninput = () => { pay[key] = type === "number" ? Number(i2.value) : i2.value; this._deb("pay" + port.id + key, null, () => STModel.updatePort(node.id, port.id, {pay: STClone(pay)})); };
          r.appendChild(i2);
          return r;
        };
        ft.appendChild(g("مبلغ (ستاره)", "stars", "number"));
        ft.appendChild(g("عنوان فاکتور", "title"));
        ft.appendChild(g("توضیح فاکتور", "desc"));
        const fg = this.el("div", "fld");
        fg.innerHTML = "<label>پس از پرداخت موفق</label>";
        fg.appendChild(this.nodeSelect(pay.goto, v => { pay.goto = v || null; STModel.updatePort(node.id, port.id, {pay: STClone(pay)}); }, ctx, "— بدون پرش —"));
        ft.appendChild(fg);
      } else if(["url", "channel"].includes(kind)){
        ft.innerHTML = "<label>" + (kind === "channel" ? "آیدی کانال (مثل @channel)" : "لینک (https)") + "</label>";
        const i2 = this.el("input"); i2.type = "text"; i2.dir = "ltr"; i2.value = port.target || "";
        i2.oninput = () => { this._deb("pt" + port.id, null, () => STModel.updatePort(node.id, port.id, {target: i2.value.trim()})); };
        ft.appendChild(i2);
      } else if(["alert", "copy", "share", "inline"].includes(kind)){
        ft.innerHTML = "<label>" + {alert: "متن پاپ‌آپ", copy: "متن قابل کپی", share: "متن هم‌رسانی", inline: "عبارت جستجو"}[kind] + "</label>";
        const i2 = this.el("textarea"); i2.rows = 2; i2.value = port.target || "";
        i2.oninput = () => { this._deb("pt" + port.id, null, () => STModel.updatePort(node.id, port.id, {target: i2.value})); };
        ft.appendChild(i2);
      } else { ft.innerHTML = "<div class='help-t'>این دکمه مقصدی نمی‌گیرد.</div>"; }
      x.appendChild(ft);
      /* شرط نمایش */
      const fw = this.el("div", "fld");
      fw.innerHTML = '<label>نمایش فقط وقتی <span class="opt">اختیاری</span></label>';
      fw.appendChild(this.condEditor(port.when, v => STModel.updatePort(node.id, port.id, {when: v}), 0));
      x.appendChild(fw);
      /* گیت عضویت */
      if(["goto", "alert", "pay"].includes(port.kind)){
        const fg = this.el("div", "fld");
        fg.innerHTML = '<label>عضویت اجباری در کانال‌ها <span class="opt">اختیاری</span></label>';
        const gc = this.el("input"); gc.type = "text"; gc.dir = "ltr";
        gc.value = ((port.gate || {}).channels || []).join(", ");
        gc.oninput = () => { this._deb("pg" + port.id, null, () => STModel.updatePort(node.id, port.id, {gate: {channels: gc.value.split(/[,،\s]+/).filter(Boolean)}})); };
        fg.appendChild(gc);
        x.appendChild(fg);
      }
      /* کیبورد پایین */
      const fkb = this.el("div", "fld");
      const sw = this.el("label", "switch");
      const cb = document.createElement("input"); cb.type = "checkbox"; cb.checked = port.kb === "reply";
      cb.onchange = () => STModel.updatePort(node.id, port.id, {kb: cb.checked ? "reply" : "inline"});
      sw.appendChild(cb); sw.appendChild(this.el("span", "tr"));
      sw.appendChild(document.createTextNode("نمایش در کیبورد پایین چت"));
      fkb.appendChild(sw);
      x.appendChild(fkb);
      /* عملیات روی دکمه */
      if(["goto", "alert", "pay"].includes(port.kind)){
        const fo = this.el("div", "fld");
        fo.innerHTML = "<label>عملیات هنگام کلیک</label>";
        fo.appendChild(this.opsEditor(port.ops || [], ops => STModel.updatePort(node.id, port.id, {ops}), ctx));
        x.appendChild(fo);
      }
    } else {
      /* مسیر خودکار: شرط + مقصد */
      const fc = this.el("div", "fld");
      fc.innerHTML = "<label>شرط</label>";
      fc.appendChild(this.condEditor(port.when, v => STModel.updatePort(node.id, port.id, {when: v}), 0));
      x.appendChild(fc);
      const fg = this.el("div", "fld");
      fg.innerHTML = "<label>برو به بخش</label>";
      fg.appendChild(this.nodeSelect(port.goto, v => STModel.updatePort(node.id, port.id, {goto: v || null}), ctx, "— انتخاب نود —"));
      x.appendChild(fg);
    }
    c.appendChild(x);
    it.appendChild(head); it.appendChild(del); it.appendChild(c);
    return it;
  },

  addUserPort(node, ctx){
    const btns = (node.outputs || []).filter(p => p.mode === "user");
    const rows = new Set(btns.map(p => { const m = /^btn_(\d+)_/.exec(p.id); return m ? +m[1] : -1; }));
    let r = 0; while(rows.has(r)) r++;
    const cols = new Set(btns.filter(p => p.id.startsWith("btn_" + r + "_")).map(p => { const m = /_(\d+)$/.exec(p.id); return m ? +m[1] : -1; }));
    let cIdx = 0; while(cols.has(cIdx)) cIdx++;
    if(cIdx >= STReg.limits.buttons[1]){ ctx.toast("هر ردیف حداکثر ۳ دکمه دارد؛ ردیف جدید بسازید", "err"); return; }
    if(r >= STReg.limits.buttons[0]){ ctx.toast("حداکثر ۶ ردیف دکمه مجاز است", "err"); return; }
    STModel.addPort(node.id, {id: "btn_" + r + "_" + cIdx, mode: "user", kind: "goto", label: "دکمهٔ جدید", target: null, ops: []});
  },

  /* ─────────── ویرایشگر شرط (ورق + گروه all/any تا عمق ۳) ─────────── */
  condEditor(cond, onChange, depth){
    const box = this.el("div");
    const renderLeaf = (c) => {
      const row = this.el("div", null);
      row.style.cssText = "display:flex;gap:5px;align-items:center;flex-wrap:wrap";
      const iv = this.el("input"); iv.type = "text"; iv.dir = "ltr"; iv.style.width = "86px";
      iv.placeholder = "متغیر"; iv.value = (c && c.var) || "";
      iv.oninput = () => { c = c || {}; c.var = iv.value.trim(); this._deb("cv", null, () => onChange(c.var || c.op ? c : null)); };
      const so = this.el("select"); so.style.width = "auto";
      SNAPSHOT.if.forEach(o => so.appendChild(new Option(o.fa, o.k)));
      so.value = (c && c.op) || "==";
      so.onchange = () => { c = c || {}; c.op = so.value; onChange(c); };
      const ival = this.el("input"); ival.type = "text"; ival.style.width = "90px"; ival.placeholder = "مقدار";
      ival.value = (c && c.value !== undefined ? c.value : "") || "";
      const noVal = ["empty", "filled", "sub"].includes(so.value);
      ival.hidden = noVal;
      ival.oninput = () => { c = c || {}; c.value = ival.value; this._deb("cval", null, () => onChange(c)); };
      so.onchange = () => { c.op = so.value; ival.hidden = ["empty", "filled", "sub"].includes(so.value); onChange(c); };
      row.appendChild(iv); row.appendChild(so); row.appendChild(ival);
      return row;
    };
    const render = (c) => {
      box.innerHTML = "";
      if(c && (c.all || c.any)){
        const head = this.el("div", null, null);
        head.style.cssText = "display:flex;gap:6px;align-items:center;margin-bottom:6px";
        const s = this.el("select");
        s.appendChild(new Option("همهٔ شرط‌ها برقرار باشند", "all"));
        s.appendChild(new Option("حداقل یکی برقرار باشد", "any"));
        s.value = c.all ? "all" : "any";
        s.onchange = () => {
          const list = c.all || c.any || [];
          onChange({[s.value]: list});
        };
        head.appendChild(s);
        if(depth < STReg.limits.cond_depth - 1){
          const add = this.el("button", "btn btn-sm", this.ic("plus", 11) + " شرط");
          add.onclick = () => {
            const list = c.all || c.any || [];
            if(list.length >= STReg.limits.cond_list) return;
            list.push({var: "", op: "==", value: ""});
            onChange({[c.all ? "all" : "any"]: list});
          };
          head.appendChild(add);
        }
        const flat = this.el("button", "btn btn-sm", "ساده کن");
        flat.onclick = () => {
          const list = c.all || c.any || [];
          const first = list[0];
          onChange(first && !first.all && !first.any ? first : null);
        };
        head.appendChild(flat);
        box.appendChild(head);
        const list = c.all || c.any || [];
        list.forEach((sub, i) => {
          const row = this.el("div", null);
          row.style.cssText = "display:flex;gap:5px;align-items:flex-start;margin-bottom:5px;padding-inline-start:10px;border-inline-start:2px solid var(--line)";
          const inner = sub && (sub.all || sub.any) ? render(sub) : renderLeaf(sub);
          const rm = this.el("button", "rm", this.ic("x", 12));
          rm.style.cssText = "width:22px;height:22px;display:grid;place-items:center;color:var(--tx3)";
          rm.onclick = () => { list.splice(i, 1); onChange(list.length ? {[c.all ? "all" : "any"]: list} : null); };
          row.appendChild(rm);
          const w = this.el("div"); w.style.flex = "1"; w.appendChild(inner);
          row.appendChild(w);
          box.appendChild(row);
        });
      } else {
        box.appendChild(renderLeaf(c));
        if(depth === 0){
          const adv = this.el("button", "btn btn-sm", "شرط ترکیبی");
          adv.style.marginTop = "6px";
          adv.onclick = () => onChange({all: [c || {var: "", op: "==", value: ""}, {var: "", op: "==", value: ""}]});
          box.appendChild(adv);
        }
      }
    };
    render(cond);
    return box;
  },

  /* ─────────── انتخاب رسانه از کتابخانه (/api/media) ─────────── */
  mediaModal(onPick){
    const esc = this.esc.bind(this);
    const close = () => { [sc, m].forEach(x => x.remove()); };
    const sc = document.createElement("div");
    sc.className = "st-scrim";
    sc.onclick = close;
    const m = document.createElement("div");
    m.className = "st-modal media-modal";
    m.setAttribute("role", "dialog");
    m.setAttribute("aria-modal", "true");
    m.setAttribute("aria-label", "کتابخانهٔ رسانه");
    m.innerHTML = '<div class="m-hd"><h3>' + this.ic("image", 14) + 'کتابخانهٔ رسانه</h3><button class="iconbtn m-x" aria-label="بستن">' + this.ic("x", 15) + "</button></div>";
    const bd = document.createElement("div");
    bd.className = "m-bd";
    bd.innerHTML = '<div class="cs-empty">در حال دریافت…</div>';
    m.appendChild(bd);
    m.querySelector(".m-x").onclick = close;
    document.body.appendChild(sc);
    document.body.appendChild(m);
    const KIND_FA = {photo: "عکس", animation: "گیف", video: "ویدیو", audio: "موسیقی", voice: "ویس", document: "فایل"};
    fetch("api/media", {headers: STReg._headers()}).then(r => r.json()).then(d => {
      const items = (d && d.media) || [];
      bd.innerHTML = "";
      if(!items.length){ bd.innerHTML = '<div class="cs-empty">کتابخانه خالی است؛ از بخش «رسانه» داشبورد فایل بارگذاری کن.</div>'; return; }
      const grid = this.el("div", "media-grid");
      items.forEach(it => {
        const cell = document.createElement("button");
        cell.type = "button";
        cell.className = "media-cell";
        cell.title = (it.name || "") + " · " + (KIND_FA[it.kind] || "فایل");
        const isImg = it.kind === "photo" || it.kind === "animation";
        cell.innerHTML = (isImg && it.url ? '<img src="' + esc(it.url) + '" alt="" loading="lazy">' : '<span class="mk">' + this.ic(it.kind === "document" ? "file" : "image", 22) + "</span>") +
          "<small>" + esc((it.name || "").slice(0, 18)) + "</small>";
        cell.onclick = () => { onPick(it.id); close(); };
        grid.appendChild(cell);
      });
      bd.appendChild(grid);
      const none = this.el("button", "btn btn-sm", "بدون رسانه");
      none.style.marginTop = "10px";
      none.onclick = () => { onPick(""); close(); };
      bd.appendChild(none);
    }).catch(() => { bd.innerHTML = '<div class="cs-empty">دریافت کتابخانه ناموفق بود (فقط در حالت زنده در دسترس است).</div>'; });
  },

  /* ─────────── مودال کمکی عمومی (فرم‌های مستقل) ─────────── */
  miniModal(title, bodyEl, footEls){
    const sc = document.createElement("div");
    sc.className = "st-scrim";
    const m = document.createElement("div");
    m.className = "st-modal";
    m.setAttribute("role", "dialog");
    m.setAttribute("aria-modal", "true");
    m.setAttribute("aria-label", title);
    m.innerHTML = '<div class="m-hd"><h3>' + this.esc(title) + '</h3><button class="iconbtn m-x" aria-label="بستن">' + this.ic("x", 15) + "</button></div>";
    const bd = document.createElement("div");
    bd.className = "m-bd";
    if(typeof bodyEl === "string") bd.innerHTML = bodyEl; else bd.appendChild(bodyEl);
    m.appendChild(bd);
    if(footEls && footEls.length){
      const ft = document.createElement("div");
      ft.className = "m-ft";
      footEls.forEach(x => ft.appendChild(x));
      m.appendChild(ft);
    }
    const close = () => { [sc, m].forEach(x => x.remove()); };
    m.querySelector(".m-x").onclick = close;
    sc.onclick = close;
    document.body.appendChild(sc);
    document.body.appendChild(m);
    m._close = close;
    return m;
  },

  /* ─────────── انتخاب نود ─────────── */
  nodeSelect(val, onChange, ctx, placeholder){
    const s = this.el("select");
    s.appendChild(new Option(placeholder || "— انتخاب کنید —", ""));
    Object.values(STModel.nodes).forEach(n => {
      if(ctx && ctx.nodeId === n.id) return;
      s.appendChild(new Option(n.title + " (" + n.id + ")", n.id));
    });
    s.value = val || "";
    s.onchange = () => onChange(s.value || null);
    return s;
  },

  /* debounce یکپارچه برای تایپ */
  _deb(key, _unused, fn){
    if(!this._debs) this._debs = {};
    clearTimeout(this._debs[key]);
    this._debs[key] = setTimeout(fn, 280);
  },
};

/* گزینه‌های بازی از رجیستری */
STReg._gamesOpts = function(){ return SNAPSHOT.games.map(g => ({v: g.k, t: g.fa})); };
STReg.btnsSnapshot = function(){ return SNAPSHOT.btns; };
