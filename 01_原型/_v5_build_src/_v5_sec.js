/* ═══════════════════════════════════════════════════════════════
   v5.0 · 条目保密级别（security_level）
   公开 public / 内部 internal / 私密 private / 机密 confidential
   - 决策记录第 13 条落成：条目级密级只提示、不拦截；
     私密与机密保存后自动移入敏感库（需弹窗确认）
   - 编辑时：详情页「白名单标记」模块下方新增「保密级别」模块
   - 录入时：导入合规检查弹窗每个草稿可选密级（默认公开）；
     SEC-002 明文凭据统计密级后判「通过」
   - AI：确认卡 / 上下文包附加密级提示（仅提示）
   ═══════════════════════════════════════════════════════════════ */
const V5_SEC_LEVELS = [
  { key: 'public', label: '公开', tip: '默认级别：可正常检索、总结与白名单出站；不额外提示',
    desc: '默认级别：可正常检索、总结与白名单出站；不附加额外密级提示。' },
  { key: 'internal', label: '内部', tip: '仅提示、不拦截：智能分析与上下文包附加密级提示',
    desc: '仅提示、不拦截：智能分析确认卡与 AI 上下文包会附加「内部资料」提示；不自动移入敏感库。' },
  { key: 'private', label: '私密', tip: '自动移入敏感库（库内禁止出网）；由公开/内部上调需弹窗确认',
    desc: '保存后自动移入敏感库（库内一切内容禁止出网，白名单不生效）；上调需弹窗确认，下调不自动移出。' },
  { key: 'confidential', label: '机密', tip: '最高保护级别：自动移入敏感库（库内禁止出网）；需弹窗确认',
    desc: '最高保护级别：保存后自动移入敏感库（库内一切内容禁止出网，白名单不生效）；上调需弹窗确认。' }
];
const V5_SEC_MAP = {};
V5_SEC_LEVELS.forEach(l => { V5_SEC_MAP[l.key] = l; });

function v5SecNorm(k) {
  const s = String(k == null ? '' : k).trim().toLowerCase();
  if (V5_SEC_MAP[s]) return s;
  if (/^(公开|public)$/.test(s)) return 'public';
  if (/^(内部|internal)$/.test(s)) return 'internal';
  if (/^(私密|private)$/.test(s)) return 'private';
  if (/^(机密|confidential|secret)$/.test(s)) return 'confidential';
  return 'public';
}
function v5SecOf(it) { return v5SecNorm(it && (it.secLevel || it.security_level || it.securityLevel)); }
function v5SecOfDraft(d) { return v5SecNorm(d && (d.secLevel || d.security_level || d.securityLevel)); }
function v5SecLabel(k) { return V5_SEC_MAP[v5SecNorm(k)].label; }
function v5SecIsHigh(k) { const s = v5SecNorm(k); return s === 'private' || s === 'confidential'; }
function v5SecBadge(k, cls) {
  const s = v5SecNorm(k);
  return '<span class="sec-badge lv-' + s + (cls ? ' ' + cls : '') + '">' + V5_SEC_MAP[s].label + '</span>';
}
function v5SecLibOf(item) { return LIBRARIES.find(l => l.id === (item.lib || 'lib_ds')) || LIBRARIES[0]; }
function v5SecSensitiveLib() { return LIBRARIES.find(l => l.mode === 'sensitive'); }

/* ── 日志动作标签 ─────────────────────────────────────────────── */
if (typeof ACTIONS !== 'undefined') {
  Object.assign(ACTIONS, {
    security_level_set: { label: '录入保密级别', cls: 'modify' },
    security_level_change: { label: '修改保密级别', cls: 'modify' },
    security_sensitive_move: { label: '自动移入敏感库', cls: 'move' }
  });
}

