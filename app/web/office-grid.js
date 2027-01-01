/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 归墟 v0.10.0 · 表格编辑器（xlsx，类 Excel）与数据表编辑器（xlsx，字段类型 + 下拉 + 视图） */
'use strict';
(function () {
  const OE = window.OfficeEditors = window.OfficeEditors || {};

  function nid(p) { return (p || 'x') + '_' + Math.random().toString(36).slice(2, 10); }
  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function colName(c) { let s = ''; while (c > 0) { const m = (c - 1) % 26; s = String.fromCharCode(65 + m) + s; c = Math.floor((c - 1) / 26); } return s; }
  function colIdx(s) { let n = 0; s = String(s || '').toUpperCase(); for (let i = 0; i < s.length; i++) n = n * 26 + (s.charCodeAt(i) - 64); return n; }
  function refOf(r, c) { return colName(c) + r; }
  function parseRef(ref) { const m = /^([A-Z]{1,2})([1-9]\d{0,2})$/.exec(String(ref || '').toUpperCase()); return m ? { r: +m[2], c: colIdx(m[1]) } : null; }

  /* ======================================================================
     表格编辑器（sheet）
     ====================================================================== */
  const NF_OPTS = [['general', '常规'], ['number', '数值 0.00'], ['integer', '整数 1,234'], ['currency', '货币 ¥'], ['percent', '百分比'], ['date', '日期'], ['text', '文本']];
  const FS_OPTS = [10, 11, 12, 14, 16, 18, 20, 24];
  const FONT_DEFAULT = 12;

  /* ---------- 公式求值（SUM / AVERAGE / MIN / MAX / COUNT / COUNTA / ROUND / ABS / INT / IF / AND / OR / NOT / CONCAT / LEN / TODAY） ---------- */
  function tokenize(src) {
    const out = []; let i = 0; const s = String(src || '');
    while (i < s.length) {
      const ch = s[i];
      if (/\s/.test(ch)) { i++; continue; }
      if (/[0-9.]/.test(ch)) { let j = i; while (j < s.length && /[0-9.]/.test(s[j])) j++; const txt = s.slice(i, j); if (!/^\d*\.?\d+$/.test(txt)) throw new Error('bad number'); out.push({ t: 'num', v: parseFloat(txt) }); i = j; continue; }
      if (ch === '"') { let j = i + 1, str = ''; while (j < s.length) { if (s[j] === '"') { if (s[j + 1] === '"') { str += '"'; j += 2; continue; } break; } str += s[j++]; } out.push({ t: 'str', v: str }); i = j + 1; continue; }
      if (/[A-Za-z_$]/.test(ch)) {
        const rest = s.slice(i);
        const m = /^\$?([A-Za-z]{1,3})\$?(\d+)(?:\s*:\s*\$?([A-Za-z]{1,3})\$?(\d+))?/.exec(rest);
        if (m) {
          const c1 = colIdx(m[1]), r1 = parseInt(m[2], 10);
          if (c1 >= 1 && c1 <= 60 && r1 >= 1) {
            if (m[3]) { const c2 = colIdx(m[3]), r2 = parseInt(m[4], 10); out.push({ t: 'range', r1: Math.min(r1, r2), c1: Math.min(c1, c2), r2: Math.max(r1, r2), c2: Math.max(c1, c2) }); }
            else out.push({ t: 'ref', r: r1, c: c1 });
            i += m[0].length; continue;
          }
        }
        let j = i + 1; while (j < s.length && /[A-Za-z0-9_]/.test(s[j])) j++;
        out.push({ t: 'id', v: s.slice(i, j).toUpperCase() }); i = j; continue;
      }
      const two = s.slice(i, i + 2);
      if (two === '<>' || two === '<=' || two === '>=') { out.push({ t: 'op', v: two }); i += 2; continue; }
      if ('+-*/^&%(),:<>=!'.indexOf(ch) >= 0) { out.push({ t: 'op', v: ch }); i++; continue; }
      throw new Error('bad char ' + ch);
    }
    return out;
  }
  function num(v) {
    if (Array.isArray(v)) v = v.length ? v[0] : 0;
    if (v == null || v === '') return 0;
    if (typeof v === 'boolean') return v ? 1 : 0;
    if (typeof v === 'number') { if (!isFinite(v)) throw new Error('num'); return v; }
    const s = String(v).trim().replace(/,/g, '');
    if (s !== '' && !isNaN(Number(s))) return Number(s);
    throw new Error('num');
  }
  function toStr(v) {
    if (Array.isArray(v)) v = v.length ? v[0] : '';
    if (v == null) return '';
    if (typeof v === 'boolean') return v ? 'TRUE' : 'FALSE';
    if (typeof v === 'number') return String(Math.round(v * 1e10) / 1e10);
    return String(v);
  }
  function flatten(args) { const out = []; (args || []).forEach(a => { if (Array.isArray(a)) out.push.apply(out, a); else out.push(a); }); return out; }
  function numList(args) { return flatten(args).filter(v => typeof v === 'number' || (typeof v === 'string' && v.trim() !== '' && !isNaN(Number(v)))).map(v => Number(v)).filter(v => isFinite(v)); }
  function truthy(v) { if (Array.isArray(v)) v = v.length ? v[0] : 0; if (typeof v === 'boolean') return v; if (typeof v === 'number') return v !== 0; const s = String(v == null ? '' : v).toUpperCase(); return !(s === '' || s === '0' || s === 'FALSE'); }
  function callFunc(name, args) {
    const A = args[0], B = args[1];
    switch (name) {
      case 'SUM': return numList(args).reduce((a, b) => a + b, 0);
      case 'AVERAGE': case 'AVG': { const l = numList(args); if (!l.length) throw new Error('div0'); return l.reduce((a, b) => a + b, 0) / l.length; }
      case 'MIN': { const l = numList(args); return l.length ? Math.min.apply(null, l) : 0; }
      case 'MAX': { const l = numList(args); return l.length ? Math.max.apply(null, l) : 0; }
      case 'COUNT': return numList(args).length;
      case 'COUNTA': return flatten(args).filter(v => v !== null && v !== '' && v !== undefined).length;
      case 'ROUND': return Math.round(num(A) * Math.pow(10, Math.trunc(num(B || 0)))) / Math.pow(10, Math.trunc(num(B || 0)));
      case 'ABS': return Math.abs(num(A));
      case 'INT': return Math.floor(num(A));
      case 'SQRT': return Math.sqrt(num(A));
      case 'IF': return truthy(A) ? B : (args.length > 2 ? args[2] : false);
      case 'AND': return flatten(args).every(truthy);
      case 'OR': return flatten(args).some(truthy);
      case 'NOT': return !truthy(A);
      case 'CONCAT': case 'CONCATENATE': return flatten(args).map(toStr).join('');
      case 'LEN': return toStr(A).length;
      case 'LEFT': return toStr(A).slice(0, Math.max(0, Math.trunc(num(B || 1))));
      case 'RIGHT': { const n = Math.max(0, Math.trunc(num(B || 1))); const s = toStr(A); return n ? s.slice(-n) : ''; }
      case 'TODAY': { const d = new Date(); const p = n => String(n).padStart(2, '0'); return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()); }
      default: throw new Error('unknown fn ' + name);
    }
  }

  function evalFormula(src, ctx) {
    const tokens = tokenize(src.replace(/^=/, ''));
    let pos = 0;
    const peek = () => tokens[pos], next = () => tokens[pos++];
    const expect = v => { const t = next(); if (!t || t.t !== 'op' || t.v !== v) throw new Error('expected ' + v); };
    function cellRef(r, c, inRange) {
      const raw = ctx.raw(r, c);
      if (raw === '' || raw == null) return inRange ? null : 0;
      if (typeof raw === 'string' && raw.charAt(0) === '=' && raw.length > 1) return ctx.evalAt(r, c);
      if (typeof raw === 'number') return raw;
      if (typeof raw === 'string') { const n = Number(raw.trim()); if (raw.trim() !== '' && isFinite(n) && !inRange) return n; return raw; }
      return raw;
    }
    function primary() {
      const t = next(); if (!t) throw new Error('unexpected end');
      if (t.t === 'num' || t.t === 'str') return t.v;
      if (t.t === 'ref') return cellRef(t.r, t.c, false);
      if (t.t === 'range') { const arr = []; if ((t.r2 - t.r1 + 1) * (t.c2 - t.c1 + 1) > 20000) throw new Error('range too big'); for (let r = t.r1; r <= t.r2; r++) for (let c = t.c1; c <= t.c2; c++) arr.push(cellRef(r, c, true)); return arr; }
      if (t.t === 'id') {
        if (peek() && peek().t === 'op' && peek().v === '(') {
          next(); const args = [];
          if (!(peek() && peek().t === 'op' && peek().v === ')')) { args.push(expr()); while (peek() && peek().t === 'op' && peek().v === ',') { next(); args.push(expr()); } }
          expect(')'); return callFunc(t.v, args);
        }
        if (t.v === 'TRUE') return true; if (t.v === 'FALSE') return false;
        throw new Error('unknown name ' + t.v);
      }
      if (t.t === 'op' && t.v === '(') { const v = expr(); expect(')'); return v; }
      if (t.t === 'op' && t.v === '-' ) { const v = unary(); return -num(v); }
      if (t.t === 'op' && t.v === '+' ) { const v = unary(); return num(v); }
      throw new Error('bad token');
    }
    function postfix() { let v = primary(); while (peek() && peek().t === 'op' && peek().v === '%') { next(); v = num(v) / 100; } return v; }
    function power() { const l = postfix(); if (peek() && peek().t === 'op' && peek().v === '^') { next(); const r = unary(); return Math.pow(num(l), num(r)); } return l; }
    function unary() { const t = peek(); if (t && t.t === 'op' && (t.v === '-' || t.v === '+')) { next(); const v = unary(); return t.v === '-' ? -num(v) : num(v); } return power(); }
    function mul() { let l = unary(); while (peek() && peek().t === 'op' && (peek().v === '*' || peek().v === '/')) { const op = next().v; const r = unary(); if (op === '*') l = num(l) * num(r); else { const d = num(r); if (d === 0) throw new Error('div0'); l = num(l) / d; } } return l; }
    function add() { let l = mul(); while (peek() && peek().t === 'op' && (peek().v === '+' || peek().v === '-')) { const op = next().v; const r = mul(); l = op === '+' ? num(l) + num(r) : num(l) - num(r); } return l; }
    function concat() { let l = add(); while (peek() && peek().t === 'op' && peek().v === '&') { next(); const r = add(); l = toStr(l) + toStr(r); } return l; }
    function cmp(a, b, op) {
      let x = Array.isArray(a) ? a[0] : a, y = Array.isArray(b) ? b[0] : b;
      const nx = (typeof x === 'number') || (typeof x === 'string' && x.trim() !== '' && !isNaN(Number(x)));
      const ny = (typeof y === 'number') || (typeof y === 'string' && y.trim() !== '' && !isNaN(Number(y)));
      if (nx && ny) { x = Number(x); y = Number(y); } else { x = toStr(x).toLowerCase(); y = toStr(y).toLowerCase(); }
      if (op === '=') return x === y; if (op === '<>') return x !== y;
      if (op === '<') return x < y; if (op === '>') return x > y; if (op === '<=') return x <= y; return x >= y;
    }
    function compare() { let l = concat(); while (peek() && peek().t === 'op' && ['=', '<>', '<', '>', '<=', '>='].indexOf(peek().v) >= 0) { const op = next().v; const r = concat(); l = cmp(l, r, op); } return l; }
    function expr() { return compare(); }
    const v = expr(); if (pos < tokens.length) throw new Error('trailing tokens');
    return v;
  }

  function fmtPlain(n) { if (!isFinite(n)) return '#错误'; const r = Math.round(n * 1e10) / 1e10; if (Math.abs(r) >= 1e15) return r.toExponential(6); return String(r); }
  function fixed(n, d) { return Number(n).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }); }

  OE.sheet = {
    mount: function (root, ctx) {
      const ro = !!ctx.readonly, O = ctx.O;
      let model = ctx.model || { sheets: [] };
      if (!Array.isArray(model.sheets) || !model.sheets.length) model.sheets = [{ name: 'Sheet1', rows: 40, cols: 12, cells: {}, colWidths: {}, rowHeights: {}, merges: [], freeze: '' }];
      let si = Math.max(0, Math.min(model.sheets.length - 1, Number(model.active) || 0));
      let sel = { r: 1, c: 1 }, anchor = { r: 1, c: 1 }, editing = null, clip = '', dragSel = false, curPanelName = null;

      root.innerHTML = `<div class="oe-sheet">
        <div class="oe-tb" id="shTb">
          <button class="tb-btn" type="button" data-sc="undo" title="撤销（Ctrl+Z）"${ro ? ' disabled' : ''}><svg class="ic"><use href="#i-undo"></use></svg></button>
          <button class="tb-btn" type="button" data-sc="redo" title="重做（Ctrl+Y）"${ro ? ' disabled' : ''}><svg class="ic"><use href="#i-redo"></use></svg></button>
          <span class="tb-sep"></span>
          <select class="tb-sel bd" id="shNf" title="数字格式" aria-label="数字格式"${ro ? ' disabled' : ''}>${NF_OPTS.map(o => `<option value="${o[0]}">${o[1]}</option>`).join('')}</select>
          <select class="tb-sel bd" id="shFs" title="字号" aria-label="字号"${ro ? ' disabled' : ''}>${FS_OPTS.map(n => `<option value="${n}">${n}px</option>`).join('')}</select>
          <button class="tb-btn" type="button" data-sc="b" title="加粗"${ro ? ' disabled' : ''}><b>B</b></button>
          <button class="tb-btn" type="button" data-sc="i" title="斜体"${ro ? ' disabled' : ''}><i style="font-family:Georgia,serif">I</i></button>
          <button class="tb-btn" type="button" data-sc="u" title="下划线"${ro ? ' disabled' : ''}><u>U</u></button>
          <button class="tb-btn" type="button" data-sc="s" title="删除线"${ro ? ' disabled' : ''}><s>S</s></button>
          <label class="tb-color" title="字体颜色"><span style="font-weight:600;border-bottom:2px solid #C0392B;line-height:1">A</span><input type="color" id="shColor" value="#C0392B"${ro ? ' disabled' : ''}></label>
          <label class="tb-color" title="填充颜色"><svg class="ic"><use href="#i-grid"></use></svg><input type="color" id="shFill" value="#FFF2CC"${ro ? ' disabled' : ''}></label>
          <button class="tb-btn" type="button" data-sc="border" title="所有边框"${ro ? ' disabled' : ''}>▦</button>
          <span class="tb-sep"></span>
          <button class="tb-btn" type="button" data-sc="ha-left" title="左对齐"${ro ? ' disabled' : ''}>⇤</button>
          <button class="tb-btn" type="button" data-sc="ha-center" title="居中"${ro ? ' disabled' : ''}>⇔</button>
          <button class="tb-btn" type="button" data-sc="ha-right" title="右对齐"${ro ? ' disabled' : ''}>⇥</button>
          <button class="tb-btn txt" type="button" data-sc="merge" title="合并 / 取消合并单元格"${ro ? ' disabled' : ''}>合并单元格</button>
          <span class="tb-sep"></span>
          <select class="tb-sel bd" id="shFreeze" title="冻结窗格" aria-label="冻结窗格"${ro ? ' disabled' : ''}><option value="">不冻结</option><option value="A2">冻结首行</option><option value="B2">冻结首行首列</option></select>
          <span class="tb-sep"></span>
          <button class="tb-btn txt" type="button" data-sc="row-add" title="在选中行上方插入一行"${ro ? ' disabled' : ''}>＋行</button>
          <button class="tb-btn txt" type="button" data-sc="row-del" title="删除选中行"${ro ? ' disabled' : ''}>－行</button>
          <button class="tb-btn txt" type="button" data-sc="col-add" title="在选中列左侧插入一列"${ro ? ' disabled' : ''}>＋列</button>
          <button class="tb-btn txt" type="button" data-sc="col-del" title="删除选中列"${ro ? ' disabled' : ''}>－列</button>
        </div>
        <div class="sh-formula"><span class="sh-name" id="shName">A1</span><span class="sh-fx">fx</span><input class="sh-fx-in" id="shFx" spellcheck="false" autocomplete="off" placeholder="输入内容或公式（如 =SUM(B2:B10)、=AVERAGE(B2:B5)、=IF(B2>100,&quot;达标&quot;,&quot;未达标&quot;)）"${ro ? ' readonly' : ''}></div>
        <div class="sh-wrap" id="shWrap" tabindex="0"><table class="sh-grid" id="shGrid"></table></div>
        <div class="sh-tabs" id="shTabs"></div>
        <div class="sh-status" id="shStatus"></div>
      </div>`;
      const tb = root.querySelector('#shTb'), wrap = root.querySelector('#shWrap'), fx = root.querySelector('#shFx'), nameEl = root.querySelector('#shName');
      const tabsEl = root.querySelector('#shTabs'), statusEl = root.querySelector('#shStatus'), nfSel = root.querySelector('#shNf'), fsSel = root.querySelector('#shFs'), freezeSel = root.querySelector('#shFreeze');
      const setStatus = (s) => { if (statusEl) statusEl.innerHTML = s; };

      function sheet() { return model.sheets[si]; }
      function ensureCell(s, ref) { let c = s.cells[ref]; if (!c) { c = {}; s.cells[ref] = c; } return c; }
      function raw(r, c) { const cell = sheet().cells[refOf(r, c)]; return cell && cell.v !== undefined ? cell.v : ''; }
      function styleOf(r, c) { const cell = sheet().cells[refOf(r, c)]; return (cell && cell.s) || {}; }
      function mergeList(s) { return (s.merges || []).map(m => { const p = String(m).split(':'); const a = parseRef(p[0]), b = parseRef(p[1]); return (a && b) ? { r1: Math.min(a.r, b.r), c1: Math.min(a.c, b.c), r2: Math.max(a.r, b.r), c2: Math.max(a.c, b.c) } : null; }).filter(Boolean); }
      function coverMerge(s, r, c) { return mergeList(s).find(m => r >= m.r1 && r <= m.r2 && c >= m.c1 && c <= m.c2) || null; }
      function normCell(s, r, c) { const m = coverMerge(s, r, c); return m ? { r: m.r1, c: m.c1 } : { r, c }; }
      function mergeAtTop(s, r, c) { return mergeList(s).find(m => m.r1 === r && m.c1 === c) || null; }

      function evalAt(s, r, c, stack) {
        stack = stack || [];
        const key = refOf(r, c);
        if (stack.indexOf(key) >= 0) throw new Error('circular');
        if (stack.length > 60) throw new Error('deep');
        const v = raw(r, c);
        if (typeof v === 'string' && v.charAt(0) === '=' && v.length > 1) {
          return evalFormula(v, { raw: (rr, cc) => (rr >= 1 && cc >= 1 && rr <= s.rows && cc <= s.cols) ? raw(rr, cc) : '', evalAt: (rr, cc) => evalAt(s, rr, cc, stack.concat(key)) });
        }
        return v;
      }
      function displayVal(s, r, c) {
        const v = raw(r, c), st = styleOf(r, c), nf = st.nf || 'general';
        if (typeof v === 'string' && v.charAt(0) === '=' && v.length > 1) {
          try {
            const res = evalAt(s, r, c, []);
            if (typeof res === 'number') {
              if (nf === 'percent') return { text: fmtPlain(res * 100) + '%', num: true };
              if (nf === 'currency') return { text: '¥' + fixed(res, 2), num: true };
              if (nf === 'number') return { text: fixed(res, 2), num: true };
              if (nf === 'integer') return { text: fixed(res, 0), num: true };
              return { text: fmtPlain(res), num: true };
            }
            return { text: toStr(res), num: false };
          } catch (e) { return { text: '#错误', err: true }; }
        }
        if (v === '' || v == null) return { text: '', num: false };
        if (typeof v === 'number') {
          if (nf === 'percent') return { text: fmtPlain(v * 100) + '%', num: true };
          if (nf === 'currency') return { text: '¥' + fixed(v, 2), num: true };
          if (nf === 'number') return { text: fixed(v, 2), num: true };
          if (nf === 'integer') return { text: fixed(v, 0), num: true };
          return { text: fmtPlain(v), num: true };
        }
        return { text: String(v), num: nf === 'number' || nf === 'currency' || nf === 'percent' };
      }

      function updateFormulaBar() {
        const s = sheet(); const n = normCell(s, sel.r, sel.c);
        if (n.r !== sel.r || n.c !== sel.c) { sel.r = n.r; sel.c = n.c; }
        nameEl.textContent = refOf(sel.r, sel.c);
        const v = raw(sel.r, sel.c);
        if (document.activeElement !== fx) fx.value = v === '' || v == null ? '' : String(v);
      }
      function updateSelInfo() {
        const s = sheet();
        setStatus(`<span>单元格 <b>${refOf(sel.r, sel.c)}</b></span><span>区域 ${Math.abs(sel.r - anchor.r) + 1} 行 × ${Math.abs(sel.c - anchor.c) + 1} 列</span><span>工作表 ${si + 1}/${model.sheets.length}</span><span>共 ${s.rows} 行 × ${s.cols} 列</span><span>公式：=SUM() =AVERAGE() =MIN() =MAX() =COUNT() =IF() =ROUND()</span>`);
      }

      function renderTabs() {
        tabsEl.innerHTML = model.sheets.map((s, i) => `<button class="sh-tab${i === si ? ' on' : ''}" type="button" data-si="${i}">${esc(s.name)}${model.sheets.length > 1 && !ro ? `<span class="sh-x" data-shdel="${i}" title="删除工作表">×</span>` : ''}</button>`).join('') + (ro ? '' : '<button class="sh-tadd" type="button" id="shAdd" title="新增工作表">＋</button>');
      }

      function render() {
        const s = sheet();
        const scrollT = wrap.scrollTop, scrollL = wrap.scrollLeft;
        const cols = Math.max(4, Math.min(26, Number(s.cols) || 12)), rows = Math.max(10, Math.min(200, Number(s.rows) || 40));
        s.cols = cols; s.rows = rows;
        const cw = s.colWidths || {}; const rh = s.rowHeights || {};
        const totalW = 46 + Array.from({ length: cols }, (_, i) => Number(cw[colName(i + 1)]) || 96).reduce((a, b) => a + b, 0);
        const merges = mergeList(s);
        const cover = {}; const top = {};
        merges.forEach(m => { top[m.r1 + ',' + m.c1] = m; for (let r = m.r1; r <= m.r2; r++) for (let c = m.c1; c <= m.c2; c++) cover[r + ',' + c] = m; });
        const rr1 = Math.min(sel.r, anchor.r), rr2 = Math.max(sel.r, anchor.r), cc1 = Math.min(sel.c, anchor.c), cc2 = Math.max(sel.c, anchor.c);
        let h = `<colgroup><col style="width:46px">${Array.from({ length: cols }, (_, i) => `<col style="width:${Number(cw[colName(i + 1)]) || 96}px">`).join('')}</colgroup>`;
        h += '<thead><tr><th class="sh-corner" title="全选当前区域"></th>' + Array.from({ length: cols }, (_, i) => `<th class="sh-colh${sel.c === i + 1 ? ' on' : ''}" data-ch="${i + 1}">${colName(i + 1)}</th>`).join('') + '</tr></thead><tbody>';
        for (let r = 1; r <= rows; r++) {
          h += `<tr style="height:${Number(rh[String(r)]) || 26}px"><th class="sh-rowh${sel.r === r ? ' on' : ''}" data-rh="${r}">${r}</th>`;
          for (let c = 1; c <= cols; c++) {
            const mg = cover[r + ',' + c];
            if (mg && !(mg.r1 === r && mg.c1 === c)) continue;
            const dv = displayVal(s, r, c), st = styleOf(r, c);
            const inRange = r >= rr1 && r <= rr2 && c >= cc1 && c <= cc2;
            const active = sel.r === r && sel.c === c;
            let sty = '';
            if (st.b) sty += 'font-weight:700;'; if (st.i) sty += 'font-style:italic;';
            if (st.u) sty += 'text-decoration:underline;'; if (st.s) sty += 'text-decoration:line-through;';
            if (st.u && st.s) sty += 'text-decoration:underline line-through;';
            if (st.color) sty += 'color:' + st.color + ';'; if (st.bg) sty += 'background:' + st.bg + ';';
            if (st.fs) sty += 'font-size:' + st.fs + 'px;';
            if (st.border) sty += 'box-shadow:inset 0 0 0 1px #9BA5AD;';
            const align = st.ha || (dv.num ? 'right' : 'left');
            let attrs = `class="sh-cell${inRange ? ' in-range' : ''}${active ? ' active' : ''}${dv.err ? ' err' : ''}" data-r="${r}" data-c="${c}" style="${sty}text-align:${align};"`;
            if (mg) attrs += ` rowspan="${mg.r2 - mg.r1 + 1}" colspan="${mg.c2 - mg.c1 + 1}"`;
            h += `<td ${attrs}>${esc(dv.text)}</td>`;
          }
          h += '</tr>';
        }
        h += '</tbody>';
        const grid = root.querySelector('#shGrid');
        grid.style.width = totalW + 'px';
        grid.innerHTML = h;
        wrap.scrollTop = scrollT; wrap.scrollLeft = scrollL;
        updateFormulaBar(); updateSelInfo(); syncToolbar();
      }

      function syncToolbar() {
        const s = sheet(), st = styleOf(sel.r, sel.c);
        nfSel.value = st.nf || 'general';
        fsSel.value = String(st.fs || FONT_DEFAULT);
        freezeSel.value = s.freeze || '';
        const set = (k, on) => { const b = tb.querySelector(`[data-sc="${k}"]`); if (b) b.classList.toggle('on', !!on); };
        set('b', st.b); set('i', st.i); set('u', st.u); set('s', st.s);
        set('ha-left', st.ha === 'left'); set('ha-center', st.ha === 'center'); set('ha-right', st.ha === 'right'); set('border', st.border);
      }

      function inSel(r, c) { return r >= Math.min(sel.r, anchor.r) && r <= Math.max(sel.r, anchor.r) && c >= Math.min(sel.c, anchor.c) && c <= Math.max(sel.c, anchor.c); }
      function forEachSel(fn) {
        const s = sheet(); const r1 = Math.min(sel.r, anchor.r), r2 = Math.max(sel.r, anchor.r), c1 = Math.min(sel.c, anchor.c), c2 = Math.max(sel.c, anchor.c);
        for (let r = r1; r <= r2; r++) for (let c = c1; c <= c2; c++) fn(s, r, c);
      }
      function afterEdit() { O.afterChange(); render(); }

      /* ---------- 编辑单元格 ---------- */
      function commitEdit(move, cancel) {
        if (!editing) return;
        const ed = editing; editing = null;
        const { r, c, input } = ed;
        if (cancel) { if (input.parentNode) input.remove(); wrap.focus(); return; }
        const val = input.value;
        if (ed.inBar) { /* 来自公式栏 */ }
        O.snap();
        setCellValue(r, c, val);
        O.afterChange();
        if (move) moveSelRaw(move.dr || 0, move.dc || 0, false);
        render();
        wrap.focus();
      }
      function setCellValue(r, c, val) {
        const s = sheet(); const ref = refOf(r, c); const cur = s.cells[ref];
        let v = val;
        const st = (cur && cur.s) || {};
        if (v == null) v = '';
        v = String(v);
        if (v === '') {
          if (cur) { delete cur.v; if (!cur.s || !Object.keys(cur.s).length) delete s.cells[ref]; }
          return;
        }
        if (v.charAt(0) === '=' && v.length > 1) { /* 公式原样保存 */ }
        else if (st.nf === 'date') {
          const m = /^(\d{4})[-\/.](\d{1,2})[-\/.](\d{1,2})$/.exec(v.trim());
          if (m) v = m[1] + '-' + String(m[2]).padStart(2, '0') + '-' + String(m[3]).padStart(2, '0');
        } else if (st.nf === 'percent') {
          if (/%$/.test(v.trim())) { const n = Number(v.trim().replace(/%$/, '')); if (isFinite(n)) v = n / 100; }
          else { const n = Number(v.trim().replace(/,/g, '')); if (isFinite(n)) v = n; }
        } else if (st.nf === 'currency' || st.nf === 'number' || st.nf === 'integer') {
          const n = Number(v.trim().replace(/[¥$,\s]/g, ''));
          if (isFinite(n) && v.trim() !== '') v = n;
        } else if (/^-?(0|[1-9]\d*)(\.\d+)?$/.test(v.trim())) {
          const n = Number(v.trim()); if (isFinite(n)) v = n;
        }
        const cell = ensureCell(s, ref); cell.v = v;
      }
      function startEdit(initial) {
        if (ro || editing) return;
        const s = sheet(); const n = normCell(s, sel.r, sel.c); sel = n;
        const td = wrap.querySelector(`td[data-r="${sel.r}"][data-c="${sel.c}"]`); if (!td) return;
        const rawV = raw(sel.r, sel.c);
        const inp = document.createElement('input');
        inp.className = 'sh-in'; inp.type = 'text'; inp.spellcheck = false; inp.autocomplete = 'off';
        inp.value = initial !== undefined && initial !== null ? String(initial) : (rawV === '' || rawV == null ? '' : String(rawV));
        td.appendChild(inp);
        editing = { r: sel.r, c: sel.c, input: inp };
        inp.focus();
        if (initial === undefined || initial === null) inp.select(); else { const l = inp.value.length; try { inp.setSelectionRange(l, l); } catch (e) { /* ignore */ } }
        inp.addEventListener('keydown', e => {
          if (editing !== null && editing.input !== inp && editing.inBar) return;
          if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); commitEdit({ dr: e.shiftKey ? -1 : 1, dc: 0 }, false); }
          else if (e.key === 'Tab') { e.preventDefault(); e.stopPropagation(); commitEdit({ dr: 0, dc: e.shiftKey ? -1 : 1 }, false); }
          else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); commitEdit(null, true); }
        });
        inp.addEventListener('blur', () => { if (editing && editing.input === inp) commitEdit(null, false); });
      }

      /* ---------- 选区与移动 ---------- */
      function focusWrap() { try { wrap.focus({ preventScroll: true }); } catch (e) { wrap.focus(); } }
      function moveSelRaw(dr, dc, extend) {
        const s = sheet(); let r = sel.r, c = sel.c; const h = sel._hAlign || 1, w = sel._wAlign || 1;
        if (dr > 0) r += (sel._hAlign || 1); else if (dr < 0) r -= 1;
        if (dc > 0) c += (sel._wAlign || 1); else if (dc < 0) c -= 1;
        r = Math.max(1, Math.min(s.rows, r)); c = Math.max(1, Math.min(s.cols, c));
        const n = normCell(s, r, c); sel = n;
        if (!extend) anchor = { r: sel.r, c: sel.c };
        fixAlign();
      }
      function fixAlign() {
        const s = sheet(); const m = mergeAtTop(s, sel.r, sel.c);
        sel._hAlign = m ? (m.r2 - m.r1 + 1) : 1; sel._wAlign = m ? (m.c2 - m.c1 + 1) : 1;
      }
      function setSel(r, c, extend) {
        const s = sheet(); r = Math.max(1, Math.min(s.rows, r)); c = Math.max(1, Math.min(s.cols, c));
        const n = normCell(s, r, c); sel = n;
        if (!extend) anchor = { r: sel.r, c: sel.c };
        fixAlign();
      }
      function scrollSelIntoView() {
        const td = wrap.querySelector(`td[data-r="${sel.r}"][data-c="${sel.c}"]`); if (!td) return;
        const wr = wrap.getBoundingClientRect(), tr = td.getBoundingClientRect();
        const stickyL = 46, stickyT = 26;
        if (tr.left < wr.left + stickyL) wrap.scrollLeft -= (wr.left + stickyL - tr.left);
        else if (tr.right > wr.right) wrap.scrollLeft += (tr.right - wr.right);
        if (tr.top < wr.top + stickyT) wrap.scrollTop -= (wr.top + stickyT - tr.top);
        else if (tr.bottom > wr.bottom) wrap.scrollTop += (tr.bottom - wr.bottom);
      }

      function applyStyle(fn) {
        if (ro) return;
        O.snap();
        forEachSel((s, r, c) => {
          const ref = refOf(r, c); const cell = ensureCell(s, ref); const st = cell.s || (cell.s = {});
          fn(st, cell, s, r, c);
          if (!cell.s || !Object.keys(cell.s).length) delete cell.s;
          if (cell.v === undefined && (!cell.s || !Object.keys(cell.s).length)) delete s.cells[ref];
        });
        O.afterChange(); render();
      }
      function toggleStyle(k) { if (ro) return; const cur = !!styleOf(sel.r, sel.c)[k]; applyStyle(st => { if (cur) delete st[k]; else st[k] = true; }); }

      /* ---------- 行列增删 ---------- */
      function shiftCells(s, rowAt, rowCount, colAt, colCount) {
        const cells = {};
        Object.keys(s.cells).forEach(ref => {
          const p = parseRef(ref); if (!p) return; let r = p.r, c = p.c;
          if (rowAt) { if (r >= rowAt) r += rowCount; else if (rowCount < 0 && r > rowAt && r <= rowAt - rowCount) return; }
          if (colAt) { if (c >= colAt) c += colCount; else if (colCount < 0 && c > colAt && c <= colAt - colCount) return; }
          if (r >= 1 && r <= s.rows && c >= 1 && c <= s.cols) cells[refOf(r, c)] = s.cells[ref];
        });
        s.cells = cells;
        // 合并区域：简单平移 / 删除相交区域
        const ms = mergeList(s).map(m => {
          let { r1, r2, c1, c2 } = m;
          if (rowAt) {
            if (rowCount > 0) { if (r1 >= rowAt) { r1 += rowCount; r2 += rowCount; } else if (r2 >= rowAt) r2 = Math.min(s.rows, r2 + rowCount); }
            else { const at = rowAt, n = -rowCount; if (r1 > at + n) { r1 -= n; r2 -= n; } else if (r2 >= at) { r1 = Math.min(r1, at); r2 = r2 - n; if (r2 < r1) return null; } }
          }
          if (colAt) {
            if (colCount > 0) { if (c1 >= colAt) { c1 += colCount; c2 += colCount; } else if (c2 >= colAt) c2 = Math.min(s.cols, c2 + colCount); }
            else { const at = colAt, n = -colCount; if (c1 > at + n) { c1 -= n; c2 -= n; } else if (c2 >= at) { c1 = Math.min(c1, at); c2 = c2 - n; if (c2 < c1) return null; } }
          }
          if (r1 > s.rows || c1 > s.cols) return null; r2 = Math.min(r2, s.rows); c2 = Math.min(c2, s.cols);
          return (r1 === r2 && c1 === c2) ? null : { r1, c1, r2, c2 };
        }).filter(Boolean);
        s.merges = ms.map(m => refOf(m.r1, m.c1) + ':' + refOf(m.r2, m.c2));
        const cw = {};
        Object.keys(s.colWidths || {}).forEach(k => { let ci = colIdx(k); if (colAt) { if (colCount > 0 && ci >= colAt) ci += colCount; else if (colCount < 0) { if (ci > colAt && ci <= colAt - colCount) return; else if (ci >= colAt) ci += colCount; } } if (ci >= 1 && ci <= s.cols) cw[colName(ci)] = s.colWidths[k]; });
        s.colWidths = cw;
        const rh = {};
        Object.keys(s.rowHeights || {}).forEach(k => { let ri = Number(k); if (rowAt) { if (rowCount > 0 && ri >= rowAt) ri += rowCount; else if (rowCount < 0) { if (ri > rowAt && ri <= rowAt - rowCount) return; else if (ri >= rowAt) ri += rowCount; } } if (ri >= 1 && ri <= s.rows) rh[String(ri)] = s.rowHeights[k]; });
        s.rowHeights = rh;
      }
      function structAct(act) {
        if (ro) return; const s = sheet();
        O.snap();
        if (act === 'row-add') { s.rows = Math.min(200, s.rows + 1); shiftCells(s, sel.r, 1, 0, 0); }
        else if (act === 'row-del') { if (s.rows <= 10) { toast('工作表至少保留 10 行'); return; } shiftCells(s, sel.r, -1, 0, 0); s.rows -= 1; }
        else if (act === 'col-add') { s.cols = Math.min(26, s.cols + 1); shiftCells(s, 0, 0, sel.c, 1); }
        else if (act === 'col-del') { if (s.cols <= 4) { toast('工作表至少保留 4 列'); return; } shiftCells(s, 0, 0, sel.c, -1); s.cols -= 1; }
        setSel(sel.r, sel.c, false);
        O.afterChange(); render(); focusWrap();
      }
      function mergeAct() {
        if (ro) return; const s = sheet();
        const r1 = Math.min(sel.r, anchor.r), r2 = Math.max(sel.r, anchor.r), c1 = Math.min(sel.c, anchor.c), c2 = Math.max(sel.c, anchor.c);
        const curTop = mergeAtTop(s, sel.r, sel.c);
        if (curTop && (curTop.r2 > curTop.r1 || curTop.c2 > curTop.c1)) {
          O.snap(); s.merges = mergeList(s).filter(m => !(m.r1 === curTop.r1 && m.c1 === curTop.c1)).map(m => refOf(m.r1, m.c1) + ':' + refOf(m.r2, m.c2));
          O.afterChange(); render(); focusWrap(); return;
        }
        if (r1 === r2 && c1 === c2) { toast('先拖选或 Shift+点击选中多个单元格，再合并'); return; }
        O.snap();
        const rest = mergeList(s).filter(m => m.r2 < r1 || m.r1 > r2 || m.c2 < c1 || m.c1 > c2);
        rest.push({ r1, c1, r2, c2 });
        s.merges = rest.map(m => refOf(m.r1, m.c1) + ':' + refOf(m.r2, m.c2));
        for (let r = r1; r <= r2; r++) for (let c = c1; c <= c2; c++) if (!(r === r1 && c === c1)) { const ref = refOf(r, c); const cell = s.cells[ref]; if (cell) { delete cell.v; if (!cell.s || !Object.keys(cell.s).length) delete s.cells[ref]; } }
        sel = { r: r1, c: c1 }; anchor = { r: r1, c: c1 }; fixAlign();
        O.afterChange(); render(); focusWrap();
      }

      /* ---------- 工作表 ---------- */
      function switchSheet(idx) {
        if (editing) commitEdit(null, false);
        if (idx < 0 || idx >= model.sheets.length) return;
        si = idx; model.active = si; sel = { r: 1, c: 1 }; anchor = { r: 1, c: 1 }; fixAlign();
        O.afterChange(); renderTabs(); render(); focusWrap();
      }
      function addSheet() {
        if (ro) return; if (editing) commitEdit(null, false);
        O.snap();
        let n = model.sheets.length + 1; const names = model.sheets.map(s => s.name.toLowerCase());
        while (names.indexOf(('sheet' + n).toLowerCase()) >= 0) n++;
        model.sheets.push({ name: 'Sheet' + n, rows: 40, cols: 12, cells: {}, colWidths: {}, rowHeights: {}, merges: [], freeze: '' });
        si = model.sheets.length - 1; model.active = si; sel = { r: 1, c: 1 }; anchor = { r: 1, c: 1 }; fixAlign();
        O.afterChange(); renderTabs(); render(); focusWrap();
      }
      function delSheet(idx) {
        if (ro || model.sheets.length <= 1) return;
        const s = model.sheets[idx];
        O.ask('删除工作表', `确定删除工作表「${s.name}」吗？里面的数据会一并删除。`, '删除工作表', '取消', () => {
          O.snap(); model.sheets.splice(idx, 1); si = Math.max(0, Math.min(model.sheets.length - 1, si >= idx ? si - 1 : si)); model.active = si;
          sel = { r: 1, c: 1 }; anchor = { r: 1, c: 1 }; fixAlign();
          O.afterChange(); renderTabs(); render(); focusWrap(); toast('已删除工作表');
        });
      }
      function renameTab(idx, tabEl) {
        if (ro) return; const s = model.sheets[idx]; const span = tabEl; if (!span || span.querySelector('input')) return;
        const old = s.name; const inp = document.createElement('input'); inp.value = old; inp.maxLength = 31;
        const finish = (ok) => {
          if (!inp.parentNode) return;
          const nv = inp.value.replace(/[\[\]:*?\/\\]/g, '').trim().slice(0, 31);
          inp.remove();
          if (ok && nv && nv !== old && !model.sheets.some((x, i) => i !== idx && x.name.toLowerCase() === nv.toLowerCase())) { O.snap(); s.name = nv; O.afterChange(); }
          else if (ok && nv && nv !== old) toast('工作表名称重复或为空，未修改');
          renderTabs(); render();
        };
        span.textContent = ''; span.appendChild(inp); inp.focus(); inp.select();
        inp.addEventListener('keydown', e => { e.stopPropagation(); if (e.key === 'Enter') { e.preventDefault(); finish(true); } else if (e.key === 'Escape') { e.preventDefault(); finish(false); } });
        inp.addEventListener('blur', () => finish(true));
        inp.addEventListener('click', e => e.stopPropagation());
      }

      /* ---------- 剪贴板 ---------- */
      function selRange() { return { r1: Math.min(sel.r, anchor.r), r2: Math.max(sel.r, anchor.r), c1: Math.min(sel.c, anchor.c), c2: Math.max(sel.c, anchor.c) }; }
      function copySel(cut) {
        const { r1, r2, c1, c2 } = selRange(); const lines = [];
        for (let r = r1; r <= r2; r++) { const row = []; for (let c = c1; c <= c2; c++) { const v = raw(r, c); row.push(v === '' || v == null ? '' : String(v)); } lines.push(row.join('\t')); }
        clip = lines.join('\n');
        try { if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(clip).catch(() => {}); } catch (e) { /* ignore */ }
        if (cut) { O.snap(); forEachSel((s, r, c) => { const ref = refOf(r, c); const cell = s.cells[ref]; if (cell) { delete cell.v; if (!cell.s || !Object.keys(cell.s).length) delete s.cells[ref]; } }); O.afterChange(); render(); }
        toast(cut ? '已剪切（可粘贴到其他单元格）' : '已复制选区');
      }
      function pasteText(text) {
        if (ro || !text) return;
        const s = sheet(); const { r1, c1 } = selRange();
        const rows = String(text).replace(/\r/g, '').split('\n'); if (rows.length && rows[rows.length - 1] === '') rows.pop();
        O.snap(); let maxC = 0;
        rows.forEach((line, ri) => { const cols = line.split('\t'); maxC = Math.max(maxC, cols.length); cols.forEach((val, ci) => { const r = r1 + ri, c = c1 + ci; if (r <= s.rows && c <= s.cols) setCellValue(r, c, val); }); });
        if (rows.length > 1 || maxC > 1) { anchor = { r: r1, c: c1 }; sel = normCell(s, Math.min(s.rows, r1 + rows.length - 1), Math.min(s.cols, c1 + maxC - 1)); fixAlign(); }
        O.afterChange(); render(); focusWrap();
      }
      function doPaste() {
        const fallback = () => { if (clip) pasteText(clip); };
        if (navigator.clipboard && navigator.clipboard.readText) navigator.clipboard.readText().then(t => { if (t) pasteText(t); else fallback(); }).catch(fallback);
        else fallback();
      }

      /* ---------- 事件绑定 ---------- */
      wrap.addEventListener('mousedown', e => {
        const td = e.target.closest('td[data-r]'); if (!td) return;
        if (e.target.closest('.sh-in')) return;
        e.preventDefault();
        if (editing) commitEdit(null, false);
        const r = +td.dataset.r, c = +td.dataset.c;
        const sm = sheet(); const n = normCell(sm, r, c);
        const same = !e.shiftKey && sel.r === n.r && sel.c === n.c && anchor.r === n.r && anchor.c === n.c;
        setSel(r, c, e.shiftKey);
        dragSel = true; focusWrap();
        if (!same) render();
      });
      wrap.addEventListener('mouseover', e => {
        if (!dragSel) return; const td = e.target.closest('td[data-r]'); if (!td) return;
        const s = sheet(); const n = normCell(s, +td.dataset.r, +td.dataset.c);
        if (n.r !== sel.r || n.c !== sel.c) { sel = n; fixAlign(); render(); }
      });
      document.addEventListener('mouseup', onDocUp);
      function onDocUp() { dragSel = false; }
      wrap.addEventListener('dblclick', e => {
        if (ro) return;
        const under = document.elementFromPoint(e.clientX, e.clientY);
        const td = (under && under.closest ? under.closest('td[data-r]') : null) || (e.target.closest ? e.target.closest('td[data-r]') : null);
        if (!td) return;
        setSel(+td.dataset.r, +td.dataset.c, false); render(); startEdit(null);
      });
      wrap.addEventListener('scroll', () => { /* 保持表头可见（sticky 已处理） */ }, { passive: true });

      fx.addEventListener('keydown', e => {
        e.stopPropagation();
        if (e.key === 'Enter') { e.preventDefault(); if (ro) return; O.snap(); setCellValue(sel.r, sel.c, fx.value); O.afterChange(); render(); focusWrap(); }
        else if (e.key === 'Escape') { e.preventDefault(); updateFormulaBar(); focusWrap(); }
      });
      fx.addEventListener('focus', () => { fx.value = raw(sel.r, sel.c) === '' || raw(sel.r, sel.c) == null ? '' : String(raw(sel.r, sel.c)); });
      fx.addEventListener('blur', () => { if (document.activeElement !== fx) updateFormulaBar(); });

      tb.addEventListener('click', e => {
        const b = e.target.closest('[data-sc]'); if (!b || ro) return;
        const c = b.dataset.sc;
        if (c === 'undo') { O.undo(); return; } if (c === 'redo') { O.redo(); return; }
        if (c === 'b' || c === 'i' || c === 'u' || c === 's') { toggleStyle(c); focusWrap(); return; }
        if (c === 'border') { const cur = !!styleOf(sel.r, sel.c).border; applyStyle(st => { if (cur) delete st.border; else st.border = true; }); focusWrap(); return; }
        if (c.indexOf('ha-') === 0) { const al = c.slice(3); applyStyle(st => { st.ha = al; }); focusWrap(); return; }
        if (c === 'merge') { mergeAct(); return; }
        if (c.indexOf('row-') === 0 || c.indexOf('col-') === 0) { structAct(c); return; }
      });
      nfSel.addEventListener('change', () => { if (ro) return; const nf = nfSel.value; applyStyle(st => { if (nf === 'general') delete st.nf; else st.nf = nf; }); focusWrap(); });
      fsSel.addEventListener('change', () => { if (ro) return; const fs = Number(fsSel.value) || FONT_DEFAULT; applyStyle(st => { if (fs === FONT_DEFAULT) delete st.fs; else st.fs = fs; }); focusWrap(); });
      root.querySelector('#shColor').addEventListener('change', e => { if (ro) return; const col = e.target.value.toUpperCase(); applyStyle(st => { if (col === '#000000') delete st.color; else st.color = col; }); focusWrap(); });
      root.querySelector('#shFill').addEventListener('change', e => { if (ro) return; const col = e.target.value.toUpperCase(); applyStyle(st => { if (col === '#FFFFFF') delete st.bg; else st.bg = col; }); focusWrap(); });
      freezeSel.addEventListener('change', () => { if (ro) return; O.snap(); sheet().freeze = freezeSel.value || ''; O.afterChange(); render(); focusWrap(); });
      tabsEl.addEventListener('click', e => {
        const x = e.target.closest('[data-shdel]'); if (x) { e.stopPropagation(); delSheet(+x.dataset.shdel); return; }
        if (e.target.closest('#shAdd')) { addSheet(); return; }
        const t = e.target.closest('.sh-tab'); if (t) switchSheet(+t.dataset.si);
      });
      tabsEl.addEventListener('dblclick', e => { const t = e.target.closest('.sh-tab'); if (t) renameTab(+t.dataset.si, t); });

      function onKey(e) {
        const t = e.target || {}; const key = e.key || '', low = key.toLowerCase(), mod = e.ctrlKey || e.metaKey;
        if (t.closest && (t.closest('.sh-in') || t.id === 'shFx' || t.closest('.oe-dialog-mask'))) return false;
        const inEditor = wrap.contains(document.activeElement) || document.activeElement === wrap || document.activeElement === document.body;
        if (mod) {
          if (low === 'z') { if (e.shiftKey) O.redo(); else O.undo(); return true; }
          if (low === 'y') { O.redo(); return true; }
          if (low === 'c' && inEditor) { copySel(false); return true; }
          if (low === 'x' && inEditor) { copySel(true); return true; }
          if (low === 'v' && inEditor && !ro) { doPaste(); return true; }
          return false;
        }
        if (!inEditor) return false;
        if (e.altKey) return false;
        if (low === 'arrowup') { moveSelRaw(-1, 0, e.shiftKey); render(); scrollSelIntoView(); return true; }
        if (low === 'arrowdown') { moveSelRaw(1, 0, e.shiftKey); render(); scrollSelIntoView(); return true; }
        if (low === 'arrowleft') { moveSelRaw(0, -1, e.shiftKey); render(); scrollSelIntoView(); return true; }
        if (low === 'arrowright') { moveSelRaw(0, 1, e.shiftKey); render(); scrollSelIntoView(); return true; }
        if (low === 'tab') { moveSelRaw(0, e.shiftKey ? -1 : 1, false); render(); scrollSelIntoView(); return true; }
        if (low === 'enter') { moveSelRaw(e.shiftKey ? -1 : 1, 0, false); render(); scrollSelIntoView(); return true; }
        if (low === 'f2') { startEdit(null); return true; }
        if (low === 'delete' || low === 'backspace') { if (ro) return true; O.snap(); forEachSel((s, r, c) => { const ref = refOf(r, c); const cell = s.cells[ref]; if (cell) { delete cell.v; if (!cell.s || !Object.keys(cell.s).length) delete s.cells[ref]; } }); O.afterChange(); render(); return true; }
        if (low === 'home') { const s = sheet(); setSel(sel.r, 1, e.shiftKey); render(); scrollSelIntoView(); return true; }
        if (key.length === 1 && !ro && !e.ctrlKey && !e.metaKey) { startEdit(key); return true; }
        return false;
      }
      function onEscape() {
        if (editing) { commitEdit(null, true); return true; }
        if (document.activeElement === fx) { fx.blur(); updateFormulaBar(); focusWrap(); return true; }
        return false;
      }
      function beforeSave() { if (editing) commitEdit(null, false); else if (document.activeElement === fx) { fx.blur(); updateFormulaBar(); } }
      function beforeOp() { if (editing) commitEdit(null, true); }
      function getModel() { model.active = si; return clone({ sheets: model.sheets, active: si }); }
      function setModel(m) {
        if (editing) { editing = null; }
        model = clone(m || { sheets: [] }); if (!Array.isArray(model.sheets) || !model.sheets.length) model.sheets = [{ name: 'Sheet1', rows: 40, cols: 12, cells: {}, colWidths: {}, rowHeights: {}, merges: [], freeze: '' }];
        si = Math.max(0, Math.min(model.sheets.length - 1, Number(model.active) || 0));
        const s = sheet(); const keep = { r: sel.r, c: sel.c };
        sel = { r: Math.min(keep.r, s.rows), c: Math.min(keep.c, s.cols) }; anchor = { r: sel.r, c: sel.c }; fixAlign();
        renderTabs(); render();
      }
      function focus() { focusWrap(); }
      function destroy() { document.removeEventListener('mouseup', onDocUp); }

      fixAlign(); renderTabs(); render();
      return { getModel, setModel, focus, beforeSave, beforeOp, onKey, onEscape, destroy };
    }
  };

  /* ======================================================================
     数据表编辑器（table）：字段类型 + 单选下拉 + 视图（筛选 / 分组 / 排序 / 搜索 / 行高）
     ====================================================================== */
  const FT_ICON = { text: 'i-note', select: 'i-filter', number: 'i-hash', date: 'i-clock' };
  const FT_LABEL = { text: '文本', select: '单选', number: '数字', date: '日期' };
  const RH_LABEL = { compact: '紧凑', normal: '标准', tall: '宽松' };

  function defView(name) { return { id: nid('v'), name: name || '表格视图', search: '', filter: { field: '', q: '' }, sort: { field: '', dir: 'asc' }, group: '', rowHeight: 'normal' }; }

  OE.table = {
    mount: function (root, ctx) {
      const ro = !!ctx.readonly, O = ctx.O;
      let model = ctx.model || {};
      if (!Array.isArray(model.fields) || !model.fields.length) model.fields = [{ id: 'f_text', name: '文本', type: 'text', options: [] }];
      if (!Array.isArray(model.records)) model.records = [];
      if (!Array.isArray(model.views) || !model.views.length) model.views = [defView('表格视图')];
      let vi = Math.max(0, Math.min(model.views.length - 1, Number(model.activeView) || 0));
      let panel = ''; let popEl = null; let popFieldId = null; let popArmed = false;

      root.innerHTML = `<div class="oe-dt">
        <div class="dt-tabs" id="dtTabs"></div>
        <div class="dt-tools" id="dtTools">
          <button class="dt-tool" type="button" data-dt="addfield"${ro ? ' disabled' : ''}>＋ 字段</button>
          <span class="tb-sep"></span>
          <button class="dt-tool" type="button" data-dt="panel" data-panel="filter"><svg class="ic"><use href="#i-filter"></use></svg>筛选</button>
          <button class="dt-tool" type="button" data-dt="panel" data-panel="group">分组</button>
          <button class="dt-tool" type="button" data-dt="panel" data-panel="sort">排序</button>
          <button class="dt-tool" type="button" data-dt="rowheight">行高：<span id="dtRh">标准</span></button>
          <label class="dt-search"><svg class="ic"><use href="#i-search"></use></svg><input id="dtSearch" type="text" placeholder="搜索记录…" maxlength="100" autocomplete="off"></label>
          <button class="dt-add" type="button" data-dt="add"${ro ? ' disabled' : ''}>＋ 添加记录</button>
        </div>
        <div class="dt-panel" id="dtPanel" hidden></div>
        <div class="dt-wrap" id="dtWrap"></div>
        <div class="dt-foot"><span id="dtCount"></span><span>保存为 .xlsx：单选列 = 下拉列表，日期列 = 日期格式；WPS 表格 / Excel 可继续编辑</span></div>
      </div>`;
      const tabsEl = root.querySelector('#dtTabs'), toolsEl = root.querySelector('#dtTools'), panelEl = root.querySelector('#dtPanel');
      const wrap = root.querySelector('#dtWrap'), countEl = root.querySelector('#dtCount'), searchIn = root.querySelector('#dtSearch'), rhEl = root.querySelector('#dtRh');

      function view() { return model.views[vi] || model.views[0]; }
      function fieldById(id) { return model.fields.find(f => f.id === id) || null; }
      function recById(id) { return model.records.find(r => r.id === id) || null; }
      function closePop() { if (popEl) { popEl.remove(); popEl = null; popFieldId = null; popArmed = false; document.removeEventListener('mousedown', onDocDown, true); } }

      function renderTabs() {
        tabsEl.innerHTML = model.views.map((v, i) => `<button class="dt-vtab${i === vi ? ' on' : ''}" type="button" data-vi="${i}"><svg class="ic"><use href="#i-table"></use></svg>${esc(v.name)}</button>`).join('') + (ro ? '' : '<button class="dt-vadd" type="button" id="dtVadd" title="新增视图">＋</button>');
      }
      function renderTools() {
        const v = view();
        toolsEl.querySelectorAll('[data-panel]').forEach(b => b.classList.toggle('on', b.dataset.panel === panel));
        rhEl.textContent = RH_LABEL[v.rowHeight] || '标准';
        if (document.activeElement !== searchIn) searchIn.value = v.search || '';
        searchIn.readOnly = ro;
      }
      function renderPanel() {
        const v = view();
        panelEl.hidden = !panel;
        if (!panel) { panelEl.innerHTML = ''; return; }
        const fopts = (sel) => '<option value="">' + (sel === 'group' ? '不分组' : sel === 'sort' ? '不排序' : '全部字段') + '</option>' + model.fields.map(f => `<option value="${esc(f.id)}"${sel === 'keep' ? '' : ''}>${esc(f.name)}</option>`).join('');
        if (panel === 'filter') {
          panelEl.innerHTML = `<label>筛选字段 <select id="dtpField">${fopts('')}</select></label><label>包含 <input type="text" id="dtpQ" placeholder="输入关键词…" maxlength="100" value="${esc((v.filter && v.filter.q) || '')}"></label><button class="dt-pclear" type="button" data-dt="pclear">清除筛选</button><span class="tb-tx">只显示当前视图里符合条件的记录（不影响保存的原始数据）</span>`;
          panelEl.querySelector('#dtpField').value = (v.filter && v.filter.field) || '';
          panelEl.querySelector('#dtpField').onchange = e => { v.filter = { field: e.target.value, q: (v.filter && v.filter.q) || '' }; O.afterChange(); renderTools(); renderGrid(); };
          panelEl.querySelector('#dtpQ').oninput = e => { v.filter = { field: (v.filter && v.filter.field) || '', q: e.target.value }; O.afterChange(); renderGrid(); };
        } else if (panel === 'sort') {
          panelEl.innerHTML = `<label>排序字段 <select id="dtpSField">${fopts('sort')}</select></label><label>顺序 <select id="dtpSDir"><option value="asc">升序（A→Z / 小→大）</option><option value="desc">降序（Z→A / 大→小）</option></select></label><button class="dt-pclear" type="button" data-dt="pclear">清除排序</button>`;
          panelEl.querySelector('#dtpSField').value = (v.sort && v.sort.field) || '';
          panelEl.querySelector('#dtpSDir').value = (v.sort && v.sort.dir) || 'asc';
          panelEl.querySelector('#dtpSField').onchange = e => { v.sort = { field: e.target.value, dir: (v.sort && v.sort.dir) || 'asc' }; O.afterChange(); renderGrid(); };
          panelEl.querySelector('#dtpSDir').onchange = e => { v.sort = { field: (v.sort && v.sort.field) || '', dir: e.target.value }; O.afterChange(); renderGrid(); };
        } else if (panel === 'group') {
          panelEl.innerHTML = `<label>分组字段 <select id="dtpGroup">${fopts('group')}</select></label><button class="dt-pclear" type="button" data-dt="pclear">取消分组</button><span class="tb-tx">按单选 / 文本等字段的值分组显示（适合按状态、负责人归类）</span>`;
          panelEl.querySelector('#dtpGroup').value = v.group || '';
          panelEl.querySelector('#dtpGroup').onchange = e => { v.group = e.target.value; O.afterChange(); renderGrid(); };
        }
      }
      function filteredRecords() {
        const v = view(); const q = String(v.search || '').trim().toLowerCase();
        const fq = String((v.filter && v.filter.q) || '').trim().toLowerCase(); const ff = v.filter && v.filter.field;
        let recs = model.records.filter(r => {
          if (q) { const hay = model.fields.map(f => String(r.values[f.id] == null ? '' : r.values[f.id])).join(' ').toLowerCase(); if (hay.indexOf(q) < 0) return false; }
          if (ff && fq) { const f = fieldById(ff); if (!f) return true; if (String(r.values[ff] == null ? '' : r.values[ff]).toLowerCase().indexOf(fq) < 0) return false; }
          return true;
        });
        const sf = v.sort && v.sort.field; const dir = v.sort && v.sort.dir === 'desc' ? -1 : 1;
        if (sf && fieldById(sf)) {
          const f = fieldById(sf);
          recs = recs.slice().sort((a, b) => {
            let x = a.values[sf], y = b.values[sf];
            const ex = (x === '' || x == null), ey = (y === '' || y == null);
            if (ex && ey) return 0; if (ex) return 1; if (ey) return -1; // 空值始终排最后
            if (f.type === 'number') { x = Number(x); y = Number(y); return (x - y) * dir; }
            return String(x).localeCompare(String(y), 'zh-Hans-CN', { numeric: true }) * dir;
          });
        }
        return recs;
      }
      function cellControl(f, rec) {
        const val = rec.values[f.id] == null ? '' : rec.values[f.id];
        const dis = ro ? ' disabled' : '';
        const attrs = `data-fid="${esc(f.id)}" data-rid="${esc(rec.id)}"${dis}`;
        if (f.type === 'select') {
          const opts = (f.options || []).slice(); if (val !== '' && opts.indexOf(String(val)) < 0) opts.push(String(val));
          return `<select ${attrs}><option value="">（空）</option>${opts.map(o => `<option value="${esc(o)}"${String(val) === String(o) ? ' selected' : ''}>${esc(o)}</option>`).join('')}</select>`;
        }
        if (f.type === 'date') return `<input type="date" ${attrs} value="${esc(String(val))}">`;
        if (f.type === 'number') return `<input type="text" inputmode="decimal" ${attrs} value="${esc(String(val))}" placeholder="数字">`;
        return `<input type="text" ${attrs} value="${esc(String(val))}" placeholder="输入文本…">`;
      }
      function renderGrid() {
        const v = view(); const recs = filteredRecords();
        const scrollT = wrap.scrollTop;
        let h = `<table class="dt-table"><thead><tr><th class="dt-col-no">#</th>`;
        model.fields.forEach(f => { h += `<th data-fh="${esc(f.id)}" title="点击编辑字段：${esc(f.name)}"><div class="dt-th-in"><svg class="ic"><use href="#${FT_ICON[f.type] || 'i-note'}"></use></svg><span>${esc(f.name)}</span></div></th>`; });
        h += (ro ? '' : '<th class="dt-col-act" data-dt="addfield" title="新增字段">＋ 添加字段</th>') + '<th class="dt-col-ops"></th></tr></thead><tbody>';
        let idx = 0;
        const rowHtml = (rec) => {
          idx += 1;
          let r = `<tr class="dt-row" data-rid="${esc(rec.id)}"><td class="dt-col-no">${idx}</td>`;
          model.fields.forEach(f => { r += `<td class="dt-cell" data-fid="${esc(f.id)}">${cellControl(f, rec)}</td>`; });
          r += `<td class="dt-col-ops">${ro ? '' : `<button class="dt-rowdel" type="button" data-dt="delrec" data-rid="${esc(rec.id)}" title="删除记录">×</button>`}</td></tr>`;
          return r;
        };
        const spanN = model.fields.length + 3;
        if (v.group && fieldById(v.group)) {
          const gf = fieldById(v.group); const groups = new Map();
          recs.forEach(rec => { const k = String(rec.values[gf.id] == null || rec.values[gf.id] === '' ? '（空）' : rec.values[gf.id]); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(rec); });
          Array.from(groups.keys()).sort((a, b) => a.localeCompare(b, 'zh-Hans-CN', { numeric: true })).forEach(k => {
            h += `<tr class="dt-group"><td colspan="${spanN}">${esc(gf.name)}：${esc(k)}<small>${groups.get(k).length} 条</small></td></tr>`;
            groups.get(k).forEach(rec => { h += rowHtml(rec); });
          });
        } else {
          recs.forEach(rec => { h += rowHtml(rec); });
        }
        if (!recs.length) h += `<tr><td colspan="${spanN}"><div class="dt-empty">${model.records.length ? '当前视图下没有符合条件的记录，试试清除筛选或搜索词。' : '还没有记录，点右上角「＋ 添加记录」开始录入。'}${!ro && !model.records.length ? '<br><button class="oe-btn sm primary" type="button" data-dt="add">＋ 添加第一条记录</button>' : ''}</div></td></tr>`;
        h += '</tbody></table>';
        const rhCls = v.rowHeight === 'compact' ? ' dt-rowh-compact' : v.rowHeight === 'tall' ? ' dt-rowh-tall' : '';
        wrap.className = 'dt-wrap' + rhCls; wrap.innerHTML = h; wrap.scrollTop = scrollT;
        countEl.textContent = `共 ${model.records.length} 条记录 · ${model.fields.length} 个字段` + (recs.length !== model.records.length ? `（当前视图显示 ${recs.length} 条）` : '');
        toolsEl.querySelector('.dt-add').disabled = ro;
        renderTools();
      }
      function renderAll() { renderTabs(); closePop(); renderPanel(); renderGrid(); }
      function addRecord(focusNew) {
        if (ro) return; O.snap();
        const rec = { id: nid('r'), values: {} }; model.records.push(rec); O.afterChange(); renderGrid();
        if (focusNew) { const inp = wrap.querySelector(`tr[data-rid="${CSS.escape(rec.id)}"] input, tr[data-rid="${CSS.escape(rec.id)}"] select`); if (inp) inp.focus(); }
      }
      function addField() {
        if (ro) return; O.snap();
        let n = model.fields.length + 1; const names = model.fields.map(f => f.name.toLowerCase());
        while (names.indexOf(('字段' + n).toLowerCase()) >= 0) n++;
        const f = { id: nid('f'), name: '字段' + n, type: 'text', options: [] };
        model.fields.push(f); O.afterChange(); renderGrid();
        const th = wrap.querySelector(`th[data-fh="${CSS.escape(f.id)}"]`); openFieldPop(f.id, th);
      }
      function cleanFieldOptions(text) {
        const out = []; String(text || '').split(/\n+/).forEach(s => { const t = s.trim(); if (t && out.indexOf(t) < 0) out.push(t.slice(0, 100)); }); return out.slice(0, 60);
      }
      function openFieldPop(fid, anchorEl) {
        const f = fieldById(fid); if (!f || ro) return;
        closePop(); popFieldId = fid; popArmed = false;
        popEl = document.createElement('div'); popEl.className = 'dt-fpop'; popEl.dataset.fid = fid;
        popEl.innerHTML = `<h4>编辑字段</h4>
          <div class="fp-row"><label>字段名</label><input type="text" id="fpName" maxlength="60" value="${esc(f.name)}"></div>
          <div class="fp-row"><label>字段类型</label><select id="fpType">${Object.keys(FT_LABEL).map(t => `<option value="${t}"${t === f.type ? ' selected' : ''}>${FT_LABEL[t]}</option>`).join('')}</select></div>
          <div class="fp-row" id="fpOptWrap"><label>单选选项（每行一个，最多 60 个）</label><textarea id="fpOpts" spellcheck="false">${esc((f.options || []).join('\n'))}</textarea></div>
          <div class="fp-acts"><button class="fp-del" type="button" id="fpDel"${model.fields.length <= 1 ? ' disabled' : ''}>删除字段</button><span style="flex:1"></span><button class="oe-btn sm" type="button" id="fpCancel">取消</button><button class="oe-btn sm primary" type="button" id="fpOk">保存字段</button></div>`;
        root.appendChild(popEl);
        const r = anchorEl ? anchorEl.getBoundingClientRect() : { left: 200, top: 120, bottom: 150 };
        popEl.style.left = Math.max(8, Math.min(r.left, window.innerWidth - 276)) + 'px';
        popEl.style.top = Math.max(8, Math.min(r.bottom + 4, window.innerHeight - 310)) + 'px';
        const typeSel = popEl.querySelector('#fpType'), optWrap = popEl.querySelector('#fpOptWrap');
        const syncOpt = () => { optWrap.style.display = typeSel.value === 'select' ? '' : 'none'; };
        typeSel.onchange = syncOpt; syncOpt();
        const delBtn = popEl.querySelector('#fpDel');
        delBtn.onclick = () => {
          if (model.fields.length <= 1) { toast('数据表至少保留一个字段'); return; }
          if (!popArmed) { popArmed = true; delBtn.classList.add('arm'); delBtn.textContent = '再点一次确认删除'; return; }
          O.snap();
          model.fields = model.fields.filter(x => x.id !== fid);
          model.records.forEach(rec => { delete rec.values[fid]; });
          model.views.forEach(vw => {
            if (vw.filter && vw.filter.field === fid) vw.filter = { field: '', q: '' };
            if (vw.sort && vw.sort.field === fid) vw.sort = { field: '', dir: 'asc' };
            if (vw.group === fid) vw.group = '';
          });
          closePop(); O.afterChange(); renderPanel(); renderGrid(); toast('已删除字段');
        };
        popEl.querySelector('#fpCancel').onclick = () => closePop();
        popEl.querySelector('#fpOk').onclick = () => {
          const name = popEl.querySelector('#fpName').value.trim().slice(0, 60) || f.name;
          const type = typeSel.value;
          let opts = type === 'select' ? cleanFieldOptions(popEl.querySelector('#fpOpts').value) : [];
          if (type === 'select' && !opts.length) opts = ['选项1', '选项2', '选项3'];
          O.snap();
          f.name = name; f.type = type; f.options = opts;
          // 单选列里已有的值如果不在新选项里，补进选项，避免数据“消失”
          if (type === 'select') { model.records.forEach(rec => { const val = rec.values[fid]; if (val != null && val !== '' && f.options.indexOf(String(val)) < 0) f.options.push(String(val).slice(0, 100)); }); }
          closePop(); O.afterChange(); renderGrid(); toast('字段已更新');
        };
        popEl.addEventListener('keydown', e => { e.stopPropagation(); if (e.key === 'Escape') closePop(); if (e.key === 'Enter' && e.target.tagName === 'INPUT') { e.preventDefault(); popEl.querySelector('#fpOk').click(); } });
        setTimeout(() => { try { const n = popEl.querySelector('#fpName'); n.focus(); n.select(); } catch (e) { /* ignore */ } }, 0);
        document.addEventListener('mousedown', onDocDown, true);
      }
      function onDocDown(e) { if (popEl && !popEl.contains(e.target) && !(e.target.closest && e.target.closest('th[data-fh], [data-dt="addfield"]'))) closePop(); }

      /* ---------- 事件绑定 ---------- */
      tabsEl.addEventListener('click', e => {
        if (e.target.closest('#dtVadd')) {
          if (ro) return; closePop(); O.snap();
          model.views.push(defView('表格视图 ' + (model.views.length + 1))); vi = model.views.length - 1; model.activeView = vi; panel = '';
          O.afterChange(); renderAll(); return;
        }
        const t = e.target.closest('.dt-vtab'); if (!t) return;
        if (popEl) closePop();
        vi = +t.dataset.vi; model.activeView = vi; panel = ''; O.afterChange(); renderAll();
      });
      toolsEl.addEventListener('click', e => {
        const b = e.target.closest('[data-dt]'); if (!b) return;
        const act = b.dataset.dt;
        if (act === 'add') { addRecord(true); return; }
        if (act === 'addfield') { addField(); return; }
        if (act === 'rowheight') { const v = view(); O.snap(); v.rowHeight = v.rowHeight === 'compact' ? 'normal' : v.rowHeight === 'normal' ? 'tall' : 'compact'; O.afterChange(); renderGrid(); return; }
        if (act === 'panel') { const p = b.dataset.panel; panel = panel === p ? '' : p; closePop(); renderPanel(); renderTools(); }
      });
      panelEl.addEventListener('click', e => {
        if (e.target.closest('[data-dt="pclear"]')) {
          const v = view();
          if (panel === 'filter') v.filter = { field: '', q: '' }; else if (panel === 'sort') v.sort = { field: '', dir: 'asc' }; else if (panel === 'group') v.group = '';
          O.afterChange(); renderPanel(); renderGrid();
        }
      });
      searchIn.addEventListener('input', () => { const v = view(); v.search = searchIn.value; O.afterChange(); renderGrid(); });
      wrap.addEventListener('click', e => {
        const b = e.target.closest('[data-dt]'); if (!b) return;
        if (b.dataset.dt === 'add') { addRecord(true); return; }
        if (b.dataset.dt === 'addfield') { addField(); return; }
        if (b.dataset.dt === 'delrec') {
          if (ro) return; const rid = b.dataset.rid; O.snap();
          model.records = model.records.filter(r => r.id !== rid); closePop(); O.afterChange(); renderGrid();
        }
      });
      wrap.addEventListener('click', e => {
        const th = e.target.closest('th[data-fh]'); if (!th) return;
        if (ro) { toast('条目已锁定：只读'); return; }
        openFieldPop(th.dataset.fh, th);
      });
      function onCellChange(e) {
        const t = e.target; if (!t || !t.dataset || !t.dataset.rid || !t.dataset.fid) return;
        const rec = recById(t.dataset.rid), f = fieldById(t.dataset.fid); if (!rec || !f) return;
        O.snap();
        let v = t.value;
        if (f.type === 'number') { v = String(v).trim(); if (v === '') delete rec.values[f.id]; else { const n = Number(v.replace(/,/g, '')); rec.values[f.id] = isFinite(n) ? n : v; } }
        else if (f.type === 'date') { if (!v) delete rec.values[f.id]; else rec.values[f.id] = v; }
        else { v = String(v); if (v === '' ) delete rec.values[f.id]; else rec.values[f.id] = v; }
        O.afterChange();
        const vw = view(); if (vw.sort.field || vw.filter.field || vw.group || vw.search) renderGrid();
      }
      wrap.addEventListener('change', onCellChange);
      wrap.addEventListener('keydown', e => {
        const t = e.target; if (e.key === 'Enter' && t.matches && t.matches('input[type="text"]')) { e.preventDefault(); t.blur(); }
      });

      function onKey(e) {
        const t = e.target || {}; const low = (e.key || '').toLowerCase(), mod = e.ctrlKey || e.metaKey;
        if (t.closest && t.closest('.dt-fpop')) return false;
        if (mod && (low === 'z' || low === 'y')) {
          if (t.matches && (t.matches('input[type="text"], textarea'))) return false;
          if (low === 'y' || e.shiftKey) O.redo(); else O.undo(); return true;
        }
        return false;
      }
      function onEscape() { if (popEl) { closePop(); return true; } if (panel) { panel = ''; renderPanel(); renderTools(); return true; } return false; }
      function beforeOp() { closePop(); }
      function beforeSave() {
        const ae = document.activeElement;
        if (ae && wrap.contains(ae) && ae.matches && ae.matches('input, select')) { try { ae.blur(); } catch (e) { /* ignore */ } }
        const v = view(); if (document.activeElement !== searchIn) v.search = searchIn.value;
      }
      function getModel() {
        const v = view(); if (document.activeElement !== searchIn) v.search = searchIn.value;
        model.activeView = vi;
        return clone({ name: model.name || '数据表', fields: model.fields, records: model.records, views: model.views, activeView: vi });
      }
      function setModel(m) {
        closePop(); model = clone(m || {});
        if (!Array.isArray(model.fields) || !model.fields.length) model.fields = [{ id: 'f_text', name: '文本', type: 'text', options: [] }];
        if (!Array.isArray(model.records)) model.records = [];
        if (!Array.isArray(model.views) || !model.views.length) model.views = [defView('表格视图')];
        model.views.forEach(v => { if (!v.filter) v.filter = { field: '', q: '' }; if (!v.sort) v.sort = { field: '', dir: 'asc' }; if (!v.rowHeight) v.rowHeight = 'normal'; });
        vi = Math.max(0, Math.min(model.views.length - 1, Number(model.activeView) || 0));
        panel = ''; renderAll();
      }
      function focus() { const f = wrap.querySelector('input, select'); if (f) f.focus(); }
      function destroy() { closePop(); document.removeEventListener('mousedown', onDocDown, true); }

      renderAll();
      return { getModel, setModel, focus, beforeSave, beforeOp, onKey, onEscape, destroy };
    }
  };
})();
