/* 归墟 v0.9.0 前端（原生 JS，无构建；界面 1:1 复刻 原型 v5.0：宽侧栏 + 圆角窗口 + 胶囊搜索 + 工作台 hm-* / 列表 list-row / 详情 detail-inner + 五页签）：工作台 / 总结页 / 标签筛选 / 关系谱 / 相似推荐 / 合规 / 采集 / 页面结构嗅探 / 浏览器插件配对与站点规则库 / AI 智能分析 / 文本入库 / 图文笔记 / 备份中心 / 知识包 */
'use strict';

const state = { libs: [], curLib: null, items: [], allItems: [], q: '', tag: '', cat: '', secFilter: '', onlyWl: false, tags: [], selected: null, checked: [], item: null, logs: [], settings: { outbound_enabled: false }, view: 'home', wb: null, graph: null, summary: null, similar: null, detailTab: 'summary', itemEvents: null, versions: null, sort: 'updated', homeAiQ: '', tocTab: 'outline', reqSeq: { open: 0, summary: 0, similar: 0, events: 0, versions: 0 } };
/* 类型映射（与原型 v5.0 TYPES 一致：图标 / 标签） */
const TYPES = {
  md:   { label: 'Markdown', short: 'MD',   icon: 'i-hash' },
  note: { label: '笔记',     short: 'NOTE', icon: 'i-note' },
  web:  { label: '网页剪藏', short: 'WEB',  icon: 'i-globe' },
  pdf:  { label: 'PDF',      short: 'PDF',  icon: 'i-doc' },
  json: { label: '结构化',   short: 'JSON', icon: 'i-code' },
  doc:  { label: 'Word 文档', short: 'DOC',  icon: 'i-doc' },
  xlsx: { label: 'Excel 表格', short: 'XLS', icon: 'i-table' },
  draw: { label: '画图',     short: 'DRAW', icon: 'i-pen' },
  dtable: { label: '数据表', short: 'TABLE', icon: 'i-table' },
  pptx: { label: 'PPT 演示', short: 'PPT',  icon: 'i-slides' },
  csv:  { label: 'CSV 数据表', short: 'CSV', icon: 'i-table' },
  chart: { label: '图表',     short: 'CHART', icon: 'i-img' },
  mind: { label: '思维导图', short: 'MIND', icon: 'i-mind' },
  board: { label: '画板', short: 'BOARD', icon: 'i-board' }
};
const CATS = ['设计规范', '提示词库', '项目资料', '客户与报价', '阅读剪藏', '未分类'];
const SEC_DESC = {
  public: '默认级别：可正常检索、总结与白名单出站；不附加额外密级提示。',
  internal: '仅提示、不拦截：智能分析与上下文包附加「内部资料」密级提示。',
  private: '私密：自动归入敏感库（禁止导出与出网）；由公开/内部上调需弹窗确认。',
  confidential: '机密：最高保护级别；自动归入敏感库并自动加入受保护白名单（需弹窗确认）。'
};
const EV_LABEL = { create: '创建条目', edit: '编辑条目', read: '阅读', summary_generate: '生成总结页', summary_confirm: '确认/撤回总结', summary_edit: '编辑总结', summary_remove: '移除总结页', summary_stale: '总结过期', whitelist_set: '加入白名单', whitelist_clear: '移出白名单', security_change: '切换密级', delete: '移入回收站', restore: '还原', version_restore: '恢复历史版本', move: '移动', lock: '锁定条目', unlock: '解锁条目', duplicate: '复制条目', office_create: '新建办公文件', office_save: '保存办公文件' };
const ACTIONS = {
  app_start: '启动', vault_open: '打开库', library_create: '新建库', library_switch: '切换库',
  library_egress_change: '出站策略', item_create: '新建条目', item_edit: '编辑条目', item_move: '移动条目', search: '检索',
  whitelist_mark: '加入保护', whitelist_unmark: '移出保护', whitelist_backfill: '启动补标',
  egress_allowed: '出站通过', egress_blocked: '出站拒绝',
  security_level_change: '切换密级', security_sensitive_move: '移入敏感库',
  export_ok: '导出', export_blocked: '导出拦截',
  compliance_check: '合规校验', compliance_refactor: '自动重构',
  web_fetch_start: '开始抓取', web_fetch_done: '抓取结束', import_commit: '网页入库',
  asset_localize: '图片本地化', split_apply: '章节拆分', web_batch_done: '批量抓取',
  ai_switch_on: '开启出站', ai_switch_off: '关闭出站',
  ai_config_update: 'AI 服务配置', ai_blocked: 'AI 出站拒绝', ai_request: 'AI 请求', ai_response: 'AI 响应',
  summary_generate: '生成总结', summary_confirm: '确认总结', summary_edit: '编辑总结',
  summary_stale: '总结过期', summary_remove: '移除总结页', summary_restore: '恢复总结历史',
  note_capture_start: '文本入库', note_capture_done: '入库完成',
  backup_run: '运行备份', backup_run_failed: '备份失败', backup_verify: '校验备份',
  kbpack_export: '导出知识包', kbpack_import: '导入知识包',
  sniff_start: '嗅探开始', sniff_done: '嗅探完成', sniff_failed: '嗅探失败', sniff_rule_save: '嗅探规则录入',
  sniff_rule_update: '修改站点规则', sniff_rule_delete: '删除站点规则',
  plugin_pair_code: '生成配对码', plugin_pair: '插件配对', plugin_revoke: '撤销插件', plugin_capture: '插件采集',
  item_lock: '锁定条目', item_unlock: '解锁条目', item_duplicate: '复制条目', item_delete: '移入回收站', item_restore: '恢复历史版本', office_create: '新建办公文件', office_save: '保存办公文件'
};
const WL_TEXT = { unmarked: '未受保护', active: '受保护', stale: '受保护 · 内容已变更', pending: '受保护 · 标识待复核' };
const SEC = { public: '公开', internal: '内部', private: '私密', confidential: '机密' };
const EL_TYPE = { text: '文字', code: '代码', image: '图片', table: '表格', link: '链接', file: '文件', video: '视频', audio: '音频' };
const $ = (s, r = document) => r.querySelector(s);
/* v0.15.0（P0-3）：请求令牌 —— 详情各异步读取各带一个自增序号，响应回来只认最新一次，避免慢响应把旧条目的数据写进新条目 */
function reqToken(kind) {
  if (!state.reqSeq) state.reqSeq = {};
  state.reqSeq[kind] = (state.reqSeq[kind] || 0) + 1;
  return state.reqSeq[kind];
}
function reqStale(kind, tok) { return !state.reqSeq || state.reqSeq[kind] !== tok; }
/* 切换知识库 / 关掉当前详情时：所有在途的详情读取一律作废 */
function invalidateDetailRequests() { ['open', 'summary', 'similar', 'events', 'versions'].forEach(k => reqToken(k)); }

/* v0.16.0：本地收藏 / 置顶 —— 仅存这台电脑的浏览器本地存储（localStorage），按知识库分开存放；
   不联网、不改后端、不改条目密级 / 白名单 / 导出；旧库没有收藏数据就当作空列表 */
function favKey(lib) { return 'gx_fav_v1_' + (lib || state.curLib || 'default'); }
function favList(lib) {
  try {
    const a = JSON.parse(localStorage.getItem(favKey(lib)) || '[]');
    return Array.isArray(a) ? a.filter(x => typeof x === 'string') : [];
  } catch (e) { return []; }
}
function isFav(id, lib) { return favList(lib).includes(id); }
function toggleFav(id, lib) {
  const L = lib || state.curLib || 'default';
  const cur = favList(L);
  const i = cur.indexOf(id);
  if (i >= 0) cur.splice(i, 1); else cur.push(id);
  try { localStorage.setItem(favKey(L), JSON.stringify(cur.slice(-800))); } catch (e) { /* 本地存储不可用：仅本次不持久化 */ }
  return i < 0;
}

function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
function fmtTime(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (isNaN(d)) return iso;
  const p = n => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}
function toast(msg) {
  const el = $('#toast');
  el.textContent = msg; el.classList.add('show');
  clearTimeout(toast._t); toast._t = setTimeout(() => el.classList.remove('show'), 2400);
}
async function api(path, opt = {}) {
  const { timeout = 15000, ...rest } = opt;
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeout);
  try {
    const res = await fetch('/api/v1' + path, { headers: { 'Content-Type': 'application/json' }, signal: ctl.signal, ...rest });
    let data = {};
    try { data = await res.json(); } catch (e) { /* 非 JSON 响应按状态码报错 */ }
    if (!res.ok) { const err = new Error((data.error && data.error.message) || ('请求失败（' + res.status + '）')); err.code = data.error && data.error.code; err.status = res.status; throw err; }
    return data;
  } catch (e) {
    if (e && e.name === 'AbortError') throw new Error('请求超时：本地服务未响应');
    throw e;
  } finally {
    clearTimeout(timer);
  }
}
/* 防重复提交：执行期间禁用按钮 */
async function once(btn, fn) {
  if (btn) { if (btn.disabled) return; btn.disabled = true; }
  try { return await fn(); } finally { if (btn) btn.disabled = false; }
}
function wlDot(wl) {
  if (!wl) return '';
  const cls = wl.state === 'active' ? 'ok' : wl.state === 'stale' ? 'stale' : wl.state === 'pending' ? 'pending' : '';
  return `<span class="dot ${cls}" title="${esc(WL_TEXT[wl.state] || '')}"></span>`;
}
function secBadge(lvl, short) {
  const k = SEC[lvl] ? lvl : 'public';
  return `<span class="sec-badge lv-${k}${short ? ' sm' : ''}">${esc(short ? SEC[k] : ('密级：' + SEC[k]))}</span>`;
}
function shortDate(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (isNaN(d)) return String(iso).slice(0, 10);
  const p = n => String(n).padStart(2, '0');
  return `${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}
function typeOf(t) { return TYPES[t] || TYPES.note; }
function typeIc(t, cls) { const T = typeOf(t); return `<span class="type-ic ${cls || ''}"><svg class="ic"><use href="#${T.icon}"></use></svg></span>`; }
function curLibObj() { return (state.libs || []).find(l => l.library_id === state.curLib) || {}; }
function plainChars(s) { return String(s || '').replace(/\s/g, '').length; }
function chunkCount(s) { return Math.max(1, Math.ceil(String(s || '').length / 500)); }
function hl(text) {
  let out = esc(text || '');
  out = out.replace(/⟦/g, '<mark>').replace(/⟧/g, '</mark>');
  return out.replace(/\[([^\]]{1,60})\]/g, '<mark>$1</mark>');
}

/* ---------- 库 ---------- */
async function loadLibs() {
  const d = await api('/libraries');
  state.libs = d.libraries; state.curLib = d.current_library_id;
  const sel = $('#libSelect');
  sel.innerHTML = state.libs.map(l => `<option value="${esc(l.library_id)}" ${l.library_id === state.curLib ? 'selected' : ''}>${esc(l.name)}</option>`).join('');
  const cur = curLibObj();
  const badge = $('#libBadge');
  if (!cur) { badge.className = 'lib-badge'; badge.textContent = '无库'; return; }
  if (cur.mode === 'sensitive') {
    badge.className = 'lib-badge sens'; badge.textContent = cur.verified ? '敏感库 · 禁止出网' : '按敏感处理（策略异常）';
  } else {
    badge.className = 'lib-badge'; badge.textContent = '通用库';
  }
  badge.title = `出站策略代次 ${cur.generation}，校验${cur.verified ? '通过' : '未通过：' + cur.reason}`;
  const chip = $('#localChip');
  if (chip) chip.classList.toggle('sens', cur.mode === 'sensitive');
  renderSideStore();
}

async function loadSettings() {
  try {
    const d = await api('/settings');
    state.settings = Object.assign({ outbound_enabled: false }, d.settings || {});
  } catch (e) { /* 设置读取失败不阻断主流程，保持默认关闭 */ }
}

async function loadItems() {
  state.q = ''; state.tag = ''; state.cat = ''; state.secFilter = ''; state.onlyWl = false;
  if (state.view === 'inbox') state.cat = '未分类';
  const qInput = $('#qInput'); if (qInput) qInput.value = '';
  const clr = $('#gclear'); if (clr) clr.hidden = true;
  const [d, tg] = await Promise.all([
    api('/items?library_id=' + encodeURIComponent(state.curLib || '')),
    api('/tags?library_id=' + encodeURIComponent(state.curLib || '')).catch(() => ({ tags: [] }))
  ]);
  state.allItems = d.items;
  state.tags = tg.tags || [];
  applyItemFilter();
  $('#listTitle').textContent = state.view === 'inbox' ? '收件箱' : '全部知识';
  renderListFilters();
  renderList();
  updateShell();
}
function applyItemFilter() {
  let list = (state.allItems || []).slice();
  if (state.onlyWl) list = list.filter(it => (it.whitelist && it.whitelist.state !== 'unmarked') || it.protected);
  if (state.cat) list = list.filter(it => (it.category || '未分类') === state.cat);
  if (state.secFilter) list = list.filter(it => (it.security_level || 'public') === state.secFilter);
  if (state.tag) list = list.filter(it => (it.tags || []).some(t => String(t).toLowerCase() === state.tag.toLowerCase()));
  const dir = state.sort === 'title' ? 1 : -1;
  if (state.sort === 'title') list.sort((a, b) => String(a.title || '').localeCompare(String(b.title || ''), 'zh'));
  else { const k = state.sort === 'created' ? 'created' : 'updated'; list.sort((a, b) => String(b[k] || '').localeCompare(String(a[k] || '')) * 1); }
  /* v0.16.0：本机收藏的条目置顶到最前（收藏内部与其他条目仍保持当前排序；只在当前知识库生效） */
  try {
    const fv = favList();
    if (fv.length) {
      const pin = list.filter(x => fv.includes(x.id));
      if (pin.length) list = pin.concat(list.filter(x => !fv.includes(x.id)));
    }
  } catch (e) { /* 收藏读取失败不影响列表 */ }
  state.items = list;
  const n = list.length, total = (state.allItems || []).length;
  $('#listCount').textContent = `共 ${n} 篇`;
  const foot = $('#listFoot');
  if (foot) foot.innerHTML = `<span>已显示 ${n} 条${n !== total ? ' / 共 ' + total + ' 篇' : ''} · 仅本机</span><span>白名单 ${(state.allItems || []).filter(it => it.whitelist && it.whitelist.state === 'active').length} 篇</span>`;
}
/* 列表顶部筛选行（原型 v5.0：仅看白名单 + 保密级别下拉 + 标签 chips） */
function renderListFilters() {
  const box = $('#listFilters');
  if (!box) return;
  if (state.q) { box.innerHTML = ''; return; }
  const lv = state.secFilter || '';
  const opts = [['', '保密级别'], ['public', '公开'], ['internal', '内部'], ['private', '私密'], ['confidential', '机密']];
  let h = `<button class="chip-toggle${state.onlyWl ? ' on' : ''}" data-action="onlywl" type="button" title="只显示白名单生效的条目">仅看白名单</button>`;
  h += `<label class="v5-secf${lv ? ' on' : ''}" title="按保密级别筛选"><svg class="ic"><use href="#i-shield"></use></svg><select id="v5SecFilter" aria-label="按保密级别筛选">` +
    opts.map(o => `<option value="${o[0]}"${o[0] === lv ? ' selected' : ''}>${o[1]}</option>`).join('') + '</select></label>';
  const tc = {};
  (state.allItems || []).forEach(it => (it.tags || []).forEach(t => { tc[t] = (tc[t] || 0) + 1; }));
  const tags = Object.keys(tc).sort((a, b) => tc[b] - tc[a] || a.localeCompare(b, 'zh')).slice(0, 8);
  if (tags.length) {
    h += '<div class="v5-chips">' + tags.map(t => `<button class="v5-chip${state.tag && String(state.tag).toLowerCase() === String(t).toLowerCase() ? ' on' : ''}" data-action="tag" data-tag="${esc(t)}" type="button">#${esc(t)}<i>${tc[t]}</i></button>`).join('') + '</div>';
  }
  box.innerHTML = h;
  const sf = $('#v5SecFilter');
  if (sf) sf.onchange = () => { state.secFilter = sf.value; applyItemFilter(); renderListFilters(); renderList(); };
}
async function filterByTag(tag) {
  if (!tag) { state.tag = ''; applyItemFilter(); renderListFilters(); renderList(); updateShell(); return; }
  ensureLibraryView();
  state.tag = tag; state.q = '';
  try {
    const d = await api('/items?library_id=' + encodeURIComponent(state.curLib || '') + '&tag=' + encodeURIComponent(tag));
    state.allItems = d.items;
  } catch (e) { /* 退回本地过滤 */ }
  state.tag = tag;
  applyItemFilter();
  $('#listTitle').textContent = `标签「${tag}」`;
  renderListFilters();
  renderList();
  updateShell();
}
async function doSearch(q) {
  ensureLibraryView();
  state.q = q; state.tag = ''; state.cat = '';
  const d = await api('/search?q=' + encodeURIComponent(q) + '&library_id=' + encodeURIComponent(state.curLib || ''));
  state.items = d.results.map(r => ({ ...r, _search: true }));
  $('#listTitle').textContent = `搜索「${q}」`;
  $('#listCount').textContent = `共 ${state.items.length} 条`;
  renderListFilters();
  renderList();
  updateShell();
}
function renderList() {
  const box = $('#list');
  if (!box) return;
  if (!state.items.length) {
    box.innerHTML = `<div class="empty"><div class="em-ic"><svg class="ic"><use href="#i-book"></use></svg></div><h3>${state.q ? '没有命中' : state.onlyWl ? '没有受保护的条目' : '这个库还没有条目'}</h3><p>${state.q ? '换个词试试，或清空搜索查看全部' : '点左下角「导入资料」或「新建条目」开始收集'}</p></div>`;
    return;
  }
  box.innerHTML = state.items.map(it => {
    const wl = it.whitelist || { state: 'unmarked' };
    const on = it.id === state.selected;
    const chk = (state.checked || []).includes(it.id);
    let wlHtml = '';
    if (wl.state === 'active') wlHtml = '<span class="li-wl active" title="白名单 · 生效">白名单</span>';
    else if (wl.state === 'stale') wlHtml = '<span class="li-wl stale" title="白名单 · 已失效">白名单·已失效</span>';
    else if (wl.state === 'pending') wlHtml = '<span class="li-wl pending" title="白名单 · 待复核">白名单·待复核</span>';
    else if (wl.state === 'blocked') wlHtml = '<span class="li-wl blocked" title="白名单 · 已拦截">白名单·拦截</span>';
    const sec = (it.security_level && it.security_level !== 'public') ? `<span class="li-tag" title="保密级别">密级·${esc(SEC[it.security_level] || it.security_level)}</span>` : '';
    const flags = it.kind === 'element' ? '<span class="mini-flag">元素</span>' : '';
    const tags = (it.tags || []).slice(0, 2).map(t => `<span class="li-tag">#${esc(t)}</span>`).join('') + ((it.tags || []).length > 2 ? '<span class="li-tag more">+' + ((it.tags || []).length - 2) + '</span>' : '');
    const snip = it._search ? hl(it.snippet || '') : esc(it.snippet || '');
    const T = typeOf(it.type);
    const selCls = (wl.state === 'unmarked') ? '' : '';
    const locked = !!it.locked;
    const fav = isFav(it.id);
    const lockTag = locked ? '<span class="li-lock" title="已锁定：不可编辑、重命名、删除"><svg class="ic"><use href="#i-lock"></use></svg>已锁定</span>' : '';
    return `<div class="list-row${locked ? ' is-locked' : ''}${fav ? ' is-fav' : ''}" role="listitem" data-id="${esc(it.id)}">
      <button class="li-check${chk ? ' on' : ''}" type="button" data-action="sel" data-id="${esc(it.id)}" title="选择以批量标记白名单" aria-label="选择"><svg class="ic"><use href="#i-check"></use></svg></button>
      <button class="list-item${on ? ' active' : ''}${selCls}" type="button" data-action="open" data-id="${esc(it.id)}">
        <div class="li-top">${typeIc(it.type)}<span class="li-title">${esc(it.title)}</span></div>
        ${snip ? `<p class="li-snippet">${snip}</p>` : ''}
        <div class="li-meta">${wlHtml}${flags}${sec}${tags}${lockTag}<span class="li-date">${esc(shortDate(it.updated || it.created))}</span></div>
      </button>
      <button class="li-fav${fav ? ' on' : ''}" type="button" data-action="fav" data-id="${esc(it.id)}" title="${fav ? '已收藏（本机置顶）：点击取消收藏' : '收藏（仅存本机，置顶到最前）'}" aria-label="${fav ? '取消收藏' : '收藏'}" aria-pressed="${fav ? 'true' : 'false'}"><svg class="ic"><use href="#i-star"></use></svg></button>
    </div>`;
  }).join('');
}

async function openItem(id, opts = {}) {
  /* v0.15.0（P0-3）：每次打开先领一个新令牌；任何更晚的打开 / 切库都会让它作废，慢响应回来直接丢弃（不串条） */
  const openTok = reqToken('open');
  ensureLibraryView();
  /* v0.13.0：离开当前条目前的保护 —— 办公块编辑器嵌在正文里 / 图文编辑有未保存修改时，先询问或保存 */
  if (state.item && state.item.id !== id) {
    if (window.OfficeUI && OfficeUI.isEmbedOpen && OfficeUI.isEmbedOpen()) {
      OfficeUI.closeEmbed(() => openItem(id, opts));
      return;
    }
    if (window.BodyEdit && BodyEdit.isActive() && BodyEdit.isDirty()) {
      BodyEdit.unsavedBox(() => openItem(id, opts), '并打开');
      return;
    }
  }
  if (state.item && state.item.id === id && window.OfficeUI && OfficeUI.isEmbedOpen && OfficeUI.isEmbedOpen()) return;
  state._officeFail = null; /* v0.13.4：重新打开条目时允许再次自动进入编辑器 */
  try {
    const d = await api('/items/' + encodeURIComponent(id));
    if (reqStale('open', openTok)) return; /* 已点了别的条目 / 切了库：旧响应作废 */
    state.item = d.item; state.selected = id;
    state.summary = null; state.similar = null; state.itemEvents = null; state.versions = null;
    state.detailTab = 'body';
    /* 独立办公文件条目（v0.10.0 兼容）：打开后正文区直接嵌入办公编辑器，蓝工具栏 = 该类型编辑器的工具栏 */
    const autoOffice = !!(opts.editor !== false && d.item.office && d.item.office.editable && window.OfficeUI);
    state._skipBodyMount = autoOffice ? id : null;
    renderDetail();
    state._skipBodyMount = null;
    document.querySelectorAll('.list-row .list-item').forEach(el => el.classList.toggle('active', el.dataset.id === id));
    const pane = $('#detailPane'); if (pane) pane.scrollTop = 0;
    loadSummary(id); loadSimilar(id);
    if (autoOffice) setTimeout(() => {
      if (reqStale('open', openTok)) return;
      if (!state.item || state.item.id !== id || state.detailTab !== 'body') return;
      if (window.OfficeUI.isEmbedOpen && OfficeUI.isEmbedOpen()) return;
      openOfficeItem(id);
    }, 40);
  } catch (e) { if (!reqStale('open', openTok)) toast(e.message); }
}
/* v0.15.0（P0-2）：保存冲突后「重新加载最新（放弃我的修改）」—— 拉服务端最新条目、清掉本地草稿并重绘详情；成功后执行 after */
async function reloadLatestItem(id, after) {
  const tok = reqToken('open');
  try {
    const d = await api('/items/' + encodeURIComponent(id));
    if (reqStale('open', tok)) return false;
    if (!state.item || state.item.id !== id) return false;
    if (state.bodyDraft && state.bodyDraft.itemId === id) state.bodyDraft = null;
    state.item = d.item;
    state.summary = null; state.similar = null; state.itemEvents = null; state.versions = null;
    state._officeFail = null;
    renderDetail();
    loadSummary(id); loadSimilar(id);
    try { await refreshItems(); } catch (e) { /* 列表刷新失败不影响已加载的最新正文 */ }
    if (typeof after === 'function') after();
    return true;
  } catch (e) { toast(e.message); return false; }
}

/* ---------- 条目右键菜单（参考语雀：图标 + 文字 + 分组分隔线；保留锁定 / 导出图文笔记 / 导出 Markdown） ---------- */
function itemById(id) { return (state.allItems || []).find(x => x.id === id) || (state.items || []).find(x => x.id === id) || null; }
function fmtSize(n) {
  const b = Number(n) || 0;
  if (b < 1024) return b + ' B';
  if (b < 1024 * 1024) return (b / 1024).toFixed(1) + ' KB';
  return (b / 1024 / 1024).toFixed(1) + ' MB';
}
function downloadBlob(content, type, filename) {
  const blob = new Blob([content], { type });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = filename;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}
function closeItemMenu() {
  const m = $('#ctxMenu'); if (m) m.remove();
  document.querySelectorAll('.list-row.menu-open').forEach(r => r.classList.remove('menu-open'));
}
function openItemMenu(id, x, y) {
  const it = itemById(id); if (!it) return;
  closeItemMenu();
  const locked = !!it.locked;
  const lockHint = locked ? '已锁定，先解锁' : '';
  const acts = [
    ['open', '打开', 'i-book', ''],
    ['rename', locked ? '重命名 / 编辑' : '重命名', 'i-pencil', locked ? '已锁定，先解锁' : ''],
    ['duplicate', '复制为新条目', 'i-copy', ''],
    ['sep', '', '', ''],
    ['export-md', '导出 Markdown', 'i-download', ''],
    ['export-note', '导出图文笔记（HTML）', 'i-note', ''],
    ['sep', '', '', ''],
    ['lock', locked ? '解锁条目' : '锁定条目', locked ? 'i-unlock' : 'i-lock', locked ? '' : '锁定后不可编辑、重命名、删除'],
    ['sep', '', '', ''],
    ['delete', '删除（移入回收站）', 'i-trash', lockHint]
  ];
  const el = document.createElement('div');
  el.id = 'ctxMenu'; el.className = 'ctx-menu'; el.setAttribute('role', 'menu');
  el.innerHTML = acts.map(([k, label, ic, hint]) => {
    if (k === 'sep') return '<div class="ctx-sep" role="separator"></div>';
    const dis = locked && hint === '已锁定，先解锁';
    return `<button class="ctx-item${k === 'delete' ? ' danger' : ''}${dis ? ' is-dis' : ''}" type="button" role="menuitem" data-ctx="${k}" data-id="${esc(id)}"${dis ? ' aria-disabled="true"' : ''}><svg class="ic"><use href="#${ic}"></use></svg><span class="ctx-tx">${esc(label)}</span>${hint ? `<span class="ctx-hint">${esc(hint)}</span>` : ''}</button>`;
  }).join('');
  el.addEventListener('contextmenu', ev => ev.preventDefault());
  document.body.appendChild(el);
  const row = document.querySelector(`.list-row[data-id="${CSS.escape(id)}"]`);
  if (row) row.classList.add('menu-open');
  const w = el.offsetWidth, h = el.offsetHeight;
  el.style.left = Math.max(8, Math.min(x, window.innerWidth - w - 8)) + 'px';
  el.style.top = Math.max(8, Math.min(y, window.innerHeight - h - 8)) + 'px';
  el.addEventListener('click', ev => {
    const b = ev.target.closest('[data-ctx]'); if (!b) return;
    ev.stopPropagation();
    if (b.getAttribute('aria-disabled') === 'true') { const hn = b.querySelector('.ctx-hint'); toast(hn ? ('条目' + hn.textContent) : '条目已锁定'); return; }
    const act = b.dataset.ctx;
    closeItemMenu();
    runItemAction(act, id);
  });
  const first = el.querySelector('.ctx-item'); if (first) setTimeout(() => { try { first.focus(); } catch (e) { /* ignore */ } }, 0);
}
async function exportItemById(id, kind) {
  try {
    if (kind === 'note') {
      const d = await api('/items/' + encodeURIComponent(id) + '/note?format=html');
      downloadBlob(d.content, 'text/html;charset=utf-8', d.filename);
      toast(`已导出图文笔记：${d.filename}（${d.size} B，内嵌图片 ${(d.images && d.images.embedded) || 0} 张）`);
    } else {
      const d = await api('/items/' + encodeURIComponent(id) + '/export?format=md');
      downloadBlob(d.content, 'text/markdown;charset=utf-8', d.filename);
      toast(`已导出：${d.filename}（${d.size} B，已写软件日志）`);
    }
  } catch (e) { toast(e.message); }
}
async function runItemAction(act, id) {
  const it = itemById(id); if (!it) return;
  if (act === 'open') { openItem(id); return; }
  if (act === 'rename') {
    try {
      await openItem(id, { editor: false });
      if (state.item && state.item.locked) { toast('条目已锁定：请先解锁后再编辑'); return; }
      openEditModal();
    } catch (e) { toast(e.message); }
    return;
  }
  if (act === 'export-md') { await exportItemById(id, 'md'); return; }
  if (act === 'export-note') { await exportItemById(id, 'note'); return; }
  if (act === 'duplicate') {
    try {
      const d = await api('/items/' + encodeURIComponent(id) + '/duplicate', { method: 'POST', timeout: 30000 });
      await refreshItems();
      toast(`已复制为新条目：「${d.item.title}」`);
      await openItem(d.item.id);
    } catch (e) { toast(e.message); }
    return;
  }
  if (act === 'lock') {
    try {
      const d = await api('/items/' + encodeURIComponent(id) + '/lock', { method: 'POST', body: JSON.stringify({ locked: !it.locked }) });
      await refreshItems();
      if (state.item && state.item.id === id) { state.item = Object.assign({}, state.item, { locked: !!d.item.locked, locked_at: d.item.locked_at || null }); renderDetail(); }
      toast(d.item.locked ? '已锁定条目：不可编辑、重命名、删除' : '已解锁条目');
    } catch (e) { toast(e.message); }
    return;
  }
  if (act === 'delete') {
    if (it.locked) { toast('条目已锁定：请先解锁后再删除'); return; }
    confirmBox('移入回收站', `将把「${it.title}」整个条目文件夹移到本库的 99_回收站/（同时从列表与检索中移除，原始文件仍保留在回收站里，可手动还原）。确定继续？`, '移入回收站', async () => {
      try {
        const d = await api('/items/' + encodeURIComponent(id), { method: 'DELETE' });
        if (state.selected === id) { state.selected = null; state.item = null; renderDetail(); }
        state.checked = (state.checked || []).filter(x => x !== id);
        await refreshItems(); renderTabBar();
        toast(`已移入回收站：${d.title || ''}`);
      } catch (e) { toast(e.message); }
    });
  }
}
/* ---------- 正文办公块（v0.11.0 五类；v0.12.0 增加 图表 / 思维导图 共七类；v0.19.0 增加 画板 共八类）：知识文档是「圈」，办公块只长在圈的正文里 ----------
   在知识文档正文中新建办公块 = 在本文正文插入一块可编辑的办公内容：不新建独立条目，不改这篇知识文档的类型、标题、分类与主题；
   保存时生成标准 Office 原件（.docx / .xlsx / .pptx）放在这篇知识文档自己的 附件/ 目录，WPS / Microsoft Office 可直接打开。 */
const NEWFILE_KINDS = {
  doc: { label: '文档', ext: '.docx', icon: 'i-doc', fmt: 'Word 文档（.docx）',
    desc: '像写笔记一样编辑：标题、段落、加粗 / 斜体 / 下划线 / 删除线 / 颜色、对齐、列表、引用、表格、图片、分隔线。保存为标准 .docx，WPS 文字 / Microsoft Word 可直接打开、继续编辑并保存。' },
  sheet: { label: '表格', ext: '.xlsx', icon: 'i-table', fmt: 'Excel 工作簿（.xlsx）',
    desc: '类 Excel 在线表格：多工作表、字体 / 颜色 / 填充 / 边框 / 对齐、合并单元格、数字格式（数值 / 货币 / 百分比 / 日期）、冻结首行、常用公式（SUM、AVERAGE、MIN、MAX、COUNT、IF…）。保存为标准 .xlsx，WPS 表格 / Microsoft Excel 可直接打开。' },
  chart: { label: '图表', ext: '.xlsx', icon: 'i-chart', fmt: 'Excel 原生图表（.xlsx）',
    desc: '柱状图 / 条形图 / 折线图 / 面积图 / 饼图 / 环形图：像填表格一样改类别和数值，右侧实时预览，可调图表标题与图例。保存为标准 .xlsx（真实 Excel 图表对象 + 数据表），WPS 表格 / Microsoft Excel 打开即可看到图表并继续编辑。' },
  draw: { label: '画图', ext: '.pptx', icon: 'i-pen', fmt: '单页 PowerPoint 画布（.pptx）',
    desc: '语雀式白板画图：矩形 / 圆角矩形 / 椭圆 / 菱形、文本框、直线 / 箭头、自由画笔、图片，可拖动、缩放、改色、调层级。保存为单页 16:9 .pptx 画布，WPS 演示 / Microsoft PowerPoint 可打开并继续编辑每个图形。' },
  table: { label: '数据表', ext: '.xlsx', icon: 'i-table', fmt: 'Excel 数据表（.xlsx）',
    desc: '带字段类型的数据表：文本、单选（下拉选项）、数字、日期；支持多个视图、筛选、分组、排序、搜索、行高。保存为 .xlsx：单选列是 Excel 下拉列表，日期列是真正的日期格式，WPS 表格 / Excel 均可继续编辑。' },
  mind: { label: '思维导图', ext: '.xmind', icon: 'i-mind', fmt: 'XMind 思维导图（.xmind）',
    desc: '基于开源 simple-mind-map（MIT 许可证，可免费商用）：双击节点改文字，Tab 加子节点、Enter 加同级，支持思维导图 / 逻辑图 / 组织结构图 / 时间轴 / 鱼骨图，可拖动画布、滚轮缩放。保存为标准 .xmind 文件，XMind / WPS 思维导图可直接打开继续编辑。' },
  board: { label: '画板', ext: '.drawio', icon: 'i-board', fmt: 'draw.io 画板（.drawio）',
    desc: '架构图 / 流程图 / 自由布局三套模板：矩形、圆角矩形、椭圆、菱形、平行四边形、圆柱、文档、六边形、便签、文本、容器分组 11 种节点；拖节点移动、容器带动子节点、拖边缘圆点连线（折线 / 直线 / 曲线、标签、箭头、折点）、框选 / 对齐网格 / 缩放平移、属性面板改样式。保存为标准 .drawio 文件，draw.io / diagrams.net 可直接打开继续编辑，也可在归墟导出 SVG / PNG。' },
  ppt: { label: 'PPT', ext: '.pptx', icon: 'i-slides', fmt: 'PowerPoint 演示文稿（.pptx）',
    desc: '多页幻灯片：标题页 / 标题和内容 / 两栏 / 仅标题 / 空白版式，左侧缩略图管理（新建、复制、删除、上下移动），画布上编辑文字与形状、背景色、备注，一键全屏放映。保存为标准 .pptx。' }
};

/* 新建知识文档（普通归墟知识文档 = 圈）：办公块统一在知识文档正文里插入，不再从列表直接生成独立的 Office 条目 */
function openNewDocModal() {
  modal(`<h2>新建知识文档 <span class="muted" style="margin-left:0">先建好这篇知识文档（标题 / 分类 / 主题），创建后直接打开</span></h2>
    <div class="field"><label class="lb" for="ndTitle">标题（必填）</label><input id="ndTitle" maxlength="120" placeholder="如：2026 年 1 月投流复盘" autocomplete="off"></div>
    <div class="grid2"><div class="field"><label class="lb" for="ndCat">分类（可空，默认未分类）</label><input id="ndCat" maxlength="20" placeholder="如：项目资料" autocomplete="off"></div>
    <div class="field"><label class="lb" for="ndTopic">主题（默认 通用）</label><input id="ndTopic" maxlength="30" value="通用" autocomplete="off"></div></div>
    <div class="hint">建好后是一篇普通的归墟知识文档，正文可以直接用蓝工具栏做图文编辑（加粗、对齐、列表、表格、图片等），保存回 Markdown。需要 Office 文件（文档 / 表格 / 图表 / 画图 / 数据表 / 思维导图 / 画板 / PPT）时，从列表栏「＋」新建独立办公文件条目；正文中已有的办公块卡片仍可打开编辑或下载。新建知识文档本身不会生成独立的办公条目。</div>
    <div class="foot"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="ndGo" type="button">创建并打开</button></div>`, 'nf-modal');
  $('#ndGo').onclick = () => once($('#ndGo'), async () => {
    const title = ($('#ndTitle').value || '').trim();
    if (!title) { toast('请先填写知识文档标题'); $('#ndTitle').focus(); return; }
    try {
      const d = await api('/items', { method: 'POST', timeout: 30000, body: JSON.stringify({ title, body: '', category: ($('#ndCat').value || '').trim(), topic: ($('#ndTopic').value || '').trim() || '通用' }) });
      closeModal();
      await refreshItems(); await loadLibs();
      toast(`已新建知识文档：「${d.item.title}」`);
      await openItem(d.item.id);
    } catch (e) { toast(e.message); }
  });
  const t = $('#ndTitle'); if (t) t.focus();
}

/* 新建办公文件弹窗（v0.13.2 起两种用法共用一套类型选择 / 描述 / 标题字段）：
   ① 传 forItemId：在知识文档正文里新建「办公块」（POST /items/{id}/office-blocks，不新建独立条目）；
   ② 不传 forItemId（列表栏「＋」→ 新建独立办公文件）：在本库新建一条独立办公文件条目（POST /items/new-file），创建后直接打开编辑器。 */
function openNewFileModal(kind, forItemId) {
  const k0 = NEWFILE_KINDS[kind] ? kind : 'doc';
  state._nfKind = k0;
  const stand = !forItemId; /* 独立办公文件条目 */
  const owner = (!stand && state.item && state.item.id === forItemId) ? state.item : null;
  const head = stand
    ? `<h2>新建独立办公文件 <span class="muted" style="margin-left:0">在本库生成一条新条目，创建后直接打开编辑器</span></h2>`
    : `<h2>在正文中新建办公块 <span class="muted" style="margin-left:0">插入到知识文档「${esc(owner ? owner.title : '')}」的正文里</span></h2>`;
  const fields = stand
    ? `<div class="field"><label class="lb" for="nfTitle">文件标题（必填）</label><input id="nfTitle" maxlength="120" placeholder="如：2026 年 1 月投流复盘报告" autocomplete="off"></div>
    <div class="grid2"><div class="field"><label class="lb" for="nfCat">分类（可空，默认未分类）</label><input id="nfCat" maxlength="20" placeholder="如：项目资料" autocomplete="off"></div>
    <div class="field"><label class="lb" for="nfTopic">主题（默认 通用）</label><input id="nfTopic" maxlength="30" value="通用" autocomplete="off"></div></div>`
    : `<div class="field"><label class="lb" for="nfTitle">办公块标题（必填）</label><input id="nfTitle" maxlength="120" placeholder="如：2026 年 1 月投流复盘报告" autocomplete="off"></div>`;
  const hint = stand
    ? `创建后在本库生成一条<b>独立的办公文件条目</b>（不属于某篇知识文档的正文），并直接打开归墟编辑器；保存时写成标准 Office 文件（.docx / .xlsx / .pptx）、.xmind 思维导图或 .drawio 画板，放在该条目自己的 <code>附件/</code> 目录，WPS / Microsoft Office / XMind / draw.io 可直接打开继续编辑。`
    : `这块办公内容会长在这篇知识文档的<b>正文里</b>（正文末尾出现一张卡片，可随时打开编辑或下载）：它属于这篇知识文档、不新建独立条目，也不改这篇文档的标题、分类与主题；保存时写成标准 Office 文件（.docx / .xlsx / .pptx）、.xmind 思维导图或 .drawio 画板，放在本文自己的 <code>附件/</code> 目录，WPS / Microsoft Office / XMind / draw.io 可直接打开。`;
  modal(`${head}
    <div class="nf-kinds" role="tablist" aria-label="${stand ? '新建文件类型' : '办公块类型'}">${Object.keys(NEWFILE_KINDS).map(key => `<button type="button" class="nf-kind${key === k0 ? ' on' : ''}" data-nfk="${key}" aria-pressed="${key === k0}"><svg class="ic"><use href="#${NEWFILE_KINDS[key].icon}"></use></svg><b>${esc(NEWFILE_KINDS[key].label)}</b><i>${esc(NEWFILE_KINDS[key].ext)}</i></button>`).join('')}</div>
    <div class="nf-desc-box"><b id="nfFmt"></b><p class="nf-desc" id="nfDesc"></p></div>
    ${fields}
    <div class="hint">${hint}</div>
    <div class="foot"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="nfGo" type="button">${stand ? '创建并打开' : '插入并开始编辑'}</button></div>`, 'nf-modal');
  const setKind = (key) => {
    state._nfKind = key; const K = NEWFILE_KINDS[key];
    document.querySelectorAll('.nf-kind').forEach(b => { const on = b.dataset.nfk === key; b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on)); });
    $('#nfFmt').textContent = K.label + ' · ' + K.fmt; $('#nfDesc').textContent = K.desc;
    const t = $('#nfTitle'); if (t) t.placeholder = '如：' + (key === 'doc' ? '2026 年 1 月投流复盘报告' : key === 'sheet' ? '2026 年 1 月销售统计' : key === 'chart' ? '2026 年 1 月销售图表' : key === 'board' ? '系统架构图 / 报销审批流程' : key === 'mind' ? '2026 年度规划思维导图' : key === 'draw' ? '活动流程画布' : key === 'table' ? '客户跟进台账' : '季度工作汇报');
  };
  document.querySelectorAll('.nf-kind').forEach(b => b.onclick = () => setKind(b.dataset.nfk));
  setKind(k0);
  $('#nfGo').onclick = () => once($('#nfGo'), async () => {
    const kk = state._nfKind || k0;
    const title = ($('#nfTitle').value || '').trim();
    if (!title) { toast(stand ? '请先填写文件标题' : '请先填写办公块标题'); $('#nfTitle').focus(); return; }
    try {
      if (stand) {
        const cat = (($('#nfCat') && $('#nfCat').value) || '').trim();
        const tp = (($('#nfTopic') && $('#nfTopic').value) || '').trim() || '通用';
        const d = await api('/items/new-file', { method: 'POST', timeout: 30000, body: JSON.stringify({ kind: kk, title, category: cat, topic: tp }) });
        closeModal();
        await refreshItems(); await loadLibs();
        toast(`已新建 ${NEWFILE_KINDS[kk].label}：「${d.item.title}」`);
        await openItem(d.item.id);
      } else {
        const d = await api('/items/' + encodeURIComponent(forItemId) + '/office-blocks', { method: 'POST', timeout: 30000, body: JSON.stringify({ kind: kk, title }) });
        closeModal();
        if (d.item) { state.item = d.item; state.detailTab = 'body'; renderDetail(); }
        await refreshItems();
        toast(`已在正文插入${NEWFILE_KINDS[kk].label}块：「${d.block.title}」`);
        setTimeout(() => openBlockEditor(forItemId, d.block.id), 60);
      }
    } catch (e) { toast(e.message); }
  });
  const t = $('#nfTitle'); if (t) t.focus();
}

/* 列表栏「＋」弹出菜单（v0.13.2，用户批注：默认弹窗改为弹出菜单，第一项是新建知识文档，其后是八类独立办公文件） */
function buildNewFilePop() {
  const pop = $('#newFilePop');
  if (!pop) return;
  const kinds = Object.keys(NEWFILE_KINDS);
  pop.innerHTML = '<span class="bb-pop-lb">新建到本库</span>' +
    '<button class="bp-item first" type="button" role="menuitem" data-nnew="knowledge" title="新建一篇归墟知识文档（打开后在正文里可插入文档 / 表格 / 图表 / 画图 / 数据表 / 思维导图 / 画板 / PPT 办公块）"><svg class="ic"><use href="#i-book"></use></svg><b>新建知识文档</b><i>.md</i></button>' +
    '<span class="bp-sep"></span><span class="bb-pop-lb">新建独立办公文件（各自一条新条目）</span>' +
    kinds.map(k => {
      const K = NEWFILE_KINDS[k];
      return `<button class="bp-item" type="button" role="menuitem" data-nnew="${esc(k)}" title="新建独立的${esc(K.label)}文件（${esc(K.ext)}），保存为 ${esc(K.fmt)}"><svg class="ic"><use href="#${esc(K.icon)}"></use></svg><b>${esc(K.label)}</b><i>${esc(K.ext)}</i></button>`;
    }).join('');
}
function closeNewFilePop() {
  const btn = $('#btnNewFile'), pop = $('#newFilePop');
  if (pop) pop.hidden = true;
  if (btn) btn.setAttribute('aria-expanded', 'false');
}
function openNewFilePop() {
  const btn = $('#btnNewFile'), pop = $('#newFilePop');
  if (!btn || !pop) return;
  buildNewFilePop();
  pop.hidden = false; btn.setAttribute('aria-expanded', 'true');
  /* 固定定位在「＋」按钮正下方并右对齐；下方放不下时改为向上展开（避免被列表栏裁掉） */
  try {
    const r = btn.getBoundingClientRect();
    const pw = pop.offsetWidth || 240, ph = pop.offsetHeight || 320;
    let left = r.left + r.width - pw; if (left < 8) left = 8;
    let top = r.bottom + 6;
    if (top + ph > window.innerHeight - 8) top = Math.max(8, r.top - 6 - ph);
    pop.style.left = Math.round(left) + 'px'; pop.style.top = Math.round(top) + 'px';
  } catch (e) { /* ignore */ }
}
function toggleNewFilePop() {
  const pop = $('#newFilePop');
  if (!pop) return;
  if (pop.hidden) openNewFilePop(); else closeNewFilePop();
}
function onNewFilePick(v) {
  closeNewFilePop();
  if (v === 'knowledge') { openNewDocModal(); return; }
  if (NEWFILE_KINDS[v]) openNewFileModal(v);
}

/* ---------- 详情：Markdown 渲染（本地附件离线展示） / 结构化数据 / 页签 ---------- */
/* 正文里的图片 / 视频在采集时保存到条目 附件/assets/，Markdown 中改写为相对路径（附件/assets/xxx）。
   这里把相对路径映射到本机条目资源接口 /api/v1/items/<id>/asset/<path>，离线也能显示；
   未本地化的外链图片不自动加载（CSP 只允许本地资源），改为可点击的原文链接。 */
const MD_ASSET_PREFIX = '/api/v1/items/';
const MD_VIDEO_EXT = /^(mp4|webm|mov|m4v|ogv)$/i;
const MD_AUDIO_EXT = /^(mp3|m4a|aac|wav|ogg|flac)$/i;

function mdAssetUrl(url, itemId) {
  const u = String(url == null ? '' : url).trim();
  if (!u) return '';
  if (/^data:image\/(?:png|jpe?g|gif|webp|bmp|avif);base64,/i.test(u)) return u;
  if (/^https?:\/\//i.test(u)) return '';
  const clean = u.split('#')[0].split('?')[0].replace(/\\/g, '/').replace(/^\.\//, '');
  if (!itemId || !clean.startsWith('附件/') || clean.includes('..') || clean.includes(':')) return '';
  return MD_ASSET_PREFIX + encodeURIComponent(itemId) + '/asset/' + clean.split('/').map(encodeURIComponent).join('/');
}

function mdExtOf(url) {
  const m = String(url || '').split(/[?#]/)[0].toLowerCase().match(/\.([a-z0-9]+)$/);
  return m ? m[1] : '';
}

function mdMediaBlock(line, itemId, edit) {
  /* 独立成行的 [视频：xxx.mp4](附件/assets/xxx.mp4) → 本地播放器（音频同理）；edit=true 时加原子属性（图文编辑模式） */
  const m = String(line || '').trim().match(/^\[((?:视频|音频)[^\]\n]*)\]\(([^)\s]+)\)$/);
  if (!m) return '';
  const label = m[1], src = m[2], ext = mdExtOf(src), local = mdAssetUrl(src, itemId);
  if (!local) return '';
  const at = edit ? ' contenteditable="false"' : '';
  if (MD_VIDEO_EXT.test(ext)) {
    return '<figure class="md-media md-video"' + at + '><video controls preload="metadata" playsinline src="' + esc(local) + '"></video>' +
      '<figcaption>' + esc(label) + '</figcaption></figure>';
  }
  if (MD_AUDIO_EXT.test(ext)) {
    return '<figure class="md-media md-audio"' + at + '><audio controls preload="metadata" src="' + esc(local) + '"></audio>' +
      '<figcaption>' + esc(label) + '</figcaption></figure>';
  }
  return '';
}

/* v0.17.0：图片属性注释行 <!--gx-img w=480 h=300 a=left s=round-->（编辑保存时写在图片上一行，读 / 写共用；只认白名单键值） */
const IMG_META_RE = /^<!--gx-img\s+([a-z0-9= ]+?)\s*-->$/i;
function parseImgMeta(line) {
  const out = {};
  String(line || '').trim().split(/\s+/).forEach(kv => {
    const m = kv.match(/^(w|h|a|s)=([a-z0-9]+)$/i);
    if (!m) return;
    const k = m[1].toLowerCase(), v = m[2].toLowerCase();
    if (k === 'w' || k === 'h') { const n = parseInt(v, 10); if (n >= 16 && n <= 6000) out[k] = n; }
    else if (k === 'a' && (v === 'left' || v === 'center' || v === 'right')) out.a = v;
    else if (k === 's' && (v === 'round' || v === 'outline' || v === 'shadow')) out.s = v;
  });
  return out;
}
function mdImageBlock(line, itemId, edit, meta) {
  /* 独立成行的图片，或原型常见的「图片外链原网页」写法：[![alt](img)](href)；edit=true 时加原子属性（图文编辑模式原样保留） */
  const rawLine = String(line || '').trim();
  let m = rawLine.match(/^\[!\[([^\]]*)\]\(([^)\s]+)\)\]\(([^)\s]+)\)$/);
  let alt, src, href = '';
  if (m) { alt = m[1]; src = m[2]; href = m[3]; }
  else {
    m = rawLine.match(/^!\[([^\]]*)\]\(([^)\s]+)\)$/);
    if (!m) return '';
    alt = m[1]; src = m[2];
  }
  const rawAttr = edit ? ' data-md-raw="' + esc(rawLine) + '"' : '';
  const local = mdAssetUrl(src, itemId);
  if (!local) {
    if (/^https?:\/\//i.test(src)) {
      return '<p class="md-ext-img"' + (edit ? ' contenteditable="false"' + rawAttr : '') + '><a class="md-ext-link" href="' + esc(href || src) +
        '" target="_blank" rel="noopener noreferrer">外链图片（未本地化）：' + esc(alt || src) + '</a></p>';
    }
    return '<p class="md-ext-img"' + (edit ? ' contenteditable="false"' + rawAttr : '') + '><span class="chip">' + esc(alt || '图片') + '</span></p>';
  }
  const mt = (meta && typeof meta === 'object') ? meta : null;
  const imgStyle = [];
  if (mt && mt.w) imgStyle.push('width:' + mt.w + 'px');
  if (mt && mt.h) imgStyle.push('height:' + mt.h + 'px');
  if (imgStyle.length) imgStyle.push('max-width:100%');
  const imgAttr = imgStyle.length ? ' style="' + imgStyle.join(';') + '"' : '';
  const figCls = 'md-media md-figure' + (mt && mt.s ? ' fig-st-' + mt.s : '');
  const figSty = (mt && (mt.a === 'left' || mt.a === 'right')) ? ' style="text-align:' + mt.a + '"' : '';
  const img = '<img src="' + esc(local) + '" alt="' + esc(alt) + '"' + imgAttr + ' loading="lazy" decoding="async">';
  const linked = /^https?:\/\//i.test(href);
  const inner = linked ? '<a href="' + esc(href) + '" target="_blank" rel="noopener noreferrer">' + img + '</a>' : img;
  // 编辑模式：图块整体作为原子块（外链现在由 [![alt](src)](href) 写法承载，编辑保存不再依赖 data-md-raw）
  const at = edit ? ' contenteditable="false"' : '';
  /* v0.17.0：同时回写 data-fig-style，重载后「样式」菜单能正确勾选当前项，再保存也不丢样式 */
  const figAttr = (mt && mt.s) ? ' data-fig-style="' + mt.s + '"' : '';
  return '<figure class="' + figCls + '"' + at + figSty + figAttr + '>' + inner + '</figure>';
}

function mdInline(t, itemId) {
  const codes = [], lits = [];
  let s = String(t == null ? '' : t).replace(/`([^`]+)`/g, (m, c) => { codes.push(c); return '\u0000' + (codes.length - 1) + '\u0000'; });
  /* 反斜杠转义的字面字符（图文编辑模式保存时对 * _ [ ] < > 等做了转义）：先占位保护，最后按普通文字还原 */
  s = s.replace(/\\([\\`*_[\]<>#+\-.!>~|()])/g, (m, c) => { lits.push(c); return '\u0001' + (lits.length - 1) + '\u0001'; });
  s = esc(s);
  // 1) 图片外链原网页：[![alt](img)](href)
  s = s.replace(/\[!\[([^\]]*)\]\(([^)\s]+)\)\]\(([^)\s]+)\)/g, (m, alt, src, href) => {
    const local = mdAssetUrl(src, itemId);
    if (local) {
      const img = '<img class="md-inline-img" src="' + esc(local) + '" alt="' + alt + '" loading="lazy" decoding="async">';
      return /^https?:\/\//i.test(href) ? '<a href="' + esc(href) + '" target="_blank" rel="noopener noreferrer">' + img + '</a>' : img;
    }
    return /^https?:\/\//i.test(src) ? '<a href="' + esc(href || src) + '" target="_blank" rel="noopener noreferrer">外链图片：' + (alt || src) + '</a>' : (alt || '图片');
  });
  // 2) 行内图片
  s = s.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (m, alt, src) => {
    const local = mdAssetUrl(src, itemId);
    if (local) return '<img class="md-inline-img" src="' + esc(local) + '" alt="' + alt + '" loading="lazy" decoding="async">';
    return /^https?:\/\//i.test(src) ? '<a href="' + esc(src) + '" target="_blank" rel="noopener noreferrer">外链图片：' + (alt || src) + '</a>' : (alt || '图片');
  });
  // 3) 链接：本地附件（含音视频）→ 条目资源地址；http(s) → 新窗口打开
  s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (m, label, url) => {
    const local = mdAssetUrl(url, itemId);
    if (local) return '<a class="md-file-link" href="' + esc(local) + '" target="_blank" rel="noopener noreferrer">' + label + '</a>';
    if (/^https?:\/\//i.test(url)) return '<a href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">' + label + '</a>';
    return m;
  });
  s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  s = s.replace(/\*([^*\n]+)\*/g, '<em>$1</em>');
  /* 行内 HTML 白名单（图文编辑模式保存的下划线 / 删除线 / 文字颜色 / 换行 / 上下标 / 高亮）：只放行这几种固定写法，其余 < > 仍是普通文字 */
  s = s.replace(/&lt;(\/?)(u|s|sub|sup|mark)&gt;/g, '<$1$2>');
  s = s.replace(/&lt;br\s*\/?&gt;/g, '<br>');
  s = s.replace(/&lt;span style=&quot;color:\s*(#[0-9a-fA-F]{3,6})&quot;&gt;/g, '<span style="color:$1">');
  s = s.replace(/&lt;\/span&gt;/g, '</span>');
  /* 还原反斜杠转义字面字符（esc 后再输出，仍是普通文字） */
  s = s.replace(/\u0001(\d+)\u0001/g, (m, n) => esc(lits[Number(n)]));
  return s.replace(/\u0000(\d+)\u0000/g, (m, n) => '<code>' + esc(codes[Number(n)]) + '</code>');
}

/* 办公块原件兼容说明（卡片元信息行用）：思维导图是标准 .xmind，其余是标准 Office 原件 */
function kindCompat(kind, ext) {
  if (kind === 'mind') return '标准 XMind 原件（.xmind），XMind / WPS 思维导图可打开';
  if (kind === 'board') return '标准 draw.io 画板原件（.drawio），draw.io / diagrams.net 可打开';
  return `标准 Office 原件（${ext || ''}），WPS / Office 可打开`;
}

/* 正文里的办公块：正文.md 中单独一行 <!--office-block:blk_xxx--> → 渲染为内嵌办公块卡片（属于当前知识文档） */
const OF_BLOCK_RE = /^\s*<!--\s*office-block:(blk_[a-z0-9]+)\s*-->\s*$/;
function officeBlockCard(bid, itemId, b, edit) {
  if (!b) {
    return `<div class="of-block of-block-missing" data-bid="${esc(bid)}"${edit ? ' contenteditable="false"' : ''}><div class="ofb-ic"><svg class="ic"><use href="#i-doc"></use></svg></div><div class="ofb-main"><div class="ofb-top"><b class="ofb-title">办公块数据缺失</b></div><div class="ofb-desc">正文里有这块办公内容的占位标记，但本文的办公块清单里找不到它（可能被外部程序改动过清单）。</div></div></div>`;
  }
  const K = NEWFILE_KINDS[b.kind] || {};
  const ic = K.icon || 'i-doc';
  const locked = !!(state.item && state.item.id === itemId && state.item.locked);
  const label = b.label || K.label || '办公块';
  const ext = b.ext || K.ext || '';
  const pv = String(b.preview || '').trim() || '（空白，打开编辑器开始编辑）';
  const href = attHref({ id: itemId }, { rel: b.file || '' });
  return `<div class="of-block k-${esc(b.kind || 'doc')}" data-bid="${esc(b.id)}" data-kind="${esc(b.kind || '')}"${edit ? ' contenteditable="false"' : ''}>` +
    `<div class="ofb-ic"><svg class="ic"><use href="#${esc(ic)}"></use></svg></div>` +
    `<div class="ofb-main"><div class="ofb-top"><b class="ofb-title">${esc(b.title || b.filename || '未命名')}</b><span class="ofb-kind">${esc(label)} · ${esc(ext)}</span></div>` +
    `<div class="ofb-desc">${esc(pv)}</div>` +
    `<div class="ofb-meta">${esc(b.filename || '')} · ${esc(fmtSize(b.size || 0))}${b.saved ? ' · 保存于 ' + esc(fmtTime(b.saved)) : ''} · ${esc(kindCompat(b.kind, ext))}</div></div>` +
    `<div class="ofb-acts"><button class="btn btn-soft sm" type="button" data-ofb="open" data-bid="${esc(b.id)}">${locked ? '只读打开' : '打开编辑'}</button>` +
    `<a class="btn sm" href="${esc(href)}" download title="下载这块办公内容的标准 Office 原件">下载</a>` +
    `<button class="btn btn-ghost sm" type="button" data-ofb="del" data-bid="${esc(b.id)}"${locked ? ' disabled title="已锁定：请先解锁"' : ''}>删除</button></div></div>`;
}

/* ---------- v0.14.0 正文「代码区 / 代码块 Code Block」渲染 ----------
   节点模型（与正文编辑区 body-edit.js 共用）：围栏代码块 → 容器 + 标题栏 + 正文
     <div class="code-block" data-language="cmd">
       <div class="code-block__header" contenteditable="false">…标签 + 复制按钮（编辑器 UI，不属于文档正文）…</div>
       <pre class="code-block__body"><code class="language-cmd">…纯文本…</code></pre>
     </div>
   标题栏只是 chrome：不进入正文模型 / Markdown 序列化 / 选区复制；复制按钮只读取 <code> 的纯文本 */
const CODE_LANG_LABELS = {
  plaintext: 'text', text: 'text', txt: 'text',
  cmd: 'CMD', bat: 'CMD', batch: 'CMD',
  powershell: 'PowerShell', ps1: 'PowerShell',
  bash: 'Bash', sh: 'Bash', shell: 'Bash', zsh: 'Bash',
  python: 'Python', 'python-repl': 'Python', py: 'Python',
  javascript: 'JavaScript', js: 'JavaScript',
  json: 'JSON', sql: 'SQL'
};
function codeNormLang(v) {
  const raw = String(v == null ? '' : v).trim().toLowerCase();
  if (!raw) return 'plaintext';
  return /^[a-z0-9][a-z0-9_+#.-]{0,23}$/.test(raw) ? raw : 'plaintext';
}
function codeLabelOf(lang, label) {
  const lb = String(label == null ? '' : label).trim();
  if (lb) return lb;
  const k = codeNormLang(lang);
  if (CODE_LANG_LABELS[k]) return CODE_LANG_LABELS[k];
  return k.toUpperCase(); /* 其他语言：大写 language（去掉了内联代码 / 脚本等非常规字符） */
}
function codeBlockHtml(text, lang, label) {
  const raw = String(text == null ? '' : text).replace(/\u200B/g, '').replace(/\r\n?/g, '\n');
  const lg = codeNormLang(lang);
  const lb = codeLabelOf(lg, label);
  const empty = raw === '';
  const icCopy = '<svg class="ic code-copy-ic" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5.4" y="5.4" width="7.8" height="7.8" rx="1.7"></rect><path d="M10.6 5.4V4.1A1.5 1.5 0 0 0 9.1 2.6H4.1A1.5 1.5 0 0 0 2.6 4.1v5a1.5 1.5 0 0 0 1.5 1.5h1.3"></path></svg>';
  const icCheck = '<svg class="ic code-check-ic" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.2 8.4l3.1 3.1 6.5-6.4"></path></svg>';
  return '<div class="code-block" data-language="' + esc(lg) + '"' + (label ? ' data-label="' + esc(String(label).trim()) + '"' : '') + (empty ? ' data-empty="1"' : '') + '>' +
    '<div class="code-block__header" contenteditable="false">' +
    '<span class="code-block__label" title="' + esc(lb) + '">' + esc(lb) + '</span>' +
    '<button class="code-block__copy" type="button" title="复制代码" aria-label="复制 ' + esc(lb) + ' 代码"' + (empty ? ' aria-disabled="true"' : '') + '>' + icCopy + icCheck + '</button>' +
    '</div>' +
    '<pre class="code-block__body"><code class="language-' + esc(lg) + '">' + esc(raw) + '</code></pre>' +
    '</div>';
}

/* v0.18.0 彩色文本框：正文里用一对独立注释行包裹普通 Markdown（段落 / 列表 / 引用等）
   <!--gx-box #EAF6E3-->
   - 做得好的点
   <!--/gx-box-->
   读模式与编辑模式都渲染为 div.gx-box（背景色取注释里的 #RRGGBB）；没有闭合行时按普通内容继续解析。 */
const GX_BOX_OPEN_RE = /^\s*<!--\s*gx-box\s+(#[0-9a-fA-F]{6})\s*-->\s*$/;
const GX_BOX_CLOSE_RE = /^\s*<!--\s*\/gx-box\s*-->\s*$/;

function mdToHtml(md, itemId, blocks, opts) {
  const edit = !!(opts && opts.edit);
  let blkMap = null;
  if (Array.isArray(blocks)) { blkMap = {}; blocks.forEach(b => { if (b && b.id) blkMap[b.id] = b; }); }
  else if (typeof state !== 'undefined' && state.item && state.item.id === itemId) { blkMap = {}; (state.item.office_blocks || []).forEach(b => { if (b && b.id) blkMap[b.id] = b; }); }
  const lines = String(md || '').replace(/\r\n?/g, '\n').split('\n');
  const out = []; let i = 0; const para = [];
  let imgMeta = null; /* v0.17.0：紧挨在图片上一行的 gx-img 属性注释，只作用于下一张图片 */
  const flushP = () => { if (para.length) { out.push('<p>' + mdInline(para.join(' '), itemId) + '</p>'); para.length = 0; } };
  while (i < lines.length) {
    const ln = lines[i];
    const mm = ln.match(IMG_META_RE);
    if (mm) { flushP(); imgMeta = parseImgMeta(mm[1]); i++; continue; }
    /* v0.17.0 修复：gx-img 注释与图片之间允许空行（手工编辑 / 旧版序列化会留空行），空行不消耗待用属性 */
    if (imgMeta && /^\s*$/.test(ln)) { flushP(); i++; continue; }
    const metaHere = imgMeta; imgMeta = null;
    const bm = ln.match(OF_BLOCK_RE);
    if (bm) { flushP(); out.push(officeBlockCard(bm[1], itemId, blkMap ? (blkMap[bm[1]] || null) : null, edit)); i++; continue; }
    /* v0.18.0 彩色文本框：<!--gx-box #RRGGBB--> …普通 Markdown… <!--/gx-box--> → div.gx-box（编辑 / 只读同一套结构） */
    const gxb = ln.match(GX_BOX_OPEN_RE);
    if (gxb) {
      let j = i + 1;
      while (j < lines.length && !GX_BOX_CLOSE_RE.test(lines[j])) j++;
      if (j < lines.length) {
        flushP();
        const bg = gxb[1].toUpperCase();
        const innerMd = lines.slice(i + 1, j).join('\n');
        const innerHtml = innerMd.trim() ? mdToHtml(innerMd, itemId, blocks, opts) : '<p><br></p>';
        out.push('<div class="gx-box" data-box-color="' + bg + '" style="background-color:' + bg + '">' + innerHtml + '</div>');
        i = j + 1; continue;
      }
    }
    /* 带对齐的段落 / 标题（图文编辑模式的居左 / 居中 / 右对齐）：<p align="center">…</p>、<h2 align="right">…</h2> */
    const am = ln.match(/^<(p|h[2-4])(?:\s+align="(center|right|left)")?>([\s\S]*)<\/\1>\s*$/);
    if (am) {
      flushP();
      const tg = am[1], al = am[2];
      const st = (al && al !== 'left') ? ' style="text-align:' + al + '"' : '';
      out.push('<' + tg + st + '>' + mdInline(am[3], itemId) + '</' + tg + '>'); i++; continue;
    }
    /* v0.14.0 围栏代码块 → 代码区节点（标题栏 + 深色正文区；```lang 中的 language 写入 data-language 与 code.language-xxx；无 language → plaintext 显示 text） */
    if (/^```/.test(ln)) {
      flushP();
      const info = ln.replace(/^```+/, '').trim();
      const lang = info ? info.split(/[\s{]/)[0] : 'plaintext';
      const buf = []; i++; while (i < lines.length && !/^```/.test(lines[i])) { buf.push(lines[i]); i++; } i++;
      out.push(codeBlockHtml(buf.join('\n'), lang, ''));
      continue;
    }
    if (/^\s*$/.test(ln)) { flushP(); i++; continue; }
    if (/^#{1,4}\s+/.test(ln)) { flushP(); const lvl = Math.max(2, Math.min(4, ln.match(/^#+/)[0].length)); const tx = ln.replace(/^#{1,4}\s+/, ''); out.push('<h' + lvl + '>' + mdInline(tx, itemId) + '</h' + lvl + '>'); i++; continue; }
    if (/^\s*[-*]\s+/.test(ln)) { flushP(); const items = []; while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) { items.push('<li>' + mdInline(lines[i].replace(/^\s*[-*]\s+/, ''), itemId) + '</li>'); i++; } out.push('<ul>' + items.join('') + '</ul>'); continue; }
    if (/^\s*\d+[.)]\s+/.test(ln)) { flushP(); const items = []; while (i < lines.length && /^\s*\d+[.)]\s+/.test(lines[i])) { items.push('<li>' + mdInline(lines[i].replace(/^\s*\d+[.)]\s+/, ''), itemId) + '</li>'); i++; } out.push('<ol>' + items.join('') + '</ol>'); continue; }
    if (/^>\s?/.test(ln)) {
      flushP(); const buf = []; while (i < lines.length && /^>\s?/.test(lines[i])) { buf.push(lines[i].replace(/^>\s?/, '')); i++; }
      /* v0.13.8（用户批注：上方灰底「来源…站点…抓取时间…」不再显示）：网页采集自动写在正文开头的来源引用块不再渲染；
         只过滤这一段固定格式（来源：开头 + 站点： + 抓取时间：），正文里自己的普通引用块照常显示。来源信息仍保留在条目元信息与正文底部来源链接 */
      const qt = buf.join(' ').replace(/\s+/g, ' ').trim();
      if (/^来源[:：]/.test(qt) && /站点[:：]/.test(qt) && /抓取时间[:：]/.test(qt) && qt.length <= 400) continue;
      out.push('<blockquote><p>' + mdInline(buf.join(' '), itemId) + '</p></blockquote>'); continue;
    }
    if (/^\s*(-{3,}|\*{3,})\s*$/.test(ln)) { flushP(); out.push('<hr>'); i++; continue; }
    if (/^\s*\|.*\|\s*$/.test(ln) && i + 1 < lines.length && /^\s*\|[\s:|-]+\|\s*$/.test(lines[i + 1])) {
      flushP();
      const cells = r => r.trim().replace(/^\||\|$/g, '').split('|').map(c => mdInline(c.trim(), itemId));
      const head = cells(ln); i += 2; const rows = [];
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) { rows.push(cells(lines[i])); i++; }
      out.push('<table><thead><tr>' + head.map(h => '<th>' + h + '</th>').join('') + '</tr></thead><tbody>' + rows.map(r => '<tr>' + r.map(c => '<td>' + c + '</td>').join('') + '</tr>').join('') + '</tbody></table>');
      continue;
    }
    const mediaHtml = mdMediaBlock(ln, itemId, edit);
    if (mediaHtml) { flushP(); out.push(mediaHtml); i++; continue; }
    const imgHtml = mdImageBlock(ln, itemId, edit, metaHere);
    if (imgHtml) { flushP(); out.push(imgHtml); i++; continue; }
    para.push(ln.trim()); i++;
  }
  flushP();
  return out.join('\n');
}

/* ---------- v0.13.0 正文工作台：图文编辑模式（蓝工具栏默认态）/ 办公块嵌入编辑器（蓝工具栏切换为该类型编辑器工具栏） ---------- */
/* 进入办公编辑器前：图文编辑有未保存修改就先保存，然后卸下图文编辑（不暂存草稿，关闭编辑器后按已保存内容重渲染正文） */
async function leaveBodyEditForEmbed() {
  if (!(window.BodyEdit && BodyEdit.isActive())) return true;
  if (BodyEdit.isDirty()) {
    const ok = await BodyEdit.save();
    if (!ok) return false;
  }
  BodyEdit.destroy({ stash: false });
  return true;
}
/* 在正文区挂载图文编辑模式（#bodyBar 蓝工具栏 + #mdArticle 编辑区） */
function mountBodyEdit(isDraft) {
  const bar = $('#bodyBar'), art = $('#mdArticle'), it = state.item;
  if (!bar || !art || !it) return;
  bar.classList.remove('has-office');
  bar.hidden = false;
  if (!window.BodyEdit) { bar.hidden = true; return; }
  BodyEdit.mount(bar, art, {
    item: it, readonly: !!it.locked, draft: !!isDraft, kinds: NEWFILE_KINDS,
    onInsert: (kind) => insertOfficeBlock(kind),
    onMenu: (act) => onBodyMenu(act)
  });
}
/* 打开正文里的办公块：蓝工具栏换成该类型编辑器的工具栏，编辑器占满正文区（#bodyStage） */
/* v0.13.0：进入嵌入编辑器后自动滚动，让舞台正好落在吸顶栏（顶栏 + 页签 + 蓝工具栏）下方 X 处（X = --doc-x，与正文资料区顶部间距一致） */
function revealStage() {
  const pane = document.querySelector('.detail-pane'); const st = document.querySelector('#bodyStage');
  if (!pane || !st || st.hidden) return;
  const pr = pane.getBoundingClientRect(), sr = st.getBoundingClientRect();
  const x = parseFloat(getComputedStyle(st).marginTop) || 32; /* 舞台留白 --doc-x 的解析值（clamp 已算成 px） */
  const det = document.querySelector('#detail');
  const barTop = parseFloat((det && det.style.getPropertyValue('--bar-top')) || '') || 97;
  const want = pr.top + barTop + 48 + x; /* 吸顶后蓝工具栏下沿 + X */
  if (sr.top <= want + 2) return; /* 已在可视范围内（首屏即见或更靠上） */
  try { pane.scrollTo({ top: Math.max(0, pane.scrollTop + (sr.top - want)), behavior: 'auto' }); } catch (e) { /* ignore */ }
}
function openBlockEditor(itemId, bid) {
  if (!window.OfficeUI || !OfficeUI.openBlock) { toast('编辑器未加载，请刷新页面后重试'); return; }
  (async () => {
    if (!itemId || !bid) return;
    if (!(await leaveBodyEditForEmbed())) return;
    if (!state.item || state.item.id !== itemId) return;
    try { await OfficeUI.openBlock(itemId, bid); } catch (e) { /* 失败提示由编辑器内部处理 */ }
    revealStage();
  })();
}
/* 独立办公文件条目：打开后直接进入嵌入编辑器 */
function openOfficeItem(itemId) {
  if (!window.OfficeUI || !OfficeUI.open) return;
  (async () => {
    if (!(await leaveBodyEditForEmbed())) return;
    if (!state.item || state.item.id !== itemId) return;
    try { await OfficeUI.open(itemId); } catch (e) { /* 失败提示由编辑器内部处理 */ }
    revealStage();
  })();
}
/* 在正文里新建办公块（底层保留：先保存正文修改，再打开「新建办公块」弹窗，创建后自动进入其编辑器）；v0.13.3 起蓝工具栏的「插入 ▾」按钮已按用户要求移除，当前无 UI 入口调用 */
function insertOfficeBlock(kind) {
  const it = state.item; if (!it) return;
  if (it.locked) { toast('条目已锁定：请先解锁'); return; }
  (async () => {
    if (window.BodyEdit && BodyEdit.isActive() && BodyEdit.isDirty()) {
      const ok = await BodyEdit.save();
      if (!ok) return;
    }
    if (!state.item || state.item.id !== it.id) return;
    openNewFileModal(kind, it.id);
  })();
}
/* 「菜单 ▾」下拉：保存 / 撤销 / 重做由图文编辑自己处理；这里是 历史版本 / 复制为 AI 上下文 / 导出 Markdown */
function onBodyMenu(act) {
  const it = state.item; if (!it) return;
  if (act === 'find') { openFindBar(); return; } /* v0.16.0：正文菜单「页内查找」 */
  if (act === 'versions') { switchDetailTab('ver'); return; }
  if (act === 'export') {
    if (it.export_blocked) { toast('受保护条目禁止导出'); return; }
    exportItem(); return;
  }
  if (act === 'ctx') {
    /* v0.15.0（P0-1）：正文菜单与顶栏 #btnCtx 同口径 —— 受保护白名单 / 敏感库条目禁止复制为 AI 上下文。
       以服务端在条目详情里给出的 export_blocked / export_blocked_reason 为准（保护状态每次重绘详情都会刷新） */
    if (it.export_blocked) {
      toast(it.export_blocked_reason === 'library_sensitive'
        ? '当前条目位于敏感库：禁止复制为 AI 上下文（需先解除保护 / 调整密级并移出敏感库）'
        : '该条目处于「受软件保护」状态（白名单）：禁止复制为 AI 上下文（如需复制，请先移出白名单并选择新的保密级别）');
      return;
    }
    if (window.BodyEdit && BodyEdit.isActive()) {
      const dirty = BodyEdit.isDirty();
      copyText(BodyEdit.getMarkdown(), dirty ? '已复制 AI 上下文（编辑中内容，尚未保存）' : '已复制 AI 上下文（当前正文 Markdown）');
      return;
    }
    api('/items/' + encodeURIComponent(it.id) + '/export?format=md')
      .then(d => copyText(d.content, '已复制 AI 上下文（Markdown 全文）'))
      .catch(e => toast(e.message));
  }
}
/* 关闭嵌入的办公编辑器后（返回正文 / Esc / 保存并返回）：重渲染正文，焦点回到刚刚编辑的办公块卡片 */
function onOfficeEmbedClosed(st) {
  if (!state.item) return;
  /* v0.13.4：st 为空 = 嵌入编辑器未能打开（abortEmbed）：标记失败，避免「正文即编辑器」自动重试死循环 */
  if (!st) state._officeFail = state.item.id;
  if (state.detailTab !== 'body') { renderTabBody(); return; }
  renderTabBody();
  if (st && st.blockId) {
    const card = document.querySelector('#mdArticle .of-block[data-bid="' + st.blockId + '"]');
    if (card) {
      card.classList.add('ofb-flash');
      try { card.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch (e) { /* ignore */ }
      setTimeout(() => card.classList.remove('ofb-flash'), 1500);
    }
  }
}

/* 知识文档正文内办公块的点击事件：打开编辑（嵌入正文工作台的办公编辑器）/ 删除（二次确认） */
function bindBodyOfficeActs(it) {
  if (!it) return;
  const art = $('#mdArticle');
  if (art) {
    art.querySelectorAll('[data-ofb="open"]').forEach(b => { b.onclick = (ev) => {
      if (ev) { ev.preventDefault(); ev.stopPropagation(); }
      openBlockEditor(it.id, b.dataset.bid);
    }; });
    art.querySelectorAll('[data-ofb="del"]').forEach(b => { b.onclick = (ev) => {
      if (ev) { ev.preventDefault(); ev.stopPropagation(); }
      const bid = b.dataset.bid;
      const blk = (it.office_blocks || []).find(x => x.id === bid) || {};
      confirmBox('删除办公块', `确定删除正文里的${blk.label || '办公块'}「${blk.title || ''}」吗？\n会从本文正文移除这张卡片，并删除它在附件里的办公原件（${blk.filename || blk.ext || ''}）。\n只影响这一块办公内容，知识文档本身保留。`, '删除', async () => {
        try {
          if (window.BodyEdit && BodyEdit.isActive() && BodyEdit.isDirty()) {
            const ok = await BodyEdit.save();
            if (!ok) return;
          }
          if (window.BodyEdit && BodyEdit.isActive()) BodyEdit.destroy({ stash: false });
          const d = await api('/items/' + encodeURIComponent(it.id) + '/office-blocks/' + encodeURIComponent(bid), { method: 'DELETE' });
          if (d.item) { state.item = d.item; state.detailTab = 'body'; renderDetail(); }
          await refreshItems();
          toast('已删除办公块');
        } catch (e) { toast(e.message); }
      });
    }; });
  }
}
const SUM_ST = { draft: ['draft', '草稿'], confirmed: ['ok', '已确认'], stale: ['stale', '已过期'], failed: ['fail', '失败'] };
const REL_TEXT = { prerequisite: '前置依据', complement: '互补', contrast: '可对照', same_topic: '同主题', related: '相关' };
function itemJson(it) {
  return { id: it.id, title: it.title, type: it.type, category: it.category, topic: it.topic, tags: it.tags || [],
    version: it.version, security_level: it.security_level, protected: !!it.protected,
    whitelist: { state: (it.whitelist || {}).state || 'unmarked', mark_id: (it.whitelist || {}).mark_id || null },
    source: it.source || null, created: it.created, updated: it.updated, content_hash: it.content_hash,
    library: it.library_name, folder: it.folder };
}
function copyText(text, okMsg) {
  const done = () => toast(okMsg || '已复制');
  if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done).catch(() => fallbackCopy(text, done));
  else fallbackCopy(text, done);
}
function fallbackCopy(text, done) {
  const ta = document.createElement('textarea'); ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
  document.body.appendChild(ta); ta.select();
  try { document.execCommand('copy'); done(); } catch (e) { toast('复制失败，请手动选择复制'); }
  ta.remove();
}
async function refreshItems() {
  const [d, tg] = await Promise.all([
    api('/items?library_id=' + encodeURIComponent(state.curLib || '')),
    api('/tags?library_id=' + encodeURIComponent(state.curLib || '')).catch(() => ({ tags: [] }))
  ]);
  state.allItems = d.items; state.tags = tg.tags || [];
  if (state.q) {
    state.items = state.allItems.filter(it => String(it.title || '').toLowerCase().includes(String(state.q).toLowerCase()));
    $('#listCount').textContent = `共 ${state.items.length} 条`;
  } else { applyItemFilter(); renderListFilters(); }
  renderList(); renderSideStore();
}
async function patchItem(fields, okMsg) {
  const it = state.item; if (!it) return;
  try {
    const d = await api('/items/' + encodeURIComponent(it.id), { method: 'PATCH', body: JSON.stringify(fields) });
    state.item = d.item;
    await refreshItems();
    renderDetail();
    if (okMsg) toast(okMsg);
  } catch (e) { toast(e.message); }
}
function renderDetail() {
  const it = state.item, box = $('#detail');
  if (!it) { box.innerHTML = '<div class="detail-empty"><svg class="ic"><use href="#i-book"></use></svg><span>从左侧选一篇资料开始阅读</span></div>'; return; }
  /* v0.13.0：重渲染详情前，先把正文里的两种编辑态安顿好 ——
     ① 图文编辑模式：卸下工具栏与监听；若有未保存修改，暂存到 state.bodyDraft，渲染后原样恢复（不丢字）
     ② 嵌入的办公编辑器：把外壳与蓝工具栏内容取下来放内存，渲染后由 OfficeUI.reattachEmbed() 原位装回（不打断编辑） */
  const keepEmbed = !!(window.OfficeUI && OfficeUI.isEmbedOpen && OfficeUI.isEmbedOpen());
  if (keepEmbed && OfficeUI.detachEmbed) OfficeUI.detachEmbed();
  if (window.BodyEdit && BodyEdit.isActive()) BodyEdit.destroy();
  const T = typeOf(it.type);
  const wl = it.whitelist || { state: 'unmarked' };
  const lvl = it.security_level || 'public';
  const chars = plainChars(it.body);
  const chunks = (it.elements && it.elements.length) ? it.elements.length : chunkCount(it.body);
  const srcLabel = it.source ? (it.source.label || it.source.site || it.source.url || '网页') : '手记';
  const cat = it.category || '未分类';
  const catList = Array.from(new Set([cat].concat(CATS).filter(Boolean)));
  const tags = (it.tags || []).map(t => `<span class="tag-chip">#${esc(t)}<button type="button" data-action="untag" data-tag="${esc(t)}" title="移除标签">×</button></span>`).join('');
  const WLB = { active: ['active', '白名单 · 受软件保护'], stale: ['stale', '白名单 · 已失效'], pending: ['pending', '白名单 · 待复核'], blocked: ['blocked', '白名单 · 拦截'], unmarked: ['', '未加入白名单'] };
  const wb = WLB[wl.state] || WLB.unmarked;
  let wlTxt, wlActs;
  if (wl.state === 'active') {
    wlTxt = `受软件保护：禁止导出，不接受外部 AI 引用与分析 · 用途：智能分析、总结页外部引擎${wl.mark_id ? ' · 标记号 ' + esc(wl.mark_id) : ''}${wl.marked_at ? ' · ' + esc(fmtTime(wl.marked_at)) : ''}`;
    wlActs = '<button class="btn btn-ghost sm" id="btnWlClear" type="button">移出白名单</button>';
  } else if (wl.state === 'stale') {
    wlTxt = '内容在标记后被修改：白名单标记已失效（仍视为受保护），请重新确认或移出白名单。';
    wlActs = '<button class="btn btn-soft sm" id="btnWl" type="button">重新确认保护</button><button class="btn btn-ghost sm" id="btnWlClear" type="button">移出白名单</button>';
  } else if (wl.state === 'pending') {
    wlTxt = '标记未经软件写入或事件链不完整，保护不生效；请重新标记。';
    wlActs = '<button class="btn btn-soft sm" id="btnWl" type="button">重新标记</button><button class="btn btn-ghost sm" id="btnWlClear" type="button">移出</button>';
  } else {
    wlTxt = '未加入白名单：可导出、可被外部 AI 引用（需通用库 + 出站总开关开启）。加入后禁止导出、不被外部 AI 引用与分析。';
    wlActs = '<button class="btn btn-ghost sm" id="btnWl" type="button">加入白名单</button>';
  }
  const secOpts = ['public', 'internal', 'private', 'confidential'].map(k => `<button type="button" class="sec-opt lv-${k}${k === lvl ? ' on' : ''}" data-sec="${k}" title="${esc(SEC_DESC[k])}" aria-pressed="${k === lvl}">${SEC[k]}</button>`).join('');
  const lockRow = it.locked ? `<div class="lock-row" id="docLockRow"><span class="lock-badge"><svg class="ic"><use href="#i-lock"></use></svg>已锁定</span><div class="lock-txt">条目已锁定${it.locked_at ? '（' + esc(fmtTime(it.locked_at)) + '）' : ''}：不可编辑、重命名、删除；复制与导出不受影响。</div><button class="btn btn-ghost sm" id="btnUnlock" type="button">解锁</button></div>` : '';
  const lockDis = it.locked ? ' disabled title="已锁定：请先解锁"' : '';
  const tab = state.detailTab || 'summary';
  const fav = isFav(it.id);
  const tabs = [['summary', '总结', '<span class="mono-n" id="tabSumBadge"></span>'], ['body', '正文', ''], ['json', '结构化数据', '<span class="mono-n">JSON</span>'], ['ver', '版本', `<span class="mono-n">${esc(it.version || 1)}</span>`], ['log', '操作日志', '<span class="mono-n" id="tabLogN"></span>']];
  box.innerHTML = `
    <div class="detail-top">
      <div class="crumbs"><span>${esc(it.library_name || '知识库')}</span><i>›</i><span>${esc(cat)}</span><i>›</i><span class="cur">${esc(it.title)}</span></div>
      <div class="detail-actions">
        <button class="btn btn-soft sm" id="btnCtx" type="button" title="复制为 AI 上下文：打包成 AI 可直接读取的格式"><svg class="ic"><use href="#i-sparkle"></use></svg><span class="btn-tx">复制为 AI 上下文</span></button>
        <button class="icon-btn" id="btnExport" type="button" title="导出为 Markdown 文件"${it.export_blocked ? ' disabled style="opacity:.4;cursor:not-allowed"' : ''}><svg class="ic"><use href="#i-download"></use></svg></button>
        <button class="icon-btn" id="btnNoteExport" type="button" title="导出图文笔记（自包含 HTML）"${it.export_blocked ? ' disabled style="opacity:.4;cursor:not-allowed"' : ''}><svg class="ic"><use href="#i-note"></use></svg></button>
        <button class="icon-btn" id="btnEdit" type="button" title="${it.locked ? '条目已锁定：解锁后可编辑' : '编辑标题 / 主题 / 正文'}"${it.locked ? ' disabled style="opacity:.4;cursor:not-allowed"' : ''}><svg class="ic"><use href="#i-pencil"></use></svg></button>
        <button class="icon-btn" id="btnEgress" type="button" title="出站资格自检（本地判定）"><svg class="ic"><use href="#i-shield"></use></svg></button>
      </div>
    </div>
    <div class="detail-inner detail-head" id="detailHead">
      <div class="doc-title-row">
        <h1 class="doc-title" id="docTitle">${esc(it.title)}</h1>
        <button class="tabs-fold fav-btn${fav ? ' on' : ''}" id="btnFav" type="button" aria-pressed="${fav ? 'true' : 'false'}" title="${fav ? '已收藏（本机置顶）：点击取消收藏' : '收藏（仅存本机，置顶到最前）'}"><svg class="ic"><use href="#i-star"></use></svg><span class="tf-tx">${fav ? '已收藏' : '收藏'}</span></button>
        <button class="tabs-fold" id="btnInfoFold" type="button" aria-controls="detailInfo" aria-expanded="true"><span class="tf-tx">折叠信息区</span><svg class="ic"><use href="#i-chevron-down"></use></svg></button>
      </div>
      <div class="detail-info" id="detailInfo">
        <div class="doc-meta">
          <span class="badge" style="color:#4A4A45;background:#EFEFEA">${esc(T.label)}</span>
          <span class="meta-cat">分类 <span class="sel-wrap"><select id="metaCat" aria-label="分类"${lockDis}>${catList.map(c => `<option value="${esc(c)}"${c === cat ? ' selected' : ''}>${esc(c)}</option>`).join('')}</select><svg class="ic"><use href="#i-chevron-down"></use></svg></span></span>
          <span class="sep">·</span><span>主题 <b class="src">${esc(it.topic || '通用')}</b></span>
          <span class="sep">·</span><span>来源 <b class="src">${esc(srcLabel)}</b></span>
          <span class="sep">·</span><span>导入 ${esc(String(it.created || it.updated || '').slice(0, 10))}</span>
          <span class="sep">·</span><span>${chars} 字 · ${chunks} 个分块</span>
          ${(it.elements && it.elements.length) ? '<span class="sep">·</span><span>混合内容 · ' + it.elements.length + ' 个元素</span>' : ''}
          ${it.export_blocked ? '<span class="sep">·</span><span class="type-chip protect">' + (wl.protected ? '受保护 · 禁止导出' : '敏感库 · 禁止导出') + '</span>' : ''}
        </div>
        <div class="tag-row">${tags}<input class="tag-input" id="tagInput" type="text" placeholder="＋ 标签，回车" maxlength="14" autocomplete="off"${lockDis}></div>
        <div class="doc-path">存放位置 <code>data/${esc(it.folder || '')}/</code> · 条目 ID <code>${esc(it.id)}</code></div>
        <div class="wl-row"><span class="wl-badge ${wb[0]}">${wb[1]}</span><div class="wl-txt">${wlTxt}</div><div class="wl-acts">${wlActs}</div></div>
        ${lockRow}
        <div class="sec-row" id="v5SecRow" data-v5sec-item="${esc(it.id)}">
          <span class="sec-ic"><svg class="ic"><use href="#i-shield"></use></svg></span>
          <div class="sec-tx"><div class="sec-t"><b>保密级别</b><span class="sec-badge lv-${esc(lvl)}">${esc(SEC[lvl] || lvl)}</span>${it.library_mode === 'sensitive' ? '<span class="sec-inlib">敏感库 · 禁止出网</span>' : ''}</div><span class="sec-desc">${esc(SEC_DESC[lvl] || '')}</span></div>
          <div class="sec-opts" id="secOpts" role="group" aria-label="保密级别">${secOpts}</div>
        </div>
        <div id="sumBarSlot"></div>
      </div>
    </div>
    <div class="detail-tabs" id="detailTabs" role="tablist">
      ${tabs.map(([k, label, extra]) => `<button class="dtab${k === tab ? ' active' : ''}" type="button" role="tab" data-tab="${k}">${label}${extra}</button>`).join('')}
    </div>
    <div class="body-bar" id="bodyBar" hidden></div>
    <div class="detail-inner detail-body" id="detailBody">
      <div class="tab-body" id="tabBody"></div>
      <div id="egressOut"></div>
    </div>`;
  paintSumBar();
  renderTabBody();
  syncInfoFold();
  if ($('#btnInfoFold')) $('#btnInfoFold').onclick = () => toggleInfoFold();
  if ($('#btnFav')) $('#btnFav').onclick = () => {
    const on = toggleFav(it.id);
    const b = $('#btnFav');
    if (b) {
      b.classList.toggle('on', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
      b.title = on ? '已收藏（本机置顶）：点击取消收藏' : '收藏（仅存本机，置顶到最前）';
      const tx = b.querySelector('.tf-tx'); if (tx) tx.textContent = on ? '已收藏' : '收藏';
    }
    toast(on ? '已收藏：本机置顶（只存在这台电脑）' : '已取消收藏');
    /* 列表置顶顺序变化：只重画列表，不动详情 */
    if (!state.q) { try { applyItemFilter(); } catch (e) { /* ignore */ } }
    renderList();
  };
  syncTabsPad();
  if (keepEmbed && window.OfficeUI && OfficeUI.reattachEmbed) {
    if (!OfficeUI.reattachEmbed()) {
      /* 原则上不会走到：新详情里没有正文舞台时，放弃嵌入编辑并按最新数据重渲染正文 */
      try { if (OfficeUI.state) { OfficeUI.state.dirty = false; OfficeUI._closeNow().then(() => { if (state.detailTab === 'body') renderTabBody(); }); } } catch (e) { /* ignore */ }
    }
  }
  // —— 绑定 ——
  const catSel = $('#metaCat');
  if (catSel) catSel.onchange = () => patchItem({ category: catSel.value }, '已修改分类');
  const tagIn = $('#tagInput');
  if (tagIn) tagIn.onkeydown = e => {
    if (e.key !== 'Enter') return;
    e.preventDefault();
    const parts = tagIn.value.split(/[,，、\s]+/).map(x => x.replace(/^#/, '').trim()).filter(Boolean);
    if (!parts.length) return;
    const cur = (it.tags || []).slice();
    parts.forEach(p => { if (!cur.includes(p)) cur.push(p); });
    patchItem({ tags: cur }, '已添加标签');
  };
  box.querySelectorAll('[data-action="untag"]').forEach(b => b.onclick = () => {
    const t = b.dataset.tag;
    patchItem({ tags: (it.tags || []).filter(x => x !== t) }, '已移除标签 #' + t);
  });
  const bindWl = () => { if ($('#btnWl')) $('#btnWl').onclick = openWlModal; if ($('#btnWlClear')) $('#btnWlClear').onclick = openUnprotectModal; };
  bindWl();
  if ($('#btnUnlock')) $('#btnUnlock').onclick = () => runItemAction('lock', it.id);
  if ($('#btnEdit')) $('#btnEdit').onclick = openEditModal;
  if ($('#btnExport')) $('#btnExport').onclick = () => { if (!it.export_blocked) exportItem(); };
  if ($('#btnNoteExport')) $('#btnNoteExport').onclick = () => { if (!it.export_blocked) exportNoteHtml(); };
  if ($('#btnCtx')) $('#btnCtx').onclick = async () => { try { const d = await api('/items/' + encodeURIComponent(it.id) + '/export?format=md'); copyText(d.content, '已复制 AI 上下文（Markdown 全文）'); } catch (e) { toast(e.message); } };
  if ($('#btnEgress')) $('#btnEgress').onclick = runEgressCheck;
  box.querySelectorAll('#secOpts .sec-opt').forEach(b => b.onclick = () => changeSec(b.dataset.sec));
  box.querySelectorAll('#detailTabs .dtab').forEach(b => b.onclick = () => switchDetailTab(b.dataset.tab));
}
function switchDetailTab(k) {
  if (k === state.detailTab) return;
  const go = () => doSwitchDetailTab(k);
  /* 离开正文页签前：嵌入的办公编辑器 / 图文编辑有未保存修改先询问（保存并切换 / 放弃 / 继续编辑） */
  if (window.OfficeUI && OfficeUI.isEmbedOpen && OfficeUI.isEmbedOpen()) { OfficeUI.closeEmbed(go); return; }
  if (window.BodyEdit && BodyEdit.isActive() && BodyEdit.isDirty()) { BodyEdit.unsavedBox(go, '并切换'); return; }
  go();
}
function doSwitchDetailTab(k) {
  if (k === 'body') state._officeFail = null;
  state.detailTab = k;
  document.querySelectorAll('#detailTabs .dtab').forEach(b => b.classList.toggle('active', b.dataset.tab === k));
  renderTabBody();
  syncTabsPad();
}
function paintSumBar() {
  const slot = $('#sumBarSlot'); const s = state.summary;
  const badge = $('#tabSumBadge');
  if (!slot) return;
  if (!s || !s.present || !s.parse_ok) { slot.innerHTML = ''; if (badge) badge.textContent = s && s.present ? '解析失败' : '未生成'; return; }
  const stt = s.status || 'draft';
  const info = SUM_ST[stt] || SUM_ST.draft;
  const one = ((s.summary && s.summary.structured) || {}).one_liner || '';
  slot.innerHTML = `<div class="sum-bar"><span class="sb-lb">总结</span><span class="sb-tx"><b>一句话：</b>${esc(one)}</span><span class="sum-badge ${info[0]}">${info[1]}</span><button class="link-mini" type="button" id="sumBarGo">查看总结页 →</button></div>`;
  const go = $('#sumBarGo'); if (go) go.onclick = () => switchDetailTab('summary');
  if (badge) badge.textContent = info[1];
}
function attIcon(f) {
  const e = String(f.ext || '').toLowerCase();
  if (e === 'xlsx' || e === 'xls' || e === 'csv') return 'i-table';
  if (e === 'pptx' || e === 'ppt') return 'i-slides';
  if (e === 'xmind') return 'i-mind';
  if (e === 'drawio') return 'i-board';
  if (e === 'png' || e === 'jpg' || e === 'jpeg' || e === 'gif' || e === 'webp') return 'i-img';
  return 'i-doc';
}
function attHref(it, f) {
  return MD_ASSET_PREFIX + encodeURIComponent(it.id) + '/file/' + String(f.rel || '').split('/').map(encodeURIComponent).join('/');
}
function renderTabBody() {
  const box = $('#tabBody'); const it = state.item; if (!box || !it) return;
  if (findSt.open) closeFindBar(true); /* v0.16.0：换页签 / 重绘详情时旧的查找范围作废 */
  setDetailWide(false);
  state.tocHeads = null;
  const tab = state.detailTab || 'summary';
  if (tab !== 'body') {
    /* 非正文页签：蓝工具栏隐藏、图文编辑卸下 */
    box.classList.remove('of-only');
    if (window.BodyEdit && BodyEdit.isActive()) BodyEdit.destroy();
    const bar = $('#bodyBar'); if (bar) { bar.hidden = true; bar.innerHTML = ''; bar.classList.remove('has-office'); }
  }
  if (tab === 'summary') {
    box.innerHTML = '<div id="summaryPanel"><div class="detail-loading">正在读取总结页…</div></div><div id="similarPanel"></div>';
    paintSummaryTab();
    paintSimilar();
    return;
  }
  if (tab === 'body') {
    if (window.BodyEdit && BodyEdit.isActive()) BodyEdit.destroy();
    /* 关闭嵌入编辑器后的回调（app.js 先于 office-core.js 加载，这里挂上确保一定生效） */
    if (window.OfficeUI) OfficeUI.onEmbedClosed = onOfficeEmbedClosed;
    const flist = it.attachments || [];
    const of = (it.office && it.office.editable) ? it.office : null;
    const embedOn = !!(window.OfficeUI && OfficeUI.isEmbedOpen && OfficeUI.isEmbedOpen(it.id));
    const skipMount = state._skipBodyMount === it.id;
    /* v0.13.4（用户批注：文档条目要像 Word 一样在画面里直接编辑，不要先点「打开编辑器」）：
       独立办公文件条目（it.office.editable）的「正文」就是编辑器本身 —— 不再显示「打开编辑器」卡片与只读预览，
       打开条目 / 切回「正文」时自动进入嵌入编辑器（蓝工具栏 = 该类型编辑器工具条 + 标题·状态·下载·保存），点哪改哪 */
    if (of && window.OfficeUI) {
      box.classList.add('of-only');
      state.tocHeads = null;
      const fail = state._officeFail === it.id;
      box.innerHTML = '<div class="body-stage" id="bodyStage">' +
        (fail ? '<div class="detail-loading of-fail">编辑器打开失败：请检查该文件是否损坏，或刷新页面后重试。</div>'
              : '<div class="detail-loading">正在打开编辑器…</div>') + '</div>';
      const obar = $('#bodyBar');
      if (obar) {
        if (fail) { obar.hidden = true; obar.innerHTML = ''; obar.classList.remove('has-office'); }
        else if (!embedOn) { obar.hidden = false; obar.innerHTML = ''; obar.classList.add('has-office'); }
      }
      if (!embedOn && !fail && !skipMount) {
        /* 从其它页签切回「正文」：自动重新进入编辑器（openItem 首次打开由 autoOffice 定时器负责，避免重复调用） */
        setTimeout(() => {
          if (!state.item || state.item.id !== it.id || state.detailTab !== 'body') return;
          if (OfficeUI.isEmbedOpen && OfficeUI.isEmbedOpen()) return;
          openOfficeItem(it.id);
        }, 30);
      }
      return;
    }
    box.classList.remove('of-only');
    let inner = '<div class="body-stage" id="bodyStage" hidden></div>';
    inner += '<div class="md-wrap" id="mdWrap"><div class="md-main">';
    /* v0.13.0：正文 = 图文编辑模式（内容由 mdToHtml(..., {edit:true}) 渲染后交给 BodyEdit.mount 接管）；旧的「正文内办公块」插入条已移除；v0.13.3 起蓝工具栏右侧「插入 ▾」也按用户要求移除，只保留「菜单 ▾」 */
    inner += '<article class="md" id="mdArticle"></article>';
    // 正文底部的附件下载条：窄屏（≤1460，右侧栏隐藏）时可见；宽屏由右侧「附件」模块展示
    // v0.11.1：与右侧「附件」一致——点文件名用本机默认程序打开，右侧独立下载按钮
    if (flist.length) {
      const files = flist.map(f => `<span class="doc-file"><a class="df-open" href="#" data-tflocal="${esc(f.rel || '')}" title="用本机默认程序打开 ${esc(f.name)}（${esc(fmtSize(f.size))}）"><svg class="ic"><use href="#${attIcon(f)}"></use></svg><span class="df-name">${esc(f.name)}</span><i>${esc(fmtSize(f.size))}</i></a>${attDlBtn('df-dl', it, f)}</span>`).join('');
      inner += `<div class="doc-files" id="docFilesBar"><span class="df-lb">附件文件</span>${files}</div>`;
    }
    if (it.elements && it.elements.length) {
      inner += `<section class="md-pool"><div class="mp-head"><div><h3>混合内容元素（${it.elements.length}）</h3><p>正文按章节拆为独立元素（各自带 内容.md / 版本/ / 操作日志.jsonl），可被全文检索独立命中</p></div></div><div class="el-list">` +
        it.elements.map(e => `<div class="el-row"><span class="el-ord">${esc(e.order)}</span><span class="type-chip">${esc(EL_TYPE[e.type] || e.type)}</span><span class="el-title">${esc(e.title)}</span><code>${esc(e.el_id)}</code></div>`).join('') + '</div></section>';
    }
    if (it.source && it.source.url) inner += `<div class="doc-path" style="margin-top:12px">来源链接：<a href="${esc(it.source.url)}" target="_blank" rel="noopener noreferrer" style="color:#8B5A26;word-break:break-all">${esc(it.source.url)}</a>${it.source.site ? ' · ' + esc(it.source.site) : ''}${it.source.captured_at ? ' · 抓取于 ' + esc(fmtTime(it.source.captured_at)) : ''}</div>`;
    inner += '</div><aside class="md-toc" id="mdToc" aria-label="正文大纲与附件" hidden></aside></div>';
    box.innerHTML = inner;
    const art = $('#mdArticle');
    /* 有暂存的未保存草稿（如改了分类 / 标签导致详情重渲染）：原样恢复编辑区内容，不丢字 */
    const draft = (!embedOn && state.bodyDraft && state.bodyDraft.itemId === it.id && (typeof state.bodyDraft.html === 'string' || typeof state.bodyDraft.md === 'string')) ? state.bodyDraft : null;
    if (art) art.innerHTML = draft ? (typeof draft.html === 'string' ? draft.html : mdToHtml(draft.md || '', it.id, it.office_blocks || [], { edit: true })) : mdToHtml(it.body || '', it.id, it.office_blocks || [], { edit: true });
    bindLocalOpen($('#docFilesBar'), it);
    bindBodyOfficeActs(it);
    if (embedOn) {
      /* 办公编辑器仍嵌在正文里（详情因改分类 / 标签等重渲染）：舞台与蓝工具栏由 renderDetail 里的 OfficeUI.reattachEmbed() 原位装回 */
      const mw = $('#mdWrap'); if (mw) mw.hidden = true;
      paintOutline();
      return;
    }
    if (!skipMount) mountBodyEdit(!!draft);
    else {
      const bar = $('#bodyBar'); if (bar) { bar.hidden = false; bar.innerHTML = ''; bar.classList.remove('has-office'); }
    }
    paintOutline();
    return;
  }
  if (tab === 'json') {
    const txt = JSON.stringify(itemJson(it), null, 2);
    box.innerHTML = `<div class="code-panel"><div class="cp-head"><span>${esc(it.id)} · frontmatter.json</span><button class="cp-copy" type="button" id="jsonCopy">复制</button></div><pre class="json-pre">${esc(txt)}</pre></div><p class="code-note">以上为条目的结构化元信息（YAML 头 + 清单）；正文以 Markdown 保存在 <code>正文.md</code>。</p>`;
    const b = $('#jsonCopy'); if (b) b.onclick = () => copyText(txt, '已复制结构化数据 JSON');
    return;
  }
  if (tab === 'ver') {
    /* v0.15.0（P1-1）：历史版本页签 —— 读 GET /items/{id}/versions 画列表 / 查看 / 对比 / 恢复；
       接口不可用（旧服务 / 读取失败）时退回原来的静态「当前版本」页，外观与之前完全一样 */
    const vs = state.versions;
    if (vs && vs.itemId === it.id && vs.itemVersion === it.version) {
      if (vs.ok) { paintVersions(); return; }
      renderVerLegacy(it); return;
    }
    const tok = reqToken('versions');
    box.innerHTML = '<div class="detail-loading">正在读取历史版本…</div>';
    api('/items/' + encodeURIComponent(it.id) + '/versions').then(d => {
      if (reqStale('versions', tok) || !state.item || state.item.id !== it.id) return;
      state.versions = { itemId: it.id, itemVersion: it.version, ok: true, data: d, cache: {}, view: {}, cmp: null, diff: null };
      if (state.detailTab === 'ver' && state.item && state.item.id === it.id) paintVersions();
    }).catch(() => {
      if (reqStale('versions', tok) || !state.item || state.item.id !== it.id) return;
      state.versions = { itemId: it.id, itemVersion: it.version, ok: false };
      if (state.detailTab === 'ver' && state.item && state.item.id === it.id) renderVerLegacy(it);
    });
    return;
  }
  if (tab === 'log') {
    if (!state.itemEvents) {
      box.innerHTML = '<div class="detail-loading">正在读取条目操作日志…</div>';
      const logTok = reqToken('events'); /* v0.15.0（P0-3）：日志读取同样带令牌，慢响应不写入别的条目 */
      api('/items/' + encodeURIComponent(it.id) + '/events').then(d => {
        if (reqStale('events', logTok) || !state.item || state.item.id !== it.id) return;
        state.itemEvents = d.events || [];
        const n = $('#tabLogN'); if (n) n.textContent = String(state.itemEvents.length);
        if (state.detailTab === 'log' && state.item && state.item.id === it.id) renderTabBody();
      }).catch(e => {
        if (reqStale('events', logTok) || !state.item || state.item.id !== it.id || state.detailTab !== 'log') return;
        box.innerHTML = `<div class="detail-loading">读取失败：${esc(e.message)}</div>`;
      });
      return;
    }
    const evs = state.itemEvents.slice().reverse();
    if (!evs.length) { box.innerHTML = '<div class="detail-loading">该条目暂无操作日志</div>'; return; }
    box.innerHTML = `<div class="ev-list">${evs.map(e => `<div class="ev-row"><span class="ev-seq">#${esc(e.seq)}</span><span class="ev-act">${esc(EV_LABEL[e.action] || e.action)}</span><span class="ev-time">${esc(fmtTime(e.at))}</span><code class="ev-hash" title="${esc(e.event_hash || '')}">${esc(String(e.event_hash || '').slice(0, 18))}…</code></div>`).join('')}</div><p class="code-note">以上事件来自条目自身的 <code>操作日志.jsonl</code>（哈希链，只追加不修改）。</p>`;
  }
}

/* ---------- v0.15.0（P1-1）：历史版本 —— 列表 / 单版查看 / 行级差异对比 / 恢复为新版本 ---------- */
/* 接口不可用时的原静态页（与 v0.14.1 及以前完全一致：只显示当前版本卡片） */
function renderVerLegacy(it) {
  const box = $('#tabBody'); if (!box) return;
  const v = it.version || 1;
  box.innerHTML = `<div class="ver-list"><div class="ver-item cur"><span class="ver-dot"></span><div><div class="ver-top">v${esc(v)} <span class="ver-now">当前版本</span><span class="ver-time">${esc(fmtTime(it.updated))}</span></div><div class="ver-note">当前正文 ${plainChars(it.body)} 字 · 内容指纹 <code>${esc(String(it.content_hash || '').slice(0, 24))}…</code></div></div></div></div><p class="code-note">每次保存都会在条目的 <code>版本/</code> 目录写一份完整快照（<code>v0001.md</code>、<code>v0002.md</code> …）；历史版本不参与默认检索。</p>`;
}
async function getVersionMd(itemId, n, st) {
  if (st && st.cache && st.cache[n] != null) return st.cache[n];
  const d = await api('/items/' + encodeURIComponent(itemId) + '/versions/' + encodeURIComponent(n));
  const md = String(d.markdown || '');
  if (st && st.cache) st.cache[n] = md;
  return md;
}
/* 行级差异：LCS 动态规划（文档过大时退化为首尾相同 + 中段删 / 增，避免占内存）；输出 + 行 / - 行 / 未变行 */
function versionLineDiff(a, b) {
  const A = String(a == null ? '' : a).replace(/\r\n?/g, '\n').split('\n');
  const B = String(b == null ? '' : b).replace(/\r\n?/g, '\n').split('\n');
  if (A.length && A[A.length - 1] === '') A.pop();
  if (B.length && B[B.length - 1] === '') B.pop();
  const n = A.length, m = B.length, ops = [];
  if (n * m > 600000 || Math.max(n, m) > 4000) {
    let p = 0; while (p < n && p < m && A[p] === B[p]) p++;
    let s = 0; while (s < n - p && s < m - p && A[n - 1 - s] === B[m - 1 - s]) s++;
    for (let i = 0; i < p; i++) ops.push([' ', A[i]]);
    for (let i = p; i < n - s; i++) ops.push(['-', A[i]]);
    for (let j = p; j < m - s; j++) ops.push(['+', B[j]]);
    for (let i = n - s; i < n; i++) ops.push([' ', A[i]]);
  } else {
    const dp = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
    for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) {
      dp[i][j] = A[i] === B[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
    let i = 0, j = 0;
    while (i < n && j < m) {
      if (A[i] === B[j]) { ops.push([' ', A[i]]); i++; j++; }
      else if (dp[i + 1][j] >= dp[i][j + 1]) { ops.push(['-', A[i]]); i++; }
      else { ops.push(['+', B[j]]); j++; }
    }
    while (i < n) ops.push(['-', A[i++]]);
    while (j < m) ops.push(['+', B[j++]]);
  }
  let adds = 0, dels = 0;
  const html = ops.map(([t, line]) => {
    if (t === '+') adds++; else if (t === '-') dels++;
    const cls = t === '+' ? 'vd-add' : (t === '-' ? 'vd-del' : 'vd-same');
    const sig = t === '+' ? '+' : (t === '-' ? '-' : ' ');
    return `<div class="vd-line ${cls}"><span class="vd-sig">${sig}</span><span class="vd-tx">${line === '' ? ' ' : esc(line)}</span></div>`;
  }).join('');
  return { adds, dels, html: (adds || dels) ? html : '<div class="vd-empty">两个版本内容相同。</div>' };
}
function paintVersions() {
  const box = $('#tabBody'), it = state.item, st = state.versions;
  if (!box || !it || !st || !st.ok) return;
  const vs = (st.data && st.data.versions) || [];
  if (!vs.length) { renderVerLegacy(it); return; }
  if (!st.view) st.view = {};
  const curV = (vs.find(v => v.current) || vs[0]).version;
  if (!st.cmp) st.cmp = { old: vs.length > 1 ? vs[1].version : curV, neu: curV };
  const opts = (sel) => vs.map(v => `<option value="${esc(v.version)}"${v.version === sel ? ' selected' : ''}>v${esc(v.version)}${v.current ? '（当前）' : ''}</option>`).join('');
  const rows = vs.map(v => {
    const open = !!st.view[v.version];
    const body = st.cache && st.cache[v.version] != null ? st.cache[v.version] : '';
    return `<div class="ver-item${v.current ? ' cur' : ''}" data-ver="${esc(v.version)}">
      <span class="ver-dot"></span>
      <div class="ver-main">
        <div class="ver-top">v${esc(v.version)}${v.current ? ' <span class="ver-now">当前版本</span>' : ''}<span class="ver-time">${esc(fmtTime(v.updated_at))}</span>
          <span class="ver-acts">
            <button class="btn btn-ghost sm" type="button" data-ver-view="${esc(v.version)}" aria-expanded="${open ? 'true' : 'false'}">${open ? '收起' : '查看'}</button>
            ${v.current ? '' : `<button class="btn btn-ghost sm" type="button" data-ver-restore="${esc(v.version)}">恢复为此版本</button>`}
          </span>
        </div>
        <div class="ver-note">正文 ${esc(v.chars)} 字 · 内容指纹 <code>${esc(String(v.sha256 || '').slice(7, 19))}…</code></div>
        <pre class="ver-md" data-ver-box="${esc(v.version)}"${open ? '' : ' hidden'}>${esc(body)}</pre>
      </div>
    </div>`;
  }).join('');
  const diff = st.diff;
  box.innerHTML = `<div class="ver-list ver-history">
    <div class="ver-tools">
      <span class="ver-tools-lb">对比版本</span>
      <span class="sel-wrap"><select id="verOld" aria-label="旧版本">${opts(st.cmp.old)}</select><svg class="ic"><use href="#i-chevron-down"></use></svg></span>
      <span class="ver-arrow">→</span>
      <span class="sel-wrap"><select id="verNew" aria-label="新版本">${opts(st.cmp.neu)}</select><svg class="ic"><use href="#i-chevron-down"></use></svg></span>
      <button class="btn btn-soft sm" id="verDiffBtn" type="button">对比差异</button>
      <span class="ver-diffstat" id="verDiffStat">${diff ? esc(diff.stat) : ''}</span>
    </div>
    <div class="ver-diff" id="verDiff"${diff ? '' : ' hidden'}>${diff ? diff.html : ''}</div>
    ${rows}
  </div>
  <p class="code-note">版本快照保存在条目的 <code>版本/</code> 目录（<code>v0001.md</code>、<code>v0002.md</code> …）；「恢复为此版本」会把该版正文存为新版本（旧快照全部保留、标题 / 分类 / 标签不变），历史版本不参与默认检索。</p>`;
  bindVersionTab(it, st);
}
function bindVersionTab(it, st) {
  const box = $('#tabBody'); if (!box) return;
  const diffBtn = $('#verDiffBtn');
  if (diffBtn) diffBtn.onclick = () => once(diffBtn, async () => {
    const so = $('#verOld'), sn = $('#verNew');
    const a = parseInt(so ? so.value : '', 10), b = parseInt(sn ? sn.value : '', 10);
    if (!a || !b) return;
    if (a === b) {
      st.cmp = { old: a, neu: b };
      st.diff = { stat: '请选择两个不同的版本', html: '<div class="vd-empty">请选择两个不同的版本再对比。</div>' };
      if (state.versions === st && state.detailTab === 'ver') paintVersions();
      return;
    }
    try {
      const [ma, mb] = await Promise.all([getVersionMd(it.id, a, st), getVersionMd(it.id, b, st)]);
      if (state.versions !== st || !state.item || state.item.id !== it.id) return;
      const d = versionLineDiff(ma, mb);
      st.cmp = { old: a, neu: b };
      st.diff = { stat: `v${a} → v${b}：+${d.adds} 行 / -${d.dels} 行`, html: d.html };
      if (state.detailTab === 'ver') paintVersions();
    } catch (e) { toast(e.message); }
  });
  box.querySelectorAll('[data-ver-view]').forEach(b => b.onclick = () => once(b, async () => {
    const n = parseInt(b.dataset.verView, 10);
    const pre = box.querySelector('[data-ver-box="' + n + '"]');
    if (!pre) return;
    const open = pre.hidden;
    if (open && !(st.cache && st.cache[n] != null)) {
      try {
        const md = await getVersionMd(it.id, n, st);
        if (state.versions !== st) return;
        pre.textContent = md;
      } catch (e) { toast(e.message); return; }
    }
    pre.hidden = !open;
    st.view[n] = open;
    b.textContent = open ? '收起' : '查看';
    b.setAttribute('aria-expanded', open ? 'true' : 'false');
  }));
  box.querySelectorAll('[data-ver-restore]').forEach(b => b.onclick = () => {
    const n = parseInt(b.dataset.verRestore, 10);
    if (n) versionRestorePrompt(it, n);
  });
}
/* 恢复前守卫：正文有未保存修改 → P0-2 同一套三选一（继续编辑 / 放弃修改 / 保存并恢复）；有暂存草稿 → 确认是否丢弃 */
function versionRestorePrompt(it, ver) {
  const go = () => doRestoreVersion(it.id, ver);
  if (window.BodyEdit && BodyEdit.isActive() && BodyEdit.isDirty()) { BodyEdit.unsavedBox(go, '并恢复'); return; }
  if (state.bodyDraft && state.bodyDraft.itemId === it.id) {
    confirmBox('正文有未保存的修改', '恢复历史版本会丢弃你尚未保存的正文草稿（不会影响其它条目）。确定继续？', '丢弃草稿并恢复', () => { state.bodyDraft = null; go(); });
    return;
  }
  go();
}
async function doRestoreVersion(itemId, ver) {
  const it = state.item; if (!it || it.id !== itemId) return;
  const curV = it.version || 1;
  confirmBox('恢复历史版本', `将把「${it.title}」的正文恢复为 v${ver} 的内容，并保存为新版本 v${curV + 1}。\n旧版本快照（v1 … v${curV}）都会保留、不会删除；标题 / 分类 / 主题 / 标签保持不变。`, `恢复为 v${ver} → v${curV + 1}`, async () => {
    try {
      const d = await api('/items/' + encodeURIComponent(itemId) + '/versions/' + encodeURIComponent(ver) + '/restore', {
        method: 'POST', body: JSON.stringify({ expected_version: curV })
      });
      if (!state.item || state.item.id !== itemId) return;
      state.item = d.item;
      state.versions = null;
      state.summary = null; state.similar = null; state.itemEvents = null;
      renderDetail();
      loadSummary(itemId); loadSimilar(itemId);
      try { await refreshItems(); } catch (e) { /* 列表刷新失败不影响恢复结果 */ }
      toast(`已从 v${d.restored_from || ver} 恢复为新版本 v${d.version || ''}`.trim());
    } catch (e) {
      toast(e.message);
      if (e && e.code === 'version_conflict') {
        /* 别人刚保存过：重新拉取条目并重画版本列表 */
        try {
          const f = await api('/items/' + encodeURIComponent(itemId));
          if (state.item && state.item.id === itemId) {
            state.item = f.item; state.versions = null;
            renderDetail();
            loadSummary(itemId); loadSimilar(itemId);
          }
        } catch (e2) { /* ignore */ }
      }
    }
  });
}

/* ---------- 正文右侧栏：大纲（参考语雀：点击跳转 + 滚动高亮 + 可收起）+ 附件模块（贴底，无附件显示「无」） ---------- */
function setDetailWide(on) {
  const h = $('#detailHead'), b = $('#detailBody');
  if (h) h.classList.toggle('has-toc', !!on);
  if (b) b.classList.toggle('has-toc', !!on);
  syncTabsPad();
}
/* 页签栏全宽白底，但页签文字与正文内容左缘对齐（按当前内容容器实测偏移设置 --tabs-pad）；
   v0.13.0：蓝工具栏（#bodyBar）紧贴页签栏正下方吸顶，--bar-top = 顶栏高度 + 页签栏实测高度 */
function syncTabsPad() {
  const tabs = $('#detailTabs'), pane = $('#detailPane'), body = $('#detailBody'), detail = $('#detail');
  if (!tabs || !pane || !body) return;
  const pad = body.getBoundingClientRect().left - pane.getBoundingClientRect().left + (parseFloat(getComputedStyle(body).paddingLeft) || 0);
  const padPx = Math.max(16, Math.round(pad)) + 'px';
  if (detail) {
    detail.style.setProperty('--tabs-pad', padPx);
    const topEl = document.querySelector('#detail .detail-top');
    const topH = topEl ? Math.round(topEl.getBoundingClientRect().height) || 53 : 53;
    const th = Math.round(tabs.getBoundingClientRect().height || 41);
    detail.style.setProperty('--tabs-top', topH + 'px');
    detail.style.setProperty('--bar-top', (topH + th) + 'px');
  } else {
    tabs.style.setProperty('--tabs-pad', padPx);
  }
}
/* v0.14.1（用户批注：按钮放在标题后面；折叠不包含标题）：
   按钮 #btnInfoFold 位于标题行 .doc-title-row（h1#docTitle 之后）；
   信息区 = #detailInfo（分类·主题·来源·字数、标签、存放位置、白名单、保密级别、一句话总结），折叠只收起它，标题始终保留；
   折叠状态记在 localStorage（所有条目共用同一偏好，刷新后保持）；折叠时 #detail 挂 .info-folded，按钮文案在「折叠信息区 / 展开信息区」间切换 */
function infoFoldState() {
  if (typeof state.infoFold !== 'boolean') {
    let f = false;
    try { f = localStorage.getItem('gx_info_fold') === '1'; } catch (e) { /* ignore */ }
    state.infoFold = f;
  }
  return state.infoFold;
}
function syncInfoFold() {
  const det = $('#detail'), btn = $('#btnInfoFold');
  const fold = infoFoldState();
  if (det) det.classList.toggle('info-folded', !!fold);
  if (!btn) return;
  btn.setAttribute('aria-expanded', fold ? 'false' : 'true');
  btn.title = fold ? '展开信息区（分类标签、存放位置、白名单、保密级别、一句话总结）' : '折叠信息区（分类标签、存放位置、白名单、保密级别、一句话总结）';
  const tx = btn.querySelector('.tf-tx'); if (tx) tx.textContent = fold ? '展开信息区' : '折叠信息区';
}
function toggleInfoFold() {
  state.infoFold = !infoFoldState();
  try { localStorage.setItem('gx_info_fold', state.infoFold ? '1' : '0'); } catch (e) { /* ignore */ }
  syncInfoFold();
  syncTabsPad();
}
function sizeSideToc() {
  const toc = $('#mdToc'), pane = $('#detailPane');
  if (!toc || !pane) return;
  /* v0.13.1：大纲与附件区顶部与正文资料区对齐（吸顶栏下方 X）；高度 = 面板可视高 − 顶部占位（顶栏 + 页签 + 蓝工具栏 + X）− 底部余量 */
  const det = $('#detail');
  const barTop = parseFloat((det && det.style.getPropertyValue('--bar-top')) || '') || 95;
  let x = 32;
  const main = document.querySelector('#detail .md-main');
  if (main) { const pt = parseFloat(getComputedStyle(main).paddingTop); if (!isNaN(pt)) x = pt; }
  toc.style.height = Math.max(240, pane.clientHeight - (barTop + 48 + x) - 18) + 'px';
  applySideTocTabs();
}
/* 右侧栏顶部切换标签（大纲 / 附件）：任一模块内容自然高度超过模块总高度 50% 时启用，否则上下排布 */
function tocTabsHtml() {
  const tab = state.tocTab === 'files' ? 'files' : 'outline';
  return '<div class="toc-tabs" role="tablist" aria-label="大纲与附件切换">' +
    `<button class="toc-tab${tab === 'outline' ? ' on' : ''}" type="button" role="tab" data-toctab="outline" aria-selected="${tab === 'outline'}">大纲</button>` +
    `<button class="toc-tab${tab === 'files' ? ' on' : ''}" type="button" role="tab" data-toctab="files" aria-selected="${tab === 'files'}">附件</button>` +
    '<button class="toc-caret" type="button" id="tocCaret" title="切换大纲 / 附件" aria-label="切换大纲 / 附件"><svg class="ic"><use href="#i-chevron-down"></use></svg></button>' +
    '</div>';
}
function measureSideToc() {
  const toc = $('#mdToc'); if (!toc) return { outline: 0, files: 0 };
  const head = toc.querySelector('.toc-head'), list = toc.querySelector('#tocList');
  const flb = toc.querySelector('.tf-lb'), flist = toc.querySelector('.tf-list');
  const outline = (head && list) ? (head.offsetHeight + 8 + list.scrollHeight) : 0;
  const files = flist ? ((flb ? flb.offsetHeight + 6 : 0) + flist.scrollHeight + 18) : ((flb ? flb.offsetHeight + 8 : 0) + 12);
  return { outline, files };
}
function syncTocToggleTitle() {
  const toc = $('#mdToc'), tg = $('#tocToggle');
  if (!toc || !tg) return;
  const col = toc.classList.contains('is-collapsed');
  tg.title = col ? '展开大纲' : '收起大纲';
  tg.setAttribute('aria-label', tg.title);
  tg.setAttribute('aria-expanded', String(!col));
}
function setSideTocTab(tab) {
  const toc = $('#mdToc'); if (!toc) return;
  state.tocTab = tab === 'files' ? 'files' : 'outline';
  if (toc.classList.contains('is-tabbed')) toc.dataset.toctab = state.tocTab;
  toc.querySelectorAll('.toc-tab').forEach(b => {
    const on = b.dataset.toctab === state.tocTab;
    b.classList.toggle('on', on);
    b.setAttribute('aria-selected', String(on));
  });
}
function applySideTocTabs() {
  const toc = $('#mdToc'); if (!toc) return;
  const nat = toc._nat || { outline: 0, files: 0 };
  const H = toc.clientHeight || 0;
  const hasOutline = !toc.classList.contains('no-outline');
  /* 只要大纲或附件任一模块的内容自然高度超过右侧栏总高度的 50%，就启用顶部「大纲 / 附件」切换标签 */
  const need = hasOutline && H > 0 && (nat.outline > H * 0.5 || nat.files > H * 0.5);
  toc.classList.toggle('is-tabbed', need);
  if (need) {
    toc.classList.remove('is-collapsed');
    setSideTocTab(toc.dataset.toctab || state.tocTab);
  } else {
    toc.removeAttribute('data-toctab');
    let collapsed = false;
    try { collapsed = localStorage.getItem('gx_toc_collapsed') === '1'; } catch (e) { /* 本地存储不可用则默认展开 */ }
    toc.classList.toggle('is-collapsed', collapsed && hasOutline);
  }
  syncTocToggleTitle();
}
/* v0.11.1：附件行 = 左侧「序号 + 图标 + 文件名」点击用本机默认关联程序打开 + 右侧独立下载按钮 */
function attDlBtn(cls, it, f, label) {
  return `<a class="${cls}" href="${esc(attHref(it, f))}" download title="下载 ${esc(f.name)}" aria-label="下载 ${esc(label || f.name)}"><svg class="ic"><use href="#i-download"></use></svg></a>`;
}
/* 调用本机默认程序打开附件（后端 POST /items/{id}/file/open → os.startfile / open / xdg-open） */
function openLocalAttachment(it, rel) {
  if (!it || !rel) return Promise.resolve(false);
  return api('/items/' + encodeURIComponent(it.id) + '/file/open', { method: 'POST', body: JSON.stringify({ rel }) })
    .then(d => { toast('已用本机默认程序打开：' + (d.name || String(rel).split('/').pop() || '附件')); return true; })
    .catch(e => { toast('打不开：' + ((e && e.message) || '未知错误') + '（可点右侧下载按钮另存后手动打开）'); return false; });
}
/* 事件委托：点 [data-tflocal]（附件文件名区域）→ 用本机默认程序打开；纯修饰键点击不拦截 */
function bindLocalOpen(root, getItem) {
  if (!root) return;
  root.onclick = e => {
    const a = e.target.closest('[data-tflocal]');
    if (!a || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
    e.preventDefault();
    const it = typeof getItem === 'function' ? getItem() : getItem;
    openLocalAttachment(it, a.dataset.tflocal);
  };
}
function sideFilesHtml(it) {
  const files = (it && it.attachments) || [];
  if (!files.length) return '<div class="toc-files is-empty"><div class="tf-lb">附件：</div><div class="tf-none">无</div></div>';
  return '<div class="toc-files"><div class="tf-lb">附件：</div><ol class="tf-list">' + files.map((f, i) =>
    `<li class="tf-row"><a class="tf-item tf-open" href="#" data-tflocal="${esc(f.rel || '')}" title="用本机默认程序打开 ${esc(f.name)}（${esc(fmtSize(f.size))}）"><span class="tf-no">${i + 1}、</span><svg class="ic"><use href="#${attIcon(f)}"></use></svg><span class="tf-name">${esc(f.name)}</span></a><i class="tf-size">${esc(fmtSize(f.size))}</i>${attDlBtn('tf-dl', it, f)}</li>`
  ).join('') + '</ol></div>';
}
function paintOutline() {
  const art = $('#mdArticle'), toc = $('#mdToc');
  if (!art || !toc) return;
  const it = state.item || {};
  const hs = Array.from(art.querySelectorAll('h2, h3, h4'));
  const hasOutline = hs.length >= 2;
  let outlineHtml = '';
  if (hasOutline) {
    hs.forEach((h, i) => { h.id = 'md-h' + (i + 1); h.classList.add('md-heading'); });
    const minLvl = Math.min.apply(null, hs.map(h => Number(h.tagName.slice(1))));
    outlineHtml = '<div class="toc-main"><div class="toc-head"><span class="toc-lb">大纲</span><button class="toc-toggle" type="button" id="tocToggle" title="收起大纲" aria-label="收起大纲"><svg class="ic"><use href="#i-chevron-right"></use></svg></button></div><nav class="toc-list" id="tocList">' +
      hs.map(h => {
        const lv = Math.max(0, Math.min(2, Number(h.tagName.slice(1)) - minLvl));
        const tx = (h.textContent || '').trim();
        return `<button class="toc-item lv${lv}" type="button" data-toc-id="${esc(h.id)}" title="${esc(tx)}">${esc(tx)}</button>`;
      }).join('') + '</nav></div>';
  }
  toc.hidden = false;
  toc.classList.remove('is-collapsed', 'is-tabbed');
  toc.removeAttribute('data-toctab');
  toc.classList.toggle('no-outline', !hasOutline);
  toc.innerHTML = tocTabsHtml() + outlineHtml + sideFilesHtml(it);
  /* 先在「未折叠、未切标签」的完整状态下测两个模块的自然高度，再由 sizeSideToc 决定是否启用顶部切换标签 */
  toc._nat = measureSideToc();
  bindLocalOpen(toc, () => state.item || it);
  setDetailWide(true);
  sizeSideToc();
  bindTocScroll();
  if (!hasOutline) { state.tocHeads = null; return; }
  const tg = $('#tocToggle');
  if (tg) tg.onclick = () => {
    const col = toc.classList.toggle('is-collapsed');
    try { localStorage.setItem('gx_toc_collapsed', col ? '1' : '0'); } catch (e) { /* ignore */ }
    syncTocToggleTitle();
  };
  const tabs = toc.querySelector('.toc-tabs');
  if (tabs) tabs.onclick = e => {
    const b = e.target.closest('.toc-tab');
    if (b) { setSideTocTab(b.dataset.toctab); return; }
    if (e.target.closest('#tocCaret')) setSideTocTab(toc.dataset.toctab === 'files' ? 'outline' : 'files');
  };
  syncTocToggleTitle();
  const list = $('#tocList');
  if (list) list.onclick = e => { const b = e.target.closest('.toc-item'); if (b) scrollToHeading(b.dataset.tocId); };
  state.tocHeads = hs;
  state.tocSpyLock = false;
  updateTocActive();
}
function scrollToHeading(id) {
  const pane = $('#detailPane'), h = document.getElementById(id);
  if (!pane || !h) return;
  const top = pane.scrollTop + h.getBoundingClientRect().top - pane.getBoundingClientRect().top - 118;
  state.tocSpyLock = true;
  try { pane.scrollTo({ top: Math.max(0, top), behavior: 'smooth' }); } catch (e) { pane.scrollTop = Math.max(0, top); }
  document.querySelectorAll('#tocList .toc-item').forEach(b => {
    const on = b.dataset.tocId === id;
    b.classList.toggle('on', on);
    if (on) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current');
  });
  clearTimeout(scrollToHeading._t);
  scrollToHeading._t = setTimeout(() => { state.tocSpyLock = false; }, 650);
}
function updateTocActive() {
  if (state.detailTab !== 'body' || !state.tocHeads || !state.tocHeads.length) return;
  const pane = $('#detailPane'); if (!pane) return;
  const line = pane.getBoundingClientRect().top + 132;
  let cur = state.tocHeads[0].id;
  for (let i = 0; i < state.tocHeads.length; i++) {
    const h = state.tocHeads[i];
    if (h.getBoundingClientRect().top <= line) cur = h.id; else break;
  }
  const nearBottom = pane.scrollTop + pane.clientHeight >= pane.scrollHeight - 4;
  if (nearBottom) cur = state.tocHeads[state.tocHeads.length - 1].id;
  document.querySelectorAll('#tocList .toc-item').forEach(b => {
    const on = b.dataset.tocId === cur;
    b.classList.toggle('on', on);
    if (on) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current');
  });
}
function bindTocScroll() {
  if (bindTocScroll._bound) return;
  bindTocScroll._bound = true;
  const pane = $('#detailPane'); if (!pane) return;
  let raf = 0;
  pane.addEventListener('scroll', () => {
    if (state.detailTab !== 'body' || state.tocSpyLock) return;
    if (raf) return;
    raf = requestAnimationFrame(() => { raf = 0; updateTocActive(); });
  }, { passive: true });
  window.addEventListener('resize', () => { syncTabsPad(); sizeSideToc(); });
}

/* ---------- 总结页（M5：E0 本地规则抽取；界面按原型 .sum-* 结构） ---------- */
async function loadSummary(id) {
  /* v0.15.0（P0-3）：带令牌 —— 快速切条目时旧条目的慢响应不写入新条目 */
  const tok = reqToken('summary');
  try {
    const s = await api('/items/' + encodeURIComponent(id) + '/summary');
    if (reqStale('summary', tok) || !state.item || state.item.id !== id) return;
    state.summary = s;
    paintSummaryTab(); paintSumBar();
  } catch (e) {
    if (reqStale('summary', tok) || !state.item || state.item.id !== id) return;
    const box = $('#summaryPanel');
    if (box) box.innerHTML = `<div class="sum-empty">读取总结页失败：${esc(e.message || '')}</div>`;
  }
}
function paintSummaryTab() {
  const box = $('#summaryPanel'); if (!box) return;
  const s = state.summary, it = state.item; if (!it) return;
  if (!s) { box.innerHTML = '<div class="detail-loading">正在读取总结页…</div>'; return; }
  if (!s.present) {
    box.innerHTML = `<div class="sum-wrap"><div class="sum-empty">尚未生成总结页。点「生成总结」由<b>本地规则引擎 E0</b> 抽取（不联网、零依赖、确定性可复现）：生成 <code>总结.md</code>（固定七段 + 引用依据）与 <code>扩展/总结记录.json</code>，并在 <code>清单.json</code> 登记 summary 块。<div><button class="btn btn-primary sm" id="sumGen" type="button">生成总结（规则抽取 E0）</button></div></div></div>`;
    bindSummary(s); paintSumBar(); return;
  }
  if (!s.parse_ok) {
    box.innerHTML = `<div class="sum-wrap"><div class="sum-head"><div><h2>总结：${esc(it.title)}</h2><div class="sum-meta">格式无法解析：${esc(s.parse_error || '格式异常')} · 原文件未被覆盖，可重新生成修复</div></div></div><div class="sum-note warn">总结页格式无法解析，请重新生成或移除损坏的总结页。</div>${s.md_text ? `<pre class="sum-raw">${esc(s.md_text)}</pre>` : ''}<div style="display:flex;gap:8px;margin-top:10px"><button class="btn btn-primary sm" id="sumGen" type="button">重新生成总结</button><button class="btn btn-ghost sm" id="sumRemove" type="button">移除损坏的总结页</button></div></div>`;
    bindSummary(s); paintSumBar(); return;
  }
  const st = (s.summary && s.summary.structured) || {};
  const meta = (s.summary && s.summary.meta) || {};
  const stt = s.status || 'draft';
  const info = SUM_ST[stt] || SUM_ST.draft;
  /* v0.16.0：总结引用小标签从「死按钮」变可点 —— 跳到正文对应小节并高亮（对照表直接用总结接口自带的 citations） */
  const cits = (s.summary && s.summary.citations) || {};
  const refBtn = x => (x.refs || []).map(r => {
    const hd = cits[r] && cits[r].heading ? '：' + cits[r].heading : '';
    return `<button class="sum-cite" type="button" data-cite-ref="${esc(r)}" title="${esc('跳到正文小节' + hd + '（点一下定位）')}">${esc(r)}</button>`;
  }).join('');
  const vp = (st.viewpoints || []).map(x => `<li>${esc(x.text || x)}${refBtn(x)}</li>`).join('');
  const cp = (st.concepts || []).map(x => `<li><b>${esc(x.term || '')}</b>：${esc(x.definition || '')}${refBtn(x)}</li>`).join('');
  const cn = (st.conclusions || []).map(x => `<li>${esc(x.text || x)}${refBtn(x)}</li>`).join('');
  const acts = st.actions || [];
  const actDone = acts.filter(a => a.done).length;
  const sc = (st.scenarios || []).map(x => `<li><b>${esc(x.title || '')}</b>：${esc(x.how || '')}</li>`).join('');
  const rel = (st.related || []).map(r => `<button class="sum-rel" type="button" data-rel-id="${esc(r.item_id)}"><div class="sr-top"><span>${esc(r.title || r.item_id)}</span><span class="sr-tag">${esc(REL_TEXT[r.relation] || r.relation || '相关')}</span></div><div class="sr-meta">${esc(r.item_id)}</div>${r.why ? `<div class="sr-why">${esc(r.why)}</div>` : ''}</button>`).join('');
  const cov = meta.coverage || {};
  box.innerHTML = `<div class="sum-wrap">
    <div class="sum-head">
      <div><h2>总结：${esc(it.title)}</h2>
        <div class="sum-meta">总结 v${esc(meta.summary_version || 1)} · 基于正文 v${esc(meta.source_version || it.version || 1)} · ${esc((meta.engine && (meta.engine.name || meta.engine.id)) || '规则抽取 E0')} · 生成于 ${esc(fmtTime(meta.generated_at))}${meta.user_edited ? ' · 已人工编辑' : ''}</div></div>
      <div class="sum-h-r"><span class="sum-badge ${info[0]}">${info[1]}</span>
        ${stt === 'confirmed' ? '<button class="btn btn-ghost sm" id="sumUnconfirm" type="button">撤回确认</button>' : '<button class="btn btn-ghost sm" id="sumConfirm" type="button">确认总结</button>'}
        <button class="btn btn-ghost sm" id="sumGen" type="button">${s.stale ? '重新生成' : '重新生成'}</button>
        <button class="btn btn-ghost sm" id="sumRemove" type="button">移除</button></div>
    </div>
    ${s.stale ? '<div class="sum-note warn">正文在生成后被修改：此总结已过期（stale），内容仍是旧版。建议点「重新生成」；旧版会先归档到 <code>扩展/总结历史/</code>。</div>' : ''}
    <div class="sum-grid">
      <div class="sum-main">
        <p class="sum-oneliner"><span class="lb">一句话</span>${esc(st.one_liner || '（未提取到一句话总结）')}</p>
        <section class="sum-sec"><h3>一、内容概要</h3><p>${esc(st.overview || '（无内容概要）')}</p></section>
        <section class="sum-sec"><h3>二、重点提炼</h3>
          <h4>2.1 核心观点</h4>${vp ? `<ul class="sum-list">${vp}</ul>` : '<p class="sum-gen">（原文未识别到明确观点句）</p>'}
          <h4>2.2 关键概念</h4>${cp ? `<ul class="sum-list">${cp}</ul>` : '<p class="sum-gen">（原文未识别到定义型概念）</p>'}
          <h4>2.3 重要结论</h4>${cn ? `<ul class="sum-list">${cn}</ul>` : '<p class="sum-gen">（原文未识别到明确结论）</p>'}
          <h4>2.4 可执行要点<span class="sum-count" id="sumActCount">${actDone}/${acts.length}</span></h4>
          ${acts.length ? `<div class="sum-acts">${acts.map((a, i) => `<button class="sum-chk${a.done ? ' on' : ''}" type="button" data-idx="${i}"><span class="box"><svg class="ic"><use href="#i-check"></use></svg></span><span class="tx">${esc(a.text || '')}</span></button>`).join('')}</div>` : '<p class="sum-gen">（原文未给出明确的清单 / 祈使句要点）</p>'}
        </section>
        <section class="sum-sec"><h3>三、应用场景</h3>${sc ? `<ul class="sum-list">${sc}</ul>` : '<p class="sum-gen">（未识别到应用场景）</p>'}</section>
        <section class="sum-sec"><h3>四、关联提示</h3>${rel ? `<div class="sum-rel-list">${rel}</div>` : '<p class="sum-gen">（暂无可关联条目）</p>'}</section>
      </div>
      <aside class="sum-side">
        <div class="ss-blk"><div class="sum-meta">覆盖 ${esc(cov.chunks_used != null ? cov.chunks_used : '—')} / ${esc(cov.chunks_total != null ? cov.chunks_total : '—')} 块 · 读取 ${esc(cov.chars_read != null ? cov.chars_read : '—')} 字</div></div>
        <div class="ss-blk"><div class="sum-meta">模板 ${esc((meta.template && meta.template.id) || 'generic')}</div></div>
        <div class="ss-blk"><button class="link-mini" type="button" id="sumRawToggle">查看 总结.md 全文</button></div>
      </aside>
    </div>
    <div id="sumRawBox" hidden><pre class="sum-raw">${esc((s.summary && s.summary.markdown) || '')}</pre></div>
  </div>`;
  bindSummary(s);
  paintSumBar();
}
/* ---------- v0.16.0：总结引用回跳 —— 点总结里的引用小标签（如 c01）跳到正文对应标题并高亮 ---------- */
function jumpToCitation(ref) {
  const it = state.item; if (!it) return;
  const s = state.summary;
  const cits = (s && s.summary && s.summary.citations) || {};
  const info = cits[ref];
  const heading = info && info.heading ? String(info.heading).trim() : '';
  if (!heading) { toast('未找到引用 ' + ref + ' 对应的小节（总结可能生成于旧版本）'); return; }
  const norm = t => String(t || '').replace(/\s+/g, ' ').trim();
  const locate = () => {
    const stage = $('#mdArticle') || $('#bodyStage');
    if (!stage) return false;
    const want = norm(heading);
    let hit = null;
    Array.from(stage.querySelectorAll('h1,h2,h3,h4,h5,h6')).some(h => {
      if (norm(h.textContent) === want) { hit = h; return true; }
      return false;
    });
    if (!hit) { toast('正文已改动，未找到对应小节：「' + heading + '」'); return true; }
    Array.from(document.querySelectorAll('.ref-flash')).forEach(el => el.classList.remove('ref-flash'));
    hit.classList.add('ref-flash');
    try { hit.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch (e) { try { hit.scrollIntoView(); } catch (e2) { /* ignore */ } }
    clearTimeout(jumpToCitation._t);
    jumpToCitation._t = setTimeout(() => { try { hit.classList.remove('ref-flash'); } catch (e) { /* ignore */ } }, 2600);
    toast('已定位到正文小节：' + heading);
    return true;
  };
  if (state.detailTab !== 'body') {
    if (window.OfficeUI && OfficeUI.isEmbedOpen && OfficeUI.isEmbedOpen()) { toast('当前正在办公编辑器里，请先返回正文再定位'); return; }
    doSwitchDetailTab('body');
    const ok = locate();
    if (!ok) setTimeout(locate, 80);
  } else {
    locate();
  }
}
function bindSummary(s) {
  const it = state.item;
  if (!it) return;
  const post = (body, okMsg) => api('/items/' + encodeURIComponent(it.id) + '/summary', { method: 'POST', body: JSON.stringify(body) })
    .then(d => { state.summary = d; paintSummaryTab(); paintSumBar(); if (okMsg !== null) toast(okMsg || '已更新'); return d; });
  const bGen = $('#sumGen');
  if (bGen) bGen.onclick = () => once(bGen, async () => {
    try {
      const d = await post({ action: 'generate' }, null);
      const v = (d.summary && d.summary.meta) ? 'v' + d.summary.meta.summary_version : '';
      toast('总结页已生成' + (v ? '：' + v + '（规则抽取 E0）' : ''));
      loadWorkbench(true); refreshItems();
    } catch (e) { toast(e.message); }
  });
  const bC = $('#sumConfirm');
  if (bC) bC.onclick = () => once(bC, async () => { try { await post({ action: 'confirm' }, '已确认总结'); loadWorkbench(true); refreshItems(); } catch (e) { toast(e.message); } });
  const bU = $('#sumUnconfirm');
  if (bU) bU.onclick = () => once(bU, async () => { try { await post({ action: 'unconfirm' }, '已撤回确认'); loadWorkbench(true); refreshItems(); } catch (e) { toast(e.message); } });
  const bR = $('#sumRemove');
  if (bR) bR.onclick = () => confirmBox('移除总结页', '将删除 总结.md、扩展/总结记录.json 与 扩展/总结历史/，并清除 清单.json 的 summary 登记；不会改动正文，也不会降低正文版本。确认移除？', '确认移除', async () => {
    try {
      const d = await api('/items/' + encodeURIComponent(it.id) + '/summary', { method: 'DELETE' });
      state.summary = d; paintSummaryTab(); paintSumBar(); toast('总结页已移除（正文未改动）'); loadWorkbench(true); refreshItems();
    } catch (e) { toast(e.message); }
  });
  document.querySelectorAll('.sum-chk').forEach(b => b.onclick = () => once(b, async () => {
    const idx = parseInt(b.dataset.idx, 10);
    try { await post({ action: 'toggle_action', index: idx }, '已更新可执行要点'); } catch (e) { toast(e.message); }
  }));
  document.querySelectorAll('.sum-rel[data-rel-id]').forEach(b => b.onclick = () => openItem(b.dataset.relId));
  /* v0.16.0：引用小标签点击 → 跳到正文对应小节 */
  document.querySelectorAll('.sum-cite[data-cite-ref]').forEach(b => b.onclick = () => jumpToCitation(b.dataset.citeRef));
  const rawT = $('#sumRawToggle');
  if (rawT) rawT.onclick = () => { const rb = $('#sumRawBox'); if (rb) rb.hidden = !rb.hidden; };
}

/* ---------- 相似推荐（M5；渲染在总结页签下方，原型 .sum-rel 样式） ---------- */
async function loadSimilar(id) {
  const tok = reqToken('similar');
  try {
    const d = await api('/items/' + encodeURIComponent(id) + '/similar?limit=5');
    if (reqStale('similar', tok) || !state.item || state.item.id !== id) return;
    state.similar = d; paintSimilar();
  } catch (e) { if (!reqStale('similar', tok)) state.similar = null; }
}
function renderSimilarPanel(d) { state.similar = d; paintSimilar(); }
function paintSimilar() {
  const box = $('#similarPanel'); if (!box) return;
  const d = state.similar; if (!d) { box.innerHTML = ''; return; }
  const rows = (d.similar || []).map(x => `<button class="sum-rel" type="button" data-sim-id="${esc(x.id)}"><div class="sr-top"><span>${esc(x.title)}</span><span class="sr-tag" title="TF-IDF 余弦相似度">${esc(x.similarity)}%</span></div><div class="sr-meta">${esc(x.reason || '相似推荐')}${x.tags && x.tags.length ? ' · ' + esc(x.tags.slice(0, 3).join('、')) : ''}</div></button>`).join('');
  box.innerHTML = rows ? `<section class="sum-sec"><h3>相似推荐 <span class="sum-count">同库 ${esc(d.total_candidates || 0)} 条候选 · TF-IDF 本地计算</span></h3><div class="sum-rel-list">${rows}</div></section>` : '';
  box.querySelectorAll('.sum-rel[data-sim-id]').forEach(b => b.onclick = () => openItem(b.dataset.simId));
}

/* ---------- v0.16.0：页内查找（Ctrl+F，只在焦点位于详情区域内时接管；不修改正文，只移动选区与滚动） ---------- */
const findSt = { q: '', idx: 0, ranges: [], open: false, lastFocus: null };
function findScope() {
  /* 办公编辑器有自己的内容模型，不在这里扫它的 DOM */
  if (window.OfficeUI && OfficeUI.isEmbedOpen && OfficeUI.isEmbedOpen()) return null;
  return $('#tabBody');
}
function findCollect(q) {
  const root = findScope();
  const out = [];
  const query = String(q || '');
  if (!root || !query) return out;
  const lq = query.toLowerCase();
  /* 跳过按钮 / 代码区标题栏这类编辑器外壳文字，避免查到「复制」「代码复制」等 UI 标签 */
  const skip = 'button, script, style, .fig-bar, .code-block__header';
  let walker = null;
  try {
    walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode(n) {
        if (!n.nodeValue || !n.nodeValue.trim()) return NodeFilter.FILTER_SKIP;
        let p = n.parentElement;
        while (p && p !== root) {
          try { if (p.matches && p.matches(skip)) return NodeFilter.FILTER_REJECT; } catch (e) { /* ignore */ }
          p = p.parentElement;
        }
        return NodeFilter.FILTER_ACCEPT;
      }
    });
  } catch (e) { return out; }
  let node;
  while ((node = walker.nextNode())) {
    const lv = String(node.nodeValue || '').toLowerCase();
    let from = 0;
    while (true) {
      const pos = lv.indexOf(lq, from);
      if (pos < 0) break;
      try { const r = document.createRange(); r.setStart(node, pos); r.setEnd(node, pos + query.length); out.push(r); } catch (e) { /* ignore */ }
      from = pos + Math.max(1, query.length);
      if (out.length >= 2000) return out;
    }
  }
  return out;
}
function findPaint() {
  const c = $('#findCount'); if (!c) return;
  if (!findSt.q) { c.textContent = ''; }
  else c.textContent = findSt.ranges.length ? ((findSt.idx % findSt.ranges.length) + 1) + ' / ' + findSt.ranges.length + ' 处' : '无匹配';
  try {
    if (window.CSS && CSS.highlights && typeof Highlight === 'function') {
      if (findSt.ranges.length) CSS.highlights.set('gx-find', new Highlight(...findSt.ranges));
      else CSS.highlights.delete('gx-find');
    }
  } catch (e) { /* 老浏览器没有「全部高亮」：仅当前一处用选区高亮 */ }
}
function findFocusMatch() {
  const r = findSt.ranges[findSt.idx];
  if (!r) { findPaint(); return; }
  try { const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(r); } catch (e) { /* ignore */ }
  const pane = $('#detailPane');
  try {
    const rect = r.getBoundingClientRect();
    if (pane && rect && (rect.top || rect.bottom || rect.height)) {
      const pr = pane.getBoundingClientRect();
      if (rect.top < pr.top + 80 || rect.bottom > pr.bottom - 40) pane.scrollTop += (rect.top - pr.top) - pane.clientHeight * 0.38;
    }
  } catch (e) { /* ignore */ }
  findPaint();
}
function findRun(q) {
  findSt.q = String(q || '');
  findSt.idx = 0;
  findSt.ranges = findSt.q ? findCollect(findSt.q) : [];
  findFocusMatch();
}
function findStep(dir) {
  if (!findSt.open) return;
  if (!findSt.ranges.length && findSt.q) findRun(findSt.q);
  if (!findSt.ranges.length) { findPaint(); return; }
  const n = findSt.ranges.length;
  findSt.idx = ((findSt.idx + dir) % n + n) % n;
  findFocusMatch();
}
function openFindBar() {
  const bar = $('#findBar'), inp = $('#findInput');
  if (!bar || !inp || !state.item) return false;
  if (!findScope()) return false; /* 办公编辑器内：交回浏览器自带查找 */
  if (!findSt.open) {
    findSt.lastFocus = document.activeElement;
    findSt.open = true;
    bar.hidden = false;
    let pre = '';
    try {
      const sel = window.getSelection();
      const s = sel ? String(sel.toString() || '') : '';
      const tb = findScope();
      if (s && s.length <= 60 && !/[\n\r]/.test(s) && tb && sel.anchorNode && tb.contains(sel.anchorNode)) pre = s;
    } catch (e) { /* ignore */ }
    if (pre) inp.value = pre;
    try { inp.focus(); inp.select(); } catch (e) { /* ignore */ }
    if (inp.value) findRun(inp.value);
    else { findSt.q = ''; findSt.idx = 0; findSt.ranges = []; findPaint(); }
  } else {
    try { inp.focus(); inp.select(); } catch (e) { /* ignore */ }
  }
  return true;
}
function closeFindBar(silent) {
  const bar = $('#findBar');
  if (bar) bar.hidden = true;
  const was = findSt.open;
  findSt.open = false; findSt.q = ''; findSt.idx = 0; findSt.ranges = [];
  try { if (window.CSS && CSS.highlights) CSS.highlights.delete('gx-find'); } catch (e) { /* ignore */ }
  const c = $('#findCount'); if (c) c.textContent = '';
  /* 关掉查找时把"当前匹配"的选区收成光标，避免接下来一敲字就把匹配词替换掉 */
  try {
    const sel = window.getSelection();
    const tb = findScope();
    if (sel && sel.rangeCount && tb) {
      const r = sel.getRangeAt(0);
      if (tb.contains(r.commonAncestorContainer) && !r.collapsed) { r.collapse(false); sel.removeAllRanges(); sel.addRange(r); }
    }
  } catch (e) { /* ignore */ }
  if (was && !silent) {
    if (window.BodyEdit && BodyEdit.isActive() && $('#mdArticle')) { try { $('#mdArticle').focus({ preventScroll: true }); } catch (e) { /* ignore */ } }
    else if (findSt.lastFocus && findSt.lastFocus.focus) { try { findSt.lastFocus.focus(); } catch (e) { /* ignore */ } }
  }
  findSt.lastFocus = null;
}

async function changeSec(level) {
  const it = state.item;
  if (!it || level === it.security_level) return;
  const needConfirm = (level === 'private' || level === 'confidential') && it.library_mode !== 'sensitive';
  const label = SEC[level];
  const go = async (confirm) => {
    try {
      const d = await api('/items/' + encodeURIComponent(it.id) + '/security', { method: 'POST', body: JSON.stringify({ level, confirm: !!confirm }) });
      state.item = d.item; renderDetail(); await loadItems(); await loadLibs();
      const moved = d.item.library_name && it.library_name && d.item.library_name !== it.library_name;
      toast(`密级已改为「${label}」${moved ? '，已移入「' + d.item.library_name + '」' : ''}${d.item.protected && !it.protected ? '，并自动加入受保护白名单' : ''}`);
    } catch (e) { toast(e.message); }
  };
  if (needConfirm) {
    const autoProt = level === 'confidential' ? '；机密级还会自动加入受保护白名单' : '';
    confirmBox('确认提高保密级别', `改为「${label}」后，该条目会自动移入敏感资料库（禁止导出与出网）${autoProt}。确认继续？`, `确认改为${label}`, () => go(true));
  } else {
    await go(false);
  }
}

async function exportItem() {
  const it = state.item;
  if (!it) return;
  try {
    const d = await api('/items/' + encodeURIComponent(it.id) + '/export?format=md');
    const blob = new Blob([d.content], { type: 'text/markdown;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = d.filename;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
    toast(`已导出：${d.filename}（${d.size} B，已写软件日志）`);
  } catch (e) { toast(e.message); }
}

async function exportNoteHtml() {
  const it = state.item;
  if (!it) return;
  try {
    const d = await api('/items/' + encodeURIComponent(it.id) + '/note?format=html');
    const blob = new Blob([d.content], { type: 'text/html;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = d.filename;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
    toast(`已导出图文笔记：${d.filename}（${d.size} B，内嵌图片 ${d.images.embedded} 张）`);
  } catch (e) { toast(e.message); }
}

/* ---------- 文本入库（M6：剪贴板摘录 / AI 问答结果） ---------- */
function openNoteModal(kindDefault) {
  const k = kindDefault === 'ai' ? 'ai' : 'clipboard';
  modal(`<h2>文本入库 <span class="muted" style="margin-left:0">剪贴板摘录 / AI 问答结果</span></h2>
    <div class="field"><label class="lb">来源类型</label>
      <label class="chk"><input type="radio" name="ntKind" value="clipboard" ${k === 'clipboard' ? 'checked' : ''}> 剪贴板摘录（source.kind = clipboard）</label>
      <label class="chk"><input type="radio" name="ntKind" value="ai" ${k === 'ai' ? 'checked' : ''}> AI 问答结果（source.kind = ai）</label></div>
    <div class="field"><label class="lb" for="ntText">正文（必填，支持 Markdown）</label><textarea id="ntText" rows="10" maxlength="500000" placeholder="粘贴剪贴板文本，或粘贴 AI 回答…"></textarea></div>
    <div class="grid2">
      <div class="field"><label class="lb" for="ntTitle">标题（留空自动取首行）</label><input id="ntTitle" maxlength="120"></div>
      <div class="field"><label class="lb" for="ntTags">标签（逗号分隔，留空用默认）</label><input id="ntTags" maxlength="200"></div>
    </div>
    <div class="grid2">
      <div class="field"><label class="lb" for="ntCat">分类（留空用默认）</label><input id="ntCat" maxlength="40" placeholder="AI 问答 / 阅读剪藏"></div>
      <div class="field"><label class="lb" for="ntTopic">主题（留空用默认）</label><input id="ntTopic" maxlength="40" placeholder="AI 问答 / 剪贴板"></div>
    </div>
    <div class="field"><label class="chk"><input type="checkbox" id="ntSplit"> 按二级标题（##）拆分为章节元素</label></div>
    <div class="field"><label class="lb" for="ntSec">保密级别</label>
      <select id="ntSec"><option value="public">公开（默认）</option><option value="internal">内部</option><option value="private">私密（自动归入敏感库）</option></select></div>
    <div class="hint">入库后生成条目（类型 note），原文另存于条目 <code>扩展/</code>（AI问答原文.txt / 剪贴板原文.txt）；日志记录 note_capture_start / note_capture_done。</div>
    <div class="foot"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="ntSave" type="button">入库</button></div>`);
  $('#ntSave').onclick = () => once($('#ntSave'), async () => {
    const checked = document.querySelector('input[name="ntKind"]:checked');
    const body = {
      text: $('#ntText').value || '',
      source_kind: checked ? checked.value : 'clipboard',
      title: ($('#ntTitle').value || '').trim(),
      category: ($('#ntCat').value || '').trim(),
      topic: ($('#ntTopic').value || '').trim(),
      tags: ($('#ntTags').value || '').split(/[,，、]+/).map(s => s.trim()).filter(Boolean),
      split_sections: $('#ntSplit').checked,
      security_level: $('#ntSec').value || 'public'
    };
    if (!body.text.trim()) { toast('正文不能为空'); return; }
    if (body.security_level === 'private' || body.security_level === 'confidential') body.confirm_sensitive = true;
    try {
      const d = await api('/capture/note', { method: 'POST', body: JSON.stringify(body) });
      closeModal();
      state.selected = null; state.item = null;
      await loadItems();
      toast(`已入库：${d.item.title}（${d.channel === 'ai' ? 'AI 问答' : '剪贴板'}，${d.capture.chars} 字${d.capture.elements ? '，' + d.capture.elements + ' 个元素' : ''}）`);
      await openItem(d.item.id);
    } catch (e) { toast(e.message); }
  });
}

/* ---------- 白名单（受软件保护） ---------- */
function openWlModal() {
  const it = state.item;
  const prot = !!it.protected;
  modal(`<h2>${prot ? '重新确认保护标记' : '加入白名单（受软件保护）'}</h2>
    <div class="field"><div class="hint">条目：${esc(it.title)}</div></div>
    <div class="warn-box">加入白名单 = <b>受软件保护</b>：<b>禁止导出</b>；<b>不被外部 AI 引用与分析</b>（智能分析 / 总结页外部引擎都不引用）。需要对外分享或让 AI 分析时，请先移出白名单并重新选择保密级别。</div>
    <div class="field" style="margin-top:10px"><label class="lb" for="wlReason">备注（可选，≤100 字）</label><input type="text" id="wlReason" maxlength="100" placeholder="例：含报价，仅本机查阅"></div>
    <div class="hint">标记不升版本、不写快照、不改变密级；绑定当前内容指纹，正文或标题 / 标签 / 分类改动后需重新确认。</div>
    <div class="foot"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="wlSave" type="button">${prot ? '重新确认保护' : '加入白名单'}</button></div>`);
  $('#wlSave').onclick = () => once($('#wlSave'), async () => {
    try {
      const d = await api('/items/' + encodeURIComponent(it.id) + '/whitelist', { method: 'POST', body: JSON.stringify({ reason: $('#wlReason').value.trim() }) });
      closeModal(); state.item = d.item; renderDetail(); await loadItems(); toast('已加入白名单：受软件保护（禁止导出、不被外部 AI 引用）');
    } catch (e) { toast(e.message); }
  });
}
function openUnprotectModal() {
  const it = state.item;
  const curLvl = it.security_level || 'public';
  const locked = curLvl === 'confidential';
  modal(`<h2>移出白名单（解除保护）</h2>
    <div class="field"><div class="hint">条目：${esc(it.title)}</div></div>
    ${locked ? '<div class="warn-box">机密级条目不能直接移出白名单：请先把保密级别降为「私密」或更低，再移出保护。</div>' : ''}
    <div class="field"><label class="lb" for="upLevel">解除保护后的保密级别（默认「内部」）</label>
      <select id="upLevel" ${locked ? 'disabled' : ''}>
        <option value="internal" selected>内部（internal）→ 自动转出敏感库，回通用库</option>
        <option value="public">公开（public）→ 自动转出敏感库，回通用库</option>
        <option value="private">私密（private）→ 仍留在敏感库（禁止导出与出网）</option>
      </select></div>
    <div class="hint">移出白名单后：可导出、可被外部 AI 引用与分析（仍需通用库且开启总开关）。此操作不升版本，会写入条目日志与软件日志。</div>
    <div class="foot"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="upGo" type="button" ${locked ? 'disabled' : ''}>解除保护并移出</button></div>`);
  if (locked) return;
  $('#upGo').onclick = () => once($('#upGo'), async () => {
    const lvl = $('#upLevel').value;
    try {
      const d = await api('/items/' + encodeURIComponent(it.id) + '/whitelist?new_security_level=' + encodeURIComponent(lvl), { method: 'DELETE' });
      closeModal(); state.item = d.item; renderDetail(); await loadLibs(); await loadItems();
      toast(`已移出白名单并设为「${SEC[lvl]}」${lvl === 'private' ? '（仍在敏感库）' : ''}`);
    } catch (e) { toast(e.message); }
  });
}
async function runEgressCheck() {
  const it = state.item, out = $('#egressOut');
  out.innerHTML = '<div class="egress-result">正在本地判定…</div>';
  try {
    const r = await api('/egress/check', { method: 'POST', body: JSON.stringify({ library_id: it.library_id, item_ids: [it.id], purpose: 'ai_analysis' }) });
    const ok = r.allowed;
    let detail = '';
    if (!ok) {
      const map = {
        library_sensitive: '当前库是敏感库：禁止一切出站', outbound_disabled: '「出站网络请求」总开关未开启（设置里可开启）',
        protected_whitelist: '条目处于受软件保护（白名单）：不被外部 AI 引用与分析，也不得导出',
        protected_stale: '受保护状态已过期（内容变更）：仍视为受保护，需重新确认或移出白名单',
        protected_pending: '保护标记待复核（镜像 / 事件链异常）：仍视为受保护',
        item_not_found: '条目不存在', item_not_in_library: '条目不属于当前库', invalid_purpose: '用途非法'
      };
      const ir = (r.items && r.items[0]) || {};
      detail = map[ir.reason] || map[r.reason] || r.reason;
    } else {
      detail = '判定通过：通用库 + 未受保护 + 总开关开启 + 用途匹配（仅本地判定，没有发出任何数据）。';
    }
    out.innerHTML = `<div class="egress-result ${ok ? 'ok' : 'no'}"><b>${ok ? '允许进入出站候选（本地判定）' : '拒绝出站'}</b><br>${esc(detail)}<br><span class="muted" style="margin-left:0">决策：${esc(r.reason)} · 库策略：${esc(r.effective_mode)}（校验${r.policy_verified ? '通过' : '未通过'}）· 总开关：${r.outbound_enabled ? '开' : '关'} · 已写入软件日志</span></div>`;
  } catch (e) { out.innerHTML = `<div class="egress-result no">${esc(e.message)}</div>`; }
}

/* ---------- 合规校验报告渲染 ---------- */
function renderReport(rpt, compact) {
  if (!rpt) return '';
  const decTxt = { pass: '通过（无警告）', pass_with_warnings: '通过（带警告）', needs_refactor: '需自动重构', rejected: '拒绝入库（存在不可自动修复的阻断项）' }[rpt.decision] || rpt.decision;
  const s = rpt.summary;
  const cls = rpt.decision === 'pass' ? 'ok' : rpt.decision === 'pass_with_warnings' ? 'warn' : 'bad';
  const rows = (rpt.items || []).map(x => {
    const lv = x.level === 'fail' ? 'fail' : x.level === 'warn' ? 'warn' : 'pass';
    if (compact && lv === 'pass') return '';
    return `<div class="cmp-row ${lv}"><code>${esc(x.rule_id)}</code><span class="nm">${esc(x.rule_name)}</span><span class="lv">${lv === 'fail' ? '阻断' : lv === 'warn' ? '警告' : '通过'}</span>${lv !== 'pass' ? `<div class="msg">${esc(x.message)}${x.evidence ? ' · 证据：' + esc(x.evidence) : ''}${x.fixable ? ' <i>（可自动修复：' + esc(x.fix || '') + '）</i>' : ''}</div>` : ''}</div>`;
  }).join('');
  return `<div class="cmp-report">
    <div class="cmp-head"><span class="cmp-dec ${cls}">${esc(decTxt)}</span><span class="muted">${esc(rpt.ruleset)} · 共 ${s.total} 条：通过 ${s.pass} / 警告 ${s.warn} / 阻断 ${s.fail}（可自动修 ${s.auto_fixable}，需人工 ${s.manual}）</span></div>
    <div class="cmp-list">${rows || '<div class="muted" style="margin:6px 0">全部 16 条规则通过。</div>'}</div>
  </div>`;
}

/* ---------- 新建（合规校验 → 重构复检 → 预览 → 入库） ---------- */
function openNewModal() {
  modal(`<h2>新建条目 <span class="muted" style="margin-left:0">16 项合规校验 → 可自动重构 → 预览确认 → 入库</span></h2>
    <div class="field"><label class="lb" for="fTitle">标题（必填）</label><input type="text" id="fTitle" maxlength="120"></div>
    <div class="grid2">
      <div class="field"><label class="lb" for="fCat">类别（留空进 00_收件箱）</label><input type="text" id="fCat" placeholder="如 设计规范"></div>
      <div class="field"><label class="lb" for="fTopic">主题（必填，决策 45-B）</label><input type="text" id="fTopic" placeholder="如 精修验收"></div>
    </div>
    <div class="grid2">
      <div class="field"><label class="lb" for="fTags">标签（逗号分隔）</label><input type="text" id="fTags" placeholder="精修, SOP"></div>
      <div class="field"><label class="lb" for="fSec">保密级别</label><select id="fSec">${Object.keys(SEC).map(k => `<option value="${k}" ${k === 'public' ? 'selected' : ''}>${SEC[k]}</option>`).join('')}</select></div>
    </div>
    <div class="field"><label class="lb" for="fBody">正文（Markdown，≥40 字）</label><textarea id="fBody" placeholder="## 一、适用范围&#10;…"></textarea></div>
    <div id="cmpBox"></div>
    <div class="foot">
      <button class="btn" type="button" data-close>取消</button>
      <button class="btn" id="fRefactor" type="button" style="display:none">自动重构并复检</button>
      <button class="btn primary" id="fCheck" type="button">合规校验并预览</button>
    </div>`);
  let draft = null, report = null, lastCheckKey = '';
  const collect = () => ({ library_id: state.curLib, title: $('#fTitle').value.trim(), category: $('#fCat').value.trim(), topic: $('#fTopic').value.trim(),
    tags: $('#fTags').value, body: $('#fBody').value, security_level: $('#fSec').value });
  const showReport = () => {
    $('#cmpBox').innerHTML = renderReport(report, false);
    const needRef = report && report.summary && report.summary.auto_fixable > 0 && (report.summary.fail > 0 || report.summary.warn > 0);
    $('#fRefactor').style.display = needRef ? '' : 'none';
    const go = $('#fGo');
    if (go) go.disabled = !report || report.decision === 'rejected';
  };
  const ensureBox = () => {
    if ($('#fGo')) return;
    const foot = $('.modal .foot');
    const btn = document.createElement('button');
    btn.className = 'btn primary'; btn.id = 'fGo'; btn.type = 'button'; btn.textContent = '确认入库'; btn.disabled = true;
    foot.appendChild(btn);
    btn.onclick = () => once(btn, async () => {
      if (!report || report.decision === 'rejected') { toast('存在不可自动修复的阻断项，无法入库'); return; }
      const d0 = { ...collect(), ...(draft && draft.summary ? { summary: draft.summary } : {}) };
      if (report.decision === 'needs_refactor') { toast('仍有可自动修复的阻断项：请先点「自动重构并复检」'); return; }
      const send = async (confirm) => {
        try {
          const body = { ...d0, confirm_sensitive: !!confirm, compliance_report: report };
          const r = await api('/items', { method: 'POST', body: JSON.stringify(body) });
          closeModal(); await loadItems(); await loadLibs(); await openItem(r.item.id);
          toast(`已创建 v1（${SEC[r.item.security_level]}）${r.item.library_name !== (state.libs.find(l => l.library_id === state.curLib) || {}).name ? '，已移入「' + r.item.library_name + '」' : ''}`);
        } catch (e) { toast(e.message); }
      };
      if ((d0.security_level === 'private' || d0.security_level === 'confidential')) {
        const cur = state.libs.find(l => l.library_id === state.curLib) || {};
        const extra = d0.security_level === 'confidential' ? '；机密级会自动加入受保护白名单' : '';
        if (cur.mode !== 'sensitive') {
          confirmBox('确认归入敏感资料库', `「${SEC[d0.security_level]}」条目会自动归入敏感资料库（禁止导出与出网）${extra}。确认入库？`, '确认入库', () => send(true));
          return;
        }
      }
      await send(false);
    });
  };
  const doCheck = async () => {
    const d = collect();
    if (!d.title && !d.body.trim()) { toast('请先填写标题与正文'); return; }
    const r = await api('/compliance/check', { method: 'POST', body: JSON.stringify(d) });
    report = r.report; draft = d; lastCheckKey = JSON.stringify(d);
    ensureBox(); showReport();
  };
  $('#fCheck').onclick = () => once($('#fCheck'), async () => {
    try { await doCheck(); toast('合规校验完成：' + ({ pass: '通过', pass_with_warnings: '通过（带警告）', needs_refactor: '需重构', rejected: '被拒绝' }[report.decision] || '')); }
    catch (e) { toast(e.message); }
  });
  $('#fRefactor').onclick = () => once($('#fRefactor'), async () => {
    try {
      const d = collect();
      const r = await api('/compliance/refactor', { method: 'POST', body: JSON.stringify(d) });
      const nd = r.draft;
      $('#fTitle').value = nd.title || ''; $('#fBody').value = nd.body || '';
      $('#fTags').value = Array.isArray(nd.tags) ? nd.tags.join(', ') : (nd.tags || '');
      $('#fCat').value = nd.category || ''; $('#fTopic').value = nd.topic || ''; $('#fSec').value = nd.security_level || 'public';
      if (nd.summary) draft = { ...collect(), summary: nd.summary };
      else draft = collect();
      report = r.report;
      showReport();
      toast(`已自动重构 ${r.changes.length} 项并复检：${({ pass: '通过', pass_with_warnings: '通过（带警告）', needs_refactor: '仍需重构', rejected: '拒绝入库' }[report.decision] || '')}`);
    } catch (e) { toast(e.message); }
  });
}

/* ---------- 编辑 ---------- */
function openEditModal() {
  const it = state.item;
  if (!it) return;
  if (it.locked) { toast('条目已锁定：请先解锁后再编辑'); return; }
  modal(`<h2>编辑条目 <span class="muted" style="margin-left:0">当前 v${esc(it.version)}</span></h2>
    <div class="field"><label class="lb" for="fTitle">标题</label><input type="text" id="fTitle" value="${esc(it.title)}" maxlength="120"></div>
    <div class="field"><label class="lb" for="fCat">类别</label><input type="text" id="fCat" value="${esc(it.category)}"></div>
    <div class="field"><label class="lb" for="fTopic">主题</label><input type="text" id="fTopic" value="${esc(it.topic)}"></div>
    <div class="field"><label class="lb" for="fTags">标签（逗号分隔）</label><input type="text" id="fTags" value="${esc((it.tags || []).join(', '))}"></div>
    <div class="field"><label class="lb" for="fBody">正文</label><textarea id="fBody">${esc(it.body)}</textarea></div>
    <div class="hint">保存会升版本、写快照；若条目正处于受保护白名单，内容变更会让保护标记变为「已过期」（仍视为受保护，需重新确认或移出）。</div>
    <div class="foot"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="fSave" type="button">保存新版本</button></div>`);
  $('#fSave').onclick = () => once($('#fSave'), async () => {
    try {
      const d = await api('/items/' + encodeURIComponent(it.id), { method: 'PATCH', body: JSON.stringify({ title: $('#fTitle').value.trim(), category: $('#fCat').value.trim(), topic: $('#fTopic').value.trim(), tags: $('#fTags').value, body: $('#fBody').value, expected_version: it.version }) });
      closeModal(); state.item = d.item; renderDetail(); await loadItems(); await loadLibs(); toast(`已保存为 v${d.item.version}`);
    } catch (e) { toast(e.message); }
  });
}

/* ---------- 导入网页 / 文档（M3：多类型抓取 · 去重提示 · 图片本地化 · 章节拆分 · 批量队列） ---------- */
function openImportModal() {
  const cur = state.libs.find(l => l.library_id === state.curLib) || {};
  const sensitive = cur.mode === 'sensitive';
  const outbound = !!(state.settings && state.settings.outbound_enabled);
  const gate = sensitive
    ? '<div class="warn-box">当前是敏感库：禁止任何出网抓取，请先切换到通用库再导入（本地新建 / 粘贴文本不受影响）。</div>'
    : (outbound ? '' : '<div class="warn-box" id="impGate">「出站网络请求」总开关当前为关闭状态。请先单独开启总开关（点右侧按钮只开启开关，不会自动开始抓取；开启后才会访问外部地址，可随时在设置里关闭；敏感库始终禁止出站）。<button class="btn small" id="impGateOn" type="button">开启出站网络请求</button></div>');
  modal(`<h2>导入网页 / 文档 <span class="muted" style="margin-left:0">先嗅探页面结构 → 确认采集范围 → 抓取入库</span></h2>
    <div class="hint" style="margin:0 0 8px">不抓网页？<button class="link-mini" type="button" id="impNew">新建空白条目</button> · <button class="link-mini" type="button" id="impNewFile">新建知识文档（正文里可插入文档 / 表格 / 画图 / 数据表 / PPT 办公块）</button> · <button class="link-mini" type="button" id="impNote">文本入库（剪贴板摘录 / AI 问答结果）</button></div>
    <div class="field"><label class="lb" for="impUrls">链接（一行一条，最多 30 条；多行按批量队列顺序抓取）</label>
      <textarea id="impUrls" class="imp-urls" placeholder="https://…&#10;https://…/report.pdf" spellcheck="false"></textarea></div>
    <div class="sniff-bar">
      <button class="btn small" id="impSniff" type="button" ${sensitive ? 'disabled' : ''}>嗅探页面结构</button>
      <span class="muted">采集前预览：识别页面类型与内容模块，逐项勾选要抓取的部分（含内嵌 PDF / Markdown 内容块），并可把勾选结果记成该站点的规则（不写入知识库；仅支持单个链接）</span>
    </div>
    <div class="grid2">
      <div class="field"><label class="lb" for="impCat">类别</label><input type="text" id="impCat" value="阅读剪藏" maxlength="20"></div>
      <div class="field"><label class="lb" for="impTopic">主题（留空用站点名）</label><input type="text" id="impTopic" value="" placeholder="留空则用站点名" maxlength="24"></div>
    </div>
    <div class="field"><label class="lb" for="impTags">标签（逗号分隔，可选）</label><input type="text" id="impTags" placeholder="网页剪藏, 待整理"></div>
    <div class="imp-opts" id="impOpts">
      <label class="chk"><input type="checkbox" id="impLocalize" checked> 正文图片 / 视频本地化到 <code>附件/assets/</code></label>
      <label class="chk"><input type="checkbox" id="impSplit"> 混合内容按 <code>##</code> 章节拆为元素</label>
    </div>
    <div class="hint">只访问你提交的地址，不递归跟链、不登录、不绕过付费墙，遵守 robots.txt；同 URL 已入库时会提示是否仍要新建；单页最多本地化 200 张图片、8 个视频 / 音频，失败保留原链接、不阻断入库；图片 / 拆分选项仅对 HTML 网页生效。抓取与入库全程记入软件日志。新条目默认为「公开」密级（抓取内容不做合规重构）。</div>
    ${gate}
    <div class="imp-msg" id="impMsg"></div>
    <div id="sniffBox" class="sniff-box" hidden></div>
    <div id="impResult"></div>
    <div class="foot">
      <span class="imp-foot-note" id="impFootNote" hidden>「仅本次跳过」按勾选抓取但不写入规则库；右上角 × / 取消则不抓取、不存规则</span>
      <button class="btn" type="button" data-close>取消</button>
      <button class="btn" id="impGo" type="button" ${sensitive ? 'disabled' : ''}>${sensitive ? '敏感库禁止抓取' : '抓取并入库'}</button>
      <button class="btn primary" id="impRuleGo" type="button" hidden ${sensitive ? 'disabled' : ''}>✓ 录入规则库并抓取</button>
    </div>`, 'imp-modal');
  if ($('#impNew')) $('#impNew').onclick = () => { closeModal(); openNewModal(); };
  if ($('#impNewFile')) $('#impNewFile').onclick = () => { closeModal(); openNewDocModal(); };
  if ($('#impNote')) $('#impNote').onclick = () => { closeModal(); openNoteModal(); };
  const urlInput = $('#impUrls'); if (urlInput) urlInput.focus();
  const readUrls = () => ($('#impUrls').value || '').split(/[\r\n]+/).map(s => s.trim()).filter(Boolean);
  const collectOpts = () => ({
    library_id: state.curLib,
    category: ($('#impCat').value || '').trim(),
    topic: ($('#impTopic').value || '').trim(),
    tags: ($('#impTags').value || '').trim(),
    localize_images: $('#snLocalize') ? $('#snLocalize').checked : $('#impLocalize').checked,
    split_sections: $('#snSplit') ? $('#snSplit').checked : $('#impSplit').checked
  });
  /* ---------- 页面结构嗅探（采集前置环节：只读探测 → 结构预览 → 确认采集范围） ---------- */
  let sniffRes = null;
  let goDefaultLabel = (sensitive ? '敏感库禁止抓取' : '抓取并入库');
  const resetSniff = () => {
    sniffRes = null;
    const box = $('#sniffBox'); if (box) { box.hidden = true; box.innerHTML = ''; }
    const op = $('#impOpts'); if (op) op.hidden = false;
    const go = $('#impGo'); if (go) { go.textContent = goDefaultLabel; go.title = ''; go.classList.add('primary'); }
    const rg = $('#impRuleGo'); if (rg) rg.hidden = true;
    const fn = $('#impFootNote'); if (fn) fn.hidden = true;
  };
  const renderSniff = (d) => {
    const pt = d.page_type || {}, ly = d.layout || {}, mt = d.materials || {}, cap = d.capture || {}, nav = d.navigation || {};
    const tx = mt.text || {}, im = mt.images || {}, md = mt.media || {}, lk = mt.links || {}, fm = mt.forms || {}, scn = mt.scripts || {};
    const counts = nav.counts || {};
    const reasons = (pt.reasons || []).map(r => esc(r)).join('；');
    const mods = d.modules || {};
    const items = (mods.items || []).slice();
    const byId = {}; items.forEach(it => { byId[it.id] = it; });
    const rule = d.rule || {};
    const sug = cap.suggested || {};
    const byKey = {}; (cap.scope || []).forEach(s => { byKey[s.key] = s; });
    const warns = ((d.duplicate && d.duplicate.exists) ? `<div class="sniff-warn info">该链接已在知识库中：${(d.duplicate.items || []).map(i => '「' + esc(i.title) + '」').join('、')}；仍可采集，抓取时会提示是否新建重复条目。</div>` : '')
      + (cap.warnings || []).map(w => `<div class="sniff-warn ${w.level === 'warn' ? 'warn' : 'info'}">${esc(w.message)}</div>`).join('');
    const chips = [
      ['文字', `${tx.chars || 0} 字`], ['段落', tx.paragraphs || 0], ['小标题', tx.headings || 0],
      ['图片', `${im.total || 0}（正文 ${im.in_main || 0}）`], ['视频/嵌入', (md.video || 0) + (md.video_embeds || 0)],
      ['链接', `${lk.total || 0}（外链 ${lk.external || 0}）`], ['附件', lk.attachment_count || 0],
      ['表单', fm.count || 0], ['脚本', scn.count || 0]
    ].map(x => `<span class="sniff-chip"><b>${esc(x[0])}</b>${esc(String(x[1]))}</span>`).join('');
    const keptN = items.filter(x => x.keep).length;
    const ruleLine = rule.matched
      ? `<div class="sniff-warn info" id="snRuleHint">已命中站点规则 <b>《${esc(rule.name || '')}》</b>（${esc(rule.site || mods.site || '')} · 结构 ${esc(mods.structure_key || '')}${rule.updated_at ? ' · 更新于 ' + esc(fmtTime(rule.updated_at) || rule.updated_at) : ''}），已自动套用其勾选结果；可继续调整，再点「✓ 录入规则库并抓取」会覆盖更新该规则。</div>`
      : `<div class="sniff-warn info" id="snRuleHint">尚未录入该站点的采集规则：点「仅本次跳过」按当前勾选抓取但不保存；点「✓ 录入规则库并抓取」会把本次勾选保存为「${esc(mods.site_label || mods.site || d.url_host || '该站点')} · 结构 ${esc(mods.structure_key || '—')}」的规则，下次同结构页面自动套用。</div>`;
    const modRow = it => {
      const att = it.attachment || null;
      const attTag = att ? `<span class="sniff-att" title="${esc(att.url || '')}">内嵌 ${esc(att.label || att.ext || '附件')}</span>` : '';
      return `<div class="v5st-reg ${it.keep ? 'is-use' : 'is-drop'}" data-mid="${esc(it.id)}" data-keep="${it.keep ? '1' : '0'}" title="点击卡片或左侧按钮：在「采用」与「排除」之间切换">
        <button type="button" class="v5reg-tog ${it.keep ? 'is-use' : ''}" data-mid="${esc(it.id)}" aria-pressed="${it.keep ? 'true' : 'false'}" title="${it.keep ? '当前：采用（点击改为排除）' : '当前：排除（点击改为采用）'}">${it.keep ? '采用' : '排除'}</button>
        <div class="v5st-reg-tx"><b>${esc(it.title)}${attTag}</b><span title="${esc(it.reason || '')}">${esc(it.summary || it.reason || '')}</span></div>
        <code title="页面内定位选择器 · ${esc(it.kind_label || it.kind)}">${esc(it.selector || '')}</code>
      </div>`;
    };
    const regsHtml = items.map(modRow).join('');
    const modHtml = `<div class="sniff-sec">检测到新页面结构 <span class="muted">${mods.structure_key ? '结构指纹 ' + esc(mods.structure_key) + ' · ' : ''}可逐项调整采用 / 排除</span></div>
      ${ruleLine}
      <div class="v5st-callout"><svg class="ic"><use href="#i-shield"></use></svg><span>已对这个页面做<b>结构分析</b>：页面全部 <b>${items.length}</b> 个区域都列在下方（含导航 / 栏目 / 广告 / 互动回复等），其中 <b id="stCountUse">${keptN}</b> 个当前采用、<b id="stCountDrop">${items.length - keptN}</b> 个当前排除。点卡片或「采用 / 排除」按钮即可切换；录入规则后，同结构页面会自动套用。</span></div>
      <div class="v5st-head"><b>结构分析结果 · 点击卡片或按钮切换采用 / 排除</b>
        <div class="v5st-counts"><span class="is-use">采用 <b id="stCountUse2">${keptN}</b></span><span class="is-drop">排除 <b id="stCountDrop2">${items.length - keptN}</b></span></div>
      </div>
      <div class="sniff-modbar">
        <span class="sniff-modstat" id="snStats">已采用 <b>${keptN}</b> / 排除 <b>${items.length - keptN}</b>（共 ${items.length} 个模块）</span>
        <button class="btn small" type="button" id="snAll">全选</button>
        <button class="btn small" type="button" id="snDef">恢复默认</button>
      </div>
      <div class="v5st-regs sniff-mods" id="snMods">${regsHtml || '<div class="muted" style="margin:2px 0">未识别到可勾选的区域（旧版嗅探记录），将按整页正文抓取</div>'}</div>
      <div class="sniff-sec" style="margin-top:10px">附加选项 <span class="muted">对本次按模块抓取生效</span></div>
      <div class="sniff-scope sniff-extra">
        <label class="chk"><input type="checkbox" id="snLocalize" ${sug.localize_images ? 'checked' : ''} ${(byKey.images || {}).available ? '' : 'disabled'}>
          <span class="sc-txt"><span>将所勾选模块里的图片 / 视频本地化到 <code>附件/assets/</code></span><span class="sc-detail">${esc((byKey.images || {}).detail || '单页最多本地化 200 张图片，失败保留原链接')}</span></span></label>
        <label class="chk"><input type="checkbox" id="snSplit" ${sug.split_sections ? 'checked' : ''} ${(byKey.sections || {}).available ? '' : 'disabled'}>
          <span class="sc-txt"><span>按 <code>##</code> 章节拆为独立元素</span><span class="sc-detail">${esc((byKey.sections || {}).detail || '按 Markdown 二级标题拆分入库')}</span></span></label>
      </div>
      <div class="sniff-rname">
        <label class="lb" for="snRuleName">规则命名（写入站点规则库时使用）</label>
        <input type="text" id="snRuleName" maxlength="80" value="${esc(mods.suggested_name || ((mods.site_label || d.url_host || '网页') + '-页面内容提取'))}" autocomplete="off">
        <div class="hint">命名规则：[网站名]-[提取模块]，如「站点名-图文正文提取」；留空则由系统按本次勾选自动命名。</div>
      </div>`;
    const blocks = (d.blocks || []).map(b => `<div class="sniff-brow"><span class="sniff-bid">${esc(b.id)}</span><span class="sniff-k">${esc(b.kind_label)}</span><span class="sniff-btxt">${esc(b.preview || '—')}</span>${(b.count || 1) > 1 ? `<span class="sniff-bcnt">×${esc(b.count)}</span>` : ''}</div>`).join('')
      || '<div class="muted" style="margin:4px 0">未解析到内容区块</div>';
    const navRows = (nav.groups || []).map(g => `<div class="sniff-navrow"><span class="sniff-navlab">${esc(g.label)}（${(g.items || []).length}）</span><span class="sniff-navitems">${(g.items || []).map(i => esc(i.text) + (i.external ? ' ↗' : '')).join(' · ')}</span></div>`).join('')
      || '<div class="muted" style="margin:4px 0">未识别到顶部 / 页脚导航链接</div>';
    const regions = (ly.regions || []).map(r => `<span class="sniff-region">${esc(r.summary)}</span>`).join('');
    return `<div class="sniff-head">
        <div class="sniff-title"><b>${esc(d.title || '未命名页面')}</b><span class="muted">${esc(d.url_host || '')}</span></div>
        <div class="sniff-badges"><span class="sniff-badge strong">${esc(pt.label || '网页')}</span><span class="sniff-badge">置信度 ${Math.round((pt.confidence || 0) * 100)}%</span><span class="sniff-badge">${esc(ly.label || '')}</span><span class="sniff-badge">HTTP ${esc(d.http_status)} · ${esc(d.bytes)} B · ${esc(d.fetch_ms)} ms</span></div>
        ${reasons ? `<div class="hint">判定依据：${reasons}</div>` : ''}
      </div>
      ${warns}
      ${modHtml}
      <details class="sniff-tech">
        <summary>技术详情 · 页面判定 / 内容区块 / 导航结构 / 结构预览图</summary>
        ${regions ? `<div class="sniff-regions">${regions}</div>` : ''}
        <div class="sniff-chips">${chips}</div>
        <div class="sniff-cols">
          <div>
            <div class="sniff-sec">主要内容区块 <span class="muted">${(d.blocks || []).length} 块${d.blocks_truncated ? '（已截断）' : ''}</span></div>
            <div class="sniff-blocks">${blocks}</div>
            <div class="sniff-sec">结构预览图 <span class="muted">示意线框图 · 由嗅探结果生成${(d.preview && d.preview.truncated) ? ' · 已截断（仅画前 12 块）' : ''}</span></div>
            <div class="sniff-preview">${(d.preview && d.preview.svg) || '<div class="muted">无预览图</div>'}</div>
          </div>
          <div>
            <div class="sniff-sec">导航结构 <span class="muted">共 ${counts.links_total || 0} 链接 · 内部 ${counts.internal || 0} / 外部 ${counts.external || 0}</span></div>
            <div class="sniff-nav">${navRows}</div>
            <div class="hint">嗅探编号 ${esc(d.sniff_id)}：抓取时写入 <code>扩展/抓取信息.json</code>，便于追溯与复用；勾选结果可按站点记入规则库（<code>设置/嗅探规则库.json</code>）。</div>
          </div>
        </div>
      </details>`;
  };
  const suggestName = (keptItems) => {
    const mods = (sniffRes && sniffRes.modules) || {};
    const site = (mods.site_label || mods.site || '网页').trim().slice(0, 40);
    const kinds = new Set((keptItems || []).map(x => x.kind));
    let theme = '页面内容';
    if (keptItems && keptItems.length) {
      const hasText = ['heading', 'text', 'list', 'cards', 'table', 'quote', 'code', 'md'].some(k => kinds.has(k));
      const hasImg = kinds.has('image') || kinds.has('gallery');
      const hasVideo = kinds.has('video');
      if (hasText && (hasImg || hasVideo)) theme = '图文正文';
      else if (hasText) theme = '正文';
      else if (hasImg) theme = '图片';
      else if (hasVideo) theme = '视频';
      else if (kinds.has('pdf')) theme = 'PDF';
      else if (kinds.has('md')) theme = 'Markdown';
      else if (kinds.has('file')) theme = '附件';
    }
    return `${site}-${theme}提取`.slice(0, 80);
  };
  const syncModUI = () => {
    if (!sniffRes) return;
    const items = ((sniffRes.modules || {}).items || []);
    const kept = items.filter(x => x.keep);
    const keptN = kept.length, total = items.length;
    const st = $('#snStats'); if (st) st.innerHTML = `已采用 <b>${keptN}</b> / 排除 <b>${total - keptN}</b>（共 ${total} 个模块）`;
    ['#stCountUse', '#stCountUse2'].forEach(s => { const el = $(s); if (el) el.textContent = keptN; });
    ['#stCountDrop', '#stCountDrop2'].forEach(s => { const el = $(s); if (el) el.textContent = total - keptN; });
    const box = $('#sniffBox');
    if (box) box.querySelectorAll('.v5st-reg').forEach(el => {
      const mid = el.getAttribute('data-mid');
      const it = items.find(x => String(x.id) === String(mid));
      const on = !!(it && it.keep);
      el.classList.toggle('is-use', on); el.classList.toggle('is-drop', !on);
      el.setAttribute('data-keep', on ? '1' : '0');
      const btn = el.querySelector('.v5reg-tog');
      if (btn) {
        btn.classList.toggle('is-use', on);
        btn.textContent = on ? '采用' : '排除';
        btn.setAttribute('aria-pressed', on ? 'true' : 'false');
        btn.title = on ? '当前：采用（点击改为排除）' : '当前：排除（点击改为采用）';
      }
    });
    const ni = $('#snRuleName');
    if (ni && !ni.dataset.touched) ni.value = suggestName(kept);
  };
  const bindSniffBox = () => {
    const box = $('#sniffBox'); if (!box) return;
    box.onclick = (ev) => {
      const t = ev.target;
      const btn = t && t.closest ? t.closest('.v5reg-tog') : null;
      const row = (!btn && t && t.closest) ? t.closest('.v5st-reg') : null;
      const hit = btn || row;
      if (!hit || !box.contains(hit)) return;
      if (!btn && t.closest && t.closest('code')) return; /* 点选择器代码不切换，方便复制 */
      const mid = hit.getAttribute('data-mid');
      const items = ((sniffRes && sniffRes.modules) || {}).items || [];
      const it = items.find(x => String(x.id) === String(mid)); if (!it) return;
      it.keep = !it.keep;
      syncModUI();
    };
    box.oninput = (ev) => {
      const t = ev.target;
      if (t && t.id === 'snRuleName') t.dataset.touched = '1';
    };
    const ids = () => ((sniffRes && sniffRes.modules) || {}).items || [];
    const all = $('#snAll', box), def = $('#snDef', box);
    if (all) all.onclick = () => {
      ids().forEach(x => { x.keep = true; });
      syncModUI();
    };
    if (def) def.onclick = () => {
      ids().forEach(x => { x.keep = !!x.default_keep; });
      syncModUI();
    };
  };
  if (urlInput) urlInput.oninput = () => { if (sniffRes) { resetSniff(); const m = $('#impMsg'); if (m) { m.textContent = '链接已变更，请重新嗅探页面结构（或直接抓取）'; m.className = 'imp-msg'; } } };
  $('#impSniff').onclick = () => once($('#impSniff'), async () => {
    const urls = readUrls();
    const msg = $('#impMsg');
    if (!urls.length) { msg.className = 'imp-msg err'; msg.textContent = '请先填写一个链接，再嗅探页面结构'; if (urlInput) urlInput.focus(); return; }
    if (urls.length > 1) { msg.className = 'imp-msg err'; msg.textContent = '结构嗅探一次只支持 1 个链接；多条链接将按批量队列直接抓取'; return; }
    if (sensitive) { msg.className = 'imp-msg err'; msg.textContent = '当前是敏感库：禁止出网，无法嗅探外部页面'; return; }
    try {
      resetSniff();
      if (!(await ensureOutbound(msg))) return;
      msg.className = 'imp-msg'; msg.textContent = '正在嗅探页面结构（最长约 20 秒；不写入知识库）…';
      const d = await api('/sniff', { method: 'POST', timeout: 45000, body: JSON.stringify({ url: urls[0], library_id: state.curLib }) });
      sniffRes = d;
      $('#sniffBox').innerHTML = renderSniff(d);
      $('#sniffBox').hidden = false;
      $('#impOpts').hidden = true;
      bindSniffBox();
      const go = $('#impGo'); if (go && !sensitive) { go.textContent = '仅本次跳过'; go.title = '按当前勾选抓取，不写入规则库'; go.classList.remove('primary'); }
      const rg = $('#impRuleGo'); if (rg) rg.hidden = false;
      const fn = $('#impFootNote'); if (fn) fn.hidden = false;
      const n = ((d.modules || {}).items || []).length;
      const k = ((d.modules || {}).items || []).filter(x => x.keep).length;
      msg.className = 'imp-msg';
      msg.textContent = `嗅探完成：${(d.page_type || {}).label || '网页'} · 识别 ${n} 个模块（默认采用 ${k} 个）${(d.rule && d.rule.matched) ? ' · 已套用规则《' + (d.rule.name || '') + '》' : ''}，请逐项确认勾选后抓取`;
    } catch (e) {
      resetSniff();
      msg.className = 'imp-msg err';
      msg.textContent = '嗅探失败：' + (e.message || '未知错误');
      toast('嗅探失败：' + (e.message || '未知错误'));
    }
  });
  /* R2（v0.9.0）：总开关只由用户显式点「开启出站网络请求」单独开启，不在嗅探 / 抓取时隐式开启 */
  const gateBtn = $('#impGateOn');
  if (gateBtn) gateBtn.onclick = () => once(gateBtn, async () => {
    try {
      const s = await api('/settings', { method: 'PATCH', body: JSON.stringify({ outbound_enabled: true }) });
      state.settings = Object.assign({}, state.settings, s.settings || {});
      const gt = $('#impGate'); if (gt) gt.hidden = true;
      const msg = $('#impMsg');
      if (msg) { msg.className = 'imp-msg'; msg.textContent = '已开启出站网络请求总开关（尚未开始抓取）；现在可以点「嗅探页面结构」或「抓取并入库」。'; }
      toast('已开启出站网络请求总开关（只开开关，不自动抓取）');
    } catch (e) { toast(e.message); }
  });
  const ensureOutbound = async (msg) => {
    if (state.settings && state.settings.outbound_enabled) return true;
    goDefaultLabel = sensitive ? '敏感库禁止抓取' : '抓取并入库';
    if (msg) { msg.className = 'imp-msg err'; msg.textContent = '出站网络请求总开关未开启：请先点上方提示框里的「开启出站网络请求」（只开启开关，不会自动开始抓取），再点本按钮。'; }
    const gt = $('#impGate'); if (gt) { try { gt.scrollIntoView({ block: 'nearest' }); } catch (e) { /* 忽略 */ } }
    return false;
  };
  const runCapture = async (alsoSaveRule) => {
    const urls = readUrls();
    const msg = $('#impMsg'), out = $('#impResult');
    if (!urls.length) { msg.className = 'imp-msg err'; msg.textContent = '请先填写至少一个链接'; $('#impUrls').focus(); return; }
    if (urls.length > 30) { msg.className = 'imp-msg err'; msg.textContent = '单次批量抓取最多 30 条链接'; return; }
    let moduleIds;
    if (sniffRes) {
      if (urls.length > 1) { msg.className = 'imp-msg err'; msg.textContent = '模块勾选只对单个链接生效；多条链接请清空后按批量队列抓取'; return; }
      const items = (sniffRes.modules || {}).items || [];
      moduleIds = items.filter(x => x.keep).map(x => x.id);
      if (!items.length) moduleIds = undefined;
      else if (!moduleIds.length) { msg.className = 'imp-msg err'; msg.textContent = '请至少勾选一个页面模块再抓取（可点「恢复默认」快速还原默认勾选）'; return; }
      if (alsoSaveRule) {
        msg.className = 'imp-msg'; msg.textContent = '正在录入站点规则库…';
        try {
          const ni = $('#snRuleName');
          const rname = ni ? ni.value.trim() : '';
          const sr = await api('/sniff/rules', { method: 'POST', timeout: 15000, body: JSON.stringify({ sniff_id: sniffRes.sniff_id, name: rname || undefined, adopted: moduleIds }) });
          sniffRes.rule = Object.assign({}, sniffRes.rule || {}, { matched: true, rule_id: sr.rule.rule_id, name: sr.rule.name, updated_at: sr.rule.updated_at });
          toast(sr.replaced ? `已更新站点规则库：${sr.rule.name}` : `已录入站点规则库：${sr.rule.name}`);
        } catch (e) {
          msg.className = 'imp-msg err';
          msg.textContent = '录入规则库失败：' + (e.message || '未知错误') + '（尚未开始抓取；可调整规则名/勾选重试，或点「仅本次跳过」直接抓取）';
          toast('录入规则库失败：' + (e.message || '未知错误'));
          return;
        }
      }
    }
    try {
      if (!(await ensureOutbound(msg))) return;
      const opts = collectOpts();
      if (urls.length === 1) {
        msg.className = 'imp-msg'; msg.textContent = '正在抓取并抽取内容（最长约 15 秒；PDF / Office 文档最长约 30 秒），请稍候…';
        const send = (onDup) => api('/capture/web', { method: 'POST', timeout: 60000, body: JSON.stringify({ ...opts, url: urls[0], on_duplicate: onDup, sniff_id: sniffRes ? sniffRes.sniff_id : undefined, module_ids: moduleIds }) });
        const d = await send('skip');
        if (d.status === 'skipped') {
          const ex = d.existing || {};
          const nDup = (d.duplicates || []).length;
          const extra = nDup > 1 ? `（全库共有 ${nDup} 条同链接记录，最近一条为「${ex.title || ex.id}」）` : `「${ex.title || ex.id}」`;
          msg.className = 'imp-msg'; msg.textContent = '';
          confirmBox('该链接已入库', `该链接已抓取过 ${extra}。是否仍要新建一条重复条目？`, '仍然新建', async () => {
            try {
              const d2 = await send('new');
              closeModal(); await loadSettings(); await loadLibs(); await loadItems(); await openItem(d2.item.id);
              toast(`已新建重复条目：${d2.item.title}`);
            } catch (e2) { toast(e2.message || '抓取失败'); }
          });
          return;
        }
        closeModal();
        await loadSettings(); await loadLibs(); await loadItems(); await openItem(d.item.id);
        const c = d.capture || {};
        const kindTxt = c.page_kind && c.page_kind !== 'html' ? `（${String(c.page_kind).toUpperCase()} 文档）` : `（正文 ${c.char_count || 0} 字）`;
        const elN = (d.elements || []).length, imgN = (d.images || {}).localized || 0, vidN = ((d.images || {}).media || {}).localized || 0;
        const modN = (((d.modules || {}).selected) || []).length;
        toast(`已抓取并入库：${d.item.title}${kindTxt}${modN ? ' · 按 ' + modN + ' 个模块抽取' : ''}${imgN ? ' · 图片本地化 ' + imgN + ' 张' : ''}${vidN ? ' · 视频/音频本地化 ' + vidN + ' 个' : ''}${elN ? ' · 拆为 ' + elN + ' 个元素' : ''}`);
        return;
      }
      msg.className = 'imp-msg'; msg.textContent = `正在按队列抓取 ${urls.length} 个链接（顺序执行，请稍候）…`;
      const d = await api('/capture/web/batch', { method: 'POST', timeout: 300000, body: JSON.stringify({ ...opts, urls }) });
      msg.className = 'imp-msg'; msg.textContent = `批量完成：共 ${d.total} 条（成功 ${d.created} / 跳过重复 ${d.skipped} / 失败 ${d.failed}）`;
      out.innerHTML = `<div class="imp-result">${(d.results || []).map(x => {
        const cls = x.status === 'created' ? 'ok' : x.status === 'skipped' ? 'warn' : 'bad';
        const tag = x.status === 'created' ? '成功' : x.status === 'skipped' ? '跳过' : '失败';
        const detail = x.status === 'failed' ? esc(x.error || x.code || '')
          : (x.status === 'skipped' ? '已存在：' + esc(x.title || x.item_id || '') : esc(x.title || '') + (x.chars ? `（${x.chars} 字）` : ''));
        return `<div class="imp-row"><span class="imp-tag ${cls}">${tag}</span><span class="imp-url">${esc(x.url)}</span><span class="imp-detail">${detail}</span></div>`;
      }).join('')}</div>`;
      await loadSettings(); await loadLibs(); await loadItems();
    } catch (e) {
      msg.className = 'imp-msg err'; msg.textContent = e.message || '抓取失败';
      toast(e.message || '抓取失败');
    }
  };
  $('#impGo').onclick = () => once($('#impGo'), () => runCapture(false));
  $('#impRuleGo').onclick = () => once($('#impRuleGo'), () => runCapture(true));
}

/* ---------- 智能分析（M4：候选筛选 → 确认卡 → 确认发送 → 台账） ---------- */
const AI_BLOCK = {
  ai_disabled: 'AI 智能分析未启用（设置 › AI 服务 中开启）',
  ai_not_configured: 'AI 服务配置不完整（接口地址 / 模型 / API Key）',
  outbound_disabled: '「出站网络请求」总开关未开启'
};
const AI_REASON = {
  library_sensitive: '敏感库禁止 AI 分析',
  protected_whitelist: '受保护（白名单）不被引用',
  security_sensitive: '私密 / 机密级不被引用',
  item_not_in_library: '不属于当前库'
};
const AI_PROVIDER = { deepseek: 'DeepSeek', openai_compatible: 'OpenAI 兼容接口', mock: '本地离线模拟（mock）' };
let aiState = null;

/* 分析项目 · 文件占位池（1:1 复刻原型 v5.0 _v5_aipool：6 格/行，满 6 个自动增行） */
const AIP_COLS = 6;
const AIP_EXT_KIND = {
  image: ['jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp', 'svg', 'heic', 'tif', 'tiff'],
  video: ['mp4', 'mov', 'webm', 'm4v', 'avi', 'mkv', 'wmv'],
  audio: ['mp3', 'wav', 'm4a', 'aac', 'flac', 'ogg', 'wma'],
  pdf: ['pdf'],
  word: ['doc', 'docx', 'rtf'],
  excel: ['xls', 'xlsx', 'csv'],
  ppt: ['ppt', 'pptx'],
  text: ['txt', 'md', 'markdown', 'json', 'html', 'htm']
};
const AIP_KIND_LB = { image: '图片', video: '视频', audio: '音频', pdf: 'PDF', word: 'Word', excel: 'Excel', ppt: 'PPT', text: '文本', other: '文件' };
const AIP_KIND_CLS = { image: 'k-img', video: 'k-video', audio: 'k-audio', pdf: 'k-pdf', word: 'k-word', excel: 'k-excel', ppt: 'k-ppt', text: 'k-text' };
const AIP_ACCEPT = '.jpg,.jpeg,.png,.webp,.gif,.bmp,.svg,.mp4,.mov,.webm,.m4v,.avi,.mkv,.mp3,.wav,.m4a,.aac,.flac,.ogg,.pdf,.doc,.docx,.rtf,.xls,.xlsx,.csv,.ppt,.pptx,.txt,.md,.markdown,.json,.html,.htm';

function aipKindOf(ext) {
  ext = String(ext || '').toLowerCase();
  for (const k in AIP_EXT_KIND) { if (AIP_EXT_KIND[k].indexOf(ext) >= 0) return k; }
  return null;
}
function aipFmtSize(n) {
  n = Number(n) || 0;
  if (!n) return '';
  if (n < 1024) return n + ' B';
  if (n < 1024 * 1024) return Math.round(n / 1024) + ' KB';
  return (n / 1024 / 1024).toFixed(1) + ' MB';
}
function aipKbExt(it) {
  if (it.type === 'pdf') return 'pdf';
  if (it.type === 'json') return 'json';
  if (it.type === 'web') return 'html';
  return 'md';
}
function aipPoolEntries(s) {
  const byId = new Map(((s.cand && s.cand.candidates) || []).map(c => [c.id, c]));
  const out = [];
  s.picked.forEach(id => {
    const it = byId.get(id);
    if (!it) return;
    const ext = aipKbExt(it);
    out.push({ uid: 'aip_kb_' + it.id, src: 'kb', itemId: it.id, name: (it.title || '未命名') + '.' + ext, ext,
               kind: aipKindOf(ext) || 'text', size: 0, label: '知识库条目' });
  });
  (s.local || []).forEach(f => out.push(f));
  return out;
}
function aipSlotTotal(n) { return (Math.floor(n / AIP_COLS) + 1) * AIP_COLS; }
function aipSlotHtml(e) {
  const cls = AIP_KIND_CLS[e.kind] || '';
  const meta = (AIP_KIND_LB[e.kind] || '文件') + (e.size ? ' · ' + aipFmtSize(e.size) : '') + ' · ' + (e.label || '本机文件');
  return `<div class="v5aip-slot full" data-aip-id="${esc(e.uid)}" title="${esc(e.name + ' · ' + meta)}">
    <span class="v5aip-ext ${cls}">${esc(String(e.ext || 'FILE').toUpperCase().slice(0, 4))}</span>
    <span class="v5aip-name">${esc(e.name)}</span>
    <span class="v5aip-kind">${esc(meta)}</span>
    <button type="button" class="v5aip-rm" data-aip-rm="${esc(e.uid)}" title="移出占位框" aria-label="移出占位框"><svg class="ic"><use href="#i-close"></use></svg></button>
  </div>`;
}
function aipPoolHtml(pool) {
  const total = aipSlotTotal(pool.length);
  let h = '';
  for (let i = 0; i < total; i++) {
    if (i < pool.length) h += aipSlotHtml(pool[i]);
    else h += '<button type="button" class="v5aip-slot empty" data-aip-pick="1" title="点击选择文件，或把文件拖到这里"><svg class="ic"><use href="#i-doc"></use></svg><span>附件占位框</span></button>';
  }
  return `<div class="v5aip-grid">${h}</div>`;
}
function aiRerender() {
  const m = document.querySelector('.modal-mask > .modal');
  const top = m ? m.scrollTop : 0;
  renderAiModal();
  const m2 = document.querySelector('.modal-mask > .modal');
  if (m2) m2.scrollTop = top;
}
function aipAddFiles(fileList) {
  const arr = Array.from(fileList || []);
  if (!arr.length) return 0;
  const s = aiState;
  if (!s) return 0;
  if (!s.local) s.local = [];
  let added = 0; const bad = [];
  arr.forEach(f => {
    const nm = String((f && f.name) || '');
    const dot = nm.lastIndexOf('.');
    const ext = dot >= 0 ? nm.slice(dot + 1).toLowerCase() : '';
    const kind = aipKindOf(ext);
    if (!nm || !kind) { if (nm) bad.push(nm); return; }
    s.aipSeq = (s.aipSeq || 0) + 1;
    s.local.push({ uid: 'aip_' + s.aipSeq, src: 'local', name: nm, ext, kind, size: f.size || 0, label: '本机文件' });
    added++;
  });
  if (bad.length) toast('已忽略不支持的文件类型：' + bad.slice(0, 3).map(x => '「' + x + '」').join('、') + (bad.length > 3 ? ' 等 ' + bad.length + ' 个' : ''));
  if (added) {
    aiRerender();
    toast('已放入 ' + added + ' 个文件到「分析项目」占位池（共 ' + (s.picked.size + s.local.length) + ' 个）');
  }
  return added;
}

async function openAiModal() {
  const pre = (state.checked || []).slice();
  aiState = { step: 'pick', status: null, cand: null, picked: new Set(), local: [], aipSeq: 0, excluded: 0, direction: (state.homeAiQ || '').trim(), confirm: null, result: null, ledger: null, prevStep: 'pick', busy: false, err: '', pre };
  state.homeAiQ = '';
  renderAiModal();
  await aiRefresh();
}
async function aiRefresh() {
  try {
    const [st, cd] = await Promise.all([
      api('/ai/status'),
      api('/ai/candidates?library_id=' + encodeURIComponent(state.curLib || ''))
    ]);
    aiState.status = st; aiState.cand = cd; aiState.err = '';
    const okIds = new Set((cd.candidates || []).filter(c => c.selectable).map(c => c.id));
    if (aiState.pre && aiState.pre.length) {
      const maxN = cd.max_items || 8;
      let excluded = 0;
      aiState.pre.forEach(id => {
        if (okIds.has(id) && aiState.picked.size < maxN) aiState.picked.add(id);
        else if (!aiState.picked.has(id)) excluded++;
      });
      aiState.pre = null;
      aiState.excluded = excluded;
    } else {
      aiState.excluded = 0;
    }
    aiState.picked = new Set([...aiState.picked].filter(id => okIds.has(id)));
  } catch (e) { aiState.err = e.message || '读取 AI 状态失败'; }
  renderAiModal();
}
function renderAiModal() {
  const s = aiState;
  if (!s) return;
  const st = s.status;
  const statusHtml = st
    ? `<div class="ai-status">
        <span class="ai-pill ${st.can_send ? (st.provider === 'mock' ? 'sim' : 'ok') : 'no'}">${st.can_send ? (st.provider === 'mock' ? '可模拟发送' : '可发送') : '暂不可发送'}</span>
        <span class="type-chip">${esc(AI_PROVIDER[st.provider] || st.provider)}</span>
        <span class="type-chip">${esc(st.model || '—')}</span>
        <span class="type-chip ${st.outbound_enabled ? '' : 'protect'}">出站总开关：${st.outbound_enabled ? '开' : '关'}</span>
        <span class="type-chip ${(st.api_key_set || st.provider === 'mock') ? '' : 'protect'}">API Key：${st.provider === 'mock' ? '免' : (st.api_key_set ? '已配置 ' + esc(st.api_key_masked || '') : '未配置')}</span>
        <span class="type-chip">台账链：${st.ledger && st.ledger.chain ? (st.ledger.chain.ok ? '校验通过 · ' + st.ledger.chain.events + ' 条' : '校验异常') : '—'}</span>
        ${(st.blocked_reasons || []).length ? `<div class="ai-block">当前阻断：${st.blocked_reasons.map(r => esc(AI_BLOCK[r] || r)).join('；')}</div>` : ''}
        ${st.provider === 'mock' ? '<div class="hint">当前为离线模拟（mock）：不访问任何网络，仅用于演示与验证「确认 → 发送 → 台账」链路。</div>' : ''}
        <div class="hint">接口地址：<code>${esc(st.base_url || '')}</code> · 台账：<code>${esc((st.ledger && st.ledger.file) || '')}</code></div>
      </div>`
    : `<div class="ai-status"><div class="hint">${esc(s.err || '正在读取 AI 服务状态…')}</div></div>`;

  let body = '';
  if (s.step === 'pick') {
    const cd = s.cand;
    const maxN = (cd && cd.max_items) || 8;
    const pool = aipPoolEntries(s);
    const total = aipSlotTotal(pool.length);
    const rowsN = total / AIP_COLS;
    const excl = s.excluded || 0;
    const conn = st
      ? (st.can_send
        ? `已连接 ${esc(AI_PROVIDER[st.provider] || st.provider)}（${esc(st.model || '—')}）：点「生成确认卡」后先本地构造确认卡，你确认后才会发送；敏感库、受保护（白名单）、私密 / 机密级资料永不被引用。`
        : `当前还不可发送：${esc((st.blocked_reasons || []).map(r => AI_BLOCK[r] || r).join('；') || '请先在设置 › AI 服务 中完成配置')}`)
      : '';
    const rows = cd ? (cd.candidates || []).map(c => {
      const checked = s.picked.has(c.id);
      const dis = !c.selectable;
      return `<label class="ai-row ${dis ? 'dis' : ''}">
        <input type="checkbox" class="ai-cb" data-id="${esc(c.id)}" ${checked ? 'checked' : ''} ${dis ? 'disabled' : ''}>
        <span class="ai-row-main">
          <span class="ai-row-head"><span class="ai-row-title">${esc(c.title)}</span>${secBadge(c.security_level, true)}${dis ? `<span class="ai-reason">${esc(AI_REASON[c.reason] || c.reason || '不可选')}</span>` : ''}</span>
          <span class="muted ai-row-meta">${esc(c.category || '收件箱')} / ${esc(c.topic || '通用')} · ${esc(c.chars)} 字 · ${esc(fmtTime(c.updated))}${c.protected ? ' · 受保护' : ''}</span>
        </span>
      </label>`;
    }).join('') : '';
    body = `<div class="v5aip-box">
      <div class="v5aip-hint">
        <h3>在下方「分析项目」放入文件、填写「分析方向」后点「生成确认卡」（不发送）</h3>
        <p>在资料列表中勾选的条目会放入这里的<b>文件占位框</b>中；也可以把外部的图片、视频、PDF、音频、Word / Excel / PPT 等办公文件<b>拖到占位框</b>里（或点击空占位框选择文件）。</p>
        <p>占位框数量默认 <b>6 个</b>：第 6 个填满后自动出现第二行，第二行最后一个占位框填满时自动出现第三行，以此类推（第四行、第五行…）。占位框作为本次需要分析的文件占位池，供 AI 引用检索。</p>
        ${conn ? `<p class="v5aip-conn">${conn}</p>` : ''}
      </div>
      <div class="v5aip-sec">
        <div class="v5aip-lb">分析项目
          <span class="sub">已放入 <b>${pool.length}</b> 个文件 · 占位池 ${total} 格（${rowsN} 行，满 ${AIP_COLS} 个自动增行）</span>
          ${excl ? `<span class="v5aip-excl">另有 ${excl} 个所选条目受白名单保护 / 密级限制或超出单次 ${maxN} 条上限，未放入占位池（不可送 AI 分析）</span>` : ''}
        </div>
        <div class="v5aip-poolwrap" id="v5AiPoolWrap">${aipPoolHtml(pool)}</div>
        <div class="v5aip-tip">支持：图片（JPG / PNG / WebP / GIF）· 视频（MP4 / MOV / WebM）· PDF · 音频（MP3 / WAV / M4A）· Word / Excel / PPT · Markdown / TXT。把文件拖到上方占位池即可加入；外部文件仅记录文件名与大小，不读取真实内容（不随本次请求发送）。</div>
        <input type="file" id="v5AiFile" hidden multiple accept="${AIP_ACCEPT}">
      </div>
      <div class="v5aip-sec">
        <div class="v5aip-lb">分析方向</div>
        <textarea id="v5AiDir" class="v5aip-dir" rows="3" maxlength="300" spellcheck="false" placeholder="输入需要对文件进行的分析方向，如：对上述文件进行推断 XXX 的数据可能性，如果提高 XX，是否一样达成效果。">${esc(s.direction)}</textarea>
      </div>
    </div>
    <div class="ai-sec" style="margin-top:14px">从当前库选择资料 <span class="muted" id="aiPickedCnt">已选 ${s.picked.size} 条</span></div>
    ${cd ? `<div class="hint">当前库：${esc(cd.library_name || '')}${cd.library_mode === 'sensitive' ? '（敏感库：全部不可选）' : ''} · 可选 ${cd.selectable} / 共 ${cd.total} 条 · 最多选 ${maxN} 条；受保护（白名单）、敏感库、私密 / 机密级资料永不被引用。</div>` : ''}
    <div class="ai-cand">${rows || '<div class="muted" style="margin:8px">当前库暂无可分析的条目</div>'}</div>
    <div class="ai-msg ${s.err ? 'err' : ''}">${esc(s.err || (s.busy ? '正在本地构造上下文并生成确认卡（不联网）…' : ''))}</div>
    <div class="foot">
      <button class="btn" type="button" id="aiLedgerBtn">台账</button>
      <button class="btn" type="button" data-close>取消</button>
      <button class="btn primary" id="aiConfirmBtn" type="button" ${(!cd || !s.picked.size || s.busy) ? 'disabled' : ''}>生成确认卡（不发送）</button>
    </div>`;
  } else if (s.step === 'confirm' && s.confirm) {
    const cc = s.confirm.confirm_card;
    const ctx = s.confirm.context || {};
    body = `<div class="ai-sec">2. 发送前确认卡 <span class="muted">此刻尚未发出任何数据</span></div>
      <div class="warn-box">${esc(cc.message)}</div>
      <div class="ai-kv">
        <div><span class="k">发送目标</span><span class="v">${esc(AI_PROVIDER[cc.provider] || cc.provider)} / ${esc(cc.model)} · <code>${esc(cc.base_url_host || cc.base_url)}</code></span></div>
        <div><span class="k">资料规模</span><span class="v">纳入 ${esc(cc.counts.included)} / 共选 ${esc(cc.counts.items)} 条 · 共 ${esc(cc.counts.chars)} 字${cc.truncated ? ' · 超出部分已截断节选' : ''}</span></div>
        <div><span class="k">最高密级</span><span class="v">${secBadge(cc.security_level)}</span></div>
        <div><span class="k">确认令牌</span><span class="v"><code>${esc(cc.confirm_token)}</code> · 有效至 ${esc(fmtTime(cc.expires_at))}（${esc(cc.ttl_s)} 秒，一次性）</span></div>
      </div>
      ${cc.security_notice ? `<div class="ai-notice">${esc(cc.security_notice)}</div>` : ''}
      ${(cc.warnings || []).length ? `<div class="ai-warn">${cc.warnings.map(w => '· ' + esc(w)).join('<br>')}</div>` : ''}
      <div class="ai-cand">${(cc.items || []).map(x => `<div class="ai-prow"><span class="ai-row-title">${esc(x.title)}</span>${secBadge(x.security_level, true)}<span class="muted">${esc(x.chars)} 字${x.included ? '' : ' · 未纳入'}</span></div>`).join('')}</div>
      ${(s.local || []).length ? `<div class="hint" style="margin-top:6px">外部占位文件（仅记录文件名与大小，不读取真实内容、不随本次请求发送）：${esc(s.local.map(f => f.name).join('、'))}</div>` : ''}
      <details class="ai-ctx"><summary>查看将发送的完整上下文（含密级提示段与节选）</summary><pre>${esc(ctx.text || '')}</pre></details>
      <div class="ai-msg err">${esc(s.err || '')}</div>
      <div class="foot">
        <button class="btn" type="button" id="aiBackBtn">返回修改</button>
        <button class="btn primary" id="aiSendBtn" type="button" ${s.busy ? 'disabled' : ''}>${s.busy ? '正在发送…' : (cc.provider === 'mock' ? '确认发送（本地模拟，零网络）' : '确认发送')}</button>
      </div>`;
  } else if (s.step === 'result' && s.result) {
    const r = s.result, p = r.result.parsed, raw = r.result.raw_text || '';
    const parsedHtml = p
      ? `${p.summary ? `<p><b>摘要：</b>${esc(p.summary)}</p>` : ''}
        ${(p.conclusions || []).length ? `<div class="ai-sub">结论</div><ul>${p.conclusions.map(c => typeof c === 'string' ? `<li>${esc(c)}</li>` : `<li>${esc(c.text || '')}${(c.citations || []).length ? `<span class="muted"> ${esc([].concat(c.citations).map(x => '[' + x + ']').join(' '))}</span>` : ''}</li>`).join('')}</ul>` : ''}
        ${(p.gaps || []).length ? `<div class="ai-sub">资料缺口</div><ul>${p.gaps.map(g => `<li>${esc(g)}</li>`).join('')}</ul>` : ''}
        ${(p.actions || []).length ? `<div class="ai-sub">建议动作</div><ul>${p.actions.map(a => `<li>${esc(typeof a === 'string' ? a : (a.text || JSON.stringify(a)))}</li>`).join('')}</ul>` : ''}`
      : `<pre class="ai-raw">${esc(raw)}</pre>`;
    body = `<div class="ai-sec">3. 分析结果 <span class="muted">${esc(r.analysis_id)}</span></div>
      ${r.result.parse_note ? `<div class="ai-warn">解析提示：${esc(r.result.parse_note)}</div>` : ''}
      ${p && p.mock ? '<div class="hint">本次为离线模拟（mock）返回，未向任何外部服务发送数据。</div>' : ''}
      <div class="ai-kv">
        <div><span class="k">服务</span><span class="v">${esc(AI_PROVIDER[r.provider] || r.provider)} / ${esc(r.model)} · HTTP ${esc(r.http_status)} · ${esc(r.elapsed_ms)} ms</span></div>
        <div><span class="k">用量</span><span class="v"><code>${esc(JSON.stringify(r.usage || {}))}</code></span></div>
        <div><span class="k">最高密级</span><span class="v">${secBadge((r.context || {}).security_level || 'public')}</span></div>
        <div><span class="k">记录</span><span class="v"><code>${esc(r.record_file || '')}</code> · 台账事件 <code>${esc(String(r.ledger || '').slice(0, 16))}…</code></span></div>
      </div>
      <div class="ai-result">${parsedHtml}</div>
      <div class="foot">
        <button class="btn" type="button" id="aiLedgerBtn">台账</button>
        <button class="btn primary" type="button" data-close>完成</button>
      </div>`;
  } else if (s.step === 'ledger') {
    const lg = s.ledger;
    const rows = lg ? (lg.entries || []).map(e => `<div class="ai-lrow">
      <span class="ai-pill ${e.status === 'ok' ? 'ok' : 'no'}">${esc(e.status)}</span>
      <span class="ai-lmain"><b>${esc(e.provider || '')} / ${esc(e.model || '')}</b> · ${esc((e.item_ids || []).length)} 条 · ${esc(e.chars || 0)} 字
        ${e.analysis_id ? ` · <code>${esc(e.analysis_id)}</code>` : ''}${e.reason ? ` · ${esc(e.reason)}` : ''}
        <span class="muted">${esc(fmtTime(e.at))} · 密级 ${esc(e.security_level || '')}${e.elapsed_ms != null ? ' · ' + esc(e.elapsed_ms) + ' ms' : ''}</span></span>
    </div>`).join('') : '';
    body = `<div class="ai-sec">AI 出站台账 <span class="muted">${esc((lg && lg.ledger_file) || '')} · 共 ${esc(lg ? lg.count : 0)} 条 · 哈希链${lg && lg.chain && lg.chain.ok ? '校验通过' : '校验异常'}</span></div>
      <div class="ai-cand">${rows || '<div class="muted" style="margin:8px">暂无台账记录</div>'}</div>
      <div class="foot">
        <button class="btn" type="button" id="aiLedgerBack">返回</button>
        <button class="btn primary" type="button" data-close>关闭</button>
      </div>`;
  }

  modal(`<h2>智能分析 <span class="muted" style="margin-left:0">候选筛选 → 确认卡 → 确认发送 → 台账</span></h2>
    ${statusHtml}
    ${body}`, 'ai-modal');

  const dirEl = $('#v5AiDir');
  if (dirEl) dirEl.oninput = e => { aiState.direction = e.target.value; };
  document.querySelectorAll('.ai-cb').forEach(cb => {
    cb.onchange = () => {
      const id = cb.dataset.id;
      const maxN = (aiState.cand && aiState.cand.max_items) || 8;
      if (cb.checked) {
        if (aiState.picked.size >= maxN) { cb.checked = false; toast('最多选择 ' + maxN + ' 条资料'); return; }
        aiState.picked.add(id);
      } else aiState.picked.delete(id);
      aiRerender();
    };
  });
  const poolWrap = $('#v5AiPoolWrap');
  if (poolWrap) {
    poolWrap.addEventListener('dragover', e => {
      e.preventDefault();
      try { e.dataTransfer.dropEffect = 'copy'; } catch (err) { /* 个别浏览器不支持设置 dropEffect，忽略 */ }
      poolWrap.classList.add('is-drag');
    });
    poolWrap.addEventListener('dragleave', e => {
      if (!e.relatedTarget || !poolWrap.contains(e.relatedTarget)) poolWrap.classList.remove('is-drag');
    });
    poolWrap.addEventListener('drop', e => {
      e.preventDefault(); e.stopPropagation();
      poolWrap.classList.remove('is-drag');
      const f = e.dataTransfer && e.dataTransfer.files;
      if (f && f.length) aipAddFiles(f); else toast('没有检测到文件：请把本机文件拖到占位框中');
    });
  }
  document.querySelectorAll('[data-aip-rm]').forEach(b => {
    b.onclick = e => {
      e.preventDefault(); e.stopPropagation();
      const uid = b.dataset.aipRm || '';
      if (uid.indexOf('aip_kb_') === 0) aiState.picked.delete(uid.slice('aip_kb_'.length));
      else aiState.local = (aiState.local || []).filter(x => x.uid !== uid);
      aiRerender();
    };
  });
  document.querySelectorAll('[data-aip-pick]').forEach(b => {
    b.onclick = e => {
      e.preventDefault();
      const fi = $('#v5AiFile'); if (fi) fi.click();
    };
  });
  const fileEl = $('#v5AiFile');
  if (fileEl) fileEl.onchange = () => { aipAddFiles(fileEl.files); try { fileEl.value = ''; } catch (err) { /* 清空选择器失败无影响 */ } };
  const bConfirm = $('#aiConfirmBtn');
  if (bConfirm) bConfirm.onclick = () => once(bConfirm, async () => {
    const dir = (($('#v5AiDir') && $('#v5AiDir').value) || '').trim();
    aiState.direction = dir;
    if (!aiState.picked.size) { toast('请先在「分析项目」放入至少一条知识库资料（在下方列表勾选）'); return; }
    aiState.busy = true; aiState.err = ''; renderAiModal();
    try {
      const d = await api('/ai/confirm', { method: 'POST', body: JSON.stringify({ library_id: state.curLib, item_ids: [...aiState.picked], direction: dir }) });
      aiState.confirm = d; aiState.step = 'confirm'; aiState.busy = false; aiState.err = '';
    } catch (e) { aiState.busy = false; aiState.err = e.message || '生成确认卡失败'; }
    renderAiModal();
  });
  const bBack = $('#aiBackBtn');
  if (bBack) bBack.onclick = () => { aiState.step = 'pick'; aiState.confirm = null; aiState.err = ''; renderAiModal(); };
  const bSend = $('#aiSendBtn');
  if (bSend) bSend.onclick = () => once(bSend, async () => {
    const tok = aiState.confirm && aiState.confirm.confirm_token;
    if (!tok) return;
    aiState.busy = true; aiState.err = ''; renderAiModal();
    try {
      const d = await api('/ai/send', { method: 'POST', timeout: 90000, body: JSON.stringify({ confirm_token: tok, confirm: true }) });
      aiState.result = d; aiState.step = 'result'; aiState.busy = false;
      try { aiState.status = await api('/ai/status'); } catch (e) { /* 状态刷新失败不阻断结果展示 */ }
      toast('分析完成：' + d.analysis_id);
    } catch (e) { aiState.busy = false; aiState.err = (e.message || '发送失败') + '（如确认令牌已失效，请返回重新生成）'; }
    renderAiModal();
  });
  const bLedger = $('#aiLedgerBtn');
  if (bLedger) bLedger.onclick = () => once(bLedger, async () => {
    aiState.prevStep = aiState.step;
    try {
      const d = await api('/ai/ledger?limit=40');
      aiState.ledger = d; aiState.step = 'ledger'; aiState.err = '';
      try { aiState.status = await api('/ai/status'); } catch (e2) { /* 状态刷新失败不阻断台账展示 */ }
    } catch (e) { toast(e.message); }
    renderAiModal();
  });
  const bLBack = $('#aiLedgerBack');
  if (bLBack) bLBack.onclick = () => { aiState.step = aiState.prevStep || 'pick'; renderAiModal(); };
}

/* ---------- 浏览器插件配对 / 站点规则库管理（v0.9.0） ---------- */
let _ruleEditId = '';
let _ruleList = [];

function bindPluginSettings() {
  _ruleEditId = '';
  const pg = $('#pairGen');
  if (pg) pg.onclick = () => once(pg, async () => {
    try {
      const d = await api('/plugin/pair-code', { method: 'POST', body: JSON.stringify({}) });
      const box = $('#pairOut');
      if (box) {
        box.hidden = false;
        box.innerHTML = `<div class="pair-code" id="pairCodeVal">${esc(String(d.code).split('').join(' '))}</div>
          <div class="muted" style="margin:0">5 分钟内有效（至 ${esc(fmtTime(d.expires_at))}）· 只显示这一次；在插件弹窗里配对成功后立即失效</div>`;
      }
      toast('已生成配对码：' + d.code + '（6 位数字，5 分钟内有效）');
    } catch (e) { toast(e.message); }
  });
}

async function loadPluginDevices() {
  const box = $('#devList');
  if (!box) return;
  try { renderPluginDevices(await api('/plugin/devices')); }
  catch (e) { box.innerHTML = `<div class="muted" style="margin:4px 0">${esc(e.message)}</div>`; }
}
function renderPluginDevices(d) {
  const box = $('#devList'), cnt = $('#devCount');
  const rows = (d && d.devices) || [];
  if (cnt) cnt.textContent = ` ${rows.length} 个`;
  if (!box) return;
  if (!rows.length) {
    box.innerHTML = '<div class="muted" style="margin:4px 0">还没有配对设备：先生成配对码，在插件弹窗里填一次即可长期使用（可随时在这里撤销）。</div>';
    return;
  }
  box.innerHTML = rows.map(x => `<div class="plug-dev">
      <div class="plug-dev-main">
        <div class="plug-dev-name">${esc(x.name || '浏览器插件')} <span class="muted">${esc(x.token_hint || '')}</span></div>
        <div class="plug-dev-meta">配对于 ${esc(fmtTime(x.created_at))} · 最近使用 ${esc(fmtTime(x.last_seen_at))} · <code>${esc(x.device_id || '')}</code></div>
      </div>
      <button class="btn small danger" type="button" data-revoke="${esc(x.device_id || '')}">撤销</button>
    </div>`).join('');
  box.querySelectorAll('[data-revoke]').forEach(b => b.onclick = () => {
    if (b.dataset.arm !== '1') { b.dataset.arm = '1'; b.textContent = '再点一次撤销'; return; }
    once(b, async () => {
      try {
        await api('/plugin/devices/' + encodeURIComponent(b.dataset.revoke), { method: 'DELETE' });
        toast('已撤销该设备：其插件令牌立即失效');
        await loadPluginDevices();
      } catch (e) { toast(e.message); b.dataset.arm = ''; b.textContent = '撤销'; }
    });
  });
}

function bindRuleManager() {
  const box = $('#ruleMgr');
  if (!box) return;
  box.onclick = e => {
    const b = e.target.closest('[data-ract]');
    if (!b) return;
    const row = b.closest('[data-rid]');
    const rid = row ? row.dataset.rid : '';
    const rule = _ruleList.find(x => x.rule_id === rid) || {};
    const act = b.dataset.ract;
    if (act === 'edit') {
      _ruleEditId = rid;
      renderWebRules({ rules: _ruleList });
      const inp = $('#ruleEditIn');
      if (inp) { inp.focus(); inp.select(); }
      return;
    }
    if (act === 'cancel-edit') { _ruleEditId = ''; renderWebRules({ rules: _ruleList }); return; }
    if (act === 'save-edit') {
      const inp = $('#ruleEditIn');
      const name = ((inp && inp.value) || '').trim();
      if (!name) { toast('规则名称不能为空'); if (inp) inp.focus(); return; }
      once(b, async () => {
        try {
          await api('/sniff/rules/' + encodeURIComponent(rid), { method: 'PATCH', body: JSON.stringify({ name }) });
          _ruleEditId = '';
          toast('站点规则已改名');
          await loadWebRules();
        } catch (e2) { toast(e2.message); }
      });
      return;
    }
    if (act === 'toggle') {
      once(b, async () => {
        try {
          const d = await api('/sniff/rules/' + encodeURIComponent(rid), { method: 'PATCH', body: JSON.stringify({ enabled: !(rule.enabled !== false) }) });
          toast(d.rule.enabled ? '规则已启用' : '规则已停用（不参与命中，规则保留）');
          await loadWebRules();
        } catch (e2) { toast(e2.message); }
      });
      return;
    }
    if (act === 'del') {
      if (b.dataset.arm !== '1') { b.dataset.arm = '1'; b.textContent = '再点一次删除'; return; }
      once(b, async () => {
        try {
          await api('/sniff/rules/' + encodeURIComponent(rid), { method: 'DELETE' });
          if (_ruleEditId === rid) _ruleEditId = '';
          toast('站点规则已删除');
          await loadWebRules();
        } catch (e2) { toast(e2.message); b.dataset.arm = ''; b.textContent = '删除'; }
      });
    }
  };
  box.onkeydown = e => {
    if (!e.target || e.target.id !== 'ruleEditIn') return;
    if (e.key === 'Enter') {
      e.preventDefault();
      const save = box.querySelector('[data-ract="save-edit"]');
      if (save) save.click();
    } else if (e.key === 'Escape') {
      e.preventDefault(); e.stopPropagation();
      _ruleEditId = ''; renderWebRules({ rules: _ruleList });
    }
  };
}

async function loadWebRules() {
  const box = $('#ruleMgr');
  if (!box) return;
  try { renderWebRules(await api('/sniff/rules')); }
  catch (e) { box.innerHTML = `<div class="muted" style="margin:4px 0">${esc(e.message)}</div>`; }
}
function renderWebRules(d) {
  const box = $('#ruleMgr'), cnt = $('#ruleCount');
  if (!box) return;
  _ruleList = (d && d.rules) || [];
  if (cnt) cnt.textContent = ` ${_ruleList.length} 条`;
  if (!_ruleList.length) {
    box.innerHTML = '<div class="muted" style="margin:4px 0">规则库为空：在「导入网页 → 嗅探页面结构」或浏览器插件弹窗里勾选模块时可保存为站点规则。</div>';
    return;
  }
  box.innerHTML = _ruleList.map(r => {
    if (_ruleEditId === r.rule_id) {
      return `<div class="rule-row editing" data-rid="${esc(r.rule_id)}">
        <input type="text" class="rule-edit-in" id="ruleEditIn" maxlength="80" value="${esc(r.name || '')}" autocomplete="off">
        <button class="btn small primary" type="button" data-ract="save-edit">保存</button>
        <button class="btn small" type="button" data-ract="cancel-edit">取消</button>
      </div>`;
    }
    const off = r.enabled === false;
    const meta = `站点 ${esc(r.site || '')} · 指纹 ${esc(r.structure_key || '—')} · 采用 ${r.adopted_count || 0}/${r.module_count || 0} · 用过 ${r.used_count || 0} 次${off ? ' · 已停用' : ''} · 更新 ${esc(fmtTime(r.updated_at))}`;
    return `<div class="rule-row ${off ? 'off' : ''}" data-rid="${esc(r.rule_id)}">
      <div class="rule-main">
        <div class="rule-name">${esc(r.name || '')}${off ? ' <span class="type-chip">已停用</span>' : ''}${r.key_version === 1 ? ' <span class="type-chip" title="旧版指纹，不再命中；重新录入即可升级为 v2">旧版指纹</span>' : ''}</div>
        <div class="rule-meta">${meta}</div>
      </div>
      <div class="rule-acts">
        <button class="btn small" type="button" data-ract="edit">改名</button>
        <button class="btn small" type="button" data-ract="toggle">${off ? '启用' : '停用'}</button>
        <button class="btn small danger" type="button" data-ract="del">删除</button>
      </div>
    </div>`;
  }).join('');
}

/* ---------- 设置 ---------- */
function openSettingsModal() {
  const cur = state.libs.find(l => l.library_id === state.curLib) || {};
  const zoom = localStorage.getItem('gx_zoom') || '100';
  const eff = cur.mode === 'sensitive' ? '敏感库（禁止一切出网）' : '通用库';
  const outbound = !!(state.settings && state.settings.outbound_enabled);
  const ai = Object.assign({ ai_enabled: false, ai_provider: 'deepseek', ai_base_url: 'https://api.deepseek.com', ai_model: 'deepseek-chat', ai_api_key_set: false, ai_api_key_masked: '' }, state.settings || {});
  modal(`<h2>设置</h2>
    <div class="field"><label class="lb" for="setZoom">界面缩放（决策 51-B：四档）</label>
      <select id="setZoom">${['90', '100', '110', '125'].map(z => `<option value="${z}" ${z === zoom ? 'selected' : ''}>${z}%</option>`).join('')}</select></div>
    <hr>
    <h3>出站网络请求（总开关）</h3>
    <div class="hint" style="margin-bottom:6px">当前：<b>${outbound ? '已开启' : '已关闭（默认）'}</b>。开启后外部请求（网页抓取 / AI 分析）才会出站；敏感库始终禁止出站；开关变更写软件日志。</div>
    <button class="btn small ${outbound ? 'danger' : ''}" id="swOutbound" type="button">${outbound ? '关闭出站网络请求' : '开启出站网络请求'}</button>
    <hr>
    <h3>AI 智能分析（唯一出站口）</h3>
    <div class="hint" style="margin-bottom:6px">仅在你生成确认卡并点「确认发送」后，才会把所选资料的节选发往以下服务；敏感库、受保护（白名单）、私密 / 机密级资料永不被选中；关闭出站总开关时零请求。API Key 仅保存在本机设置文件，界面只显示脱敏值；配置变更写入软件日志（不含密钥）。</div>
    <div class="field"><label class="chk"><input type="checkbox" id="aiEnabled" ${ai.ai_enabled ? 'checked' : ''}> 启用 AI 智能分析</label></div>
    <div class="grid2">
      <div class="field"><label class="lb" for="aiProvider">服务商</label>
        <select id="aiProvider">${Object.keys(AI_PROVIDER).map(k => `<option value="${k}" ${k === ai.ai_provider ? 'selected' : ''}>${esc(AI_PROVIDER[k])}</option>`).join('')}</select></div>
      <div class="field"><label class="lb" for="aiModel">模型</label><input type="text" id="aiModel" maxlength="80" value="${esc(ai.ai_model || '')}" placeholder="如 deepseek-chat"></div>
    </div>
    <div class="field"><label class="lb" for="aiBase">接口地址（OpenAI 兼容，https）</label><input type="text" id="aiBase" maxlength="500" value="${esc(ai.ai_base_url || '')}" placeholder="https://api.deepseek.com"></div>
    <div class="field"><label class="lb" for="aiKey">API Key ${ai.ai_api_key_set ? '（已配置，留空不修改）' : '（未配置）'}</label>
      <input type="password" id="aiKey" maxlength="300" autocomplete="off" placeholder="${ai.ai_api_key_set ? '已保存：' + esc(ai.ai_api_key_masked || '') + '（留空不改）' : 'sk-…'}"></div>
    <button class="btn small" id="aiSave" type="button">保存 AI 服务配置</button>
    <hr>
    <h3>浏览器插件 <span class="muted" style="font-weight:400">Chrome / Edge MV3 · 本机轻量采集入口</span></h3>
    <div class="hint" style="margin-bottom:6px">安装：Chrome / Edge 打开扩展管理页 → 开启「开发者模式」→「加载已解压的扩展程序」→ 选择 <code>app/extension</code> 文件夹。插件只在本机通信（<code>127.0.0.1:8765</code>），点图标才读取当前页、不后台运行；出站总开关仍需在上方手动开启，插件不会自动开启。</div>
    <div class="plug-pair">
      <button class="btn small primary" id="pairGen" type="button">生成配对码</button>
      <span class="muted" style="margin:0">6 位数字 · 5 分钟内有效 · 一次有效；在插件弹窗里填入即可配对</span>
    </div>
    <div id="pairOut" class="plug-pair-out" hidden></div>
    <div class="plug-dev-head"><span>已配对设备</span><span class="muted" id="devCount"></span></div>
    <div id="devList" class="plug-devs"><div class="muted" style="margin:4px 0">正在读取…</div></div>
    <hr>
    <h3>站点规则库 <span class="muted" style="font-weight:400" id="ruleCount"></span></h3>
    <div class="hint" style="margin-bottom:6px">与导入弹窗「录入规则库」、浏览器插件共用同一份 <code>设置/嗅探规则库.json</code>；可改名 / 启停 / 删除。删除后下次遇到同结构页面会回到「嗅探 → 勾选」流程；停用后不参与命中（规则保留）。</div>
    <div id="ruleMgr" class="rule-mgr"><div class="muted" style="margin:4px 0">正在读取规则…</div></div>
    <hr>
    <h3>备份中心（本地版本化备份）</h3>
    <div class="hint" style="margin-bottom:6px">备份写入数据目录 <code>备份/&lt;日期&gt;_vNNNN/</code>：<code>项目文件/</code> + <code>备份清单.json</code> + <code>校验清单.sha256</code> + <code>已校验.ok</code>（排除 备份/、临时/、索引/）。校验会回读复算每个文件的 sha256 与清单指纹。</div>
    <div class="bk-acts"><button class="btn small" id="bkRun" type="button">运行备份</button><button class="btn small" id="bkVerify" type="button">校验最新备份</button></div>
    <div id="bkOut" class="bk-out"><div class="muted" style="margin:4px 0">正在读取备份列表…</div></div>
    <hr>
    <h3>知识包（.kbpack 导出 / 导入）</h3>
    <div class="hint" style="margin-bottom:6px">导出为 zip 格式的 <code>.kbpack</code>（manifest + 条目 JSON，带条目 sha256 与 items_root 哈希链）。默认跳过受保护白名单 / 敏感库 / 私密·机密条目；导入时校验哈希链，并按冲突策略处理同名或同内容条目。</div>
    <div class="grid2">
      <div class="field"><label class="lb" for="kpScope">导出范围</label>
        <select id="kpScope"><option value="">全部知识库</option>${(state.libs || []).map(l => `<option value="${esc(l.library_id)}">仅「${esc(l.name)}」</option>`).join('')}</select></div>
      <div class="field"><label class="lb" for="kpConflict">导入冲突策略</label>
        <select id="kpConflict"><option value="skip">跳过（skip，默认）</option><option value="rename">改名保留两份（rename）</option><option value="overwrite">覆盖已有条目（overwrite）</option></select></div>
    </div>
    <div class="field"><label class="chk"><input type="checkbox" id="kpSens"> 导出时包含敏感 / 受保护条目（保留密级与保护语义）</label></div>
    <button class="btn small" id="kpExport" type="button">导出 .kbpack</button>
    <div class="kp-import">
      <div class="field"><label class="lb" for="kpFile">选择 .kbpack 文件导入</label><input type="file" id="kpFile" accept=".kbpack,application/zip"></div>
      <div class="field"><label class="chk"><input type="checkbox" id="kpDry"> 仅预览（dry_run，不写入）</label></div>
      <button class="btn small" id="kpImport" type="button">导入 .kbpack</button>
    </div>
    <hr>
    <h3>当前知识库 · 出站策略</h3>
    <div class="hint" style="margin-bottom:6px">${esc(cur.name || '')}：<b>${esc(eff)}</b>（代次 ${esc(cur.generation || 1)}，校验${cur.verified ? '通过' : '未通过：' + esc(cur.reason)}）</div>
    ${cur.mode === 'sensitive'
      ? `<div class="hint">敏感库禁止该库内容触发任何出网请求（智能分析、总结页外部引擎、网页抓取等），且库内全部条目禁止导出。切回通用库需要输入库名确认。</div>
         <div class="field" style="margin-top:6px"><input type="text" id="egConfirm" placeholder="输入库名以确认：${esc(cur.name || '')}"></div>
         <button class="btn small" id="egToStd" type="button">改为通用库</button>`
      : `<div class="hint">通用库下：网页抓取已可用（仍需开启上方「出站网络请求」总开关）。白名单已对齐为「受软件保护」（禁止导出、不被外部 AI 引用）；导出拦截与密级已生效。</div>
         <div class="field" style="margin-top:6px"><input type="text" id="egReason" maxlength="100" placeholder="改为敏感库的原因（可选）"></div>
         <button class="btn small danger" id="egToSens" type="button">改为敏感库</button>`}
    <hr>
    <h3>新建知识库</h3>
    <div class="field"><label class="lb" for="nlName">库名</label><input type="text" id="nlName" maxlength="40" placeholder="如 项目资料库"></div>
    <div class="field"><label class="lb" for="nlDesc">说明（可选）</label><input type="text" id="nlDesc" maxlength="80"></div>
    <div class="field"><label class="lb" for="nlMode">初始出站策略</label><select id="nlMode"><option value="standard">通用库（standard）</option><option value="sensitive">敏感库（sensitive，禁止出网）</option></select></div>
    <button class="btn small" id="nlSave" type="button">创建知识库</button>
    <div class="foot"><button class="btn primary" type="button" data-close>完成</button></div>`);
  $('#setZoom').onchange = e => { localStorage.setItem('gx_zoom', e.target.value); applyZoom(); };
  if ($('#aiSave')) $('#aiSave').onclick = () => once($('#aiSave'), async () => {
    const patch = {
      ai_enabled: $('#aiEnabled').checked,
      ai_provider: $('#aiProvider').value,
      ai_base_url: ($('#aiBase').value || '').trim(),
      ai_model: ($('#aiModel').value || '').trim()
    };
    const key = ($('#aiKey').value || '').trim();
    if (key) patch.ai_api_key = key;
    try {
      const s = await api('/settings', { method: 'PATCH', body: JSON.stringify(patch) });
      state.settings = Object.assign({}, state.settings, s.settings || {});
      toast('AI 服务配置已保存' + (key ? '（API Key 已更新）' : ''));
      openSettingsModal();
    } catch (e) { toast(e.message); }
  });
  loadBackupList();
  bindPluginSettings();
  bindRuleManager();
  loadPluginDevices();
  loadWebRules();
  if ($('#bkRun')) $('#bkRun').onclick = () => runBackupNow($('#bkRun'));
  if ($('#bkVerify')) $('#bkVerify').onclick = () => verifyBackupVersion('');
  if ($('#bkOut')) $('#bkOut').onclick = e => { const b = e.target.closest('[data-bk-verify]'); if (b) verifyBackupVersion(b.dataset.bkVerify); };
  if ($('#kpExport')) $('#kpExport').onclick = () => exportKbpack($('#kpExport'));
  if ($('#kpImport')) $('#kpImport').onclick = () => importKbpack($('#kpImport'));
  if ($('#swOutbound')) $('#swOutbound').onclick = () => once($('#swOutbound'), async () => {
    const want = !state.settings.outbound_enabled;
    try {
      const s = await api('/settings', { method: 'PATCH', body: JSON.stringify({ outbound_enabled: want }) });
      state.settings = Object.assign({}, state.settings, s.settings || {});
      toast(want ? '已开启出站网络请求总开关' : '已关闭出站网络请求总开关');
      openSettingsModal();
    } catch (e) { toast(e.message); }
  });
  if ($('#egToSens')) $('#egToSens').onclick = async () => {
    try {
      await api('/libraries/' + encodeURIComponent(cur.library_id) + '/egress', { method: 'POST', body: JSON.stringify({ mode: 'sensitive', reason: ($('#egReason').value || '').trim() }) });
      closeModal(); await loadLibs(); await loadItems(); if (state.item) openItem(state.item.id); toast('已改为敏感库（即刻生效）');
    } catch (e) { toast(e.message); }
  };
  if ($('#egToStd')) $('#egToStd').onclick = async () => {
    try {
      await api('/libraries/' + encodeURIComponent(cur.library_id) + '/egress', { method: 'POST', body: JSON.stringify({ mode: 'standard', confirm_name: $('#egConfirm').value }) });
      closeModal(); await loadLibs(); await loadItems(); if (state.item) openItem(state.item.id); toast('已改为通用库');
    } catch (e) { toast(e.message); }
  };
  $('#nlSave').onclick = async () => {
    try {
      await api('/libraries', { method: 'POST', body: JSON.stringify({ name: $('#nlName').value.trim(), description: $('#nlDesc').value.trim(), mode: $('#nlMode').value }) });
      closeModal(); await loadLibs(); await loadItems(); toast('已创建知识库');
    } catch (e) { toast(e.message); }
  };
}
/* ---------- 备份中心 / 知识包（M6） ---------- */
async function loadBackupList() {
  const box = $('#bkOut'); if (!box) return;
  try {
    const d = await api('/backup/list');
    if (!d.backups || !d.backups.length) { box.innerHTML = '<div class="muted" style="margin:4px 0">尚无备份版本，点「运行备份」生成第一个版本</div>'; return; }
    box.innerHTML = d.backups.map(b => `<div class="bk-row">
      <span class="bk-ver">${esc(b.backup_version)}</span>
      ${b.is_latest ? '<span class="badge ok">最新</span>' : ''}
      ${!b.valid ? '<span class="badge warn">清单损坏</span>' : b.failed ? '<span class="badge warn">校验失败</span>' : b.verified ? '<span class="badge neutral">已校验</span>' : '<span class="badge neutral">未校验</span>'}
      <span class="bk-meta">${esc(fmtTime(b.created_at))} · ${esc(b.reason || '')}${b.label ? ' · ' + esc(b.label) : ''} · ${esc(b.file_count)} 个文件 / ${esc(b.total_bytes)} B</span>
      <button class="btn small" type="button" data-bk-verify="${esc(b.backup_version)}">校验</button>
    </div>`).join('');
  } catch (e) { box.innerHTML = `<div class="muted" style="margin:4px 0">${esc(e.message)}</div>`; }
}
async function runBackupNow(btn) {
  await once(btn, async () => {
    try {
      const d = await api('/backup/run', { method: 'POST', body: JSON.stringify({ reason: 'manual' }) });
      toast(`已生成备份：${d.backup_version}（${d.backup.file_count} 个文件，${d.backup.total_bytes} B）`);
      await loadBackupList();
      if (state.view === 'workbench') loadWorkbench(true);
    } catch (e) { toast(e.message); }
  });
}
async function verifyBackupVersion(version) {
  try {
    const d = await api('/backup/verify', { method: 'POST', body: JSON.stringify(version ? { backup_version: version } : {}) });
    if (d.ok) toast(`备份校验通过：${d.backup_version}（${d.files_checked} 个文件）`);
    else toast(`备份校验未通过：${d.backup_version}（${d.files_bad.length} 项异常${d.missing.length ? '，' + d.missing.length + ' 个缺失' : ''}）`);
    await loadBackupList();
  } catch (e) { toast(e.message); }
}
function b64ToBlob(b64, type) {
  const bin = atob(b64); const len = bin.length; const buf = new Uint8Array(len);
  for (let i = 0; i < len; i++) buf[i] = bin.charCodeAt(i);
  return new Blob([buf], { type });
}
async function exportKbpack(btn) {
  await once(btn, async () => {
    const scope = $('#kpScope') ? $('#kpScope').value : '';
    const sens = !!($('#kpSens') && $('#kpSens').checked);
    try {
      const d = await api('/kbpack/export', { method: 'POST', body: JSON.stringify({ library_id: scope || undefined, include_sensitive: sens, confirm_sensitive: sens }) });
      const blob = b64ToBlob(d.content_b64, 'application/zip');
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob); a.download = d.filename;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 4000);
      const st = (d.manifest && d.manifest.stats) || {};
      toast(`已导出知识包：${d.filename}（${st.items || 0} 条，跳过 ${st.excluded || 0} 条敏感/受保护）`);
    } catch (e) { toast(e.message); }
  });
}
function handleKbpackResult(d, dry) {
  const st = d.stats || {};
  toast((dry ? '预览完成：' : '导入完成：') + `入库 ${st.imported || 0}、跳过 ${st.skipped || 0}、改名 ${st.renamed || 0}、覆盖 ${st.overwritten || 0}、失败 ${st.failed || 0}`);
  if (!dry && (st.imported || st.overwritten)) {
    loadLibs().then(() => { if (state.view === 'workbench') loadWorkbench(true); else return loadItems(); }).catch(() => {});
  }
}
async function sendKbpackImport(b64, conflict, dry, confSens) {
  try {
    const d = await api('/kbpack/import', { method: 'POST', body: JSON.stringify({ content_b64: b64, conflict, dry_run: dry, confirm_sensitive: !!confSens }) });
    handleKbpackResult(d, dry);
  } catch (e) { toast(e.message); }
}
async function importKbpack(btn) {
  await once(btn, async () => {
    const fi = $('#kpFile');
    const file = fi && fi.files && fi.files[0];
    if (!file) { toast('请先选择一个 .kbpack 文件'); return; }
    const conflict = ($('#kpConflict') && $('#kpConflict').value) || 'skip';
    const dry = !!($('#kpDry') && $('#kpDry').checked);
    let b64 = '';
    try {
      b64 = await new Promise((resolve, reject) => {
        const fr = new FileReader();
        fr.onload = () => { const s = String(fr.result || ''); resolve(s.includes(',') ? s.split(',')[1] : s); };
        fr.onerror = () => reject(new Error('读取文件失败'));
        fr.readAsDataURL(file);
      });
    } catch (e) { toast(e.message); return; }
    try {
      const d = await api('/kbpack/import', { method: 'POST', body: JSON.stringify({ content_b64: b64, conflict, dry_run: dry, confirm_sensitive: false }) });
      handleKbpackResult(d, dry);
    } catch (e) {
      if (e.code === 'confirm_required') {
        confirmBox('知识包含有敏感条目', '该知识包包含受保护 / 敏感库 / 私密·机密条目。导入后这些条目仍按密级归入敏感库并保持受保护语义。确认导入？', '确认导入', () => { sendKbpackImport(b64, conflict, dry, true); });
        return;
      }
      toast(e.message);
    }
  });
}
function applyZoom() {
  const z = parseInt(localStorage.getItem('gx_zoom') || '100', 10);
  document.body.style.zoom = (z / 100).toString();
}

/* ---------- 工作台（M5：问候 / 统计 / 最近条目 / 热门标签 / 关键词关系谱） ---------- */
/* ---------- 侧栏 / 外壳（原型 v5.0：本地存储卡 + 导航计数 + 分类入口 + 工作台 hm-* / 图谱） ---------- */
function renderSideStore() {
  const cur = curLibObj();
  const libs = state.libs || [];
  const all = state.allItems || [];
  const total = all.length;
  const stt = (state.wb && state.wb.stats) || {};
  const sumN = stt.with_summary != null ? stt.with_summary : 0;
  const pct = total ? Math.round(sumN / total * 100) : 0;
  const top = $('#sideStoreTop'), bar = $('#sideStoreBar'), meta = $('#sideLibMeta');
  if (top) top.textContent = `${total} 篇 · ${libs.length} 库`;
  if (bar) bar.style.width = Math.max(6, pct) + '%';
  if (meta) meta.textContent = `摘要 ${sumN} / ${total} · 仅存本机`;
  const nameEl = $('#sideLibName'), kindEl = $('#sideLibKind');
  const sens = cur.mode === 'sensitive';
  if (nameEl) nameEl.textContent = cur.name || '—';
  if (kindEl) kindEl.textContent = sens ? '敏感库' : '通用库';
  const store = $('#sideStore'); if (store) store.title = `本地存储 · 当前库：${cur.name || '—'}（${sens ? '敏感库' : '通用库'}）`;
  const nc = $('#navCount'); if (nc) nc.textContent = String(total);
  const inbox = all.filter(it => !it.category || it.category === '未分类').length;
  const ic = $('#inboxCount'); if (ic) { ic.textContent = String(inbox); ic.hidden = !inbox; }
  const aiLock = $('#aiLock'); if (aiLock) aiLock.hidden = !sens;
  renderSideCats();
}
function renderSideCats() {
  const sep = $('#catSep'), box = $('#sideCats'); if (!sep || !box) return;
  const show = state.view === 'library' && !state.q && !state.onlyWl;
  if (!show) { sep.hidden = true; box.hidden = true; box.innerHTML = ''; return; }
  const all = state.allItems || [];
  const counts = {};
  all.forEach(it => { const c = it.category || '未分类'; counts[c] = (counts[c] || 0) + 1; });
  const cats = CATS.filter(c => counts[c]);
  if (!cats.length) { sep.hidden = true; box.hidden = true; box.innerHTML = ''; return; }
  const allOn = !state.cat && !state.tag && !state.secFilter;
  let h = '<div class="v5n-grp">分类</div>';
  h += `<button class="v5n-cat${allOn ? ' on' : ''}" type="button" data-cat="" title="全部资料"><span class="v5n-cat-tx">全部</span><span class="v5n-count">${all.length}</span></button>`;
  h += cats.map(c => `<button class="v5n-cat${state.cat === c ? ' on' : ''}" type="button" data-cat="${esc(c)}" title="分类：${esc(c)}"><span class="v5n-cat-tx">${esc(c)}</span><span class="v5n-count">${counts[c]}</span></button>`).join('');
  sep.hidden = false; box.hidden = false; box.innerHTML = h;
}
function updateShell() {
  const v = state.view;
  const cur = curLibObj();
  const t = $('#v5Title'), sub = $('#v5Sub');
  const wb = state.wb;
  const pend = (wb && wb.stats && wb.stats.summary_pending) || 0;
  if (v === 'home') {
    if (t) t.textContent = '工作台';
    if (sub) sub.textContent = (wb && wb.greeting) ? `${wb.greeting}，${pend > 0 ? '今天有 ' + pend + ' 条总结待确认' : '今天还没有待确认的总结'}` : '本地知识库 · 全部在你这台电脑上';
  } else if (v === 'graph') {
    if (t) t.textContent = '关键词图谱';
    if (sub) sub.textContent = '以关键词为中心，看它关联了哪些条目';
  } else {
    if (t) t.textContent = state.q ? '搜索结果' : state.view === 'inbox' ? '收件箱' : state.tag ? '标签筛选' : state.cat ? state.cat : '全部知识';
    if (sub) sub.textContent = `${cur.name || '知识库'} · ${(state.items || []).length} 条${state.q ? ' · 搜索「' + state.q + '」' : state.tag ? ' · 标签「' + state.tag + '」' : ' · 本地存储'}`;
  }
  const mark = (id, on) => { const el = document.getElementById(id); if (el) el.classList.toggle('on', !!on); };
  mark('btnHome', v === 'home');
  mark('btnAll', v === 'library');
  mark('btnInbox', v === 'inbox');
  mark('btnGraph', v === 'graph');
  document.querySelectorAll('#sideNav .v5n-item[data-view]').forEach(b => {
    if (['btnHome', 'btnAll', 'btnInbox', 'btnGraph'].includes(b.id)) return;
    b.classList.remove('on');
  });
  renderSideStore();
}
function setWorkspaceMode() {
  const ws = $('#workspace'); if (!ws) return;
  ws.classList.toggle('home-mode', state.view === 'home');
  ws.classList.toggle('graph-mode', state.view === 'graph');
  const showList = state.view === 'library' || state.view === 'inbox';
  const lp = $('#listPane'), dp = $('#detailPane'), hw = $('#homeWrap'), gw = $('#graphWrap');
  if (lp) lp.hidden = !showList;
  if (dp) dp.hidden = !showList;
  if (hw) hw.hidden = state.view !== 'home';
  if (gw) gw.hidden = state.view !== 'graph';
}
function ensureLibraryView() {
  if (state.view === 'library' || state.view === 'inbox') return;
  state.view = 'library';
  setWorkspaceMode();
  updateShell();
}
function switchView(v) {
  state.view = v;
  setWorkspaceMode();
  updateShell();
  if (v === 'home') loadWorkbench();
  if (v === 'graph') loadGraphView();
}
async function loadWorkbench(silent) {
  const libQ = 'library_id=' + encodeURIComponent(state.curLib || '');
  try {
    const wb = await api('/workbench?' + libQ);
    state.wb = wb;
    renderWorkbench(wb);
    updateShell();
  } catch (e) {
    if (!silent && state.view === 'home') { const box = $('#homeWrap'); if (box) box.innerHTML = `<div class="empty"><h3>读取工作台失败</h3><p>${esc(e.message)}</p></div>`; }
  }
}
/* 工作台（原型 v5.0 首页：3 张统计卡 + 最近更新 + 右侧概况黑卡 / 智能分析 / 类型分布） */
function renderWorkbench(wb, gp) {
  const box = $('#homeWrap'); if (!box) return;
  const st = wb.stats || {};
  const lib = wb.library || {};
  const ai = Object.assign({ ai_enabled: false, ai_provider: 'deepseek', ai_api_key_set: false }, state.settings || {});
  const prov = AI_PROVIDER[ai.ai_provider] || ai.ai_provider || 'DeepSeek';
  const aiReady = !!(ai.ai_enabled && (ai.ai_key_set || ai.ai_api_key_set));
  const sens = lib.mode === 'sensitive';
  const total = st.items_in_library != null ? st.items_in_library : 0;
  const pend = st.summary_pending != null ? st.summary_pending : ((st.summary_draft || 0) + (st.summary_stale || 0));
  const draft = st.summary_draft || 0, stale = st.summary_stale || 0, conf = st.summary_confirmed || 0;
  const wlA = st.protected_active || 0, wlO = st.protected_other || 0;
  const withSum = st.with_summary != null ? st.with_summary : 0;
  const cov = total ? Math.round(withSum / total * 100) : 0;
  const R = 50, C = 2 * Math.PI * R, dash = (C * Math.min(100, cov) / 100).toFixed(1);
  const recent = (wb.recent || []).slice().sort((a, b) => String(b.updated || '').localeCompare(String(a.updated || ''))).slice(0, 4);
  const rows = recent.length ? recent.map(it => {
    const T = typeOf(it.type);
    return `<button class="hm-row" type="button" data-wb-item="${esc(it.id)}"><span class="type-ic"><svg class="ic"><use href="#${T.icon}"></use></svg></span><span class="hm-row-t">${esc(it.title)}</span><span class="li-tag">${esc(T.label)}</span><span class="hm-row-d">${esc(shortDate(it.updated))}</span></button>`;
  }).join('') : '<div class="hm-row" style="color:#8E939C">还没有条目，点左侧「导入资料」开始收集第一条资料</div>';
  const tcount = wb.type_counts || {};
  const tlist = Object.keys(tcount).filter(k => tcount[k] > 0).sort((a, b) => tcount[b] - tcount[a]).slice(0, 4);
  const tmax = tlist.length ? tcount[tlist[0]] : 1;
  const typeRows = tlist.length ? tlist.map(t => `<div class="hm-type-row"><span class="hm-type-name">${esc(typeOf(t).label)}</span><span class="hm-bar"><i style="width:${Math.max(8, Math.round(tcount[t] / tmax * 100))}%"></i></span><span class="hm-type-n">${tcount[t]}</span></div>`).join('') : '<div class="list-hint">暂无条目</div>';
  const aiCard = sens ? `
    <div class="hm-ai-box is-off"><svg class="ic"><use href="#i-shield"></use></svg><input type="text" disabled placeholder="敏感库已禁用外部引擎"></div>
    <div class="hm-ai-go is-off"><svg class="ic"><use href="#i-sparkle"></use></svg>敏感库 · 禁止出网</div>
    <div class="hm-ai-note">当前为敏感库「${esc(lib.name || '')}」：本地搜索、阅读、E0/E1 总结、图谱与备份不受影响。</div>` : `
    <div class="hm-ai-box"><svg class="ic"><use href="#i-search"></use></svg><input id="homeAiInput" type="text" autocomplete="off" spellcheck="false" placeholder="问问你的知识库，或粘贴链接…"><span class="hm-chip-tag">深度</span></div>
    <div class="hm-ai-sugs"><button class="hm-sug" type="button" data-ai-q="Seedream 还是 Midjourney？">Seedream 还是 Midjourney？</button><button class="hm-sug" type="button" data-ai-q="精修验收标准有哪些">精修验收标准有哪些</button></div>
    <button class="btn-black hm-ai-go" type="button" id="hmAiGo"><svg class="ic"><use href="#i-sparkle"></use></svg>开始分析</button>
    ${aiReady ? `<div class="hm-ai-note">${esc(prov)} 已连接 · 仅白名单可出网</div>` : `<div class="hm-ai-note link" id="hmAiNote" title="打开设置 → AI 大模型接入">${esc(prov)} 未连接 · 点击去设置 / 连接测试</div>`}`;
  box.innerHTML = `<div class="hm-grid">
    <div class="hm-main">
      <div class="hm-stats">
        <div class="hm-stat">
          <div class="hm-stat-top"><span class="hm-k">条目总数</span><span class="hm-more">···</span></div>
          <div class="hm-num">${esc(total.toLocaleString())}</div>
          <div class="hm-sub">${sens ? '当前库为敏感库 · 禁止出网' : (st.sensitive_items ? '其中 ' + st.sensitive_items + ' 条属于敏感库' : '当前库 · ' + esc(lib.name || ''))}</div>
          <div class="hm-actions"><button class="btn-black" type="button" id="hmImport"><svg class="ic"><use href="#i-plus"></use></svg>导入资料</button><button class="btn-line" type="button" data-go="all">查看全部</button></div>
        </div>
        <div class="hm-stat">
          <div class="hm-stat-top"><span class="hm-k">待复核总结</span><span class="hm-more">···</span></div>
          <div class="hm-num">${esc(pend)}</div>
          <div class="hm-sub">草稿 ${draft} · 已过期 ${stale} · 已确认 ${conf}</div>
          <div class="hm-actions"><button class="btn-black" type="button" data-go="review">去处理</button><button class="btn-line" type="button" data-go="all">全部条目</button></div>
        </div>
        <div class="hm-stat">
          <div class="hm-stat-top"><span class="hm-k">受保护条目</span><span class="hm-more">···</span></div>
          <div class="hm-num">${esc(wlA)}</div>
          <div class="hm-sub">生效中 ${wlA} · 已失效或待复核 ${wlO}</div>
          <div class="hm-actions"><button class="btn-black" type="button" data-go="wl">管理</button><button class="btn-line" type="button" data-go="log">日志</button></div>
        </div>
      </div>
      <div class="hm-card hm-recent">
        <div class="hm-card-head"><span class="hm-h">最近更新</span><span class="pill" title="按更新时间倒序">排序 ▾</span></div>
        ${rows}
      </div>
    </div>
    <aside class="hm-side">
      <div class="hm-side-head"><span class="hm-k">知识库概况</span><span class="hm-more">···</span></div>
      <div class="hm-black">
        <div><div class="hm-big">${cov}%</div><div class="hm-bsub">已生成总结</div><small>${withSum} / ${total} 篇</small></div>
        <svg class="hm-ring" viewBox="0 0 120 120" aria-hidden="true"><defs><linearGradient id="v5gold" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#7A4A22"></stop><stop offset=".55" stop-color="#B98A45"></stop><stop offset="1" stop-color="#DDB358"></stop></linearGradient></defs><circle class="trk" cx="60" cy="60" r="${R}"></circle><circle class="arc" cx="60" cy="60" r="${R}" stroke-dasharray="${dash} ${C.toFixed(1)}" transform="rotate(-90 60 60)"></circle></svg>
      </div>
      <div class="hm-card hm-ai">
        <div class="hm-card-head"><span class="hm-h">智能分析</span><span class="hm-more">···</span></div>
        ${aiCard}
      </div>
      <div class="hm-card hm-types">
        <div class="hm-card-head"><span class="hm-h">条目类型分布</span><span class="hm-more">···</span></div>
        ${typeRows}
      </div>
    </aside>
  </div>`;
  if ($('#hmImport')) $('#hmImport').onclick = openImportModal;
  box.querySelectorAll('[data-go]').forEach(b => b.onclick = async () => {
    const go = b.dataset.go;
    try {
      if (go === 'all') { state.onlyWl = false; switchView('library'); await loadItems(); }
      else if (go === 'review') { switchView('library'); await loadItems(); if (state.allItems && state.allItems.length) await openItem(state.allItems[0].id); }
      else if (go === 'wl') { switchView('library'); await loadItems(); state.onlyWl = true; applyItemFilter(); renderListFilters(); renderList(); updateShell(); }
      else if (go === 'log') await openLogsModal();
    } catch (e) { toast(e.message); }
  });
  box.querySelectorAll('[data-wb-item]').forEach(b => b.onclick = async () => { switchView('library'); await openItem(b.dataset.wbItem); });
  const aiGo = () => openAiModal().catch(e => toast(e.message));
  if ($('#hmAiGo')) $('#hmAiGo').onclick = () => { const q = ($('#homeAiInput') || {}).value; if (q) state.homeAiQ = q; aiGo(); };
  if ($('#hmAiNote')) $('#hmAiNote').onclick = openSettingsModal;
  box.querySelectorAll('.hm-sug').forEach(b => b.onclick = () => { const inp = $('#homeAiInput'); if (inp) inp.value = b.dataset.aiQ || ''; state.homeAiQ = b.dataset.aiQ || ''; aiGo(); });
  const aiInp = $('#homeAiInput');
  if (aiInp) aiInp.onkeydown = e => { if (e.key === 'Enter') { state.homeAiQ = aiInp.value; aiGo(); } };
}
/* ================= 关键词关系谱（1:1 复刻 原型 v5.0「关键词关系谱 v1.1」；数据走 /api/v1/graph?keyword=…） ================= */
const GX = {
  inited: false, bound: false, kw: '', rawKw: '', scope: 'all', cap: 24, lastResp: null,
  resolved: null, total: 0, truncated: false, cntIncl: 0, cntSelf: 0,
  nodes: [], edges: [], nodeEls: {}, edgeEls: {}, view: { k: 1, tx: 0, ty: 0 },
  hover: null, drag: null, raf: 0, last: null, seen: null, custom: [], tagsTable: [],
  w: 0, h: 0, reqSeq: 0, matchTimer: 0, matchSeq: 0, loading: false, loaded: false
};
const GX_DEFAULT_KW = '精修';   /* 原型默认关键词（真实库标签「精修」有 4 篇，可直接命中） */
const GX_NS = 'http://www.w3.org/2000/svg';
const GX_SCOPE_TEXT = { all: '标题 + 正文 + 标签', title: '仅标题', tag_incl: '仅标签 · 含子标签', tag_self: '仅标签 · 仅自身', tag: '仅标签 · 含子标签' };
const GX_SAMPLE_WORDS = ['白底图', '净饮机', 'Seedream'];

function gxScopeText(s) { return GX_SCOPE_TEXT[s] || GX_SCOPE_TEXT.all; }
function gxTruncate(s, max) { const arr = Array.from(String(s == null ? '' : s)); return arr.length > max ? arr.slice(0, max).join('') + '…' : arr.join(''); }
/* 仅解析输入前缀（决定检索范围与提示文案）；关键词是否命中标签、命中多少由服务端返回 */
function gxResolveLocal(raw) {
  let s = String(raw == null ? '' : raw).trim(), scope = '', kw = s;
  if (/^tag:=/.test(s)) { scope = 'tag_self'; kw = s.slice(5); }
  else if (/^tag:/.test(s)) { scope = 'tag_incl'; kw = s.slice(4); }
  else if (/^title:/.test(s)) { scope = 'title'; kw = s.slice(6); }
  else if (/^#/.test(s)) { scope = 'tag_incl'; kw = s.slice(1); }
  kw = kw.trim().replace(/\s+/g, ' ').slice(0, 24);
  return { kw, scope };
}
function gxUrl(raw, scope, cap) {
  return '/graph?library_id=' + encodeURIComponent(state.curLib || '') +
    '&keyword=' + encodeURIComponent(raw || '') + '&scope=' + encodeURIComponent(scope || 'all') +
    '&cap=' + encodeURIComponent(cap || 24);
}
function gxSvgEl(tag, attrs, text) {
  const e = document.createElementNS(GX_NS, tag);
  if (attrs) Object.keys(attrs).forEach(k => e.setAttribute(k, attrs[k]));
  if (text != null) e.textContent = text;
  return e;
}
function gxMatchText(d) {
  const loc = gxResolveLocal(d.raw != null ? d.raw : '');
  let txt = d.total ? ('找到 ' + d.total + ' 个匹配「' + d.keyword + '」的文件' + (d.truncated ? '，图谱显示前 ' + d.cap + ' 个' : ''))
    : ('没有文件匹配「' + d.keyword + '」（' + d.scope_text + '）');
  if (d.resolved && d.resolved.kind === 'tag' && d.resolved.tag) txt += ' · 标签 #' + d.resolved.tag.name + (d.resolved.alias ? '（别名解析）' : '');
  else if (loc.scope) txt += ' · 未建为标签，按自由词匹配';
  return txt;
}
/* 布局：中心关键词 + 外围文件，按标题宽度加权分配角度（星形放射，射线不交叉） */
function graphLayout(w, h) {
  const nodes = GX.nodes || []; if (!nodes.length) return;
  const cx = Math.round(w / 2), cy = Math.round(h / 2);
  nodes[0].x = cx; nodes[0].y = cy;
  const files = nodes.slice(1); const n = files.length;
  if (!n) return;
  const maxR = Math.max(140, Math.min(w / 2 - 140, h / 2 - 78));
  const ring = (arr, R, startAng) => {
    if (!arr.length) return;
    const weights = arr.map(f => 74 + Math.min(Array.from(String(f.title || '')).length, 14) * 7);
    const sum = weights.reduce((a, b) => a + b, 0) || 1;
    let ang = startAng;
    arr.forEach((f, i) => {
      const share = Math.PI * 2 * weights[i] / sum;
      const a = ang + share / 2;
      f.x = cx + Math.cos(a) * R; f.y = cy + Math.sin(a) * R;
      ang += share;
    });
  };
  if (n <= 9) {
    const R = Math.min(maxR, Math.max(170, 150 + n * 16));
    ring(files, R, -Math.PI / 2);
  } else {
    const outerN = Math.ceil(n * 0.6);
    const outer = files.slice(0, outerN), inner = files.slice(outerN);
    const Rout = Math.min(maxR, 210 + (n - 10) * 6);
    const Rin = Math.max(118, Math.round(Rout * 0.55));
    ring(outer, Rout, -Math.PI / 2);
    ring(inner, Rin, -Math.PI / 2 + Math.PI / Math.max(inner.length, 1));
  }
}
function graphLabelPos(nd, w, h) {
  if (nd.y < (h / 2 - 6)) return { x: 0, y: -(nd.r + 11), anchor: 'middle' };
  if (nd.y > (h - 96)) {
    return nd.x <= (w / 2) ? { x: nd.r + 10, y: 4, anchor: 'start' } : { x: -(nd.r + 10), y: 4, anchor: 'end' };
  }
  return { x: 0, y: nd.r + 18, anchor: 'middle' };
}
function graphEdgeXY(a, b) {
  const dx = b.x - a.x, dy = b.y - a.y; const d = Math.hypot(dx, dy) || 1;
  const r1 = a.r + 1, r2 = b.r + 1;
  return { x1: a.x + dx / d * r1, y1: a.y + dy / d * r1, x2: b.x - dx / d * r2, y2: b.y - dy / d * r2 };
}
function graphTipHide() { const t = $('#graphTip'); if (t) t.hidden = true; }
function graphShowTip(nd, cx, cy) {
  const tip = $('#graphTip'), stage = $('#graphStage'); if (!tip || !stage) return;
  let html = '';
  if (nd.kind === 'kw') {
    html = '<div class="gt-title">关键词 · ' + esc(nd.title) + '</div>' +
      '<div class="gt-hit">包含该关键词的文件：<b>' + (GX.total || 0) + '</b> 个' + (GX.truncated ? '（图谱仅显示前 ' + (GX.nodes.length - 1) + ' 个）' : '') + '</div>' +
      '<div class="gt-meta">拖动中心节点可移动整张图；拖动外围节点可单独调整位置。</div>';
  } else {
    const it = nd.meta || {}; const m = it; const bits = [];
    if (m.title_count) bits.push('标题命中 ' + m.title_count + ' 次');
    if (m.tag_hit) bits.push('标签命中 ' + m.tag_hit + ' 个');
    if (m.body_count) bits.push('正文命中 ' + m.body_count + ' 次');
    const typeLabel = (TYPES[it.type] && TYPES[it.type].label) || it.type || '文件';
    const metaBits = [];
    if (it.category) metaBits.push(esc(it.category));
    if (it.tags && it.tags.length) metaBits.push('#' + it.tags.slice(0, 4).map(esc).join(' #'));
    html = '<div class="gt-title">' + esc(it.title) + '</div>' +
      '<div class="gt-meta">' + esc(typeLabel) + (metaBits.length ? ' · ' + metaBits.join(' · ') : '') + '</div>' +
      '<div class="gt-hit">' + (bits.length ? bits.join(' · ') : '命中关键词') + '</div>' +
      '<div class="gt-meta">点击打开条目 · 拖动可调整位置</div>';
  }
  tip.innerHTML = html; tip.hidden = false;
  const sr = stage.getBoundingClientRect();
  const tw = tip.offsetWidth || 240, th = tip.offsetHeight || 80;
  let x = cx - sr.left + 16, y = cy - sr.top + 16;
  if (x + tw > sr.width - 10) x = cx - sr.left - tw - 14;
  if (y + th > sr.height - 10) y = cy - sr.top - th - 14;
  tip.style.left = Math.max(8, Math.round(x)) + 'px';
  tip.style.top = Math.max(8, Math.round(y)) + 'px';
}
function graphSetHover(nid) {
  if (GX.hover === nid) return;
  GX.hover = nid;
  const nodes = GX.nodes || [], edges = GX.edges || [];
  const adj = {};
  edges.forEach(ed => { if (ed.a === nid) adj[ed.b] = 1; if (ed.b === nid) adj[ed.a] = 1; });
  nodes.forEach(nd => {
    const g = GX.nodeEls && GX.nodeEls[nd.id]; if (!g) return;
    const on = nd.id === nid, near = !!nid && !!adj[nd.id];
    g.classList.toggle('hot', on);
    g.classList.toggle('dim', !!nid && !on && !near);
  });
  edges.forEach(ed => {
    const line = GX.edgeEls && GX.edgeEls[ed.a + '|' + ed.b]; if (!line) return;
    const on = !!nid && (ed.a === nid || ed.b === nid);
    line.classList.toggle('hot', on);
    line.classList.toggle('dim', !!nid && !on);
  });
}
function graphApplyView() {
  const vp = $('#gViewport'); if (!vp) return;
  vp.setAttribute('transform', 'translate(' + GX.view.tx.toFixed(2) + ',' + GX.view.ty.toFixed(2) + ') scale(' + GX.view.k.toFixed(4) + ')');
  const z = $('#graphZoomTxt'); if (z) z.textContent = Math.round(GX.view.k * 100) + '%';
}
function graphZoomBy(f) {
  const st = $('#graphStage'); if (!st) return;
  const mx = st.clientWidth / 2, my = st.clientHeight / 2;
  const k0 = GX.view.k, k1 = Math.min(2.4, Math.max(0.45, k0 * f));
  if (k1 === k0) return;
  GX.view.tx = mx - (mx - GX.view.tx) * (k1 / k0);
  GX.view.ty = my - (my - GX.view.ty) * (k1 / k0);
  GX.view.k = k1;
  graphApplyView();
}
function graphFit() {
  const st = $('#graphStage'); if (!st || !GX.nodes.length) return;
  const w = st.clientWidth || 900, h = st.clientHeight || 600;
  let minX = 1e9, minY = 1e9, maxX = -1e9, maxY = -1e9;
  const acc = (x1, y1, x2, y2) => { minX = Math.min(minX, x1); minY = Math.min(minY, y1); maxX = Math.max(maxX, x2); maxY = Math.max(maxY, y2); };
  GX.nodes.forEach(nd => {
    acc(nd.x - nd.r, nd.y - nd.r, nd.x + nd.r, nd.y + nd.r);
    const kw = nd.kind === 'kw';
    const lp = kw ? { x: 0, y: nd.r + 24, anchor: 'middle' } : graphLabelPos(nd, w, h);
    const maxCh = kw ? 12 : 14;
    const lw = Math.min(Array.from(String(nd.title || '')).length, maxCh) * (kw ? 15 : 12) + 14;
    const lx = nd.x + lp.x, ly = nd.y + lp.y;
    if (lp.anchor === 'middle') acc(lx - lw / 2, ly - 14, lx + lw / 2, ly + 6);
    else if (lp.anchor === 'start') acc(lx, ly - 14, lx + lw, ly + 6);
    else acc(lx - lw, ly - 14, lx, ly + 6);
  });
  const padX = 34, padTop = 64, padBottom = 28;
  const bw = Math.max(1, maxX - minX), bh = Math.max(1, maxY - minY);
  const k = Math.min(1, Math.max(0.45, Math.min((w - padX * 2) / bw, (h - padTop - padBottom) / bh)));
  GX.view.k = k;
  GX.view.tx = (w - bw * k) / 2 - minX * k;
  GX.view.ty = padTop + (h - padTop - padBottom - bh * k) / 2 - minY * k;
  graphApplyView();
}
function graphUpdateNode(id) {
  const nd = (GX.nodes || []).find(x => x.id === id); if (!nd) return;
  const g = GX.nodeEls && GX.nodeEls[id];
  if (g) {
    g.setAttribute('transform', 'translate(' + nd.x.toFixed(1) + ',' + nd.y.toFixed(1) + ')');
    if (nd.kind === 'file') {
      const label = g.querySelector('.glabel');
      if (label) {
        const lp = graphLabelPos(nd, GX.w, GX.h);
        label.setAttribute('x', lp.x); label.setAttribute('y', lp.y); label.setAttribute('text-anchor', lp.anchor);
      }
    }
  }
  const byId = {}; GX.nodes.forEach(x => { byId[x.id] = x; });
  (GX.edges || []).forEach(ed => {
    if (ed.a !== id && ed.b !== id) return;
    const line = GX.edgeEls && GX.edgeEls[ed.a + '|' + ed.b]; if (!line) return;
    const p = graphEdgeXY(byId[ed.a], byId[ed.b]);
    line.setAttribute('x1', p.x1.toFixed(1)); line.setAttribute('y1', p.y1.toFixed(1));
    line.setAttribute('x2', p.x2.toFixed(1)); line.setAttribute('y2', p.y2.toFixed(1));
  });
}
function graphDraw() {
  const stage = $('#graphStage'); if (!stage) return;
  const w = stage.clientWidth || 900, h = stage.clientHeight || 600;
  GX.w = w; GX.h = h;
  const gE = $('#gEdges'), gN = $('#gNodes'), empty = $('#graphEmpty'), status = $('#graphStatus');
  if (!gE || !gN) return;
  gE.innerHTML = ''; gN.innerHTML = '';
  GX.nodeEls = {}; GX.edgeEls = {}; GX.hover = null;
  graphTipHide();
  const nodes = GX.nodes || [];
  if (!nodes.length || !nodes.some(n => n.kind === 'file')) {
    empty.hidden = false;
    if (GX.loading && !GX.loaded) {
      empty.innerHTML = '<div class="ge-ic"><svg class="ic"><use href="#i-graph"/></svg></div>' +
        '<h3>正在检索「' + esc(GX.kw) + '」…</h3>' +
        '<p>正在本地库中匹配标题、标签与正文（不出网）。</p>';
      status.innerHTML = '<span>关键词 <b>' + esc(GX.kw || '—') + '</b></span><span class="sep"></span><span>检索中…</span>';
      graphApplyView();
      return;
    }
    empty.innerHTML = '<div class="ge-ic"><svg class="ic"><use href="#i-graph"/></svg></div>' +
      '<h3>没有找到包含「' + esc(GX.kw) + '」的文件</h3>' +
      '<p>请检查关键词是否写对，或换一个更短的词；也可以换个检索范围（当前：<b>' + esc(gxScopeText(GX.scope)) + '</b>）。等资料入库后再试也可以。</p>';
    status.innerHTML = '<span>关键词 <b>' + esc(GX.kw || '—') + '</b></span><span class="sep"></span><span>关联文件 <b>0</b> 个</span><span class="sep"></span><span>' + esc(gxScopeText(GX.scope)) + '</span>';
    graphApplyView();
    return;
  }
  empty.hidden = true;
  graphLayout(w, h);
  const byId = {}; nodes.forEach(nd => { byId[nd.id] = nd; });
  GX.edges.forEach(ed => {
    const a = byId[ed.a], b = byId[ed.b]; if (!a || !b) return;
    const p = graphEdgeXY(a, b);
    const line = gxSvgEl('line', { class: 'gedge' + (ed.dashed ? ' dashed' : ''), x1: p.x1.toFixed(1), y1: p.y1.toFixed(1), x2: p.x2.toFixed(1), y2: p.y2.toFixed(1), 'data-a': ed.a, 'data-b': ed.b });
    gE.appendChild(line);
    GX.edgeEls[ed.a + '|' + ed.b] = line;
  });
  const nFiles = nodes.length - 1;
  const labelMax = nFiles > 12 ? 10 : 14;
  nodes.forEach(nd => {
    const g = gxSvgEl('g', {
      class: 'gnode' + (nd.kind === 'kw' ? ' kw' : ''),
      'data-nid': nd.id,
      'data-type': nd.kind === 'kw' ? 'kw' : (nd.type || 'md'),
      transform: 'translate(' + nd.x.toFixed(1) + ',' + nd.y.toFixed(1) + ')'
    });
    if (nd.kind === 'kw') {
      g.appendChild(gxSvgEl('circle', { class: 'gkw-ring', r: (nd.r + 13).toFixed(1) }));
      g.appendChild(gxSvgEl('circle', { class: 'gkw-dot', r: nd.r }));
      g.appendChild(gxSvgEl('use', { href: '#i-hash', class: 'gkw-ic', x: -9, y: -9, width: 18, height: 18 }));
      g.appendChild(gxSvgEl('text', { class: 'gkw-label', x: 0, y: nd.r + 24, 'text-anchor': 'middle' }, gxTruncate(nd.title, 12)));
    } else {
      g.appendChild(gxSvgEl('circle', { class: 'gdot', r: nd.r }));
      g.appendChild(gxSvgEl('circle', { class: 'gdot-fill', r: 3.4 }));
      const lp = graphLabelPos(nd, w, h);
      g.appendChild(gxSvgEl('text', { class: 'glabel', x: lp.x, y: lp.y, 'text-anchor': lp.anchor }, gxTruncate(nd.title, labelMax)));
    }
    gN.appendChild(g);
    GX.nodeEls[nd.id] = g;
  });
  status.innerHTML = '<span>关键词 <b>' + esc(GX.kw) + '</b></span><span class="sep"></span><span>关联文件 <b>' + GX.total + '</b> 个' + (GX.truncated ? '（显示前 ' + nFiles + ' 个）' : '') + '</span><span class="sep"></span><span>' + esc(gxScopeText(GX.scope)) + '</span><span class="sep"></span><span>悬停看全称 · 点击文件打开 · 拖动节点调整</span>';
  graphApplyView();
}
function graphChipsList() {
  const out = [];
  (GX.custom || []).forEach(c => out.push({ kw: c.kw, isNew: true, cnt: null }));
  (GX.tagsTable || []).slice(0, 12).forEach(t => out.push({ kw: t.name, cnt: t.self, tag: true }));
  GX_SAMPLE_WORDS.forEach(k => { if (!out.some(x => x.kw.toLowerCase() === k.toLowerCase())) out.push({ kw: k, cnt: null }); });
  return out.slice(0, 18);
}
function renderGraphChips() {
  const box = $('#graphChips'); if (!box) return;
  const cur = String((GX.rawKw || GX.kw) || '').toLowerCase();
  box.innerHTML = graphChipsList().map(c => '<button class="gchip' + (c.kw.toLowerCase() === cur ? ' on' : '') + '" data-gkw="' + esc(c.kw) + '" title="' + (c.tag ? '标签 · 含子标签 ' + c.cnt + ' 篇 · 仅自身 ' + c.cnt + ' 篇' : (c.isNew ? '本次会话新建的关键词（尚未建为标签）' : '自由关键词')) + '">' + (c.tag ? '#' : '') + esc(c.kw) + (c.tag ? '<span class="new">' + c.cnt + '</span>' : '') + (c.isNew ? '<span class="new">新建</span>' : '') + '</button>').join('');
}
function updateGraphMatch() {
  const input = $('#graphKw'), m = $('#graphMatch'); if (!m) return;
  const raw = input ? input.value : '';
  const clr = $('#graphKwClear'); if (clr) clr.hidden = !raw;
  const loc = gxResolveLocal(raw);
  clearTimeout(GX.matchTimer);
  if (!loc.kw) { m.textContent = ''; return; }
  const scope = loc.scope || ($('#graphScope') && $('#graphScope').value) || 'all';
  const lr = GX.lastResp;
  if (lr && String(lr.raw || '') === String(raw).trim() && lr.scope === scope) { m.textContent = gxMatchText(lr); return; }
  m.textContent = '检索中…';
  GX.matchTimer = setTimeout(async () => {
    const seq = ++GX.matchSeq;
    try {
      const d = await api(gxUrl(raw, scope, GX.cap));
      if (seq === GX.matchSeq) m.textContent = gxMatchText(d);
    } catch (e) { if (seq === GX.matchSeq) m.textContent = '检索失败：' + e.message; }
  }, 180);
}
function graphSkeleton() {
  return `
  <div class="graph-head">
    <div class="graph-head-l">
      <h1 class="graph-title">关键词关系谱</h1>
      <p class="graph-sub">以关键词或标签为中心节点，放射状连接包含它的文件；<b>虚线边</b>＝仅标签命中（标题与正文都没出现）。输入 <code>#标签</code> / <code>tag:标签</code> / <code>tag:=标签</code> / <code>title:词</code> 可指定匹配方式。</p>
    </div>
    <div class="graph-form">
      <div class="graph-kw">
        <svg class="ic"><use href="#i-hash"/></svg>
        <input id="graphKw" maxlength="30" placeholder="关键词或 #标签，如：精修 / #验收" autocomplete="off" spellcheck="false" aria-label="关键词">
        <button class="gclear" id="graphKwClear" hidden title="清空"><svg class="ic"><use href="#i-close"/></svg></button>
      </div>
      <select class="graph-scope" id="graphScope" title="检索范围" aria-label="检索范围">
        <option value="all">标题 + 正文 + 标签</option>
        <option value="title">仅标题</option>
        <option value="tag_incl">仅标签 · 含子标签</option>
        <option value="tag_self">仅标签 · 仅自身</option>
      </select>
      <button class="btn btn-soft" id="graphGo"><svg class="ic"><use href="#i-graph"/></svg><span>生成图谱</span></button>
    </div>
  </div>
  <div class="graph-bar"><span class="g-label">试试</span><span id="graphChips" style="display:contents"></span><span class="graph-match" id="graphMatch"></span>
    <span class="g-label" style="margin-left:auto">显示上限</span>
    <select id="graphCap" class="graph-scope" style="height:26px" title="图谱节点显示上限（24–60）">
      <option value="24">24 个</option><option value="36">36 个</option><option value="60">60 个</option>
    </select>
  </div>
  <div class="graph-stage" id="graphStage" aria-label="关键词关系谱画布">
    <svg class="graph-svg" id="graphSvg" role="img" aria-label="关键词关系谱"><g id="gViewport"><g id="gEdges"></g><g id="gNodes"></g></g></svg>
    <div class="graph-tools">
      <button class="gtool wide" data-gact="fit" title="适应画布（双击空白处同效）"><svg class="ic"><use href="#i-search"/></svg>适应</button>
      <button class="gtool wide" data-gact="relayout" title="重新按放射状均匀布局"><svg class="ic"><use href="#i-refresh"/></svg>重新布局</button>
      <button class="gtool wide" data-gact="export-svg" title="把当前图谱导出为矢量 SVG"><svg class="ic"><use href="#i-download"/></svg>导出 SVG</button>
      <button class="gtool wide" data-gact="export-png" title="把当前图谱导出为 2x 位图 PNG"><svg class="ic"><use href="#i-download"/></svg>导出 PNG</button>
    </div>
    <div class="graph-zoom">
      <button data-gact="zoom-out" title="缩小（−）" aria-label="缩小">−</button>
      <span id="graphZoomTxt">100%</span>
      <button data-gact="zoom-in" title="放大（+）" aria-label="放大">+</button>
    </div>
    <div class="graph-status" id="graphStatus"></div>
    <div class="graph-empty" id="graphEmpty" hidden></div>
    <div class="graph-tip" id="graphTip" hidden></div>
  </div>`;
}
function renderGraphView() {
  const wrap = $('#graphWrap'); if (!wrap) return;
  if (!GX.bound) { wrap.innerHTML = graphSkeleton(); GX.bound = true; bindGraphWrap(); }
  const input = $('#graphKw'); if (input && document.activeElement !== input) input.value = GX.rawKw || GX.kw || '';
  const scopeSel = $('#graphScope'); if (scopeSel) scopeSel.value = (GX.scope === 'tag' ? 'tag_incl' : GX.scope) || 'all';
  const capSel = $('#graphCap'); if (capSel) capSel.value = String(GX.cap);
  renderGraphChips();
  graphDraw();
  updateGraphMatch();
  const clr = $('#graphKwClear'); if (clr) clr.hidden = !(GX.kw || '');
  const st = $('#graphStatus'), r = GX.resolved;
  if (st && r) {
    if (r.kind === 'tag' && r.tag) st.insertAdjacentHTML('beforeend', '<span class="sep"></span><span>标签 <b>#' + esc(r.tag.name) + '</b> · 含子标签 <b>' + (GX.cntIncl || 0) + '</b> 篇 · 仅自身 <b>' + (GX.cntSelf || 0) + '</b> 篇' + (r.alias ? ' · 经别名' : '') + '</span>');
    else st.insertAdjacentHTML('beforeend', '<span class="sep"></span><span>自由关键词（尚未建为标签）</span>');
  }
}
async function loadGraphView() {
  const wrap = $('#graphWrap'); if (!wrap) return;
  if (!GX.bound) { wrap.innerHTML = graphSkeleton(); GX.bound = true; bindGraphWrap(); }
  if (!GX.inited) {
    GX.inited = true; GX.seen = GX.seen || {};
    GX.kw = GX_DEFAULT_KW; GX.rawKw = GX_DEFAULT_KW; GX.scope = 'all';
    GX.seen[GX_DEFAULT_KW.toLowerCase()] = 1;
    GX.loading = true; GX.loaded = false;
    renderGraphView();
    await graphRun(GX_DEFAULT_KW, 'all', { raw: GX_DEFAULT_KW, silentRun: true });
  } else {
    await graphRun(GX.rawKw || GX.kw || GX_DEFAULT_KW, GX.scope || 'all', { raw: GX.rawKw || GX.kw || GX_DEFAULT_KW, silentRun: true });
  }
}
async function graphRun(kw, scope, opt) {
  opt = opt || {};
  const raw = opt.raw != null ? String(opt.raw) : String(kw == null ? '' : kw);
  const seq = ++GX.reqSeq;
  GX.loading = true;
  let d;
  try { d = await api(gxUrl(raw, scope, GX.cap)); }
  catch (e) { if (seq === GX.reqSeq) { GX.loading = false; toast('关系谱检索失败：' + e.message); } return null; }
  if (seq !== GX.reqSeq) return null;
  GX.loading = false; GX.loaded = true;
  GX.lastResp = d;
  GX.tagsTable = d.tags || [];
  GX.rawKw = raw; GX.kw = d.keyword || ''; GX.scope = d.scope || scope || 'all'; GX.cap = d.cap || GX.cap;
  GX.resolved = d.resolved || { kind: 'free', tag: null, alias: false };
  GX.total = d.total || 0; GX.truncated = !!d.truncated;
  GX.cntIncl = (d.counts && d.counts.incl) || 0; GX.cntSelf = (d.counts && d.counts.self) || 0;
  const hits = d.hits || [];
  const centerTitle = GX.resolved.kind === 'tag' && GX.resolved.tag ? ('#' + GX.resolved.tag.name) : GX.kw;
  GX.nodes = [{ id: 'kw', kind: 'kw', label: centerTitle, title: centerTitle, x: 0, y: 0, r: 30 }];
  hits.forEach(h => GX.nodes.push({ id: h.id, kind: 'file', label: h.title, title: h.title, x: 0, y: 0, r: 11, type: h.type || 'md', meta: h }));
  GX.edges = hits.map(h => ({ a: 'kw', b: h.id, dashed: !!h.only_tag }));
  GX.view = { k: 1, tx: 0, ty: 0 }; GX.hover = null;
  renderGraphView();
  return d;
}
async function graphSubmit() {
  const input = $('#graphKw'); if (!input) return;
  const raw = input.value || '';
  const loc = gxResolveLocal(raw);
  if (!loc.kw) { toast('请输入一个关键词或标签（如 #精修）'); input.focus(); return; }
  const selScope = ($('#graphScope') && $('#graphScope').value) || 'all';
  const scope = loc.scope || selScope;
  const d = await graphRun(loc.kw, scope, { raw: String(raw || '').trim() });
  input.blur();
  if (!d) return;
  if (loc.scope && $('#graphScope')) $('#graphScope').value = loc.scope;
  const seen = GX.seen || (GX.seen = {});
  const key = String(d.keyword || loc.kw).toLowerCase();
  const isNew = !(d.resolved && d.resolved.kind === 'tag') && !seen[key];
  seen[key] = 1;
  if (isNew) {
    GX.custom = (GX.custom || []).filter(c => c.kw.toLowerCase() !== key);
    GX.custom.unshift({ kw: d.keyword || loc.kw, at: Date.now() });
    if (GX.custom.length > 8) GX.custom.length = 8;
    renderGraphChips();
  }
}
async function graphOpenFile(id) {
  if (!id) return;
  try {
    state.view = 'library';
    setWorkspaceMode(); updateShell();
    if (!(state.allItems || []).length) await loadItems();
    applyItemFilter(); renderListFilters(); renderList();
    await openItem(id);
  } catch (e) { toast(e.message); }
}
function graphMoveTick() {
  GX.raf = 0;
  const d = GX.drag, last = GX.last; if (!d || !last) return;
  const mx = last.x, my = last.y;
  if (d.kind === 'pan') {
    GX.view.tx = d.ox + (mx - d.sx); GX.view.ty = d.oy + (my - d.sy);
    if (Math.hypot(mx - d.sx, my - d.sy) > 3) d.moved = true;
    graphApplyView();
  } else {
    const nd = (GX.nodes || []).find(x => x.id === d.id); if (!nd) return;
    const dx = (mx - d.sx) / GX.view.k, dy = (my - d.sy) / GX.view.k;
    if (Math.hypot(mx - d.sx, my - d.sy) > 4) d.moved = true;
    nd.x = d.ox + dx; nd.y = d.oy + dy;
    graphUpdateNode(d.id);
  }
}
function graphEndDrag(e) {
  const d = GX.drag; if (!d) return;
  if (GX.raf) { cancelAnimationFrame(GX.raf); GX.raf = 0; graphMoveTick(); }
  GX.drag = null;
  const st = $('#graphStage');
  if (st) {
    st.classList.remove('panning');
    st.querySelectorAll('.gnode.drag').forEach(x => x.classList.remove('drag'));
    try { st.releasePointerCapture(e.pointerId); } catch (_) {}
  }
  if (d.kind === 'node' && !d.moved) {
    const nd = (GX.nodes || []).find(x => x.id === d.id);
    if (nd && nd.kind === 'file') graphOpenFile(nd.id);
  }
}
function bindGraphStage() {
  const st = $('#graphStage'); if (!st || st.dataset.bound) return;
  st.dataset.bound = '1';
  st.addEventListener('pointerdown', e => {
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    const g = e.target.closest ? e.target.closest('.gnode') : null;
    if (g) {
      const nd = (GX.nodes || []).find(x => x.id === g.dataset.nid); if (!nd) return;
      e.preventDefault();
      GX.drag = { kind: 'node', id: nd.id, sx: e.clientX, sy: e.clientY, ox: nd.x, oy: nd.y, moved: false };
      g.classList.add('drag'); st.classList.add('panning'); graphTipHide();
      try { st.setPointerCapture(e.pointerId); } catch (_) {}
      return;
    }
    if (e.target.closest && e.target.closest('.graph-tools, .graph-zoom, .graph-empty')) return;
    if (!GX.nodes || !GX.nodes.length) return;
    e.preventDefault();
    GX.drag = { kind: 'pan', sx: e.clientX, sy: e.clientY, ox: GX.view.tx, oy: GX.view.ty, moved: false };
    st.classList.add('panning'); graphTipHide();
    try { st.setPointerCapture(e.pointerId); } catch (_) {}
  });
  st.addEventListener('pointermove', e => {
    if (GX.drag) {
      GX.last = { x: e.clientX, y: e.clientY };
      if (!GX.raf) GX.raf = requestAnimationFrame(graphMoveTick);
      return;
    }
    const g = e.target.closest ? e.target.closest('.gnode') : null;
    if (g && GX.nodes && GX.nodes.length) {
      const nd = GX.nodes.find(x => x.id === g.dataset.nid);
      if (nd) { graphSetHover(nd.id); graphShowTip(nd, e.clientX, e.clientY); return; }
    }
    if (GX.hover) { graphSetHover(null); graphTipHide(); }
  });
  st.addEventListener('pointerup', graphEndDrag);
  st.addEventListener('pointercancel', graphEndDrag);
  st.addEventListener('pointerleave', () => { if (!GX.drag && GX.hover) { graphSetHover(null); graphTipHide(); } });
  st.addEventListener('wheel', e => {
    e.preventDefault();
    const stEl = e.currentTarget;
    const rect = stEl.getBoundingClientRect();
    const mx = e.clientX - rect.left, my = e.clientY - rect.top;
    const dy = e.deltaMode === 1 ? e.deltaY * 32 : e.deltaY;
    const k0 = GX.view.k;
    const k1 = Math.min(2.4, Math.max(0.45, k0 * Math.exp(-dy * 0.0015)));
    if (k1 === k0) return;
    GX.view.tx = mx - (mx - GX.view.tx) * (k1 / k0);
    GX.view.ty = my - (my - GX.view.ty) * (k1 / k0);
    GX.view.k = k1;
    graphApplyView();
  }, { passive: false });
  st.addEventListener('dblclick', e => {
    if (e.target.closest && e.target.closest('.gnode')) return;
    if (e.target.closest && e.target.closest('.graph-tools, .graph-zoom')) return;
    graphFit();
  });
  st.addEventListener('click', e => {
    const b = e.target.closest ? e.target.closest('[data-gact]') : null; if (!b) return;
    const act = b.dataset.gact;
    if (act === 'fit') graphFit();
    else if (act === 'relayout') { GX.view = { k: 1, tx: 0, ty: 0 }; graphDraw(); toast('已按放射状重新均匀布局'); }
    else if (act === 'zoom-in') graphZoomBy(1.2);
    else if (act === 'zoom-out') graphZoomBy(1 / 1.2);
    else if (act === 'export-svg') graphExport('svg');
    else if (act === 'export-png') graphExport('png');
  });
}
function bindGraphWrap() {
  const wrap = $('#graphWrap'); if (!wrap) return;
  wrap.addEventListener('click', e => {
    if (e.target.closest('#graphGo')) { graphSubmit(); return; }
    if (e.target.closest('#graphKwClear')) { const i = $('#graphKw'); if (i) { i.value = ''; updateGraphMatch(); i.focus(); } return; }
    const chip = e.target.closest('[data-gkw]');
    if (chip) { const i = $('#graphKw'); if (i) i.value = chip.dataset.gkw; graphSubmit(); return; }
  });
  wrap.addEventListener('input', e => { if (e.target && e.target.id === 'graphKw') updateGraphMatch(); });
  wrap.addEventListener('change', e => {
    if (!e.target) return;
    if (e.target.id === 'graphScope') updateGraphMatch();
    else if (e.target.id === 'graphCap') {
      GX.cap = +e.target.value || 24;
      graphRun(GX.kw, GX.scope, { silentRun: true, raw: GX.rawKw }).then(() => toast('图谱显示上限已设为 ' + GX.cap + ' 个'));
    }
  });
  wrap.addEventListener('keydown', e => {
    if (e.target && e.target.id === 'graphKw' && e.key === 'Enter') { e.preventDefault(); graphSubmit(); }
  });
  bindGraphStage();
  document.addEventListener('keydown', e => {
    if (state.view !== 'graph') return;
    if ($('#modalRoot') && $('#modalRoot').children.length) return;
    const tag = (e.target && e.target.tagName) || '';
    if (/^(INPUT|SELECT|TEXTAREA)$/.test(tag)) return;
    if (e.key === '+' || e.key === '=') { e.preventDefault(); graphZoomBy(1.2); }
    else if (e.key === '-' || e.key === '_') { e.preventDefault(); graphZoomBy(1 / 1.2); }
    else if (e.key === '0') { e.preventDefault(); graphFit(); }
  });
  let rz = 0;
  window.addEventListener('resize', () => {
    if (state.view !== 'graph') return;
    clearTimeout(rz);
    rz = setTimeout(() => { if (state.view === 'graph' && GX.bound) { GX.view = { k: 1, tx: 0, ty: 0 }; graphDraw(); } }, 160);
  });
}
/* ── 导出 SVG / PNG（与原型 v5「关键词关系谱 v1.1」一致） ── */
function graphSvgString() {
  const st = $('#graphStage'); if (!st) return '';
  const w = st.clientWidth || 900, h = st.clientHeight || 600;
  const nodes = GX.nodes || []; const byId = {}; nodes.forEach(n => byId[n.id] = n);
  const escXml = t => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  let s = '<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="' + w + '" height="' + h + '" viewBox="0 0 ' + w + ' ' + h + '" font-family="Microsoft YaHei, Segoe UI, sans-serif">';
  s += '<rect width="' + w + '" height="' + h + '" fill="#F9F9F7"/>';
  (GX.edges || []).forEach(ed => {
    const a = byId[ed.a], b = byId[ed.b]; if (!a || !b) return;
    const p = graphEdgeXY(a, b);
    s += '<line x1="' + p.x1.toFixed(1) + '" y1="' + p.y1.toFixed(1) + '" x2="' + p.x2.toFixed(1) + '" y2="' + p.y2.toFixed(1) + '" stroke="' + (ed.dashed ? '#9C9C94' : '#CFCFC9') + '" stroke-width="1.1"' + (ed.dashed ? ' stroke-dasharray="4 3"' : '') + '/>';
  });
  nodes.forEach(nd => {
    if (nd.kind === 'kw') {
      s += '<circle cx="' + nd.x.toFixed(1) + '" cy="' + nd.y.toFixed(1) + '" r="' + (nd.r + 13) + '" fill="none" stroke="#D3DAD8"/><circle cx="' + nd.x.toFixed(1) + '" cy="' + nd.y.toFixed(1) + '" r="' + nd.r + '" fill="#2E4642"/>';
      s += '<text x="' + nd.x.toFixed(1) + '" y="' + (nd.y + nd.r + 24).toFixed(1) + '" text-anchor="middle" font-size="14" font-weight="600" fill="#1B1B19">' + escXml(gxTruncate(nd.title, 12)) + '</text>';
    } else {
      const lp = graphLabelPos(nd, w, h);
      s += '<circle cx="' + nd.x.toFixed(1) + '" cy="' + nd.y.toFixed(1) + '" r="' + nd.r + '" fill="#FFFFFF" stroke="#CFCFC9"/><circle cx="' + nd.x.toFixed(1) + '" cy="' + nd.y.toFixed(1) + '" r="3.4" fill="#54544E"/>';
      s += '<text x="' + (nd.x + lp.x).toFixed(1) + '" y="' + (nd.y + lp.y).toFixed(1) + '" text-anchor="' + lp.anchor + '" font-size="12" fill="#33332F">' + escXml(gxTruncate(nd.title, 14)) + '</text>';
    }
  });
  s += '</svg>';
  return s;
}
function gxDownloadBlob(blob, name) {
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name;
  document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
function graphExport(kind) {
  const nodes = GX.nodes || [];
  if (!nodes.some(n => n.kind === 'file')) { toast('当前图谱没有可导出的节点'); return; }
  const svg = graphSvgString();
  const fname = '归墟图谱_' + String(GX.kw || '关键词').replace(/[\\/:*?"<>|#]/g, '_') + (GX.scope !== 'all' ? '_' + (GX.scope === 'title' ? '仅标题' : GX.scope === 'tag_self' ? '仅标签自身' : '仅标签') : '') + '.' + kind;
  if (kind === 'svg') {
    gxDownloadBlob(new Blob([svg], { type: 'image/svg+xml;charset=utf-8' }), fname);
    toast('已导出 ' + fname); return;
  }
  const img = new Image();
  const url = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml;charset=utf-8' }));
  img.onload = () => {
    const st = $('#graphStage'); const w = st.clientWidth || 900, h = st.clientHeight || 600, sc = 2;
    const cv = document.createElement('canvas'); cv.width = w * sc; cv.height = h * sc;
    const cx = cv.getContext('2d'); cx.fillStyle = '#F9F9F7'; cx.fillRect(0, 0, cv.width, cv.height); cx.scale(sc, sc); cx.drawImage(img, 0, 0);
    URL.revokeObjectURL(url);
    try {
      cv.toBlob(b => {
        if (b) { gxDownloadBlob(b, fname); toast('已导出 ' + fname); }
        else toast('导出失败：浏览器不支持画布导出');
      }, 'image/png');
    } catch (e) { toast('导出 PNG 失败：' + e.message); }
  };
  img.onerror = () => { URL.revokeObjectURL(url); toast('导出 PNG 失败'); };
  img.src = url;
}

/* ---------- 多选：浏览器式页面标签栏（原型 .v5-tabbar / .v5-ptab / .v5-tab-ai） ---------- */
function toggleCheck(id) {
  if (!state.checked) state.checked = [];
  const i = state.checked.indexOf(id);
  if (i >= 0) state.checked.splice(i, 1); else state.checked.push(id);
  renderList(); renderTabBar(); renderBatchBar();
}
function renderTabBar() {
  const bar = $('#v5TabBar'); if (!bar) return;
  const ids = state.checked || [];
  const dp = $('#detailPane');
  if (!ids.length) { bar.hidden = true; bar.innerHTML = ''; if (dp) dp.classList.remove('has-v5tabbar'); return; }
  const items = ids.map(id => (state.allItems || []).find(x => x.id === id)).filter(Boolean);
  bar.hidden = false;
  bar.innerHTML = `<div class="v5-tablist">${items.map(it => { const T = typeOf(it.type); return `<button class="v5-ptab${it.id === state.selected ? ' on' : ''}" type="button" data-tab-id="${esc(it.id)}" role="tab"><span class="v5-ptab-ic"><svg class="ic"><use href="#${T.icon}"></use></svg></span><span class="v5-ptab-tx">${esc(it.title)}</span><span class="v5-ptab-x" data-tab-x="${esc(it.id)}" title="取消选择"><svg class="ic"><use href="#i-close"></use></svg></span></button>`; }).join('')}</div>${items.length >= 2 ? '<button class="v5-tab-ai" type="button" id="tabAiBtn"><svg class="ic"><use href="#i-sparkle"></use></svg>智能分析</button>' : ''}`;
  if (dp) dp.classList.add('has-v5tabbar');
  renderBatchBar();
}
function renderBatchBar() {
  const bar = $('#batchBar'); if (!bar) return;
  const n = (state.checked || []).length;
  if (!n) { bar.hidden = true; bar.innerHTML = ''; return; }
  bar.hidden = false;
  bar.innerHTML = `<span class="bb-tx">已选 ${n} 篇 · 多选后可点右侧「智能分析」汇总，或在详情页加入白名单</span><button class="btn btn-ghost sm" type="button" data-batch="clear">清空选择</button>${n >= 2 ? '<button class="btn btn-primary sm" type="button" data-batch="ai">智能分析</button>' : ''}`;
}
/* 数据格式说明（原型「数据格式」导航项对应的本地格式说明） */
function openSpecModal() {
  modal(`<h2>数据格式 <span class="muted" style="margin-left:0">schema 3.0 · 名字即说明、ID 是主键、备份有校验</span></h2>
    <div class="code-panel"><div class="cp-head"><span>data/ · 本地数据根（便携模式）</span></div><pre class="json-pre">data/
├─ 知识库/
│  └─ &lt;库名&gt;/
│     ├─ 00_收件箱/            ← 未分类新资料
│     ├─ 01_设计规范/ … 05_阅读剪藏/   ← 两位序号_类别
│     │  └─ &lt;主题&gt;/&lt;日期&gt;_&lt;标题短名&gt;__&lt;条目ID&gt;/
│     │     ├─ 正文.md          ← 唯一真源：YAML 头 + Markdown
│     │     ├─ 清单.json        ← 版本、哈希、白名单、合规结论
│     │     ├─ 版本/ v0001.md …
│     │     ├─ 附件/ · 扩展/ · 操作日志.jsonl
│     └─ 99_回收站/
├─ 索引/   元数据 / 全文分片（可重建）
├─ 日志/   软件 / 锚点 / 墓碑
├─ 暂存/   导入与重构草稿
└─ 临时/   与 知识库/ 同盘，rename 才原子</pre></div>
    <p class="code-note">条目 ID 永不改变；改标题只换文件夹名、改分类只整夹移动。备份写入 <code>data/备份/&lt;日期&gt;_vNNNN/</code>，逐文件 SHA-256 回读校验通过才写 <code>已校验.ok</code>。</p>
    <div class="foot"><button class="btn" type="button" data-close>关闭</button><button class="btn primary" type="button" data-close>知道了</button></div>`, 'lg');
}

/* ---------- 日志 ---------- */
async function openLogsModal() {
  const d = await api('/logs?limit=150');
  state.logs = d.logs;
  modal(`<h2>软件日志 <span class="muted" style="margin-left:0">最近 ${state.logs.length} 条 · 哈希链</span></h2>
    <div style="max-height:60vh;overflow:auto">
      ${state.logs.map(l => `<div class="log-row"><span class="tm">${esc(fmtTime(l.at))}</span><span class="ac">${esc(ACTIONS[l.action] || l.action)}</span><span class="sm">${esc(l.summary)}</span></div>`).join('') || '<div class="empty">暂无日志</div>'}
    </div>
    <div class="foot"><button class="btn primary" type="button" data-close>关闭</button></div>`);
}

/* ---------- 弹窗基础 ---------- */
function modal(inner, cls) {
  const root = $('#modalRoot');
  root.innerHTML = `<div class="modal-mask" data-mask><div class="modal ${cls ? esc(cls) : ''}" role="dialog" aria-modal="true">${inner}</div></div>`;
  root.querySelectorAll('[data-close]').forEach(b => b.onclick = closeModal);
  root.querySelector('[data-mask]').addEventListener('mousedown', e => { if (e.target.hasAttribute('data-mask')) closeModal(); });
}
function closeModal() { $('#modalRoot').innerHTML = ''; }
function confirmBox(title, text, okText, onOk) {
  modal(`<h2>${esc(title)}</h2>
    <div class="warn-box">${esc(text)}</div>
    <div class="foot"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="cfOk" type="button">${esc(okText || '确认')}</button></div>`);
  $('#cfOk').onclick = () => { const cb = onOk; closeModal(); if (cb) cb(); };
}
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') { closeItemMenu(); closeModal(); }
  if ((e.ctrlKey || e.metaKey) && String(e.key).toLowerCase() === 'k') { e.preventDefault(); const q = $('#qInput'); if (q) { q.focus(); q.select(); } }
});

/* ---------- 事件绑定与启动 ---------- */
function bind() {
  /* 顶栏：知识库切换 */
  $('#libSelect').onchange = e => {
    /* v0.15.0（P0-2）：切换知识库同样走未保存守卫 —— 办公嵌入编辑器 / 图文编辑有未保存修改时先三选一；
       选「继续编辑」不切库、文字保留，下拉框恢复原库；确认后才真正切库 */
    const sel = e.target;
    const target = sel.value, prev = state.curLib;
    if (!target || target === prev) return;
    sel.value = prev || ''; /* 先恢复显示，确认切换成功后由 loadLibs 按服务端当前库重绘 */
    const go = async () => {
      invalidateDetailRequests(); /* 切库后旧库在途的详情 / 总结 / 相似 / 日志 / 版本响应一律作废 */
      try {
        await api('/libraries/current', { method: 'POST', body: JSON.stringify({ library_id: target }) });
        state.selected = null; state.item = null; state.checked = []; state.summary = null; state.similar = null; state.itemEvents = null; state.versions = null;
        renderList(); renderTabBar();
        await loadLibs();
        await loadItems();
        if (state.view === 'home') await loadWorkbench();
        else if (state.view === 'graph') await loadGraphView();
        else renderDetail();
      } catch (err) {
        toast(err.message);
        try { await loadLibs(); } catch (e2) { /* 恢复下拉显示为服务端当前库 */ }
      }
    };
    if (window.OfficeUI && OfficeUI.isEmbedOpen && OfficeUI.isEmbedOpen()) { OfficeUI.closeEmbed(() => { go(); }); return; }
    if (window.BodyEdit && BodyEdit.isActive() && BodyEdit.isDirty()) { BodyEdit.unsavedBox(() => { go(); }, '并切换知识库'); return; }
    go();
  };
  /* 顶栏：胶囊搜索 */
  const qInput = $('#qInput'), gclear = $('#gclear');
  $('#searchForm').onsubmit = async e => {
    e.preventDefault();
    const q = (qInput.value || '').trim();
    try { if (!q) await loadItems(); else await doSearch(q); } catch (err) { toast(err.message); }
  };
  if (qInput) qInput.oninput = () => { if (gclear) gclear.hidden = !qInput.value; };
  if (gclear) gclear.onclick = async () => { if (qInput) qInput.value = ''; gclear.hidden = true; try { await loadItems(); if (qInput) qInput.focus(); } catch (e) { toast(e.message); } };
  $('#btnAi').onclick = () => openAiModal().catch(e => toast(e.message));
  /* 侧栏导航（原型 v5：导入 + 导航项 + 设置 + 分类入口 + 底部存储卡） */
  $('#btnImport').onclick = openImportModal;
  $('#sideNav').addEventListener('click', async e => {
    const cat = e.target.closest('.v5n-cat[data-cat]');
    if (cat) {
      const c = cat.dataset.cat || '';
      state.cat = (state.cat === c && !!c) ? '' : c; state.tag = ''; state.q = '';
      applyItemFilter(); renderListFilters(); renderList(); renderSideCats(); updateShell();
      return;
    }
    const nav = e.target.closest('.v5n-item[data-view]');
    if (nav) {
      const v0 = nav.dataset.view;
      const v = v0 === 'all' ? 'library' : v0;
      try {
        if (v === 'library') { switchView('library'); await loadItems(); }
        else if (v === 'inbox') { switchView('inbox'); await loadItems(); }
        else if (v === 'ai') await openAiModal();
        else if (v === 'log') await openLogsModal();
        else if (v === 'spec') openSpecModal();
        else switchView(v);
      } catch (err) { toast(err.message); }
      return;
    }
    if (e.target.closest('[data-action="settings"]')) openSettingsModal();
  });
  $('#btnSettingsTop').onclick = openSettingsModal;
  /* 列表栏：新建 / 文本入库 / 排序 */
  if ($('#btnNew')) $('#btnNew').onclick = openNewModal;
  if ($('#btnNewFile')) $('#btnNewFile').onclick = (e) => { e.stopPropagation(); toggleNewFilePop(); };
  if ($('#newFilePop')) $('#newFilePop').onclick = (e) => { const b = e.target.closest('[data-nnew]'); if (b) onNewFilePick(b.dataset.nnew); };
  document.addEventListener('click', (e) => { const dd = $('#newFileDd'); if (dd && !dd.contains(e.target)) closeNewFilePop(); });
  window.addEventListener('resize', closeNewFilePop);
  window.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeNewFilePop(); });
  document.addEventListener('scroll', (e) => { const dd = $('#newFileDd'); if (dd && e.target && dd.contains(e.target)) return; closeNewFilePop(); }, true);
  if ($('#btnNote2')) $('#btnNote2').onclick = () => openNoteModal();
  if ($('#btnNote')) $('#btnNote').onclick = () => openNoteModal();
  $('#sortSel').onchange = e => { state.sort = e.target.value || 'updated'; applyItemFilter(); renderList(); };
  /* 筛选行（仅看白名单 / 保密级别 / 标签 chips） */
  $('#listFilters').addEventListener('click', e => {
    const b = e.target.closest('[data-action]'); if (!b) return;
    const act = b.dataset.action;
    if (act === 'onlywl') { state.onlyWl = !state.onlyWl; applyItemFilter(); renderListFilters(); renderList(); renderSideCats(); updateShell(); }
    else if (act === 'tag') { const t = b.dataset.tag || ''; filterByTag(state.tag && state.tag.toLowerCase() === t.toLowerCase() ? '' : t).catch(err => toast(err.message)); }
    else if (act === 'clearFilter') { state.tag = ''; state.cat = ''; state.secFilter = ''; state.onlyWl = false; applyItemFilter(); renderListFilters(); renderList(); renderSideCats(); updateShell(); }
  });
  /* 列表（勾选 / 打开 / 右键菜单） */
  const listBox = $('#list');
  listBox.addEventListener('click', e => {
    const sel = e.target.closest('[data-action="sel"]');
    if (sel) { toggleCheck(sel.dataset.id); return; }
    /* v0.16.0：列表星标（只改本机收藏，不打开条目） */
    const fv = e.target.closest('[data-action="fav"]');
    if (fv) {
      const on = toggleFav(fv.dataset.id);
      toast(on ? '已收藏：本机置顶（只存在这台电脑）' : '已取消收藏');
      if (!state.q) { try { applyItemFilter(); } catch (err) { /* ignore */ } }
      renderList();
      return;
    }
    const op = e.target.closest('[data-action="open"]');
    if (op) openItem(op.dataset.id);
  });
  listBox.addEventListener('contextmenu', e => {
    const row = e.target.closest('.list-row[data-id]');
    if (!row) return;
    e.preventDefault();
    openItemMenu(row.dataset.id, e.clientX, e.clientY);
  });
  document.addEventListener('mousedown', e => {
    const m = $('#ctxMenu');
    if (m && !m.contains(e.target)) closeItemMenu();
  }, true);
  window.addEventListener('resize', closeItemMenu);
  window.addEventListener('blur', closeItemMenu);
  if ($('#listScroll')) $('#listScroll').addEventListener('scroll', closeItemMenu, { passive: true });
  /* 多选：浏览器式页签栏 + 批量条 */
  $('#v5TabBar').addEventListener('click', e => {
    const x = e.target.closest('[data-tab-x]');
    if (x) { toggleCheck(x.dataset.tabX); return; }
    if (e.target.closest('#tabAiBtn')) { openAiModal().catch(err => toast(err.message)); return; }
    const t = e.target.closest('.v5-ptab[data-tab-id]');
    if (t) openItem(t.dataset.tabId);
  });
  $('#batchBar').addEventListener('click', e => {
    const b = e.target.closest('[data-batch]'); if (!b) return;
    if (b.dataset.batch === 'clear') { state.checked = []; renderList(); renderTabBar(); }
    else if (b.dataset.batch === 'ai') openAiModal().catch(err => toast(err.message));
  });
  /* v0.16.0：页内查找栏 + Ctrl+F 接管（仅焦点在详情区域内时；左侧列表 / 弹窗 / 办公嵌入编辑器不抢） */
  const findInp = $('#findInput');
  if (findInp) {
    findInp.addEventListener('input', () => { if (findSt.open) findRun(findInp.value); });
    findInp.addEventListener('keydown', e => {
      if (e.key === 'Enter') { e.preventDefault(); findStep(e.shiftKey ? -1 : 1); }
      else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeFindBar(); }
    });
  }
  if ($('#findNext')) $('#findNext').onclick = () => findStep(1);
  if ($('#findPrev')) $('#findPrev').onclick = () => findStep(-1);
  if ($('#findClose')) $('#findClose').onclick = () => closeFindBar();
  document.addEventListener('keydown', e => {
    const mod = e.ctrlKey || e.metaKey;
    if (!mod || e.shiftKey || e.altKey) return;
    if (String(e.key || '').toLowerCase() !== 'f') return;
    if (!state.item || !$('#detailPane')) return;
    if (document.querySelector('#modalRoot .modal-mask')) return;
    const pane = $('#detailPane');
    const ae = document.activeElement;
    if (!(pane && ae && (pane === ae || pane.contains(ae)))) return;
    if (openFindBar()) { e.preventDefault(); e.stopPropagation(); }
  }, true);
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && findSt.open) closeFindBar();
  });
}
(async function boot() {
  applyZoom(); bind();
  try {
    await loadSettings(); await loadLibs();
    const qs = new URLSearchParams(location.search || '');
    const wantLib = qs.get('lib');
    if (wantLib && wantLib !== state.curLib) {
      try { await api('/libraries/current', { method: 'POST', body: JSON.stringify({ library_id: wantLib }) }); await loadLibs(); }
      catch (e) { toast('打开指定知识库失败：' + e.message); }
    }
    state.view = 'home'; setWorkspaceMode();
    await loadItems();
    await loadWorkbench();
    updateShell();
    const wantItem = qs.get('item');
    if (wantItem) { switchView('library'); await loadItems(); await openItem(wantItem); }
    if (qs.get('settings')) openSettingsModal();
  } catch (e) { toast(e.message); }
})();