/* ── 详情页（编辑时）：白名单标记模块下方 ─────────────────────── */
function v5SecRowHtml(item) {
  const lv = v5SecOf(item);
  const lib = v5SecLibOf(item);
  const inSens = lib.mode === 'sensitive';
  const meta = V5_SEC_MAP[lv];
  return '<div class="sec-row" id="v5SecRow" data-v5sec-item="' + esc(item.id) + '">'
    + '<span class="sec-ic"><svg class="ic"><use href="#i-shield"/></svg></span>'
    + '<div class="sec-tx"><div class="sec-t"><b>保密级别</b>' + v5SecBadge(lv)
    + (inSens ? '<span class="sec-inlib">已归入敏感库 · ' + esc(lib.name) + '</span>' : '')
    + '</div><span class="sec-desc">' + esc(meta.desc) + '</span></div>'
    + '<div class="sec-opts" role="group" aria-label="修改保密级别">'
    + V5_SEC_LEVELS.map(l => '<button type="button" class="sec-opt lv-' + l.key + (l.key === lv ? ' on' : '') + '" data-v5sec-set="' + l.key + '" title="' + esc(l.tip) + '" aria-pressed="' + (l.key === lv) + '">' + l.label + '</button>').join('')
    + '</div></div>';
}

function v5SecDecorateDetail() {
  const item = ITEMS.find(i => i.id === state.selectedId);
  const pane = $('#detailPane'); if (!pane) return;
  const old = pane.querySelector('#v5SecRow'); if (old && old.parentNode) old.parentNode.removeChild(old);
  if (!item || item.deletedAt) return;
  const wl = pane.querySelector('.detail-inner > .wl-row'); if (!wl) return;
  const tmp = document.createElement('div');
  tmp.innerHTML = v5SecRowHtml(item);
  const row = tmp.firstElementChild;
  if (row) wl.parentNode.insertBefore(row, wl.nextSibling);
}

function v5SecApplyChange(item, level) {
  const from = v5SecOf(item), to = v5SecNorm(level);
  if (from === to) return false;
  const wasSens = v5SecLibOf(item).mode === 'sensitive';
  const sens = v5SecSensitiveLib();
  const fromLibId = item.lib || 'lib_ds';
  const needMove = v5SecIsHigh(to) && sens && fromLibId !== sens.id;
  item.secLevel = to;
  logItem(item, 'modify', '修改保密级别：' + v5SecLabel(from) + ' → ' + v5SecLabel(to) + (needMove ? '（自动移入敏感库「' + sens.name + '」）' : ''), {
    method: 'ui_click', details: { security_level: to, security_level_before: from, auto_move_library: needMove ? sens.id : null }
  });
  pushAppLog('security_level_change', '修改保密级别：' + item.id + '「' + item.title + '」' + v5SecLabel(from) + ' → ' + v5SecLabel(to) + (needMove ? '，自动移入敏感库「' + sens.name + '」' : ''), {
    feature: 'security', silent: true,
    details: { item_id: item.id, from: from, to: to, library_id: needMove ? sens.id : fromLibId }
  });
  if (needMove) {
    item.lib = sens.id;
    pushAppLog('security_sensitive_move', '自动移入敏感库：' + item.id + '「' + item.title + '」（保密级别 ' + v5SecLabel(to) + '）→「' + sens.name + '」', {
      feature: 'security', silent: true,
      details: { item_id: item.id, security_level: to, library_id: sens.id, from_library: fromLibId, reason: 'security_level' }
    });
    logItem(item, 'move', '自动移入敏感库「' + sens.name + '」：库内一切内容禁止出网，白名单在此库不生效', {
      method: 'ui_click', details: { library_id: sens.id, security_level: to, from_library: fromLibId }
    });
    const keepId = item.id;
    state.library = sens.id; state.category = null; state.tag = null; state.view = 'all';
    state.onlyWl = false; state.sel = new Set(); clearSearchUI();
    state.selectedId = keepId;
    renderAll();
    toast('已设为【' + v5SecLabel(to) + '】并自动移入敏感库「' + sens.name + '」：库内禁止出网');
    return true;
  }
  renderAll();
  const tail = wasSens && !v5SecIsHigh(to) ? ' · 条目仍在敏感库，未自动移出' : '';
  toast('保密级别已改为【' + v5SecLabel(to) + '】' + (to === 'internal' ? ' · 仅提示，不拦截' : '') + tail);
  return true;
}

