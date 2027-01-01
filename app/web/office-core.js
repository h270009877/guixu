/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 归墟 v0.10.0 · 办公文件编辑器核心（全屏外壳 + 保存/撤销 + 文档编辑器）
   依赖 app.js 的全局工具：api / toast / esc / attHref / refreshItems / state / renderDetail。 */
'use strict';
(function () {
  const OE = window.OfficeEditors = window.OfficeEditors || {};
  const O = window.OfficeUI = {};
  const ICON = { doc: 'i-doc', sheet: 'i-table', chart: 'i-chart', draw: 'i-pen', table: 'i-table', mind: 'i-mind', board: 'i-board', ppt: 'i-slides' };
  /* 原件兼容说明：思维导图是标准 .xmind（XMind / WPS 思维导图），其余是标准 Office 原件 */
  function compatOf(kind) {
    if (kind === 'mind') return '标准 .xmind 文件，XMind / WPS 思维导图可打开';
    if (kind === 'board') return '标准 .drawio 画板，draw.io / diagrams.net 可直接打开';
    return '与 WPS / Microsoft Office 兼容';
  }
  let shell = null, mainEl = null, stateEl = null, titleEl = null, subEl = null, badgeEl = null, dlEl = null, lockEl = null, errEl = null, loadingEl = null;
  /* v0.13.0：嵌入正文工作台（蓝工具栏 = 编辑器自带工具栏 + `.oe-tail` 动作组；编辑器外壳挂进 #bodyStage） */
  let embedBar = null, embedStage = null;
  function hostBar() { return document.querySelector('#bodyBar'); }
  function hostStage() { return document.querySelector('#bodyStage'); }

  function el(html) { const d = document.createElement('div'); d.innerHTML = html.trim(); return d.firstChild; }
  function escAttr(s) { return esc(s); }
  function nid(p) { return (p || 'x') + '_' + Math.random().toString(36).slice(2, 10); }
  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function isObj(x) { return x && typeof x === 'object'; }

  /* ---------- 图片地址（附件/assets → 条目资源接口；data URL 直接显示） ---------- */
  O.assetUrl = function (src) {
    const st = O.state; const u = String(src == null ? '' : src).trim();
    if (!u) return '';
    if (/^data:image\//i.test(u)) return u;
    const clean = u.replace(/\\/g, '/').replace(/^\.\//, '');
    if (!st || !clean.startsWith('附件/') || clean.includes('..')) return '';
    return '/api/v1/items/' + encodeURIComponent(st.itemId) + '/asset/' + clean.split('/').map(encodeURIComponent).join('/');
  };

  /* ---------- 外壳 ---------- */
  function ensureShell() {
    if (shell) return;
    shell = el(`<div class="oe" id="oeOverlay" hidden>
      <header class="oe-top">
        <button class="oe-ic" id="oeBack" type="button" title="返回详情（Esc）" aria-label="返回详情"><svg class="ic"><use href="#i-chevron-right" style="transform:rotate(180deg);transform-origin:center"></use></svg></button>
        <span class="oe-badge" id="oeBadge"><svg class="ic"><use href="#i-doc"></use></svg></span>
        <div class="oe-name"><b id="oeTitle">—</b><small id="oeSub">—</small></div>
        <span class="oe-state" id="oeState" role="status" aria-live="polite" aria-atomic="true">已保存</span>
        <div class="oe-acts">
          <span class="oe-kbd">Ctrl+S 保存</span>
          <a class="oe-btn" id="oeDownload" href="#" download>下载原件</a>
          <button class="oe-btn primary" id="oeSave" type="button">保存</button>
          <button class="oe-ic" id="oeClose" type="button" title="关闭（Esc）" aria-label="关闭"><svg class="ic"><use href="#i-close"></use></svg></button>
        </div>
      </header>
      <div id="oeErr"></div>
      <div id="oeLock" class="oe-lock" hidden><svg class="ic"><use href="#i-lock"></use></svg><span>条目已锁定：当前为只读模式，可查看和下载原件；解锁后才能保存修改。</span></div>
      <div class="oe-main" id="oeMain"><div class="oe-loading" id="oeLoading">正在读取办公原件…</div></div>
    </div>`);
    document.body.appendChild(shell);
    mainEl = shell.querySelector('#oeMain'); stateEl = shell.querySelector('#oeState'); titleEl = shell.querySelector('#oeTitle');
    subEl = shell.querySelector('#oeSub'); badgeEl = shell.querySelector('#oeBadge'); dlEl = shell.querySelector('#oeDownload');
    lockEl = shell.querySelector('#oeLock'); errEl = shell.querySelector('#oeErr'); loadingEl = shell.querySelector('#oeLoading');
    shell.querySelector('#oeBack').onclick = () => O.close();
    shell.querySelector('#oeClose').onclick = () => O.close();
    shell.querySelector('#oeSave').onclick = () => O.save();
    window.addEventListener('keydown', onGlobalKey, true);
    window.addEventListener('beforeunload', e => { if (O.state && O.state.dirty) { e.preventDefault(); e.returnValue = ''; } });
  }

  /* ---------- v0.13.0 正文工作台嵌入：蓝工具栏 + 舞台 ---------- */
  function buildTail() {
    const t = el(`<div class="oe-tail" id="oeTail">
      <span class="oe-tail-t" id="oeTailT"></span>
      <span class="oe-tail-state" id="oeTailState" role="status" aria-live="polite" aria-atomic="true">已保存</span>
      <a class="oe-tail-btn" id="oeTailDl" href="#" download title="下载这块办公内容的标准原件"><svg class="ic" style="width:14px;height:14px"><use href="#i-download"></use></svg>下载</a>
      <button class="oe-tail-btn primary" id="oeTailSave" type="button" title="保存（Ctrl+S）">保存</button>
      <button class="oe-tail-btn" id="oeTailBack" type="button" title="返回正文（Esc）">返回正文</button>
    </div>`);
    t.querySelector('#oeTailSave').onclick = () => O.save();
    t.querySelector('#oeTailBack').onclick = () => O.close();
    return t;
  }
  function refreshTail() {
    const st = O.state, t = st && st._tailEl;
    if (!st || !t) return;
    const of = st.office || {};
    const tt = t.querySelector('#oeTailT'); if (tt) { tt.textContent = st.title || of.filename || '未命名'; tt.title = st.title || of.filename || ''; }
    const sd = t.querySelector('#oeTailState');
    if (sd) {
      sd.classList.remove('dirty', 'saving', 'ro');
      if (st.readonly) { sd.textContent = '只读（已锁定）'; sd.classList.add('ro'); }
      else if (st.saving) { sd.textContent = '保存中…'; sd.classList.add('saving'); }
      else if (st.dirty) { sd.textContent = '● 未保存'; sd.classList.add('dirty'); }
      else sd.textContent = '已保存';
    }
    const dl = t.querySelector('#oeTailDl');
    if (dl) { let href = '#'; try { href = attHref({ id: st.itemId }, { rel: of.file }); } catch (e) { /* ignore */ } dl.href = href; dl.setAttribute('download', of.filename || ''); }
    const sb = t.querySelector('#oeTailSave'); if (sb) { sb.disabled = !!st.readonly; sb.hidden = !!st.readonly; }
    const bk = t.querySelector('#oeTailBack');
    if (bk) {
      const stand = !!(st.embed && !st.blockId); /* v0.13.4：独立办公文件条目 = 正文即编辑器，不提供「关闭」回到只读预览 */
      bk.hidden = stand;
      bk.textContent = st.blockId ? '返回正文' : '关闭';
      bk.title = st.blockId ? '返回正文（Esc）' : '关闭编辑器（Esc）';
    }
  }
  function attachHost(st) {
    const bar = embedBar || hostBar(); if (!bar) return;
    bar.hidden = false; bar.classList.add('has-office'); bar.innerHTML = '';
    if (st._tbEl) { st._tbEl.classList.add('in-bar'); bar.appendChild(st._tbEl); }
    if (st._tailEl) bar.appendChild(st._tailEl);
    refreshTail();
  }
  /* 把办公编辑器外壳挂进正文舞台（#bodyStage），并把外壳顶栏收起来 */
  function enterEmbed() {
    const bar = hostBar(), stage = hostStage();
    if (!bar || !stage) return null;
    ensureShell();
    stage.hidden = false; stage.innerHTML = '';
    stage.appendChild(shell);
    shell.hidden = false; shell.classList.add('is-embed');
    bar.hidden = false; bar.classList.add('has-office'); bar.innerHTML = '';
    const mw = document.querySelector('#mdWrap'); if (mw) mw.hidden = true;
    embedBar = bar; embedStage = stage;
    return { bar, stage };
  }
  /* 撤下办公编辑器外壳与蓝工具栏（重渲染详情前暂存；关闭时还原） */
  function leaveEmbed() {
    const bar = embedBar || hostBar();
    if (bar) { bar.classList.remove('has-office'); bar.innerHTML = ''; }
    if (embedStage) { embedStage.hidden = true; embedStage.innerHTML = ''; }
    const cur = hostStage();
    if (cur && cur !== embedStage) { cur.hidden = true; cur.innerHTML = ''; }
    if (shell) {
      shell.hidden = true; shell.classList.remove('is-embed');
      if (shell.parentNode !== document.body) { try { document.body.appendChild(shell); } catch (e) { /* ignore */ } }
    }
    embedBar = null; embedStage = null;
    if (errEl) errEl.innerHTML = '';
    if (lockEl) lockEl.hidden = true;
    if (mainEl) mainEl.innerHTML = '';
  }
  function abortEmbed() {
    leaveEmbed();
    if (typeof O.onEmbedClosed === 'function') { try { O.onEmbedClosed(null); } catch (e) { console.error(e); } }
  }
  /* 关闭嵌入编辑器前询问（保存 / 放弃 / 继续编辑） */
  function askEmbedClose(st, done) {
    const title = st.title || (st.office && st.office.filename) || '办公内容';
    if (typeof modal !== 'function' || typeof closeModal !== 'function') {
      O.ask('还有未保存的修改', '离开后本次修改会丢失。确定放弃吗？', '放弃修改并离开', '继续编辑', () => { st.dirty = false; done(); });
      return;
    }
    modal(`<h2>${st.blockId ? '办公块' : '办公文件'}有未保存的修改</h2>
      <div class="warn-box">你在「${esc(title)}」里改了内容，还没保存。保存后会升一个版本（当前 v${esc(String(st.version || 1))}）；放弃则会丢失本次修改。</div>
      <div class="foot"><button class="btn" type="button" data-close>继续编辑</button><button class="btn" id="oeUbDiscard" type="button">放弃修改</button><button class="btn primary" id="oeUbSave" type="button">保存${st.blockId ? '并返回正文' : (st.embed ? '并离开' : '并关闭')}</button></div>`);
    const bd = document.querySelector('#oeUbDiscard');
    if (bd) bd.onclick = () => { st.dirty = false; closeModal(); done(); };
    const bs = document.querySelector('#oeUbSave');
    if (bs) bs.onclick = () => {
      if (bs.disabled) return;
      bs.disabled = true;
      O.save().then(ok => {
        if (ok && O.state === st) { closeModal(); done(); }
        else if (bs) bs.disabled = false;
      });
    };
  }

  function setHeader() {
    const st = O.state; if (!st) return;
    const of = st.office || {};
    const k = st.kind;
    badgeEl.className = 'oe-badge k-' + k;
    badgeEl.innerHTML = `<svg class="ic"><use href="#${ICON[k] || 'i-doc'}"></use></svg>`;
    titleEl.textContent = st.title || of.filename || '未命名';
    subEl.textContent = st.blockId
      ? `正文办公块 · 属于知识文档「${st.ownerTitle || st.itemId}」 · ${of.label || ''} · ${of.mime || ''} · ${compatOf(k)}`
      : `${of.label || ''} · ${of.mime || ''} · ${compatOf(k)}`;
    if (lockEl) {
      const ltx = lockEl.querySelector('span');
      if (ltx) ltx.textContent = st.blockId
        ? '所属知识文档已锁定：当前为只读模式，可查看和下载原件；解锁后才能保存修改。'
        : '条目已锁定：当前为只读模式，可查看和下载原件；解锁后才能保存修改。';
    }
    let href = '#'; try { href = attHref({ id: st.itemId }, { rel: of.file }); } catch (e) { /* ignore */ }
    dlEl.href = href; dlEl.setAttribute('download', of.filename || '');
    lockEl.hidden = !st.readonly;
    const saveBtn = shell.querySelector('#oeSave');
    saveBtn.disabled = !!st.readonly; saveBtn.style.display = st.readonly ? 'none' : '';
    refreshTail();
    if (st.editor && st.editor.updateHeader) st.editor.updateHeader();
  }
  O.setTitle = function (t) { if (O.state) { O.state.title = t || '未命名'; if (titleEl) titleEl.textContent = O.state.title; refreshTail(); } };

  function syncState() {
    const st = O.state;
    if (!st) return;
    refreshTail();
    if (!stateEl) return;
    stateEl.classList.remove('dirty', 'saving', 'ro');
    if (st.readonly) { stateEl.textContent = '只读（已锁定）'; stateEl.classList.add('ro'); }
    else if (st.saving) { stateEl.textContent = '保存中…'; stateEl.classList.add('saving'); }
    else if (st.dirty) { stateEl.textContent = '● 未保存'; stateEl.classList.add('dirty'); }
    else stateEl.textContent = '已保存';
  }
  O.syncState = syncState;

  function showErr(msg, canReload) {
    if (!errEl) return;
    errEl.innerHTML = '';
    if (!msg) return;
    const bar = el(`<div class="oe-errbar"><span>${esc(msg)}</span>${canReload ? '<button type="button" id="oeReload">重新读取原件</button>' : ''}<button type="button" id="oeErrX">知道了</button></div>`);
    errEl.appendChild(bar);
    const b = bar.querySelector('#oeReload'); if (b) b.onclick = () => O.reload();
    bar.querySelector('#oeErrX').onclick = () => { errEl.innerHTML = ''; };
  }

  /* ---------- 对话框 / 轻提示 ---------- */
  O.ask = function (title, text, okLabel, cancelLabel, onOk) {
    const host = shell || document.body;
    const old = host.querySelector('.oe-dialog-mask'); if (old) old.remove();
    const mask = el(`<div class="oe-dialog-mask"><div class="oe-dialog" role="dialog" aria-modal="true"><h3></h3><p></p><div class="oe-dialog-foot"><button class="oe-btn" type="button" data-d="0"></button><button class="oe-btn primary" type="button" data-d="1"></button></div></div></div>`);
    mask.querySelector('h3').textContent = title || '请确认';
    mask.querySelector('p').textContent = text || '';
    const b0 = mask.querySelector('[data-d="0"]'), b1 = mask.querySelector('[data-d="1"]');
    b0.textContent = cancelLabel || '取消'; b1.textContent = okLabel || '确定';
    const close = () => { mask.remove(); };
    b0.onclick = () => { close(); };
    b1.onclick = () => { close(); if (onOk) onOk(); };
    mask.addEventListener('mousedown', e => { if (e.target === mask) close(); });
    host.appendChild(mask);
    setTimeout(() => { try { b1.focus(); } catch (e) { /* ignore */ } }, 0);
  };

  /* ---------- 撤销 / 重做（所有编辑器共用，快照存 JSON） ---------- */
  O.snap = function () {
    const st = O.state; if (!st || st.readonly || !st.editor) return;
    const cur = JSON.stringify(st.editor.getModel());
    if (st.undo.length && st.undo[st.undo.length - 1] === cur) return;
    st.undo.push(cur);
    if (st.undo.length > 60) st.undo.shift();
    st.redo.length = 0;
  };
  O.undo = function () {
    const st = O.state; if (!st || st.readonly || !st.undo.length) { toast('没有可撤销的操作'); return; }
    if (st.editor.beforeOp) st.editor.beforeOp();
    const cur = JSON.stringify(st.editor.getModel());
    const prev = st.undo.pop();
    if (prev === cur) { O.undo(); return; }
    st.redo.push(cur);
    st.editor.setModel(JSON.parse(prev));
    O.afterChange();
  };
  O.redo = function () {
    const st = O.state; if (!st || st.readonly || !st.redo.length) { toast('没有可重做的操作'); return; }
    if (st.editor.beforeOp) st.editor.beforeOp();
    const cur = JSON.stringify(st.editor.getModel());
    const next = st.redo.pop();
    if (next === cur) { O.redo(); return; }
    st.undo.push(cur);
    st.editor.setModel(JSON.parse(next));
    O.afterChange();
  };
  O.afterChange = function () { const st = O.state; if (!st || st.readonly) return; st.dirty = true; syncState(); if (st.editor && st.editor.onDirty) st.editor.onDirty(); };

  /* ---------- 打开 / 保存 / 关闭 ---------- */
  async function mountOffice(d, itemId, blockId) {
    const kind = d.office && d.office.kind;
    const spec = OE[kind];
    if (!spec) { mainEl.innerHTML = '<div class="oe-loading">该类型暂不支持内嵌编辑：' + esc(kind || '未知') + '</div>'; toast('暂不支持该办公类型'); return; }
    O.state = { itemId, blockId: blockId || null, kind, office: d.office,
      title: d.title || (d.office && d.office.filename) || '', ownerTitle: d.owner_title || '',
      version: d.version, itemVersion: d.item_version != null ? d.item_version : null, fileSig: d.file_sig,
      readonly: !!d.readonly, model: d.model, editor: null, dirty: false, saving: false, undo: [], redo: [], pop: null,
      embed: !!embedBar, _tbEl: null, _tailEl: null };
    setHeader(); syncState();
    mainEl.innerHTML = '';
    const host = document.createElement('div'); host.className = 'oe-host'; host.style.cssText = 'height:100%;min-height:0';
    mainEl.appendChild(host);
    try {
      O.state.editor = spec.mount(host, { model: clone(d.model), readonly: !!d.readonly, itemId, blockId: blockId || null, O });
    } catch (e) {
      console.error('[office] mount failed', e);
      mainEl.innerHTML = '<div class="oe-loading">编辑器初始化失败：' + esc(e && e.message || e) + '</div>';
      return;
    }
    /* v0.13.0 嵌入模式：把编辑器自带的工具栏搬进蓝工具栏（#bodyBar），右侧追加动作组（标题 / 状态 / 下载 / 保存 / 返回正文） */
    if (O.state.embed) {
      const tbEl = host.querySelector('.oe-tb, .mm-tb, .bd-tb, .ch-tb, .dt-tools, .dr-tools');
      if (tbEl) O.state._tbEl = tbEl;
      O.state._tailEl = buildTail();
      attachHost(O.state);
      const mw = document.querySelector('#mdWrap'); if (mw) mw.hidden = true;
    }
    setHeader(); syncState();
    setTimeout(() => { try { O.state && O.state.editor && O.state.editor.focus && O.state.editor.focus(); } catch (e) { /* ignore */ } }, 20);
  }

  function prepShell(msg) {
    shell.hidden = false;
    errEl.innerHTML = '';
    lockEl.hidden = true;
    stateEl.textContent = '读取中…';
    titleEl.textContent = '正在读取…'; subEl.textContent = ''; dlEl.href = '#';
    mainEl.innerHTML = '<div class="oe-loading">' + esc(msg) + '</div>';
  }

  /* 打开旧式独立办公文件条目（v0.10.0 兼容；v0.13.0 起同样嵌入正文工作台：蓝工具栏 = 该文件类型编辑器的工具栏） */
  O.open = async function (itemId) {
    ensureShell();
    if (O.state && O.state.itemId === itemId && !O.state.blockId) return;
    if (O.state) { O.state.dirty = false; await closeNow(); }
    const emb = enterEmbed();
    prepShell('正在读取办公原件（' + itemId + '）…');
    let d;
    try {
      d = await api('/items/' + encodeURIComponent(itemId) + '/office', { timeout: 30000 });
    } catch (e) {
      if (emb) abortEmbed(); else shell.hidden = true;
      toast(e.message || '打开失败');
      return;
    }
    await mountOffice(d, itemId, null);
  };

  /* 打开知识文档正文里的办公块（v0.11.0）：itemId = 所属知识文档，blockId = 块标识 */
  O.openBlock = async function (itemId, blockId) {
    ensureShell();
    if (!itemId || !blockId) return;
    if (O.state && O.state.itemId === itemId && O.state.blockId === blockId) return;
    if (O.state) { O.state.dirty = false; await closeNow(); }
    const emb = enterEmbed();
    prepShell('正在读取正文里的办公块…');
    let d;
    try {
      d = await api('/items/' + encodeURIComponent(itemId) + '/office-blocks/' + encodeURIComponent(blockId), { timeout: 30000 });
    } catch (e) {
      if (emb) abortEmbed(); else shell.hidden = true;
      toast(e.message || '打开失败');
      return;
    }
    await mountOffice(d, itemId, blockId);
  };

  O.save = async function () {
    const st = O.state; if (!st || st.readonly) return false;
    if (st.saving) return false;
    if (st.editor && st.editor.beforeSave) st.editor.beforeSave();
    if (!st.dirty) { toast('没有未保存的修改'); return true; }
    const model = st.editor.getModel();
    st.saving = true; syncState();
    const btn = shell.querySelector('#oeSave'); if (btn) btn.disabled = true;
    try {
      const isBlock = !!st.blockId;
      const url = isBlock
        ? '/items/' + encodeURIComponent(st.itemId) + '/office-blocks/' + encodeURIComponent(st.blockId)
        : '/items/' + encodeURIComponent(st.itemId) + '/office';
      const d = await api(url, { method: 'PUT', timeout: 60000,
        body: JSON.stringify({ model, expected_version: st.version, file_sig: st.fileSig }) });
      if (O.state !== st) return true;
      st.saving = false; st.dirty = false;
      st.version = d.version; st.fileSig = d.file_sig; st.office = d.office; st.model = d.model;
      st.title = d.title || (isBlock ? st.title : (d.item && d.item.title) || st.title);
      if (d.owner_title != null) st.ownerTitle = d.owner_title || st.ownerTitle;
      if (d.item_version != null) st.itemVersion = d.item_version;
      st.undo = []; st.redo = [];
      if (btn) btn.disabled = false;
      try { st.editor.setModel(clone(d.model), { afterSave: true }); } catch (e) { console.error(e); }
      errEl.innerHTML = '';
      setHeader(); syncState();
      toast(`已保存 v${d.version}：${d.office.filename}（${st.kind === 'mind' ? 'XMind / WPS 思维导图可直接打开' : (st.kind === 'board' ? 'draw.io / diagrams.net 可直接打开' : 'WPS / Office 可直接打开')}）`);
      try {
        await refreshItems();
        if (typeof state !== 'undefined' && state.item && state.item.id === st.itemId) state.item = d.item;
      } catch (e) { /* 列表刷新失败不影响保存结果 */ }
      return true;
    } catch (e) {
      if (btn) btn.disabled = false;
      if (O.state === st) { st.saving = false; syncState(); }
      if (e && e.code === 'office_changed') showErr('附件里的原件已被外部程序修改。为避免覆盖外部改动，请点右侧「重新读取原件」后再编辑。', true);
      else if (e && e.code === 'version_conflict') showErr('条目已在别处被修改，请重新读取原件后再编辑。', true);
      else if (e && e.code === 'item_locked') showErr('条目已锁定：请先解锁后再保存。', true);
      toast(e.message || '保存失败');
      return false;
    }
  };

  O.reload = function () {
    const st = O.state; if (!st) return;
    const doIt = async () => {
      const itemId = st.itemId, blockId = st.blockId; O.state = null;
      if (st.embed) leaveEmbed(); else if (shell) shell.hidden = true;
      if (blockId) await O.openBlock(itemId, blockId); else await O.open(itemId);
    };
    if (st.dirty) O.ask('重新读取原件', '当前有未保存的修改，重新读取会丢失这些修改。确定继续？', '放弃修改并重新读取', '取消', doIt);
    else doIt();
  };

  O.isEmbedOpen = function (itemId, blockId) {
    const st = O.state;
    if (!st || !st.embed) return false;
    if (itemId && st.itemId !== itemId) return false;
    if (blockId !== undefined && st.blockId !== blockId) return false;
    return true;
  };
  /* 详情整体重渲染前：把嵌入的编辑器外壳与蓝工具栏内容从 DOM 取下（保留在内存里），渲染后由 reattachEmbed 原位装回 */
  O.detachEmbed = function () {
    const st = O.state; if (!st || !st.embed) return false;
    const bar = embedBar || hostBar();
    if (bar) {
      if (st._tbEl && st._tbEl.parentNode) st._tbEl.parentNode.removeChild(st._tbEl);
      if (st._tailEl && st._tailEl.parentNode) st._tailEl.parentNode.removeChild(st._tailEl);
      bar.innerHTML = '';
    }
    if (shell && shell.parentNode) shell.parentNode.removeChild(shell);
    return true;
  };
  O.reattachEmbed = function () {
    const st = O.state; if (!st || !st.embed) return false;
    const bar = hostBar(), stage = hostStage(); if (!bar || !stage) return false;
    embedBar = bar; embedStage = stage;
    stage.hidden = false; stage.innerHTML = ''; stage.appendChild(shell);
    shell.hidden = false; shell.classList.add('is-embed');
    bar.hidden = false; bar.classList.add('has-office'); bar.innerHTML = '';
    if (st._tbEl) bar.appendChild(st._tbEl);
    if (st._tailEl) bar.appendChild(st._tailEl);
    const mw = document.querySelector('#mdWrap'); if (mw) mw.hidden = true;
    refreshTail();
    return true;
  };

  /* 关闭嵌入编辑器（有未保存修改时询问：保存并离开 / 放弃修改 / 继续编辑）；after = 关闭并清理完成后继续做的事 */
  O.closeEmbed = function (after) {
    const st = O.state;
    if (!st || !st.embed) { if (after) after(); return; }
    if (st.saving) { toast('正在保存，请稍候'); return; }
    const finish = async () => { await closeNow(); if (after) after(); };
    if (st.dirty) { askEmbedClose(st, finish); return; }
    finish();
  };

  O.close = function () {
    const st = O.state; if (!st) { if (shell) shell.hidden = true; return; }
    if (st.saving) { toast('正在保存，请稍候'); return; }
    /* v0.13.4：独立办公文件条目（嵌入且无 blockId）正文就是编辑器本身，不提供关闭回只读预览；切换页签 / 条目走 closeEmbed */
    if (st.embed && !st.blockId) return;
    const finish = async () => {
      const s = await closeNow();
      if (s && s.embed && typeof O.onEmbedClosed === 'function') { try { O.onEmbedClosed(s); } catch (e) { console.error(e); } }
    };
    if (st.dirty) { askEmbedClose(st, finish); return; }
    if (st.embed) finish(); else closeNow();
  };

  async function closeNow() {
    const st = O.state; if (!st) { if (shell) shell.hidden = true; return null; }
    const wasEmbed = !!st.embed;
    try { if (st.editor && st.editor.destroy) st.editor.destroy(); } catch (e) { /* ignore */ }
    O.state = null;
    if (wasEmbed) leaveEmbed();
    else {
      if (shell) shell.hidden = true;
      if (mainEl) mainEl.innerHTML = '';
    }
    if (st.itemId) {
      try {
        const d = await api('/items/' + encodeURIComponent(st.itemId));
        if (typeof state !== 'undefined' && state.item && state.item.id === st.itemId) state.item = d.item;
        if (typeof refreshItems === 'function') await refreshItems();
      } catch (e) { /* ignore */ }
    }
    /* 旧式全屏模式自己刷新详情；嵌入模式由 app.js 的 onEmbedClosed / after 回调决定后续界面 */
    if (!wasEmbed && st.itemId && typeof renderDetail === 'function' && typeof state !== 'undefined' && state.item && state.item.id === st.itemId) renderDetail();
    return st;
  }
  O._closeNow = closeNow;

  /* ---------- 全局键盘：Ctrl+S / Esc / 编辑器按键分发 ---------- */
  function onGlobalKey(e) {
    const st = O.state; if (!st || !shell || shell.hidden) return;
    const key = (e.key || '').toLowerCase();
    const mod = e.ctrlKey || e.metaKey;
    if (mod && key === 's') { e.preventDefault(); e.stopPropagation(); O.save(); return; }
    if (key === 'escape') {
      const dlg = document.querySelector('.oe-dialog-mask');
      if (dlg) { return; } /* 对话框自己处理；这里不关闭编辑器 */
      if (O._exitPresent && O._exitPresent()) { e.preventDefault(); e.stopPropagation(); return; }
      if (st.editor && st.editor.onEscape && st.editor.onEscape()) { e.preventDefault(); e.stopPropagation(); return; }
      if (O.closePop) { O.closePop(); e.preventDefault(); e.stopPropagation(); return; }
      e.preventDefault(); e.stopPropagation(); O.close(); return;
    }
    if (!st.editor || !st.editor.onKey) return;
    let handled = false;
    try { handled = st.editor.onKey(e); } catch (err) { console.error('[office] key handler', err); }
    if (handled) { e.preventDefault(); e.stopPropagation(); }
  }

  /* ======================================================================
     文档编辑器（doc）：块式富文本编辑器（类似语雀）
     ====================================================================== */
  const TEXT_BLK = ['paragraph', 'heading', 'bullet', 'numbered', 'quote'];
  const BLK_PH = { paragraph: '输入正文，回车换行；可以直接粘贴文字', heading: '标题', bullet: '列表项', numbered: '列表项', quote: '引用内容' };

  function isTextBlk(t) { return TEXT_BLK.indexOf(t) >= 0; }
  function normInlineHtml(inEl) {
    if (!inEl) return '';
    let h = inEl.innerHTML || '';
    if (!inEl.textContent && !inEl.querySelector('img')) return '';
    h = h.replace(/<div[^>]*>/gi, '<br>').replace(/<\/div>/gi, '');
    h = h.replace(/<br\s*\/?>$/i, '');
    if (!h || h === '<br>') return '';
    return h;
  }
  function caretAtStart(inEl) {
    const sel = window.getSelection(); if (!sel.rangeCount) return false;
    const r = sel.getRangeAt(0); if (!r.collapsed) return false;
    const pre = document.createRange(); pre.selectNodeContents(inEl); pre.setEnd(r.startContainer, r.startOffset);
    return pre.toString().length === 0;
  }
  function putCaret(inEl, where) {
    try {
      inEl.focus();
      const r = document.createRange(); r.selectNodeContents(inEl);
      if (where === 'start') r.collapse(true); else r.collapse(false);
      const s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
    } catch (e) { /* ignore */ }
  }

  OE.doc = {
    mount: function (root, ctx) {
      const ro = !!ctx.readonly, O = ctx.O, itemId = ctx.itemId;
      let model = ctx.model || { title: '', blocks: [] };
      if (!Array.isArray(model.blocks) || !model.blocks.length) model.blocks = [{ id: nid('b'), type: 'paragraph', html: '' }];
      let activeBid = model.blocks[0].id, savedRange = null, dragTable = null;

      root.innerHTML = `<div class="oe-doc${ro ? ' is-ro' : ''}">
        <div class="oe-tb" id="docTb">
          <button class="tb-btn" type="button" data-dcmd="undo" title="撤销（Ctrl+Z）"${ro ? ' disabled' : ''}><svg class="ic"><use href="#i-undo"></use></svg></button>
          <button class="tb-btn" type="button" data-dcmd="redo" title="重做（Ctrl+Y）"${ro ? ' disabled' : ''}><svg class="ic"><use href="#i-redo"></use></svg></button>
          <span class="tb-sep"></span>
          <select class="tb-sel bd" id="docStyle" title="段落样式" aria-label="段落样式"${ro ? ' disabled' : ''}><option value="paragraph">正文</option><option value="h1">标题 1</option><option value="h2">标题 2</option><option value="h3">标题 3</option><option value="quote">引用</option></select>
          <button class="tb-btn" type="button" data-dcmd="bold" title="加粗（Ctrl+B）"${ro ? ' disabled' : ''}><b style="font-family:Georgia,serif">B</b></button>
          <button class="tb-btn" type="button" data-dcmd="italic" title="斜体（Ctrl+I）"${ro ? ' disabled' : ''}><i style="font-family:Georgia,serif">I</i></button>
          <button class="tb-btn" type="button" data-dcmd="underline" title="下划线（Ctrl+U）"${ro ? ' disabled' : ''}><u>U</u></button>
          <button class="tb-btn" type="button" data-dcmd="strike" title="删除线"${ro ? ' disabled' : ''}><s>S</s></button>
          <label class="tb-color" title="文字颜色"><span style="font-weight:600">A</span><input type="color" id="docColor" value="#C0392B"${ro ? ' disabled' : ''}></label>
          <span class="tb-sep"></span>
          <button class="tb-btn" type="button" data-dcmd="align-left" title="左对齐"${ro ? ' disabled' : ''}><svg class="ic"><use href="#i-note"></use></svg></button>
          <button class="tb-btn" type="button" data-dcmd="align-center" title="居中"${ro ? ' disabled' : ''}>≡</button>
          <button class="tb-btn" type="button" data-dcmd="align-right" title="右对齐"${ro ? ' disabled' : ''}>≣</button>
          <span class="tb-sep"></span>
          <button class="tb-btn txt" type="button" data-dcmd="bullet" title="项目符号列表"${ro ? ' disabled' : ''}>• 列表</button>
          <button class="tb-btn txt" type="button" data-dcmd="numbered" title="编号列表"${ro ? ' disabled' : ''}>1. 编号</button>
          <button class="tb-btn txt" type="button" data-dcmd="quote" title="引用"${ro ? ' disabled' : ''}>❝ 引用</button>
          <span class="tb-sep"></span>
          <button class="tb-btn txt" type="button" data-dcmd="table" title="插入 3×3 表格"${ro ? ' disabled' : ''}>▦ 表格</button>
          <button class="tb-btn txt" type="button" data-dcmd="image" title="插入图片（≤ 5 MB）"${ro ? ' disabled' : ''}>🖼 图片</button>
          <button class="tb-btn txt" type="button" data-dcmd="hr" title="插入分隔线"${ro ? ' disabled' : ''}>— 分隔线</button>
          <span class="tb-sp"></span>
          <span class="tb-tx" id="docCount"></span>
          <input type="file" id="docFile" accept="image/png,image/jpeg,image/gif,image/webp" hidden>
        </div>
        <div class="doc-scroll" id="docScroll">
          <div class="doc-paper">
            <input class="doc-title-input" id="oeDocTitle" maxlength="120" placeholder="请输入标题" value="${escAttr(model.title || '')}"${ro ? ' readonly' : ''}>
            <div class="doc-sub">保存为标准 Word 文档（.docx）· 可在 WPS 文字 / Microsoft Word 中继续编辑</div>
            <div id="docBlocks"></div>
            ${ro ? '' : '<button class="doc-add" id="docAdd" type="button">点击此处继续输入…</button>'}
          </div>
        </div>
      </div>`;
      const tb = root.querySelector('#docTb'), blocksEl = root.querySelector('#docBlocks'), titleInput = root.querySelector('#oeDocTitle');
      const scrollEl = root.querySelector('#docScroll'), countEl = root.querySelector('#docCount'), fileInput = root.querySelector('#docFile');

      function blockOf(id) { return model.blocks.find(b => b.id === id); }
      function findBlockEl(node) { const b = node && node.closest ? node.closest('.dblock') : null; return b && blocksEl.contains(b) ? b : null; }
      function editableOf(blockEl) { return blockEl ? blockEl.querySelector('.db-in') : null; }

      function renderBlocks(focusId, where) {
        const scrollTop = scrollEl ? scrollEl.scrollTop : 0;
        let num = 0, html = '';
        model.blocks.forEach((b, idx) => {
          if (b.type === 'numbered') num += 1; else num = 0;
          const common = `class="dblock" data-bid="${escAttr(b.id)}" data-btype="${escAttr(b.type)}"${b.level ? ` data-level="${b.level}"` : ''}`;
          const del = (!ro && model.blocks.length > 1) ? `<button class="db-rm" type="button" data-del="${escAttr(b.id)}" title="删除这个内容块">删除</button>` : '';
          if (isTextBlk(b.type)) {
            const ph = BLK_PH[b.type] || '输入内容';
            let mark = '';
            if (b.type === 'bullet') mark = '<span class="db-mark" contenteditable="false">•</span>';
            else if (b.type === 'numbered') mark = `<span class="db-mark" contenteditable="false">${num}.</span>`;
            const align = b.align ? ` style="text-align:${b.align}"` : '';
            html += `<div ${common}>${mark}<div class="db-in" contenteditable="${ro ? 'false' : 'true'}" data-ph="${escAttr(ph)}"${align}>${b.html || ''}</div>${b.type !== 'paragraph' ? del : ''}</div>`;
          } else if (b.type === 'table') {
            const rows = b.rows || [['', ''], ['', '']];
            let t = '';
            rows.forEach((row, ri) => {
              t += '<tr>' + row.map((cell, ci) => `<td contenteditable="${ro ? 'false' : 'true'}" data-r="${ri}" data-c="${ci}">${esc(cell)}</td>`).join('') + '</tr>';
            });
            html += `<div ${common}><div class="db-table-wrap" contenteditable="false">${ro ? '' : `<div class="dbt-acts"><button type="button" data-tact="row-add">＋行</button><button type="button" data-tact="col-add">＋列</button><button type="button" data-tact="row-del">－行</button><button type="button" data-tact="col-del">－列</button><button type="button" data-tact="del">删除表格</button></div>`}<table class="db-table">${t}</table></div></div>`;
          } else if (b.type === 'image') {
            html += `<div ${common}><div class="db-img-wrap"><img class="db-img" src="${escAttr(O.assetUrl(b.src))}" alt="文档图片" style="width:${Math.max(80, Math.min(760, Number(b.width) || 480))}px" draggable="false">${del}</div></div>`;
          } else if (b.type === 'divider') {
            html += `<div ${common}><hr class="db-hr">${del}</div>`;
          }
        });
        blocksEl.innerHTML = html;
        if (scrollEl) scrollEl.scrollTop = scrollTop;
        updateCount();
        if (focusId) {
          const be = blocksEl.querySelector(`.dblock[data-bid="${CSS.escape(focusId)}"]`);
          if (be) {
            const inEl = editableOf(be) || be.querySelector('td');
            if (inEl) putCaret(inEl, where || 'end');
          }
        }
      }
      function updateCount() {
        const txt = model.blocks.map(b => isTextBlk(b.type) ? (b.html || '').replace(/<[^>]+>/g, '') : (b.type === 'table' ? (b.rows || []).flat().join('') : '')).join('');
        if (countEl) countEl.textContent = txt.replace(/\s/g, '').length + ' 字';
      }
      function syncDom() {
        model.title = titleInput.value;
        model.blocks.forEach(b => {
          const be = blocksEl.querySelector(`.dblock[data-bid="${CSS.escape(b.id)}"]`); if (!be) return;
          if (isTextBlk(b.type)) { const inEl = editableOf(be); if (inEl) b.html = normInlineHtml(inEl); }
          else if (b.type === 'table') {
            const rows = [];
            be.querySelectorAll('tr').forEach(tr => { rows.push(Array.from(tr.querySelectorAll('td')).map(td => td.textContent.replace(/\n/g, ' '))); });
            if (rows.length) b.rows = rows;
          }
        });
      }
      function getModel() { syncDom(); return clone({ title: model.title, blocks: model.blocks }); }
      function setModel(m, opts) {
        model = clone(m || { title: '', blocks: [] });
        if (!Array.isArray(model.blocks) || !model.blocks.length) model.blocks = [{ id: nid('b'), type: 'paragraph', html: '' }];
        titleInput.value = model.title || '';
        if (!blockOf(activeBid)) activeBid = model.blocks[0].id;
        renderBlocks(null);
        if (!opts || !opts.afterSave) savedRange = null;
      }
      function curInEl() {
        const a = document.activeElement;
        if (a && blocksEl.contains(a) && (a.classList.contains('db-in') || a.tagName === 'TD')) return a;
        return null;
      }
      function restoreSel() {
        const be = blocksEl.querySelector(`.dblock[data-bid="${CSS.escape(activeBid)}"]`);
        const inEl = be ? (editableOf(be) || be.querySelector('td')) : null;
        if (!inEl) return null;
        inEl.focus();
        const sel = window.getSelection();
        if (savedRange && inEl.contains(savedRange.startContainer) && inEl.contains(savedRange.endContainer)) {
          sel.removeAllRanges(); sel.addRange(savedRange);
        } else putCaret(inEl, 'end');
        return inEl;
      }
      function exec(cmd, val) {
        if (ro) return;
        const inEl = restoreSel(); if (!inEl) return;
        if (inEl.tagName === 'TD' && ['bold', 'italic', 'underline', 'strikeThrough', 'foreColor'].includes(cmd)) { toast('表格单元格内暂只支持纯文字'); return; }
        document.execCommand('styleWithCSS', false, true);
        try { document.execCommand(cmd, false, val == null ? null : val); } catch (e) { /* ignore */ }
        savedRange = null;
        // 让输入事件/手动同步把变化写回模型
        if (inEl.classList.contains('db-in')) { const b = blockOf(activeBid); if (b) b.html = normInlineHtml(inEl); }
        O.afterChange();
      }

      /* ---- 结构操作 ---- */
      function activeIndex() { return Math.max(0, model.blocks.findIndex(b => b.id === activeBid)); }
      function insertAfterActive(block, focusWhere) {
        O.snap();
        const idx = activeIndex();
        model.blocks.splice(idx + 1, 0, block);
        activeBid = block.id;
        renderBlocks(block.id, focusWhere || 'end');
        O.afterChange();
      }
      function setBlockType(kind) {
        const b = blockOf(activeBid); if (!b || ro) return;
        if (!isTextBlk(b.type)) { toast('请先把光标放到文字段落里'); return; }
        O.snap();
        if (kind === 'paragraph') { b.type = 'paragraph'; delete b.level; }
        else if (kind === 'quote') { b.type = (b.type === 'quote') ? 'paragraph' : 'quote'; delete b.level; }
        else if (kind === 'bullet' || kind === 'numbered') { b.type = (b.type === kind) ? 'paragraph' : kind; delete b.level; }
        else if (kind === 'h1' || kind === 'h2' || kind === 'h3') { b.type = 'heading'; b.level = Number(kind.slice(1)); }
        renderBlocks(activeBid, 'end');
        O.afterChange();
      }
      function alignBlock(al) {
        const b = blockOf(activeBid); if (!b || ro || !isTextBlk(b.type) || b.type === 'quote') return;
        O.snap();
        if (al === 'left') delete b.align; else b.align = al;
        savedRange = null;
        renderBlocks(activeBid, 'end');
        O.afterChange();
      }
      function handleEnter(inEl, blockId, shift) {
        const b = blockOf(blockId); if (!b || ro) return;
        if (shift) { document.execCommand('insertLineBreak'); b.html = normInlineHtml(inEl); O.afterChange(); return; }
        O.snap(); // 先快照（此时模型还是拆分前的完整内容）
        const sel = window.getSelection(); if (!sel.rangeCount) return;
        const range = sel.getRangeAt(0); range.deleteContents();
        const after = range.cloneRange(); after.selectNodeContents(inEl); after.setStart(range.endContainer, range.endOffset);
        const frag = after.extractContents(); const tmp = document.createElement('div'); tmp.appendChild(frag);
        let right = normInlineHtml(tmp), left = normInlineHtml(inEl);
        if (tmp.textContent === '' && !tmp.querySelector('img')) right = '';
        b.html = left;
        const nextType = (b.type === 'bullet' || b.type === 'numbered') ? b.type : 'paragraph';
        const nb = { id: nid('b'), type: nextType, html: right };
        const idx = model.blocks.indexOf(b);
        model.blocks.splice(idx + 1, 0, nb);
        activeBid = nb.id;
        savedRange = null;
        renderBlocks(nb.id, 'start');
        O.afterChange();
      }
      function handleBackspaceStart(inEl, blockId) {
        if (ro) return;
        const idx = model.blocks.findIndex(b => b.id === blockId); if (idx < 0) return;
        const b = model.blocks[idx];
        if (b.type !== 'paragraph') {
          O.snap(); b.type = 'paragraph'; delete b.level; delete b.align;
          renderBlocks(b.id, 'start'); savedRange = null; O.afterChange(); return;
        }
        if ((inEl.textContent || '') !== '') {
          const prev = idx > 0 ? model.blocks[idx - 1] : null;
          if (prev && isTextBlk(prev.type)) {
            O.snap();
            prev.html = (prev.html || '') + (b.html || '');
            model.blocks.splice(idx, 1); activeBid = prev.id; savedRange = null;
            renderBlocks(prev.id, 'end'); O.afterChange();
          }
        } else {
          if (idx === 0) { O.snap(); b.html = ''; inEl.innerHTML = ''; return; }
          O.snap();
          model.blocks.splice(idx, 1);
          const prev = model.blocks[Math.max(0, idx - 1)];
          activeBid = prev.id; savedRange = null;
          renderBlocks(prev.id, isTextBlk(prev.type) ? 'end' : null); O.afterChange();
        }
      }
      /* ---- 表格操作 ---- */
      function tableBlockOf(td) { const be = findBlockEl(td); const b = be && blockOf(be.dataset.bid); return (b && b.type === 'table') ? { b, be } : null; }
      function focusCell(be, r, c) {
        const td = be.querySelector(`td[data-r="${r}"][data-c="${c}"]`); if (td) putCaret(td, 'end'); return td;
      }
      function moveCell(td, step) {
        const t = tableBlockOf(td); if (!t) return;
        const { b, be } = t; const r = Number(td.dataset.r), c = Number(td.dataset.c);
        const cols = b.rows[0].length, rows = b.rows.length;
        if (step === 1) {
          let nr = r, nc = c + 1;
          if (nc >= cols) { nc = 0; nr += 1; }
          if (nr >= rows) { O.snap(); b.rows.push(b.rows[0].map(() => '')); renderBlocks(null); const be2 = blocksEl.querySelector(`.dblock[data-bid="${CSS.escape(b.id)}"]`); focusCell(be2, nr, nc); O.afterChange(); return; }
          focusCell(be, nr, nc);
        } else {
          let nr = r, nc = c - 1;
          if (nc < 0) { nc = cols - 1; nr -= 1; }
          if (nr >= 0) focusCell(be, nr, nc);
        }
      }
      function moveCellRow(td, dir) {
        const t = tableBlockOf(td); if (!t) return;
        const { b, be } = t; const r = Number(td.dataset.r), c = Number(td.dataset.c);
        const nr = r + dir; if (nr < 0 || nr >= b.rows.length) return;
        focusCell(be, nr, c);
      }
      function tableAction(btn) {
        const wrap = btn.closest('.db-table-wrap'); const be = wrap.closest('.dblock'); const b = blockOf(be.dataset.bid); if (!b || b.type !== 'table' || ro) return;
        const act = btn.dataset.tact; const td = wrap.querySelector('td:focus') || wrap.querySelector('td');
        const cr = td ? Number(td.dataset.r) : 0, cc = td ? Number(td.dataset.c) : 0;
        if (act === 'del') { O.snap(); model.blocks = model.blocks.filter(x => x.id !== b.id); if (!model.blocks.length) model.blocks.push({ id: nid('b'), type: 'paragraph', html: '' }); activeBid = model.blocks[Math.min(activeIndex(), model.blocks.length - 1)].id; renderBlocks(activeBid, 'end'); O.afterChange(); return; }
        O.snap();
        const cols = b.rows[0].length;
        if (act === 'row-add') { b.rows.push(b.rows[0].map(() => '')); }
        else if (act === 'row-del') { if (b.rows.length <= 1) { toast('表格至少保留一行'); return; } b.rows.splice(cr, 1); }
        else if (act === 'col-add') { b.rows.forEach(r => r.push('')); }
        else if (act === 'col-del') { if (cols <= 1) { toast('表格至少保留一列'); return; } b.rows.forEach(r => r.splice(cc, 1)); }
        renderBlocks(null); O.afterChange();
      }

      /* ---- 事件绑定 ---- */
      blocksEl.addEventListener('focusin', e => {
        const t = e.target;
        if (t.classList && (t.classList.contains('db-in') || t.tagName === 'TD')) {
          const be = findBlockEl(t); if (be) activeBid = be.dataset.bid;
          if (!ro) O.snap();
        }
      });
      blocksEl.addEventListener('input', e => {
        const t = e.target;
        if (t.classList && t.classList.contains('db-in')) {
          const b = blockOf(findBlockEl(t).dataset.bid); if (b) b.html = normInlineHtml(t);
          updateCount(); O.afterChange();
        } else if (t.tagName === 'TD') {
          const t2 = tableBlockOf(t); if (t2) { const r = Number(t.dataset.r), c = Number(t.dataset.c); if (t2.b.rows[r]) t2.b.rows[r][c] = t.textContent.replace(/\n/g, ' '); }
          O.afterChange();
        }
      });
      blocksEl.addEventListener('paste', e => {
        const t = e.target; if (!t || (t.tagName !== 'TD' && !t.classList.contains('db-in')) || ro) return;
        e.preventDefault();
        let text = (e.clipboardData || window.clipboardData) ? (e.clipboardData || window.clipboardData).getData('text/plain') : '';
        text = String(text || '').replace(/\r/g, '');
        if (t.tagName === 'TD') text = text.replace(/\s*\n+\s*/g, ' ');
        document.execCommand('insertText', false, text);
      });
      blocksEl.addEventListener('click', e => {
        const del = e.target.closest('[data-del]'); if (del) {
          if (ro) return; const id = del.dataset.del; const idx = model.blocks.findIndex(b => b.id === id); if (idx < 0) return;
          O.snap(); model.blocks.splice(idx, 1);
          if (!model.blocks.length) model.blocks.push({ id: nid('b'), type: 'paragraph', html: '' });
          activeBid = model.blocks[Math.min(idx, model.blocks.length - 1)].id; savedRange = null;
          renderBlocks(activeBid, isTextBlk(blockOf(activeBid).type) ? 'end' : null); O.afterChange(); return;
        }
        const tact = e.target.closest('[data-tact]'); if (tact) { tableAction(tact); return; }
      });
      titleInput.addEventListener('input', () => { model.title = titleInput.value; O.afterChange(); O.setTitle(titleInput.value); });
      document.addEventListener('selectionchange', onSelChange);
      function onSelChange() {
        const sel = window.getSelection(); if (!sel || !sel.rangeCount) return;
        const r = sel.getRangeAt(0); if (!blocksEl.contains(r.startContainer)) return;
        const a = r.startContainer.nodeType === 1 ? r.startContainer : r.startContainer.parentElement;
        if (a && a.closest('td')) return;
        savedRange = r.cloneRange();
        const be = findBlockEl(a); if (be) activeBid = be.dataset.bid;
      }
      tb.addEventListener('mousedown', e => { if (!e.target.closest('input,select')) e.preventDefault(); });
      tb.addEventListener('click', e => {
        const b = e.target.closest('[data-dcmd]'); if (!b || ro) return;
        const c = b.dataset.dcmd;
        if (c === 'undo') { O.undo(); return; }
        if (c === 'redo') { O.redo(); return; }
        if (c === 'bold') { exec('bold'); return; }
        if (c === 'italic') { exec('italic'); return; }
        if (c === 'underline') { exec('underline'); return; }
        if (c === 'strike') { exec('strikeThrough'); return; }
        if (c === 'align-left') { alignBlock('left'); return; }
        if (c === 'align-center') { alignBlock('center'); return; }
        if (c === 'align-right') { alignBlock('right'); return; }
        if (c === 'bullet' || c === 'numbered' || c === 'quote') { setBlockType(c); return; }
        if (c === 'table') {
          const rows = [['列 1', '列 2', '列 3'], ['', '', ''], ['', '', '']];
          const blk = { id: nid('b'), type: 'table', rows, header: true };
          O.snap(); const idx = activeIndex(); model.blocks.splice(idx + 1, 0, blk); activeBid = blk.id; savedRange = null;
          renderBlocks(null); const be = blocksEl.querySelector(`.dblock[data-bid="${CSS.escape(blk.id)}"]`);
          if (be) { const td = be.querySelector('td[data-r="1"][data-c="0"]') || be.querySelector('td'); if (td) putCaret(td, 'end'); }
          O.afterChange(); return;
        }
        if (c === 'image') { fileInput.value = ''; fileInput.click(); return; }
        if (c === 'hr') { insertAfterActive({ id: nid('b'), type: 'divider' }, null); return; }
      });
      const styleSel = root.querySelector('#docStyle');
      styleSel.addEventListener('change', () => { if (ro) return; const v = styleSel.value; const b = blockOf(activeBid); if (b && !isTextBlk(b.type)) { styleSel.value = 'paragraph'; toast('请先把光标放到文字段落里'); return; } setBlockType(v); });
      root.querySelector('#docColor').addEventListener('change', e => { if (ro) return; exec('foreColor', e.target.value); });
      fileInput.addEventListener('change', () => {
        const f = fileInput.files && fileInput.files[0]; if (!f || ro) return;
        if (f.size > 5 * 1024 * 1024) { toast('图片不能超过 5 MB'); return; }
        const rd = new FileReader();
        rd.onload = () => {
          const blk = { id: nid('b'), type: 'image', src: String(rd.result || ''), width: 480 };
          insertAfterActive(blk, null); toast('已插入图片，保存后会写入 .docx 与 附件/assets/');
        };
        rd.readAsDataURL(f);
      });
      const addBtn = root.querySelector('#docAdd'); if (addBtn) addBtn.onclick = () => {
        if (ro) return; O.snap(); const blk = { id: nid('b'), type: 'paragraph', html: '' }; model.blocks.push(blk); activeBid = blk.id; savedRange = null; renderBlocks(blk.id, 'start'); O.afterChange();
      };

      function onKey(e) {
        const t = e.target || {};
        const mod = e.ctrlKey || e.metaKey, key = (e.key || '').toLowerCase();
        if (t === titleInput) return false;
        const inBlocks = blocksEl.contains(t);
        if (!inBlocks) {
          if (mod && (key === 'z' || key === 'y')) { if (key === 'y' || e.shiftKey) O.redo(); else O.undo(); return true; }
          return false;
        }
        if (mod && (key === 'z' || key === 'y')) { if (key === 'y' || e.shiftKey) O.redo(); else O.undo(); return true; }
        if (t.tagName === 'TD') {
          if (key === 'enter') { handleEnter(t, findBlockEl(t).dataset.bid, e.shiftKey); return true; }
          if (key === 'tab') { moveCell(t, e.shiftKey ? -1 : 1); return true; }
          if ((key === 'arrowup' || key === 'arrowdown') && !e.shiftKey) { moveCellRow(t, key === 'arrowup' ? -1 : 1); return true; }
          return false;
        }
        const be = findBlockEl(t); if (!be) return false;
        if (key === 'enter') { handleEnter(t, be.dataset.bid, e.shiftKey); return true; }
        if (key === 'backspace') {
          const b = blockOf(be.dataset.bid);
          if (b && isTextBlk(b.type) && caretAtStart(t)) { handleBackspaceStart(t, be.dataset.bid); return true; }
        }
        return false;
      }
      function onEscape() {
        const a = document.activeElement;
        if (a && blocksEl.contains(a)) { try { a.blur(); } catch (e) { /* ignore */ } return true; }
        return false;
      }
      function focus() { const be = blocksEl.querySelector('.dblock'); if (be) { const inEl = editableOf(be) || be.querySelector('td'); if (inEl) putCaret(inEl, 'end'); } }
      function beforeSave() { syncDom(); }
      function destroy() { document.removeEventListener('selectionchange', onSelChange); }

      renderBlocks(null);
      if (ro) { blocksEl.querySelectorAll('[contenteditable="true"]').forEach(x => x.setAttribute('contenteditable', 'false')); }
      return { getModel, setModel, focus, beforeSave, onKey, onEscape, destroy };
    }
  };
})();
