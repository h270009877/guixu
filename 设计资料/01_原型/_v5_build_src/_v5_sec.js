/* =====================================================================
   v5.0 · 条目保密级别（security_level）
   public 公开 / internal 内部 / private 私密 / confidential 机密
   - 决策记录第 13 条：条目级密级仅提示、不拦截；
     private / confidential 保存或入库后弹窗确认，并自动移入敏感库
   - 编辑时：详情页「白名单标记」模块下方显示「保密级别」模块
   - 录入时：合规检查弹窗每个草稿可选密级（默认 public）
   - AI：确认卡与上下文包附加密级提示（仅提示）
   ---------------------------------------------------------------------
   重构说明（行为不变）：
   - 去重：密级表/徽标/选项组统一由 V5_SEC_LEVELS 生成，DOM 只建一次再复用
   - 修复：占位符碰撞、同名条目徽标错位、入库密级与草稿错位、
           CMP._secConfirmed 残留、空候选密级提示、上下文字段插入位置
   - 稳健：所有覆盖函数出错时降级为原逻辑结果，不中断主流程
   ===================================================================== */
const V5_SEC_LEVELS = [
  { key: 'public', label: '公开',
    tip: '默认级别：可正常检索、总结与白名单出站；不额外提示',
    desc: '默认级别：可正常检索、总结与白名单出站；不附加额外密级提示。' },
  { key: 'internal', label: '内部',
    tip: '仅提示、不拦截：智能分析与上下文包附加密级提示',
    desc: '仅提示、不拦截：智能分析确认卡与 AI 上下文包会附加「内部资料」提示；不自动移入敏感库。' },
  { key: 'private', label: '私密',
    tip: '自动移入敏感库（库内禁止出网）；由公开/内部上调需弹窗确认',
    desc: '保存后自动移入敏感库（库内一切内容禁止出网，白名单不生效）；上调需弹窗确认，下调不自动移出。' },
  { key: 'confidential', label: '机密',
    tip: '最高保护级别：自动移入敏感库（库内禁止出网）；需弹窗确认',
    desc: '最高保护级别：保存后自动移入敏感库（库内一切内容禁止出网，白名单不生效）；上调需弹窗确认。' }
];
const V5_SEC_MAP = Object.fromEntries(V5_SEC_LEVELS.map(l => [l.key, l]));
const V5_SEC_ALIAS = { '公开': 'public', '内部': 'internal', '私密': 'private', '机密': 'confidential', 'secret': 'confidential' };

function v5SecNorm(k) {
  const s = String(k == null ? '' : k).trim().toLowerCase();
  if (V5_SEC_MAP[s]) return s;
  return V5_SEC_ALIAS[s] || 'public';
}
function v5SecOf(it) {
  return v5SecNorm(it && (it.secLevel || it.security_level || it.securityLevel));
}
function v5SecOfDraft(d) {
  return v5SecNorm(d && (d.secLevel || d.security_level || d.securityLevel));
}
function v5SecLabel(k) { return V5_SEC_MAP[v5SecNorm(k)].label; }
function v5SecIsHigh(k) { const s = v5SecNorm(k); return s === 'private' || s === 'confidential'; }
function v5SecBadge(k, cls) {
  const s = v5SecNorm(k);
  return '<span class="sec-badge lv-' + s + (cls ? ' ' + cls : '') + '">' + V5_SEC_MAP[s].label + '</span>';
}
function v5SecLibOf(item) {
  return LIBRARIES.find(l => l.id === (item.lib || 'lib_ds')) || LIBRARIES[0];
}
function v5SecSensitiveLib() { return LIBRARIES.find(l => l.mode === 'sensitive'); }