function v5SecDetailClick(btn) {
  const item = ITEMS.find(i => i.id === state.selectedId); if (!item) return;
  const to = v5SecNorm(btn.dataset.v5secSet), from = v5SecOf(item);
  if (to === from) return;
  const lib = v5SecLibOf(item);
  const sens = v5SecSensitiveLib();
  if (v5SecIsHigh(to) && sens && lib.id !== sens.id) {
    confirmDlg({
      title: '加入敏感库确认',
      desc: '「' + item.title + '」' + v5SecLabel(from) + ' → ' + v5SecLabel(to),
      okLabel: '确认设为' + v5SecLabel(to) + '并入敏感库',
      html: '<div class="sec-cf">'
        + '<p class="code-note" style="margin-top:0">确认后：条目保密级别设为 <b>【' + v5SecLabel(to) + '】</b>，并<b>自动移入敏感库「' + esc(sens.name) + '」</b>。</p>'
        + '<ul class="sec-cf-list">'
        + '<li>敏感库内<b>一切内容禁止出网</b>：智能分析、总结页外部引擎、网页抓取均不可用；白名单在此库不生效。</li>'
        + '<li>本地检索、阅读、E0/E1 总结、图谱与备份照常可用。</li>'
        + '<li>本次修改写入条目操作日志与软件日志（哈希链）；下调密级不会自动移出敏感库。</li>'
        + '</ul></div>',
      onOk: function () { v5SecApplyChange(item, to); }
    });
    return;
  }
  v5SecApplyChange(item, to);
}

/* ── 导入合规检查（录入时）：草稿密级选择 + SEC-002 判通过 ─────── */
function v5SecCmpOptsHtml(draftIdx, cur, small) {
  return '<div class="sec-opts' + (small ? ' sm' : '') + '" role="group" aria-label="保密级别">'
    + V5_SEC_LEVELS.map(l => '<button type="button" class="sec-opt lv-' + l.key + (l.key === cur ? ' on' : '') + '" data-v5sec-cmp="' + l.key + '" data-draft="' + draftIdx + '" title="' + esc(l.tip) + '" aria-pressed="' + (l.key === cur) + '">' + l.label + '</button>').join('')
    + '</div>';
}

function v5SecCmpDesc(lv) {
  if (lv === 'public') return '默认【公开】；明文凭据（SEC-002）不合格时，选择 内部 / 私密 / 机密 后按密级受控保存并判通过。';
  if (lv === 'internal') return '【内部】仅作提示、不拦截；明文凭据按原样保存（不自动入敏感库）。';
  return '【' + v5SecLabel(lv) + '】明文凭据按密级受控保存；确认入库后自动移入敏感库（需弹窗确认）。';
}

function v5SecDecorateCompliance() {
  if (!CMP || !CMP.drafts) return;
  const body = $('#cmpBody'); if (!body) return;
  const cards = body.querySelectorAll('.cmp-draft');
  cards.forEach(function (card, i) {
    const d = CMP.drafts[i]; if (!d) return;
    const lv = v5SecOfDraft(d);
    const head = card.querySelector('.cd-head'); if (!head) return;
    const bar = document.createElement('div');
    bar.className = 'cmp-sec'; bar.dataset.draft = i;
    bar.innerHTML = '<span class="cmp-sec-ic"><svg class="ic"><use href="#i-shield"/></svg></span>'
      + '<div class="cmp-sec-tx"><b>保密级别 ' + v5SecBadge(lv) + '</b><span>' + esc(v5SecCmpDesc(lv)) + '</span></div>'
      + v5SecCmpOptsHtml(i, lv, false);
    head.parentNode.insertBefore(bar, head.nextSibling);
    /* 报告阶段：SEC-002 不合格行内嵌定密选项（默认公开 → 不合格；选密级后判通过） */
    if (CMP.stage === 'report' && lv === 'public') {
      const rows = card.querySelectorAll('table.rule-table tbody tr');
      let secRow = null;
      rows.forEach(function (tr) {
        const c = tr.querySelector('.rt-id');
        if (c && c.textContent.trim() === 'SEC-002') secRow = tr;
      });
      if (secRow && secRow.classList.contains('rt-fail')) {
        const cell = secRow.querySelector('td:last-child');
        if (cell && !cell.querySelector('.rt-sec')) {
          const box = document.createElement('div');
          box.className = 'rt-sec';
          box.innerHTML = '<span class="rt-sec-lb">定密后按密级受控保存：</span>'
            + v5SecCmpOptsHtml(i, lv, true)
            + '<em>默认【公开】→ 不合格；选保密级别后判定【通过】</em>';
          cell.appendChild(box);
        }
      }
    }
  });
}

