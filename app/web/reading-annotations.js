/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 阅读批注 · 正文 / 总结 划选 → 右侧批注卡；批注独立落盘，不改写原文
   - 正文模块：#mdArticle（scope=body）
   - 总结模块：提炼要点 .sum-main 与 图文总结（精读）文字版 .xa-doc（scope=summary）
   使用 CSS Custom Highlight API 绘制选区，选中文字不会进入 contenteditable 的 DOM / Markdown。 */
(function () {
  'use strict';

  const HL = 'gx-reading-annotation';
  const HL_ACTIVE = 'gx-reading-annotation-active';
  const HL_PREVIEW = 'gx-reading-annotation-preview';
  const VIS_KEY = 'gx_annot_shown';
  const state = {
    article: null, wrap: null, aside: null, itemId: '', scope: 'body',
    wrapClass: '', asideTarget: null, asideBefore: null,
    annotations: [], ranges: new Map(), sorted: [], activeId: '',
    seq: 0, mutationSeq: 0, editing: null, pending: null, deleteArm: null, observer: null,
    scheduled: false, saveBusy: false, articleObserver: null,
    visible: false /* 批注默认不显示：由工具栏「显示/隐藏批注」开关控制，记在 localStorage */
  };
  function readVisible() { try { return localStorage.getItem(VIS_KEY) === '1'; } catch (_) { return false; } }
  function writeVisible(v) { try { localStorage.setItem(VIS_KEY, v ? '1' : '0'); } catch (_) { /* 存储不可用时仅本次生效 */ } }
  /* 批注卡片本身不参与划词索引；总结里的可执行要点是 button.sum-chk，其文字允许批注 */
  const SKIP_SEL = 'script,style,button:not(.sum-chk),textarea,select,[contenteditable="false"],.of-block,.of-inline,.ann-ignore,.md-annot';
  let trigger, editor;

  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const hasHighlights = () => !!(window.CSS && CSS.highlights && typeof Highlight === 'function');
  function articleOf() {
    /* 正文页签与总结页签各自会渲染 [data-ann-article]；只绑定当前可见的那一个 */
    const list = document.querySelectorAll('[data-ann-article]');
    for (const el of list) {
      if (!el.isConnected || el.hidden || el.closest('[hidden]')) continue;
      if (!el.getClientRects().length) continue;
      return el;
    }
    return null;
  }
  const timestamp = s => {
    const d = new Date(s || '');
    if (isNaN(d.getTime())) return '';
    const p = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  };
  function toast(msg) {
    try { if (typeof window.toast === 'function') window.toast(msg); } catch (_) { /* 提示不是保存的前置条件 */ }
  }
  async function req(url, method, body) {
    const init = { method: method || 'GET', headers: { Accept: 'application/json' } };
    if (body !== undefined) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(body); }
    /* v0.58 防卡死：批注接口 15 秒不返回就中止，避免按钮一直等、界面像卡死 */
    const ctl = (typeof AbortController !== 'undefined') ? new AbortController() : null;
    const timer = ctl ? setTimeout(() => { try { ctl.abort(); } catch (_) { /* ignore */ } }, 15000) : 0;
    if (ctl) init.signal = ctl.signal;
    let res;
    try {
      res = await fetch(url, init);
    } catch (e) {
      if (e && e.name === 'AbortError') throw new Error('请求超时：本地服务未响应，请稍后重试');
      throw e;
    } finally {
      if (timer) clearTimeout(timer);
    }
    let data = null;
    try { data = await res.json(); } catch (_) { /* 非 JSON 错误 */ }
    if (!res.ok) {
      const err = new Error((data && data.error && data.error.message) || `请求失败（${res.status}）`);
      err.code = data && data.error && data.error.code;
      throw err;
    }
    return data || {};
  }
  const apiBase = (id, scope, sub) => '/api/v1/items/' + encodeURIComponent(id) + '/annotations' +
    (sub ? '/' + encodeURIComponent(sub) : '') + '?scope=' + (scope === 'summary' ? 'summary' : 'body');
  const moduleLabel = () => (state.scope === 'summary' ? '总结' : '正文');
  function setHL(name, ranges) {
    if (!hasHighlights()) return;
    try {
      if (!ranges || !ranges.length) CSS.highlights.delete(name);
      else CSS.highlights.set(name, new Highlight(...ranges));
    } catch (_) { /* 浏览器不支持高亮名时不影响批注保存 */ }
  }

  /* ---------- 正文纯文本索引：仅包含用户可读的正文文本节点 ---------- */
  function textIndex(article) {
    const walker = document.createTreeWalker(article, NodeFilter.SHOW_TEXT, {
      acceptNode(node) {
        const p = node.parentElement;
        if (!p || !node.nodeValue) return NodeFilter.FILTER_REJECT;
        if (p.closest(SKIP_SEL)) return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_ACCEPT;
      }
    });
    const segs = []; let text = ''; let n;
    while ((n = walker.nextNode())) { const start = text.length; text += n.nodeValue; segs.push({ node: n, start: start, end: text.length }); }
    return { text: text, segs: segs };
  }
  function offsetOfPoint(article, idx, container, offset) {
    if (container.nodeType === 3) {
      for (const s of idx.segs) if (s.node === container) return s.start + Math.max(0, Math.min(offset, container.nodeValue.length));
      return -1;
    }
    let pre;
    try { pre = document.createRange(); pre.setStart(article, 0); pre.setEnd(container, offset); }
    catch (_) { return -1; }
    let total = 0;
    for (const s of idx.segs) {
      const probe = document.createRange();
      probe.setStart(s.node, s.node.nodeValue.length); probe.collapse(true);
      if (pre.compareBoundaryPoints(Range.END_TO_END, probe) >= 0) total = s.end;
      else break;
    }
    return total;
  }
  function rangeFromOffsets(idx, start, end) {
    if (start == null || end == null || start < 0 || end <= start || end > idx.text.length) return null;
    const find = (pos, isEnd) => {
      for (const s of idx.segs) {
        if (isEnd ? (pos > s.start && pos <= s.end) : (pos >= s.start && pos < s.end)) return { node: s.node, offset: pos - s.start };
      }
      return null;
    };
    const a = find(start, false), b = find(end, true);
    if (!a || !b) return null;
    try {
      const r = document.createRange(); r.setStart(a.node, a.offset); r.setEnd(b.node, b.offset);
      return r.collapsed ? null : r;
    } catch (_) { return null; }
  }
  function locateAnnotation(article, a) {
    const idx = textIndex(article);
    const quote = String(a.quote || '');
    if (!quote) return null;
    let chosen = -1;
    if (Number.isInteger(a.start) && idx.text.slice(a.start, a.start + quote.length) === quote) chosen = a.start;
    if (chosen < 0) {
      let best = -1, at = -1, from = 0, k;
      while ((k = idx.text.indexOf(quote, from)) !== -1) {
        const pre = idx.text.slice(Math.max(0, k - 160), k);
        const post = idx.text.slice(k + quote.length, k + quote.length + 160);
        const pfx = String(a.prefix || ''), sfx = String(a.suffix || '');
        let score = 0;
        if (pfx && pre.endsWith(pfx)) score += pfx.length * 4;
        if (sfx && post.startsWith(sfx)) score += sfx.length * 4;
        if (Number.isInteger(a.start)) score -= Math.min(20, Math.abs(k - a.start) / 20);
        if (score > best) { best = score; at = k; }
        from = k + Math.max(1, quote.length);
      }
      if (at >= 0) chosen = at;
    }
    return chosen < 0 ? null : rangeFromOffsets(idx, chosen, chosen + quote.length);
  }
  function selectionInfo() {
    const art = state.article;
    if (!art || !art.isConnected) return null;
    if (editor && !editor.hidden) return null;
    const sel = window.getSelection && window.getSelection();
    if (!sel || !sel.rangeCount || sel.isCollapsed) return null;
    const r = sel.getRangeAt(0);
    if (!art.contains(r.startContainer) || !art.contains(r.endContainer) || art.contains(r.commonAncestorContainer) === false && r.commonAncestorContainer !== art) return null;
    const bad = el => el && el.closest && el.closest(SKIP_SEL);
    if (bad(r.startContainer.nodeType === 3 ? r.startContainer.parentElement : r.startContainer) || bad(r.endContainer.nodeType === 3 ? r.endContainer.parentElement : r.endContainer)) return null;
    const idx = textIndex(art);
    let start = offsetOfPoint(art, idx, r.startContainer, r.startOffset);
    let end = offsetOfPoint(art, idx, r.endContainer, r.endOffset);
    if (start < 0 || end < 0) return null;
    if (start > end) { const t = start; start = end; end = t; }
    while (start < end && /\s/.test(idx.text[start])) start++;
    while (end > start && /\s/.test(idx.text[end - 1])) end--;
    if (end <= start) return null;
    if (end - start > 2000) return null;
    const rects = r.getClientRects(); const rect = (rects && rects.length ? rects[rects.length - 1] : r.getBoundingClientRect());
    return {
      start: start, end: end, quote: idx.text.slice(start, end),
      prefix: idx.text.slice(Math.max(0, start - 48), start),
      suffix: idx.text.slice(end, end + 48),
      rect: { left: rect.left, top: rect.top, right: rect.right, bottom: rect.bottom, width: rect.width, height: rect.height }
    };
  }

  /* ---------- 选区浮钮 ---------- */
  function ensureFloating() {
    trigger = document.getElementById('annTrigger');
    if (!trigger) {
      trigger = document.createElement('button');
      trigger.type = 'button'; trigger.id = 'annTrigger'; trigger.className = 'ann-trigger'; trigger.hidden = true;
      trigger.title = '给选中的文字添加批注';
      trigger.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20l4.2-1 10.8-10.8a2.2 2.2 0 0 0-3.1-3.1L5.1 15.9 4 20z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><path d="M14.5 6.5l3 3M5 19l3.4-.7" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg><span>添加批注</span>';
      document.body.appendChild(trigger);
      trigger.addEventListener('mousedown', e => { e.preventDefault(); e.stopPropagation(); });
      trigger.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); beginDraft(); });
    }
    editor = document.getElementById('annEditor');
    if (!editor) {
      editor = document.createElement('div');
      editor.id = 'annEditor'; editor.className = 'ann-editor ann-ignore'; editor.hidden = true;
      editor.setAttribute('role', 'dialog'); editor.setAttribute('aria-label', '添加阅读批注');
      editor.innerHTML = '<div class="ann-editor-head"><span class="ann-editor-kicker">写一条旁注</span><b class="ann-editor-mode">新建批注</b></div>' +
        '<div class="ann-editor-quote"></div>' +
        '<textarea class="ann-editor-input" id="annEditorText" maxlength="4000" rows="4" placeholder="写下你的理解、疑问或联想…"></textarea>' +
        '<div class="ann-editor-err" role="alert" hidden></div>' +
        '<div class="ann-editor-foot"><span class="ann-editor-hint">Ctrl + Enter 保存 · Esc 取消</span><span class="ann-editor-btns"><button type="button" class="ann-btn ghost" data-ann-editor="cancel">取消</button><button type="button" class="ann-btn primary" data-ann-editor="save">保存批注</button></span></div>';
      document.body.appendChild(editor);
      editor.addEventListener('mousedown', e => e.stopPropagation());
      editor.addEventListener('click', e => {
        const b = e.target.closest('[data-ann-editor]');
        if (!b) return;
        if (b.dataset.annEditor === 'cancel') closeEditor();
        else if (b.dataset.annEditor === 'save') saveEditor();
      });
      editor.querySelector('#annEditorText').addEventListener('keydown', e => {
        if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeEditor(); }
        else if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); e.stopPropagation(); saveEditor(); }
      });
    }
  }
  function hideTrigger() { if (trigger) trigger.hidden = true; }
  function placeFloat(el, rect, preferBelow) {
    const vw = window.innerWidth, vh = window.innerHeight;
    el.style.left = '0px'; el.style.top = '0px'; el.hidden = false;
    const w = el.offsetWidth, h = el.offsetHeight;
    let left = Math.max(10, Math.min(vw - w - 10, (rect.left + rect.right) / 2 - w / 2));
    let top = preferBelow ? rect.bottom + 10 : rect.top - h - 10;
    if (!preferBelow && top < 10) top = rect.bottom + 10;
    if (top + h > vh - 10) top = Math.max(10, rect.top - h - 10);
    el.style.left = Math.round(left) + 'px'; el.style.top = Math.round(top) + 'px';
  }
  function refreshTrigger() {
    if (!state.visible) { hideTrigger(); return; } /* 批注隐藏时不出现「添加批注」浮钮 */
    if (!state.article || !state.article.isConnected) { hideTrigger(); return; }
    if (editor && !editor.hidden) { hideTrigger(); return; }
    const info = selectionInfo();
    state.pending = info;
    if (!info) { hideTrigger(); return; }
    const sel = window.getSelection();
    if (sel && !sel.isCollapsed) {
      const r = sel.getRangeAt(0); const rects = r.getClientRects();
      if (rects && rects.length) { const last = rects[rects.length - 1]; info.rect = { left: last.left, top: last.top, right: last.right, bottom: last.bottom, width: last.width, height: last.height }; }
    }
    placeFloat(trigger, info.rect, false);
  }
  function scheduleSelection() {
    if (state.scheduled) return;
    state.scheduled = true;
    requestAnimationFrame(() => { state.scheduled = false; refreshTrigger(); });
  }

  /* ---------- 新建 / 编辑批注的浮动编辑器 ---------- */
  function openEditor(ctx) {
    ensureFloating();
    state.editing = ctx; state.saveBusy = false;
    hideTrigger();
    editor.querySelector('.ann-editor-mode').textContent = ctx.mode === 'edit' ? '编辑批注' : '新建批注';
    editor.querySelector('.ann-editor-quote').textContent = '“' + String(ctx.quote || '') + '”';
    const input = editor.querySelector('#annEditorText');
    input.value = ctx.note || ''; input.disabled = false;
    const err = editor.querySelector('.ann-editor-err'); err.hidden = true; err.textContent = '';
    const save = editor.querySelector('[data-ann-editor="save"]'); save.disabled = false; save.textContent = '保存批注';
    placeFloat(editor, ctx.rect, true);
    setTimeout(() => { try { input.focus({ preventScroll: true }); if (ctx.note) input.select(); } catch (_) { /* ignore */ } }, 20);
  }
  function beginDraft() {
    const info = state.pending || selectionInfo();
    if (!info) { toast('请先在' + moduleLabel() + '中选中要批注的文字'); return; }
    state.activeId = ''; applyHighlights(); paintCards();
    const pr = rangeFromOffsets(textIndex(state.article), info.start, info.end);
    setHL(HL_PREVIEW, pr ? [pr] : []);
    openEditor({ mode: 'add', quote: info.quote, start: info.start, end: info.end, prefix: info.prefix, suffix: info.suffix, rect: info.rect, note: '' });
  }
  function closeEditor() {
    if (!editor) return;
    editor.hidden = true; state.editing = null; state.saveBusy = false;
    setHL(HL_PREVIEW, []);
    scheduleSelection();
  }
  function editNote(id) {
    const a = state.annotations.find(x => x.id === id); if (!a) return;
    const card = state.aside && state.aside.querySelector('[data-ann-id="' + (window.CSS && CSS.escape ? CSS.escape(id) : id) + '"]');
    let rect = card ? card.getBoundingClientRect() : { left: 12, top: 80, right: 280, bottom: 120 };
    state.activeId = id; applyHighlights(); paintCards();
    openEditor({ mode: 'edit', id: id, quote: a.quote, rect: rect, note: a.note || '' });
  }
  async function saveEditor() {
    const ctx = state.editing; if (!ctx || state.saveBusy) return;
    const itemId = state.itemId, scope = state.scope, art = state.article, mut = ++state.mutationSeq;
    const input = editor.querySelector('#annEditorText');
    const note = input.value.trim();
    const err = editor.querySelector('.ann-editor-err');
    if (!note) { err.textContent = '请先写下批注内容。'; err.hidden = false; try { input.focus(); } catch (_) { /* ignore */ } return; }
    state.saveBusy = true;
    const save = editor.querySelector('[data-ann-editor="save"]'); save.disabled = true; save.textContent = '保存中…';
    err.hidden = true;
    try {
      let d;
      if (ctx.mode === 'edit') d = await req(apiBase(itemId, scope, ctx.id), 'PATCH', { note: note });
      else d = await req(apiBase(itemId, scope), 'POST', { scope: scope, quote: ctx.quote, note: note, start: ctx.start, end: ctx.end, prefix: ctx.prefix, suffix: ctx.suffix });
      if (art !== state.article || itemId !== state.itemId || scope !== state.scope || mut !== state.mutationSeq) return;
      state.annotations = Array.isArray(d.annotations) ? d.annotations : state.annotations;
      const activeId = ctx.mode === 'edit' ? ctx.id : (d.annotation && d.annotation.id) || state.activeId;
      state.activeId = activeId || '';
      closeEditor(); paintAll();
      toast(ctx.mode === 'edit' ? '批注已更新' : '批注已保存到右侧');
      if (activeId) revealCard(activeId);
    } catch (e) {
      if (state.editing === ctx) {
        err.textContent = e.message || '保存失败，请重试。'; err.hidden = false;
        save.disabled = false; save.textContent = '保存批注'; state.saveBusy = false;
      }
    }
  }

  /* ---------- 右侧批注栏 ---------- */
  function ensureAside() {
    if (!state.wrap || !state.asideTarget) return null;
    const isSummary = state.scope === 'summary';
    const asideId = isSummary ? 'sumAnnot' : 'mdAnnot';
    let aside = document.getElementById(asideId);
    if (!aside) {
      aside = document.createElement('aside');
      aside.id = asideId;
      aside.className = 'md-annot' + (isSummary ? ' sum-annot' : '');
      aside.setAttribute('aria-label', isSummary ? '总结批注' : '正文批注');
    }
    /* 页面重绘后同一批注栏节点可能已被带到别处：确保挂回当前模块的版位 */
    if (aside.parentNode !== state.asideTarget) {
      if (state.asideBefore && state.asideBefore.parentNode === state.asideTarget) state.asideTarget.insertBefore(aside, state.asideBefore);
      else state.asideTarget.appendChild(aside);
    } else if (state.asideBefore && aside.nextElementSibling !== state.asideBefore) {
      state.asideTarget.insertBefore(aside, state.asideBefore);
    }
    /* 默认不显示批注：隐藏态不挂 has-annot 类，批注栏 HTML hidden，版面回到原样 */
    if (state.wrapClass) state.wrap.classList.toggle(state.wrapClass, !!state.visible);
    aside.hidden = !state.visible;
    state.aside = aside;
    if (!aside.dataset.bound) {
      aside.dataset.bound = '1';
      aside.addEventListener('click', onAsideClick);
      aside.addEventListener('keydown', e => {
        if (e.key !== 'Enter' && e.key !== ' ') return;
        if (e.target.closest('button')) return;
        const card = e.target.closest('.ann-card'); if (!card) return;
        e.preventDefault(); locateCard(card.dataset.annId);
      });
    }
    return aside;
  }
  function sortAnnotations() {
    state.sorted = state.annotations.slice().sort((a, b) => {
      const as = Number.isInteger(a.start) ? a.start : Number.MAX_SAFE_INTEGER;
      const bs = Number.isInteger(b.start) ? b.start : Number.MAX_SAFE_INTEGER;
      if (as !== bs) return as - bs;
      return String(a.created_at || '').localeCompare(String(b.created_at || ''));
    });
  }
  function paintCards() {
    const aside = state.aside; if (!aside) return;
    const count = state.annotations.length;
    const head = '<div class="ann-head"><div class="ann-title-wrap"><span class="ann-kicker">MARGINALIA · 边栏随笔</span><h3 class="ann-title">批注</h3></div><span class="ann-count" aria-label="批注数量">' + count + ' 条</span></div>';
    if (state.loading) { aside.innerHTML = head + '<div class="ann-empty"><span class="ann-empty-mark">…</span><b>正在取回批注</b><p>你写下的旁注正沿着页边回来。</p></div>'; return; }
    if (state.loadError) {
      aside.innerHTML = head + '<div class="ann-empty ann-error"><span class="ann-empty-mark">!</span><b>批注没有加载成功</b><p>' + esc(state.loadError) + '</p><button type="button" class="ann-btn ghost" data-ann-act="retry">重新加载</button></div>';
      return;
    }
    sortAnnotations();
    if (!count) {
      const where = moduleLabel();
      aside.innerHTML = head + '<div class="ann-empty"><span class="ann-empty-mark ann-empty-pencil"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20l4.2-1 10.8-10.8a2.2 2.2 0 0 0-3.1-3.1L5.1 15.9 4 20z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/><path d="M14.5 6.5l3 3" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg></span><b>这一页，等你落笔</b><p>在' + where + '中划选一句话，点浮出的「添加批注」。<br>你的批注会停在右侧，原文与想法各得其所。</p></div>';
      return;
    }
    aside.innerHTML = head + '<div class="ann-rule"><span>旁批 · 按原文顺序</span><i></i></div><div class="ann-list" role="list">' + state.sorted.map((a, i) => {
      const orphan = !state.ranges.has(a.id);
      const active = a.id === state.activeId;
      return '<article class="ann-card' + (active ? ' is-active' : '') + (orphan ? ' is-orphan' : '') + '" role="listitem" tabindex="0" data-ann-id="' + esc(a.id) + '" aria-label="第 ' + (i + 1) + ' 条批注">' +
        '<span class="ann-pin" aria-hidden="true">' + String(i + 1).padStart(2, '0') + '</span>' +
        '<div class="ann-paper">' +
          '<header class="ann-card-head"><span class="ann-card-label"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 4.5h9.5L19 9v10.5H5z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/><path d="M14 4.5V9h4.5M8 13h7M8 16h5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>批注</span><span class="ann-card-tools"><button type="button" class="ann-tool" data-ann-act="edit">编辑</button><button type="button" class="ann-tool ann-tool-del" data-ann-act="delete">删除</button></span></header>' +
          '<blockquote class="ann-quote" title="被批注的原文">' + esc(a.quote || '') + '</blockquote>' +
          '<div class="ann-note">' + esc(a.note || '').replace(/\n/g, '<br>') + '</div>' +
          '<footer class="ann-card-foot"><time datetime="' + esc(a.created_at || '') + '">' + esc(timestamp(a.created_at || a.updated_at)) + '</time>' +
            (orphan ? '<span class="ann-orphan-tag" title="正文改动后未找到原句，批注内容仍为你保留">原文已变化</span>' : '<button type="button" class="ann-locate" data-ann-act="locate">定位原文 <span aria-hidden="true">↗</span></button>') +
          '</footer>' +
        '</div></article>';
    }).join('') + '</div><p class="ann-footnote">批注独立于' + moduleLabel() + '保存，不会改写原文。</p>';
  }
  function applyHighlights() {
    if (!state.visible) {
      /* 隐藏批注时同时收起文中黄色高亮，原文保持干净 */
      state.ranges = new Map();
      setHL(HL, []); setHL(HL_ACTIVE, []);
      return;
    }
    const map = new Map();
    if (state.article && state.article.isConnected) {
      for (const a of state.annotations) { const r = locateAnnotation(state.article, a); if (r) map.set(a.id, r); }
    }
    state.ranges = map;
    const all = Array.from(map.values());
    setHL(HL, all);
    const active = state.activeId && map.get(state.activeId);
    setHL(HL_ACTIVE, active ? [active] : []);
  }
  function paintAll() { applyHighlights(); paintCards(); }
  function setActive(id) {
    if (!id) return;
    state.activeId = id; applyHighlights();
    if (state.aside) {
      state.aside.querySelectorAll('.ann-card').forEach(c => c.classList.toggle('is-active', c.dataset.annId === id));
    }
  }
  function revealCard(id) {
    const aside = state.aside; if (!aside) return;
    const card = Array.from(aside.querySelectorAll('.ann-card')).find(c => c.dataset.annId === id);
    if (!card) return;
    const top = card.offsetTop - aside.offsetTop - 10;
    try { aside.scrollTo({ top: Math.max(0, top), behavior: 'smooth' }); } catch (_) { aside.scrollTop = Math.max(0, top); }
  }
  function locateCard(id) {
    setActive(id); revealCard(id);
    const r = state.ranges.get(id);
    if (!r) return;
    let el = r.startContainer.nodeType === 3 ? r.startContainer.parentElement : r.startContainer;
    if (el && el.closest) el = el.closest('p,li,h1,h2,h3,h4,h5,h6,blockquote,td,th,pre,div') || el;
    if (el && el.scrollIntoView) { try { el.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch (_) { /* ignore */ } }
  }
  function armDelete(btn, id) {
    if (state.deleteArm && state.deleteArm.id === id) {
      clearTimeout(state.deleteArm.timer); state.deleteArm = null; removeAnnotation(id); return;
    }
    if (state.deleteArm) { clearTimeout(state.deleteArm.timer); state.deleteArm.btn.textContent = '删除'; state.deleteArm.btn.classList.remove('is-armed'); }
    btn.textContent = '再次点击删除'; btn.classList.add('is-armed');
    const timer = setTimeout(() => {
      if (state.deleteArm && state.deleteArm.id === id) { btn.textContent = '删除'; btn.classList.remove('is-armed'); state.deleteArm = null; }
    }, 3000);
    state.deleteArm = { id: id, btn: btn, timer: timer };
  }
  async function removeAnnotation(id) {
    const itemId = state.itemId, scope = state.scope, art = state.article, mut = ++state.mutationSeq;
    try {
      const d = await req(apiBase(itemId, scope, id), 'DELETE');
      if (art !== state.article || itemId !== state.itemId || scope !== state.scope || mut !== state.mutationSeq) return;
      state.annotations = Array.isArray(d.annotations) ? d.annotations : state.annotations.filter(a => a.id !== id);
      if (state.activeId === id) state.activeId = '';
      if (state.editing && state.editing.id === id) closeEditor();
      paintAll(); toast('已删除这条批注，正文未改动');
    } catch (e) { toast(e.message || '删除失败，请重试'); }
  }
  function onAsideClick(e) {
    const btn = e.target.closest('[data-ann-act]');
    if (btn) {
      e.preventDefault(); e.stopPropagation();
      const card = btn.closest('.ann-card'); const id = card && card.dataset.annId;
      const act = btn.dataset.annAct;
      if (act === 'retry') { loadAnnotations(); return; }
      if (!id) return;
      if (act === 'edit') editNote(id);
      else if (act === 'delete') armDelete(btn, id);
      else if (act === 'locate') locateCard(id);
      return;
    }
    const card = e.target.closest('.ann-card');
    if (card && !window.getSelection().toString().trim()) locateCard(card.dataset.annId);
  }

  /* ---------- 加载 / 生命周期 ---------- */
  async function loadAnnotations() {
    const art = state.article, itemId = state.itemId, scope = state.scope, seq = ++state.seq;
    if (!art || !itemId) return;
    state.loading = true; state.loadError = ''; paintCards();
    try {
      const d = await req(apiBase(itemId, scope));
      if (seq !== state.seq || art !== state.article || itemId !== state.itemId || scope !== state.scope) return;
      state.annotations = Array.isArray(d.annotations) ? d.annotations : [];
      state.loading = false; state.loadError = '';
      paintAll();
    } catch (e) {
      if (seq !== state.seq || art !== state.article || itemId !== state.itemId || scope !== state.scope) return;
      state.annotations = []; state.loading = false; state.loadError = e.message || '无法读取批注';
      paintAll();
    }
  }
  function clearArticle() {
    state.seq++; state.mutationSeq++;
    if (state.wrap && state.wrapClass) { try { state.wrap.classList.remove(state.wrapClass); } catch (_) { /* ignore */ } }
    if (state.aside && state.aside.isConnected) { try { state.aside.remove(); } catch (_) { /* ignore */ } }
    state.article = null; state.wrap = null; state.aside = null; state.itemId = '';
    state.scope = 'body'; state.wrapClass = ''; state.asideTarget = null; state.asideBefore = null;
    state.annotations = []; state.sorted = []; state.ranges = new Map(); state.activeId = '';
    state.loading = false; state.loadError = ''; state.deleteArm = null; state.pending = null;
    if (state.articleObserver) { state.articleObserver.disconnect(); state.articleObserver = null; }
    if (editor && !editor.hidden) { editor.hidden = true; state.editing = null; state.saveBusy = false; }
    hideTrigger();
    setHL(HL, []); setHL(HL_ACTIVE, []); setHL(HL_PREVIEW, []);
  }
  /* 当前可见批注区域应挂在哪：正文 mdWrap / 总结（提炼要点）的 sum-grid / 图文总结（精读）的 xa-body */
  function mountInfo(art) {
    const scope = art.getAttribute('data-ann-scope') === 'summary' ? 'summary' : 'body';
    if (scope === 'summary') {
      const grid = art.closest('.sum-grid');
      if (grid) return { scope: 'summary', wrap: grid, target: grid, before: grid.querySelector('.sum-side'), cls: 'has-annot' };
      const xaBody = art.closest('.xa-body');
      if (xaBody) return { scope: 'summary', wrap: xaBody, target: xaBody, before: null, cls: 'has-annot' };
    }
    const wrap = art.closest('.md-wrap') || document.getElementById('mdWrap') || art.parentElement;
    const toc = document.getElementById('mdToc');
    return { scope: 'body', wrap: wrap, target: wrap, before: (toc && toc.parentNode === wrap) ? toc : null, cls: 'has-annot' };
  }
  function sync() {
    syncToggleButtons();
    const art = articleOf();
    if (!art) { if (state.article) clearArticle(); return; }
    if (art === state.article && state.aside && state.aside.isConnected) return;
    clearArticle();
    const m = mountInfo(art);
    if (!m.wrap || !m.target) return;
    state.article = art; state.wrap = m.wrap; state.scope = m.scope;
    state.wrapClass = m.cls; state.asideTarget = m.target; state.asideBefore = m.before;
    state.itemId = art.dataset.itemId || '';
    if (!state.itemId) return;
    ensureFloating(); ensureAside();
    art.addEventListener('mouseup', scheduleSelection);
    art.addEventListener('keyup', scheduleSelection);
    art.addEventListener('click', onArticleClick);
    // 正文 / 总结重绘时会换掉批注区域节点；观察者负责重新挂载到新节点。
    loadAnnotations();
  }
  /* ---------- 显示 / 隐藏批注（默认隐藏；正文 / 总结共用这一个偏好） ---------- */
  function syncToggleButtons() {
    const on = !!state.visible;
    const title = on
      ? '隐藏批注（收起右侧批注栏与文中高亮，批注数据保留）'
      : '显示批注（显示右侧批注栏与文中高亮；开启后可在正文 / 总结中划词写批注）';
    const label = on ? '隐藏批注' : '显示批注';
    const href = on ? '#i-eye' : '#i-eye-off';
    document.querySelectorAll('[data-ann-toggle]').forEach(b => {
      if (b.getAttribute('aria-pressed') !== (on ? 'true' : 'false')) b.setAttribute('aria-pressed', on ? 'true' : 'false');
      if (b.classList.contains('is-on') !== on) b.classList.toggle('is-on', on);
      if (b.title !== title) b.title = title;
      if (b.getAttribute('aria-label') !== label) b.setAttribute('aria-label', label);
      const tx = b.querySelector('.ann-tg-tx');
      if (tx && tx.textContent !== label) tx.textContent = label;
      const use = b.querySelector('use');
      if (use && use.getAttribute('href') !== href) use.setAttribute('href', href);
    });
  }
  function applyVisibility() {
    const on = !!state.visible;
    try { document.documentElement.classList.toggle('annot-off', !on); } catch (_) { /* ignore */ }
    if (state.wrap && state.wrapClass) state.wrap.classList.toggle(state.wrapClass, on);
    if (state.aside) state.aside.hidden = !on;
    if (!on) {
      state.activeId = '';
      if (editor && !editor.hidden) { editor.hidden = true; state.editing = null; state.saveBusy = false; }
      setHL(HL_PREVIEW, []);
      hideTrigger();
    }
    applyHighlights();
    syncToggleButtons();
  }
  function setVisible(v) {
    const on = !!v;
    state.visible = on;
    writeVisible(on);
    applyVisibility();
    if (on) {
      if (!state.article) { sync(); }
      else {
        ensureAside();
        paintAll();
        scheduleSelection();
      }
    }
    syncToggleButtons();
  }
  function toggleVisible() { setVisible(!state.visible); }
  function onDocClick(e) {
    const btn = e.target && e.target.closest ? e.target.closest('[data-ann-toggle]') : null;
    if (!btn) return;
    e.preventDefault();
    toggleVisible();
  }
  function scheduleSync() {
    if (state.syncScheduled) return;
    state.syncScheduled = true;
    setTimeout(() => { state.syncScheduled = false; sync(); }, 0);
  }
  function onArticleClick(e) {
    if (!state.ranges.size) return;
    const sel = window.getSelection();
    if (sel && !sel.isCollapsed) return;
    let range = null;
    try {
      if (document.caretRangeFromPoint) range = document.caretRangeFromPoint(e.clientX, e.clientY);
      else if (document.caretPositionFromPoint) { const p = document.caretPositionFromPoint(e.clientX, e.clientY); if (p) { range = document.createRange(); range.setStart(p.offsetNode, p.offset); range.collapse(true); } }
    } catch (_) { /* ignore */ }
    if (!range) return;
    let found = '';
    for (const [id, r] of state.ranges) { try { if (r.isPointInRange(range.startContainer, range.startOffset)) { found = id; if (id === state.activeId) break; } } catch (_) { /* ignore */ } }
    if (found) { setActive(found); revealCard(found); }
  }
  function onGlobalPointer(e) {
    if (!trigger || trigger.hidden) return;
    /* 按钮里有图标和文字：点到的是子节点，同样算点在浮钮上，不能把浮钮自己藏掉。 */
    if (trigger.contains(e.target) || (editor && editor.contains(e.target))) return;
    if (state.article && state.article.contains(e.target)) return;
    hideTrigger();
  }
  function onGlobalKey(e) {
    if (e.key === 'Escape') {
      if (state.deleteArm) { clearTimeout(state.deleteArm.timer); state.deleteArm.btn.textContent = '删除'; state.deleteArm.btn.classList.remove('is-armed'); state.deleteArm = null; return; }
      if (editor && !editor.hidden) { e.preventDefault(); e.stopPropagation(); closeEditor(); return; }
      if (trigger && !trigger.hidden) hideTrigger();
    }
  }
  function boot() {
    if (state.booted) return;
    state.booted = true;
    state.visible = readVisible(); /* 默认 false：不显示批注，点「显示批注」才出现批注栏与高亮 */
    try { document.documentElement.classList.toggle('annot-off', !state.visible); } catch (_) { /* ignore */ }
    ensureFloating();
    const host = document.getElementById('tabBody') || document.getElementById('detailBody') || document.body;
    state.observer = new MutationObserver(scheduleSync);
    state.observer.observe(document.body, { childList: true, subtree: true });
    document.addEventListener('selectionchange', scheduleSelection);
    document.addEventListener('mousedown', onGlobalPointer, true);
    document.addEventListener('click', onDocClick);
    document.addEventListener('keydown', onGlobalKey, true);
    window.addEventListener('resize', () => { hideTrigger(); if (editor && !editor.hidden && state.editing) { placeFloat(editor, editor.getBoundingClientRect(), true); } });
    // app 启动时会先画列表再打开条目；首次同步可能在脚本载入前已经发生。
    sync();
    syncToggleButtons();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
  window.ReadingAnnotations = {
    refresh: sync,
    isVisible: () => !!state.visible,
    setVisible: setVisible,
    toggle: toggleVisible,
    /* v0.51：阅读区右键菜单复用同一套选区解析（跳过按钮 / 批注等非正文节点），拿到干净选文与范围 */
    selection: () => selectionInfo(),
    article: () => articleOf(),
    getState: () => ({ itemId: state.itemId, scope: state.scope, visible: !!state.visible, annotations: state.annotations.slice(), located: Array.from(state.ranges.keys()), activeId: state.activeId, supported: hasHighlights() })
  };
})();
