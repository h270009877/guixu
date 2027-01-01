/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 归墟 v0.10.0 · 画布类编辑器（画图 draw = 单页 .pptx 画布；PPT = 多页 .pptx 演示）
   依赖 office-core.js 提供的 window.OfficeUI（O）与 app.js 的全局 esc / toast。 */
'use strict';
(function () {
  const OE = window.OfficeEditors = window.OfficeEditors || {};
  const NS = 'http://www.w3.org/2000/svg';
  const W0 = 960, H0 = 540;
  const SHAPES = ['rect', 'roundRect', 'ellipse', 'diamond'];
  const TEXT_TYPES = { rect: 1, roundRect: 1, ellipse: 1, diamond: 1, text: 1 };
  const FILL_TYPES = { rect: 1, roundRect: 1, ellipse: 1, diamond: 1 };
  const STROKE_TYPES = { rect: 1, roundRect: 1, ellipse: 1, diamond: 1, line: 1, arrow: 1, free: 1 };
  const DEF_FILL = '#E8F0EC', DEF_STROKE = '#2E4642', DEF_TEXT = '#1F2933';
  const TOOLS = ['select', 'text', 'draw', 'rect', 'roundRect', 'ellipse', 'diamond', 'line', 'arrow'];

  function nid(p) { return (p || 'x') + '_' + Math.random().toString(36).slice(2, 10); }
  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function isObj(x) { return x && typeof x === 'object'; }
  function escA(s) { return esc(s); }
  function r1(v) { return Math.round((+v || 0) * 10) / 10; }
  function clamp(v, lo, hi) { v = +v; if (!isFinite(v)) v = lo; return Math.max(lo, Math.min(hi, v)); }
  function normHex(v, fb) { const s = String(v == null ? '' : v).trim(); return /^#[0-9a-fA-F]{6}$/.test(s) ? s.toUpperCase() : fb; }
  function clampSw(v) { const n = Number(v); return Math.round(clamp(isFinite(n) ? n : 1.5, 0.25, 20) * 100) / 100; }
  function isNone(c) { const v = String(c == null ? '' : c).trim().toLowerCase(); return !v || v === 'none' || v === 'transparent'; }

  /* ======================================================================
     SVG 渲染器（主画布、PPT 缩略图、放映共用）
     ====================================================================== */
  function charW(ch, fs) {
    const c = ch.charCodeAt(0);
    if (c > 0x2e7f) return fs;                 // 中日韩文字与全角符号
    if (ch === ' ') return fs * 0.3;
    if (ch === 'i' || ch === 'l' || ch === 'j' || ch === 't' || ch === 'f' || ch === 'I') return fs * 0.34;
    if (ch === 'm' || ch === 'w' || ch === 'M' || ch === 'W') return fs * 0.82;
    if (c >= 65 && c <= 90) return fs * 0.68;
    return fs * 0.56;
  }
  function wrapLines(text, fs, maxW) {
    const out = [];
    const paras = String(text == null ? '' : text).split('\n');
    for (let pi = 0; pi < paras.length; pi++) {
      const p = paras[pi];
      if (!p) { out.push(''); continue; }
      if (!(maxW > 0)) { out.push(p); continue; }
      let cur = '', curW = 0;
      for (let i = 0; i < p.length; i++) {
        const ch = p[i], cw = charW(ch, fs);
        if (cur && curW + cw > maxW) { out.push(cur); cur = ''; curW = 0; }
        cur += ch; curW += cw;
      }
      if (cur) out.push(cur);
    }
    if (!out.length) out.push('');
    return out;
  }
  function dashA(e) {
    const sw = Math.max(0.25, +e.sw || 1.5);
    return e.dash ? ' stroke-dasharray="' + (sw * 3.2).toFixed(1) + ' ' + (sw * 2.4).toFixed(1) + '"' : '';
  }
  function fillA(e) { return ' fill="' + (isNone(e.fill) ? 'none' : escA(e.fill)) + '"'; }
  function strokeA(e) { return isNone(e.stroke) ? ' stroke="none"' : ' stroke="' + escA(e.stroke) + '" stroke-width="' + Math.max(0.25, +e.sw || 1.5) + '"' + dashA(e); }

  function textIn(bx, by, bw, bh, e, pad, o) {
    const fs = clamp(Number(e.fs) || 20, 6, 200);
    const txt = String(e.text == null ? '' : e.text);
    const maxW = Math.max(10, bw - pad * 2);
    const lh = fs * 1.32;
    const align = e.align === 'center' ? 'center' : (e.align === 'right' ? 'right' : 'left');
    const valign = e.valign === 'top' ? 'top' : (e.valign === 'bottom' ? 'bottom' : 'middle');
    let lines, ph = false;
    if (!txt) {
      if (!(o && o.edit) || e.type !== 'text') return '';
      lines = ['双击输入文字']; ph = true;
    } else lines = wrapLines(txt, fs, maxW);
    const total = lines.length * lh;
    let top;
    if (valign === 'middle') top = by + (bh - total) / 2;
    else if (valign === 'bottom') top = by + bh - total - pad;
    else top = by + pad;
    const anchor = align === 'center' ? 'middle' : (align === 'right' ? 'end' : 'start');
    const tx = align === 'center' ? bx + bw / 2 : (align === 'right' ? bx + bw - pad : bx + pad);
    let s = '<text' + (ph ? ' class="cv-ph"' : '') + ' x="' + tx.toFixed(2) + '" y="' + (top + lh / 2).toFixed(2) + '" font-size="' + fs + '" font-family="Microsoft YaHei, PingFang SC, Noto Sans CJK SC, sans-serif" fill="' + (ph ? '#A9A8A2' : escA(e.color || DEF_TEXT)) + '" text-anchor="' + anchor + '" dominant-baseline="central"' +
      (e.bold ? ' font-weight="700"' : '') + (e.italic ? ' font-style="italic"' : '') + (e.underline ? ' text-decoration="underline"' : '') + '>';
    for (let i = 0; i < lines.length; i++) {
      const yy = top + lh * i + lh / 2;
      s += '<tspan x="' + tx.toFixed(2) + '" y="' + yy.toFixed(2) + '">' + (esc(lines[i]) || ' ') + '</tspan>';
    }
    return s + '</text>';
  }

  function elementSvg(e, o) {
    const x = +e.x || 0, y = +e.y || 0, w = Math.max(0.5, +e.w || 0.5), h = Math.max(0.5, +e.h || 0.5);
    const t = e.type; let s = '';
    if (t === 'rect') s = '<rect x="' + x + '" y="' + y + '" width="' + w + '" height="' + h + '"' + fillA(e) + strokeA(e) + '/>';
    else if (t === 'roundRect') { const rr = Math.min(w, h) * 0.16; s = '<rect x="' + x + '" y="' + y + '" width="' + w + '" height="' + h + '" rx="' + rr.toFixed(2) + '" ry="' + rr.toFixed(2) + '"' + fillA(e) + strokeA(e) + '/>'; }
    else if (t === 'ellipse') s = '<ellipse cx="' + (x + w / 2) + '" cy="' + (y + h / 2) + '" rx="' + (w / 2) + '" ry="' + (h / 2) + '"' + fillA(e) + strokeA(e) + '/>';
    else if (t === 'diamond') s = '<polygon points="' + (x + w / 2) + ',' + y + ' ' + (x + w) + ',' + (y + h / 2) + ' ' + (x + w / 2) + ',' + (y + h) + ' ' + x + ',' + (y + h / 2) + '"' + fillA(e) + strokeA(e) + '/>';
    else if (t === 'line' || t === 'arrow') {
      const x1 = e.flipH ? x + w : x, x2 = e.flipH ? x : x + w;
      const y1 = e.flipV ? y + h : y, y2 = e.flipV ? y : y + h;
      const st = isNone(e.stroke) ? DEF_STROKE : e.stroke;
      let mk = '';
      if (t === 'arrow') mk += ' marker-end="url(#cvA-' + o.prefix + '-' + escA(e.id) + ')"';
      if (e.startArrow) mk += ' marker-start="url(#cvS-' + o.prefix + '-' + escA(e.id) + ')"';
      s = '<line x1="' + x1 + '" y1="' + y1 + '" x2="' + x2 + '" y2="' + y2 + '" stroke="' + escA(st) + '" stroke-width="' + Math.max(0.25, +e.sw || 1.5) + '"' + dashA(e) + ' stroke-linecap="round"' + mk + '/>';
    } else if (t === 'free') {
      const pts = Array.isArray(e.points) && e.points.length ? e.points : [[0, 0.5], [1, 0.5]];
      const st = isNone(e.stroke) ? DEF_STROKE : e.stroke;
      const ps = pts.map(p => (x + (+p[0] || 0) * w).toFixed(1) + ',' + (y + (+p[1] || 0) * h).toFixed(1)).join(' ');
      s = '<polyline points="' + ps + '" fill="none" stroke="' + escA(st) + '" stroke-width="' + Math.max(0.25, +e.sw || 1.5) + '"' + dashA(e) + ' stroke-linecap="round" stroke-linejoin="round"/>';
    } else if (t === 'image') {
      const url = (o.O && o.O.assetUrl) ? o.O.assetUrl(e.src) : (window.OfficeUI && window.OfficeUI.assetUrl ? window.OfficeUI.assetUrl(e.src) : '');
      if (url) s = '<image x="' + x + '" y="' + y + '" width="' + w + '" height="' + h + '" href="' + escA(url) + '" preserveAspectRatio="none"/>';
      else s = '<rect x="' + x + '" y="' + y + '" width="' + w + '" height="' + h + '" fill="#F1F0EB" stroke="#D5D3CC" stroke-dasharray="4 3"/><text x="' + (x + w / 2) + '" y="' + (y + h / 2) + '" font-size="13" fill="#8A8983" text-anchor="middle" dominant-baseline="central">图片暂不可见</text>';
      return s;
    } else if (t === 'text') {
      // 编辑态给文本元素加一层透明命中框：文字笔画之间的空隙也能点击 / 拖动 / 双击编辑
      const hit = (o && o.edit) ? '<rect x="' + x + '" y="' + y + '" width="' + w + '" height="' + h + '" fill="none" pointer-events="all"/>' : '';
      return hit + textIn(x, y, w, h, e, 0, o);
    } else return '';
    if (TEXT_TYPES[t]) s += textIn(x, y, w, h, e, (t === 'ellipse' || t === 'diamond') ? 14 : 8, o);
    return s;
  }

  function markerDefs(els, prefix) {
    let s = '';
    for (let i = 0; i < els.length; i++) {
      const e = els[i];
      if (e.type !== 'arrow' && !(e.startArrow && (e.type === 'line' || e.type === 'arrow'))) continue;
      const st = isNone(e.stroke) ? DEF_STROKE : e.stroke;
      if (e.type === 'arrow') s += '<marker id="cvA-' + prefix + '-' + escA(e.id) + '" markerWidth="11" markerHeight="11" refX="9.5" refY="5.5" orient="auto" markerUnits="userSpaceOnUse"><path d="M0,0 L11,5.5 L0,11 Z" fill="' + escA(st) + '"/></marker>';
      if (e.startArrow && (e.type === 'line' || e.type === 'arrow')) s += '<marker id="cvS-' + prefix + '-' + escA(e.id) + '" markerWidth="11" markerHeight="11" refX="1.5" refY="5.5" orient="auto" markerUnits="userSpaceOnUse"><path d="M11,0 L0,5.5 L11,11 Z" fill="' + escA(st) + '"/></marker>';
    }
    return s;
  }

  function pageInner(page, opts) {
    opts = opts || {};
    const prefix = opts.prefix || 'p';
    const els = (page && Array.isArray(page.elements)) ? page.elements : [];
    const bg = (page && !isNone(page.background)) ? page.background : '#FFFFFF';
    let body = '';
    for (let i = 0; i < els.length; i++) {
      const e = els[i]; let inner = '';
      try { inner = elementSvg(e, { edit: !!opts.edit, prefix, O: opts.O }); } catch (err) { inner = ''; }
      if (opts.edit) body += '<g class="cv-el' + (TEXT_TYPES[e.type] ? ' cv-text-el' : '') + '" data-eid="' + escA(e.id) + '">' + inner + '</g>';
      else body += '<g>' + inner + '</g>';
    }
    return '<rect x="0" y="0" width="' + W0 + '" height="' + H0 + '" fill="' + escA(bg) + '"/>' +
      '<defs>' + markerDefs(els, prefix) + '</defs>' + body;
  }

  /* 整页 SVG（缩略图 / 放映用；非编辑态不接收鼠标事件） */
  function renderPageSvg(page, opts) {
    opts = opts || {};
    const prefix = opts.prefix || 'p';
    const extra = opts.edit ? ' class="cv-svg"' : ' style="display:block;width:100%;height:100%;pointer-events:none"';
    return '<svg xmlns="' + NS + '" viewBox="0 0 ' + W0 + ' ' + H0 + '" width="' + W0 + '" height="' + H0 + '"' + extra + '>' +
      pageInner(page, { edit: !!opts.edit, prefix, O: opts.O || window.OfficeUI }) + '</svg>';
  }

  /* ======================================================================
     通用画布：选择 / 拖动 / 缩放 / 拖拽绘制 / 自由画笔 / 文本编辑
     cfg: { page(), canEdit(), tool(), style(), setTool(t), snap(), changed(), cleanSnap(),
            onSelect(el|null), renderAll(), O }
     ====================================================================== */
  function createCanvas(parentEl, cfg) {
    const O = cfg.O || window.OfficeUI;
    const stage = document.createElement('div'); stage.className = 'cv-stage';
    const scaler = document.createElement('div'); scaler.className = 'cv-scaler';
    const pageEl = document.createElement('div'); pageEl.className = 'cv-page';
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('class', 'cv-svg');
    svg.setAttribute('viewBox', '0 0 ' + W0 + ' ' + H0);
    svg.setAttribute('width', W0); svg.setAttribute('height', H0);
    pageEl.appendChild(svg); scaler.appendChild(pageEl); stage.appendChild(scaler); parentEl.appendChild(stage);

    const prefix = 'm' + Math.random().toString(36).slice(2, 6);
    let scale = 1, selId = null, editing = null, drag = null;

    function fit() {
      const cw = stage.clientWidth, ch = stage.clientHeight;
      if (!cw || !ch) return;
      const s = Math.max(0.2, Math.min((cw - 46) / W0, (ch - 54) / H0, 1.5));
      scale = s;
      pageEl.style.transform = 'scale(' + s + ')';
      scaler.style.width = (W0 * s) + 'px';
      scaler.style.height = (H0 * s) + 'px';
    }
    function page() { return cfg.page(); }
    function findEl(id) { const pg = page(); return (pg && Array.isArray(pg.elements) && id) ? pg.elements.find(function (e) { return e.id === id; }) : null; }
    function sel() { return selId ? findEl(selId) : null; }
    function getSelected() { return sel(); }

    function overlaySvg(e) {
      const x = +e.x || 0, y = +e.y || 0, w = Math.max(1, +e.w || 1), h = Math.max(1, +e.h || 1);
      const hs = Math.max(7, 9 / (scale || 1)), hf = hs / 2;
      const pts = [['nw', x, y], ['n', x + w / 2, y], ['ne', x + w, y], ['e', x + w, y + h / 2], ['se', x + w, y + h], ['s', x + w / 2, y + h], ['sw', x, y + h], ['w', x, y + h / 2]];
      let s = '<rect class="cv-selbox" x="' + (x - 1) + '" y="' + (y - 1) + '" width="' + (w + 2) + '" height="' + (h + 2) + '"/>';
      for (let i = 0; i < pts.length; i++) {
        const p = pts[i];
        s += '<rect class="cv-handle" data-h="' + p[0] + '" x="' + (p[1] - hf).toFixed(2) + '" y="' + (p[2] - hf).toFixed(2) + '" width="' + hs.toFixed(2) + '" height="' + hs.toFixed(2) + '" rx="1.5"/>';
      }
      return s;
    }

    function render() {
      const pg = page(); if (!pg) return;
      const editable = cfg.canEdit();
      svg.innerHTML = pageInner(pg, { edit: editable, prefix, O });
      const e = editable ? sel() : null;
      if (e) {
        const g = document.createElementNS(NS, 'g');
        g.setAttribute('class', 'cv-ov');
        g.innerHTML = overlaySvg(e);
        svg.appendChild(g);
      }
      svg.style.pointerEvents = editable ? '' : 'none';
    }

    function ptOf(ev) {
      const r = svg.getBoundingClientRect();
      return { x: (ev.clientX - r.left) * W0 / (r.width || W0), y: (ev.clientY - r.top) * H0 / (r.height || H0) };
    }

    /* ---------- 选择 ---------- */
    function select(id) {
      const next = (id && findEl(id)) ? id : null;
      if (next === selId) return;
      if (editing) finishEdit();
      selId = next;
      const e = sel();
      if (cfg.onSelect) cfg.onSelect(e || null);
      render();
    }
    function setSelId(id) { selId = (id && findEl(id)) ? id : null; }

    /* ---------- 文本编辑浮层 ---------- */
    function startEdit(e, opts) {
      if (!cfg.canEdit() || !e || !TEXT_TYPES[e.type]) return;
      if (editing) finishEdit();
      opts = opts || {};
      let defaulted = false;
      if (e.text == null) {
        cfg.snap();
        e.text = ''; e.color = normHex(e.color, DEF_TEXT); e.fs = clamp(Number(e.fs) || 20, 6, 200);
        e.bold = !!e.bold; e.italic = !!e.italic; e.underline = !!e.underline;
        e.align = e.align || (e.type === 'text' ? 'left' : 'center');
        e.valign = e.valign || (e.type === 'text' ? 'top' : 'middle');
        defaulted = true;
      }
      const old = String(e.text == null ? '' : e.text);
      const fs = clamp(Number(e.fs) || 20, 6, 200);
      const ta = document.createElement('textarea');
      ta.className = 'cv-text-ed';
      ta.spellcheck = false;
      ta.setAttribute('wrap', 'soft');
      ta.style.cssText = 'left:' + (+e.x || 0) + 'px;top:' + (+e.y || 0) + 'px;width:' + Math.max(24, +e.w || 24) + 'px;height:' + Math.max(fs * 1.4, +e.h || 24) + 'px;font-size:' + fs + 'px;color:' + normHex(e.color, DEF_TEXT) + ';text-align:' + (e.align === 'center' ? 'center' : (e.align === 'right' ? 'right' : 'left')) + ';font-weight:' + (e.bold ? '700' : '400') + ';font-style:' + (e.italic ? 'italic' : 'normal') + ';text-decoration:' + (e.underline ? 'underline' : 'none') + ';line-height:1.3;';
      ta.value = old;
      pageEl.appendChild(ta);
      editing = { el: e, ta, old, isNew: !!opts.isNew, defaulted };
      render();
      try { ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length); } catch (err) { /* ignore */ }
      ta.addEventListener('keydown', function (ev) {
        ev.stopPropagation();
        if (ev.key === 'Escape') { ev.preventDefault(); finishEdit(); }
        else if (ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); finishEdit(); }
        else if (ev.key === 'Tab') { ev.preventDefault(); finishEdit(); }
      });
      ta.addEventListener('input', function () {
        if (!editing || editing.ta !== ta) return;
        ta.style.height = 'auto';
        ta.style.height = Math.max(fs * 1.4, ta.scrollHeight + 2) + 'px';
      });
      ta.addEventListener('blur', function () { if (editing && editing.ta === ta) finishEdit(); });
      ta.addEventListener('pointerdown', function (ev) { ev.stopPropagation(); });
      ta.addEventListener('dblclick', function (ev) { ev.stopPropagation(); });
    }

    function finishEdit() {
      const ed = editing; if (!ed) return;
      editing = null;
      const e = ed.el, ta = ed.ta;
      const val = ta.value;
      const needH = Math.max(24, Math.ceil(ta.scrollHeight + 2));
      ta.remove();
      if (ed.isNew && !val.trim()) {
        const pg = page();
        if (pg) pg.elements = pg.elements.filter(function (x) { return x.id !== e.id; });
        if (selId === e.id) { selId = null; if (cfg.onSelect) cfg.onSelect(null); }
        if (cfg.cleanSnap) cfg.cleanSnap();
        render(); if (cfg.renderAll) cfg.renderAll();
        return;
      }
      const changed = val !== ed.old || needH > (+e.h || 0) + 1;
      if (changed) {
        cfg.snap();
        if (val !== ed.old) e.text = val;
        if (needH > (+e.h || 0)) e.h = needH;
        cfg.changed();
      }
      render(); if (cfg.renderAll) cfg.renderAll();
    }

    function createTextAt(x, y) {
      const pg = page(); if (!pg || !cfg.canEdit()) return;
      const st = cfg.style();
      cfg.snap();
      const e = {
        id: nid('e'), type: 'text', x: r1(clamp(x, 0, W0 - 60)), y: r1(clamp(y, 0, H0 - 36)), w: 240, h: 44, text: '',
        fill: 'none', stroke: 'none', sw: 1.5, dash: false, flipH: false, flipV: false,
        color: normHex(st.textColor, DEF_TEXT), fs: clamp(Number(st.fs) || 20, 6, 96), bold: !!st.bold, italic: !!st.italic, underline: !!st.underline,
        align: 'left', valign: 'top'
      };
      pg.elements.push(e); selId = e.id;
      if (cfg.setTool) cfg.setTool('select');
      if (cfg.onSelect) cfg.onSelect(e);
      render();
      startEdit(e, { isNew: true });
    }

    /* ---------- 拖拽：移动 / 缩放 / 新建 / 自由画笔 ---------- */
    function beginDrag(d) {
      drag = d;
      window.addEventListener('pointermove', onMoveWin);
      window.addEventListener('pointerup', onUpWin);
      window.addEventListener('pointercancel', onUpWin);
    }
    function endDragListeners() {
      window.removeEventListener('pointermove', onMoveWin);
      window.removeEventListener('pointerup', onUpWin);
      window.removeEventListener('pointercancel', onUpWin);
    }
    function onMoveWin(ev) { if (!drag) return; const p = ptOf(ev); try { if (drag.move) drag.move(p); } catch (err) { console.error('[office] canvas move', err); } }
    function onUpWin(ev) { if (!drag) return; const d = drag; drag = null; endDragListeners(); try { if (d.end) d.end(ptOf(ev)); } catch (err) { console.error('[office] canvas end', err); } }

    function startMove(p0) {
      const e = sel(); if (!e) return;
      let snapped = false;
      const ox = +e.x || 0, oy = +e.y || 0;
      beginDrag({
        move: function (p) {
          const dx = p.x - p0.x, dy = p.y - p0.y;
          if (!snapped) { if (Math.abs(dx) < 1.2 && Math.abs(dy) < 1.2) return; cfg.snap(); snapped = true; }
          e.x = r1(clamp(ox + dx, -300, 1160)); e.y = r1(clamp(oy + dy, -300, 760));
          render();
        },
        end: function () {
          if (!snapped) return;
          cfg.changed();
          if (cfg.renderAll) cfg.renderAll();
        }
      });
    }

    function startResize(h, p0) {
      const e = sel(); if (!e) return;
      const b0 = { x: +e.x || 0, y: +e.y || 0, w: Math.max(0.5, +e.w || 0.5), h: Math.max(0.5, +e.h || 0.5) };
      const isLine = e.type === 'line' || e.type === 'arrow';
      const minW = isLine ? 1 : (e.type === 'text' ? 24 : 12);
      const minH = isLine ? 0.5 : (e.type === 'text' ? Math.max(16, (Number(e.fs) || 20) * 1.2) : 12);
      let snapped = false;
      beginDrag({
        move: function (p) {
          const dx = p.x - p0.x, dy = p.y - p0.y;
          if (!snapped) { if (Math.abs(dx) < 0.6 && Math.abs(dy) < 0.6) return; cfg.snap(); snapped = true; }
          let l = b0.x, t = b0.y, r = b0.x + b0.w, b = b0.y + b0.h;
          if (h.indexOf('w') >= 0) l = b0.x + dx;
          if (h.indexOf('e') >= 0) r = b0.x + b0.w + dx;
          if (h.indexOf('n') >= 0) t = b0.y + dy;
          if (h.indexOf('s') >= 0) b = b0.y + b0.h + dy;
          let fh = !!e.flipH, fv = !!e.flipV;
          if (r < l) { const tmp = l; l = r; r = tmp; fh = !fh; }
          if (b < t) { const tmp = t; t = b; b = tmp; fv = !fv; }
          e.x = r1(l); e.y = r1(t);
          e.w = r1(Math.max(minW, r - l));
          e.h = r1(Math.max(minH, b - t));
          if (isLine) { e.flipH = fh; e.flipV = fv; }
          render();
        },
        end: function () {
          if (!snapped) return;
          cfg.changed();
          if (cfg.renderAll) cfg.renderAll();
        }
      });
    }

    function shapeDefaults(type, st) {
      const isLine = type === 'line' || type === 'arrow';
      const e = {
        id: nid('e'), type: type, x: 0, y: 0, w: 1, h: 1,
        fill: isLine ? 'none' : normHex(st.fill, DEF_FILL), stroke: normHex(st.stroke, DEF_STROKE), sw: clampSw(st.sw), dash: !!st.dash,
        flipH: false, flipV: false
      };
      if (TEXT_TYPES[type]) Object.assign(e, {
        text: '', color: normHex(st.textColor, DEF_TEXT), fs: clamp(Number(st.fs) || 20, 6, 200), bold: !!st.bold, italic: !!st.italic, underline: !!st.underline,
        align: type === 'text' ? 'left' : 'center', valign: type === 'text' ? 'top' : 'middle'
      });
      return e;
    }

    function startCreate(type, p0) {
      const pg = page(); if (!pg) return;
      const st = cfg.style();
      const isLine = type === 'line' || type === 'arrow';
      const e = shapeDefaults(type, st);
      let added = false;
      const defW = isLine ? 160 : (type === 'ellipse' ? 120 : 170);
      const defH = isLine ? 0.5 : (type === 'ellipse' ? 120 : 92);
      function add() { cfg.snap(); pg.elements.push(e); added = true; selId = e.id; if (cfg.onSelect) cfg.onSelect(e); }
      beginDrag({
        move: function (p) {
          if (!added) { if (Math.abs(p.x - p0.x) < 2 && Math.abs(p.y - p0.y) < 2) return; add(); }
          let l = p0.x, t = p0.y, r = p.x, b = p.y, fh = false, fv = false;
          if (r < l) { const tmp = l; l = r; r = tmp; fh = true; }
          if (b < t) { const tmp = t; t = b; b = tmp; fv = true; }
          e.x = r1(l); e.y = r1(t);
          e.w = r1(Math.max(isLine ? 1 : 4, r - l));
          e.h = r1(Math.max(isLine ? 0.5 : 4, b - t));
          e.flipH = isLine ? fh : false; e.flipV = isLine ? fv : false;
          render();
        },
        end: function () {
          if (!added) {
            add();
            e.x = r1(p0.x); e.y = r1(p0.y); e.w = defW; e.h = defH; e.flipH = false; e.flipV = false;
          } else {
            if (!isLine && (e.w < 6 || e.h < 6)) { e.w = defW; e.h = defH; }
            if (isLine && e.w < 4 && e.h < 5) { e.w = defW; e.h = 0.5; e.flipH = false; e.flipV = false; }
          }
          if (cfg.changed) cfg.changed();
          if (cfg.setTool) cfg.setTool('select');
          if (cfg.renderAll) cfg.renderAll();
        }
      });
    }

    function startFree(p0) {
      const pg = page(); if (!pg) return;
      const st = cfg.style();
      const raw = [{ x: p0.x, y: p0.y }];
      let snapped = false, preview = null;
      if (cfg.setTool) cfg.setTool('draw', { silent: true });
      beginDrag({
        move: function (p) {
          const last = raw[raw.length - 1];
          if (Math.hypot(p.x - last.x, p.y - last.y) < 2) return;
          if (raw.length >= 2000) return;
          if (!snapped) { cfg.snap(); snapped = true; }
          raw.push({ x: p.x, y: p.y });
          if (!preview) {
            preview = document.createElementNS(NS, 'polyline');
            preview.setAttribute('fill', 'none');
            preview.setAttribute('stroke', normHex(st.stroke, DEF_STROKE));
            preview.setAttribute('stroke-width', clampSw(st.sw));
            preview.setAttribute('stroke-linecap', 'round');
            preview.setAttribute('stroke-linejoin', 'round');
            preview.setAttribute('pointer-events', 'none');
            if (st.dash) preview.setAttribute('stroke-dasharray', '6 5');
            svg.appendChild(preview);
          }
          preview.setAttribute('points', raw.map(function (q) { return q.x.toFixed(1) + ',' + q.y.toFixed(1); }).join(' '));
        },
        end: function () {
          if (preview) preview.remove();
          if (!snapped || raw.length < 2) return;
          let minX = 1e9, minY = 1e9, maxX = -1e9, maxY = -1e9;
          raw.forEach(function (q) { minX = Math.min(minX, q.x); maxX = Math.max(maxX, q.x); minY = Math.min(minY, q.y); maxY = Math.max(maxY, q.y); });
          const w = Math.max(4, maxX - minX), h = Math.max(4, maxY - minY);
          const pts = raw.map(function (q) {
            return [Math.round(clamp((q.x - minX) / w, 0, 1) * 10000) / 10000, Math.round(clamp((q.y - minY) / h, 0, 1) * 10000) / 10000];
          });
          const e = {
            id: nid('e'), type: 'free', x: r1(minX), y: r1(minY), w: r1(w), h: r1(h), fill: 'none',
            stroke: normHex(st.stroke, DEF_STROKE), sw: clampSw(st.sw), dash: !!st.dash, flipH: false, flipV: false, points: pts
          };
          pg.elements.push(e); selId = e.id;
          if (cfg.onSelect) cfg.onSelect(e);
          if (cfg.changed) cfg.changed();
          if (cfg.setTool) cfg.setTool('select');
          if (cfg.renderAll) cfg.renderAll();
        }
      });
    }

    function onDown(ev) {
      if (ev.button != null && ev.button !== 0) return;
      if (editing) { finishEdit(); return; }
      const pg = page(); if (!pg) return;
      if (!cfg.canEdit()) return;
      const target = ev.target;
      const p = ptOf(ev);
      const tool = cfg.tool ? cfg.tool() : 'select';
      if (tool === 'text') { ev.preventDefault(); createTextAt(p.x - 10, p.y - 10); return; }
      if (tool === 'draw') { ev.preventDefault(); startFree(p); return; }
      if (SHAPES.indexOf(tool) >= 0 || tool === 'line' || tool === 'arrow') { ev.preventDefault(); startCreate(tool, p); return; }
      /* 选择工具 */
      const handleEl = target && target.closest ? target.closest('.cv-handle') : null;
      const elNode = target && target.closest ? target.closest('.cv-el') : null;
      if (handleEl && sel()) { ev.preventDefault(); startResize(handleEl.getAttribute('data-h'), p); return; }
      if (elNode) {
        const id = elNode.getAttribute('data-eid');
        ev.preventDefault();
        if (id !== selId) select(id);
        startMove(p);
        return;
      }
      if (selId) select(null);
    }

    function onDblClick(ev) {
      if (!cfg.canEdit()) return;
      const target = ev.target;
      const elNode = target && target.closest ? target.closest('.cv-el') : null;
      if (elNode) {
        const e = findEl(elNode.getAttribute('data-eid'));
        if (e && TEXT_TYPES[e.type]) {
          if (selId !== e.id) { selId = e.id; if (cfg.onSelect) cfg.onSelect(e); }
          render(); startEdit(e);
        }
        return;
      }
      const p = ptOf(ev);
      if ((cfg.tool ? cfg.tool() : 'select') === 'select') createTextAt(p.x - 10, p.y - 10);
    }

    svg.addEventListener('pointerdown', onDown);
    svg.addEventListener('dblclick', onDblClick);

    function destroy() {
      endDragListeners(); drag = null;
      if (editing) { try { editing.ta.remove(); } catch (err) { /* ignore */ } editing = null; }
      svg.removeEventListener('pointerdown', onDown);
      svg.removeEventListener('dblclick', onDblClick);
    }

    return {
      stage: stage, pageEl: pageEl, svg: svg, fit: fit, render: render,
      select: select, setSelId: setSelId, getSelected: getSelected, getSelId: function () { return selId; },
      startEditSelected: function () { const e = sel(); if (e && TEXT_TYPES[e.type]) startEdit(e); },
      cancelEdit: function () { if (!editing) return; const ta = editing.ta; editing = null; try { ta.remove(); } catch (err) { /* ignore */ } },
      finishEdit: finishEdit, isEditing: function () { return !!editing; }, isDragging: function () { return !!drag; },
      destroy: destroy
    };
  }

  /* 工具栏：根据工具 / 选中元素同步按钮状态 */
  function cleanSnap(O) {
    const st = O.state; if (!st || !st.editor || !st.undo.length) return;
    const cur = JSON.stringify(st.editor.getModel());
    if (st.undo[st.undo.length - 1] === cur) st.undo.pop();
  }

  /* ======================================================================
     画图编辑器（draw）：单页 .pptx 画布（形状 / 文本 / 线条 / 箭头 / 自由画笔 / 图片）
     ====================================================================== */
  OE.draw = {
    mount: function (root, ctx) {
      const ro = !!ctx.readonly, O = ctx.O;
      let model = isObj(ctx.model) ? ctx.model : {};
      if (!Array.isArray(model.elements)) model.elements = [];
      model.width = W0; model.height = H0;
      model.background = normHex(model.background, '#FFFFFF');
      let tool = 'select';
      const style = { fill: DEF_FILL, stroke: DEF_STROKE, sw: 1.5, dash: false, textColor: DEF_TEXT, fs: 20, bold: false, italic: false, underline: false };
      const dis = ro ? ' disabled' : '';

      root.innerHTML = '<div class="oe-draw">' +
        '<div class="dr-body">' +
          '<div class="dr-tools" id="drTools">' +
            '<button class="dr-tool" type="button" data-tool="select" title="选择 / 移动（V）"><svg class="ic"><use href="#i-move"></use></svg></button>' +
            '<button class="dr-tool" type="button" data-tool="text" title="文本（T）：在画布上点击后输入文字"' + dis + '><span style="font:700 15px Georgia,serif">T</span></button>' +
            '<button class="dr-tool" type="button" data-tool="draw" title="自由画笔（B）：按住拖动绘制"' + dis + '><svg class="ic"><use href="#i-pencil"></use></svg></button>' +
            '<span class="dr-tool-sep"></span>' +
            '<button class="dr-tool" type="button" data-tool="rect" title="矩形（R）"' + dis + '><span style="font-size:17px">▭</span></button>' +
            '<button class="dr-tool" type="button" data-tool="roundRect" title="圆角矩形"' + dis + '><span style="font-size:17px">▢</span></button>' +
            '<button class="dr-tool" type="button" data-tool="ellipse" title="椭圆（O）"' + dis + '><span style="font-size:17px">◯</span></button>' +
            '<button class="dr-tool" type="button" data-tool="diamond" title="菱形"' + dis + '><span style="font-size:17px">◇</span></button>' +
            '<button class="dr-tool" type="button" data-tool="line" title="直线（L）"' + dis + '><span style="font-size:17px">╱</span></button>' +
            '<button class="dr-tool" type="button" data-tool="arrow" title="箭头（A）"' + dis + '><span style="font-size:17px">↗</span></button>' +
            '<button class="dr-tool" type="button" id="drImgBtn" title="插入图片（≤ 5 MB）"' + dis + '><svg class="ic"><use href="#i-img"></use></svg></button>' +
            '<input type="file" id="drFile" accept="image/png,image/jpeg,image/gif,image/webp" hidden>' +
            '<span class="dr-tool-sep"></span>' +
            '<label class="dr-tool" title="填充色：作用于选中的图形，并作为新图形的默认填充"><span style="font-size:11px">填</span><input type="color" id="drFill" value="' + DEF_FILL + '"' + dis + '></label>' +
            '<label class="dr-tool" title="描边色：作用于选中的图形 / 线条，并作为默认描边"><span style="font-size:11px">边</span><input type="color" id="drStroke" value="' + DEF_STROKE + '"' + dis + '></label>' +
            '<div class="dr-tool" title="线宽（pt，0.25–20）"><input type="number" id="drSw" min="0.25" max="20" step="0.5" value="1.5" style="width:42px;height:24px;text-align:center;border:1px solid #E4E2DC;border-radius:6px;font-size:11px;padding:0"' + dis + '></div>' +
            '<button class="dr-tool" type="button" id="drDash" title="虚线描边"' + dis + '><span style="font-size:15px">┄</span></button>' +
            '<span class="dr-tool-sep"></span>' +
            '<button class="dr-tool" type="button" id="drUp" title="上移一层（Ctrl+]）"' + dis + '><span style="font-size:15px">⬆</span></button>' +
            '<button class="dr-tool" type="button" id="drDown" title="下移一层（Ctrl+[）"' + dis + '><span style="font-size:15px">⬇</span></button>' +
            '<button class="dr-tool" type="button" id="drDel" title="删除选中的图形（Delete）"' + dis + '><svg class="ic"><use href="#i-trash"></use></svg></button>' +
            '<span class="dr-tool-sep"></span>' +
            '<label class="dr-tool" title="画布背景色"><span style="font-size:11px">底</span><input type="color" id="drBg" value="' + model.background + '"' + dis + '></label>' +
          '</div>' +
          '<div class="dr-main" id="drMain"></div>' +
        '</div>' +
      '</div>';

      const mainEl = root.querySelector('#drMain');
      const hintEl = document.createElement('div'); hintEl.className = 'cv-hintbar';
      /* v0.13.0：嵌入正文工作台时 #drTools 会被搬进蓝工具栏（#bodyBar），工具栏内控件从 tbEl 里找 */
      const tbEl = root.querySelector('#drTools');
      const q = function (s) { return root.querySelector(s) || (tbEl ? tbEl.querySelector(s) : null); };

      const cnv = createCanvas(mainEl, {
        page: function () { return model; },
        canEdit: function () { return !ro; },
        tool: function () { return tool; },
        style: function () { return style; },
        setTool: function (t, opt) { setTool(t, opt); },
        snap: function () { O.snap(); },
        changed: function () { O.afterChange(); },
        cleanSnap: function () { cleanSnap(O); },
        onSelect: function (el) { syncTools(el); },
        renderAll: function () { renderAll(); },
        O: O
      });
      mainEl.appendChild(hintEl);
      mainEl.appendChild(cnv.stage);

      function hintOf(t) {
        if (ro) return '<b>只读</b>：条目已锁定，可查看与下载原件；解锁后才能编辑。';
        if (t === 'select') return '<b>选择</b>：拖动图形移动 · 拖动控制点缩放 · 双击文字直接修改 · Delete 删除 · 方向键微调';
        if (t === 'text') return '<b>文本</b>：在画布上点击即可输入文字（Esc / 点击别处完成）';
        if (t === 'draw') return '<b>自由画笔</b>：按住鼠标拖动绘制任意曲线';
        if (t === 'image') return '<b>图片</b>：点击左侧图片按钮选择文件插入';
        return '<b>拖拽绘制</b>：在画布上按住拖动决定大小；单击则按默认大小创建';
      }
      function renderAll() { cnv.fit(); cnv.render(); syncTools(cnv.getSelected()); }
      function setTool(t, opt) {
        if (TOOLS.indexOf(t) < 0) t = 'select';
        if (ro && t !== 'select') t = 'select';
        if (t === tool) { if (!opt || !opt.silent) syncTools(cnv.getSelected()); return; }
        if (cnv.isEditing()) cnv.finishEdit();
        tool = t;
        cnv.svg.classList.toggle('tool-draw', t === 'draw');
        cnv.svg.classList.toggle('tool-text', t === 'text');
        if (t !== 'select' && cnv.getSelId()) cnv.select(null);
        hintEl.innerHTML = hintOf(t);
        syncTools(cnv.getSelected());
      }
      function syncTools(el) {
        (tbEl || root).querySelectorAll('[data-tool]').forEach(function (b) { b.classList.toggle('on', b.getAttribute('data-tool') === tool); });
        const fillEl = q('#drFill'), strokeEl = q('#drStroke'), swEl = q('#drSw'), dashEl = q('#drDash'), bgEl = q('#drBg');
        bgEl.value = normHex(model.background, '#FFFFFF');
        if (el) {
          if (FILL_TYPES[el.type] && !isNone(el.fill)) { fillEl.value = normHex(el.fill, DEF_FILL); style.fill = fillEl.value; }
          if (STROKE_TYPES[el.type] && !isNone(el.stroke)) { strokeEl.value = normHex(el.stroke, DEF_STROKE); style.stroke = strokeEl.value; }
          if (STROKE_TYPES[el.type]) { style.sw = clampSw(el.sw); style.dash = !!el.dash; }
        }
        if (document.activeElement !== swEl) swEl.value = style.sw;
        dashEl.classList.toggle('on', !!style.dash);
      }

      /* ---------- 工具按钮 ---------- */
      root.querySelectorAll('[data-tool]').forEach(function (b) {
        b.addEventListener('click', function () { setTool(b.getAttribute('data-tool')); });
      });
      q('#drFill').addEventListener('change', function () {
        const v = normHex(this.value, DEF_FILL); style.fill = v;
        const el = cnv.getSelected();
        if (el && FILL_TYPES[el.type] && String(el.fill || '').toUpperCase() !== v) { O.snap(); el.fill = v; O.afterChange(); renderAll(); }
      });
      q('#drStroke').addEventListener('change', function () {
        const v = normHex(this.value, DEF_STROKE); style.stroke = v;
        const el = cnv.getSelected();
        if (el && STROKE_TYPES[el.type] && String(el.stroke || '').toUpperCase() !== v) { O.snap(); el.stroke = v; O.afterChange(); renderAll(); }
      });
      q('#drSw').addEventListener('change', function () {
        const v = clampSw(this.value); style.sw = v; this.value = v;
        const el = cnv.getSelected();
        if (el && STROKE_TYPES[el.type] && Number(el.sw) !== v) { O.snap(); el.sw = v; O.afterChange(); renderAll(); }
      });
      q('#drDash').addEventListener('click', function () {
        const el = cnv.getSelected();
        if (el && STROKE_TYPES[el.type]) { O.snap(); el.dash = !el.dash; style.dash = !!el.dash; O.afterChange(); renderAll(); }
        else { style.dash = !style.dash; syncTools(cnv.getSelected()); }
      });
      q('#drBg').addEventListener('change', function () {
        const v = normHex(this.value, '#FFFFFF');
        if (normHex(model.background, '#FFFFFF') === v) return;
        O.snap(); model.background = v; O.afterChange(); renderAll();
      });
      q('#drUp').addEventListener('click', function () { reorder(1); });
      q('#drDown').addEventListener('click', function () { reorder(-1); });
      q('#drDel').addEventListener('click', function () { delSelected(); });
      q('#drFile').addEventListener('change', function () { const f = this.files && this.files[0]; this.value = ''; if (f) insertImage(f); });
      q('#drImgBtn').addEventListener('click', function () { if (!ro) q('#drFile').click(); });

      function reorder(dir) {
        if (ro) return;
        const el = cnv.getSelected(); if (!el) { toast('请先点选一个图形'); return; }
        const i = model.elements.indexOf(el), j = i + dir;
        if (i < 0 || j < 0 || j >= model.elements.length) return;
        O.snap();
        model.elements.splice(i, 1); model.elements.splice(j, 0, el);
        O.afterChange(); renderAll();
      }
      function delSelected() {
        if (ro) return;
        const el = cnv.getSelected(); if (!el) return;
        O.snap();
        model.elements = model.elements.filter(function (x) { return x.id !== el.id; });
        cnv.setSelId(null); syncTools(null);
        O.afterChange(); renderAll();
      }
      function nudge(dx, dy) {
        if (ro) return;
        const el = cnv.getSelected(); if (!el) return;
        O.snap(); el.x = r1(clamp((+el.x || 0) + dx, -300, 1160)); el.y = r1(clamp((+el.y || 0) + dy, -300, 760));
        O.afterChange(); renderAll();
      }
      function insertImage(file) {
        if (ro) return;
        if (!/^image\/(png|jpeg|gif|webp)$/i.test(file.type || '')) { toast('仅支持 PNG / JPG / GIF / WebP 图片'); return; }
        if (file.size > 5 * 1024 * 1024) { toast('图片不能超过 5 MB，请压缩后再插入'); return; }
        const rd = new FileReader();
        rd.onerror = function () { toast('图片读取失败'); };
        rd.onload = function () {
          const url = String(rd.result || '');
          const img = new Image();
          img.onload = function () {
            const nw = img.naturalWidth || 320, nh = img.naturalHeight || 180;
            let w = 320, h = Math.round(320 * nh / nw);
            if (h > 420) { h = 420; w = Math.round(420 * nw / nh); }
            const n = model.elements.length;
            const x = clamp(90 + (n % 6) * 26, 0, W0 - w), y = clamp(80 + (n % 6) * 22, 0, H0 - h);
            const el = { id: nid('e'), type: 'image', x: x, y: y, w: w, h: h, fill: 'none', stroke: 'none', sw: 1.5, dash: false, flipH: false, flipV: false, src: url };
            O.snap(); model.elements.push(el);
            cnv.setSelId(el.id); syncTools(el);
            O.afterChange(); renderAll();
            toast('已插入图片，保存后会写入办公原件');
          };
          img.onerror = function () { toast('图片无法解析，请换一张'); };
          img.src = url;
        };
        rd.readAsDataURL(file);
      }

      function onKey(e) {
        if (cnv.isEditing()) return false;
        const k = (e.key || '').toLowerCase(), mod = e.ctrlKey || e.metaKey;
        if (mod && k === 'z') { if (e.shiftKey) O.redo(); else O.undo(); return true; }
        if (mod && k === 'y') { O.redo(); return true; }
        const tg = e.target;
        if (tg && /^(INPUT|TEXTAREA|SELECT)$/.test(tg.tagName)) return false;
        if (ro) return false;
        if (mod && (k === ']' || k === '[')) { reorder(k === ']' ? 1 : -1); return true; }
        if (k === 'delete' || k === 'backspace') { if (cnv.getSelected()) { delSelected(); return true; } return false; }
        if (k.indexOf('arrow') === 0) {
          if (!cnv.getSelected()) return false;
          const st = e.shiftKey ? 10 : 1;
          if (k === 'arrowleft') nudge(-st, 0); else if (k === 'arrowright') nudge(st, 0);
          else if (k === 'arrowup') nudge(0, -st); else if (k === 'arrowdown') nudge(0, st);
          return true;
        }
        if (mod || e.altKey) return false;
        const map = { v: 'select', t: 'text', b: 'draw', r: 'rect', o: 'ellipse', l: 'line', a: 'arrow' };
        if (map[k]) { setTool(map[k]); return true; }
        return false;
      }
      function onEscape() {
        if (cnv.isEditing()) { cnv.finishEdit(); return true; }
        if (tool !== 'select') { setTool('select'); return true; }
        return false;
      }
      function beforeOp() { if (cnv.isEditing()) cnv.finishEdit(); }
      function setModel(m) {
        cnv.cancelEdit();
        if (!isObj(m)) m = { width: W0, height: H0, background: '#FFFFFF', elements: [] };
        if (!Array.isArray(m.elements)) m.elements = [];
        m.width = W0; m.height = H0; m.background = normHex(m.background, '#FFFFFF');
        model = m;
        cnv.setSelId(null);
        renderAll();
      }
      function onResize() { cnv.fit(); cnv.render(); }
      let roObs = null;
      try { if (window.ResizeObserver) { roObs = new ResizeObserver(onResize); roObs.observe(cnv.stage); } } catch (err) { /* ignore */ }
      window.addEventListener('resize', onResize);

      setTool('select', { silent: true });
      hintEl.innerHTML = hintOf('select');
      renderAll();

      return {
        getModel: function () { return model; }, setModel: setModel,
        focus: function () { },
        beforeSave: function () { if (cnv.isEditing()) cnv.finishEdit(); },
        beforeOp: beforeOp, onKey: onKey, onEscape: onEscape,
        destroy: function () {
          window.removeEventListener('resize', onResize);
          if (roObs) { try { roObs.disconnect(); } catch (err) { /* ignore */ } }
          cnv.destroy();
        }
      };
    }
  };

  /* ======================================================================
     PPT 编辑器（ppt）：多页 .pptx 演示（缩略图 / 增删复制页 / 版式 / 备注 / 放映）
     ====================================================================== */
  OE.ppt = {
    mount: function (root, ctx) {
      const ro = !!ctx.readonly, O = ctx.O;
      let model = isObj(ctx.model) ? ctx.model : {};
      if (!Array.isArray(model.slides) || !model.slides.length) model.slides = [{ id: nid('s'), background: '#FFFFFF', notes: '', elements: [] }];
      model.slides.forEach(function (s) { if (!Array.isArray(s.elements)) s.elements = []; s.background = normHex(s.background, '#FFFFFF'); if (typeof s.notes !== 'string') s.notes = ''; if (!s.id) s.id = nid('s'); });
      model.width = W0; model.height = H0;
      let active = clamp(parseInt(model.active, 10) || 0, 0, model.slides.length - 1);
      model.active = active;
      let tool = 'select', presenting = null;
      const style = { fill: DEF_FILL, stroke: DEF_STROKE, sw: 1.5, dash: false, textColor: DEF_TEXT, fs: 20, bold: false, italic: false, underline: false };
      const dis = ro ? ' disabled' : '';
      const FS_LIST = [12, 14, 16, 18, 20, 24, 28, 32, 36, 40, 44, 54, 66];

      root.innerHTML = '<div class="oe-ppt">' +
        '<div class="oe-tb" id="ppTb">' +
          '<button class="tb-btn" type="button" data-pcmd="undo" title="撤销（Ctrl+Z）"' + dis + '><svg class="ic"><use href="#i-undo"></use></svg></button>' +
          '<button class="tb-btn" type="button" data-pcmd="redo" title="重做（Ctrl+Y）"' + dis + '><svg class="ic"><use href="#i-redo"></use></svg></button>' +
          '<span class="tb-sep"></span>' +
          '<button class="tb-btn" type="button" data-tool="select" title="选择 / 移动（V）"><svg class="ic"><use href="#i-move"></use></svg></button>' +
          '<button class="tb-btn" type="button" data-tool="text" title="文本框（T）：在画布上点击后输入"' + dis + '><b style="font-family:Georgia,serif">T</b></button>' +
          '<button class="tb-btn" type="button" data-tool="rect" title="矩形（R）"' + dis + '>▭</button>' +
          '<button class="tb-btn" type="button" data-tool="roundRect" title="圆角矩形"' + dis + '>▢</button>' +
          '<button class="tb-btn" type="button" data-tool="ellipse" title="椭圆（O）"' + dis + '>◯</button>' +
          '<button class="tb-btn" type="button" data-tool="diamond" title="菱形"' + dis + '>◇</button>' +
          '<button class="tb-btn" type="button" data-tool="line" title="直线（L）"' + dis + '>╱</button>' +
          '<button class="tb-btn" type="button" data-tool="arrow" title="箭头（A）"' + dis + '>↗</button>' +
          '<button class="tb-btn" type="button" id="ppImgBtn" title="插入图片（≤ 5 MB）"' + dis + '><svg class="ic"><use href="#i-img"></use></svg></button>' +
          '<input type="file" id="ppFile" accept="image/png,image/jpeg,image/gif,image/webp" hidden>' +
          '<span class="tb-sep"></span>' +
          '<label class="tb-color" title="填充色（选中的图形 / 默认填充）"><span style="font-size:11px">填</span><input type="color" id="ppFill" value="' + DEF_FILL + '"' + dis + '></label>' +
          '<label class="tb-color" title="描边色（选中的图形 / 线条）"><span style="font-size:11px">边</span><input type="color" id="ppStroke" value="' + DEF_STROKE + '"' + dis + '></label>' +
          '<select class="tb-sel bd" id="ppSw" title="线宽（pt）"' + dis + '><option value="0.5">0.5 pt</option><option value="1">1 pt</option><option value="1.5" selected>1.5 pt</option><option value="2">2 pt</option><option value="3">3 pt</option><option value="4">4 pt</option><option value="6">6 pt</option></select>' +
          '<button class="tb-btn" type="button" id="ppDash" title="虚线描边"' + dis + '><span style="font-size:15px">┄</span></button>' +
          '<span class="tb-sep"></span>' +
          '<button class="tb-btn" type="button" data-tx="bold" title="加粗（Ctrl+B）"' + dis + '><b style="font-family:Georgia,serif">B</b></button>' +
          '<button class="tb-btn" type="button" data-tx="italic" title="斜体（Ctrl+I）"' + dis + '><i style="font-family:Georgia,serif">I</i></button>' +
          '<button class="tb-btn" type="button" data-tx="underline" title="下划线（Ctrl+U）"' + dis + '><u>U</u></button>' +
          '<select class="tb-sel bd" id="ppFs" title="字号（pt）"' + dis + '>' + FS_LIST.map(function (n) { return '<option value="' + n + '"' + (n === 20 ? ' selected' : '') + '>' + n + ' 号字</option>'; }).join('') + '</select>' +
          '<label class="tb-color" title="文字颜色"><span style="font-weight:600">A</span><input type="color" id="ppColor" value="' + DEF_TEXT + '"' + dis + '></label>' +
          '<button class="tb-btn txt" type="button" data-al="left" title="左对齐"' + dis + '>左</button>' +
          '<button class="tb-btn txt" type="button" data-al="center" title="居中"' + dis + '>中</button>' +
          '<button class="tb-btn txt" type="button" data-al="right" title="右对齐"' + dis + '>右</button>' +
          '<span class="tb-sep"></span>' +
          '<button class="tb-btn" type="button" id="ppUp" title="上移一层（Ctrl+]）"' + dis + '><span style="font-size:14px">⬆</span></button>' +
          '<button class="tb-btn" type="button" id="ppDown" title="下移一层（Ctrl+[）"' + dis + '><span style="font-size:14px">⬇</span></button>' +
          '<button class="tb-btn" type="button" id="ppDel" title="删除选中的元素（Delete）"' + dis + '><svg class="ic"><use href="#i-trash"></use></svg></button>' +
          '<label class="tb-color" title="当前页背景色"><span style="font-size:11px">底</span><input type="color" id="ppBg" value="#FFFFFF"' + dis + '></label>' +
          '<span class="tb-sp"></span>' +
          '<span class="tb-tx" id="ppHint"></span>' +
          '<button class="tb-btn txt" type="button" id="ppPresent" title="从当前页开始全屏放映（方向键翻页，Esc 退出）">▶ 放映</button>' +
        '</div>' +
        '<div class="pp-body">' +
          '<aside class="pp-side">' +
            '<div class="pp-side-head">' +
              '<select class="tb-sel" id="ppLayout" title="新页版式"' + dis + '><option value="title">标题页</option><option value="titleContent">标题和内容</option><option value="twoCol">两栏内容</option><option value="titleOnly">仅标题</option><option value="blank">空白</option></select>' +
              '<button class="pp-addbtn" type="button" id="ppAdd" title="在当前页后插入新的一页"' + dis + '>＋ 新页</button>' +
            '</div>' +
            '<div class="pp-list" id="ppList"></div>' +
          '</aside>' +
          '<div class="pp-main">' +
            '<div class="pp-canvas" id="ppCanvas"></div>' +
            '<div class="pp-notes"><span>演讲者备注</span><textarea id="ppNotes" maxlength="3000" placeholder="写下这一页的讲稿备注（会保存进 PPT 的备注页，放映时不显示）"' + (ro ? ' readonly' : '') + '></textarea></div>' +
          '</div>' +
        '</div>' +
      '</div>';

      const canvasHost = root.querySelector('#ppCanvas');
      const hintEl = document.createElement('div'); hintEl.className = 'cv-hintbar';
      const listEl = root.querySelector('#ppList'), notesEl = root.querySelector('#ppNotes');
      /* v0.13.0：嵌入正文工作台时 #ppTb 会被搬进蓝工具栏（#bodyBar），工具栏内控件从 tbEl 里找 */
      const tbEl = root.querySelector('#ppTb');
      const q = function (s) { return root.querySelector(s) || (tbEl ? tbEl.querySelector(s) : null); };

      function slide() { if (active < 0) active = 0; if (active > model.slides.length - 1) active = model.slides.length - 1; return model.slides[active]; }

      const cnv = createCanvas(canvasHost, {
        page: function () { return slide(); },
        canEdit: function () { return !ro; },
        tool: function () { return tool; },
        style: function () { return style; },
        setTool: function (t, opt) { setTool(t, opt); },
        snap: function () { O.snap(); },
        changed: function () { O.afterChange(); },
        cleanSnap: function () { cleanSnap(O); },
        onSelect: function (el) { syncTools(el); },
        renderAll: function () { renderAll(); },
        O: O
      });
      canvasHost.appendChild(hintEl);
      canvasHost.appendChild(cnv.stage);

      /* ---------- 渲染 ---------- */
      function renderThumbs() {
        const html = model.slides.map(function (s, i) {
          return '<div class="pp-thumb' + (i === active ? ' on' : '') + '" data-si="' + i + '" title="第 ' + (i + 1) + ' 页">' +
            '<span class="pp-thumb-no">' + (i + 1) + '</span>' +
            '<div class="pp-thumb-box">' + renderPageSvg(s, { edit: false, prefix: 't' + i, O: O }) + '</div>' +
            (ro ? '' : '<div class="pp-thumb-ops">' +
              '<button type="button" data-op="dup" title="复制此页">⧉</button>' +
              '<button type="button" data-op="up" title="上移">↑</button>' +
              '<button type="button" data-op="down" title="下移">↓</button>' +
              '<button type="button" class="del" data-op="del" title="删除此页">✕</button>' +
            '</div>') +
          '</div>';
        }).join('');
        listEl.innerHTML = html;
      }
      function syncHeader() {
        const st = O.state || {};
        const of = st.office || {};
        const sub = document.getElementById('oeSub');
        if (!sub) return;
        // v0.11.0：知识文档正文内办公块 —— 顶栏保留「正文办公块 · 属于知识文档「…」」归属信息
        const pre = st.blockId ? ('正文办公块 · 属于知识文档「' + (st.ownerTitle || st.itemId) + '」 · ') : '';
        sub.textContent = pre + '第 ' + (active + 1) + ' / ' + model.slides.length + ' 页 · ' + (of.label || 'PPT 演示') + ' · ' + (of.mime || '') + ' · 与 WPS / Microsoft Office 兼容';
      }
      function syncNotes() { const s = slide(); if (notesEl && document.activeElement !== notesEl) notesEl.value = s ? (s.notes || '') : ''; }
      function renderAll() { cnv.fit(); cnv.render(); renderThumbs(); syncHeader(); syncNotes(); syncTools(cnv.getSelected()); }

      function hintOf(t) {
        if (ro) return '<b>只读</b>：条目已锁定，可查看与下载原件；解锁后才能编辑。';
        if (t === 'select') return '<b>选择</b>：拖动移动 · 控制点缩放 · 双击文字直接修改 · Delete 删除 · 方向键微调';
        if (t === 'text') return '<b>文本框</b>：在画布上点击即可输入文字（Esc / 点击别处完成）';
        return '<b>拖拽绘制</b>：按住拖动决定大小；单击则按默认大小创建';
      }
      function setTool(t, opt) {
        if (TOOLS.indexOf(t) < 0) t = 'select';
        if (ro && t !== 'select') t = 'select';
        if (t === tool) { if (!opt || !opt.silent) syncTools(cnv.getSelected()); return; }
        if (cnv.isEditing()) cnv.finishEdit();
        tool = t;
        cnv.svg.classList.toggle('tool-draw', t === 'draw');
        cnv.svg.classList.toggle('tool-text', t === 'text');
        if (t !== 'select' && cnv.getSelId()) cnv.select(null);
        hintEl.innerHTML = hintOf(t);
        syncTools(cnv.getSelected());
      }
      function syncTools(el) {
        (tbEl || root).querySelectorAll('[data-tool]').forEach(function (b) { b.classList.toggle('on', b.getAttribute('data-tool') === tool); });
        const fillEl = q('#ppFill'), strokeEl = q('#ppStroke'), swEl = q('#ppSw'), dashEl = q('#ppDash'), bgEl = q('#ppBg');
        const fsEl = q('#ppFs'), colorEl = q('#ppColor');
        const s = slide();
        bgEl.value = s ? normHex(s.background, '#FFFFFF') : '#FFFFFF';
        if (el) {
          if (FILL_TYPES[el.type] && !isNone(el.fill)) { fillEl.value = normHex(el.fill, DEF_FILL); style.fill = fillEl.value; }
          if (STROKE_TYPES[el.type] && !isNone(el.stroke)) { strokeEl.value = normHex(el.stroke, DEF_STROKE); style.stroke = strokeEl.value; }
          if (STROKE_TYPES[el.type]) { style.sw = clampSw(el.sw); style.dash = !!el.dash; }
          if (TEXT_TYPES[el.type]) {
            style.bold = !!el.bold; style.italic = !!el.italic; style.underline = !!el.underline;
            style.fs = clamp(Number(el.fs) || 20, 6, 200); style.textColor = normHex(el.color, DEF_TEXT);
            colorEl.value = style.textColor;
            if (document.activeElement !== fsEl) { const has = Array.prototype.some.call(fsEl.options, function (o) { return +o.value === style.fs; }); fsEl.value = has ? String(style.fs) : '20'; }
          }
        }
        if (el && TEXT_TYPES[el.type]) {
          q('[data-tx="bold"]').classList.toggle('on', !!el.bold);
          q('[data-tx="italic"]').classList.toggle('on', !!el.italic);
          q('[data-tx="underline"]').classList.toggle('on', !!el.underline);
          (tbEl || root).querySelectorAll('[data-al]').forEach(function (b) { b.classList.toggle('on', b.getAttribute('data-al') === (el.align || 'left')); });
        } else {
          q('[data-tx="bold"]').classList.toggle('on', !!style.bold);
          q('[data-tx="italic"]').classList.toggle('on', !!style.italic);
          q('[data-tx="underline"]').classList.toggle('on', !!style.underline);
          (tbEl || root).querySelectorAll('[data-al]').forEach(function (b) { b.classList.remove('on'); });
        }
        if (document.activeElement !== swEl) swEl.value = String(clampSw(style.sw));
        dashEl.classList.toggle('on', !!style.dash);
      }

      /* ---------- 工具栏事件 ---------- */
      root.querySelectorAll('[data-tool]').forEach(function (b) { b.addEventListener('click', function () { setTool(b.getAttribute('data-tool')); }); });
      q('[data-pcmd="undo"]').addEventListener('click', function () { O.undo(); });
      q('[data-pcmd="redo"]').addEventListener('click', function () { O.redo(); });
      q('#ppFill').addEventListener('change', function () {
        const v = normHex(this.value, DEF_FILL); style.fill = v;
        const el = cnv.getSelected();
        if (el && FILL_TYPES[el.type] && String(el.fill || '').toUpperCase() !== v) { O.snap(); el.fill = v; O.afterChange(); renderAll(); }
      });
      q('#ppStroke').addEventListener('change', function () {
        const v = normHex(this.value, DEF_STROKE); style.stroke = v;
        const el = cnv.getSelected();
        if (el && STROKE_TYPES[el.type] && String(el.stroke || '').toUpperCase() !== v) { O.snap(); el.stroke = v; O.afterChange(); renderAll(); }
      });
      q('#ppSw').addEventListener('change', function () {
        const v = clampSw(this.value); style.sw = v;
        const el = cnv.getSelected();
        if (el && STROKE_TYPES[el.type] && Number(el.sw) !== v) { O.snap(); el.sw = v; O.afterChange(); renderAll(); }
      });
      q('#ppDash').addEventListener('click', function () {
        const el = cnv.getSelected();
        if (el && STROKE_TYPES[el.type]) { O.snap(); el.dash = !el.dash; style.dash = !!el.dash; O.afterChange(); renderAll(); }
        else { style.dash = !style.dash; syncTools(cnv.getSelected()); }
      });
      root.querySelectorAll('[data-tx]').forEach(function (b) {
        const key = b.getAttribute('data-tx');
        b.addEventListener('click', function () {
          if (ro) return;
          const el = cnv.getSelected();
          if (el && TEXT_TYPES[el.type]) {
            if (cnv.isEditing()) cnv.finishEdit();
            O.snap(); el[key] = !el[key]; style[key] = !!el[key]; O.afterChange(); renderAll();
          } else { style[key] = !style[key]; syncTools(el); }
        });
      });
      q('#ppFs').addEventListener('change', function () {
        const v = clamp(Number(this.value) || 20, 6, 200); style.fs = v;
        const el = cnv.getSelected();
        if (el && TEXT_TYPES[el.type] && Number(el.fs) !== v) { if (cnv.isEditing()) cnv.finishEdit(); O.snap(); el.fs = v; O.afterChange(); renderAll(); }
      });
      q('#ppColor').addEventListener('change', function () {
        const v = normHex(this.value, DEF_TEXT); style.textColor = v;
        const el = cnv.getSelected();
        if (el && TEXT_TYPES[el.type] && String(el.color || '').toUpperCase() !== v) { O.snap(); el.color = v; O.afterChange(); renderAll(); }
      });
      (tbEl || root).querySelectorAll('[data-al]').forEach(function (b) {
        const al = b.getAttribute('data-al');
        b.addEventListener('click', function () {
          if (ro) return;
          const el = cnv.getSelected();
          if (el && TEXT_TYPES[el.type] && (el.align || 'left') !== al) { if (cnv.isEditing()) cnv.finishEdit(); O.snap(); el.align = al; O.afterChange(); renderAll(); }
        });
      });
      q('#ppUp').addEventListener('click', function () { reorder(1); });
      q('#ppDown').addEventListener('click', function () { reorder(-1); });
      q('#ppDel').addEventListener('click', function () { delSelected(); });
      q('#ppBg').addEventListener('change', function () {
        const v = normHex(this.value, '#FFFFFF'); const s = slide(); if (!s || s.background === v) return;
        O.snap(); s.background = v; O.afterChange(); renderAll();
      });
      q('#ppFile').addEventListener('change', function () { const f = this.files && this.files[0]; this.value = ''; if (f) insertImage(f); });
      q('#ppImgBtn').addEventListener('click', function () { if (!ro) q('#ppFile').click(); });
      q('#ppAdd').addEventListener('click', function () {
        if (ro) return;
        if (model.slides.length >= 80) { toast('最多 80 页'); return; }
        if (cnv.isEditing()) cnv.finishEdit();
        const layout = q('#ppLayout').value;
        O.snap();
        const s = buildLayoutSlide(layout);
        model.slides.splice(active + 1, 0, s);
        active = active + 1; model.active = active;
        cnv.setSelId(null); syncTools(null);
        O.afterChange(); renderAll();
        try { canvasHost.querySelector('.cv-stage').scrollTop = 0; } catch (err) { /* ignore */ }
      });

      /* ---------- 缩略图操作 ---------- */
      listEl.addEventListener('click', function (ev) {
        const t = ev.target;
        const opBtn = t && t.closest ? t.closest('[data-op]') : null;
        const th = t && t.closest ? t.closest('.pp-thumb') : null;
        if (!th) return;
        const i = parseInt(th.getAttribute('data-si'), 10) || 0;
        if (opBtn) { ev.stopPropagation(); thumbOp(opBtn.getAttribute('data-op'), i); return; }
        if (i !== active) switchSlide(i);
      });
      function switchSlide(i) {
        if (i < 0 || i > model.slides.length - 1) return;
        if (cnv.isEditing()) cnv.finishEdit();
        active = i; model.active = active;
        cnv.setSelId(null);
        renderAll();
        try { const st = canvasHost.querySelector('.cv-stage'); if (st) st.scrollTop = 0; } catch (err) { /* ignore */ }
      }
      function thumbOp(op, i) {
        if (ro) return;
        const n = model.slides.length;
        if (op === 'dup') {
          if (n >= 80) { toast('最多 80 页'); return; }
          if (cnv.isEditing()) cnv.finishEdit();
          O.snap();
          const src = model.slides[i], cp = clone(src);
          cp.id = nid('s');
          cp.elements = (cp.elements || []).map(function (e) { const c = clone(e); c.id = nid('e'); return c; });
          model.slides.splice(i + 1, 0, cp);
          active = i + 1; model.active = active;
          cnv.setSelId(null);
          O.afterChange(); renderAll();
          toast('已复制第 ' + (i + 1) + ' 页');
        } else if (op === 'up' || op === 'down') {
          const j = op === 'up' ? i - 1 : i + 1;
          if (j < 0 || j >= n) return;
          if (cnv.isEditing()) cnv.finishEdit();
          O.snap();
          const cur = model.slides.splice(i, 1)[0];
          model.slides.splice(j, 0, cur);
          if (active === i) active = j; else if (active === j) active = i;
          model.active = active;
          O.afterChange(); renderAll();
        } else if (op === 'del') {
          if (n <= 1) { toast('至少保留一页幻灯片'); return; }
          O.ask('删除幻灯片', '确定删除第 ' + (i + 1) + ' 页吗？删除后可以通过撤销（Ctrl+Z）恢复。', '删除', '取消', function () {
            O.snap();
            model.slides.splice(i, 1);
            if (active > i) active -= 1; else if (active === i) active = Math.min(active, model.slides.length - 1);
            active = clamp(active, 0, model.slides.length - 1); model.active = active;
            if (cnv.isEditing()) cnv.finishEdit();
            cnv.setSelId(null);
            O.afterChange(); renderAll();
            toast('已删除第 ' + (i + 1) + ' 页');
          });
        }
      }
      const api = {};

      /* ---------- 版式模板 ---------- */
      function mkText(x, y, w, h, text, fs, o) {
        return Object.assign({
          id: nid('e'), type: 'text', x: x, y: y, w: w, h: h, text: text, fill: 'none', stroke: 'none', sw: 1.5, dash: false, flipH: false, flipV: false,
          color: DEF_TEXT, fs: fs, bold: false, italic: false, underline: false, align: 'left', valign: 'top'
        }, o || {});
      }
      function buildLayoutSlide(layout) {
        const els = [];
        const title = function (t, o) { els.push(mkText(64, 40, 832, 72, t, 32, Object.assign({ bold: true, valign: 'middle' }, o || {}))); };
        if (layout === 'title') {
          els.push(mkText(150, 176, 660, 84, '单击输入标题', 44, { bold: true, align: 'center', valign: 'middle' }));
          els.push(mkText(210, 284, 540, 48, '单击输入副标题', 20, { color: '#6B7280', align: 'center', valign: 'middle' }));
        } else if (layout === 'titleContent') {
          title('单击输入标题');
          els.push(mkText(64, 136, 832, 350, '单击输入正文\n• 要点一\n• 要点二\n• 要点三', 22, { valign: 'top' }));
        } else if (layout === 'twoCol') {
          title('单击输入标题');
          els.push(mkText(64, 136, 400, 350, '左栏内容\n• 要点一\n• 要点二', 20, { valign: 'top' }));
          els.push(mkText(496, 136, 400, 350, '右栏内容\n• 要点一\n• 要点二', 20, { valign: 'top' }));
        } else if (layout === 'titleOnly') {
          title('单击输入标题', { fs: 36 });
        }
        return { id: nid('s'), background: '#FFFFFF', notes: '', elements: els };
      }

      /* ---------- 备注 ---------- */
      notesEl.addEventListener('focus', function () { if (!ro) O.snap(); });
      notesEl.addEventListener('input', function () {
        if (ro) return;
        const s = slide(); if (!s) return;
        if ((s.notes || '') === notesEl.value) return;
        s.notes = notesEl.value;
        O.afterChange();
      });

      /* ---------- 放映 ---------- */
      function paintPresent() {
        if (!presenting) return;
        const s = model.slides[presenting.idx]; if (!s) return;
        const box = presenting.overlay.querySelector('#ppPresentBox');
        const no = presenting.overlay.querySelector('#ppPresentNo');
        if (box) box.innerHTML = renderPageSvg(s, { edit: false, prefix: 'ps', O: O });
        if (no) no.textContent = (presenting.idx + 1) + ' / ' + model.slides.length;
      }
      function stepPresent(d) {
        if (!presenting) return;
        const n = model.slides.length;
        presenting.idx = (presenting.idx + d + n) % n;
        paintPresent();
      }
      function enterPresent() {
        if (presenting) return;
        if (cnv.isEditing()) cnv.finishEdit();
        const ov = document.createElement('div');
        ov.className = 'pp-present';
        ov.innerHTML = '<div class="pp-present-box" id="ppPresentBox"></div>' +
          '<div class="pp-present-bar"><button type="button" data-p="prev">← 上一页</button><span id="ppPresentNo"></span><button type="button" data-p="next">下一页 →</button><button type="button" data-p="exit">退出放映（Esc）</button></div>';
        document.body.appendChild(ov);
        presenting = { idx: active, overlay: ov };
        ov.addEventListener('click', function (ev) {
          const b = ev.target && ev.target.closest ? ev.target.closest('[data-p]') : null;
          if (!b) { stepPresent(1); return; }
          const p = b.getAttribute('data-p');
          if (p === 'exit') closePresent(); else if (p === 'prev') stepPresent(-1); else stepPresent(1);
        });
        O._exitPresent = function () { if (presenting) { closePresent(); return true; } return false; };
        paintPresent();
      }
      function closePresent() {
        if (!presenting) return;
        const ov = presenting.overlay;
        presenting = null;
        if (ov) ov.remove();
        if (O._exitPresent) O._exitPresent = null;
      }
      q('#ppPresent').addEventListener('click', enterPresent);

      /* ---------- 元素操作 ---------- */
      function reorder(dir) {
        if (ro) return;
        const s = slide(); const el = cnv.getSelected();
        if (!el) { toast('请先点选一个元素'); return; }
        const i = s.elements.indexOf(el), j = i + dir;
        if (i < 0 || j < 0 || j >= s.elements.length) return;
        O.snap(); s.elements.splice(i, 1); s.elements.splice(j, 0, el);
        O.afterChange(); renderAll();
      }
      function delSelected() {
        if (ro) return;
        const s = slide(); const el = cnv.getSelected(); if (!el) return;
        O.snap();
        s.elements = s.elements.filter(function (x) { return x.id !== el.id; });
        cnv.setSelId(null); syncTools(null);
        O.afterChange(); renderAll();
      }
      function nudge(dx, dy) {
        if (ro) return;
        const el = cnv.getSelected(); if (!el) return;
        O.snap(); el.x = r1(clamp((+el.x || 0) + dx, -300, 1160)); el.y = r1(clamp((+el.y || 0) + dy, -300, 760));
        O.afterChange(); renderAll();
      }
      function insertImage(file) {
        if (ro) return;
        const s = slide(); if (!s) return;
        if (!/^image\/(png|jpeg|gif|webp)$/i.test(file.type || '')) { toast('仅支持 PNG / JPG / GIF / WebP 图片'); return; }
        if (file.size > 5 * 1024 * 1024) { toast('图片不能超过 5 MB，请压缩后再插入'); return; }
        const rd = new FileReader();
        rd.onerror = function () { toast('图片读取失败'); };
        rd.onload = function () {
          const url = String(rd.result || '');
          const img = new Image();
          img.onload = function () {
            const nw = img.naturalWidth || 320, nh = img.naturalHeight || 180;
            let w = 320, h = Math.round(320 * nh / nw);
            if (h > 420) { h = 420; w = Math.round(420 * nw / nh); }
            const n = s.elements.length;
            const el = { id: nid('e'), type: 'image', x: clamp(90 + (n % 6) * 26, 0, W0 - w), y: clamp(80 + (n % 6) * 22, 0, H0 - h), w: w, h: h, fill: 'none', stroke: 'none', sw: 1.5, dash: false, flipH: false, flipV: false, src: url };
            O.snap(); s.elements.push(el);
            cnv.setSelId(el.id); syncTools(el);
            O.afterChange(); renderAll();
            toast('已插入图片，保存后会写入办公原件');
          };
          img.onerror = function () { toast('图片无法解析，请换一张'); };
          img.src = url;
        };
        rd.readAsDataURL(file);
      }

      /* ---------- 键盘 ---------- */
      function onKey(e) {
        const k = (e.key || '').toLowerCase(), mod = e.ctrlKey || e.metaKey;
        if (presenting) {
          if (k === 'arrowright' || k === 'arrowdown' || k === ' ' || k === 'pagedown' || k === 'enter') { stepPresent(1); return true; }
          if (k === 'arrowleft' || k === 'arrowup' || k === 'pageup') { stepPresent(-1); return true; }
          return false;
        }
        if (cnv.isEditing()) return false;
        if (mod && k === 'z') { if (e.shiftKey) O.redo(); else O.undo(); return true; }
        if (mod && k === 'y') { O.redo(); return true; }
        const tg = e.target;
        if (tg && /^(INPUT|TEXTAREA|SELECT)$/.test(tg.tagName)) {
          if ((k === 'pagedown' || k === 'pageup') && !mod) { switchSlide(active + (k === 'pagedown' ? 1 : -1)); return true; }
          return false;
        }
        if (ro) return false;
        if (mod && (k === ']' || k === '[')) { reorder(k === ']' ? 1 : -1); return true; }
        if (k === 'pagedown') { switchSlide(active + 1); return true; }
        if (k === 'pageup') { switchSlide(active - 1); return true; }
        if (k === 'delete' || k === 'backspace') { if (cnv.getSelected()) { delSelected(); return true; } return false; }
        if (k.indexOf('arrow') === 0) {
          if (!cnv.getSelected()) return false;
          const st = e.shiftKey ? 10 : 1;
          if (k === 'arrowleft') nudge(-st, 0); else if (k === 'arrowright') nudge(st, 0);
          else if (k === 'arrowup') nudge(0, -st); else if (k === 'arrowdown') nudge(0, st);
          return true;
        }
        if (mod || e.altKey) return false;
        const el = cnv.getSelected();
        if (el && TEXT_TYPES[el.type]) {
          if ((k === 'b' || k === 'i' || k === 'u') && !e.shiftKey) {
            const key = k === 'b' ? 'bold' : (k === 'i' ? 'italic' : 'underline');
            O.snap(); el[key] = !el[key]; style[key] = !!el[key]; O.afterChange(); renderAll(); return true;
          }
        }
        const map = { v: 'select', t: 'text', r: 'rect', o: 'ellipse', l: 'line', a: 'arrow' };
        if (map[k]) { setTool(map[k]); return true; }
        return false;
      }
      function onEscape() {
        if (presenting) { closePresent(); return true; }
        if (cnv.isEditing()) { cnv.finishEdit(); return true; }
        if (tool !== 'select') { setTool('select'); return true; }
        return false;
      }
      function beforeOp() { if (cnv.isEditing()) cnv.finishEdit(); }
      function setModel(m) {
        cnv.cancelEdit();
        if (!isObj(m) || !Array.isArray(m.slides) || !m.slides.length) m = { width: W0, height: H0, slides: [{ id: nid('s'), background: '#FFFFFF', notes: '', elements: [] }], active: 0 };
        m.slides.forEach(function (s) { if (!Array.isArray(s.elements)) s.elements = []; s.background = normHex(s.background, '#FFFFFF'); if (typeof s.notes !== 'string') s.notes = ''; if (!s.id) s.id = nid('s'); });
        m.width = W0; m.height = H0;
        model = m;
        active = clamp(parseInt(m.active, 10) || 0, 0, model.slides.length - 1);
        model.active = active;
        cnv.setSelId(null); syncTools(null);
        renderAll();
      }
      function onResize() { cnv.fit(); cnv.render(); }

      Object.assign(api, {
        getModel: function () { model.active = active; return model; },
        setModel: setModel,
        focus: function () { },
        beforeSave: function () { if (cnv.isEditing()) cnv.finishEdit(); },
        beforeOp: beforeOp, onKey: onKey, onEscape: onEscape,
        updateHeader: function () { syncHeader(); },
        destroy: function () {
          closePresent();
          window.removeEventListener('resize', onResize);
          if (roObs) { try { roObs.disconnect(); } catch (err) { /* ignore */ } }
          cnv.destroy();
        }
      });

      let roObs = null;
      try { if (window.ResizeObserver) { roObs = new ResizeObserver(onResize); roObs.observe(cnv.stage); } } catch (err) { /* ignore */ }
      window.addEventListener('resize', onResize);

      setTool('select', { silent: true });
      hintEl.innerHTML = hintOf('select');
      renderAll();

      return api;
    }
  };
})();