function v5SecCmpSet(idx, level) {
  if (!CMP || !CMP.drafts || !CMP.drafts[idx]) return;
  const d = CMP.drafts[idx];
  const from = v5SecOfDraft(d), to = v5SecNorm(level);
  if (from === to) return;
  const rawRules = V5S_baseAnalyzeDraft(Object.assign({}, d, { secLevel: 'public' }));
  const credRule = rawRules.find(r => r.id === 'SEC-002');
  const credFail = !!(credRule && credRule.level === 'fail');
  d.secLevel = to;
  d.rules = analyzeDraft(d);
  d.refactored = null;
  renderCompliance();
  const sum = countLevels(CMP.drafts.flatMap(x => x.rules || []));
  pushAppLog('security_level_set', '导入合规检查定密：' + (d.title || '未命名') + ' ' + v5SecLabel(from) + ' → ' + v5SecLabel(to) + (credFail && to !== 'public' ? '（SEC-002 明文凭据按密级受控保存，判定改为通过）' : ''), {
    feature: 'import', page: 'modal-compliance', session_id: CMP.session, silent: true,
    details: { title: d.title, from: from, to: to, fail: sum.fail, warn: sum.warn, pass: sum.pass, auto_add_sensitive: v5SecIsHigh(to) }
  });
  let msg = '已定密为【' + v5SecLabel(to) + '】';
  if (credFail && to !== 'public') msg += ' · SEC-002 明文凭据判定改为通过';
  if (credFail && to === 'public') msg += ' · SEC-002 仍判不合格（阻断）';
  if (to === 'internal') msg += ' · 仅提示，不拦截';
  if (v5SecIsHigh(to)) msg += ' · 确认入库时需弹窗确认并自动移入敏感库';
  toast(msg);
}

let V5S_secCmpPending = false;

function v5SecCmpAskCommit(need) {
  if (!CMP) return;
  const sens = v5SecSensitiveLib();
  if (!sens) { CMP._secConfirmed = true; commitCompliance(); return; }
  V5S_secCmpPending = true;
  const list = need.map(function (d) {
    return '<li>' + v5SecBadge(v5SecOfDraft(d)) + ' <b>' + esc(d.title || '未命名') + '</b></li>';
  }).join('');
  confirmDlg({
    title: '加入敏感库确认',
    desc: '含【私密 / 机密】级资料 · 确认后自动移入敏感库',
    okLabel: '确认导入并移入敏感库',
    html: '<div class="sec-cf">'
      + '<p class="code-note" style="margin-top:0">下列资料被定为私密 / 机密级，确认入库后将<b>自动移入敏感库「' + esc(sens.name) + '」</b>：</p>'
      + '<ul class="sec-cf-list sec-cf-items">' + list + '</ul>'
      + '<ul class="sec-cf-list">'
      + '<li>敏感库内<b>一切内容禁止出网</b>：智能分析、总结页外部引擎、网页抓取均不可用；白名单在此库不生效。</li>'
      + '<li>本地检索、阅读、E0/E1 总结、图谱与备份照常可用。</li>'
      + '<li>确认前不写入资料库；取消则返回保密级别选择。</li>'
      + '</ul></div>',
    onOk: function () {
      V5S_secCmpPending = false;
      if (CMP) { CMP._secConfirmed = true; commitCompliance(); }
    }
  });
}