/* 生成四档按钮组（详情模块与合规弹窗共用；dataAttr 决定点击分发） */
function v5SecOptsHtml(cur, opt) {
  const o = opt || {};
  const attr = o.attr || 'data-v5sec-set';
  const extra = o.draft == null ? '' : ' data-draft="' + o.draft + '"';
  return '<div class="sec-opts' + (o.small ? ' sm' : '') + '" role="group" aria-label="保密级别">'
    + V5_SEC_LEVELS.map(l => '<button type="button" class="sec-opt lv-' + l.key + (l.key === cur ? ' on' : '')
      + '" ' + attr + '="' + l.key + '"' + extra + ' title="' + esc(l.tip) + '" aria-pressed="' + (l.key === cur) + '">'
      + l.label + '</button>').join('')
    + '</div>';
}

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
  return '<div class="sec-row" id="v5SecRow" data-v5sec-item="' + esc(item.id) + '">'
    + '<span class="sec-ic"><svg class="ic"><use href="#i-shield"/></svg></span>'
    + '<div class="sec-tx"><div class="sec-t"><b>保密级别</b>' + v5SecBadge(lv)
    + (inSens ? '<span class="sec-inlib">已归入敏感库 · ' + esc(lib.name) + '</span>' : '')
    + '</div><span class="sec-desc">' + esc(V5_SEC_MAP[lv].desc) + '</span></div>'
    + v5SecOptsHtml(lv)
    + '</div>';
}

function v5SecDecorateDetail() {
  const pane = $('#detailPane'); if (!pane) return;
  const old = pane.querySelector('#v5SecRow'); if (old && old.parentNode) old.parentNode.removeChild(old);
  const item = ITEMS.find(i => i.id === state.selectedId);
  if (!item || item.deletedAt) return;
  const wl = pane.querySelector('.detail-inner > .wl-row'); if (!wl) return;
  const holder = document.createElement('div');
  holder.innerHTML = v5SecRowHtml(item);
  if (holder.firstElementChild) wl.parentNode.insertBefore(holder.firstElementChild, wl.nextSibling);
}

