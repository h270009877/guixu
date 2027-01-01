/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 归墟 · 活知识系统 3.0
 * 全部推断与 AI 产物先进入待复核区；原文不改写，所有结构变化留账并可撤销。
 * 本文件是经典脚本（不是 ES module），由 index.html 在 app.js 之后加载。
 */
(function () {
  'use strict';
  if (window.GxMind) return;

  var M = {
    initialized: false,
    tab: 'today',
    overview: null,
    overviewSeq: 0,
    overviewError: '',
    today: { loaded: false, loading: false, error: '', candidates: [], runs: [], scanning: false, scanNote: '' },
    garden: { loaded: false, loading: false, error: '', items: [], total: 0, q: '', status: 'active', kind: '', seq: 0, limit: 60 },
    drawer: { seq: 0, loading: false, error: '', atomId: '', atom: null, busy: false, editOpen: false },
    review: { loaded: false, loading: false, error: '', items: [], decisions: [], scope: 'pending', kind: '', busy: '', seq: 0, focusCandidate: '', checked: {}, batchBusy: '' },
    ask: { loaded: false, loading: false, error: '', history: [], question: '', mode: 'local', result: null, busy: false, submitError: '', feedbackBusy: false, saveBusy: false, seq: 0, inputError: '' },
    thoughts: { loaded: false, loading: false, error: '', items: [], filter: 'all', open: new Set(), notes: {}, busy: '', dreaming: false, notice: '', noticeError: false, seq: 0 },
    orphans: { loaded: false, loading: false, error: '', data: null, seq: 0, busy: '' },
    auto: { loaded: false, loading: false, error: '', data: null, form: { id: '', name: '', time: '09:00', prompt: '' }, saving: false, formError: '', pollTimer: null, runBusy: false },
    guide: { busy: '', error: '' },
    settings: { loading: false, loaded: false, error: '', data: null, draft: null, saving: false, busy: '', saveError: '' }
  };

  var KIND_LABEL = { fact: '事实', claim: '观点', rule: '规则', principle: '原则', synthesis: '综合', user_note: '批注' };
  var STATUS_LABEL = { active: '活跃', orphaned: '失据', archived: '已归档', merged: '已合并', superseded: '已替代', pending: '待定', new: '待读', kept: '保留', rejected: '拒绝' };
  var CANDIDATE_KIND = { near_duplicate: '相近重复', archive_atom: '归档建议', tension: '张力提示', edit_atom: '纠错建议' };
  var RISK_LABEL = { low: '低风险', medium: '需留意', high: '高关注' };
  var THOUGHT_KIND = { synthesis: '综合', counterpoint: '反方视角', question: '问题', answer: '回答' };
  var THOUGHT_STATUS = { new: '待读', kept: '保留', rejected: '拒绝', archived: '归档' };
  var THOUGHT_FEEDBACK = [['resonates', '有共鸣'], ['interesting', '有意思'], ['disagree', '不同意'], ['unclear', '没看懂']];
  var ASK_FEEDBACK = [['helpful', '有帮助'], ['unhelpful', '不准确'], ['wrong', '答错了']];
  var TAB_DEFS = [['today', '今日', 'grid'], ['garden', '知识花园', 'book'], ['review', '待我定夺', 'check'], ['ask', '问问归墟', 'search'], ['thoughts', '思想卡', 'sparkle'], ['auto', '自动化', 'clock']];
  var REVIEW_KINDS = [['', '全部'], ['near_duplicate', '相近重复'], ['archive_atom', '归档建议'], ['tension', '张力提示'], ['edit_atom', '纠错建议']];
  var GARDEN_STATUS = [['active', '活跃'], ['orphaned', '失据'], ['archived', '已归档'], ['merged', '已合并'], ['all', '全部状态']];
  var PORTAL_FOCUS = null;
  var DIALOG = { resolve: null, prev: null, root: null };

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function H(v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function I(name, cls) {
    return '<svg class="ic' + (cls ? ' ' + cls : '') + '" aria-hidden="true"><use href="#i-' + name + '"></use></svg>';
  }
  function pad2(n) { return (n < 10 ? '0' : '') + n; }
  function fmt(ts) {
    if (!ts) return '';
    var d = new Date(ts);
    if (isNaN(d.getTime())) return String(ts);
    return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()) + ' ' + pad2(d.getHours()) + ':' + pad2(d.getMinutes());
  }
  function day(ts) { var s = fmt(ts); return s ? s.slice(5, 10) : ''; }
  function n(v) { var x = Number(v); return isFinite(x) ? x : 0; }
  function pct(v) { return Math.max(0, Math.min(100, Math.round(n(v) * 100))); }
  function notify(msg) { try { if (typeof window.toast === 'function') window.toast(String(msg)); } catch (e) { /* 无 toast 也不阻断 */ } }
  function errMsg(e) {
    if (!e) return '发生了未知错误';
    if (e.name === 'AbortError') return '请求超时：本地服务未响应';
    return e.message || String(e) || '请求失败';
  }
  function syncBody() {
    var p = document.getElementById('mxPortal');
    var d = document.getElementById('mxDialogRoot');
    document.body.classList.toggle('mx-overlay-open', !!((p && p.innerHTML.trim()) || (d && d.innerHTML.trim())));
  }
  function ensurePortals() {
    ['mxPortal', 'mxDialogRoot'].forEach(function (id) {
      if (!document.getElementById(id)) {
        var el = document.createElement('div');
        el.id = id;
        document.body.appendChild(el);
      }
    });
  }

  async function api(path, method, body, timeout) {
    var opt = { method: method || 'GET', headers: {} };
    if (body !== undefined && body !== null) {
      opt.headers['Content-Type'] = 'application/json';
      opt.body = JSON.stringify(body);
    }
    var ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
    var timer = null;
    if (ctrl) { opt.signal = ctrl.signal; timer = setTimeout(function () { ctrl.abort(); }, timeout || 15000); }
    try {
      var res = await fetch('/api/v1' + path, opt);
      var text = await res.text();
      var data = null;
      if (text) { try { data = JSON.parse(text); } catch (e) { data = text; } }
      if (!res.ok) {
        var msg = '';
        var code = '';
        if (data && typeof data === 'object') {
          var er = data.error;
          if (er) { msg = er.message || er.detail || ''; code = er.code || ''; }
          else if (typeof data.detail === 'string') msg = data.detail;
          else if (Array.isArray(data.detail)) msg = data.detail.map(function (x) { return x.msg || ''; }).join('；');
        }
        if (!msg) msg = '请求失败（HTTP ' + res.status + '）';
        var err = new Error(msg);
        err.code = code || ('HTTP_' + res.status);
        err.status = res.status;
        throw err;
      }
      return data;
    } catch (e) {
      if (e && (e.name === 'AbortError' || e.code === 20)) {
        var te = new Error('请求超时：本地服务未响应');
        te.code = 'TIMEOUT';
        throw te;
      }
      if (e && e.name === 'TypeError') {
        var ne = new Error('无法连接本地服务，请确认归墟仍在运行');
        ne.code = 'NETWORK';
        throw ne;
      }
      throw e;
    } finally { if (timer) clearTimeout(timer); }
  }

  // ------------------------------------------------------------------ 门户 / 对话框
  function showPortal(html, focusSel) {
    ensurePortals();
    var p = document.getElementById('mxPortal');
    if (!p.innerHTML.trim() && document.activeElement && document.activeElement !== document.body) {
      PORTAL_FOCUS = document.activeElement;
    }
    p.innerHTML = html;
    p.setAttribute('aria-hidden', 'false');
    syncBody();
    if (focusSel) {
      var target = $(focusSel, p);
      if (target && typeof target.focus === 'function') {
        try { target.focus({ preventScroll: true }); } catch (e) { target.focus(); }
      }
    }
  }
  function closePortal(restoreFocus) {
    var p = document.getElementById('mxPortal');
    if (!p) return;
    p.innerHTML = '';
    M.drawer.seq++;
    M.drawer.atom = null;
    M.drawer.atomId = '';
    var focus = PORTAL_FOCUS;
    PORTAL_FOCUS = null;
    syncBody();
    if (restoreFocus !== false && focus && focus.isConnected && typeof focus.focus === 'function') {
      try { focus.focus({ preventScroll: true }); } catch (e) { focus.focus(); }
    }
  }
  function finishDialog(result) {
    var root = DIALOG.root || document.getElementById('mxDialogRoot');
    var fn = DIALOG.resolve;
    var prev = DIALOG.prev;
    DIALOG.resolve = null;
    DIALOG.prev = null;
    if (root) root.innerHTML = '';
    syncBody();
    if (prev && prev.isConnected && typeof prev.focus === 'function') {
      try { prev.focus({ preventScroll: true }); } catch (e) { prev.focus(); }
    }
    if (fn) fn(result);
  }
  function closeDialog(result) {
    var root = document.getElementById('mxDialogRoot');
    if (!root || !root.innerHTML.trim()) return;
    finishDialog(result == null ? null : result);
  }
  function mxAsk(opts) {
    opts = opts || {};
    ensurePortals();
    if (DIALOG.resolve) finishDialog(null);
    var root = document.getElementById('mxDialogRoot');
    DIALOG.root = root;
    DIALOG.prev = document.activeElement && document.activeElement !== document.body ? document.activeElement : null;
    return new Promise(function (resolve) {
      DIALOG.resolve = resolve;
      var icon = opts.icon || (opts.danger ? 'warn' : 'sparkle');
      var confirmCls = opts.danger ? 'mx-btn mx-btn-rose' : 'mx-btn mx-btn-primary';
      root.innerHTML = '<div class="mx-dialog-layer" role="presentation">' +
        '<button type="button" class="mx-dialog-backdrop" aria-label="取消" data-mx-action="dialog-cancel"></button>' +
        '<div class="mx-dialog" role="dialog" aria-modal="true" aria-labelledby="mxDialogTitle">' +
        '<div class="mx-dialog-icon">' + I(icon) + '</div>' +
        '<h3 id="mxDialogTitle">' + H(opts.title || '确认操作？') + '</h3>' +
        '<div class="mx-dialog-body"><p>' + H(opts.text || '') + '</p>' +
        (opts.points && opts.points.length ? '<div class="mx-dialog-points">' + opts.points.map(function (x) { return '<span>' + I('check') + H(x) + '</span>'; }).join('') + '</div>' : '') +
        (opts.withReason ? '<div class="mx-dialog-field"><label for="mxDialogReason">' + H(opts.reasonLabel || '备注（可选）') + '</label><textarea id="mxDialogReason" class="mx-dialog-textarea" maxlength="300" placeholder="' + H(opts.reasonPlaceholder || '写一句理由，之后更容易回忆这次判断。') + '"></textarea></div>' : '') +
        '<div class="mx-dialog-error" id="mxDialogError" hidden></div></div>' +
        '<div class="mx-dialog-foot"><button type="button" class="mx-btn mx-btn-soft" data-mx-action="dialog-cancel">取消</button>' +
        '<button type="button" class="' + confirmCls + '" data-mx-action="dialog-confirm">' + I('check') + H(opts.confirmText || '确认') + '</button></div></div></div>';
      syncBody();
      setTimeout(function () {
        var ta = $('#mxDialogReason', root);
        var focusEl = ta || $('[data-mx-action="dialog-confirm"]', root);
        if (focusEl) focusEl.focus();
      }, 20);
    });
  }
  function confirmDialog() {
    var root = DIALOG.root || document.getElementById('mxDialogRoot');
    if (!root || !DIALOG.resolve) return;
    var ta = $('#mxDialogReason', root);
    finishDialog({ reason: ta ? ta.value.trim() : '' });
  }

  // ------------------------------------------------------------------ 小部件
  function statusPill(status) {
    var s = String(status || 'new');
    var cls = ['active', 'ok', 'kept', 'new', 'orphaned', 'running', 'dismissed', 'archived', 'merged', 'rejected', 'superseded', 'empty', 'error', 'blocked'].indexOf(s) >= 0 ? s : 'empty';
    var label = STATUS_LABEL[s] || { ok: '成功', running: '运行中', error: '失败', blocked: '已拦截', superseded: '已替代', empty: '—' }[s] || s;
    return '<span class="mx-status-pill mx-status-' + cls + '">' + H(label) + '</span>';
  }
  function kindPill(kind) {
    var k = KIND_LABEL[kind] ? kind : 'fact';
    return '<span class="mx-pill mx-kind-' + k + '">' + H(KIND_LABEL[k] || kind || '知识') + '</span>';
  }
  function badge(count) { return '<span class="mx-tab-badge' + (n(count) > 0 ? '' : ' is-zero') + '">' + n(count) + '</span>'; }
  function spinner(cls) { return '<span class="' + (cls || 'spinner') + '" aria-hidden="true"></span>'; }
  function errorPanel(message, action) {
    return '<div class="mx-error-panel"><div class="mx-empty-art">' + I('warn') + '</div><h3>这会儿没能读取到内容</h3><p>' + H(message || '请稍后再试。') + '</p><button type="button" class="mx-btn mx-btn-primary" data-mx-action="' + (action || 'retry-tab') + '">' + I('refresh') + '再试一次</button></div>';
  }
  function emptyState(icon, title, text, actions) {
    return '<div class="mx-empty"><div class="mx-empty-art">' + I(icon) + '</div><h3>' + H(title) + '</h3><p>' + H(text) + '</p>' + (actions ? '<div class="mx-empty-actions">' + actions + '</div>' : '') + '</div>';
  }
  function skeletonView() {
    return '<div class="mx-skeleton" aria-label="正在加载"><div class="mx-skel mx-skel-hero"></div><div class="mx-skel mx-skel-tools"></div><div class="mx-skel-grid"><div class="mx-skel mx-skel-card"></div><div class="mx-skel mx-skel-card"></div><div class="mx-skel mx-skel-card"></div><div class="mx-skel mx-skel-card"></div></div></div>';
  }
  function aiTone(ai) { ai = ai || {}; if (ai.is_mock) return 'mock'; if (ai.can_call) return 'ready'; return 'off'; }
  function aiLabel(ai) { var t = aiTone(ai); return t === 'ready' ? 'AI 就绪' : (t === 'mock' ? '演练模式' : '仅本地'); }
  function aiShortReason(ai) { ai = ai || {}; return (Array.isArray(ai.not_ready_reasons) && ai.not_ready_reasons.length) ? ai.not_ready_reasons[0] : '当前不可调用 AI'; }
  function tabCount(tab) {
    var c = M.overview && M.overview.counts ? M.overview.counts : null;
    if (!c) return null;
    if (tab === 'garden') return n(c.atoms_active);
    if (tab === 'review') return n(c.candidates_pending);
    if (tab === 'thoughts') return n(c.thoughts_new);
    return null;
  }

  // ------------------------------------------------------------------ 外壳
  function renderShell() {
    var wrap = $('#mindWrap');
    if (!wrap) return;
    wrap.innerHTML = '<div class="mx-page">' +
      '<button type="button" class="mx-mobile-back" data-mx-action="mobile-back" aria-label="返回归墟书库">' + I('book') + '<span>返回书库</span></button>' +
      '<header class="mx-head"><div class="mx-heading">' +
      '<div class="mx-kicker">' + I('mind', 'mx-leaf-mark') + '<span>LIVING KNOWLEDGE · 3.0</span></div>' +
      '<h1>让知识，自己生长</h1>' +
      '<p class="mx-head-desc">归墟让每一次资料变动都可被感知、整理与回溯；AI 只提出线索，你保留的知识才算数。</p>' +
      '</div><div class="mx-head-actions"><button type="button" class="mx-btn mx-btn-soft" id="mxRescan" data-mx-action="rescan">' + I('refresh') + '<span>扫描知识源</span></button></div></header>' +
      '<div class="mx-pulse" id="mxPulse" aria-live="polite"></div>' +
      '<nav class="mx-tabs" id="mxTabs" role="tablist" aria-label="活知识视图"></nav>' +
      '<div class="mx-view" id="mxView"></div>' +
      '<footer class="mx-foot">所有 AI 推断均为候选或思想卡，只有你保留才算数 · 本地 SQLite 账本 · 原文永不改写</footer>' +
      '</div>';
    syncScanButton();
  }
  function syncScanButton() {
    var btn = $('#mxRescan');
    if (!btn) return;
    btn.disabled = !!M.today.scanning;
    btn.innerHTML = (M.today.scanning ? spinner() : I('refresh')) + '<span>' + (M.today.scanning ? '正在扫描…' : '扫描知识源') + '</span>';
  }
  function renderPulse() {
    var el = document.getElementById('mxPulse');
    if (!el) return;
    var ov = M.overview;
    if (!ov) {
      el.innerHTML = '<div class="mx-pulse-item' + (M.overviewError ? ' mx-pulse-warn' : '') + '"><span class="mx-pulse-dot"></span><span>' + H(M.overviewError || '正在读取归墟…') + '</span></div>' +
        (M.overviewError ? '<button type="button" class="mx-link-btn" data-mx-action="reload-overview">重试</button>' : '') +
        '<span class="mx-pulse-spacer"></span><div class="mx-pulse-ai tone-off">' + I('sparkle') + '<span>状态读取中</span></div>';
      return;
    }
    var c = ov.counts || {}; var ai = ov.ai || {}; var tone = aiTone(ai);
    var html = '<div class="mx-pulse-item mx-pulse-live"><span class="mx-pulse-dot"></span><span>归墟在运行</span></div><span class="mx-pulse-sep"></span>' +
      '<div class="mx-pulse-item"><span>活跃原子 <b>' + n(c.atoms_active) + '</b></span></div>' +
      '<div class="mx-pulse-item"><span>来源 <b>' + n(c.sources_active) + '</b></span></div>' +
      '<div class="mx-pulse-item"><span>待复核 <b>' + n(c.candidates_pending) + '</b></span></div>' +
      '<span class="mx-pulse-spacer"></span>' +
      '<div class="mx-pulse-ai tone-' + tone + '">' + I(tone === 'off' ? 'lock' : 'sparkle') + '<span>' + H(aiLabel(ai)) + '</span></div>';
    if (M.overviewError) html += '<div class="mx-pulse-item mx-pulse-warn"><span>' + H(M.overviewError) + '</span></div>';
    el.innerHTML = html;
  }
  function renderTabs() {
    var el = document.getElementById('mxTabs');
    if (!el) return;
    el.innerHTML = TAB_DEFS.map(function (t) {
      var count = tabCount(t[0]);
      return '<button type="button" class="mx-tab' + (M.tab === t[0] ? ' on' : '') + '" role="tab" aria-selected="' + (M.tab === t[0] ? 'true' : 'false') + '" data-mx-action="switch-tab" data-tab="' + t[0] + '">' + I(t[2]) + '<span>' + H(t[1]) + '</span>' + (count == null ? '' : badge(count)) + '</button>';
    }).join('');
  }
  function renderView() {
    var v = document.getElementById('mxView');
    if (!v) return;
    if (M.tab === 'today') renderToday();
    else if (M.tab === 'garden') renderGarden();
    else if (M.tab === 'review') renderReview();
    else if (M.tab === 'ask') renderAsk();
    else if (M.tab === 'thoughts') renderThoughts();
    else if (M.tab === 'auto') renderAutomation();
  }
  async function loadOverview() {
    var my = ++M.overviewSeq;
    try {
      var d = await api('/mind/overview', 'GET', null, 15000);
      if (my !== M.overviewSeq) return;
      M.overview = d; M.overviewError = '';
    } catch (e) {
      if (my !== M.overviewSeq) return;
      M.overviewError = errMsg(e);
    }
    if (M.initialized) {
      renderPulse(); renderTabs();
      if (M.tab === 'today' && M.today.loaded) renderToday();
    }
  }
  async function switchTab(tab) {
    if (!TAB_DEFS.some(function (t) { return t[0] === tab; })) return;
    if (M.tab === tab) { await loadTab(tab); return; }
    if (M.tab === 'auto' && tab !== 'auto') stopAutoPoll();
    M.tab = tab;
    var p = document.getElementById('mxPortal');
    if (p && p.innerHTML.trim()) closePortal(false);
    renderTabs();
    renderView();
    await loadTab(tab);
  }
  async function loadTab(tab) {
    if (tab === 'today') await loadToday();
    else if (tab === 'garden') await loadOverview().then(function () { return loadGarden(false); });
    else if (tab === 'review') await loadReview();
    else if (tab === 'ask') await loadOverview().then(function () { return loadAsk(); });
    else if (tab === 'thoughts') await loadOverview().then(function () { return loadThoughts(); });
    else if (tab === 'auto') await loadAutomation();
  }
  async function retryCurrent() {
    M.overviewError = '';
    await loadTab(M.tab);
  }

  // ------------------------------------------------------------------ 今日
  async function loadToday() {
    var s = M.today;
    if (s.loading) return;
    s.loading = true; s.error = '';
    if (!s.loaded && M.tab === 'today') renderToday();
    try {
      var pair = await Promise.all([
        api('/mind/overview', 'GET', null, 15000),
        api('/mind/candidates?status=pending&limit=3', 'GET', null, 15000),
        api('/mind/runs?limit=8', 'GET', null, 15000)
      ]);
      M.overview = pair[0]; M.overviewError = '';
      s.candidates = Array.isArray(pair[1]) ? pair[1] : [];
      s.runs = Array.isArray(pair[2]) ? pair[2] : [];
      s.loaded = true;
      renderPulse(); renderTabs();
    } catch (e) {
      s.error = errMsg(e);
    } finally {
      s.loading = false;
      if (M.tab === 'today') renderToday();
      syncScanButton();
    }
  }
  async function doScan() {
    if (M.today.scanning) { notify('上一轮扫描还未结束，请稍候'); return; }
    M.today.scanning = true; M.today.scanNote = '';
    syncScanButton(); if (M.tab === 'today') renderToday();
    try {
      var r = await api('/mind/scan', 'POST', {}, 120000);
      var errs = Array.isArray(r.errors) ? r.errors : [];
      var msg = '扫描完成：新增 ' + n(r.new) + ' · 更新 ' + n(r.updated) + ' · 新原子 ' + n(r.atoms_added) + ' · 新候选 ' + n(r.candidates);
      if (errs.length) msg += '（' + errs.length + ' 条未完全处理，旧水位已保留，稍后自动重试）';
      M.today.scanNote = msg;
      notify(msg);
      await loadOverview();
      await loadTab(M.tab);
    } catch (e) {
      var em = errMsg(e);
      M.today.scanNote = em;
      notify('扫描未完成：' + em);
    } finally {
      M.today.scanning = false;
      syncScanButton();
      if (M.tab === 'today') renderToday();
    }
  }
  function runSentence(r) {
    r = r || {};
    var st = r.kind === 'scan' ? r.stats || {} : (r.stats || {});
    var k = r.kind || '';
    var title = '', body = '';
    if (k === 'scan') {
      title = r.status === 'error' ? '扫描未完成' : '扫描完成';
      body = r.error || ('新增 ' + n(st.new) + ' · 更新 ' + n(st.updated) + ' · 未变 ' + n(st.unchanged) + ' · 新原子 ' + n(st.atoms_added) + ' · 候选 ' + n(st.candidates));
    } else if (k === 'dream') {
      title = r.status === 'error' ? '夜读未完成' : 'AI 夜读完成';
      body = r.error || ('生成 ' + n(st.created) + ' 张思想卡' + (n(st.rejected) ? ' · 过滤 ' + n(st.rejected) : '') + (n(st.tokens) ? ' · ' + n(st.tokens) + ' tokens' : ''));
    } else if (k === 'ask') {
      title = r.status === 'error' ? '一次提问未完成' : '一次提问';
      body = r.error || (n(st.tokens) ? '推理消耗 ' + n(st.tokens) + ' tokens' : '本地检索或规则回答');
    } else {
      title = k ? ('运行 · ' + k) : '运行记录';
      body = r.error || '';
    }
    return { title: title, body: body, icon: k === 'scan' ? 'refresh' : (k === 'dream' ? 'sparkle' : (k === 'ask' ? 'search' : 'info')), cls: 'is-' + (k || 'other') + (r.status === 'error' ? ' is-error' : '') };
  }
  // ---- v0.30 项6：首次进入的三步开启引导（同意云端推理 → 设每日预算 → 试跑夜读） ----
  function guideStateOf(ov, c, ai) {
    ai = ai || {}; c = c || {};
    var consent = !!(ai.enabled && ai.allow_cloud);
    var budgetOk = n(ai.daily_budget) > 0;
    var tried = (n(c.thoughts_new) + n(c.thoughts_kept)) > 0;
    return { consent: consent, budget: budgetOk, tried: tried, count: (consent ? 1 : 0) + (budgetOk ? 1 : 0) + (tried ? 1 : 0) };
  }
  function renderGuide(ov, c, ai) {
    if (!ov || ov.guide_done) return '';
    ai = ai || {}; var g = M.guide || {}; var busy = g.busy || '';
    var st = guideStateOf(ov, c, ai);
    var doneCls = function (ok) { return 'mx-guide-step' + (ok ? ' is-done' : ''); };
    var doneTag = '<span class="mx-guide-state is-done">' + I('check') + '已完成</span>';
    var aiIdle = (Array.isArray(ai.not_ready_reasons) && ai.not_ready_reasons.length) ? ai.not_ready_reasons.join('；') : '';
    var step1 = st.consent ? doneTag :
      '<button type="button" class="mx-btn mx-btn-primary mx-btn-sm" data-mx-action="guide-consent"' + (busy ? ' disabled' : '') + '>' + (busy === 'consent' ? spinner() + '开启中…' : I('shield') + '同意并开启') + '</button>' +
      '<button type="button" class="mx-link-btn" data-mx-action="open-settings">去设置里逐项检查</button>';
    var step2 = '<span class="mx-unit mx-guide-budget"><input class="mx-input mx-input-sm" id="mxGuideBudget" type="number" min="0" max="10000000" step="1000" inputmode="numeric" value="' + H(n(ai.daily_budget) || 80000) + '" aria-label="每日 AI 预算（tokens）">tokens</span>' +
      '<button type="button" class="mx-btn mx-btn-soft mx-btn-sm" data-mx-action="guide-budget"' + (busy ? ' disabled' : '') + '>' + (busy === 'budget' ? spinner() + '保存中…' : I('check') + '保存预算') + '</button>' +
      (st.budget ? '<small class="mx-guide-note">当前每日上限 ' + n(ai.daily_budget) + ' tokens，今日已用 ' + n(ai.used_today) + '</small>' : '<small class="mx-guide-note is-warn">0 会阻止所有云端调用，建议至少 50,000</small>');
    var step3 = st.tried
      ? '<span class="mx-guide-state is-done">' + I('check') + '已有 ' + (n(c.thoughts_new) + n(c.thoughts_kept)) + ' 张思想卡</span><button type="button" class="mx-link-btn" data-mx-action="switch-tab" data-tab="thoughts">去读一读 ' + I('chevron-right') + '</button>'
      : (ai.can_call
        ? '<button type="button" class="mx-btn mx-btn-soft mx-btn-sm" data-mx-action="guide-dream"' + (busy ? ' disabled' : '') + '>' + (busy === 'dream' ? spinner() + '夜读中，可能需要一点时间…' : I('sparkle') + '试跑一次夜读') + '</button>'
        : '<span class="mx-guide-state">' + I('lock') + '先完成第 1 步：同意云端推理</span>');
    var reasonsLine = (!ai.can_call && aiIdle) ? '<div class="mx-guide-reasons">' + I('info') + '<span>当前还不能调用 AI：' + H(aiIdle) + '</span></div>' : '';
    return '<section class="mx-guide-card" id="mxGuideCard" aria-label="首次开启引导">' +
      '<div class="mx-guide-head"><div><div class="mx-eyebrow">GET STARTED · 三步开启 AI 共读</div><h3>让归墟不只是存资料，还能帮你读与想</h3><p>不开启也能用本地扫描、检索与整理；完成这三步后，公开原子才可以交给 AI 回答问题、夜里想问题。敏感资料始终不会出网。</p></div>' +
      '<span class="mx-guide-progress">已完成 <b>' + st.count + '</b> / 3</span></div>' +
      '<div class="mx-guide-steps">' +
      '<div class="' + doneCls(st.consent) + '"><span class="mx-step-no">1</span><div class="mx-guide-step-body"><b>同意云端推理</b><p>开启「AI 总授权」与「允许公开原文出站」，只发送选中的公开原子片段。</p><div class="mx-guide-step-act">' + step1 + '</div></div></div>' +
      '<div class="' + doneCls(st.budget) + '"><span class="mx-step-no">2</span><div class="mx-guide-step-body"><b>设一个每日预算</b><p>每次调用前核对额度，用完后今天自动停止云端调用；本地功能不受影响。</p><div class="mx-guide-step-act">' + step2 + '</div></div></div>' +
      '<div class="' + doneCls(st.tried) + '"><span class="mx-step-no">3</span><div class="mx-guide-step-body"><b>试跑一次夜读</b><p>让 AI 在公开原子之间提出联想、反方视角或好问题；产物只进「思想卡 · 待读」。</p><div class="mx-guide-step-act">' + step3 + '</div></div></div>' +
      '</div>' + reasonsLine +
      (g.error ? '<div class="mx-form-error" role="alert">' + H(g.error) + '</div>' : '') +
      '<div class="mx-guide-foot"><small>' + I('shield') + '任何时候都可以在设置里收回授权</small><span class="mx-spacer"></span>' +
      '<button type="button" class="mx-btn mx-btn-quiet mx-btn-sm" data-mx-action="guide-skip"' + (busy ? ' disabled' : '') + '>跳过引导</button>' +
      '<button type="button" class="mx-btn mx-btn-soft mx-btn-sm" data-mx-action="guide-done"' + (busy ? ' disabled' : '') + '>' + I('check') + (st.count >= 3 ? '完成并收起' : '收起引导') + '</button></div></section>';
  }
  function renderToday() {
    var v = document.getElementById('mxView'); if (!v) return;
    var s = M.today;
    if (!s.loaded) { v.innerHTML = s.error ? errorPanel(s.error) : skeletonView(); return; }
    var ov = M.overview || {}; var c = ov.counts || {}; var ai = ov.ai || {}; var tone = aiTone(ai);
    var scanned = !!ov.last_scan; var hasAtoms = n(c.atoms_active) > 0;
    var title, body;
    if (!scanned) {
      title = '先让归墟，读一遍你的资料库';
      body = '活知识不会凭空出现。先扫描一次：归墟会从已有资料里抽取可引用的原子，把重复、冲突和线索放进待复核区。';
    } else if (!hasAtoms) {
      title = '资料已读到，但还没长出知识';
      body = '当前还没有活跃原子。可以先补充资料，或扫描后看看纠错建议与归档候选。';
    } else {
      title = '你的知识，正在悄悄生长';
      body = '归墟正在照看 <b>' + n(c.sources_active) + '</b> 个资料源和 <b>' + n(c.atoms_active) + '</b> 个活跃原子。重复与张力不会悄悄被改掉，而是等你定夺。';
    }
    var heroActions = '<button type="button" class="mx-btn mx-btn-light" data-mx-action="rescan"' + (s.scanning ? ' disabled' : '') + '>' + (s.scanning ? spinner() + '扫描中…' : I('refresh') + '扫描知识源') + '</button>' +
      (n(c.candidates_pending) > 0 ? '<button type="button" class="mx-btn mx-btn-soft" data-mx-action="switch-tab" data-tab="review">' + I('check') + '去复核 ' + n(c.candidates_pending) + ' 条</button>' : '');
    var steps = '';
    if (!scanned || !hasAtoms) {
      steps = '<div class="mx-start-steps">' +
        '<div class="mx-start-step ' + (scanned ? 'is-done' : 'is-current') + '"><span class="mx-step-no">1</span><div><b>让归墟扫描资料</b><p>只读取你已经在归墟中的内容，重复扫描不会重复入库。</p><button type="button" class="mx-link-btn" data-mx-action="rescan">扫描一次 ' + I('chevron-right') + '</button></div></div>' +
        '<div class="mx-start-step"><span class="mx-step-no">2</span><div><b>复核第一张候选</b><p>合并、归档与纠错都必须由你确认；你的决定会被记录。</p><button type="button" class="mx-link-btn" data-mx-action="switch-tab" data-tab="review">去待我定夺 ' + I('chevron-right') + '</button></div></div>' +
        '<div class="mx-start-step ' + (ai.can_call ? 'is-done' : '') + '"><span class="mx-step-no">3</span><div><b>决定是否让 AI 参与</b><p>默认只用本地规则。只有你明确授权后，公开原子才会进入云端推理。</p><button type="button" class="mx-link-btn" data-mx-action="open-settings">检查 AI 授权 ' + I('chevron-right') + '</button></div></div>' +
        '</div>';
    }
    var hero = '<section class="mx-hero"><div class="mx-hero-copy"><div class="mx-eyebrow">' + (scanned ? 'TODAY · 今天的知识现场' : 'START HERE · 从一次扫描开始') + '</div><h2>' + title + '</h2><p>' + body + '</p><div class="mx-hero-actions">' + heroActions + '</div></div>' +
      '<div class="mx-hero-art" aria-hidden="true"><svg viewBox="0 0 340 250" fill="none">' +
      '<circle class="mx-hero-orb" cx="238" cy="116" r="78" fill="url(#mxOrb)" opacity=".88"/>' +
      '<circle cx="238" cy="116" r="110" stroke="rgba(234,208,159,.25)" stroke-width="1"/><circle cx="238" cy="116" r="142" stroke="rgba(234,208,159,.14)" stroke-width="1"/>' +
      '<path d="M238 196V112" stroke="#D6B77F" stroke-width="2.4" stroke-linecap="round"/>' +
      '<path class="mx-hero-leaf" d="M238 150C195 153 164 126 154 86C197 84 230 108 238 150Z" fill="#B8C4A2" opacity=".93"/>' +
      '<path class="mx-hero-leaf l2" d="M238 124C261 89 300 74 332 82C317 110 286 132 238 124Z" fill="#E4C68D" opacity=".92"/>' +
      '<path class="mx-hero-leaf l3" d="M238 94C212 66 214 33 230 12C254 35 265 66 238 94Z" fill="#91AD9C" opacity=".9"/>' +
      '<path d="M238 160C213 132 205 110 204 103M238 127C265 104 286 94 303 89M238 100C235 71 232 53 232 32" stroke="rgba(38,70,56,.5)" stroke-width="1.4" stroke-linecap="round"/>' +
      '<defs><radialGradient id="mxOrb" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(215 82) rotate(52) scale(105)"><stop stop-color="#F3D9A3" stop-opacity=".92"/><stop offset="1" stop-color="#9FB99E" stop-opacity=".22"/></radialGradient></defs>' +
      '</svg><div class="mx-art-caption"><span>原文不改写</span><i></i><span>证据可回溯</span></div></div></section>' + steps;

    var queueTitle = n(c.candidates_pending) > 0 ? '等你定夺' : '待复核区很安静';
    var queueSub = n(c.candidates_pending) > 0 ? '先看最有把握的 ' + s.candidates.length + ' 条；其余留到你有空。' : '没有悬而未决的建议。新线索会出现在这里，不会擅自改写知识。';
    var queue = '';
    if (s.candidates.length) {
      queue = s.candidates.map(function (cand) {
        var rk = cand.risk === 'high' ? 'high' : (cand.risk === 'medium' ? 'medium' : 'low');
        return '<article class="mx-wait-card mx-rc-' + H(cand.kind || '') + '"><div class="mx-wait-top"><span class="mx-pill mx-pill-ghost">' + H(CANDIDATE_KIND[cand.kind] || cand.kind || '候选') + '</span><span class="mx-risk-' + rk + '">' + H(RISK_LABEL[rk]) + '</span></div>' +
          '<h3>' + H(cand.title || '一条待复核线索') + '</h3><p>' + H(cand.summary || '') + '</p>' +
          '<div class="mx-wait-foot"><span class="mx-wait-meta">' + H(fmt(cand.created_at)) + ' · 置信 ' + pct(cand.confidence) + '%</span><button type="button" class="mx-link-btn" data-mx-action="review-candidate" data-candidate-id="' + H(cand.id || '') + '">查看证据并定夺 ' + I('chevron-right') + '</button></div></article>';
      }).join('');
    } else {
      queue = '<div class="mx-queue-empty"><div class="mx-mini-art">' + I('check') + '</div><h3>' + (scanned ? '这一步已经整理妥当' : '扫描之后，线索会在这里等你') + '</h3><p>' + (scanned ? '有新候选时，归墟只会提醒你复核，不会自动合并或改写。' : '先让归墟扫描一遍资料，再把有分歧的地方交给你判断。') + '</p><div class="mx-queue-actions"><button type="button" class="mx-btn mx-btn-soft mx-btn-sm" data-mx-action="rescan">' + I('refresh') + (scanned ? '再扫描一次' : '扫描知识源') + '</button><button type="button" class="mx-btn mx-btn-soft mx-btn-sm" data-mx-action="switch-tab" data-tab="review">' + I('check') + '查看复盘时间线</button></div></div>';
    }
    var mainPanel = '<div class="mx-today-main"><section class="mx-panel mx-queue-panel"><div class="mx-section-head"><div><h2 class="mx-section-title">' + queueTitle + '</h2><p class="mx-section-sub">' + queueSub + '</p></div><button type="button" class="mx-link-btn" data-mx-action="switch-tab" data-tab="review">全部待复核 ' + I('chevron-right') + '</button></div>' +
      (s.scanNote ? '<div class="mx-banner"><span>' + I('info') + H(s.scanNote) + '</span></div>' : '') + queue + '</section></div>';

    var aiHeadline = tone === 'ready' ? 'AI 已就绪，问题可以被认真对待。' : (tone === 'mock' ? '正在演练，不会发出任何请求。' : '现在安静地，本地生长。');
    var aiBody = tone === 'ready' ? (ai.provider || '已配置的 AI') + ' 只读取公开原子来作答；回答会标明出处与消耗。你可以随时关闭授权。' : (tone === 'mock' ? '当前是 mock 演练提供方，只产生固定示例文本，不访问网络。授权与预算规则仍会被完整演练。' : 'AI 尚未就绪。规则扫描、本地检索和你的标记照常可用；需要 AI 时再去明确授权。');
    var budget = n(ai.daily_budget); var used = n(ai.used_today); var ratio = budget > 0 ? Math.min(100, Math.round(used / budget * 100)) : (used > 0 ? 100 : 0);
    var lastRun = fmt(ov.last_scan) || '尚未扫描';
    var vitalTone = tone;
    var vital = '<div class="mx-today-side"><section class="mx-panel mx-vital"><div class="mx-vital-head"><div class="mx-eyebrow">VITAL SIGNS · 知识体征</div><span class="mx-state-pill ' + vitalTone + '">' + H(aiLabel(ai)) + '</span></div><h3>' + aiHeadline + '</h3><p>' + aiBody + '</p>' +
      '<div class="mx-vital-list"><div class="mx-vital-row"><span>活跃原子</span><b>' + n(c.atoms_active) + ' 条</b></div><div class="mx-vital-row"><span>待你复核</span><b>' + n(c.candidates_pending) + ' 条</b></div><div class="mx-vital-row"><span>待读思想卡</span><b>' + n(c.thoughts_new) + ' 张</b></div><div class="mx-vital-row"><span>上次扫描</span><b>' + H(lastRun) + '</b></div></div>' +
      '<div class="mx-budget-label"><span>今日 AI 预算</span><span>' + used + ' / ' + budget + ' tokens</span></div><div class="mx-meter" aria-hidden="true"><i style="width:' + ratio + '%"></i></div>' +
      '<div class="mx-vital-foot"><span class="mx-trustline">' + I('shield') + '敏感原文永不外发</span><button type="button" class="mx-link-btn" data-mx-action="open-settings">' + I('settings') + '调整</button></div></section>' +
      '<div class="mx-invite"><small>' + I('sparkle') + ' 另一间安静的功课房</small><p>' + (n(c.thoughts_new) > 0 ? '有 ' + n(c.thoughts_new) + ' 张思想卡等你读。它们是问题与线索，不是写死的答案。' : '白天收集线索，夜里把读过的再想一遍。AI 的想法先放进待读，不直接写进知识。') + '</p><button type="button" class="mx-btn mx-btn-primary mx-btn-sm" data-mx-action="switch-tab" data-tab="thoughts">' + (n(c.thoughts_new) > 0 ? '去读一读' : '看看思想卡') + I('chevron-right') + '</button></div></div>';

    var timeline = '';
    if (s.runs.length) {
      timeline = s.runs.map(function (r) { var x = runSentence(r); return '<div class="mx-run ' + x.cls + '"><div class="mx-run-icon">' + I(x.icon) + '</div><div class="mx-run-body"><b>' + H(x.title) + '</b><p>' + H(x.body) + '</p></div><span class="mx-run-time">' + H(fmt(r.started_at)) + '</span></div>'; }).join('');
    } else timeline = '<div class="mx-timeline-empty">还没有运行记录。扫描、提问和 AI 夜读的足迹都会留在这条时间线上。</div>';
    v.innerHTML = renderGuide(ov, c, ai) + hero + '<div class="mx-today-grid">' + mainPanel + vital + '</div>' +
      '<section class="mx-panel mx-timeline"><div class="mx-section-head"><div><h2 class="mx-section-title">最近的足迹</h2><p class="mx-section-sub">只记录运行结果，不改写原文；失败会如实标出。</p></div></div><div class="mx-timeline-list">' + timeline + '</div></section>';
  }

  // ---- v0.30 项6：引导动作 ----
  async function refreshAfterChange(alsoToday) {
    await loadOverview();
    if (alsoToday && M.tab === 'today') { M.today.loaded = true; renderToday(); }
  }
  async function guideConsent() {
    var g = M.guide; if (g.busy) return;
    var ans = await mxAsk({ title: '同意把公开原子交给云端 AI？', text: '开启「AI 总授权」与「允许公开原文出站」后，归墟才会在问答或夜读时把选中的公开原子片段发送给你配置的 AI 服务。受保护、敏感或非公开资料始终拦截，不会出网。', points: ['单次只发送检索命中的少量公开原子', '受每日预算限制，用完后今日自动停止', '随时可在设置里收回授权'], confirmText: '同意并开启', icon: 'shield' });
    if (!ans) return;
    g.busy = 'consent'; g.error = ''; renderToday();
    try {
      await api('/mind/consent', 'POST', { enabled: true, allow_cloud: true, allow_dream: true }, 20000);
      g.busy = ''; notify('已同意云端推理；只有公开原子会出网');
    } catch (e) { g.busy = ''; g.error = '授权未完成：' + errMsg(e); notify(g.error); }
    await refreshAfterChange(true);
  }
  async function guideBudget() {
    var g = M.guide; if (g.busy) return;
    var el = document.getElementById('mxGuideBudget');
    var txt = el ? String(el.value || '').trim() : '';
    if (!/^\d+$/.test(txt) || Number(txt) > 10000000) {
      g.error = '每日预算请填写 0 到 10,000,000 之间的整数（单位：tokens）。'; renderToday();
      var bad = document.getElementById('mxGuideBudget'); if (bad) bad.focus();
      return;
    }
    g.busy = 'budget'; g.error = ''; renderToday();
    try {
      await api('/mind/settings', 'PATCH', { daily_budget: Number(txt) }, 20000);
      g.busy = ''; notify('每日预算已设为 ' + Number(txt) + ' tokens');
    } catch (e) { g.busy = ''; g.error = '预算未保存：' + errMsg(e); notify(g.error); }
    await refreshAfterChange(true);
  }
  async function guideDream() {
    var g = M.guide; if (g.busy) return;
    g.busy = 'dream'; g.error = ''; renderToday();
    try {
      var res = await api('/mind/thoughts/dream', 'POST', {}, 240000);
      g.busy = '';
      var created = n(res && res.created);
      notify(created ? ('夜读带回了 ' + created + ' 条思想，已放进「思想卡 · 待读」') : ((res && res.message) || '这次夜读没有生成思想，可以补充公开资料后再试'));
    } catch (e) { g.busy = ''; g.error = '夜读未完成：' + errMsg(e); notify(g.error); }
    await refreshAfterChange(true);
  }
  async function setGuideDone(done) {
    var g = M.guide; if (g.busy) return;
    g.busy = done === false ? 'reopen' : 'done';
    try {
      await api('/mind/guide', 'POST', { done: done !== false }, 15000);
      g.busy = '';
      notify(done === false ? '已重新显示首次开启引导（回到「今日」查看）' : '已收起首次引导，需要时可在设置里重新打开');
    } catch (e) { g.busy = ''; notify('操作未完成：' + errMsg(e)); }
    await refreshAfterChange(true);
  }

  // ------------------------------------------------------------------ 知识花园
  function gardenQuery() {
    var s = M.garden;
    return 'q=' + encodeURIComponent(s.q || '') + '&status=' + encodeURIComponent(s.status || 'active') + '&kind=' + encodeURIComponent(s.kind || '');
  }
  async function loadGarden(append) {
    var s = M.garden;
    var seq = ++s.seq;
    var offset = append ? s.items.length : 0;
    s.loading = true; s.error = '';
    if (!append) { s.loaded = false; s.items = []; s.total = 0; }
    if (s.status === 'orphaned') loadOrphans();
    if (M.tab === 'garden') renderGarden();
    try {
      var d = await api('/mind/atoms?' + gardenQuery() + '&limit=' + s.limit + '&offset=' + offset, 'GET', null, 20000);
      if (seq !== s.seq) return;
      var items = Array.isArray(d && d.items) ? d.items : [];
      s.items = append ? s.items.concat(items) : items;
      s.total = n(d && d.total);
      s.loaded = true;
    } catch (e) {
      if (seq !== s.seq) return;
      s.error = errMsg(e);
      if (!append) s.loaded = false;
    } finally {
      if (seq === s.seq) {
        s.loading = false;
        if (M.tab === 'garden') renderGarden();
      }
    }
  }
  function setGardenFilter(patch) {
    var s = M.garden;
    if (patch.q !== undefined) s.q = patch.q;
    if (patch.status !== undefined) s.status = patch.status;
    if (patch.kind !== undefined) s.kind = patch.kind;
    loadGarden(false);
  }
  function gardenSkeleton() {
    return '<div class="mx-skeleton"><div class="mx-skel mx-skel-tools"></div><div class="mx-skel-grid"><div class="mx-skel mx-skel-card"></div><div class="mx-skel mx-skel-card"></div><div class="mx-skel mx-skel-card"></div><div class="mx-skel mx-skel-card"></div><div class="mx-skel mx-skel-card"></div><div class="mx-skel mx-skel-card"></div></div></div>';
  }
  function renderGarden() {
    var v = document.getElementById('mxView'); if (!v) return;
    var s = M.garden;
    if (!s.loaded) { v.innerHTML = s.error ? errorPanel(s.error) : gardenSkeleton(); return; }
    var intro = '<div class="mx-tab-intro"><div><div class="mx-eyebrow">KNOWLEDGE GARDEN · 可引用的知识</div><h2>每一颗，都是可以被引用的原子</h2><p>原子是原文里最小的可用知识；点开任意一张卡，都能回到它的原句与出处。整理元数据不会改写原文。</p></div><div class="mx-count-stamp"><b>' + s.total + '</b><span>' + (s.q || s.kind || s.status !== 'active' ? '条筛选结果' : '个活跃原子') + '</span></div></div>';
    var tools = '<form class="mx-garden-tools" data-mx-form="garden-search" role="search"><div class="mx-search-box">' + I('search') +
      '<input class="mx-search-input" id="mxGardenQ" type="search" placeholder="搜索原子、主题或一个短语…" maxlength="100" value="' + H(s.q) + '" aria-label="搜索原子">' +
      '<button type="button" class="mx-search-clear" data-mx-action="clear-garden-search" aria-label="清空搜索">' + I('close') + '</button></div>' +
      '<select class="mx-select" id="mxGardenStatus" aria-label="按原子状态筛选">' + GARDEN_STATUS.map(function (o) { return '<option value="' + o[0] + '"' + (s.status === o[0] ? ' selected' : '') + '>' + o[1] + '</option>'; }).join('') + '</select>' +
      '<button type="submit" class="mx-btn mx-btn-soft">' + I('search') + '查找</button></form>';
    var chips = '<div class="mx-chips" aria-label="按原子类型筛选"><button type="button" class="mx-chip' + (s.kind === '' ? ' on' : '') + '" data-mx-action="garden-kind" data-kind="">全部类型</button>' +
      Object.keys(KIND_LABEL).map(function (k) { return '<button type="button" class="mx-chip' + (s.kind === k ? ' on' : '') + '" data-mx-action="garden-kind" data-kind="' + k + '">' + KIND_LABEL[k] + '</button>'; }).join('') + '</div>';
    var meta = '<div class="mx-grid-meta"><span>' + (s.q ? '搜索「' + H(s.q) + '」 · ' : '') + '显示 ' + s.items.length + ' / ' + s.total + ' 条</span><span>' + I('info') + ' 点击卡片查看证据链</span></div>';
    var grid;
    if (!s.items.length) {
      var hasFilter = !!(s.q || s.kind || s.status !== 'active');
      grid = emptyState(hasFilter ? 'search' : 'book', hasFilter ? '没有符合条件的原子' : '知识花园里还没有活跃原子', hasFilter ? '换一个关键词，或把状态筛选放宽到「全部状态」。' : '先让归墟扫描一次资料库；重复与冲突会进入待复核，不会自动改写。', hasFilter ? '<button type="button" class="mx-btn mx-btn-soft" data-mx-action="clear-garden-filters">' + I('refresh') + '重置筛选</button>' : '<button type="button" class="mx-btn mx-btn-primary" data-mx-action="rescan">' + I('refresh') + '扫描知识源</button>');
    } else {
      grid = '<div class="mx-atom-grid">' + s.items.map(function (a) {
        var kind = KIND_LABEL[a.kind] ? a.kind : 'fact';
        var evCount = n(a.evidence_count);
        var tags = Array.isArray(a.tags) ? a.tags : [];
        return '<article class="mx-atom-card mx-kind-' + kind + '" tabindex="0" role="button" data-mx-action="atom-open" data-atom-id="' + H(a.atom_id) + '" aria-label="查看原子：' + H(String(a.text || '').slice(0, 60)) + '">' +
          '<div class="mx-atom-top">' + '<span class="mx-pill mx-kind-' + kind + '">' + H(KIND_LABEL[kind]) + '</span><span class="mx-atom-top-right"><span class="mx-evcount">' + I('layers') + evCount + '</span>' + statusPill(a.status) + '</span></div>' +
          '<div class="mx-atom-text">' + H(a.text || '') + '</div>' +
          '<div class="mx-atom-foot"><span class="mx-source-mini">' + I('doc') + '<span>' + H(a.source_title || '暂无活跃来源') + '</span></span>' +
          (tags.length ? '<span class="mx-tag-mini">' + H(tags[0]) + (tags.length > 1 ? ' +' + (tags.length - 1) : '') + '</span>' : '') +
          '<span class="mx-spacer"></span><span class="mx-open-hint">查看证据 ' + I('chevron-right') + '</span></div></article>';
      }).join('') + '</div>';
    }
    var more = '';
    if (s.items.length && s.items.length < s.total) {
      more = '<div class="mx-loadmore"><button type="button" class="mx-btn mx-btn-soft" data-mx-action="load-more-atoms"' + (s.loading ? ' disabled' : '') + '>' + (s.loading ? spinner() : I('chevron-down')) + (s.loading ? '正在加载…' : '加载更多（已显示 ' + s.items.length + ' / ' + s.total + '）') + '</button></div>';
    }
    v.innerHTML = intro + orphansPanelHtml() + tools + chips + meta + grid + more;
  }

  // ---- v0.30 项2：失据治理（按来源聚合 + 一键归档，可整体撤销） ----
  async function loadOrphans() {
    var o = M.orphans;
    var seq = ++o.seq;
    o.loading = true; o.error = '';
    try {
      var d = await api('/mind/orphans?limit=5', 'GET', null, 20000);
      if (seq !== o.seq) return;
      o.data = d; o.loaded = true;
    } catch (e) {
      if (seq !== o.seq) return;
      o.error = errMsg(e);
    } finally {
      if (seq === o.seq) { o.loading = false; if (M.tab === 'garden') renderGarden(); }
    }
  }
  function orphansPanelHtml() {
    var o = M.orphans; var s = M.garden;
    if (s.status !== 'orphaned') return '';
    if (!o.loaded) {
      return '<div class="mx-orphan-panel is-loading">' + (o.error
        ? '<div class="mx-callout is-rose">' + I('warn') + '<span>读取失据概况失败：' + H(o.error) + '</span></div>'
        : '<div class="mx-callout">' + I('info') + '<span>正在按来源汇总失据原子…</span></div>') + '</div>';
    }
    var d = o.data || {}; var groups = Array.isArray(d.groups) ? d.groups : [];
    if (!n(d.total)) return '';
    var busy = o.busy || '';
    var removed = groups.filter(function (g) { return g.key === 'removed_source'; })[0] || { count: 0, items: [] };
    var changed = groups.filter(function (g) { return g.key === 'source_changed'; })[0] || { count: 0, items: [] };
    var days = n(d.auto_archive_days);
    function grpHtml(g) {
      if (!g || !n(g.count)) return '';
      var items = Array.isArray(g.items) ? g.items : [];
      return '<div class="mx-orphan-group mx-orphan-' + H(g.key) + '"><div class="mx-orphan-group-head"><b>' + H(g.label || '') + '</b><span>' + n(g.count) + ' 条</span></div><p>' + H(g.description || '') + '</p>' +
        (items.length ? '<div class="mx-orphan-samples">' + items.map(function (x) {
          return '<button type="button" class="mx-orphan-sample" data-mx-action="atom-open" data-atom-id="' + H(x.atom_id || '') + '" title="点击查看这条原子的证据"><span class="mx-orphan-sample-tx">' + H(String(x.text || '').slice(0, 64)) + '</span><small>' + I('doc') + H(x.source_title || '未知来源') + '</small></button>';
        }).join('') + '</div>' : '') + '</div>';
    }
    var actions = '<div class="mx-orphan-actions">' +
      (n(removed.count) ? '<button type="button" class="mx-btn mx-btn-primary mx-btn-sm" data-mx-action="orphans-archive" data-scope="removed"' + (busy ? ' disabled' : '') + '>' + (busy === 'removed' ? spinner() + '归档中…' : I('inbox') + '一键归档来自己删来源的 ' + n(removed.count) + ' 条') + '</button>' : '') +
      (n(changed.count) ? '<button type="button" class="mx-btn mx-btn-soft mx-btn-sm" data-mx-action="orphans-archive" data-scope="changed"' + (busy ? ' disabled' : '') + '>' + (busy === 'changed' ? spinner() + '归档中…' : I('inbox') + '归档来源改版的 ' + n(changed.count) + ' 条') + '</button>' : '') +
      (n(d.total) > 1 ? '<button type="button" class="mx-btn mx-btn-quiet mx-btn-sm" data-mx-action="orphans-archive" data-scope="all"' + (busy ? ' disabled' : '') + '>' + (busy === 'all' ? spinner() + '归档中…' : '全部归档（' + n(d.total) + ' 条）') + '</button>' : '') +
      '</div>';
    var autoLine = '<div class="mx-orphan-auto">' + I('clock') + (days > 0
      ? '<span>已开启自动归档：失据超过 <b>' + days + '</b> 天的原子会在扫描时自动归档。</span>'
      : '<span>自动归档未开启：可在 <button type="button" class="mx-link-btn" data-mx-action="open-settings">设置</button> 里填写「失据自动归档天数」。</span>') + '</div>';
    return '<section class="mx-orphan-panel" id="mxOrphanPanel"><div class="mx-orphan-head"><div><div class="mx-eyebrow">ORPHAN GOVERNANCE · 失据治理</div><h3>失据不是垃圾，是等待判断的旧证据</h3><p>失据 = 原子失去了全部在库证据。按原因分组后可以一次归档；归档只是移出活跃区与检索，证据、来源记录与原文都保留，可在「待我定夺 › 决定历史」一次撤销。</p></div>' +
      '<span class="mx-count-stamp"><b>' + n(d.total) + '</b><span>条失据待处理</span></span></div>' + grpHtml(removed) + grpHtml(changed) + actions + autoLine + '</section>';
  }
  async function archiveOrphans(scope) {
    var o = M.orphans; if (o.busy) return;
    if (scope !== 'removed' && scope !== 'changed' && scope !== 'all') return;
    var d = o.data || {}; var groups = Array.isArray(d.groups) ? d.groups : [];
    var count = 0;
    groups.forEach(function (g) {
      if (scope === 'all' || (scope === 'removed' && g.key === 'removed_source') || (scope === 'changed' && g.key === 'source_changed')) count += n(g.count);
    });
    if (!count) { notify('没有符合条件的失据原子'); return; }
    var what = scope === 'removed' ? '来自己删除来源的失据原子' : (scope === 'changed' ? '来源改版后不再出现的失据原子' : '全部失据原子');
    var ans = await mxAsk({
      title: '归档这 ' + count + ' 条失据原子？',
      text: '归档会把它们移出活跃区与 AI 夜读，不再参与检索；原子、证据记录与原文都不会删除。相关的待复核「归档建议」会一并标为已处理。归档可在「待我定夺 › 决定历史」用一条记录整体撤销。',
      points: ['不删除原文、证据或来源', '可在决定历史整体撤销', '之后来源若恢复，扫描会重新唤醒同一条原子'],
      confirmText: '归档 ' + count + ' 条', icon: 'inbox'
    });
    if (!ans) return;
    o.busy = scope; renderGarden();
    try {
      var res = await api('/mind/orphans/archive', 'POST', { scope: scope, reason: '手动归档：' + what }, 60000);
      o.busy = '';
      if (n(res.archived)) notify('已归档 ' + n(res.archived) + ' 条失据原子；需要时可在「待我定夺 › 决定历史」撤销');
      else notify(res.message || '没有需要归档的失据原子');
      await loadOverview();
      M.garden.loaded = false; await loadGarden(false);
    } catch (e) {
      o.busy = ''; notify('归档未完成：' + errMsg(e)); renderGarden();
    }
  }

  // ------------------------------------------------------------------ 原子抽屉
  function drawerHtml() {
    var d = M.drawer;
    var body = '';
    if (d.loading) body = '<div class="mx-drawer-loading">' + spinner('spinner-lg') + '<p>正在翻找出处与证据…</p></div>';
    else if (d.error) body = '<div class="mx-drawer-error"><div class="mx-empty-art">' + I('warn') + '</div><h3>这条原子暂时打不开</h3><p>' + H(d.error) + '</p><button type="button" class="mx-btn mx-btn-primary mx-btn-sm" data-mx-action="atom-retry" data-atom-id="' + H(d.atomId) + '">再试一次</button></div>';
    else if (d.atom) body = atomDetailHtml(d.atom);
    return '<div class="mx-layer mx-drawer-layer"><button type="button" class="mx-scrim" aria-label="关闭原子详情" data-mx-action="close-portal"></button>' +
      '<aside class="mx-drawer" role="dialog" aria-modal="true" aria-label="原子证据详情"><div class="mx-drawer-head"><div><div class="mx-eyebrow">ATOM · 证据档案</div><h2>一个原子的来历</h2></div><button type="button" class="mx-iconbtn" data-mx-action="close-portal" aria-label="关闭">' + I('close') + '</button></div>' +
      '<div class="mx-drawer-body" id="mxDrawerBody">' + body + '</div></aside></div>';
  }
  function atomDetailHtml(a) {
    var d = M.drawer;
    a = a || {};
    var kind = KIND_LABEL[a.kind] ? a.kind : 'fact';
    var evs = Array.isArray(a.evidence) ? a.evidence : [];
    var live = evs.filter(function (e) { return e.active === true || e.active === 1; }).length;
    var links = Array.isArray(a.links) ? a.links : [];
    var pending = Array.isArray(a.pending_candidates) ? a.pending_candidates : [];
    var tags = Array.isArray(a.tags) ? a.tags : [];
    var html = '<div class="mx-detail-top">' + kindPill(kind) + statusPill(a.status) + (a.protected ? '<span class="mx-pill mx-pill-ghost">' + I('lock') + ' 受保护</span>' : '') + '<span class="mx-detail-id">' + H(a.atom_id || '') + '</span></div>' +
      '<blockquote class="mx-detail-quote">' + H(a.text || '') + '</blockquote>' +
      '<div class="mx-detail-meta"><span>' + I('layers') + evs.length + ' 条证据（' + live + ' 条仍在库）</span>' + (a.topic ? '<span>' + I('tag') + ' 主题：' + H(a.topic) + '</span>' : '') + (a.updated_at ? '<span>' + I('clock') + ' 更新于 ' + H(fmt(a.updated_at)) + '</span>' : '') + '</div>';
    if (pending.length) {
      html += '<div class="mx-banner"><span>' + I('info') + '有 ' + pending.length + ' 条待复核候选涉及这条原子。' + '</span><button type="button" class="mx-link-btn" data-mx-action="switch-tab" data-tab="review">去待我定夺 ' + I('chevron-right') + '</button></div>';
    }
    html += '<div class="mx-detail-section"><div class="mx-detail-section-head"><h3>出处与证据</h3><span>' + evs.length + ' 条 · 原文位置可回溯</span></div>';
    if (!evs.length) html += '<p class="mx-detail-note">这条原子目前没有可展示的证据记录。</p>';
    else html += evs.map(function (ev, idx) {
      var active = ev.active === true || ev.active === 1;
      var title = ev.title || '未知来源';
      var range = (ev.char_start !== null && ev.char_start !== undefined && ev.char_end !== null && ev.char_end !== undefined) ? ('字符 ' + ev.char_start + '–' + ev.char_end) : '';
      var ver = ev.version || ev.source_version || '';
      return '<article class="mx-ev-card' + (active ? '' : ' is-off') + '"><div class="mx-ev-card-head"><span class="mx-ev-title">' + I('doc') + '<span>' + H(title) + '</span></span><span class="mx-ev-state ' + (active ? 'active' : 'off') + '">' + (active ? '在库证据' : '已失效') + '</span></div>' +
        '<p class="mx-ev-quote">' + H(ev.quote || '') + '</p><div class="mx-ev-foot">' +
        (idx === 0 ? '' : '<span>证据 ' + (idx + 1) + '</span>') +
        (ev.heading ? '<span>小节：' + H(ev.heading) + '</span>' : '') + (range ? '<span>' + range + '</span>' : '') + (ver ? '<span>版本 ' + H(String(ver).slice(0, 16)) + '</span>' : '') +
        (active && ev.item_id ? '<button type="button" class="mx-link-btn mx-ev-open" data-mx-action="ev-open" data-item-id="' + H(ev.item_id) + '">打开原文 ' + I('chevron-right') + '</button>' : '') +
        '</div></article>';
    }).join('');
    html += '</div>';
    if (links.length) {
      html += '<div class="mx-detail-section"><div class="mx-detail-section-head"><h3>与它有关的原子</h3><span>相似不等于等价</span></div><div class="mx-detail-links">' + links.map(function (l) {
        var o = l.other || {};
        return '<button type="button" class="mx-detail-link" data-mx-action="atom-open" data-atom-id="' + H(o.atom_id || '') + '"><span class="mx-detail-link-sim">' + (pct(l.similarity)) + '%</span><p>' + H(o.text || '') + '</p>' + I('chevron-right') + '</button>';
      }).join('') + '</div></div>';
    }
    html += '<details class="mx-meta-fold" id="mxMetaFold"' + (d.editOpen ? ' open' : '') + '><summary>' + I('chevron-right') + '整理元数据（不改写原文）</summary>' +
      '<div class="mx-meta-form"><div class="mx-banner is-error" id="mxMetaError" hidden></div>' +
      '<div class="mx-form-row"><div class="mx-form-field"><label for="mxMetaKind">原子类型</label><select id="mxMetaKind" class="mx-input">' + Object.keys(KIND_LABEL).map(function (k) { return '<option value="' + k + '"' + (kind === k ? ' selected' : '') + '>' + KIND_LABEL[k] + '</option>'; }).join('') + '</select></div>' +
      '<div class="mx-form-field"><label for="mxMetaTopic">主题</label><input id="mxMetaTopic" class="mx-input" type="text" maxlength="100" value="' + H(a.topic || '') + '" placeholder="例如：工作方法"></div></div>' +
      '<div class="mx-form-field"><label for="mxMetaTags">标签（用逗号分隔，最多 20 个）</label><input id="mxMetaTags" class="mx-input" type="text" value="' + H(tags.join('，')) + '" placeholder="例如：方法，决策，复盘"></div>' +
      '<div class="mx-meta-form-foot"><small>只调整归类；原句仍由证据保护，修改记入账本。</small><button type="button" class="mx-btn mx-btn-primary mx-btn-sm" data-mx-action="atom-save-meta" data-atom-id="' + H(a.atom_id || '') + '">' + (d.busy ? spinner() + '保存中…' : I('check') + '保存整理') + '</button></div></div></details>' +
      '<p class="mx-detail-note">你看到的原子来自原文；敏感或被保护的来源会保留在本地，不会进入云端推理。</p>';
    return html;
  }
  async function openAtom(atomId, retry) {
    if (!atomId) return;
    var d = M.drawer;
    var seq = ++d.seq;
    d.atomId = atomId; d.loading = true; d.error = ''; d.atom = null; d.busy = false; d.editOpen = false;
    var existing = $('#mxPortal .mx-drawer');
    if (existing) $('#mxPortal').innerHTML = drawerHtml();
    else showPortal(drawerHtml(), '[data-mx-action="close-portal"]');
    try {
      var atom = await api('/mind/atoms/' + encodeURIComponent(atomId), 'GET', null, 20000);
      if (seq !== d.seq) return;
      d.atom = atom; d.loading = false;
      var p = document.getElementById('mxPortal');
      if (p && p.querySelector('.mx-drawer')) p.innerHTML = drawerHtml();
    } catch (e) {
      if (seq !== d.seq) return;
      d.error = errMsg(e); d.loading = false;
      var p2 = document.getElementById('mxPortal');
      if (p2 && p2.querySelector('.mx-drawer')) p2.innerHTML = drawerHtml();
    }
  }
  async function saveAtomMeta(btn) {
    var d = M.drawer; if (d.busy || !d.atom) return;
    var kindEl = document.getElementById('mxMetaKind');
    var topicEl = document.getElementById('mxMetaTopic');
    var tagsEl = document.getElementById('mxMetaTags');
    var errEl = document.getElementById('mxMetaError');
    if (!kindEl || !topicEl || !tagsEl) return;
    var kind = kindEl.value;
    var topic = topicEl.value.trim();
    var raw = tagsEl.value.split(/[,，]/).map(function (x) { return x.trim(); }).filter(Boolean);
    var tags = []; raw.forEach(function (x) { if (tags.indexOf(x) < 0) tags.push(x); });
    function showMetaError(msg) { if (errEl) { errEl.hidden = false; errEl.innerHTML = I('warn') + ' ' + H(msg); } }
    if (!KIND_LABEL[kind]) { showMetaError('请选择有效的原子类型。'); return; }
    if (topic.length > 100) { showMetaError('主题最多 100 个字符。'); return; }
    if (tags.length > 20) { showMetaError('最多 20 个标签，请精简一些。'); return; }
    var tooLong = tags.some(function (x) { return x.length > 40; });
    if (tooLong) { showMetaError('每个标签最多 40 个字符。'); return; }
    d.busy = true;
    var wasOpen = document.getElementById('mxMetaFold') && document.getElementById('mxMetaFold').open;
    d.editOpen = !!wasOpen;
    btn.disabled = true; btn.innerHTML = spinner() + '保存中…';
    try {
      var updated = await api('/mind/atoms/' + encodeURIComponent(d.atomId), 'PATCH', { kind: kind, topic: topic, tags: tags }, 20000);
      d.atom = updated; d.busy = false;
      var p = document.getElementById('mxPortal');
      if (p && p.querySelector('.mx-drawer')) p.innerHTML = drawerHtml();
      notify('已保存整理，修改已记入可追溯账本');
      loadGarden(false);
      loadOverview();
    } catch (e) {
      d.busy = false; btn.disabled = false; btn.innerHTML = I('check') + '保存整理';
      showMetaError(errMsg(e));
    }
  }
  async function openOriginal(itemId) {
    if (!itemId) return;
    if (typeof window.openItem !== 'function') { notify('打开原文需要归墟资料库视图'); return; }
    closePortal(false);
    try { await window.openItem(itemId, { source: 'mind' }); }
    catch (e) { notify('打开原文失败：' + errMsg(e)); }
  }

  // ------------------------------------------------------------------ 待我定夺
  function reviewIsReversible(dec) {
    var u = dec && dec.undo;
    return !!(u && u.kind && u.kind !== 'mark_reviewed');
  }
  async function loadReview() {
    var s = M.review;
    var seq = ++s.seq;
    s.loading = true; s.error = '';
    if (!s.loaded && M.tab === 'review') renderReview();
    try {
      var calls = [api('/mind/decisions?limit=100', 'GET', null, 20000)];
      if (s.scope === 'pending') {
        calls.unshift(api('/mind/candidates?status=pending' + (s.kind ? '&kind=' + encodeURIComponent(s.kind) : '') + '&limit=200', 'GET', null, 20000));
      }
      var res = await Promise.all(calls);
      if (seq !== s.seq) return;
      if (s.scope === 'pending') {
        s.items = Array.isArray(res[0]) ? res[0] : [];
        s.decisions = Array.isArray(res[1]) ? res[1] : [];
      } else {
        s.items = [];
        s.decisions = Array.isArray(res[0]) ? res[0] : [];
      }
      /* 只保留仍在当前待复核列表中的勾选项（已处理 / 已删除的自动落选） */
      var validPick = {};
      (s.items || []).forEach(function (x) { validPick[x.id] = 1; });
      Object.keys(s.checked || {}).forEach(function (k) { if (!validPick[k]) delete s.checked[k]; });
      s.loaded = true;
    } catch (e) {
      if (seq !== s.seq) return;
      s.error = errMsg(e);
    } finally {
      if (seq === s.seq) {
        s.loading = false;
        if (M.tab === 'review') renderReview();
        if (M.tab === 'review' && s.scope === 'pending' && s.focusCandidate) {
          var targetId = s.focusCandidate; s.focusCandidate = '';
          setTimeout(function () { focusReviewCard(targetId); }, 30);
        }
      }
    }
  }
  function focusReviewCard(candidateId) {
    var el = $all('[data-review-id]').filter(function (x) { return x.getAttribute('data-review-id') === candidateId; })[0];
    if (!el) return;
    try { el.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch (e) { el.scrollIntoView(); }
    if (typeof el.focus === 'function') { try { el.focus({ preventScroll: true }); } catch (e2) { el.focus(); } }
  }
  function setReviewScope(scope) {
    var s = M.review; if (scope !== 'pending' && scope !== 'history') return;
    if (s.scope === scope) return;
    s.scope = scope; s.loaded = false; s.loading = false; s.error = ''; s.items = []; s.busy = ''; s.checked = {}; s.batchBusy = '';
    renderReview(); loadReview();
  }
  function setReviewKind(kind) {
    var s = M.review;
    if (REVIEW_KINDS.map(function (x) { return x[0]; }).indexOf(kind) < 0) return;
    s.kind = kind; s.loaded = false; s.loading = false; s.error = ''; s.items = []; s.busy = ''; s.checked = {}; s.batchBusy = '';
    renderReview(); loadReview();
  }
  async function reviewCandidateFromToday(candidateId) {
    var s = M.review;
    s.scope = 'pending'; s.kind = ''; s.loaded = false; s.loading = false; s.error = ''; s.checked = {}; s.batchBusy = '';
    s.focusCandidate = candidateId || '';
    await switchTab('review');
  }
  function candidatePrimaryText(c) {
    var b = (c && c.before) || {};
    var ev = Array.isArray(c && c.evidence) && c.evidence.length ? c.evidence[0] : null;
    return b.text || b.old_text || (ev && (ev.quote || ev.text)) || '';
  }
  function candidateComparison(c) {
    var b = c.before || {}; var a = c.after || {}; var kind = c.kind;
    if (kind === 'near_duplicate') {
      var texts = Array.isArray(b.texts) ? b.texts : [];
      var keep = texts[0] || ''; var merge = texts[1] || '';
      return '<div class="mx-compare"><div class="mx-compare-item"><div class="mx-compare-label"><i></i>保留左侧 · 吸收证据</div><blockquote>' + H(keep) + '</blockquote></div>' +
        '<div class="mx-compare-vs" aria-hidden="true">≈</div>' +
        '<div class="mx-compare-item is-right"><div class="mx-compare-label"><i></i>并入右侧 · 标为已合并</div><blockquote>' + H(merge) + '</blockquote></div></div>' +
        '<div class="mx-review-note">' + I('info') + '<span>合并只移动归墟内的证据归属并隐藏右侧原子，不会改写原文；接受后可在决定历史撤销。</span></div>';
    }
    if (kind === 'tension') {
      return '<div class="mx-compare mx-compare-tension"><div class="mx-compare-item"><div class="mx-compare-label"><i></i>一种说法</div><blockquote>' + H(b.text || '') + '</blockquote></div>' +
        '<div class="mx-compare-vs" aria-hidden="true">≠</div>' +
        '<div class="mx-compare-item is-right"><div class="mx-compare-label"><i></i>另一种说法</div><blockquote>' + H(a.other_text || '') + '</blockquote></div></div>' +
        '<div class="mx-review-note">' + I('info') + '<span>张力不等于谁错了。它们可能各有适用条件；核对不会改写或删除任何一则。</span></div>';
    }
    if (kind === 'edit_atom') {
      return '<div class="mx-compare mx-compare-edit"><div class="mx-compare-item"><div class="mx-compare-label"><i></i>当前文本</div><blockquote>' + H(candidatePrimaryText(c)) + '</blockquote></div>' +
        '<div class="mx-compare-vs" aria-hidden="true">→</div>' +
        '<div class="mx-compare-item is-right"><div class="mx-compare-label"><i></i>建议改为</div><blockquote>' + H(a.new_text || a.suggested_text || '') + '</blockquote></div></div>' +
        '<div class="mx-review-note">' + I('info') + '<span>这里只会改归墟里的原子文本，原始资料不变；旧文本会保留在账本中，接受后可撤销。</span></div>';
    }
    return '<div class="mx-compare-item"><div class="mx-compare-label"><i></i>来源更新后，这条原子失去了全部在库证据</div><blockquote>' + H(candidatePrimaryText(c)) + '</blockquote></div>' +
      '<div class="mx-review-note">' + I('info') + '<span>它已自动从检索中隔离。归档只是把它正式移出活跃区；之后仍可撤销，原文不会删除。</span></div>';
  }
  function candidateEvidence(c) {
    var evs = Array.isArray(c.evidence) ? c.evidence : [];
    if (!evs.length) return '<details class="mx-evidence-fold"><summary>' + I('chevron-right') + '没有可展示的证据原句</summary></details>';
    return '<details class="mx-evidence-fold"><summary>' + I('chevron-right') + '证据原句 · ' + evs.length + ' 条，可回到出处</summary><div class="mx-candidate-ev-list">' +
      evs.map(function (ev) {
        return '<div class="mx-ev-mini"><p>' + H(ev.quote || '') + '</p><small>' + I('doc') + '<span>' + H(ev.title || '未知来源') + '</span>' +
          (ev.heading ? '<span>· ' + H(ev.heading) + '</span>' : '') +
          (ev.item_id ? '<button type="button" class="mx-link-btn" data-mx-action="ev-open" data-item-id="' + H(ev.item_id) + '">打开原文 ' + I('chevron-right') + '</button>' : '') +
          '</small></div>';
      }).join('') + '</div></details>';
  }
  function candidateActions(c) {
    var busy = M.review.busy === c.id;
    var locked = busy || !!M.review.batchBusy;
    var acceptLabel = c.kind === 'near_duplicate' ? '保留左侧，并入右侧' : (c.kind === 'archive_atom' ? '归档这条' : (c.kind === 'edit_atom' ? '应用这条纠错' : '已核对，保留张力'));
    var dismissLabel = c.kind === 'near_duplicate' ? '不是重复，两条都留' : (c.kind === 'tension' ? '先不处理' : '忽略这条建议');
    var acceptCls = c.kind === 'near_duplicate' ? 'mx-btn mx-btn-merge' : 'mx-btn mx-btn-primary';
    var taskBusy = M.review.busy === 'task:' + c.id;
    return '<div class="mx-review-actions"><span class="mx-action-hint">' + I('shield') + '无论接受还是忽略，都会留一条决定记录</span>' +
      '<button type="button" class="mx-btn mx-btn-quiet mx-btn-sm mx-review-task" data-mx-action="candidate-to-task" data-candidate-id="' + H(c.id) + '" title="把这条候选转成任务草案（不改变候选状态）"' + (locked || taskBusy ? ' disabled' : '') + '>' + (taskBusy ? spinner() + '转任务中…' : I('board') + '转任务') + '</button>' +
      '<button type="button" class="mx-btn mx-btn-soft btn-sm mx-btn-sm" data-mx-action="review-decide" data-candidate-id="' + H(c.id) + '" data-decision="dismiss"' + (locked ? ' disabled' : '') + '>' + H(dismissLabel) + '</button>' +
      '<button type="button" class="' + acceptCls + ' mx-btn-sm" data-mx-action="review-decide" data-candidate-id="' + H(c.id) + '" data-decision="accept"' + (locked ? ' disabled' : '') + '>' +
      (busy ? spinner() + '正在记录…' : I('check') + H(acceptLabel)) + '</button></div>';
  }
  /* v0.23.3：多选与批量处理（全选 / 取消选择 / 反选 / 全部通过 / 全部忽略 / 全部删除 / 管家代管） */
  function reviewPickedIds() {
    var s = M.review;
    return (s.items || []).filter(function (x) { return !!(s.checked && s.checked[x.id]); }).map(function (x) { return x.id; });
  }
  function reviewBatchBarHtml() {
    var s = M.review;
    var picked = reviewPickedIds().length;
    var total = (s.items || []).length;
    var busy = s.batchBusy || '';
    var noPick = busy || !picked;
    var noList = busy || !total;
    return '<div class="mx-batch" id="mxReviewBatch" role="group" aria-label="批量处理选中的候选">' +
      '<span class="mx-batch-count" id="mxBatchCount">已选 <b>' + picked + '</b> / ' + total + '</span>' +
      '<button type="button" class="mx-batch-btn" data-mx-action="review-pick-all"' + (noList ? ' disabled' : '') + '>全选</button>' +
      '<button type="button" class="mx-batch-btn" data-mx-action="review-pick-none"' + (busy || !picked ? ' disabled' : '') + '>取消选择</button>' +
      '<button type="button" class="mx-batch-btn" data-mx-action="review-pick-invert"' + (noList ? ' disabled' : '') + '>反选</button>' +
      '<span class="mx-batch-sep" aria-hidden="true"></span>' +
      '<button type="button" class="mx-batch-btn is-ok" data-mx-action="review-batch" data-batch="accept"' + (noPick ? ' disabled' : '') + '>' + (busy === 'accept' ? spinner() + '处理中…' : '全部通过') + '</button>' +
      '<button type="button" class="mx-batch-btn" data-mx-action="review-batch" data-batch="dismiss"' + (noPick ? ' disabled' : '') + '>' + (busy === 'dismiss' ? spinner() + '处理中…' : '全部忽略') + '</button>' +
      '<button type="button" class="mx-batch-btn is-danger" data-mx-action="review-batch" data-batch="delete"' + (noPick ? ' disabled' : '') + '>' + (busy === 'delete' ? spinner() + '处理中…' : '全部删除') + '</button>' +
      '<button type="button" class="mx-batch-btn is-ai" data-mx-action="review-batch" data-batch="steward"' + (noPick ? ' disabled' : '') + '>' + (busy === 'steward' ? spinner() + '管家代管中…' : I('sparkle') + '管家代管') + '</button>' +
      '</div>';
  }
  function candidateCardHtml(c, idx) {
    var rk = c.risk === 'high' ? 'high' : (c.risk === 'medium' ? 'medium' : 'low');
    var kind = CANDIDATE_KIND[c.kind] ? c.kind : '';
    var no = (idx + 1 < 10 ? '0' : '') + (idx + 1);
    var picked = !!(M.review.checked && M.review.checked[c.id]);
    return '<article class="mx-review-card mx-rc-' + H(kind) + (picked ? ' is-picked' : '') + '" data-review-id="' + H(c.id) + '" tabindex="-1">' +
      '<div class="mx-review-top"><div class="mx-review-tags"><span class="mx-pill mx-pill-ghost">' + H(CANDIDATE_KIND[c.kind] || c.kind || '候选') + '</span>' +
      '<span class="mx-risk-' + rk + '">' + H(RISK_LABEL[rk] || '') + '</span>' + statusPill(c.status || 'pending') + '</div>' +
      '<span class="mx-review-time">' + I('clock') + ' ' + H(fmt(c.created_at)) + '</span></div>' +
      '<h3><label class="mx-review-pick" title="勾选这条候选，用于批量处理"><input type="checkbox" data-mx-pick="' + H(c.id) + '"' + (picked ? ' checked' : '') + (M.review.batchBusy ? ' disabled' : '') + ' aria-label="选中第 ' + no + ' 条：' + H(c.title || '一条待复核线索') + '"><span class="mx-review-no">' + no + '</span></label><span class="mx-review-title-tx">' + H(c.title || '一条待复核线索') + '</span></h3>' +
      '<p class="mx-review-summary">' + H(c.summary || '') + '</p>' +
      candidateComparison(c) + candidateEvidence(c) + candidateActions(c) + '</article>';
  }
  function decisionCardHtml(dec) {
    var reversible = reviewIsReversible(dec) && !dec.undone;
    var busy = M.review.busy === 'undo:' + dec.id;
    var accepted = dec.action === 'accepted';
    var cls = 'mx-decision' + (dec.undone ? ' is-undone' : '') + (accepted ? '' : ' is-dismiss') + (dec.candidate_kind === 'edit_atom' ? ' is-edit' : '');
    var status = dec.undone ? '<span class="mx-status-pill mx-status-archived">已撤销</span>' : (accepted ? '<span class="mx-status-pill mx-status-ok">已接受</span>' : '<span class="mx-status-pill mx-status-dismissed">已忽略</span>');
    var undoText = reversible ? ((dec.undo && dec.undo.kind === 'merge_atom') ? '撤销合并' : ((dec.undo && dec.undo.kind === 'restore_atom_status') ? '撤销归档' : ((dec.undo && dec.undo.kind === 'restore_atom_text') ? '撤销文本修改' : '撤销这次修改'))) : '';
    return '<article class="' + cls + '"><div class="mx-decision-icon">' + I(accepted ? (dec.candidate_kind === 'edit_atom' ? 'pencil' : 'check') : 'info') + '</div>' +
      '<div class="mx-decision-body"><p class="mx-decision-title">' + H(dec.candidate_title || '一条候选') + '</p>' +
      (dec.reason ? '<p class="mx-decision-reason">理由：' + H(dec.reason) + '</p>' : '') +
      '<div class="mx-decision-meta"><span class="mx-pill mx-pill-ghost">' + H(CANDIDATE_KIND[dec.candidate_kind] || dec.candidate_kind || '决定') + '</span>' + status +
      '<span>' + H(fmt(dec.created_at)) + '</span><span>' + (dec.actor === 'human' ? '由你决定' : (dec.actor === 'steward' ? '由管家代管（AI）' : (dec.actor === 'ai' ? '由 AI 生成' : H(dec.actor || '')))) + '</span>' +
      ((dec.undone || (accepted && !reviewIsReversible(dec))) ? '<span>' + (dec.undone ? '结构修改已恢复' : '仅核对记录，没有自动改写，不可撤销') + '</span>' : '') + '</div></div>' +
      '<div class="mx-decision-act">' + (reversible ? '<button type="button" class="mx-btn mx-btn-soft mx-btn-sm" data-mx-action="review-undo" data-decision-id="' + H(dec.id) + '"' + (busy ? ' disabled' : '') + '>' +
        (busy ? spinner() + '撤销中…' : I('undo') + H(undoText)) + '</button>' : '') + '</div></article>';
  }
  function renderReview() {
    var v = document.getElementById('mxView'); if (!v) return;
    var s = M.review; var ov = M.overview || {}; var c = ov.counts || {};
    if (!s.loaded) { v.innerHTML = s.error ? errorPanel(s.error) : skeletonView(); return; }
    var pending = s.scope === 'pending';
    var intro = '<div class="mx-tab-intro"><div><div class="mx-eyebrow">' + (pending ? 'REVIEW · 你的判断才算数' : 'LEDGER · 可回溯的决定') + '</div><h2>' + (pending ? '这一步，交给你定夺' : '每一次定夺，都留有余地') + '</h2><p>' +
      (pending ? '归墟只把重复、失据、张力与纠错线索摆在你面前。不会擅自合并、改写或删掉任何原子；你确认的每项结构修改都会留账，可撤销的仍可恢复。' : '这里记录你接受或忽略过的线索，以及手工整理。接受并改动了结构的决定可以撤销；仅表示已核对的记录不会被当成已证实知识。') + '</p></div>' +
      '<div class="mx-count-stamp"><b>' + n(c.candidates_pending) + '</b><span>条仍在待复核</span></div></div>';
    var toolbar = '<div class="mx-review-toolbar"><div class="mx-segment" role="tablist" aria-label="复核范围">' +
      '<button type="button" role="tab" aria-selected="' + (pending ? 'true' : 'false') + '" class="' + (pending ? 'on' : '') + '" data-mx-action="review-scope" data-scope="pending">待我定夺<small>' + n(c.candidates_pending) + '</small></button>' +
      '<button type="button" role="tab" aria-selected="' + (!pending ? 'true' : 'false') + '" class="' + (!pending ? 'on' : '') + '" data-mx-action="review-scope" data-scope="history">决定历史<small>' + s.decisions.length + '</small></button></div>' +
      '<span class="mx-review-hint">' + I('shield') + '原文不改写，决定有记录</span></div>';
    var body = '';
    if (s.error) {
      body = '<div class="mx-banner is-error"><span>' + I('warn') + H(s.error) + '</span><button type="button" class="mx-link-btn" data-mx-action="retry-tab">再试一次 ' + I('chevron-right') + '</button></div>';
    }
    if (pending) {
      var chips = '<div class="mx-chips" aria-label="按候选类型筛选"><button type="button" class="mx-chip' + (s.kind === '' ? ' on' : '') + '" data-mx-action="review-kind" data-kind="">全部类型</button>' +
        REVIEW_KINDS.filter(function (x) { return x[0]; }).map(function (x) { return '<button type="button" class="mx-chip' + (s.kind === x[0] ? ' on' : '') + '" data-mx-action="review-kind" data-kind="' + x[0] + '">' + x[1] + '</button>'; }).join('') + '</div>';
      body += '<div class="mx-review-tools">' + chips + reviewBatchBarHtml() + '</div>';
      if (s.loading && !s.items.length) body += skeletonView();
      else if (!s.items.length) {
        body += emptyState('check', s.kind ? '这个类型暂时没有待复核' : '待复核区很安静', s.kind ? '可以切回「全部类型」，或稍后再扫描一次。' : '没有悬而未决的线索。新的重复、失据、张力与纠错建议会出现在这里，由你定夺。',
          (s.kind ? '<button type="button" class="mx-btn mx-btn-soft" data-mx-action="review-kind" data-kind="">' + I('refresh') + '全部类型</button>' : '') +
          '<button type="button" class="mx-btn mx-btn-primary" data-mx-action="rescan">' + I('refresh') + '扫描知识源</button>');
      } else body += '<div class="mx-review-list">' + s.items.map(function (c, i) { return candidateCardHtml(c, i); }).join('') + '</div>';
    } else {
      var hint = '<div class="mx-review-hint" style="margin-bottom:12px">' + I('info') + '保留原始资料与原文即可恢复；没有结构修改的「已忽略」或「仅核对」不会出现撤销按钮。</div>';
      if (s.loading && !s.decisions.length) body += skeletonView();
      else if (!s.decisions.length) body += emptyState('log', '账本还是空的', '你接受、忽略或撤销一条候选后，决定会按时间记在这里。', '<button type="button" class="mx-btn mx-btn-soft" data-mx-action="review-scope" data-scope="pending">' + I('check') + '去看看待复核</button>');
      else body += hint + '<div class="mx-decision-list">' + s.decisions.map(decisionCardHtml).join('') + '</div>';
    }
    v.innerHTML = intro + toolbar + body;
  }
  async function decideReview(candidateId, action) {
    var s = M.review; if (s.busy || !candidateId || (action !== 'accept' && action !== 'dismiss')) return;
    var c = s.items.filter(function (x) { return x.id === candidateId; })[0];
    if (!c) return;
    var accept = action === 'accept'; var reason = '';
    if (accept) {
      var title = '确认合并这两条近邻原子？'; var text = '保留左侧原子的原文，把右侧的证据并入左侧，右侧标为“已合并”。'; var confirmText = '确认合并'; var points = ['不会改写任何原始资料', '合并可在决定历史撤销'];
      if (c.kind === 'archive_atom') { title = '把这条失据原子归档？'; text = '它会留在账本中，但不再进入检索与 AI 夜读。原文与来源不会被删除。'; confirmText = '确认归档'; points = ['原子移出活跃区，证据仍在', '归档可在决定历史撤销']; }
      else if (c.kind === 'tension') { title = '核对这组张力？'; text = '接受只表示你已经看过。两种说法都会保留，不会自动改写，也不会被当成已证实结论。'; confirmText = '已核对，留作张力'; points = ['不删除、不改写任何一方', '这项记录不可撤销，仅作为核对痕迹']; }
      else if (c.kind === 'edit_atom') { title = '应用这条文本纠错？'; text = '只改归墟里的原子文本，不会改写原始资料；旧文本会留在账本里。'; confirmText = '应用纠错'; points = ['原始资料保持不变', '可在决定历史撤销']; }
      var answer = await mxAsk({ title: title, text: text, points: points, confirmText: confirmText, withReason: true, icon: c.kind === 'tension' ? 'info' : 'check', reasonLabel: '备注（可选，记在账本里）', reasonPlaceholder: '例如：两处是同一意思，只是措辞不同' });
      if (!answer) return;
      reason = answer.reason || '';
    }
    s.busy = candidateId; renderReview();
    try {
      await api('/mind/candidates/' + encodeURIComponent(candidateId) + '/' + action, 'POST', { reason: reason }, 25000);
      s.busy = '';
      notify(accept ? (c.kind === 'tension' ? '已记录核对；两条原文都没有被改写' : '已接受并记入账本，可在决定历史查看或撤销') : '已忽略这条线索，知识没有被改动');
      await loadReview();
      await loadOverview();
    } catch (e) {
      s.busy = '';
      notify((accept ? '未能接受：' : '未能忽略：') + errMsg(e));
      renderReview();
      await loadReview();
    }
  }
  async function undoReview(decisionId) {
    var s = M.review; if (s.busy || !decisionId) return;
    var dec = s.decisions.filter(function (x) { return x.id === decisionId; })[0];
    if (!dec || dec.undone || !reviewIsReversible(dec)) return;
    var u = dec.undo || {};
    var what = u.kind === 'merge_atom' ? '撤销合并：把证据还给原原子，恢复两条都为活跃。' : (u.kind === 'restore_atom_status' ? '撤销归档：让这条原子回到之前的失据状态。' : (u.kind === 'restore_atom_text' ? '撤销纠错：把原子文本恢复为修改前的版本。' : '撤销这次结构修改，恢复决定前的状态。'));
    var answer = await mxAsk({ title: '撤销这次决定？', text: what + ' 原始资料始终没有被改动，这次撤销也会记入账本。', confirmText: '确认撤销', icon: 'undo', withReason: true, reasonLabel: '撤销备注（可选）' });
    if (!answer) return;
    s.busy = 'undo:' + decisionId; renderReview();
    try {
      await api('/mind/decisions/' + encodeURIComponent(decisionId) + '/undo', 'POST', { reason: answer.reason || '' }, 25000);
      s.busy = '';
      notify('已撤销，候选回到待复核，修改也已恢复');
      await loadReview();
      await loadOverview();
    } catch (e) {
      s.busy = '';
      notify('未能撤销：' + errMsg(e));
      renderReview();
      await loadReview();
    }
  }
  /* ---------- v0.23.3：多选与批量处理 ---------- */
  function syncReviewPickUI() {
    var s = M.review;
    var items = s.items || [];
    var picked = reviewPickedIds().length;
    $all('[data-mx-pick]').forEach(function (cb) {
      var id = cb.getAttribute('data-mx-pick');
      var on = !!(s.checked && s.checked[id]);
      cb.checked = on;
      var card = cb.closest ? cb.closest('.mx-review-card') : null;
      if (card) card.classList.toggle('is-picked', on);
    });
    var cnt = document.getElementById('mxBatchCount');
    if (cnt) cnt.innerHTML = '已选 <b>' + picked + '</b> / ' + items.length;
    var bar = document.getElementById('mxReviewBatch');
    if (bar && !s.batchBusy) {
      Array.prototype.forEach.call(bar.querySelectorAll('button'), function (btn) {
        var act = btn.getAttribute('data-mx-action');
        if (act === 'review-pick-all' || act === 'review-pick-invert') btn.disabled = !items.length;
        else if (act === 'review-pick-none') btn.disabled = !picked;
        else btn.disabled = !picked;
      });
    }
  }
  function toggleReviewPick(id, on) {
    var s = M.review; if (!id || s.batchBusy) return;
    if (!s.checked) s.checked = {};
    if (on) s.checked[id] = 1; else delete s.checked[id];
    syncReviewPickUI();
  }
  function setReviewPicks(mode) {
    var s = M.review; if (s.batchBusy) return;
    var items = s.items || [];
    var next = {};
    if (mode === 'all') items.forEach(function (x) { next[x.id] = 1; });
    else if (mode === 'invert') items.forEach(function (x) { if (!(s.checked && s.checked[x.id])) next[x.id] = 1; });
    s.checked = next;
    syncReviewPickUI();
  }
  function batchKindCounts(list) {
    var cnt = {};
    (list || []).forEach(function (c) { cnt[c.kind] = (cnt[c.kind] || 0) + 1; });
    return cnt;
  }
  async function runReviewBatch(action) {
    var s = M.review;
    if (s.batchBusy) return;
    var ids = reviewPickedIds();
    if (!ids.length) { notify('请先勾选要处理的候选条目'); return; }
    var picked = (s.items || []).filter(function (x) { return ids.indexOf(x.id) >= 0; });
    var nPick = ids.length;
    var answer = null;
    var payload = { ids: ids };
    if (action === 'accept') {
      var cnt = batchKindCounts(picked);
      var bits = [];
      if (cnt.near_duplicate) bits.push('合并近重复 ' + cnt.near_duplicate + ' 条');
      if (cnt.archive_atom) bits.push('归档失据原子 ' + cnt.archive_atom + ' 条');
      if (cnt.edit_atom) bits.push('应用纠错 ' + cnt.edit_atom + ' 条');
      if (cnt.tension) bits.push('核对张力 ' + cnt.tension + ' 条');
      answer = await mxAsk({ title: '全部通过选中的 ' + nPick + ' 条候选？', text: '会按每条候选对应的确认动作处理：' + (bits.join('、') || '核对所选候选') + '。结构修改都记入决定历史，可逐条撤销；原文不会改写。', points: ['原始资料保持不变', '合并 / 归档 / 纠错可在决定历史撤销', '「已核对张力」只是核对痕迹，不可撤销'], confirmText: '全部通过（' + nPick + ' 条）', icon: 'check', withReason: true, reasonLabel: '备注（可选，记在账本里）', reasonPlaceholder: '例如：这一批都是来源改写留下的失据原子' });
      if (!answer) return;
      payload.action = 'accept'; payload.reason = answer.reason || '';
    } else if (action === 'dismiss') {
      answer = await mxAsk({ title: '全部忽略选中的 ' + nPick + ' 条建议？', text: '这些候选会标记为「已忽略」，原子与原文不会被改动；每条都会在决定历史留一条记录。', points: ['不合并、不改写、不删除任何原子', '忽略记录可在决定历史查看'], confirmText: '全部忽略（' + nPick + ' 条）', icon: 'info', withReason: true, reasonLabel: '备注（可选，记在账本里）' });
      if (!answer) return;
      payload.action = 'dismiss'; payload.reason = answer.reason || '';
    } else if (action === 'delete') {
      answer = await mxAsk({ title: '删除选中的 ' + nPick + ' 条待复核建议？', text: '只把建议从待复核列表移除，不会删除或改写任何原子与原文；删除后不会出现在决定历史里，也不能撤销。', points: ['原子、证据与原文都保持原样', '只删建议本身，删除后不可恢复'], confirmText: '全部删除（' + nPick + ' 条）', danger: true, icon: 'warn' });
      if (!answer) return;
      payload.action = 'delete';
    } else if (action === 'steward') {
      /* v0.30.1：管家代管只认「智能管家 AI」自己的独立状态（overview.steward_ai），
         不读取活知识/主 AI 的授权与配置，避免两套大模型设置互相接管。
         点击时先刷新一次 overview：直接进「待我定夺」页签、或在设置弹窗里刚改完管家配置时，
         也能拿到最新的管家状态与具体原因（未开启 / 未配 Key / 预算用完…）。 */
      await loadOverview();
      var ai = (M.overview && M.overview.steward_ai) || {};
      if (!ai.can_call) {
        var why = Array.isArray(ai.not_ready_reasons) && ai.not_ready_reasons.length ? ai.not_ready_reasons.join('；') : '尚未完成模型配置与授权';
        notify('管家需要调用 AI，但当前不可调用：' + why + '。可到设置中完成授权与配置');
        return;
      }
      answer = await mxAsk({ title: '让管家（AI）代管这 ' + nPick + ' 条？', text: '管家会逐条阅读候选并给出「接受 / 忽略 / 拿不准留着」，同时写明理由；拿不准的不会改动，继续留在待复核区。只有公开来源的候选才会发给 AI，受保护或非公开来源会自动跳过。AI 做出的每次决定都会记入决定历史，可撤销。' + (ai.is_mock ? '（当前为 mock 演练，不访问网络）' : ''), points: ['只有公开来源内容会出网', 'AI 不确定的保留不动', '结构修改记入账本，可逐条撤销'], confirmText: '开始代管（' + nPick + ' 条）', icon: 'sparkle' });
      if (!answer) return;
      payload.action = 'steward';
    } else return;
    s.batchBusy = action; renderReview();
    try {
      var res = await api('/mind/candidates/batch', 'POST', payload, 180000);
      s.batchBusy = '';
      var msg = '';
      if (action === 'steward') {
        msg = '管家已处理 ' + n(res.handled) + ' 条（接受 ' + n(res.accepted) + '、忽略 ' + n(res.dismissed) + '）';
        var leftN = (res.left || []).length, failN = (res.failed || []).length;
        if (leftN) msg += '，' + leftN + ' 条未处理继续留在列表';
        if (failN) msg += '，' + failN + ' 条处理失败';
        msg += (res.ai && res.ai.mock ? '（mock 演练，未联网）' : '') + '；决定已记入账本';
      } else if (action === 'delete') {
        msg = '已删除 ' + n(res.deleted) + ' 条待复核建议（未改动任何原子与原文）';
        var sk = (res.skipped || []).length;
        if (sk) msg += '；' + sk + ' 条因已被处理或不存在而跳过';
      } else {
        var d = n(res.done), f = (res.failed || []).length;
        msg = (action === 'accept' ? '已全部通过 ' : '已全部忽略 ') + d + ' 条候选';
        if (f) msg += '，' + f + ' 条未处理（可能已被处理或状态已变化）';
        msg += '；决定已记入账本';
      }
      notify(msg);
      ids.forEach(function (id) { delete s.checked[id]; });
      await loadReview();
      await loadOverview();
    } catch (e) {
      s.batchBusy = '';
      notify('批量处理失败：' + errMsg(e));
      renderReview();
    }
  }

  // ------------------------------------------------------------------ 问问归墟
  var ASK_SUGGESTIONS = ['我最近记录了哪些关于 AI 的内容？', '有哪些关键原则值得反复提醒自己？', '关于数据与隐私，我保存了哪些观点？'];
  var ASK_STATUS = { ok: '已得到回答', blocked: '已阻止外发', error: '调用未完成' };
  function askAi() { return (M.overview && M.overview.ai) || {}; }
  function askIsAi() { return M.ask.mode === 'ai'; }
  async function loadAsk() {
    var s = M.ask;
    var seq = ++s.seq;
    s.loading = true; s.error = '';
    if (M.tab === 'ask') renderAsk();
    try {
      var rows = await api('/mind/asks?limit=30', 'GET', null, 20000);
      if (seq !== s.seq) return;
      s.history = Array.isArray(rows) ? rows : [];
      s.loaded = true;
    } catch (e) {
      if (seq !== s.seq) return;
      s.error = errMsg(e);
    } finally {
      if (seq === s.seq) {
        s.loading = false;
        if (M.tab === 'ask') renderAsk();
      }
    }
  }
  function setAskMode(mode) {
    var s = M.ask; if (mode !== 'local' && mode !== 'ai') return;
    if (mode === 'ai' && !askAi().can_call) {
      var why = askAi().not_ready_reasons;
      notify('AI 当前不可调用：' + (Array.isArray(why) && why.length ? why.join('；') : '请先在设置中配置并授权'));
      return;
    }
    s.mode = mode; s.submitError = ''; s.inputError = '';
    renderAsk();
    var ta = document.getElementById('mxAskInput');
    if (ta) { try { ta.focus({ preventScroll: true }); } catch (e) { ta.focus(); } }
  }
  function askSuggest(text) {
    M.ask.question = text; M.ask.inputError = ''; M.ask.submitError = '';
    renderAsk();
    var ta = document.getElementById('mxAskInput');
    if (ta) { ta.focus(); }
  }
  function askHistoryRow(r) {
    var cur = M.ask.result && M.ask.result.id === r.id;
    var mode = r.mode === 'ai' ? 'AI' : '本地';
    var status = r.status === 'blocked' ? '已阻止' : (r.status === 'error' ? '未完成' : (r.provider ? mode + '回答' : '未命中'));
    var count = Array.isArray(r.citations) ? r.citations.length : 0;
    return '<button type="button" class="mx-past-row' + (cur ? ' is-current' : '') + '" data-mx-action="ask-history" data-ask-id="' + H(r.id) + '" aria-current="' + (cur ? 'true' : 'false') + '">' +
      I(r.mode === 'ai' ? 'sparkle' : 'search') + '<span class="mx-past-main"><span class="mx-past-q">' + H(r.question || '（未记录问题）') + '</span>' +
      '<span class="mx-past-sub"><span>' + H(status) + '</span><span>·</span><span>' + H(fmt(r.created_at)) + '</span>' +
      (count ? '<span>· ' + count + ' 条证据</span>' : '') + (r.saved_thought_id ? '<span>· 已沉淀</span>' : '') + '</span></span>' + I('chevron-right') + '</button>';
  }
  function renderAsk() {
    var v = document.getElementById('mxView'); if (!v) return;
    var s = M.ask; var ai = askAi();
    var intro = '<div class="mx-tab-intro"><div><div class="mx-eyebrow">ASK · 有据可循，才值得相信</div><h2>问问归墟，它记得你写过的</h2>' +
      '<p>先在本地活跃原子里检索证据。想让 AI 帮你归纳，必须同时完成模型配置与出站授权；AI 只收到公开原子，答案可以反馈、也可以由你沉淀为思想卡。</p>' +
      '<p class="mx-ask-unified-hint">' + I('sparkle') + '想查整个知识库的条目、或换一种问法？用统一入口 <button type="button" class="mx-link-btn" data-mx-action="open-unified-ask">问归墟（右侧抽屉）</button>：一个入口，两种模式 —— <b>条目检索</b> 查整库条目，<b>原子精答</b> 只查这里的活跃原子。</p></div></div>';
    var modeLocalOn = !askIsAi(); var aiReady = !!ai.can_call;
    var aiBtn = '<button type="button" class="mx-mode-btn' + (!modeLocalOn ? ' on' : '') + '" aria-pressed="' + (!modeLocalOn ? 'true' : 'false') + '" data-mx-action="ask-mode" data-mode="ai">' + I('sparkle') + '受控 AI<small>' + (aiReady ? '可用' : '未就绪') + '</small></button>';
    var hint = '';
    if (!modeLocalOn) {
      if (aiReady) {
        hint = '<div class="mx-ai-hint">' + I('shield') + '<span>AI 模式只读取<b>公开原子</b>；受保护、敏感或非公开资料不会出网。当前为 ' + H(ai.model || '已配置模型') + (ai.is_mock ? '（mock 演练，不访问网络）' : '') + '，回答是 AI 推断，请以引用原文为准。</span></div>';
      } else {
        var why = Array.isArray(ai.not_ready_reasons) && ai.not_ready_reasons.length ? ai.not_ready_reasons.join('；') : '尚未完成模型配置与出站授权';
        hint = '<div class="mx-ai-hint">' + I('lock') + '<span>AI 目前不可调用：' + H(why) + '。可以先切回本地检索，或到 <button type="button" class="mx-link-btn" data-mx-action="open-settings">设置</button> 查看授权状态。</span></div>';
      }
    }
    var askCard = '<form class="mx-ask-card" id="mxAskForm" autocomplete="off"><div class="mx-ask-label">' + I('note') + '向你的知识库提问</div>' +
      '<div class="mx-ask-field"><textarea class="mx-ask-input" id="mxAskInput" maxlength="2000" rows="3" aria-label="你的问题" aria-describedby="mxAskError" placeholder="例如：关于把知识库做成活系统，我自己写过什么？" ' + (s.busy ? 'disabled ' : '') + '>' + H(s.question) + '</textarea></div>' +
      (s.inputError ? '<div class="mx-form-error" id="mxAskError" role="alert">' + H(s.inputError) + '</div>' : '<div class="mx-form-error" id="mxAskError" role="alert"></div>') +
      '<div class="mx-ask-bar"><div class="mx-mode-switch" role="group" aria-label="回答模式">' +
      '<button type="button" class="mx-mode-btn' + (modeLocalOn ? ' on' : '') + '" aria-pressed="' + (modeLocalOn ? 'true' : 'false') + '" data-mx-action="ask-mode" data-mode="local">' + I('shield') + '本地检索<small>不调用 AI</small></button>' + aiBtn + '</div>' +
      '<div class="mx-ask-right"><span class="mx-ask-enter-hint">Enter 提交 · Shift+Enter 换行</span><button type="submit" class="mx-btn mx-btn-primary" id="mxAskSubmit"' + (s.busy ? ' disabled' : '') + '>' +
      (s.busy ? spinner() + (askIsAi() ? 'AI 正在读证据…' : '正在检索…') : I('search') + '问一问') + '</button></div></div>' + hint +
      '<p class="mx-privacy-line">' + I('lock') + '问题与命中片段只在本地检索模式下留在本机；AI 调用受总开关、出站授权、敏感过滤与每日预算共同约束。</p>' +
      '<div class="mx-suggest-row"><span>试试问</span>' + ASK_SUGGESTIONS.map(function (q) { return '<button type="button" class="mx-suggest" data-mx-action="ask-suggest" data-question="' + H(q) + '"' + (s.busy ? ' disabled' : '') + '>' + H(q) + '</button>'; }).join('') + '</div></form>';
    var answerZone = '';
    if (s.busy) {
      answerZone = '<div class="mx-answer is-loading" role="status" aria-live="polite">' + spinner() + '<p>' + (askIsAi() ? '正在核对公开证据，请稍候…' : '正在翻找活跃原子与保留的思想卡…') + '</p><small>' + (askIsAi() ? '只有公开原子会进入模型上下文' : '只做本地词面检索，不联网、不调用模型') + '</small></div>';
    } else if (s.submitError) {
      answerZone = '<div class="mx-answer is-error" role="alert"><div class="mx-callout is-rose">' + I('warn') + '<span>' + H(s.submitError) + '</span></div>' +
        '<p class="mx-answer-body">问题已经保留在输入框里，你可以修改后重试。如果是授权或预算引起的提示，请检查设置。</p></div>';
    } else if (s.result) {
      answerZone = renderAnswer(s.result);
    } else if (s.loaded || s.loading) {
      answerZone = emptyState('search', '先问一个你关心的问题', '不知道从哪问起？可以输入上面的一条示例。回答会带上可回到原文的证据，不把推断伪装成事实。', '');
    }
    var past = '';
    if (!s.loaded && s.loading) past = '<div class="mx-past"><div class="mx-past-head"><strong>过往问答</strong></div><p class="mx-past-empty">正在读取近期的问答记录…</p></div>';
    else if (s.error) past = '<div class="mx-banner is-error"><span>' + I('warn') + '读取过往问答失败：' + H(s.error) + '</span><button type="button" class="mx-link-btn" data-mx-action="retry-tab">再试一次 ' + I('chevron-right') + '</button></div>';
    else if (s.history.length) past = '<div class="mx-past"><div class="mx-past-head"><strong>过往问答</strong><span class="mx-thought-note-line">' + I('clock') + '最近 30 条 · 点击回看回答与引用</span></div>' + s.history.map(askHistoryRow).join('') + '</div>';
    v.innerHTML = intro + '<div class="mx-ask-layout">' + askCard + '<div id="mxAskAnswerZone" aria-live="polite">' + answerZone + '</div>' + past + '</div>';
    var ta = document.getElementById('mxAskInput');
    if (ta) {
      try { ta.setSelectionRange(ta.value.length, ta.value.length); } catch (e) { /* 某些浏览器在 disabled 时不允许设光标 */ }
    }
  }
  function answerBodyHtml(r) {
    var raw = String(r.answer || '');
    if (!raw) return '<p class="mx-answer-body">这次没有得到可用的回答。' + (r.warning ? '原因见上方提示。' : '') + '</p>';
    var withRefs = H(raw).replace(/\[(\d{1,2})\]/g, function (m, no) {
      return '<span class="mx-cite-ref" aria-label="证据 ' + H(no) + '">[' + H(no) + ']</span>';
    });
    return '<p class="mx-answer-body">' + withRefs + '</p>';
  }
  function renderCitations(r) {
    var cs = Array.isArray(r.citations) ? r.citations : [];
    if (!cs.length) return '';
    return '<div class="mx-citations"><div class="mx-citations-title">' + I('book') + '证据原句 · ' + cs.length + ' 处，可回原文核对</div>' +
      cs.map(function (c, idx) {
        var sourceBits = '<span>' + I('doc') + ' ' + H(c.title || '未知来源') + '</span>';
        if (c.version) sourceBits += '<span>· v' + H(c.version) + '</span>';
        if (c.item_id) sourceBits += '<button type="button" class="mx-link-btn" data-mx-action="ev-open" data-item-id="' + H(c.item_id) + '">打开原文 ' + I('chevron-right') + '</button>';
        return '<div class="mx-citation" data-cite-num="' + (idx + 1) + '"><span class="mx-citation-no">' + (idx + 1) + '</span><div class="mx-citation-body"><p class="mx-citation-text">' + H(c.quote || c.text || '') + '</p>' +
          '<div class="mx-citation-source">' + sourceBits + '</div></div></div>';
      }).join('') + '</div>';
  }
  function renderAnswer(r) {
    var status = r.status || 'ok'; var modeAi = r.mode === 'ai'; var isOk = status === 'ok';
    var cls = 'mx-answer' + (isOk ? (modeAi && r.provider ? ' is-ai' : '') : (status === 'blocked' ? ' is-blocked' : ' is-error'));
    var provider = r.provider ? (r.provider === 'local' ? '本地检索 · 未调用模型' : (r.provider === 'mock' ? '本地 mock 演练 · 未访问网络' : r.provider + (r.model ? ' / ' + r.model : ''))) : '未调用模型';
    var meta = '<div class="mx-answer-meta"><span>' + H(provider) + '</span>' + (r.mode === 'ai' ? '<span>· AI 模式</span>' : '<span>· 本地模式</span>') +
      (n(r.tokens) ? '<span>· ' + n(r.tokens) + ' tokens</span>' : '') + '<span>· ' + H(fmt(r.created_at)) + '</span>' + (!isOk && r.error_code ? '<span>· ' + H(r.error_code) + '</span>' : '') + '</div>';
    var callout = '';
    if (r.warning) {
      var ccls = status === 'error' ? ' is-rose' : (status === 'blocked' ? '' : (modeAi && r.provider ? ' is-safe' : ''));
      callout = '<div class="mx-callout' + ccls + '">' + I(status === 'error' ? 'warn' : (status === 'blocked' ? 'shield' : 'info')) + '<span>' + H(r.warning) + '</span></div>';
    } else if (!isOk) {
      callout = '<div class="mx-callout' + (status === 'error' ? ' is-rose' : '') + '">' + I('shield') + '<span>' + (status === 'blocked' ? '这次没有调用模型：证据涉及不宜外发的资料。' : 'AI 调用没有完成，没有生成回答。') + '</span></div>';
    }
    var actions = '';
    if (isOk) {
      var fb = r.feedback || '';
      actions += '<div class="mx-feedback-group"><span>这次回答</span>' + ASK_FEEDBACK.map(function (x) {
        return '<button type="button" class="mx-fb-btn' + (fb === x[0] ? ' on' : '') + '" aria-pressed="' + (fb === x[0] ? 'true' : 'false') + '" data-mx-action="ask-feedback" data-feedback="' + x[0] + '"' + (M.ask.feedbackBusy ? ' disabled' : '') + '>' + x[1] + '</button>';
      }).join('') + '</div><span class="mx-spacer"></span>';
      if (r.saved_thought_id) actions += '<button type="button" class="mx-btn mx-btn-soft mx-btn-sm" data-mx-action="ask-saved-thought" data-thought-id="' + H(r.saved_thought_id) + '">' + I('sparkle') + '已沉淀，去思想卡 ' + I('chevron-right') + '</button>';
      else if (r.provider) actions += '<button type="button" class="mx-btn mx-btn-soft mx-btn-sm" data-mx-action="ask-save"' + (M.ask.saveBusy ? ' disabled' : '') + '>' + (M.ask.saveBusy ? spinner() + '沉淀中…' : I('sparkle') + '沉淀为思想卡') + '</button>';
      actions = '<div class="mx-answer-actions">' + actions + '</div>';
    } else if (modeAi && status === 'blocked') {
      actions = '<div class="mx-answer-actions"><span class="mx-feedback-group">这些资料可以只在本地查看，不会出网</span><span class="mx-spacer"></span><button type="button" class="mx-btn mx-btn-primary mx-btn-sm" data-mx-action="ask-use-local">' + I('shield') + '改用本地检索</button></div>';
    } else if (modeAi && status === 'error') {
      actions = '<div class="mx-answer-actions"><span class="mx-feedback-group">可以稍后重试，或先用本地证据</span><span class="mx-spacer"></span><button type="button" class="mx-btn mx-btn-soft mx-btn-sm" data-mx-action="ask-use-local">' + I('shield') + '改用本地检索</button><button type="button" class="mx-btn mx-btn-primary mx-btn-sm" data-mx-action="ask-retry">' + I('refresh') + '重试 AI 回答</button></div>';
    }
    return '<article class="' + cls + '"><div class="mx-answer-head"><h3 class="mx-answer-q">' + H(r.question || '我的问题') + '</h3>' +
      (r.status === 'blocked' ? '<span class="mx-status-pill mx-status-archived">' + ASK_STATUS[status] + '</span>' : (r.status === 'error' ? '<span class="mx-status-pill mx-status-rejected">' + ASK_STATUS[status] + '</span>' : '')) + '</div>' + meta + callout + answerBodyHtml(r) +
      actions + renderCitations(r) + '</article>';
  }
  function askHistoryPick(id) {
    var s = M.ask; var r = s.history.filter(function (x) { return x.id === id; })[0]; if (!r) return;
    s.result = r; s.question = r.question || ''; s.submitError = ''; s.inputError = ''; s.error = '';
    renderAsk();
    var zone = document.getElementById('mxAskAnswerZone');
    if (zone) { try { zone.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); } catch (e) { zone.scrollIntoView(false); } }
  }
  async function submitAsk(forceMode) {
    var s = M.ask;
    if (s.busy) return;
    var input = document.getElementById('mxAskInput');
    if (input) s.question = input.value;
    var q = String(s.question || '').trim();
    s.inputError = ''; s.submitError = '';
    if (!q) {
      s.inputError = '请先写下你的问题。';
      renderAsk();
      var emptyInput = document.getElementById('mxAskInput'); if (emptyInput) emptyInput.focus();
      return;
    }
    s.question = q;
    if (forceMode === 'local') s.mode = 'local';
    if (s.mode === 'ai' && !askAi().can_call) {
      s.submitError = 'AI 目前不可调用：' + ((askAi().not_ready_reasons || []).join('；') || '尚未完成配置与授权') + '。可切换到本地检索。';
      renderAsk(); return;
    }
    s.busy = true; s.result = null; s.submitError = ''; s.feedbackBusy = false; s.saveBusy = false;
    renderAsk();
    try {
      var res = await api('/mind/ask', 'POST', { question: q, mode: s.mode }, 120000);
      s.result = res;
      s.history = [res].concat(s.history.filter(function (x) { return x.id !== res.id; })).slice(0, 30);
      s.loaded = true;
    } catch (e) {
      s.submitError = errMsg(e);
      s.error = '';
    } finally {
      s.busy = false;
      if (M.tab === 'ask') renderAsk();
      loadOverview();
    }
  }
  function syncAskRecord(row) {
    var s = M.ask;
    if (s.result && s.result.id === row.id) s.result = row;
    s.history = s.history.map(function (x) { return x.id === row.id ? row : x; });
  }
  async function askFeedback(value) {
    var s = M.ask; var r = s.result;
    if (!r || !r.id || s.feedbackBusy || !r.provider) return;
    var next = (r.feedback || '') === value ? '' : value;
    var note = next ? (r.feedback_note || '') : '';
    if (next === 'wrong' && value !== (r.feedback || '')) {
      var answer = await mxAsk({ title: '标记为“答错了”？', text: '反馈只会记在这条问答上，方便你以后回看哪里需要修正；不会自动修改知识或回答。', confirmText: '提交反馈', icon: 'pencil', withReason: true, reasonLabel: '哪里不对（建议填写）', reasonPlaceholder: '例如：引用与结论对不上，或证据已经过时' });
      if (!answer) return;
      note = answer.reason || '';
    }
    s.feedbackBusy = true; if (M.tab === 'ask') renderAsk();
    try {
      var row = await api('/mind/asks/' + encodeURIComponent(r.id) + '/feedback', 'POST', { feedback: next, note: note }, 20000);
      syncAskRecord(row); notify(next ? '已记下反馈' : '已清空这条反馈');
    } catch (e) { notify('反馈未保存：' + errMsg(e)); }
    finally { s.feedbackBusy = false; if (M.tab === 'ask') renderAsk(); }
  }
  async function saveAskAsThought() {
    var s = M.ask; var r = s.result;
    if (!r || !r.id || s.saveBusy) return;
    s.saveBusy = true; if (M.tab === 'ask') renderAsk();
    try {
      var out = await api('/mind/asks/' + encodeURIComponent(r.id) + '/save', 'POST', {}, 30000);
      r.saved_thought_id = out.thought_id;
      syncAskRecord(r);
      M.thoughts.loaded = false;
      M.thoughts.open.add(out.thought_id);
      notify(out.already_saved ? '这条回答已经沉淀过了' : '已由你保留为思想卡，可在“思想卡”查看');
      await loadOverview();
    } catch (e) { notify('未能沉淀：' + errMsg(e)); }
    finally { s.saveBusy = false; if (M.tab === 'ask') renderAsk(); }
  }
  async function openSavedThought(thoughtId) {
    var t = M.thoughts;
    if (thoughtId) t.open.add(thoughtId);
    t.filter = 'all'; t.loaded = false; t.error = '';
    var from = M.tab;
    if (from !== 'thoughts') await switchTab('thoughts');
    else await loadThoughts();
    if (thoughtId) {
      setTimeout(function () {
        var card = $all('[data-thought-id]').filter(function (x) { return x.getAttribute('data-thought-id') === thoughtId; })[0];
        if (card) { try { card.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch (e) { card.scrollIntoView(); } }
      }, 50);
    }
  }

  // ------------------------------------------------------------------ 思想卡 / 夜读
  var THOUGHT_FILTERS = [['all', '全部'], ['new', '待读'], ['kept', '保留'], ['rejected', '拒绝'], ['archived', '归档']];
  var THOUGHT_NEXT = {
    'new': [['kept', '保留'], ['rejected', '拒绝'], ['archived', '归档']],
    'kept': [['archived', '归档'], ['rejected', '拒绝']],
    'rejected': [['kept', '保留'], ['archived', '归档']],
    'archived': [['new', '恢复待读'], ['kept', '保留']]
  };
  async function loadThoughts() {
    var s = M.thoughts;
    var seq = ++s.seq;
    s.loading = true; s.error = '';
    if (!s.loaded && M.tab === 'thoughts') renderThoughts();
    try {
      var rows = await api('/mind/thoughts?status=' + encodeURIComponent(s.filter) + '&limit=100', 'GET', null, 20000);
      if (seq !== s.seq) return;
      s.items = Array.isArray(rows) ? rows : [];
      s.loaded = true;
    } catch (e) {
      if (seq !== s.seq) return;
      s.error = errMsg(e);
    } finally {
      if (seq === s.seq) {
        s.loading = false;
        if (M.tab === 'thoughts') renderThoughts();
      }
    }
  }
  function setThoughtFilter(filter) {
    var s = M.thoughts;
    if (!THOUGHT_FILTERS.some(function (x) { return x[0] === filter; })) return;
    if (s.filter === filter && s.loaded) return;
    s.filter = filter; s.loaded = false; s.error = ''; s.items = [];
    renderThoughts();
    loadThoughts();
  }
  function dreamReady() {
    var ai = askAi();
    return !!(ai.can_call && ai.allow_dream !== false);
  }
  function thoughtOriginBadge(r) {
    if (r.origin === 'ask') return '<span class="mx-origin mx-origin-ask">' + I('note') + '来自问答</span>';
    if (r.origin === 'reader') return '<span class="mx-origin mx-origin-reader">' + I('book') + '来自阅读室</span>';
    return '<span class="mx-origin mx-origin-ai">' + I('sparkle') + 'AI 夜读</span>';
  }
  function thoughtNoteValue(r) {
    var draft = M.thoughts.notes[r.id];
    return draft !== undefined ? draft : (r.feedback_note || '');
  }
  function renderThoughtCard(r) {
    var s = M.thoughts; var kind = THOUGHT_KIND[r.kind] ? r.kind : 'synthesis'; var status = r.status || 'new';
    var muted = status === 'rejected' || status === 'archived';
    var open = s.open.has(r.id);
    var notes = Array.isArray(r.premises) ? r.premises : [];
    var blocks = '';
    if (r.reasoning_summary) blocks += '<div class="mx-thought-block"><div class="mx-thought-block-label">' + I('sparkle') + '推理摘要 · AI 推断，不是事实</div><p>' + H(r.reasoning_summary) + '</p></div>';
    if (notes.length) {
      blocks += '<div class="mx-thought-block"><div class="mx-thought-block-label">' + I('layers') + '它依据的前提 · 点击可回看原子</div><div class="mx-premises">' +
        notes.map(function (p, idx) {
          var text = H(p.text || ''); var aid = p.atom_id || '';
          if (aid) return '<button type="button" class="mx-premise" data-mx-action="atom-open" data-atom-id="' + H(aid) + '" title="查看这条原子与来源证据"><span class="mx-premise-no">' + (idx + 1) + '</span><span class="mx-premise-text">' + text + '</span>' + I('chevron-right') + '</button>';
          return '<div class="mx-premise"><span class="mx-premise-no">' + (idx + 1) + '</span><span class="mx-premise-text">' + text + '</span></div>';
        }).join('') + '</div></div>';
    }
    if (r.counterpoint) blocks += '<div class="mx-thought-block is-counter"><div class="mx-thought-block-label">' + I('warn') + '可能的反方 / 容易错在哪</div><p>' + H(r.counterpoint) + '</p></div>';
    if (r.open_question) blocks += '<div class="mx-thought-block is-question"><div class="mx-thought-block-label">' + I('info') + '留给你继续想的问题</div><p>' + H(r.open_question) + '</p></div>';
    var noteBusy = s.busy === 'note:' + r.id; var draft = thoughtNoteValue(r); var dirty = s.notes[r.id] !== undefined && s.notes[r.id] !== (r.feedback_note || '');
    blocks += '<div class="mx-note-box"><label for="mxThoughtNote-' + H(r.id) + '">给自己的批注（可选，最多 500 字）</label>' +
      '<textarea class="mx-note-input" id="mxThoughtNote-' + H(r.id) + '" maxlength="500" rows="2" data-thought-note="' + H(r.id) + '" placeholder="想到什么、同意或不同意哪一点、之后想怎么验证…">' + H(draft) + '</textarea>' +
      '<div class="mx-note-foot"><small>' + (dirty ? '批注有改动，尚未保存' : (r.feedback_note ? '批注已保存' : '批注只属于你，不会被当作已证实知识')) + '</small><button type="button" class="mx-btn mx-btn-soft mx-btn-sm" data-mx-action="thought-note-save" data-thought-id="' + H(r.id) + '"' + (noteBusy ? ' disabled' : '') + '>' +
      (noteBusy ? spinner() + '保存中…' : I('check') + '保存批注') + '</button></div></div>';
    if (!blocks) blocks = '<p class="mx-detail-note">这条想法没有附带更多推理细节。</p>';
    var fb = r.feedback || ''; var fbBusy = s.busy === 'feedback:' + r.id; var statusBusy = s.busy === 'status:' + r.id;
    var feedback = '<div class="mx-feedback-group is-thought"><span>它让我觉得</span>' + THOUGHT_FEEDBACK.map(function (x) {
      return '<button type="button" class="mx-fb-btn' + (fb === x[0] ? ' on' : '') + '" aria-pressed="' + (fb === x[0] ? 'true' : 'false') + '" data-mx-action="thought-feedback" data-thought-id="' + H(r.id) + '" data-feedback="' + x[0] + '"' + (fbBusy ? ' disabled' : '') + '>' + x[1] + '</button>';
    }).join('') + '</div>';
    var decisions = '<div class="mx-thought-decisions">' + (THOUGHT_NEXT[status] || THOUGHT_NEXT.new).map(function (x) {
      var keep = x[0] === 'kept'; var restore = x[0] === 'new'; var ic = keep ? 'check' : (x[0] === 'rejected' ? 'close' : (x[0] === 'archived' ? 'inbox' : 'undo'));
      return '<button type="button" class="mx-btn ' + (keep ? 'mx-btn-primary' : 'mx-btn-soft') + ' mx-btn-sm" data-mx-action="thought-status" data-thought-id="' + H(r.id) + '" data-status="' + x[0] + '"' + (statusBusy ? ' disabled' : '') + '>' + I(ic) + x[1] + '</button>';
    }).join('') + '</div>';
    // v0.30 项5：思想卡出口 —— 存入知识库 / 转成任务（可重复进入对应位置）
    var savedItem = r.saved_item_id || ''; var savedTask = r.task_id || '';
    var itemBusy = s.busy === 'item:' + r.id; var taskBusy = s.busy === 'task:' + r.id;
    var exits = '<div class="mx-thought-exits">' +
      (savedItem
        ? '<button type="button" class="mx-btn mx-btn-soft mx-btn-sm" data-mx-action="thought-open-item" data-item-id="' + H(savedItem) + '">' + I('book') + '已存入知识库 · 打开</button>'
        : '<button type="button" class="mx-btn mx-btn-soft mx-btn-sm" data-mx-action="thought-save-item" data-thought-id="' + H(r.id) + '" title="把这张思想卡存成一条知识库条目（分类：思想卡）"' + (itemBusy ? ' disabled' : '') + '>' + (itemBusy ? spinner() + '存入中…' : I('book') + '存入知识库') + '</button>') +
      (savedTask
        ? '<button type="button" class="mx-btn mx-btn-quiet mx-btn-sm" data-mx-action="thought-open-task" data-task-id="' + H(savedTask) + '">' + I('board') + '已转任务 · 看板</button>'
        : '<button type="button" class="mx-btn mx-btn-soft mx-btn-sm" data-mx-action="thought-to-task" data-thought-id="' + H(r.id) + '" title="转成任务看板里的草案，带思想卡来源"' + (taskBusy ? ' disabled' : '') + '>' + (taskBusy ? spinner() + '转任务中…' : I('board') + '转成任务') + '</button>') +
      '</div>';
    return '<article class="mx-thought-card mx-th-' + kind + (muted ? ' is-muted' : '') + '" data-thought-id="' + H(r.id) + '">' +
      '<div class="mx-thought-head"><div class="mx-thought-badges">' + thoughtOriginBadge(r) + '<span class="mx-pill mx-pill-ghost">' + H(THOUGHT_KIND[r.kind] || '思想') + '</span><span class="mx-status-pill mx-status-' + H(status) + '">' + H(THOUGHT_STATUS[status] || status) + '</span></div>' +
      '<span class="mx-thought-date">' + I('clock') + ' ' + H(fmt(r.created_at)) + '</span></div>' +
      '<h3 class="mx-thought-title">' + H(r.title || '一条还没有标题的想法') + '</h3><p class="mx-thought-one">' + H(r.one_sentence || '') + '</p>' +
      '<details class="mx-thought-more" data-thought-details="' + H(r.id) + '"' + (open ? ' open' : '') + '><summary>' + I('chevron-right') + '展开前提、推理、反方与开放问题</summary>' +
      '<div class="mx-thought-expand">' + blocks + '</div></details>' +
      '<div class="mx-thought-actions">' + feedback + decisions + '</div>' + exits + '</article>';
  }
  function renderThoughts() {
    var v = document.getElementById('mxView'); if (!v) return;
    var s = M.thoughts; var ov = M.overview || {}; var counts = ov.counts || {};
    var intro = '<div class="mx-tab-intro"><div><div class="mx-eyebrow">THOUGHTS · 不是事实，是值得再想的东西</div><h2>有些想法，值得再想一遍</h2>' +
      '<p>这里放的是 AI 的联想与提问，以及你从问答里主动沉淀的回答。它们与事实原子分开保管；只有你亲自保留，才会被当作值得带走的思考。</p></div>' +
      '<div class="mx-count-stamp"><b>' + n(counts.thoughts_new) + '</b><span>条新思想待读</span></div></div>';
    var ai = askAi(); var ready = dreamReady();
    var dreamState = s.dreaming ? '归墟正在夜读…' : (ready ? (ai.is_mock ? '现在用 mock 演练一次' : '现在让它想一想') : '查看未开启的原因');
    var dreamCopy = ready ? '它只读取公开、活跃的原子，试着提出综合、反方视角或一个值得继续追问的问题。新思想先以待读出现，不会写回事实；当前预算还可用于本次演练。' :
      '主动夜读需要先启用 AI、授权出站与夜读，并确认今日预算。受保护、敏感或非公开资料不会被读取或发送到模型。';
    var banner = '<section class="mx-dream-banner"><div class="mx-dream-copy"><span class="mx-dream-icon">' + I('sparkle') + '</span><div><h3>夜深了，让知识自己想一想</h3><p>' + dreamCopy + '</p></div></div>' +
      '<button type="button" class="mx-btn ' + (ready ? 'mx-btn-light' : 'mx-btn-on-dark') + '" data-mx-action="thought-dream"' + (s.dreaming ? ' disabled' : '') + '>' + (s.dreaming ? spinner() + '夜读中，可能需要一点时间…' : I(ready ? 'sparkle' : 'lock') + H(dreamState)) + '</button></section>';
    var notice = '';
    if (s.notice) notice = '<div class="mx-callout ' + (s.noticeError ? 'is-rose' : 'is-safe') + '" role="status">' + I(s.noticeError ? 'warn' : 'info') + '<span>' + H(s.notice) + '</span></div>';
    var chips = '<div class="mx-chips" aria-label="按思想状态筛选">' + THOUGHT_FILTERS.map(function (x) {
      var extra = x[0] === 'new' ? '<small>' + n(counts.thoughts_new) + '</small>' : (x[0] === 'kept' ? '<small>' + n(counts.thoughts_kept) + '</small>' : '');
      return '<button type="button" class="mx-chip' + (s.filter === x[0] ? ' on' : '') + '" data-mx-action="thought-filter" data-filter="' + x[0] + '">' + x[1] + extra + '</button>';
    }).join('') + '</div>';
    var toolbar = '<div class="mx-thought-filters">' + chips + '<span class="mx-thought-note-line">' + I('shield') + '接受、拒绝、归档都只改思想卡状态，随时可改回</span></div>';
    var body = '';
    if (s.error) body += '<div class="mx-banner is-error"><span>' + I('warn') + H(s.error) + '</span><button type="button" class="mx-link-btn" data-mx-action="retry-tab">再试一次 ' + I('chevron-right') + '</button></div>';
    if (!s.loaded && s.loading) body += skeletonView();
    else if (s.loaded) {
      if (!s.items.length) {
        var emptyTitle = s.filter === 'all' ? '这里还很安静，想法正在路上' : '这个分类暂时是空的';
        var emptyText = s.filter === 'all' ? '夜读生成的新思想，或你从问答里沉淀的回答，会出现在这里。触发一次夜读，或者先去问归墟一个问题。' : '换一个筛选看看，或者触发一次新的夜读。';
        body += emptyState('sparkle', emptyTitle, emptyText, '<button type="button" class="mx-btn mx-btn-soft" data-mx-action="ask-open-tab">' + I('search') + '去问问归墟</button>' +
          (s.filter !== 'all' ? '<button type="button" class="mx-btn mx-btn-soft" data-mx-action="thought-filter" data-filter="all">' + I('layers') + '查看全部思想</button>' : ''));
      } else body += '<div class="mx-thought-list">' + s.items.map(renderThoughtCard).join('') + '</div>';
    }
    v.innerHTML = intro + banner + notice + toolbar + body;
  }
  function replaceThought(row) {
    var s = M.thoughts;
    if (s.filter !== 'all' && row.status !== s.filter) {
      s.items = s.items.filter(function (x) { return x.id !== row.id; });
    } else {
      var found = false;
      s.items = s.items.map(function (x) { if (x.id === row.id) { found = true; return row; } return x; });
      if (!found) s.items.push(row);
    }
  }
  async function setThoughtStatus(thoughtId, status) {
    var s = M.thoughts;
    if (!thoughtId || s.busy || !THOUGHT_STATUS[status]) return;
    var old = s.items.filter(function (x) { return x.id === thoughtId; })[0]; if (!old) return;
    s.busy = 'status:' + thoughtId; renderThoughts();
    try {
      var row = await api('/mind/thoughts/' + encodeURIComponent(thoughtId), 'PATCH', { status: status }, 20000);
      replaceThought(row);
      s.busy = '';
      notify(status === 'kept' ? '已保留这条思想；它可参与本地问答检索' : (status === 'rejected' ? '已拒绝；它会从保留与检索中移开，仍可改回' : (status === 'archived' ? '已归档；仍保留在账本里，可随时恢复' : '已恢复为待读')));
      renderThoughts();
      await loadOverview();
      await loadThoughts();
    } catch (e) {
      s.busy = ''; notify('状态没有改成：' + errMsg(e)); renderThoughts();
    }
  }
  async function setThoughtFeedback(thoughtId, value) {
    var s = M.thoughts;
    if (!thoughtId || s.busy || !THOUGHT_FEEDBACK.some(function (x) { return x[0] === value; })) return;
    var old = s.items.filter(function (x) { return x.id === thoughtId; })[0]; if (!old) return;
    var next = (old.feedback || '') === value ? '' : value;
    s.busy = 'feedback:' + thoughtId; renderThoughts();
    try {
      var row = await api('/mind/thoughts/' + encodeURIComponent(thoughtId), 'PATCH', { feedback: next }, 20000);
      replaceThought(row); s.busy = '';
      notify(next ? '已记下你对这条想法的感受' : '已清空感受');
      renderThoughts();
    } catch (e) { s.busy = ''; notify('感受未保存：' + errMsg(e)); renderThoughts(); }
  }
  async function saveThoughtNote(thoughtId) {
    var s = M.thoughts;
    if (!thoughtId || s.busy) return;
    var el = $all('[data-thought-note]').filter(function (x) { return x.getAttribute('data-thought-note') === thoughtId; })[0];
    if (!el) return;
    var note = String(el.value || '').trim().slice(0, 500);
    s.busy = 'note:' + thoughtId; s.notes[thoughtId] = el.value; renderThoughts();
    try {
      var row = await api('/mind/thoughts/' + encodeURIComponent(thoughtId), 'PATCH', { note: note }, 20000);
      delete s.notes[thoughtId];
      replaceThought(row); s.busy = '';
      notify(note ? '批注已保存' : '已清空批注');
      renderThoughts();
    } catch (e) { s.busy = ''; notify('批注未保存：' + errMsg(e)); renderThoughts(); }
  }
  // ---- v0.30 项5：思想卡 / 候选 的出口（存入知识库、转任务） ----
  function openTasksView() {
    if (window.GxTasks && typeof window.GxTasks.open === 'function') {
      try { window.GxTasks.open(); return true; } catch (e) { /* 回退到视图切换 */ }
    }
    if (typeof window.switchView === 'function') { try { window.switchView('tasks'); return true; } catch (e2) { /* ignore */ } }
    return false;
  }
  async function saveThoughtItem(thoughtId) {
    var s = M.thoughts; if (!thoughtId || s.busy) return;
    s.busy = 'item:' + thoughtId; renderThoughts();
    try {
      var res = await api('/mind/thoughts/' + encodeURIComponent(thoughtId) + '/save-item', 'POST', {}, 30000);
      var row = s.items.filter(function (x) { return x.id === thoughtId; })[0];
      if (row) { row.saved_item_id = res.item_id; replaceThought(row); }
      s.busy = '';
      notify(res.already_saved ? '这张思想卡已经存入过知识库（条目 ' + res.item_id + '）' : '已存为知识库条目（分类：思想卡），可到资料库继续编辑');
      renderThoughts();
      await loadOverview();
    } catch (e) { s.busy = ''; notify('未能存入知识库：' + errMsg(e)); renderThoughts(); }
  }
  async function thoughtToTask(thoughtId) {
    var s = M.thoughts; if (!thoughtId || s.busy) return;
    var t = s.items.filter(function (x) { return x.id === thoughtId; })[0];
    var ans = await mxAsk({ title: '把这张思想卡转成任务草案？', text: '会在「任务看板 › 待办列顶部」新建一条草案，标题「跟进：' + ((t && t.title) || '一条思想') + '」，目标里附上它的一句话、推理摘要与待验证的问题，来源记录这张思想卡。草案确认入列后才进入工作流。', confirmText: '转为任务草案', icon: 'board' });
    if (!ans) return;
    s.busy = 'task:' + thoughtId; renderThoughts();
    try {
      var res = await api('/mind/thoughts/' + encodeURIComponent(thoughtId) + '/to-task', 'POST', {}, 30000);
      var row = s.items.filter(function (x) { return x.id === thoughtId; })[0];
      if (row) { row.task_id = res.task_id; replaceThought(row); }
      s.busy = '';
      notify(res.already_created ? '这张思想卡已经转过任务了，可在任务看板查看' : '已转为任务草案（任务看板 › 待办列顶部）');
      renderThoughts();
      if (window.GxTasks && typeof window.GxTasks.refreshBadge === 'function') window.GxTasks.refreshBadge();
      await loadOverview();
    } catch (e) { s.busy = ''; notify('未能转为任务：' + errMsg(e)); renderThoughts(); }
  }
  async function candidateToTask(candidateId) {
    var s = M.review; if (!candidateId || s.busy || s.batchBusy) return;
    var c = (s.items || []).filter(function (x) { return x.id === candidateId; })[0]; if (!c) return;
    var ans = await mxAsk({ title: '把这条候选转成任务草案？', text: '会在「任务看板 › 待办列顶部」新建一条草案，标题「跟进：' + (c.title || '一条候选') + '」，目标里附上候选说明与证据线索，来源记录这条候选；候选本身保持待复核，不会被自动处理。', confirmText: '转为任务草案', icon: 'board' });
    if (!ans) return;
    s.busy = 'task:' + candidateId; renderReview();
    try {
      var res = await api('/mind/candidates/' + encodeURIComponent(candidateId) + '/to-task', 'POST', {}, 30000);
      s.busy = '';
      notify(res.already_created ? '这条候选已经转过任务了，可在任务看板查看' : '已转为任务草案（任务看板 › 待办列顶部）');
      renderReview();
      if (window.GxTasks && typeof window.GxTasks.refreshBadge === 'function') window.GxTasks.refreshBadge();
      await loadOverview();
    } catch (e) { s.busy = ''; notify('未能转为任务：' + errMsg(e)); renderReview(); }
  }
  function openUnifiedAsk() {
    if (window.GxAsk && typeof window.GxAsk.open === 'function') { window.GxAsk.open(''); return; }
    notify('统一问归墟入口暂不可用：请刷新页面后重试');
  }

  async function runDream() {
    var s = M.thoughts; if (s.dreaming) return;
    var ai = askAi();
    if (!dreamReady()) {
      var why = Array.isArray(ai.not_ready_reasons) && ai.not_ready_reasons.length ? ai.not_ready_reasons.join('；') : '';
      if (!why && ai.allow_dream === false) why = '夜间思考授权未开启';
      s.notice = 'AI 夜读目前不可用：' + (why || '请先在设置中完成模型配置、出站授权与夜读授权，并检查今日预算') + '。';
      s.noticeError = true; renderThoughts(); notify(s.notice);
      return;
    }
    s.dreaming = true; s.notice = ''; s.noticeError = false; renderThoughts();
    try {
      var res = await api('/mind/thoughts/dream', 'POST', {}, 240000);
      var created = n(res.created);
      s.dreaming = false;
      s.notice = created ? ((n(res.note ? 1 : 0) && res.note) ? res.note : ('这次留下了 ' + created + ' 条待读思想；它们只是推断或问题，不会写回事实。')) : (res.message || res.note || '这次没有生成新的思想，可以补充更多公开资料后再试。');
      s.noticeError = false;
      notify(created ? '夜读带回了 ' + created + ' 条新思想，先交由你定夺' : '这次夜读没有生成新的思想');
      if (created) { s.filter = 'all'; s.loaded = false; s.items = []; await loadThoughts(); }
      else renderThoughts();
      await loadOverview();
    } catch (e) {
      s.dreaming = false; s.notice = '夜读未完成：' + errMsg(e); s.noticeError = true;
      renderThoughts(); notify(s.notice);
      loadOverview();
    }
  }

  // ------------------------------------------------------------------ 设置 / AI 授权
  var CONSENT_DEFS = [
    ['enabled', '允许 AI 参与', '总开关。关闭时同时收回云端出站授权；本地扫描、检索、复核与问答继续工作，已保存的知识不受影响。'],
    ['allow_cloud', '允许公开原文出站', '明确同意把选中的公开原子片段发送给你配置的 AI 服务。受保护、敏感或非公开资料始终拦截。'],
    ['allow_dream', '允许夜读使用 AI', '到点或手动夜读时可以调用 AI，产物只进入待读。仍需总开关与出站授权都成立，并受今日预算约束。'],
    ['allow_proactive', '主动提醒', '当前版本只在站内展示提示，不会发送系统通知。此授权项预留给后续版本，暂不参与任何调用。']
  ];

  function settingsDraft(res) {
    var d = (res && res.settings) || {};
    var tm = String(d.dream_time == null ? '02:30' : d.dream_time);
    var m = /^(\d{1,2}):(\d{2})/.exec(tm);
    if (m) tm = pad2(n(m[1])) + ':' + m[2];
    return {
      watcher_enabled: !!d.watcher_enabled,
      watch_interval: String(d.watch_interval == null ? 5 : d.watch_interval),
      auto_dream: !!d.auto_dream,
      dream_time: tm,
      daily_budget: String(d.daily_budget == null ? 80000 : d.daily_budget),
      auto_archive_days: String(d.auto_archive_days == null ? 0 : d.auto_archive_days)
    };
  }
  function settingsDirty() {
    var s = M.settings;
    if (!s.data || !s.draft) return false;
    return JSON.stringify(settingsDraft(s.data)) !== JSON.stringify(s.draft);
  }
  function validateSettingsDraft(draft) {
    var ivText = String(draft.watch_interval == null ? '' : draft.watch_interval).trim();
    if (!/^\d+$/.test(ivText)) return { error: '自动对账间隔必须是 3 到 300 之间的整数秒。', field: 'mxSetting_watch_interval' };
    var iv = Number(ivText);
    if (!isFinite(iv) || iv < 3 || iv > 300) return { error: '自动对账间隔必须在 3 到 300 秒之间。', field: 'mxSetting_watch_interval' };
    var tm = String(draft.dream_time == null ? '' : draft.dream_time).trim();
    if (!/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(tm)) return { error: '夜读时间需要填写 00:00 到 23:59 之间的 HH:MM。', field: 'mxSetting_dream_time' };
    var bgText = String(draft.daily_budget == null ? '' : draft.daily_budget).trim();
    if (!/^\d+$/.test(bgText)) return { error: '每日预算必须是非负整数（单位：tokens）。', field: 'mxSetting_daily_budget' };
    var bg = Number(bgText);
    if (!isFinite(bg) || bg < 0 || bg > 10000000) return { error: '每日预算需要在 0 到 10,000,000 tokens 之间。', field: 'mxSetting_daily_budget' };
    var adText = String(draft.auto_archive_days == null ? '' : draft.auto_archive_days).trim();
    if (!/^\d+$/.test(adText)) return { error: '失据自动归档天数必须是非负整数（0 表示关闭）。', field: 'mxSetting_auto_archive_days' };
    var ad = Number(adText);
    if (!isFinite(ad) || ad < 0 || ad > 3650) return { error: '失据自动归档天数需要在 0 到 3650 之间（0 表示关闭）。', field: 'mxSetting_auto_archive_days' };
    return { value: { watcher_enabled: !!draft.watcher_enabled, watch_interval: iv, auto_dream: !!draft.auto_dream, dream_time: tm, daily_budget: bg, auto_archive_days: ad } };
  }
  function syncSettingsButtons() {
    var s = M.settings; if (!s.loaded || !s.draft) return;
    var dirty = settingsDirty(); var lock = !!(s.saving || s.busy);
    var sv = document.getElementById('mxSettingsSave');
    if (sv) {
      sv.disabled = !dirty || lock;
      sv.innerHTML = s.saving ? spinner() + '保存中…' : I('check') + '保存规则';
    }
    var rs = document.getElementById('mxSettingsReset'); if (rs) rs.disabled = !dirty || lock;
    var note = document.getElementById('mxSettingsDirty');
    if (note) note.textContent = dirty ? '有尚未保存的规则改动 · 只在本机生效' : '本地规则 · 已是最新';
    var err = document.getElementById('mxSettingsError'); if (err) err.textContent = s.saveError || '';
  }
  function paintSettings(focusSel) {
    var s = M.settings;
    var old = document.getElementById('mxSettings');
    var oldScroll = old ? old.querySelector('.mx-settings-scroll') : null;
    var top = oldScroll ? oldScroll.scrollTop : 0;
    var active = document.activeElement;
    var activeId = old && active && old.contains(active) && active.id ? active.id : '';
    var header = '<div class="mx-settings-head"><div><div class="mx-eyebrow">SETTINGS · 活知识的边界</div>' +
      '<h2 id="mxSettingsTitle" tabindex="-1">让边界清楚，再让知识生长</h2>' +
      '<p>本地规则与云端 AI 的授权分开管理；你随时可以收回，已有知识不会被改动。</p></div>' +
      '<button type="button" class="mx-iconbtn" id="mxSettingsClose" data-mx-action="settings-close" aria-label="关闭设置">' + I('close') + '</button></div>';
    var inner = '';
    if (!s.loaded) {
      if (s.error) {
        inner = '<div class="mx-settings-scroll"><div class="mx-callout is-rose">' + I('warn') + '<span>没能读取设置：' + H(s.error) + '</span></div>' +
          '<button type="button" class="mx-btn mx-btn-primary" data-mx-action="settings-retry">' + I('refresh') + '重新读取</button></div>';
      } else {
        inner = '<div class="mx-settings-scroll"><div class="mx-ai-panel tone-off"><div class="mx-ai-head"><span class="mx-ai-orb">' + spinner() + '</span>' +
          '<div class="mx-ai-head-text"><small>LOCAL SETTINGS</small><h3>正在读取本地设置…</h3></div></div>' +
          '<p>授权、自动对账与每日预算都保存在这台机器的归墟账本里。</p></div></div>';
      }
    } else {
      var d = s.data || {}; var ai = d.ai || {}; var draft = s.draft || settingsDraft(d);
      var tone = aiTone(ai); var lock = !!(s.saving || s.busy);
      var headline = tone === 'mock' ? (ai.can_call ? '演练模式已就绪' : '演练模式 · 等待你的授权') :
        (tone === 'ready' ? '云端 AI 已就绪，等你发问' : '当前只在本地工作');
      var copy = tone === 'mock' ? '本地 mock 演练不会访问网络或消耗云端费用；授权、预算与拦截规则仍会完整走一遍。' :
        (tone === 'ready' ? '模型配置与必要授权已就绪。每次 AI 回答或夜读仍受今日预算约束，产物不会直接改写事实。' :
          '目前只用本地扫描、检索与规则整理。完成下方授权并配置 AI 服务后，才可能在你的明确发问或到点时调用模型。');
      var providerLine = '<span class="mx-ai-provider">' + I('settings') + '当前服务 <b>' +
        H(ai.is_mock ? '本地 mock 演练' : (ai.provider || '未配置供应商')) + (ai.model ? ' / ' + H(ai.model) : '') + '</b>' +
        (ai.base_url_host ? '<span>· ' + H(ai.base_url_host) + '</span>' : '') +
        '<span>· 今日 ' + n(ai.used_today) + ' / ' + n(ai.daily_budget) + ' tokens</span></span>';
      var reasons = '';
      if (!ai.can_call && Array.isArray(ai.not_ready_reasons) && ai.not_ready_reasons.length) {
        reasons = '<div class="mx-ai-reasons"><b>调用还差：</b>' + H(ai.not_ready_reasons.join('；')) + '</div>';
      }
      var aiBlock = '<div class="mx-ai-panel tone-' + tone + '"><div class="mx-ai-head"><span class="mx-ai-orb">' + I(tone === 'off' ? 'lock' : 'sparkle') + '</span>' +
        '<div class="mx-ai-head-text"><small>AI GATEWAY · ' + H(aiLabel(ai)) + '</small><h3>' + H(headline) + '</h3></div></div>' +
        '<p>' + H(copy) + '</p>' + providerLine + reasons + '</div>';
      var consent = (d.consent || {});
      var consentRows = CONSENT_DEFS.map(function (c) {
        var key = c[0]; var on = !!consent[key];
        var cls = 'mx-setting-row' + (key === 'enabled' ? ' is-first-key' : (key === 'allow_cloud' ? ' is-key' : ''));
        var control;
        if (key === 'allow_proactive') {
          control = '<span class="mx-pill">预留 · 暂未启用</span>';
        } else {
          control = (s.busy === key ? spinner() : '') + '<label class="mx-switch" title="' + (on ? '点击关闭' : '点击开启') + '">' +
            '<input type="checkbox" id="mxConsent_' + key + '" data-consent="' + key + '" aria-label="' + H(c[1]) + '"' + (on ? ' checked' : '') + (lock ? ' disabled' : '') + '>' +
            '<span class="mx-switch-track"></span></label>';
        }
        return '<div class="' + cls + '"><div class="mx-setting-text"><b>' + H(c[1]) + '</b><small>' + H(c[2]) + '</small></div>' +
          '<div class="mx-setting-control">' + control + '</div></div>';
      }).join('');
      var lockAttr = lock ? ' disabled' : '';
      var automation = '<div class="mx-setting-box">' +
        '<div class="mx-setting-row"><div class="mx-setting-text"><b>自动感知变更</b><small>守护线程按本机文件的变更触发对账，只记录事实；不会把原文送出本机。</small></div>' +
        '<div class="mx-setting-control"><label class="mx-switch"><input type="checkbox" id="mxSetting_watcher_enabled" data-setting="watcher_enabled" aria-label="自动感知变更"' + (draft.watcher_enabled ? ' checked' : '') + lockAttr + '><span class="mx-switch-track"></span></label></div></div>' +
        '<div class="mx-setting-row"><div class="mx-setting-text"><b>自动对账间隔</b><small>多久检查一次新增与更新。范围 3–300 秒；较短会更及时，也会更频繁地唤醒本地后台。</small></div>' +
        '<div class="mx-setting-control"><span class="mx-unit"><input class="mx-input mx-input-sm" id="mxSetting_watch_interval" type="number" min="3" max="300" step="1" inputmode="numeric" data-setting="watch_interval" value="' + H(draft.watch_interval) + '"' + lockAttr + '>秒</span></div></div>' +
        '<div class="mx-setting-row"><div class="mx-setting-text"><b>到点自动夜读</b><small>在设定时间尝试生成待读思想卡。总开关、出站、夜读授权或预算任一不满足时，本轮会跳过。</small></div>' +
        '<div class="mx-setting-control"><label class="mx-switch"><input type="checkbox" id="mxSetting_auto_dream" data-setting="auto_dream" aria-label="到点自动夜读"' + (draft.auto_dream ? ' checked' : '') + lockAttr + '><span class="mx-switch-track"></span></label></div></div>' +
        '<div class="mx-setting-row"><div class="mx-setting-text"><b>夜读时间</b><small>使用这台电脑的本地时间，按 24 小时制填写。</small></div>' +
        '<div class="mx-setting-control"><span class="mx-unit"><input class="mx-input" id="mxSetting_dream_time" type="time" data-setting="dream_time" min="00:00" max="23:59" value="' + H(draft.dream_time) + '"' + lockAttr + '></span></div></div>' +
        '<div class="mx-setting-row"><div class="mx-setting-text"><b>失据自动归档天数</b><small>来源被删除或改版后不再出现的原子会先标为「失据」；填写大于 0 的天数后，失据超过这么多天会在扫描时自动归档（0 表示关闭，不改动）。归档只移出活跃区，证据与原文保留，可在决定历史撤销。</small></div>' +
        '<div class="mx-setting-control"><span class="mx-unit"><input class="mx-input mx-input-sm" id="mxSetting_auto_archive_days" type="number" min="0" max="3650" step="1" inputmode="numeric" data-setting="auto_archive_days" value="' + H(draft.auto_archive_days) + '"' + lockAttr + '>天</span></div></div>' +
        '<div class="mx-setting-row"><div class="mx-setting-text"><b>首次开启引导</b><small>重新在「今日」显示三步引导：同意云端推理 → 设每日预算 → 试跑夜读。</small></div>' +
        '<div class="mx-setting-control"><button type="button" class="mx-btn mx-btn-soft mx-btn-sm" data-mx-action="guide-reopen">重新显示引导</button></div></div>' +
        '</div>';
      var budget = '<div class="mx-budget-card"><div class="mx-setting-row mx-budget-row"><div class="mx-setting-text"><b>活知识每日 AI 预算</b><small>只统计活知识问答 / 夜读 / 阅读呼应自己的用量（不含智能管家）；每次调用前核对剩余额度，用完后今日自动停止云端调用，本地能力不受影响。</small></div>' +
        '<div class="mx-setting-control"><span class="mx-budget-num">上限 <input class="mx-input" id="mxSetting_daily_budget" type="number" min="0" max="10000000" step="100" inputmode="numeric" data-setting="daily_budget" value="' + H(draft.daily_budget) + '"' + lockAttr + '> tokens</span></div></div>' +
        '<div class="mx-budget-note"><span>今日已用 ' + n(ai.used_today) + ' tokens。</span><span>0 表示不允许任何付费/云端调用尝试。</span></div></div>';
      var trust = '<div class="mx-trust"><div class="mx-trust-item">' + I('shield') + '<div><b>敏感原文不外发</b><small>受保护、敏感或非公开资料始终排除在模型上下文之外。</small></div></div>' +
        '<div class="mx-trust-item">' + I('doc') + '<div><b>回答有证据可回原文</b><small>本地检索与 AI 回答都附带可核对的引用。</small></div></div>' +
        '<div class="mx-trust-item">' + I('undo') + '<div><b>你保留的才算数</b><small>AI 推断只进候选或待读，不会直接写回事实。</small></div></div></div>';
      var dirty = settingsDirty();
      var scrollBody = aiBlock +
        '<div class="mx-set-section"><h3 class="mx-set-title">AI 授权<span class="mx-status-pill mx-status-new">逐项确认</span></h3>' +
        '<p class="mx-set-desc">每次改动一项授权，都会先说明影响再写入本地账本。活知识问答与夜读的模型供应商、地址与密钥仍由归墟「AI 智能分析」统一管理；「管家代管」走另一套独立的「智能管家 AI 大模型接入」（在归墟 设置 里单独配置），这里的授权和下方预算只管活知识问答 / 夜读，不会接管管家，管家也不会占用这里的预算。</p>' +
        '<div class="mx-setting-box is-consent">' + consentRows + '</div></div>' +
        '<div class="mx-set-section"><h3 class="mx-set-title">自动生长<span class="mx-pill mx-pill-ghost">本地规则</span></h3>' +
        '<p class="mx-set-desc">自动感知与夜读只决定何时开始工作；是否调用云端 AI 仍由上方授权和预算决定。</p>' + automation +
        '<div class="mx-set-section"><h3 class="mx-set-title">预算与边界</h3></div>' + budget + '</div>' + trust +
        '<div class="mx-form-error" id="mxSettingsError" role="alert">' + H(s.saveError || '') + '</div>';
      var foot = '<div class="mx-settings-foot"><small id="mxSettingsDirty">' + (dirty ? '有尚未保存的规则改动 · 只在本机生效' : '本地规则 · 已是最新') + '</small>' +
        '<div class="mx-foot-actions"><button type="button" class="mx-btn mx-btn-quiet mx-btn-sm" id="mxSettingsReset" data-mx-action="settings-reset"' + (!dirty || lock ? ' disabled' : '') + '>还原改动</button>' +
        '<button type="submit" class="mx-btn mx-btn-primary mx-btn-sm" id="mxSettingsSave"' + (!dirty || lock ? ' disabled' : '') + '>' + I('check') + '保存规则</button></div></div>';
      inner = '<form class="mx-settings-form" id="mxSettingsForm" novalidate><div class="mx-settings-scroll">' + scrollBody + '</div>' + foot + '</form>';
    }
    var html = '<div class="mx-layer mx-settings-layer" role="presentation"><button type="button" class="mx-scrim" data-mx-action="settings-close" aria-label="关闭设置"></button>' +
      '<section class="mx-settings" id="mxSettings" role="dialog" aria-modal="true" aria-labelledby="mxSettingsTitle" aria-busy="' + (s.loading || s.saving ? 'true' : 'false') + '">' +
      header + inner + '</section></div>';
    showPortal(html, focusSel || (activeId ? '#' + activeId : '#mxSettingsTitle'));
    var sc = document.querySelector('#mxSettings .mx-settings-scroll');
    if (sc) sc.scrollTop = top;
    if (s.loaded && s.draft) syncSettingsButtons();
  }
  function openSettings() {
    var p = document.getElementById('mxPortal');
    if (p && document.getElementById('mxSettings')) return;
    if (p && p.innerHTML.trim()) closePortal();
    var s = M.settings;
    s.loading = false; s.loaded = false; s.error = ''; s.data = null; s.draft = null;
    s.saving = false; s.busy = ''; s.saveError = '';
    paintSettings('#mxSettingsTitle');
    loadSettings();
  }
  async function loadSettings() {
    var s = M.settings;
    if (s.loading) return;
    s.loading = true; s.error = ''; s.saveError = '';
    if (document.getElementById('mxSettings')) paintSettings();
    try {
      var res = await api('/mind/settings', 'GET', null, 20000);
      s.loading = false;
      if (!document.getElementById('mxSettings')) return;
      s.data = res; s.draft = settingsDraft(res); s.loaded = true; s.error = '';
      paintSettings('#mxSettingsTitle');
    } catch (e) {
      s.loading = false;
      if (!document.getElementById('mxSettings')) return;
      s.error = errMsg(e);
      paintSettings('#mxSettingsTitle');
    }
  }
  function writeSettingsField(el) {
    var s = M.settings; if (!s.draft || s.saving || s.busy) return;
    var key = el.getAttribute('data-setting');
    if (!key || !Object.prototype.hasOwnProperty.call(s.draft, key)) return;
    s.draft[key] = el.type === 'checkbox' ? !!el.checked : String(el.value);
    s.saveError = '';
    syncSettingsButtons();
  }
  function resetSettings() {
    var s = M.settings; if (!s.loaded || !s.data || s.saving || s.busy) return;
    s.draft = settingsDraft(s.data); s.saveError = '';
    paintSettings('#mxSetting_watcher_enabled');
  }
  async function saveSettings() {
    var s = M.settings;
    if (!s.loaded || !s.draft || s.saving || s.busy) return;
    if (!settingsDirty()) return;
    var checked = validateSettingsDraft(s.draft);
    if (checked.error) {
      s.saveError = checked.error; syncSettingsButtons();
      var bad = document.getElementById(checked.field);
      if (bad) { try { bad.focus({ preventScroll: true }); } catch (e) { bad.focus(); } }
      return;
    }
    s.saving = true; s.saveError = '';
    paintSettings();
    try {
      var res = await api('/mind/settings', 'PATCH', checked.value, 20000);
      s.saving = false;
      if (!document.getElementById('mxSettings')) return;
      s.data = res; s.draft = settingsDraft(res); s.loaded = true; s.error = '';
      paintSettings('#mxSettingsSave');
      notify('本地规则已保存');
      await loadOverview();
    } catch (e) {
      s.saving = false;
      if (document.getElementById('mxSettings')) {
        s.saveError = '保存失败：' + errMsg(e);
        paintSettings();
      }
    }
  }
  async function requestCloseSettings() {
    var s = M.settings;
    if (s.saving || s.busy) { notify('正在保存授权或规则，请稍候再关闭'); return; }
    if (s.loaded && s.draft && settingsDirty()) {
      var ans = await mxAsk({ title: '放弃还没保存的规则改动？', text: '自动感知、夜读时间或预算的修改还没有写入。放弃后，这些输入会回到上次保存的值；AI 授权的改动是即时生效的，不在此列。', confirmText: '放弃更改', icon: 'warn' });
      if (!ans) return;
    }
    var p = document.getElementById('mxPortal');
    if (p && document.getElementById('mxSettings')) closePortal();
  }
  function consentDialog(key, next) {
    if (key === 'enabled') {
      return next ? {
        title: '开启 AI 总授权？', confirmText: '开启总授权', icon: 'sparkle',
        text: '开启后，归墟也不会自动把资料发给外部模型。还需要出站授权、供应商配置与每日预算都满足，并按你的动作或设置调用 AI。',
        points: ['本地扫描、检索、去重与复核不需要 AI，也不会因此停止', '所有 AI 推断先进入候选或待读，不会写回原文']
      } : {
        title: '关闭 AI 总授权？', confirmText: '关闭并收回出站', icon: 'lock',
        text: '关闭后，会同时收回‘允许公开原文出站’的授权。本地扫描、检索、复核与问答继续工作，已保留的知识和思想卡不受影响。',
        points: ['本次会同时关闭：AI 总开关、云端出站授权', '夜读等单项设置保留；下次开启总开关后仍需重新授权出站']
      };
    }
    if (key === 'allow_cloud') {
      return next ? {
        title: '允许公开原子出站？', confirmText: '授权云端推理', icon: 'shield',
        text: '你明确同意把选中的公开原子片段发送到已配置的 AI 服务。系统仍会拦截受保护、敏感和非公开资料；请只在你信任该服务与网络环境时开启。',
        points: ['单次问答只发送检索命中的少量公开证据', '今日 token 达到上限后自动停止，不会继续调用']
      } : {
        title: '关闭云端出站授权？', confirmText: '关闭出站', icon: 'lock',
        text: '关闭后，AI 问答与夜读都会停留在本地模式，直到你重新明确授权。你的本地知识不会受到影响。',
        points: ['已经生成的回答、思想卡与引用仍然保留', '扫描、整理建议与本地检索照常工作']
      };
    }
    if (key === 'allow_dream') {
      return next ? {
        title: '允许夜读使用 AI？', confirmText: '允许夜读', icon: 'sparkle',
        text: '只有在 AI 总开关与云端出站也已开启、且今日预算未用完时，夜读才会把公开资料交给模型生成推断或问题。产物进入待读，不会改写事实。',
        points: ['每次夜读只读取公开、活跃的原子', '自动夜读仍需到点触发，或者由你在思想卡页手动开始']
      } : {
        title: '关闭夜读授权？', confirmText: '关闭夜读', icon: 'lock',
        text: '关闭后，到点自动夜读和手动‘让归墟想一想’都会跳过 AI 调用；已经生成的思想卡仍然保留，可以继续阅读、批注和定夺。',
        points: ['已生成的思想卡与批注不受影响', '普通问答的授权是独立的，可在同一面板单独管理']
      };
    }
    return null;
  }
  async function updateConsent(el) {
    var s = M.settings; var key = el.getAttribute('data-consent');
    if (!key || !s.data || s.saving) return;
    if (s.busy) { paintSettings('#mxConsent_' + key); return; }
    var cur = !!(s.data.consent || {})[key]; var next = !!el.checked;
    if (next === cur) { paintSettings('#mxConsent_' + key); return; }
    var dlg = consentDialog(key, next);
    if (!dlg) { paintSettings('#mxConsent_' + key); return; }
    var ans = await mxAsk(dlg);
    if (!ans) { paintSettings('#mxConsent_' + key); return; }
    var payload = {}; payload[key] = next;
    if (key === 'enabled' && !next) payload.allow_cloud = false;
    s.busy = key; s.saveError = '';
    paintSettings();
    try {
      var ai = await api('/mind/consent', 'POST', payload, 20000);
      s.busy = '';
      if (s.data) {
        s.data.ai = ai;
        var merged = {};
        Object.keys(s.data.consent || {}).forEach(function (k) { merged[k] = s.data.consent[k]; });
        ['enabled', 'allow_cloud', 'allow_dream', 'allow_proactive'].forEach(function (k) { if (k in ai) merged[k] = !!ai[k]; });
        s.data.consent = merged;
      }
      var msg = '';
      if (key === 'enabled') msg = next ? '已开启 AI 总授权；每项调用仍须满足各自的授权与预算限制' : '已关闭 AI 总授权与云端出站，本地能力照常使用';
      else if (key === 'allow_cloud') msg = next ? '已授权云端推理；只有公开原子可以出站' : '已关闭云端出站授权；AI 暂不可调用';
      else if (key === 'allow_dream') msg = next ? '已允许夜读使用 AI；仍需总开关与出站授权' : '已关闭夜读授权；已生成的思想卡不受影响';
      notify(msg);
      if (document.getElementById('mxSettings')) paintSettings('#mxConsent_' + key);
      await loadOverview();
    } catch (e) {
      s.busy = '';
      if (s.data) { s.saveError = '授权没有更改：' + errMsg(e); if (document.getElementById('mxSettings')) paintSettings('#mxConsent_' + key); }
      else notify('授权没有更改：' + errMsg(e));
    }
  }

  // ------------------------------------------------------------------ 自动化（v0.31）
  // 每天到点，让智能管家按用户写下的提示词调用归墟本地接口：扫描 / 检索 / 看待复核 / 写知识库。
  var AUTO_EXAMPLES = {
    scan: {
      name: '每日扫描',
      prompt: '先扫描一遍知识源，再看看「待我定夺」里有没有新的候选。把今天的变化写成一份简短报告：新增或更新了什么、还有哪些待复核、最值得我注意的 1-3 件事。拿不准的事不要动，留给我。'
    },
    review: {
      name: '复盘待我定夺',
      prompt: '检查「待我定夺」里的候选：只处理你非常确定的（比如两条几乎同义的重复才接受，明确是误报就忽略），每条写明理由；拿不准的不要动。最后列一份清单：处理了哪些、留下了哪些、为什么。'
    },
    find: {
      name: '找资料并入库',
      prompt: '在知识库里找一找关于「设计风格」的资料，整理出 3-5 条要点并标注来源条目编号；把整理好的清单写入【全部知识 / 管家知识】，标题写清楚日期和主题。'
    }
  };
  var AUTO_TRIGGER = { manual: '手动', schedule: '定时', catchup: '错过补跑' };

  function autoTaskById(id) {
    var tasks = (M.auto.data && M.auto.data.tasks) || [];
    return tasks.filter(function (t) { return t.id === id; })[0] || null;
  }
  function resetAutoForm() {
    M.auto.form = { id: '', name: '', time: '09:00', prompt: '' };
    M.auto.formError = '';
  }
  function stopAutoPoll() {
    if (M.auto.pollTimer) { clearTimeout(M.auto.pollTimer); M.auto.pollTimer = null; }
  }
  function ensureAutoPoll() {
    if (M.auto.pollTimer) return;
    M.auto.pollTimer = setTimeout(async function () {
      M.auto.pollTimer = null;
      if (M.tab !== 'auto') return;
      await loadAutomation(true);
      var d = M.auto.data || {};
      if (d.running) { ensureAutoPoll(); }
      else {
        notify('管家跑完了，运行结果已更新');
        watchTask(loadOverview());
      }
    }, 2200);
  }
  function openMainSettings() {
    if (typeof window.openSettingsModal === 'function') { window.openSettingsModal(); return; }
    notify('请点左侧菜单的「设置」，找到「智能管家 AI 大模型接入」');
  }

  function autoAiBanner(data) {
    data = data || {};
    var ai = data.ai || {};
    var running = data.running;
    var html = '';
    if (running) {
      html += '<div class="mx-auto-running">' + spinner() + '<span><b>管家正在执行《' + H(running.task_name || '自动化任务') + '》</b>（开始于 ' + H(fmt(running.started_at).slice(11)) + '）。它可能需要几十秒，结果会自动刷新。</span></div>';
    }
    if (!ai.can_call) {
      var reasons = (Array.isArray(ai.not_ready_reasons) && ai.not_ready_reasons.length) ? ai.not_ready_reasons.join('；') : '还没有配置智能管家 AI';
      html += '<div class="mx-auto-warn">' + I('warn') + '<div><b>智能管家 AI 现在不可用</b><p>' + H(reasons) + '。请到 归墟「设置 › 智能管家 AI 大模型接入」启用并保存；到点后任务仍会尝试，但会记一次失败。</p><button type="button" class="mx-btn mx-btn-soft mx-btn-sm" data-mx-action="auto-open-settings">打开设置</button></div></div>';
    } else {
      html += '<div class="mx-auto-ready">' + I('shield') + '<span>智能管家 AI 就绪：<b>' + H(ai.model || ai.provider || '已配置') + '</b> · 今日剩余 <b>' + n(ai.remaining_today).toLocaleString() + '</b> tokens（词元，模型计费单位）</span></div>';
    }
    return html;
  }

  function autoTasksHtml(data) {
    data = data || {};
    var tasks = data.tasks || [];
    if (!tasks.length) {
      return '<div class="mx-empty mx-auto-empty"><div class="mx-empty-art">' + I('clock') + '</div><h3>还没有自动化任务</h3><p>在上面填一个每天的开始时间，再写下要管家做的事，保存后到点就会自己运行。</p></div>';
    }
    return tasks.map(function (t) {
      var lr = t.last_run || null;
      var okCls = lr ? (lr.status === 'ok' ? 'ok' : 'failed') : '';
      var lastTxt = lr ? (lr.status === 'ok' ? '成功' : '失败') + ' · ' + H(fmt(lr.at).slice(5)) + ' · ' + H(lr.summary || '') : '还没运行过';
      var nextTxt = t.enabled ? ('下次 ' + (t.next_run_at ? fmt(t.next_run_at).slice(5) : '—')) : '已停用';
      return '<article class="mx-auto-task' + (t.enabled ? '' : ' is-off') + (t.running ? ' is-running' : '') + '">' +
        '<div class="mx-auto-time"><b>' + H(t.time || '09:00') + '</b><span>每天</span></div>' +
        '<div class="mx-auto-body">' +
          '<div class="mx-auto-task-head"><h3>' + H(t.name || '自动化任务') + (t.running ? ' <span class="mx-auto-pill running">' + spinner() + '运行中</span>' : '') + '</h3>' +
          '<label class="mx-auto-switch"><input type="checkbox" data-auto-toggle="' + H(t.id) + '"' + (t.enabled ? ' checked' : '') + (data.running && !t.running ? ' disabled' : '') + '> 启用</label></div>' +
          '<p class="mx-auto-prompt">' + H(t.prompt || '') + '</p>' +
          '<div class="mx-auto-meta"><span>' + H(nextTxt) + '</span>' +
          (lr ? '<span class="mx-auto-pill ' + okCls + '">上次' + (lr.status === 'ok' ? '成功' : '失败') + '</span><span>' + lastTxt + '</span>' : '<span>' + lastTxt + '</span>') + '</div>' +
          '<div class="mx-auto-actions">' +
            '<button type="button" class="mx-btn mx-btn-primary mx-btn-sm" data-mx-action="auto-run" data-auto-id="' + H(t.id) + '"' + (data.running ? ' disabled' : '') + '>' + I('sparkle') + '立即运行</button>' +
            '<button type="button" class="mx-btn mx-btn-soft mx-btn-sm" data-mx-action="auto-edit" data-auto-id="' + H(t.id) + '">' + I('pencil') + '编辑</button>' +
            '<button type="button" class="mx-btn mx-btn-quiet mx-btn-sm" data-mx-action="auto-delete" data-auto-id="' + H(t.id) + '"' + (t.running ? ' disabled' : '') + '>删除</button>' +
          '</div>' +
        '</div>' +
      '</article>';
    }).join('');
  }

  /* 运行结果里管家写的是 Markdown：先转义再按标题 / 表格 / 列表 / 粗体做轻量渲染，免得新手看到满屏星号与竖线 */
  function autoInline(s) {
    s = H(s);
    s = s.replace(/`([^`]+)`/g, '<code>$1</code>');
    s = s.replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>');
    s = s.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
    return s;
  }
  function autoMd(src) {
    var lines = String(src || '').replace(/\r\n?/g, '\n').split('\n');
    var out = [], i = 0, para = [];
    function flushPara() { if (para.length) { out.push('<p>' + para.join('<br>') + '</p>'); para = []; } }
    while (i < lines.length) {
      var ln = lines[i];
      if (/^```/.test(ln)) {
        flushPara(); var code = []; i++;
        while (i < lines.length && !/^```/.test(lines[i])) { code.push(H(lines[i])); i++; }
        i++;
        out.push('<pre><code>' + code.join('\n') + '</code></pre>'); continue;
      }
      if (/^\s*$/.test(ln)) { flushPara(); i++; continue; }
      if (/^\s*#{1,6}\s+/.test(ln)) { flushPara(); out.push('<h4>' + autoInline(ln.replace(/^\s*#{1,6}\s+/, '').replace(/[#\s]+$/, '')) + '</h4>'); i++; continue; }
      if (/^\s*\|.*\|\s*$/.test(ln) && i + 1 < lines.length && /^\s*\|?[\s:\-|]+\|[\s:\-|]*$/.test(lines[i + 1])) {
        flushPara();
        var head = ln.trim().replace(/^\||\|$/g, '').split('|');
        i += 2;
        var rows = [];
        while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) { rows.push(lines[i].trim().replace(/^\||\|$/g, '').split('|')); i++; }
        out.push('<div class="mx-auto-mdtable"><table><thead><tr>' + head.map(function (c) { return '<th>' + autoInline(c.trim()) + '</th>'; }).join('') + '</tr></thead><tbody>' + rows.map(function (r) { return '<tr>' + r.map(function (c) { return '<td>' + autoInline(c.trim()) + '</td>'; }).join('') + '</tr>'; }).join('') + '</tbody></table></div>');
        continue;
      }
      if (/^\s*[-*+]\s+/.test(ln)) {
        flushPara(); var items = [];
        while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) { items.push('<li>' + autoInline(lines[i].replace(/^\s*[-*+]\s+/, '')) + '</li>'); i++; }
        out.push('<ul>' + items.join('') + '</ul>'); continue;
      }
      if (/^\s*\d+[.)]\s+/.test(ln)) {
        flushPara(); var oitems = [];
        while (i < lines.length && /^\s*\d+[.)]\s+/.test(lines[i])) { oitems.push('<li>' + autoInline(lines[i].replace(/^\s*\d+[.)]\s+/, '')) + '</li>'); i++; }
        out.push('<ol>' + oitems.join('') + '</ol>'); continue;
      }
      if (/^\s*>\s?/.test(ln)) { flushPara(); out.push('<blockquote>' + autoInline(ln.replace(/^\s*>\s?/, '')) + '</blockquote>'); i++; continue; }
      if (/^\s*(-{3,}|\*{3,})\s*$/.test(ln)) { flushPara(); out.push('<hr>'); i++; continue; }
      para.push(autoInline(ln)); i++;
    }
    flushPara();
    return out.join('');
  }

  function autoRunsHtml(data) {
    data = data || {};
    var runs = data.runs || [];
    if (!runs.length) {
      return '<div class="mx-empty mx-auto-empty"><div class="mx-empty-art">' + I('doc') + '</div><h3>还没有运行记录</h3><p>保存任务后点「立即运行」试一次，或者等到设定的时间；每次运行都会在这里留下结果和报告。</p></div>';
    }
    return runs.map(function (r) {
      var ok = r.status === 'ok';
      var steps = Array.isArray(r.steps) ? r.steps : [];
      var stepHtml = steps.length ? '<ol class="mx-auto-steps">' + steps.map(function (st) {
        return '<li class="' + (st.ok ? '' : 'is-fail') + '"><b>' + H(st.tool) + '</b><span>' + H(st.brief || '') + '</span></li>';
      }).join('') + '</ol>' : '<p class="mx-auto-nostep">这次没有调用本地工具。</p>';
      return '<details class="mx-auto-run' + (ok ? '' : ' is-failed') + '"><summary>' +
        '<span class="mx-auto-caret">' + I('chevron-right') + '</span>' +
        '<span class="mx-auto-pill ' + (ok ? 'ok' : 'failed') + '">' + (ok ? '成功' : '失败') + '</span>' +
        '<b class="mx-auto-run-name">' + H(r.task_name || '自动化任务') + '</b>' +
        '<span class="mx-auto-run-meta">' + H(fmt(r.started_at).slice(5)) + ' · ' + H(AUTO_TRIGGER[r.trigger] || r.trigger || '') + ' · ' + steps.length + ' 步 · ' + n(r.tokens).toLocaleString() + ' tokens</span>' +
        '<span class="mx-auto-run-sum">' + H(r.summary || '') + '</span>' +
        '</summary><div class="mx-auto-run-body">' +
          (ok ? '' : '<div class="mx-auto-fail">' + I('warn') + '<span>' + H(r.error || '这次运行失败了') + '</span></div>') +
          (r.answer ? '<div class="mx-auto-run-answer">' + autoMd(r.answer) + '</div>' : '') +
          stepHtml +
          (r.report_path ? '<p class="mx-auto-report">报告文件：<code>' + H(r.report_path) + '</code></p>' : '') +
        '</div></details>';
    }).join('');
  }

  function paintAutomationParts() {
    var d = M.auto.data || {};
    var b = document.getElementById('mxAutoBanner'); if (b) b.innerHTML = autoAiBanner(d);
    var t = document.getElementById('mxAutoTasks'); if (t) t.innerHTML = autoTasksHtml(d);
    var r = document.getElementById('mxAutoRuns'); if (r) r.innerHTML = autoRunsHtml(d);
  }

  function renderAutomation() {
    var v = document.getElementById('mxView');
    if (!v) return;
    var s = M.auto;
    var intro = '<div class="mx-tab-intro"><div><p class="mx-eyebrow">AUTOMATION · 到点自己干活</p><h2>把重复的事交给管家</h2>' +
      '<p>设一个每天的开始时间，写下要它做的事。到点后，智能管家会用「智能管家 AI」这套模型，自己调用归墟的本地能力：扫描知识源、查库检索、看待复核、写报告，必要时把整理结果写进【全部知识 / 管家知识】。它不会删除条目，每一步都留记录。</p></div>' +
      '<div class="mx-count-stamp"><b>' + n(((s.data || {}).tasks || []).length) + '</b><span>个自动化任务</span></div></div>';
    if (!s.loaded) {
      if (s.error) { v.innerHTML = intro + errorPanel(s.error, 'retry-tab'); return; }
      v.innerHTML = intro + skeletonView();
      return;
    }
    var data = s.data || {};
    var f = s.form || { id: '', name: '', time: '09:00', prompt: '' };
    var editing = !!f.id;
    var formHtml = '<div class="mx-auto-form-head"><div><h3>' + (editing ? '编辑自动化任务' : '新建自动化任务') + '</h3><p>' + (editing ? '改完点「保存修改」；「取消编辑」回到新建。' : '填开始时间和提示词就行；名字不填会从提示词里取。') + '</p></div>' + (editing ? '<button type="button" class="mx-btn mx-btn-quiet mx-btn-sm" data-mx-action="auto-cancel-edit">取消编辑</button>' : '') + '</div>' +
      '<form id="mxAutoForm" novalidate>' +
        '<div class="mx-auto-form-grid">' +
          '<div class="mx-auto-field"><label for="mxAutoName">任务名称（选填）</label><input class="mx-input mx-auto-input" id="mxAutoName" type="text" maxlength="40" data-auto-field="name" value="' + H(f.name || '') + '" placeholder="例如：每日扫描"></div>' +
          '<div class="mx-auto-field"><label for="mxAutoTime">每天开始时间</label><input class="mx-input mx-auto-input" id="mxAutoTime" type="time" step="60" data-auto-field="time" value="' + H(f.time || '09:00') + '"></div>' +
        '</div>' +
        '<div class="mx-auto-field"><label for="mxAutoPrompt">任务提示词 <small>到点后管家要做什么，写得越具体越稳；最多 ' + n((data.limits || {}).max_prompt || 4000) + ' 字</small></label>' +
        '<textarea class="mx-auto-textarea" id="mxAutoPrompt" rows="5" maxlength="4000" data-auto-field="prompt" placeholder="例：先扫描一遍知识源，再看看「待我定夺」里有没有新的候选；把今天的变化写成一份简短报告；拿不准的事不要动，留给我。">' + H(f.prompt || '') + '</textarea></div>' +
        '<div class="mx-auto-examples"><span>不会写？点一个例子：</span>' +
          '<button type="button" class="mx-chip" data-mx-action="auto-example" data-example="scan">每天扫描</button>' +
          '<button type="button" class="mx-chip" data-mx-action="auto-example" data-example="review">复盘待我定夺</button>' +
          '<button type="button" class="mx-chip" data-mx-action="auto-example" data-example="find">找资料并入库</button>' +
        '</div>' +
        '<div class="mx-auto-form-foot"><button type="submit" class="mx-btn mx-btn-primary" id="mxAutoSave"' + (s.saving ? ' disabled' : '') + '>' + I('check') + (editing ? '保存修改' : '保存任务') + '</button>' +
        '<small class="mx-auto-hint">开着归墟才会跑；到点时如果没开机，下次启动会补跑一次。同一时间只跑一个任务。</small></div>' +
        '<div class="mx-auto-error" id="mxAutoError"' + (s.formError ? '' : ' hidden') + '>' + H(s.formError || '') + '</div>' +
      '</form>';
    var html = intro +
      '<div class="mx-auto-banner" id="mxAutoBanner">' + autoAiBanner(data) + '</div>' +
      '<section class="mx-panel mx-auto-form-panel" id="mxAutoFormPanel">' + formHtml + '</section>' +
      '<section class="mx-auto-section"><div class="mx-section-head"><div><h2 class="mx-section-title">我的自动化</h2><p class="mx-section-sub">到点自己开始；也可以随时点「立即运行」试一次。</p></div></div><div id="mxAutoTasks">' + autoTasksHtml(data) + '</div></section>' +
      '<section class="mx-auto-section"><div class="mx-section-head"><div><h2 class="mx-section-title">运行记录</h2><p class="mx-section-sub">每次运行都会写一份报告（数据目录下的 <code>自动化/报告/</code>）；点开看管家写了什么、调用了哪些本地工具。</p></div></div><div id="mxAutoRuns">' + autoRunsHtml(data) + '</div></section>';
    v.innerHTML = html;
  }

  async function loadAutomation(silent) {
    var s = M.auto;
    if (s.loading) return;
    s.loading = true;
    if (!silent) { s.error = ''; if (M.tab === 'auto' && !s.loaded) renderAutomation(); }
    try {
      var d = await api('/mind/automations', 'GET', null, 15000);
      s.data = d; s.loaded = true; s.error = '';
      if (d.running) ensureAutoPoll();
    } catch (e) {
      if (!silent || !s.loaded) s.error = errMsg(e);
    } finally {
      s.loading = false;
      if (M.tab === 'auto') {
        if (!s.loaded) renderAutomation();
        else if (silent) paintAutomationParts();
        else renderAutomation();
      }
    }
  }

  function autoShowError(msg) {
    M.auto.formError = msg;
    var el = document.getElementById('mxAutoError');
    if (el) { el.textContent = msg; el.hidden = false; }
  }

  async function saveAutomation() {
    var s = M.auto;
    if (s.saving) return;
    var nameEl = document.getElementById('mxAutoName'), timeEl = document.getElementById('mxAutoTime'), promptEl = document.getElementById('mxAutoPrompt');
    var form = { id: (s.form || {}).id || '', name: nameEl ? nameEl.value.trim() : '', time: timeEl ? timeEl.value : '', prompt: promptEl ? promptEl.value : '' };
    s.form = form;
    if (!/^\d{1,2}:\d{2}$/.test(form.time)) { autoShowError('请选择每天的开始时间（24 小时制）'); return; }
    if (!form.prompt.trim()) { autoShowError('任务提示词不能为空：写清楚到点后要让管家做什么'); if (promptEl) promptEl.focus(); return; }
    s.saving = true; s.formError = '';
    var btn = document.getElementById('mxAutoSave');
    if (btn) { btn.disabled = true; btn.innerHTML = spinner() + '保存中…'; }
    try {
      var payload = { name: form.name, time: form.time, prompt: form.prompt };
      if (form.id) await api('/mind/automations/' + encodeURIComponent(form.id), 'PATCH', payload, 20000);
      else await api('/mind/automations', 'POST', payload, 20000);
      resetAutoForm();
      s.saving = false;
      notify(form.id ? '任务已更新' : '任务已保存，到点会自动运行');
      await loadAutomation();
    } catch (e) {
      s.saving = false;
      autoShowError(errMsg(e));
      if (btn) { btn.disabled = false; btn.innerHTML = I('check') + (form.id ? '保存修改' : '保存任务'); }
    }
  }

  function editAutomation(id) {
    var t = autoTaskById(id);
    if (!t) return;
    M.auto.form = { id: t.id, name: t.name || '', time: t.time || '09:00', prompt: t.prompt || '' };
    M.auto.formError = '';
    renderAutomation();
    var panel = document.getElementById('mxAutoFormPanel');
    if (panel && panel.scrollIntoView) { try { panel.scrollIntoView({ behavior: 'smooth', block: 'start' }); } catch (e) { panel.scrollIntoView(); } }
    var ta = document.getElementById('mxAutoPrompt');
    if (ta) setTimeout(function () { try { ta.focus({ preventScroll: true }); } catch (e) { ta.focus(); } }, 80);
  }

  function cancelAutoEdit() {
    resetAutoForm();
    renderAutomation();
  }

  function applyAutoExample(key) {
    var ex = AUTO_EXAMPLES[key];
    if (!ex) return;
    if (!M.auto.form) resetAutoForm();
    M.auto.form.prompt = ex.prompt;
    if (!M.auto.form.name) M.auto.form.name = ex.name;
    var ta = document.getElementById('mxAutoPrompt'); if (ta) ta.value = ex.prompt;
    var nm = document.getElementById('mxAutoName'); if (nm && !nm.value.trim()) nm.value = M.auto.form.name;
    if (M.auto.formError) { M.auto.formError = ''; var er = document.getElementById('mxAutoError'); if (er) { er.hidden = true; er.textContent = ''; } }
    notify('例子已经填好了，可以按你的想法改一改再保存');
  }

  async function runAutomation(id) {
    var s = M.auto;
    if ((s.data || {}).running) { notify('管家正在执行任务，等它结束再运行下一个'); return; }
    if (s.runBusy) return;
    s.runBusy = true;
    try {
      await api('/mind/automations/' + encodeURIComponent(id) + '/run', 'POST', {}, 15000);
      notify('已开始运行，管家正在干活…');
      await loadAutomation(true);
      if ((s.data || {}).running) ensureAutoPoll();
    } catch (e) {
      notify(errMsg(e));
    } finally {
      s.runBusy = false;
    }
  }

  async function deleteAutomation(id) {
    var t = autoTaskById(id);
    var ans = await mxAsk({ title: '删除这个自动化任务？', text: '「' + ((t && t.name) || '自动化任务') + '」删除后不会再按时运行；历史运行记录和报告会保留。', confirmText: '删除任务', icon: 'warn' });
    if (!ans) return;
    try {
      await api('/mind/automations/' + encodeURIComponent(id), 'DELETE');
      notify('任务已删除');
      if (M.auto.form && M.auto.form.id === id) resetAutoForm();
      await loadAutomation();
    } catch (e) {
      notify(errMsg(e));
    }
  }

  async function toggleAutoTask(id, checked) {
    try {
      await api('/mind/automations/' + encodeURIComponent(id), 'PATCH', { enabled: !!checked }, 15000);
      notify(checked ? '已启用，到点会自动运行' : '已停用，不会再自动运行');
    } catch (e) {
      notify(errMsg(e));
    }
    await loadAutomation(true);
  }

  // ------------------------------------------------------------------ 事件委托与启动
  var EVENTS_BOUND = false;
  function watchTask(task) {
    if (task && typeof task.catch === 'function') {
      task.catch(function (e) { notify(errMsg(e)); });
    }
  }
  function handleMindAction(action, el) {
    var ds = el.dataset || {};
    switch (action) {
      case 'mobile-back': if (window.switchView) window.switchView('library'); break;
      case 'dialog-cancel': closeDialog(null); break;
      case 'dialog-confirm': confirmDialog(); break;
      case 'close-portal': closePortal(); break;
      case 'settings-close': return requestCloseSettings();
      case 'settings-reset': resetSettings(); break;
      case 'settings-retry': return loadSettings();
      case 'open-settings': return openSettings();
      case 'reload-overview': return loadOverview();
      case 'rescan': return doScan();
      case 'switch-tab': return switchTab(ds.tab);
      case 'retry-tab': return retryCurrent();
      case 'atom-open': return openAtom(ds.atomId);
      case 'atom-retry': return openAtom(ds.atomId, true);
      case 'atom-save-meta': return saveAtomMeta(el);
      case 'ev-open': return openOriginal(ds.itemId);
      case 'garden-kind': setGardenFilter({ kind: ds.kind || '' }); break;
      case 'clear-garden-search': setGardenFilter({ q: '' }); break;
      case 'clear-garden-filters': setGardenFilter({ q: '', kind: '', status: 'active' }); break;
      case 'load-more-atoms': return loadGarden(true);
      case 'review-candidate': return reviewCandidateFromToday(ds.candidateId);
      case 'review-decide': return decideReview(ds.candidateId, ds.decision);
      case 'review-undo': return undoReview(ds.decisionId);
      case 'review-scope': setReviewScope(ds.scope); break;
      case 'review-kind': setReviewKind(ds.kind || ''); break;
      case 'review-pick-all': setReviewPicks('all'); break;
      case 'review-pick-none': setReviewPicks('none'); break;
      case 'review-pick-invert': setReviewPicks('invert'); break;
      case 'review-batch': return runReviewBatch(ds.batch || '');
      case 'ask-mode': setAskMode(ds.mode); break;
      case 'ask-suggest': askSuggest(ds.question || ''); break;
      case 'ask-history': askHistoryPick(ds.askId); break;
      case 'ask-feedback': return askFeedback(ds.feedback);
      case 'ask-save': return saveAskAsThought();
      case 'ask-saved-thought': return openSavedThought(ds.thoughtId);
      case 'ask-use-local': return submitAsk('local');
      case 'ask-retry': return submitAsk('ai');
      case 'ask-open-tab': return switchTab('ask');
      case 'thought-filter': setThoughtFilter(ds.filter); break;
      case 'thought-status': return setThoughtStatus(ds.thoughtId, ds.status);
      case 'thought-feedback': return setThoughtFeedback(ds.thoughtId, ds.feedback);
      case 'thought-note-save': return saveThoughtNote(ds.thoughtId);
      case 'thought-dream': return runDream();
      case 'orphans-archive': return archiveOrphans(ds.scope || 'removed');
      case 'thought-save-item': return saveThoughtItem(ds.thoughtId);
      case 'thought-to-task': return thoughtToTask(ds.thoughtId);
      case 'thought-open-item': return openOriginal(ds.itemId);
      case 'thought-open-task': openTasksView(); break;
      case 'candidate-to-task': return candidateToTask(ds.candidateId);
      case 'guide-consent': return guideConsent();
      case 'guide-budget': return guideBudget();
      case 'guide-dream': return guideDream();
      case 'guide-done': return setGuideDone(true);
      case 'guide-skip': return setGuideDone(true);
      case 'guide-reopen': return setGuideDone(false);
      case 'open-unified-ask': openUnifiedAsk(); break;
      case 'auto-example': return applyAutoExample(ds.example || '');
      case 'auto-edit': return editAutomation(ds.autoId || '');
      case 'auto-cancel-edit': return cancelAutoEdit();
      case 'auto-run': return runAutomation(ds.autoId || '');
      case 'auto-delete': return deleteAutomation(ds.autoId || '');
      case 'auto-open-settings': openMainSettings(); break;
      default: break;
    }
  }
  function runMindAction(action, el) {
    try { watchTask(handleMindAction(action, el)); }
    catch (e) { notify(errMsg(e)); }
  }
  function overlayFocusable(root) {
    return $all('button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), summary, [tabindex]:not([tabindex="-1"])', root).filter(function (el) {
      if (el.disabled) return false;
      if (el.closest && el.closest('[hidden]')) return false;
      try {
        var cs = window.getComputedStyle(el);
        if (cs.display === 'none' || cs.visibility === 'hidden') return false;
      } catch (e) { /* 老浏览器退回几何判断 */ }
      return !!(el.getClientRects && el.getClientRects().length);
    });
  }
  function trapOverlayFocus(e, root) {
    var f = overlayFocusable(root); if (!f.length) return;
    var first = f[0]; var last = f[f.length - 1];
    var active = document.activeElement;
    if (e.shiftKey) {
      if (active === first || !root.contains(active)) { e.preventDefault(); last.focus(); }
    } else if (active === last || !root.contains(active)) {
      e.preventDefault(); first.focus();
    }
  }
  function bindMindEvents() {
    if (EVENTS_BOUND) return;
    EVENTS_BOUND = true;
    document.addEventListener('click', function (e) {
      var t = e.target && e.target.closest ? e.target.closest('[data-mx-action]') : null;
      if (!t || t.disabled) return;
      runMindAction(t.getAttribute('data-mx-action'), t);
    });
    document.addEventListener('submit', function (e) {
      var f = e.target; if (!f || !f.getAttribute) return;
      if (f.id === 'mxAskForm') {
        e.preventDefault(); watchTask(submitAsk()); return;
      }
      if (f.id === 'mxSettingsForm') {
        e.preventDefault(); watchTask(saveSettings()); return;
      }
      if (f.id === 'mxAutoForm') {
        e.preventDefault(); watchTask(saveAutomation()); return;
      }
      if (f.getAttribute('data-mx-form') === 'garden-search') {
        e.preventDefault();
        var qi = document.getElementById('mxGardenQ'); var st = document.getElementById('mxGardenStatus');
        var patch = { q: qi ? String(qi.value || '').trim().slice(0, 100) : '' };
        if (st) patch.status = st.value;
        setGardenFilter(patch);
      }
    });
    document.addEventListener('change', function (e) {
      var t = e.target; if (!t || !t.getAttribute) return;
      if (t.id === 'mxGardenStatus') { setGardenFilter({ status: t.value }); return; }
      if (t.matches && t.matches('input[data-mx-pick]')) { toggleReviewPick(t.getAttribute('data-mx-pick'), t.checked); return; }
      if (t.matches && t.matches('[data-consent]')) { watchTask(updateConsent(t)); return; }
      if (t.matches && t.matches('input[data-auto-toggle]')) { watchTask(toggleAutoTask(t.getAttribute('data-auto-toggle'), t.checked)); return; }
      if (t.matches && t.matches('#mxSettingsForm [data-setting]')) writeSettingsField(t);
    });
    document.addEventListener('input', function (e) {
      var t = e.target; if (!t || !t.getAttribute) return;
      if (t.id === 'mxAskInput') {
        M.ask.question = t.value;
        if (M.ask.inputError) {
          M.ask.inputError = '';
          var er = document.getElementById('mxAskError'); if (er) er.textContent = '';
        }
        return;
      }
      if (t.matches && t.matches('#mxSettingsForm [data-setting]')) { writeSettingsField(t); return; }
      if (t.matches && t.matches('[data-auto-field]')) {
        var af = t.getAttribute('data-auto-field');
        if (M.auto.form && Object.prototype.hasOwnProperty.call(M.auto.form, af)) M.auto.form[af] = t.value;
        if (M.auto.formError) { M.auto.formError = ''; var ae = document.getElementById('mxAutoError'); if (ae) { ae.hidden = true; ae.textContent = ''; } }
        return;
      }
      if (t.matches && t.matches('[data-thought-note]')) {
        M.thoughts.notes[t.getAttribute('data-thought-note')] = t.value;
      }
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') {
        if (DIALOG.resolve) { e.preventDefault(); closeDialog(null); return; }
        var p = document.getElementById('mxPortal');
        if (p && p.innerHTML.trim()) {
          e.preventDefault();
          if (document.getElementById('mxSettings')) watchTask(requestCloseSettings());
          else closePortal();
        }
        return;
      }
      if (e.key === 'Tab') {
        var dr = document.getElementById('mxDialogRoot');
        if (dr && dr.innerHTML.trim()) { trapOverlayFocus(e, dr); return; }
        var pt = document.getElementById('mxPortal');
        if (pt && pt.innerHTML.trim()) trapOverlayFocus(e, pt);
        return;
      }
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.target && e.target.id === 'mxAskInput') {
        e.preventDefault(); watchTask(submitAsk()); return;
      }
      if ((e.key === 'Enter' || e.key === ' ') && !e.defaultPrevented) {
        var el = e.target && e.target.closest ? e.target.closest('[data-mx-action]') : null;
        if (!el) return;
        var tag = el.tagName;
        if (tag === 'BUTTON' || tag === 'A' || tag === 'INPUT' || tag === 'SUMMARY') return;
        if (el.getAttribute('role') === 'button') { e.preventDefault(); el.click(); }
      }
    });
    document.addEventListener('toggle', function (e) {
      var d = e.target;
      if (!d || !d.matches || !d.matches('details[data-thought-details]')) return;
      var id = d.getAttribute('data-thought-details');
      if (d.open) M.thoughts.open.add(id); else M.thoughts.open.delete(id);
    }, true);
  }
  function openMind() {
    ensurePortals();
    bindMindEvents();
    if (!M.initialized) {
      M.initialized = true;
      renderShell();
      renderTabs();
      renderView();
      watchTask(loadTab(M.tab));
      return;
    }
    renderPulse(); renderTabs(); renderView();
    watchTask(loadOverview());
    watchTask(loadTab(M.tab));
  }

  function openMindTab(tab) {
    if (TAB_DEFS.some(function (t) { return t[0] === tab; })) M.tab = tab;
    /* 从阅读室 / 问归墟抽屉跳来时页面还停在别的视图：先切到「活知识」再渲染（switchView 内部会调 GxMind.open） */
    if (typeof window.switchView === 'function' && (typeof state === 'undefined' || !state || state.view !== 'mind')) {
      window.switchView('mind');
      return;
    }
    openMind();
  }

  window.GxMind = { open: openMind, openTab: openMindTab };
  bindMindEvents();
})();