/* ── 覆盖：合规检查分析 / 重构 / 渲染 / 打开 / 提交 ───────────── */
const V5S_baseAnalyzeDraft = analyzeDraft;
analyzeDraft = function (d) {
  const rules = V5S_baseAnalyzeDraft.apply(this, arguments);
  const lv = v5SecOfDraft(d);
  if (lv !== 'public') {
    const r = rules.find(x => x.id === 'SEC-002');
    if (r && r.level === 'fail') {
      r.level = 'pass';
      r.fixable = false; r.fix = null; r.evidence = '';
      r.msg = lv === 'internal'
        ? '已定密为【内部】：明文凭据仅作提示、不拦截（按原样保存在条目；内部级不自动进敏感库）'
        : '已定密为【' + v5SecLabel(lv) + '】：明文凭据按密级受控保存，不阻断；确认入库后自动移入敏感库';
    }
  }
  return rules;
};

const V5S_baseRunRefactor = runRefactor;
runRefactor = function (d) {
  const lv = v5SecOfDraft(d);
  if (lv === 'public') return V5S_baseRunRefactor.apply(this, arguments);
  /* 非公开级：明文凭据不脱敏（受控保存）；用不命中 SEC-002 正则的占位符绕过改写，返回前还原 */
  const saved = [];
  let body = String(d.body || '');
  body = body.replace(/sk-[A-Za-z0-9_-]{8,}/g, function (m) {
    const t = 'X5SEC' + saved.length + 'ZX'; saved.push([t, m]); return t;
  });
  body = body.replace(/((?:api[_-]?key|password|passwd|token)\s*[:=]\s*)([^\s，。;]+)/gi, function (m, pre, val) {
    if (val === '[已脱敏:凭据]' || /^X5SEC\d+ZX$/.test(val)) return m;
    const t = 'X5SEC' + saved.length + 'ZX'; saved.push([t, val]); return pre + t;
  });
  const ref = V5S_baseRunRefactor.call(this, Object.assign({}, d, { body: body }));
  saved.forEach(function (p) { ref.body = ref.body.split(p[0]).join(p[1]); });
  return ref;
};

const V5S_baseRenderCompliance = renderCompliance;
renderCompliance = function () {
  const r = V5S_baseRenderCompliance.apply(this, arguments);
  try { v5SecDecorateCompliance(); } catch (e) { if (window.console) console.error('[v5 sec cmp]', e); }
  return r;
};

const V5S_baseOpenCompliance = openCompliance;
openCompliance = function (drafts) {
  (drafts || []).forEach(function (d) { d.secLevel = v5SecOfDraft(d); });
  return V5S_baseOpenCompliance.apply(this, arguments);
};

