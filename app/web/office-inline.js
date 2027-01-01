/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 归墟 v0.19.0 · 正文办公块「就地编辑」
   数据表 / 思维导图 / 画板不再只显示附件卡片：启用「编辑正文」时，正文里直接挂载
   原来的 OfficeEditors 编辑器。编辑器仍复用 OfficeEditors.*.mount，只把原本指向
   全屏 OfficeUI.state 的回调换成每块独立的轻量适配器。保存仍走原办公块 PUT，
   正文仍旧由 BodyEdit 统一保存。 */
'use strict';
(function () {
  const OE = window.OfficeEditors || {};
  const KINDS = { table: 1, mind: 1, board: 1 };
  const states = new Map();
  const MAX_UNDO = 60;
  let activeScopeNode = null;

  function appState() { try { return state; } catch (e) { return null; } }
  function clone(v) { return v == null ? v : JSON.parse(JSON.stringify(v)); }
  function keyOf(itemId, bid) { return itemId + '|' + bid; }
  function msgOf(e, fallback) { return (e && e.message) || fallback || '未知错误'; }
  function notifyDirty() {
    try { if (window.BodyEdit && typeof BodyEdit.markDirty === 'function') BodyEdit.markDirty(); }
    catch (e) { /* BodyEdit 尚未就绪：等下一次输入/保存时再处理 */ }
  }

  function supports(kind) { return !!KINDS[kind]; }

  /* 内联导图与画板共享焦点环境（正文本身不可作为编辑器焦点容器）。记录最近的
     内联块，供导图 vendor 的 window 级快捷键过滤器确认“这条键盘消息属于我”。 */
  function noteScope(target) {
    const el = target && target.closest ? target.closest('.of-inline[data-bid]') : null;
    const st = el && el.__ofiState;
    activeScopeNode = st && !st.dead ? el : null;
  }
  try {
    document.addEventListener('pointerdown', (e) => noteScope(e.target), true);
    document.addEventListener('focusin', (e) => noteScope(e.target), true);
  } catch (e) { /* 非浏览器单测环境 */ }

  function updateUi(st) {
    if (!st || !st.node) return;
    const n = st.node;
    n.classList.toggle('is-dirty', !!st.dirty);
    n.classList.toggle('is-loading', !!st.loading);
    n.classList.toggle('is-saving', !!st.saving);
    n.classList.toggle('is-error', !!st.error);
    n.setAttribute('aria-busy', st.loading || st.saving ? 'true' : 'false');
    if (st.titleEl) st.titleEl.textContent = st.title || '未命名';
    if (st.statusEl) {
      let text = '';
      if (st.error) text = st.loaded ? '保存失败' : '载入失败';
      else if (st.saving) text = '保存中…';
      else if (st.loading) text = '载入中…';
      else if (st.readonly) text = '只读';
      else if (st.dirty) text = '● 未保存';
      st.statusEl.textContent = text;
      st.statusEl.title = st.error ? msgOf(st.error, '') : '';
    }
  }

  function unbindResize(st) {
    if (st.resizeDown && st.resizeHandle) {
      try { st.resizeHandle.removeEventListener('pointerdown', st.resizeDown); } catch (e) { /* ignore */ }
    }
    if (st.resizeMove) { try { document.removeEventListener('pointermove', st.resizeMove); } catch (e) { /* ignore */ } }
    if (st.resizeUp) { try { document.removeEventListener('pointerup', st.resizeUp); } catch (e) { /* ignore */ } }
    if (st.resizeUp) { try { document.removeEventListener('pointercancel', st.resizeUp); } catch (e) { /* ignore */ } }
    st.resizeDown = null; st.resizeMove = null; st.resizeUp = null; st.resizeHandle = null;
  }

  function bindResize(st, node) {
    const handle = node.querySelector('.ofi-resize');
    if (!handle || !st.hostEl) return;
    st.resizeHandle = handle;
    st.resizeDown = (e) => {
      if (!st.node || st.node !== node || !st.hostEl) return;
      if (e.button != null && e.button !== 0) return;
      e.preventDefault(); e.stopPropagation();
      const startY = e.clientY;
      const startH = st.hostEl.getBoundingClientRect().height || 300;
      node.classList.add('is-resizing');
      const move = (ev) => {
        if (!st.node || st.node !== node || !st.hostEl) return;
        const maxH = Math.max(260, Math.round(window.innerHeight * 0.78));
        const h = Math.max(240, Math.min(maxH, Math.round(startH + ev.clientY - startY)));
        st.hostEl.style.height = h + 'px';
        try { window.dispatchEvent(new Event('resize')); } catch (err) { /* ignore */ }
      };
      const up = () => {
        node.classList.remove('is-resizing');
        document.removeEventListener('pointermove', move);
        document.removeEventListener('pointerup', up);
        document.removeEventListener('pointercancel', up);
        st.resizeMove = null; st.resizeUp = null;
        try { window.dispatchEvent(new Event('resize')); } catch (err) { /* ignore */ }
      };
      st.resizeMove = move; st.resizeUp = up;
      document.addEventListener('pointermove', move);
      document.addEventListener('pointerup', up);
      document.addEventListener('pointercancel', up);
    };
    handle.addEventListener('pointerdown', st.resizeDown);
  }

  function detachEditor(st) {
    const ed = st.editor;
    if (activeScopeNode && activeScopeNode === st.node) activeScopeNode = null;
    if (ed) {
      /* 文本编辑框失焦提交可能改变模型/版本；先从当前编辑器取最新本地副本，再销毁 UI。 */
      if (!st.dead && st.loaded) {
        try { if (typeof ed.beforeSave === 'function') ed.beforeSave(); } catch (e) { /* ignore */ }
        try { const m = typeof ed.getModel === 'function' ? ed.getModel() : null; if (m != null) st.model = clone(m); }
        catch (e) { /* ignore */ }
      }
      try { if (typeof ed.destroy === 'function') ed.destroy(); } catch (e) { /* ignore */ }
    }
    st.editor = null;
    st.ready = false;
    st.applying = false;
    unbindResize(st);
    if (st.node) {
      try { if (st.keyHandler) st.node.removeEventListener('keydown', st.keyHandler, true); } catch (e) { /* ignore */ }
      try { if (st.node.__ofiState === st) delete st.node.__ofiState; } catch (e) { /* ignore */ }
    }
    st.node = null;
    st.hostEl = null;
    st.titleEl = null;
    st.statusEl = null;
    st.resizeHandle = null;
  }

  /* 彻底断开当前 DOM，但保留 state.model；重绘（草稿恢复 / 撤销 / 换页签）后 hydrate 可原位装回。 */
  function detachState(st) {
    detachEditor(st);
    st.epoch = (st.epoch || 0) + 1;
    st.attachEpoch = 0;
    st.loadToken = (st.loadToken || 0) + 1;
    st.loading = false;
  }

  function mountEditor(st, ep) {
    if (st.dead || st.epoch !== ep || !st.node || !st.hostEl) return;
    const spec = OE[st.kind];
    const host = st.hostEl;
    if (!spec || typeof spec.mount !== 'function') {
      st.error = new Error('该类型暂不支持正文内联编辑');
      host.innerHTML = '<div class="ofi-msg">该类型暂不支持正文内联编辑</div>';
      updateUi(st);
      return;
    }
    host.innerHTML = '';
    host.classList.remove('ofi-failed');
    let ed;
    try {
      ed = spec.mount(host, {
        model: clone(st.model),
        readonly: !!st.readonly,
        itemId: st.itemId,
        blockId: st.bid,
        O: makeAdapter(st, ep),
        shortcutGuard: st.kind === 'mind' ? function () {
          return !st.dead && st.node === activeScopeNode;
        } : undefined
      });
    } catch (e) {
      console.error('[office-inline] mount failed', e);
      st.error = e;
      host.innerHTML = '<div class="ofi-msg">编辑器初始化失败：' + esc(msgOf(e)) +
        ' <button class="ofi-retry" type="button">重试</button></div>';
      const rb = host.querySelector('.ofi-retry');
      if (rb) rb.onclick = () => { if (!st.dead && st.epoch === ep) { st.error = null; mountEditor(st, ep); } };
      updateUi(st);
      return;
    }
    if (st.dead || st.epoch !== ep || !st.node) {
      try { if (ed && typeof ed.destroy === 'function') ed.destroy(); } catch (e) { /* ignore */ }
      return;
    }
    st.editor = ed;
    st.ready = true;
    st.error = null;
    updateUi(st);
  }

  function loadState(st, ep) {
    const lt = (st.loadToken || 0) + 1;
    st.loadToken = lt;
    st.loading = true;
    st.error = null;
    if (st.hostEl) st.hostEl.innerHTML = '<div class="ofi-loading">正在载入办公内容…</div>';
    updateUi(st);
    const url = '/items/' + encodeURIComponent(st.itemId) + '/office-blocks/' + encodeURIComponent(st.bid);
    api(url, { timeout: 30000 }).then(d => {
      if (st.dead || st.loadToken !== lt || st.epoch !== ep || !st.node) return;
      if (!d || d.model == null) throw new Error('办公块数据缺失');
      if (d.office && d.office.kind && d.office.kind !== st.kind) throw new Error('办公块类型不一致');
      st.version = d.version;
      st.itemVersion = d.item_version;
      st.fileSig = d.file_sig;
      st.readonly = !!d.readonly;
      st.title = d.title || d.owner_title || st.title || '未命名';
      st.model = clone(d.model);
      st.savedModel = clone(d.model);
      st.undo = []; st.redo = [];
      st.loaded = true;
      st.loading = false;
      st.error = null;
      updateUi(st);
      mountEditor(st, ep);
    }).catch(e => {
      if (st.dead || st.loadToken !== lt || st.epoch !== ep || !st.node) return;
      console.error('[office-inline] load failed', e);
      st.loading = false;
      st.error = e;
      if (st.hostEl) {
        st.hostEl.innerHTML = '<div class="ofi-msg">载入失败：' + esc(msgOf(e)) +
          ' <button class="ofi-retry" type="button">重试</button></div>';
        const rb = st.hostEl.querySelector('.ofi-retry');
        if (rb) rb.onclick = () => { if (!st.dead && st.epoch === ep) loadState(st, ep); };
      }
      updateUi(st);
    });
  }

  function onNodeKey(e, st) {
    if (!st || st.dead || !st.node || !st.editor) return;
    const low = String(e.key || '').toLowerCase();
    const mod = e.ctrlKey || e.metaKey;
    /* 正文的 document 捕获监听先处理 Ctrl+S 并 preventDefault；这里不重复保存。 */
    if (mod && low === 's') return;
    if (low === 'escape' && !mod && !e.altKey) {
      let handled = false;
      try { handled = !!(st.editor.onEscape && st.editor.onEscape()); } catch (err) { /* ignore */ }
      if (handled) { e.preventDefault(); e.stopPropagation(); }
      return;
    }
    let handled = false;
    try { handled = !!(st.editor.onKey && st.editor.onKey(e)); } catch (err) { /* ignore */ }
    if (handled) { e.preventDefault(); e.stopPropagation(); }
  }

  function makeAdapter(st, ep) {
    const valid = () => !st.dead && st.epoch === ep && st.node;
    const active = () => valid() && !!st.editor && st.ready && !st.readonly;
    const O = {
      afterChange: function () {
        if (!active() || st.applying) return;
        st.dirty = true;
        st.rev = (st.rev || 0) + 1;
        updateUi(st);
        notifyDirty();
      },
      snap: function () {
        if (!active() || st.applying) return;
        let cur;
        try { cur = JSON.stringify(st.editor.getModel()); } catch (e) { return; }
        if (!st.undo) st.undo = [];
        if (!st.redo) st.redo = [];
        if (st.undo.length === 0 || st.undo[st.undo.length - 1] !== cur) {
          st.undo.push(cur);
          if (st.undo.length > MAX_UNDO) st.undo.shift();
        }
        st.redo = [];
      },
      undo: function () { stepHistory(st, ep, 'undo', 'redo'); },
      redo: function () { stepHistory(st, ep, 'redo', 'undo'); }
    };
    return O;
  }

  function stepHistory(st, ep, from, to) {
    if (st.dead || st.epoch !== ep || !st.editor || !st.ready || st.readonly || st.applying) return;
    const stack = st[from] || (st[from] = []);
    if (!stack.length) { toast(from === 'undo' ? '没有可撤销的操作' : '没有可重做的操作'); return; }
    let cur;
    try { cur = JSON.stringify(st.editor.getModel()); } catch (e) { return; }
    let target = null;
    while (stack.length) {
      const x = stack.pop();
      if (x !== cur) { target = x; break; }
    }
    if (target == null) { toast('没有可撤销的操作'); return; }
    if (!st[to]) st[to] = [];
    st[to].push(cur);
    if (st[to].length > MAX_UNDO) st[to].shift();
    try { if (typeof st.editor.beforeOp === 'function') st.editor.beforeOp(); } catch (e) { /* ignore */ }
    st.applying = true;
    try {
      st.editor.setModel(JSON.parse(target));
      st.dirty = true;
      st.rev = (st.rev || 0) + 1;
      st.error = null;
    } catch (e) {
      console.error('[office-inline] history step failed', e);
      toast('撤销 / 重做失败');
      return;
    } finally {
      st.applying = false;
    }
    updateUi(st);
    notifyDirty();
  }

  function attach(st, node) {
    detachState(st);
    const ep = st.epoch;
    st.node = node;
    node.__ofiState = st;
    st.hostEl = node.querySelector('.ofi-body');
    st.titleEl = node.querySelector('.ofi-title');
    st.statusEl = node.querySelector('.ofi-status');
    st.keyHandler = (e) => onNodeKey(e, st);
    node.addEventListener('keydown', st.keyHandler, true);
    /* 画板把快捷键交给容器本身（不依赖 vendor 的 window 监听）。 */
    if (st.kind === 'board') node.setAttribute('tabindex', '-1');
    bindResize(st, node);
    updateUi(st);
    if (st.loaded) mountEditor(st, ep);
    else loadState(st, ep);
  }

  function hydrate(article, item) {
    if (!article || !item || !item.id) return;
    const seen = new Set();
    let hasDirtyState = false;
    article.querySelectorAll('.of-block.of-inline[data-bid]').forEach(node => {
      const bid = node.getAttribute('data-bid');
      const kind = node.getAttribute('data-kind');
      if (!bid || !supports(kind)) return;
      const key = keyOf(item.id, bid);
      seen.add(key);
      let st = states.get(key);
      if (st && (st.dead || st.kind !== kind)) {
        if (st.node) detachState(st);
        st.dead = true; states.delete(key); st = null;
      }
      if (!st) {
        st = {
          itemId: item.id, bid: bid, kind: kind, title: '', version: 0, itemVersion: null,
          fileSig: '', readonly: false, model: null, savedModel: null, loaded: false,
          loading: false, loadToken: 0, editor: null, ready: false, dirty: false,
          saving: false, error: null, undo: [], redo: [], applying: false, rev: 0,
          node: null, hostEl: null, titleEl: null, statusEl: null, epoch: 0, dead: false
        };
        const titleNode = node.querySelector('.ofi-title');
        st.title = titleNode ? String(titleNode.textContent || '').trim() : '未命名';
        states.set(key, st);
      }
      if (st.dirty) hasDirtyState = true;
      if (st.node === node) { updateUi(st); return; }
      attach(st, node);
    });
      /* 撤销 / 删除正文里的块、或切到其它条目后：不再出现在当前正文的旧缓存作废。 */
    Array.from(states.entries()).forEach(([key, st]) => {
      if (st.dead) { states.delete(key); return; }
      if (st.itemId !== item.id || !seen.has(key)) {
        st.dead = true;
        detachState(st);
        states.delete(key);
      }
    });
    /* detach 发生在 BodyEdit.destroy 清空 cur 之后，此时编辑器失焦提交触发的 markDirty
       不会被旧正文实例接收；重挂时要把仍在缓存里的脏状态补回正文工具栏和未保存提示。 */
    if (hasDirtyState) notifyDirty();
    /* app.js 的块头按钮以 DOM onclick 绑定；撤销/重做会重设 article.innerHTML，
       hydrate 之后需要重新绑定，否则“独立打开/删除”会静默失效。 */
    try {
      if (typeof bindBodyOfficeActs === 'function') {
        const stt = appState();
        bindBodyOfficeActs((stt && stt.item) || item);
      }
    } catch (e) { /* 非整页环境（如静态单测）可没有该函数 */ }
  }

  function detach(opts) {
    const keep = !!(opts && opts.keepCache);
    states.forEach((st, key) => {
      detachState(st);
      if (!keep) { st.dead = true; states.delete(key); }
    });
  }

  function discard(itemId) {
    states.forEach(st => {
      if (st.dead || st.itemId !== itemId || !st.loaded || !st.savedModel) return;
      const ed = st.editor;
      st.applying = true;
      try {
        if (ed) {
          try { if (typeof ed.beforeOp === 'function') ed.beforeOp(); } catch (e) { /* ignore */ }
          try { ed.setModel(clone(st.savedModel), { afterSave: true }); } catch (e) { /* ignore */ }
        }
        st.model = clone(st.savedModel);
        st.dirty = false;
        st.error = null;
        st.undo = []; st.redo = [];
        st.rev = (st.rev || 0) + 1;
      } finally {
        st.applying = false;
      }
      updateUi(st);
    });
  }

  function clear(itemId) {
    Array.from(states.entries()).forEach(([key, st]) => {
      if (itemId && st.itemId !== itemId) return;
      st.dead = true;
      detachState(st);
      states.delete(key);
    });
  }

  function hasDirty(itemId) {
    let dirty = false;
    states.forEach(st => { if (!st.dead && st.itemId === itemId && st.dirty) dirty = true; });
    return dirty;
  }

  /* 表格单元格在 change（失焦）时才写回 model。Ctrl+S 保存时焦点仍在单元格里，
     BodyEdit 需要先让各编辑器提交尚未 change 的输入，否则会误判为“没有未保存的修改”。 */
  function flush(itemId) {
    states.forEach(st => {
      if (st.dead || st.itemId !== itemId || !st.loaded || !st.editor) return;
      try { if (typeof st.editor.beforeSave === 'function') st.editor.beforeSave(); } catch (e) { /* ignore */ }
    });
  }

  function applySavedItem(itemId, item) {
    if (!item) return;
    const stt = appState();
    if (stt && stt.item && stt.item.id === itemId) Object.assign(stt.item, item);
  }

  async function saveAll(itemId, opts) {
    opts = opts || {};
    let expectedItemVersion = opts.expectedItemVersion;
    const savedBlocks = [];
    for (const st of Array.from(states.values())) {
      if (st.dead || st.itemId !== itemId) continue;
      if (!st.dirty || st.readonly) continue;
      if (!st.loaded || !st.editor || !st.ready) {
        return { ok: false, blockId: st.bid, title: st.title, error: new Error('办公块尚未载入完成，正在重试'),
          savedCount: savedBlocks.length, savedBlocks: savedBlocks.slice(), itemVersion: expectedItemVersion };
      }
      const ed = st.editor;
      st.saving = true;
      st.error = null;
      updateUi(st);
      try {
        try { if (typeof ed.beforeSave === 'function') ed.beforeSave(); } catch (e) { /* ignore */ }
        const model = ed.getModel();
        const rev = st.rev;
        const savedModel = clone(model);
        const url = '/items/' + encodeURIComponent(st.itemId) + '/office-blocks/' + encodeURIComponent(st.bid);
        const payload = { model: model, expected_version: st.version, file_sig: st.fileSig };
        if (expectedItemVersion != null) payload.expected_item_version = expectedItemVersion;
        const d = await api(url, {
          method: 'PUT', timeout: 60000,
          body: JSON.stringify(payload)
        });
        if (d.item_version != null) expectedItemVersion = d.item_version;
        else if (d.item && d.item.version != null) expectedItemVersion = d.item.version;
        const serverModel = d && d.model != null ? clone(d.model) : savedModel;
        st.version = d.version;
        st.itemVersion = d.item_version;
        st.fileSig = d.file_sig;
        if (d.title) st.title = d.title;
        st.savedModel = serverModel;
        if (st.rev === rev && st.editor && st.node && !st.dead) {
          st.model = clone(serverModel);
          st.dirty = false;
          st.undo = []; st.redo = [];
          st.applying = true;
          try { st.editor.setModel(clone(serverModel), { afterSave: true }); }
          finally { st.applying = false; }
        } else {
          /* 保存期间又输入：服务端已保存的是旧快照，本地新输入仍保持 dirty，下一次会带新版本再保存。 */
          st.dirty = true;
        }
        st.saving = false;
        st.error = null;
        updateUi(st);
        applySavedItem(st.itemId, d.item);
        savedBlocks.push({ id: st.bid, title: st.title });
      } catch (e) {
        st.saving = false;
        st.error = e;
        updateUi(st);
        return { ok: false, blockId: st.bid, title: st.title, error: e,
          savedCount: savedBlocks.length, savedBlocks: savedBlocks.slice(), itemVersion: expectedItemVersion };
      }
    }
    return { ok: true, savedCount: savedBlocks.length, savedBlocks: savedBlocks, itemVersion: expectedItemVersion };
  }

  function afterBodySaved(itemId, item) {
    if (!item) return;
    states.forEach(st => {
      if (!st.dead && st.itemId === itemId) { st.itemVersion = item.version; }
    });
  }

  /* 冲突时用户选择“复制我的修改”：除了正文 Markdown，还要带出尚未写入服务端的块模型，
     否则重新加载后无法恢复这些修改。只读或已保存的块不导出。 */
  function recoverySnapshot(itemId) {
    const out = [];
    states.forEach(st => {
      if (st.dead || st.itemId !== itemId || !st.loaded || !st.dirty) return;
      let model = st.model;
      try {
        if (st.editor && typeof st.editor.getModel === 'function') {
          if (typeof st.editor.beforeSave === 'function') st.editor.beforeSave();
          const m = st.editor.getModel();
          if (m != null) model = clone(m);
        }
      } catch (e) { /* 退回最后一次可序列化的本地模型 */ }
      out.push({ blockId: st.bid, kind: st.kind, title: st.title || '未命名', version: st.version, model: clone(model) });
    });
    return out;
  }

  /* 存入正文历史 / 草稿时不能带上编辑器实时 DOM（会重新创建重复控件与事件）。
     只保留外层壳，挂载点清回占位；模型仍在 states 缓存 / 服务器里。 */
  function historyHtml(article) {
    if (!article) return '';
    const copy = article.cloneNode(true);
    copy.querySelectorAll('.of-block.of-inline').forEach(n => {
      n.classList.remove('is-dirty', 'is-loading', 'is-saving', 'is-error', 'is-resizing');
      n.removeAttribute('aria-busy');
      const body = n.querySelector('.ofi-body');
      if (body) {
        body.innerHTML = '<div class="ofi-loading">正在载入办公内容…</div>';
        body.removeAttribute('style');
      }
      const status = n.querySelector('.ofi-status');
      if (status) { status.textContent = ''; status.removeAttribute('title'); }
    });
    return copy.innerHTML;
  }

  window.OfficeInline = {
    supports: supports,
    hydrate: hydrate,
    detach: detach,
    saveAll: saveAll,
    discard: discard,
    clear: clear,
    hasDirty: hasDirty,
    flush: flush,
    historyHtml: historyHtml,
    afterBodySaved: afterBodySaved,
    recoverySnapshot: recoverySnapshot
  };
})();