/* 把条目密级改成 level；需要时自动移入敏感库。返回是否发生变更 */
function v5SecApplyChange(item, level) {
  const from = v5SecOf(item), to = v5SecNorm(level);
  if (from === to) return false;
  const wasSens = v5SecLibOf(item).mode === 'sensitive';
  const sens = v5SecSensitiveLib();
  const fromLibId = item.lib || 'lib_ds';
  const needMove = v5SecIsHigh(to) && !!sens && fromLibId !== sens.id;
  item.secLevel = to;

  logItem(item, 'modify',
    '修改保密级别：' + v5SecLabel(from) + ' → ' + v5SecLabel(to)
    + (needMove ? '（自动移入敏感库「' + sens.name + '」）' : ''),
    { method: 'ui_click', details: { security_level: to, security_level_before: from, auto_move_library: needMove ? sens.id : null } });
  pushAppLog('security_level_change',
    '修改保密级别：' + item.id + '「' + item.title + '」' + v5SecLabel(from) + ' → ' + v5SecLabel(to)
    + (needMove ? '，自动移入敏感库「' + sens.name + '」' : ''),
    { feature: 'security', silent: true,
      details: { item_id: item.id, from: from, to: to, library_id: needMove ? sens.id : fromLibId } });

  if (needMove) {
    item.lib = sens.id;
    pushAppLog('security_sensitive_move',
      '自动移入敏感库：' + item.id + '「' + item.title + '」（保密级别 ' + v5SecLabel(to) + '）→「' + sens.name + '」',
      { feature: 'security', silent: true,
        details: { item_id: item.id, security_level: to, library_id: sens.id, from_library: fromLibId, reason: 'security_level' } });
    logItem(item, 'move',
      '自动移入敏感库「' + sens.name + '」：库内一切内容禁止出网，白名单在此库不生效',
      { method: 'ui_click', details: { library_id: sens.id, security_level: to, from_library: fromLibId } });
    state.library = sens.id; state.category = null; state.tag = null; state.view = 'all';
    state.onlyWl = false; state.sel = new Set(); clearSearchUI();
    state.selectedId = item.id;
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
  const item = ITEMS.find(i => i.id === state.selectedId);
  if (!item) return;
  const to = v5SecNorm(btn.dataset.v5secSet);
  if (to === v5SecOf(item)) return;
  const sens = v5SecSensitiveLib();
  if (v5SecIsHigh(to) && sens && v5SecLibOf(item).id !== sens.id) {
    confirmDlg({
      title: '加入敏感库确认',
      desc: '「' + item.title + '」' + v5SecLabel(v5SecOf(item)) + ' → ' + v5SecLabel(to),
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

/* ── 导入合规检查（录入时）：草稿定密 + SEC-002 判通过 ─────────── */
function v5SecCmpDesc(lv) {
  if (lv === 'public') return '默认【公开】；明文凭据（SEC-002）不合格时，选择 内部 / 私密 / 机密 后按密级受控保存并判通过。';
  if (lv === 'internal') return '【内部】仅作提示、不拦截；明文凭据按原样保存（不自动入敏感库）。';
  return '【' + v5SecLabel(lv) + '】明文凭据按密级受控保存；确认入库后自动移入敏感库（需弹窗确认）。';
}

function v5SecDecorateCompliance() {
  if (!CMP || !CMP.drafts) return;
  const body = $('#cmpBody'); if (!body) return;
  Array.prototype.forEach.call(body.querySelectorAll('.cmp-draft'), function (card, i) {
    const d = CMP.drafts[i]; if (!d) return;
    const lv = v5SecOfDraft(d);
    const head = card.querySelector('.cd-head'); if (!head) return;
    if (!card.querySelector('.cmp-sec')) {
      const bar = document.createElement('div');
      bar.className = 'cmp-sec'; bar.dataset.draft = i;
      bar.innerHTML = '<span class="cmp-sec-ic"><svg class="ic"><use href="#i-shield"/></svg></span>'
        + '<div class="cmp-sec-tx"><b>保密级别 ' + v5SecBadge(lv) + '</b><span>' + esc(v5SecCmpDesc(lv)) + '</span></div>'
        + v5SecOptsHtml(lv, { attr: 'data-v5sec-cmp', draft: i });
      head.parentNode.insertBefore(bar, head.nextSibling);
    }
    /* 报告阶段：SEC-002 不合格行内嵌定密选项（默认公开 → 不合格；选密级后判通过） */
    if (CMP.stage !== 'report' || lv !== 'public') return;
    const rows = card.querySelectorAll('table.rule-table tbody tr');
    for (let r = 0; r < rows.length; r++) {
      const idCell = rows[r].querySelector('.rt-id');
      if (!idCell || idCell.textContent.trim() !== 'SEC-002' || !rows[r].classList.contains('rt-fail')) continue;
      const cell = rows[r].querySelector('td:last-child');
      if (cell && !cell.querySelector('.rt-sec')) {
        const box = document.createElement('div');
        box.className = 'rt-sec';
        box.innerHTML = '<span class="rt-sec-lb">定密后按密级受控保存：</span>'
          + v5SecOptsHtml(lv, { attr: 'data-v5sec-cmp', draft: i, small: true })
          + '<em>默认【公开】→ 不合格；选保密级别后判定【通过】</em>';
        cell.appendChild(box);
      }
      break;
    }
  });
}

/* 合规弹窗内切换草稿密级 */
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
  CMP._secConfirmed = false;          /* 密级变化后必须重新确认 */
  renderCompliance();
  const sum = countLevels(CMP.drafts.flatMap(x => x.rules || []));
  pushAppLog('security_level_set',
    '导入合规检查定密：' + (d.title || '未命名') + ' ' + v5SecLabel(from) + ' → ' + v5SecLabel(to)
    + (credFail && to !== 'public' ? '（SEC-002 明文凭据按密级受控保存，判定改为通过）' : ''),
    { feature: 'import', page: 'modal-compliance', session_id: CMP.session, silent: true,
      details: { title: d.title, from: from, to: to, fail: sum.fail, warn: sum.warn, pass: sum.pass, auto_add_sensitive: v5SecIsHigh(to) } });
  let msg = '已定密为【' + v5SecLabel(to) + '】';
  if (credFail && to !== 'public') msg += ' · SEC-002 明文凭据判定改为通过';
  if (credFail && to === 'public') msg += ' · SEC-002 仍判不合格（阻断）';
  if (to === 'internal') msg += ' · 仅提示，不拦截';
  if (v5SecIsHigh(to)) msg += ' · 确认入库时需弹窗确认并自动移入敏感库';
  toast(msg);
}

let V5S_secCmpPending = false;

/* 入库前「加入敏感库确认」 */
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
analyzeDraft = function () {
  const rules = V5S_baseAnalyzeDraft.apply(this, arguments);
  const d = arguments[0];
  const lv = v5SecOfDraft(d);
  if (lv !== 'public' && Array.isArray(rules)) {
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
  /* 非公开级：明文凭据不脱敏（受控保存）。把凭据整段（键名与值）替换成占位符，
     使原 runRefactor 的 SEC-002 脱敏正则不命中，返回前再原样还原；占位符保证不在正文内出现 */
  let body = String((d && d.body) || '');
  let salt = 'X5SEC';
  while (body.indexOf(salt) >= 0) salt += 'Z';
  const saved = [];
  const keep = function (s) {
    const t = salt + saved.length + 'TV';
    saved.push([t, s]);
    return t;
  };
  body = body.replace(/sk-[A-Za-z0-9_-]{8,}/g, keep);
  body = body.replace(/(\b(?:api[_-]?key|password|passwd|token)\b)(\s*[:=]\s*)([^\s，。;]+)/gi,
    function (m, key, sep, val) {
      if (val === '[已脱敏:凭据]') return m;
      /* 键名也要改掉：否则 base 的 SEC-002 正则会按「键名 = 值」再次命中并脱敏 */
      return keep(key) + sep + (val.indexOf(salt) === 0 ? val : keep(val));
    });
  const ref = V5S_baseRunRefactor.call(this, Object.assign({}, d, { body: body }));
  if (ref && typeof ref.body === 'string') {
    saved.forEach(function (p) { ref.body = ref.body.split(p[0]).join(p[1]); });
  }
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
  V5S_secCmpPending = false;
  return V5S_baseOpenCompliance.apply(this, arguments);
};

const V5S_baseCommitCompliance = commitCompliance;
commitCompliance = function () {
  if (!CMP) return V5S_baseCommitCompliance.apply(this, arguments);
  /* 先固化每篇的密级与「可入库」草稿序列，避免与 base 内部顺序脱节 */
  CMP.drafts.forEach(function (d) { if (!d.refactored) d.refactored = runRefactor(d); });
  const eligible = CMP.drafts.filter(function (d) { return d.refactored && !d.refactored.blocking.length; });
  const levels = eligible.map(function (d) { return v5SecOfDraft(d); });
  const beforeIds = new Set(ITEMS.map(function (i) { return i.id; }));
  const r = V5S_baseCommitCompliance.apply(this, arguments);
  const created = ITEMS.filter(function (i) { return !beforeIds.has(i.id); });
  if (CMP) CMP._secConfirmed = false;             /* base 未完成提交（仍有阻断）：下次仍需确认 */
  if (!created.length) return r;

  const sens = v5SecSensitiveLib();
  const moved = [];
  created.forEach(function (c, i) {
    const lv = levels[i] || 'public';
    c.secLevel = lv;
    if (v5SecIsHigh(lv) && sens && (c.lib || 'lib_ds') !== sens.id) {
      c.lib = sens.id;
      moved.push(c);
      pushAppLog('security_level_set', '导入定密：' + c.id + '「' + c.title + '」保密级别【' + v5SecLabel(lv) + '】',
        { feature: 'import', page: 'modal-compliance', silent: true, details: { item_id: c.id, security_level: lv } });
      pushAppLog('security_sensitive_move',
        '导入定密后自动移入敏感库：' + c.id + '「' + c.title + '」（【' + v5SecLabel(lv) + '】）→「' + sens.name + '」',
        { feature: 'security', silent: true, details: { item_id: c.id, security_level: lv, library_id: sens.id, reason: 'security_level' } });
      logItem(c, 'move',
        '自动移入敏感库「' + sens.name + '」：保密级别【' + v5SecLabel(lv) + '】· 库内一切内容禁止出网，白名单在此库不生效',
        { method: 'ui_import', details: { library_id: sens.id, security_level: lv, from_library: 'lib_ds' } });
      return;
    }
    logItem(c, 'modify',
      '定密：保密级别【' + v5SecLabel(lv) + '】' + (lv === 'public' ? '（默认公开）' : '（录入时选择）'),
      { method: 'ui_import', details: { security_level: lv } });
    if (lv !== 'public') {
      pushAppLog('security_level_set', '导入定密：' + c.id + '「' + c.title + '」保密级别【' + v5SecLabel(lv) + '】',
        { feature: 'import', page: 'modal-compliance', silent: true, details: { item_id: c.id, security_level: lv } });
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
    const labels = [];
    created.forEach(function (c) { const l = v5SecLabel(v5SecOf(c)); if (labels.indexOf(l) < 0) labels.push(l); });
    toast('已导入 ' + created.length + ' 篇 · 保密级别：' + labels.join(' / '));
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

/* ── 关闭确认框：取消「加入敏感库确认」时回到合规检查弹窗 ─────── */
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

/* ── AI：确认卡密级提示 + 上下文包 / 结构化对象 security_level ── */
function v5SecAiHintHtml(g) {
  const ok = (g && g.ok) || [];
  if (!ok.length) return '';
  const cnt = { public: 0, internal: 0, private: 0, confidential: 0 };
  ok.forEach(function (it) { cnt[v5SecOf(it)]++; });
  const parts = V5_SEC_LEVELS.filter(l => cnt[l.key]).map(l => l.label + ' ' + cnt[l.key] + ' 篇');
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
  let from = 0;
  (g.ok || []).forEach(function (it) {
    const needle = '<span>' + esc(it.title) + '</span><span class="mk">';
    const at = html.indexOf(needle, from);
    if (at < 0) return;
    const rep = '<span>' + esc(it.title) + '</span>' + v5SecBadge(v5SecOf(it), 'sm ac-sec') + '<span class="mk">';
    html = html.slice(0, at) + rep + html.slice(at + needle.length);
    from = at + rep.length;
  });
  const hint = v5SecAiHintHtml(g);
  if (hint && html.indexOf('<div class="ac-acts">') >= 0) {
    html = html.replace('<div class="ac-acts">', hint + '<div class="ac-acts">');
  }
  return html;
};

const V5S_baseBuildContext = buildContext;
buildContext = function (item) {
  const lv = v5SecOf(item);
  let out = String(V5S_baseBuildContext.apply(this, arguments));
  const lines = out.split('\n');
  let end = -1, typeAt = -1;
  for (let i = 1; i < lines.length; i++) {
    if (lines[i] === '---') { end = i; break; }
    if (typeAt < 0 && lines[i].indexOf('doc_type:') === 0) typeAt = i;
  }
  if (end > 0 && !lines.slice(1, end).some(l => l.indexOf('security_level:') === 0)) {
    const field = 'security_level: ' + lv;
    if (typeAt >= 0) lines.splice(typeAt + 1, 0, field);
    else lines.splice(end, 0, field);
  }
  out = lines.join('\n');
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
  const out = {
    schema_version: base.schema_version, id: base.id, type: base.type,
    security_level: v5SecOf(item)
  };
  Object.keys(base).forEach(function (k) { if (!(k in out)) out[k] = base[k]; });
  return out;
};

/* 导入预览 frontmatter：type 行后补 security_level: public */
if (typeof v5ImpPreviewText === 'function') {
  const V5S_baseImpPreviewText = v5ImpPreviewText;
  v5ImpPreviewText = function () {
    const r = V5S_baseImpPreviewText.apply(this, arguments);
    return String(r).replace(/^(type: [^\n]+)$/gm, '$1\nsecurity_level: public');
  };
}

/* ── 交互分发（捕获阶段，先于 v4 全局委托；不改变原行为） ─────── */
document.addEventListener('click', function (e) {
  const t = e.target;
  if (!t || !t.closest) return;
  const setBtn = t.closest('[data-v5sec-set]');
  if (setBtn) {
    e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation();
    v5SecDetailClick(setBtn);
    return;
  }
  const cmpBtn = t.closest('[data-v5sec-cmp]');
  if (cmpBtn) {
    e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation();
    v5SecCmpSet(+cmpBtn.dataset.draft, cmpBtn.dataset.v5secCmp);
    return;
  }
  const commitBtn = t.closest('[data-cmp="commit"]');
  if (commitBtn && CMP && !CMP._secConfirmed) {
    const need = CMP.drafts.filter(function (d) { return v5SecIsHigh(v5SecOfDraft(d)); });
    if (need.length) {
      e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation();
      v5SecCmpAskCommit(need);
    }
  }
}, true);