const V5S_baseCommitCompliance = commitCompliance;
commitCompliance = function () {
  if (!CMP) return V5S_baseCommitCompliance.apply(this, arguments);
  const levels = CMP.drafts.map(function (d) { return v5SecOfDraft(d); });
  const beforeIds = {};
  ITEMS.forEach(function (i) { beforeIds[i.id] = 1; });
  const r = V5S_baseCommitCompliance.apply(this, arguments);
  const created = ITEMS.filter(function (i) { return !beforeIds[i.id]; });
  if (!created.length) return r;
  const sens = v5SecSensitiveLib();
  const moved = [];
  created.forEach(function (c, i) {
    const lv = levels[i] || 'public';
    c.secLevel = lv;
    const high = v5SecIsHigh(lv);
    if (high && sens && (c.lib || 'lib_ds') !== sens.id) {
      c.lib = sens.id;
      moved.push(c);
      pushAppLog('security_level_set', '导入定密：' + c.id + '「' + c.title + '」保密级别【' + v5SecLabel(lv) + '】', {
        feature: 'import', page: 'modal-compliance', silent: true, details: { item_id: c.id, security_level: lv }
      });
      pushAppLog('security_sensitive_move', '导入定密后自动移入敏感库：' + c.id + '「' + c.title + '」（【' + v5SecLabel(lv) + '】）→「' + sens.name + '」', {
        feature: 'security', silent: true, details: { item_id: c.id, security_level: lv, library_id: sens.id, reason: 'security_level' }
      });
      logItem(c, 'move', '自动移入敏感库「' + sens.name + '」：保密级别【' + v5SecLabel(lv) + '】· 库内一切内容禁止出网，白名单在此库不生效', {
        method: 'ui_import', details: { library_id: sens.id, security_level: lv, from_library: 'lib_ds' }
      });
    } else {
      logItem(c, 'modify', '定密：保密级别【' + v5SecLabel(lv) + '】' + (lv === 'public' ? '（默认公开）' : '（录入时选择）'), {
        method: 'ui_import', details: { security_level: lv }
      });
      if (lv !== 'public') {
        pushAppLog('security_level_set', '导入定密：' + c.id + '「' + c.title + '」保密级别【' + v5SecLabel(lv) + '】', {
          feature: 'import', page: 'modal-compliance', silent: true, details: { item_id: c.id, security_level: lv }
        });
      }
    }
  });
  const sel = ITEMS.find(function (i) { return i.id === state.selectedId; });
  if (moved.length && sens && sel && (sel.lib || 'lib_ds') === sens.id) {
    state.library = sens.id; state.category = null; state.tag = null; state.view = 'all';
    state.onlyWl = false; state.sel = new Set(); state.selectedId = sel.id;
  }
  renderAll();
  if (moved.length && sens) {
    toast('已导入 ' + created.length + ' 篇 · ' + moved.length + ' 篇按【' + v5SecLabel(moved[0].secLevel) + '】级自动移入敏感库「' + sens.name + '」');
  } else if (created.some(function (c) { return v5SecOf(c) !== 'public'; })) {
    toast('已导入 ' + created.length + ' 篇 · 保密级别：' + created.map(function (c) { return v5SecLabel(v5SecOf(c)); }).filter(function (v, i, a) { return a.indexOf(v) === i; }).join(' / '));
  }
  return r;
};

/* ── 覆盖：详情渲染后插入保密级别模块 ─────────────────────────── */
const V5S_baseRenderDetail = renderDetail;
renderDetail = function () {
  const r = V5S_baseRenderDetail.apply(this, arguments);
  try { v5SecDecorateDetail(); } catch (e) { if (window.console) console.error('[v5 sec detail]', e); }
  return r;
};

/* ── 关闭确认框时：若取消「加入敏感库确认」，回到合规检查弹窗 ── */
const V5S_prevCloseModal = closeModal;
closeModal = function () {
  const was = state.modal;
  const r = V5S_prevCloseModal.apply(this, arguments);
  if (was === 'confirm' && V5S_secCmpPending) {
    V5S_secCmpPending = false;
    if (CMP) setTimeout(function () {
      if (CMP && !state.modal) { openModal('compliance'); renderCompliance(); }
    }, 30);
  }
  return r;
};

/* ── AI：确认卡密级提示 + 上下文包 security_level ─────────────── */
function v5SecAiHintHtml(g) {
  const ok = (g && g.ok) || [];
  const cnt = { public: 0, internal: 0, private: 0, confidential: 0 };
  ok.forEach(function (it) { cnt[v5SecOf(it)]++; });
  const parts = [];
  if (cnt.public) parts.push('公开 ' + cnt.public + ' 篇');
  if (cnt.internal) parts.push('内部 ' + cnt.internal + ' 篇');
  if (cnt.private) parts.push('私密 ' + cnt.private + ' 篇');
  if (cnt.confidential) parts.push('机密 ' + cnt.confidential + ' 篇');
  let body = '本次发送 ' + ok.length + ' 篇（' + parts.join('、') + '）。';
  if (!cnt.internal && !cnt.private && !cnt.confidential) {
    body += '全部为【公开】级，无额外密级提示。';
  } else {
    if (cnt.internal) body += '【内部】级仅提示、不拦截：发送内容按内部资料处理，请确认接收范围与授权。';
    if (cnt.private + cnt.confidential) body += '【私密 / 机密】级仅提示、不拦截（正常情况下归入敏感库，不会出现在本列表）；请确认合规后再发送。';
  }
  return '<div class="ac-note sec-note" id="v5SecAiHint"><b>密级提示（仅提示，不拦截）：</b>' + esc(body) + '</div>';
}

const V5S_baseAiConfirmHtml = aiConfirmHtml;
aiConfirmHtml = function () {
  let html = V5S_baseAiConfirmHtml.apply(this, arguments);
  const g = AI.gate || { ok: [] };
  (g.ok || []).forEach(function (it) {
    const lv = v5SecOf(it);
    const needle = '<span>' + esc(it.title) + '</span><span class="mk">';
    if (html.indexOf(needle) >= 0) html = html.replace(needle, '<span>' + esc(it.title) + '</span>' + v5SecBadge(lv, 'sm ac-sec') + '<span class="mk">');
  });
  const hint = v5SecAiHintHtml(g);
  if (html.indexOf('<div class="ac-acts">') >= 0) html = html.replace('<div class="ac-acts">', hint + '<div class="ac-acts">');
  return html;
};

const V5S_baseBuildContext = buildContext;
buildContext = function (item) {
  const lv = v5SecOf(item);
  const base = V5S_baseBuildContext.apply(this, arguments);
  const lines = String(base).split('\n');
  let end = -1;
  for (let i = 1; i < lines.length; i++) { if (lines[i] === '---') { end = i; break; } }
  if (end > 0) lines.splice(end, 0, 'security_level: ' + lv);
  let out = lines.join('\n');
  if (lv !== 'public') {
    const notice = lv === 'internal'
      ? '## 密级提示\n- 本资料保密级别为【内部】：仅作提示、不拦截；对外发送或粘贴给外部 AI 前，请先确认接收范围与授权。'
      : '## 密级提示\n- 本资料保密级别为【' + v5SecLabel(lv) + '】：已归入敏感库并禁止出网；仅限本机与授权人员范围使用，切勿粘贴给外部 AI 或公开传播。';
    out = out.replace('\n## 摘要\n', '\n' + notice + '\n\n## 摘要\n');
  }
  return out;
};

const V5S_baseBuildStructured = buildStructured;
buildStructured = function (item) {
  const base = V5S_baseBuildStructured.apply(this, arguments);
  const out = { schema_version: base.schema_version, id: base.id, type: base.type, title: base.title, security_level: v5SecOf(item) };
  Object.keys(base).forEach(function (k) { if (!(k in out)) out[k] = base[k]; });
  return out;
};

/* 导入预览 frontmatter：补 security_level: public */
if (typeof v5ImpPreviewText === 'function') {
  const V5S_baseImpPreviewText = v5ImpPreviewText;
  v5ImpPreviewText = function () {
    const r = V5S_baseImpPreviewText.apply(this, arguments);
    return String(r).replace(/^(type: [^\n]+)$/gm, '$1\nsecurity_level: public');
  };
}

/* ── 交互：详情页修改密级 / 合规弹窗定密 / 入库前敏感库确认 ───── */
document.addEventListener('click', function (e) {
  const t = e.target;
  if (!t || !t.closest) return;
  const setBtn = t.closest('[data-v5sec-set]');
  if (setBtn) { e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation(); v5SecDetailClick(setBtn); return; }
  const cmpBtn = t.closest('[data-v5sec-cmp]');
  if (cmpBtn) { e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation(); v5SecCmpSet(+cmpBtn.dataset.draft, cmpBtn.dataset.v5secCmp); return; }
  const commitBtn = t.closest('[data-cmp="commit"]');
  if (commitBtn && CMP && !CMP._secConfirmed) {
    const need = CMP.drafts.filter(function (d) { return v5SecIsHigh(v5SecOfDraft(d)); });
    if (need.length) {
      e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation();
      v5SecCmpAskCommit(need);
    }
  }
}, true);
