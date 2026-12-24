/* 归墟 v0.9.0 前端（原生 JS，无构建；界面 v5 对齐：左侧栏 + 圆角窗口 + 胶囊搜索）：工作台 / 总结页 / 标签筛选 / 关系谱 / 相似推荐 / 合规 / 采集 / 页面结构嗅探 / 浏览器插件配对与站点规则库 / AI 智能分析 / 文本入库 / 图文笔记 / 备份中心 / 知识包 */
'use strict';

const state = { libs: [], curLib: null, items: [], q: '', tag: '', tags: [], selected: null, item: null, logs: [], settings: { outbound_enabled: false }, view: 'workbench', wb: null, graph: null, summary: null, similar: null };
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
  plugin_pair_code: '生成配对码', plugin_pair: '插件配对', plugin_revoke: '撤销插件', plugin_capture: '插件采集'
};
const WL_TEXT = { unmarked: '未受保护', active: '受保护', stale: '受保护 · 内容已变更', pending: '受保护 · 标识待复核' };
const SEC = { public: '公开', internal: '内部', private: '私密', confidential: '机密' };
const EL_TYPE = { text: '文字', code: '代码', image: '图片', table: '表格', link: '链接', file: '文件', video: '视频', audio: '音频' };
const $ = (s, r = document) => r.querySelector(s);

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
  return `<span class="sec-badge ${k}">${esc(short ? SEC[k] : ('密级：' + SEC[k]))}</span>`;
}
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
  sel.innerHTML = state.libs.map(l => `<option value="${esc(l.library_id)}" ${l.library_id === state.curLib ? 'selected' : ''}>${esc(l.name)}（${l.item_count}）</option>`).join('');
  const cur = state.libs.find(l => l.library_id === state.curLib);
  const badge = $('#libBadge');
  if (!cur) { badge.className = 'badge neutral'; badge.textContent = '无库'; return; }
  if (cur.mode === 'sensitive') {
    badge.className = 'badge warn'; badge.textContent = cur.verified ? '敏感库 · 禁止出网' : '按敏感处理（策略异常）';
  } else {
    badge.className = 'badge neutral'; badge.textContent = '通用库';
  }
  badge.title = `出站策略代次 ${cur.generation}，校验${cur.verified ? '通过' : '未通过：' + cur.reason}`;
  renderSideStore();
}

async function loadSettings() {
  try {
    const d = await api('/settings');
    state.settings = Object.assign({ outbound_enabled: false }, d.settings || {});
  } catch (e) { /* 设置读取失败不阻断主流程，保持默认关闭 */ }
}

async function loadItems() {
  state.q = ''; state.tag = '';
  const qInput = $('#qInput'); if (qInput) qInput.value = '';
  const [d, tg] = await Promise.all([
    api('/items?library_id=' + encodeURIComponent(state.curLib || '')),
    api('/tags?library_id=' + encodeURIComponent(state.curLib || '')).catch(() => ({ tags: [] }))
  ]);
  state.items = d.items;
  state.tags = tg.tags || [];
  $('#listTitle').textContent = '全部知识';
  $('#listCount').textContent = ` ${state.items.length} 条`;
  renderTagBar();
  renderList();
  updateShell();
}
function renderTagBar() {
  const bar = $('#tagBar');
  if (!bar) return;
  const tags = (state.tags || []).slice(0, 14);
  if (!tags.length) { bar.innerHTML = ''; bar.style.display = 'none'; return; }
  bar.style.display = '';
  bar.innerHTML = `<span class="tag-bar-lb">标签</span>` + tags.map(t => `<button type="button" class="tag-chip ${state.tag && state.tag.toLowerCase() === String(t.tag).toLowerCase() ? 'on' : ''}" data-tag="${esc(t.tag)}">${esc(t.tag)}<i>${esc(t.count)}</i></button>`).join('') + (state.tag ? '<button type="button" class="tag-chip clear" data-tag="">清除筛选</button>' : '');
}
async function filterByTag(tag) {
  if (!tag) { await loadItems(); return; }
  state.tag = tag; state.q = '';
  const d = await api('/items?library_id=' + encodeURIComponent(state.curLib || '') + '&tag=' + encodeURIComponent(tag));
  state.items = d.items;
  $('#listTitle').textContent = `标签「${tag}」`;
  $('#listCount').textContent = ` ${state.items.length} 条`;
  renderTagBar();
  renderList();
  updateShell();
}
async function doSearch(q) {
  ensureLibraryView();
  state.q = q; state.tag = '';
  const d = await api('/search?q=' + encodeURIComponent(q) + '&library_id=' + encodeURIComponent(state.curLib || ''));
  state.items = d.results.map(r => ({ ...r, _search: true }));
  $('#listTitle').textContent = `搜索「${q}」`;
  $('#listCount').textContent = ` ${d.hits} 条命中`;
  renderList();
  updateShell();
}
function renderList() {
  const box = $('#list');
  if (!state.items.length) {
    box.innerHTML = `<div class="empty" style="height:auto;padding:28px 12px">${state.q ? '没有命中，换个词试试' : '这个库还没有条目'}</div>`;
    return;
  }
  box.innerHTML = state.items.map(it => {
    const wl = it.whitelist || { state: 'unmarked' };
    const snip = it._search ? `<div class="snip">${hl(it.snippet)}</div>` : '';
    const cat = [it.category || '收件箱', it.topic].filter(Boolean).join(' / ');
    const sec = (it.security_level && it.security_level !== 'public') ? ` <span class="sec-mini ${it.security_level}">${esc(SEC[it.security_level])}</span>` : '';
    const el = it.kind === 'element' ? `<div class="el-tag">元素 · ${esc(EL_TYPE[it.el_type] || it.el_type || '文字')} <span class="muted">· 归属「${esc(it.parent_title || '')}」</span></div>` : '';
    return `<button class="item-card ${it.id === state.selected ? 'active' : ''}" data-id="${esc(it.id)}" type="button">
      <div class="t">${wlDot(wl)}<span class="tx">${esc(it.title)}</span>${sec}</div>
      ${el}
      <div class="m"><span>${esc(cat)}</span><span>·</span><span>v${esc(it.version)}</span><span>·</span><span>${esc(fmtTime(it.updated))}</span></div>
      ${snip}
    </button>`;
  }).join('');
}

async function openItem(id) {
  ensureLibraryView();
  try {
    const d = await api('/items/' + encodeURIComponent(id));
    state.item = d.item; state.selected = id;
    renderDetail();
    document.querySelectorAll('.item-card').forEach(el => el.classList.toggle('active', el.dataset.id === id));
  } catch (e) { toast(e.message); }
}

function renderDetail() {
  const it = state.item, box = $('#detail');
  if (!it) { box.innerHTML = '<div class="empty">从左侧选择一条知识，或用顶栏搜索</div>'; return; }
  const wl = it.whitelist || { state: 'unmarked' };
  const lvl = it.security_level || 'public';
  const stateText = WL_TEXT[wl.state] || wl.state;
  const badgeCls = wl.state === 'active' ? 'ok' : (wl.state === 'stale' || wl.state === 'pending') ? 'warn' : 'neutral';
  const prot = !!it.protected;
  const wlBtn = prot
    ? `<button class="btn small" id="btnWl" type="button">${wl.state === 'active' ? '刷新保护标记' : '重新确认保护'}</button>`
    : `<button class="btn small" id="btnWl" type="button">加入白名单（受保护）</button>`;
  const src = (it.source && it.source.url) ? it.source : null;
  const srcHtml = src ? `<div class="source-line">来源：<a href="${esc(src.url)}" target="_blank" rel="noopener noreferrer">${esc(src.label || src.url)}</a>${src.site ? ' · ' + esc(src.site) : ''}${src.author ? ' · ' + esc(src.author) : ''}${src.published_at ? ' · 发布于 ' + esc(src.published_at) : ''}${src.captured_at ? ' · 抓取于 ' + esc(fmtTime(src.captured_at)) : ''}</div>` : '';
  box.innerHTML = `<article class="detail">
    <h1>${esc(it.title)}</h1>
    <div class="meta">
      <span>${esc(it.library_name)}${it.library_mode === 'sensitive' ? '（敏感库）' : ''}</span>
      <span>${esc(it.category || '收件箱')} / ${esc(it.topic || '通用')}</span>
      <span>v${esc(it.version)}</span><span>更新 ${esc(fmtTime(it.updated))}</span>
      ${secBadge(lvl)}
      ${it.type === 'web' ? '<span class="type-chip">网页剪藏 · 已存档原始页面</span>' : ''}
      ${(it.elements && it.elements.length) ? `<span class="type-chip">混合内容 · ${it.elements.length} 个元素</span>` : ''}
      ${prot ? '<span class="type-chip protect">受保护 · 禁止导出</span>' : ''}
      <span><code>${esc(it.id)}</code></span>
    </div>
    ${srcHtml}
    <div class="tags">${(it.tags || []).map(t => `<span class="tag">${esc(t)}</span>`).join('') || '<span class="muted" style="margin:0">无标签</span>'}</div>
    <div class="actions">
      <button class="btn small" id="btnEdit" type="button">编辑</button>
      ${wlBtn}
      ${prot ? '<button class="btn small danger" id="btnWlClear" type="button">移出白名单…</button>' : ''}
      <button class="btn small" id="btnExport" type="button" ${it.export_blocked ? `disabled title="${esc(it.export_blocked_reason === 'protected_whitelist' ? '受保护条目禁止导出，请先移出白名单' : '敏感库条目禁止导出')}"` : ''}>导出 Markdown</button>
      <button class="btn small" id="btnNoteExport" type="button" ${it.export_blocked ? `disabled title="${esc(it.export_blocked_reason === 'protected_whitelist' ? '受保护条目禁止导出，请先移出白名单' : '敏感库条目禁止导出')}"` : ''}>导出图文笔记</button>
      <button class="btn small" id="btnEgress" type="button">出站资格自检</button>
    </div>
    <div class="panel">
      <div class="ph">保密级别 ${secBadge(lvl)}</div>
      <div class="pbody">
        <p>公开 / 内部：仅提示、不拦截；私密 / 机密：<b>自动归入敏感库</b>（禁止导出与出网）；<b>机密</b>自动加入受保护白名单。</p>
        <div class="sec-opts" id="secOpts">
          ${['public', 'internal', 'private', 'confidential'].map(k => `<button class="sec-opt ${k} ${k === lvl ? 'on' : ''}" data-sec="${k}" type="button">${SEC[k]}</button>`).join('')}
        </div>
        <p class="muted" style="margin-left:0">${lvl === 'private' ? '私密：已归入敏感库，禁止导出与出网。' : lvl === 'confidential' ? '机密：已归入敏感库并自动加入受保护白名单（禁止导出、不接受外部 AI 引用与分析）。' : lvl === 'internal' ? '内部：仅提示、不拦截；发送给外部 AI 前会附加「内部资料」提示。' : '公开：无额外提示。'}</p>
      </div>
    </div>
    <div class="panel">
      <div class="ph">白名单（受软件保护） <span class="badge ${badgeCls}">${esc(stateText)}</span></div>
      <div class="pbody">
        <p>受保护 = <b>禁止导出</b>、<b>不被外部 AI 引用与分析</b>（智能分析 / 总结页外部引擎都不引用）。标记不升版本、不改内容指纹，只追加治理事件。</p>
        <p>标记编号：${wl.mark_id ? `<code>${esc(wl.mark_id)}</code>` : '—'}　绑定内容指纹：${wl.bound_content_hash ? `<code>${esc(String(wl.bound_content_hash).slice(0, 22))}…</code>` : '—'}</p>
        <p class="muted" style="margin-left:0">绑定当前内容指纹：正文或标题 / 标签 / 分类一改即失效（stale），此时仍视为受保护，直到重新确认或移出。移出白名单须选择新的保密级别（默认「内部」）。</p>
        <div id="egressOut"></div>
      </div>
    </div>
    ${(it.elements && it.elements.length) ? `<div class="panel">
      <div class="ph">混合内容元素（${it.elements.length}） <span class="badge neutral">按 ${esc((it.composition && it.composition.split_by) || 'section')} 拆分</span></div>
      <div class="pbody">
        <p>正文按章节拆为独立元素（各自带 <code>内容.md</code> / <code>版本/</code> / <code>操作日志.jsonl</code>），存放在该条目的 <code>元素/</code> 目录；元素可被全文检索独立命中。</p>
        <div class="el-list">${it.elements.map(e => `<div class="el-row"><span class="el-ord">${esc(e.order)}</span><span class="type-chip">${esc(EL_TYPE[e.type] || e.type)}</span><span class="el-title">${esc(e.title)}</span><code>${esc(e.el_id)}</code><span class="muted el-path">${esc(e.path)}</span></div>`).join('')}</div>
      </div>
    </div>` : ''}
    <div id="summaryPanel"></div>
    <div id="similarPanel"></div>
    <pre class="body-text">${esc(it.body)}</pre>
  </article>`;
  $('#btnWl').onclick = openWlModal;
  if ($('#btnEdit')) $('#btnEdit').onclick = openEditModal;
  if ($('#btnWlClear')) $('#btnWlClear').onclick = openUnprotectModal;
  if ($('#btnExport') && !it.export_blocked) $('#btnExport').onclick = exportItem;
  if ($('#btnNoteExport') && !it.export_blocked) $('#btnNoteExport').onclick = exportNoteHtml;
  $('#btnEgress').onclick = runEgressCheck;
  document.querySelectorAll('#secOpts .sec-opt').forEach(b => b.onclick = () => changeSec(b.dataset.sec));
  state.summary = null; state.similar = null;
  loadSummary(it.id); loadSimilar(it.id);
}

/* ---------- 总结页（M5：E0 本地规则抽取） ---------- */
async function loadSummary(id) {
  try {
    const s = await api('/items/' + encodeURIComponent(id) + '/summary');
    if (!state.item || state.item.id !== id) return;
    state.summary = s; renderSummaryPanel(s);
  } catch (e) {
    const box = $('#summaryPanel');
    if (box) box.innerHTML = `<div class="panel"><div class="ph">总结页</div><div class="pbody">${esc(e.message || '读取总结页失败')}</div></div>`;
  }
}
function renderSummaryPanel(s) {
  const box = $('#summaryPanel');
  if (!box) return;
  const it = state.item;
  const fail = !s.present || !s.parse_ok;
  let inner = '';
  if (!s.present) {
    inner = `<p>尚未生成总结页。点「生成总结」由<b>本地规则引擎 E0</b> 抽取（不联网、零依赖、确定性可复现）：生成 <code>总结.md</code>（固定七段 + 引用依据）与 <code>扩展/总结记录.json</code>，并在 <code>清单.json</code> 登记 <code>summary</code> 块。</p>
      <div class="row"><button class="btn small primary" id="sumGen" type="button">生成总结（规则抽取 E0）</button></div>`;
    box.innerHTML = `<div class="panel sum-panel"><div class="ph">总结页 <span class="badge neutral">未生成</span></div><div class="pbody">${inner}</div></div>`;
    bindSummary(s); return;
  }
  if (!s.parse_ok) {
    inner = `<div class="warn-box">总结页格式无法解析：${esc(s.parse_error || '格式异常')}。原文件未被覆盖，可重新生成修复。</div>
      ${s.md_text ? `<pre class="sum-raw">${esc(s.md_text)}</pre>` : ''}
      <div class="row"><button class="btn small primary" id="sumGen" type="button">重新生成总结</button>
      <button class="btn small danger" id="sumRemove" type="button">移除损坏的总结页</button></div>`;
    box.innerHTML = `<div class="panel sum-panel"><div class="ph">总结页 <span class="badge warn">格式无法解析</span></div><div class="pbody">${inner}</div></div>`;
    bindSummary(s); return;
  }
  const st = (s.summary && s.summary.structured) || {};
  const meta = (s.summary && s.summary.meta) || {};
  const badgeCls = s.status === 'confirmed' ? 'ok' : s.status === 'stale' ? 'warn' : 'neutral';
  const listHtml = (arr, fmt) => (arr && arr.length) ? arr.map(fmt).join('') : '<div class="muted" style="margin:2px 0">（无）</div>';
  const refs = x => (x.refs || []).length ? `<span class="sum-ref">${esc((x.refs || []).join(' '))}</span>` : '';
  inner = `
    <blockquote class="sum-one">${esc(st.one_liner || '')}</blockquote>
    ${s.stale ? '<div class="warn-box" style="margin:4px 0 8px">正文在生成后被修改：此总结已过期（stale），内容仍是旧版。建议点「重新生成」；旧版会先归档到 <code>扩展/总结历史/</code>。</div>' : ''}
    <div class="sum-sec"><div class="sum-h">内容概要</div><p>${esc(st.overview || '')}</p></div>
    <div class="sum-sec"><div class="sum-h">核心观点</div><ul>${listHtml(st.viewpoints, x => `<li>${esc(x.text || x)}${refs(x)}</li>`)}</ul></div>
    <div class="sum-sec"><div class="sum-h">关键概念</div><ul>${listHtml(st.concepts, x => `<li><b>${esc(x.term || '')}</b>：${esc(x.definition || '')}${refs(x)}</li>`)}</ul></div>
    <div class="sum-sec"><div class="sum-h">重要结论</div><ul>${listHtml(st.conclusions, x => `<li>${esc(x.text || x)}${refs(x)}</li>`)}</ul></div>
    <div class="sum-sec"><div class="sum-h">可执行要点 <span class="muted">勾选即时回写 总结.md（user_edited=true）</span></div>
      ${(st.actions && st.actions.length) ? `<div class="sum-acts">${st.actions.map((a, i) => `<label class="sum-act"><input type="checkbox" class="sum-act-cb" data-idx="${i}" ${a.done ? 'checked' : ''}> <span class="${a.done ? 'done' : ''}">${esc(a.text || '')}</span>${refs(a)}</label>`).join('')}</div>` : '<div class="muted" style="margin:2px 0">（原文未给出明确的清单 / 祈使句要点）</div>'}
    </div>
    <div class="sum-sec"><div class="sum-h">应用场景</div><ul>${listHtml(st.scenarios, x => `<li><b>${esc(x.title || '')}</b>：${esc(x.how || '')}</li>`)}</ul></div>
    <div class="sum-sec"><div class="sum-h">关联提示</div>${(st.related && st.related.length) ? `<div class="sum-rel">${st.related.map(r => `<button type="button" class="sum-rel-row" data-rel-id="${esc(r.item_id)}"><span class="sum-rel-t">${esc(r.title || r.item_id)}</span><span class="type-chip">${esc(r.relation === 'same_topic' ? '同主题' : r.relation === 'related' ? '相关' : (r.relation || '相关'))}</span><span class="muted">${esc(r.why || '')}</span></button>`).join('')}</div>` : '<div class="muted" style="margin:2px 0">（暂无可关联条目）</div>'}</div>
    <details class="sum-detail"><summary>查看 总结.md 全文与生成信息（v${esc(meta.summary_version)} · r${esc(meta.revision)}${s.md_checksum_ok ? '' : ' · 记录校验不一致，已按文件重新解析'}）</summary>
      <div class="muted" style="margin:4px 0">引擎：${esc((meta.engine && meta.engine.name) || '规则抽取 E0')} · 模板：${esc((meta.template && meta.template.id) || 'generic')} · 基于正文 v${esc(meta.source_version)} · 生成于 ${esc(fmtTime(meta.generated_at))}${meta.user_edited ? ' · 已人工编辑' : ''}</div>
      <pre class="sum-raw">${esc((s.summary && s.summary.markdown) || '')}</pre>
    </details>
    <div class="row">
      <button class="btn small primary" id="sumGen" type="button">${s.stale ? '重新生成（先归档旧版）' : '重新生成'}</button>
      ${s.status === 'confirmed' ? '<button class="btn small" id="sumUnconfirm" type="button">撤回确认</button>' : '<button class="btn small" id="sumConfirm" type="button">确认总结</button>'}
      <button class="btn small danger" id="sumRemove" type="button">移除总结页…</button>
    </div>`;
  box.innerHTML = `<div class="panel sum-panel"><div class="ph">总结页 <span class="badge ${badgeCls}">${esc(s.status_label || s.status)}</span><span class="muted">v${esc(meta.summary_version)} · 第 ${esc(meta.revision)} 次写入 · 规则抽取 E0（本地零网络）</span></div><div class="pbody">${inner}</div></div>`;
  bindSummary(s);
}
function bindSummary(s) {
  const it = state.item;
  if (!it) return;
  const post = (body, okMsg) => api('/items/' + encodeURIComponent(it.id) + '/summary', { method: 'POST', body: JSON.stringify(body) })
    .then(d => { state.summary = d; renderSummaryPanel(d); if (okMsg !== null) toast(okMsg || '已更新'); return d; });
  const bGen = $('#sumGen');
  if (bGen) bGen.onclick = () => once(bGen, async () => {
    try {
      const d = await post({ action: 'generate' }, null);
      const v = (d.summary && d.summary.meta) ? 'v' + d.summary.meta.summary_version : '';
      toast('总结页已生成' + (v ? '：' + v + '（规则抽取 E0）' : ''));
      loadWorkbench(true);
    } catch (e) { toast(e.message); }
  });
  const bC = $('#sumConfirm');
  if (bC) bC.onclick = () => once(bC, async () => { try { await post({ action: 'confirm' }, '已确认总结'); } catch (e) { toast(e.message); } });
  const bU = $('#sumUnconfirm');
  if (bU) bU.onclick = () => once(bU, async () => { try { await post({ action: 'unconfirm' }, '已撤回确认'); } catch (e) { toast(e.message); } });
  const bR = $('#sumRemove');
  if (bR) bR.onclick = () => confirmBox('移除总结页', '将删除 总结.md、扩展/总结记录.json 与 扩展/总结历史/，并清除 清单.json 的 summary 登记；不会改动正文，也不会降低正文版本。确认移除？', '确认移除', async () => {
    try {
      const d = await api('/items/' + encodeURIComponent(it.id) + '/summary', { method: 'DELETE' });
      state.summary = d; renderSummaryPanel(d); toast('总结页已移除（正文未改动）'); loadWorkbench(true);
    } catch (e) { toast(e.message); }
  });
  document.querySelectorAll('.sum-act-cb').forEach(cb => cb.onchange = async () => {
    const idx = parseInt(cb.dataset.idx, 10);
    try {
      await post({ action: 'toggle_action', index: idx }, cb.checked ? '已勾选要点' : '已取消勾选');
    } catch (e) { cb.checked = !cb.checked; toast(e.message); }
  });
  document.querySelectorAll('.sum-rel-row').forEach(b => b.onclick = () => openItem(b.dataset.relId));
}

/* ---------- 相似推荐（M5） ---------- */
async function loadSimilar(id) {
  try {
    const d = await api('/items/' + encodeURIComponent(id) + '/similar?limit=5');
    if (!state.item || state.item.id !== id) return;
    state.similar = d; renderSimilarPanel(d);
  } catch (e) { const box = $('#similarPanel'); if (box) box.innerHTML = ''; }
}
function renderSimilarPanel(d) {
  const box = $('#similarPanel');
  if (!box) return;
  const rows = (d.similar || []).map(x => `<button type="button" class="sim-row" data-sim-id="${esc(x.id)}">
      <span class="sim-main"><span class="sim-t">${esc(x.title)}</span>${x.protected ? '<span class="type-chip protect">受保护</span>' : ''}</span>
      <span class="sim-why">${esc(x.reason || '')}${x.tags && x.tags.length ? ' · ' + esc(x.tags.slice(0, 3).join('、')) : ''}</span>
      <span class="sim-score" title="TF-IDF 余弦相似度">${esc(x.similarity)}%</span>
    </button>`).join('');
  box.innerHTML = `<div class="panel sim-panel">
    <div class="ph">相似推荐 <span class="badge neutral">同库 · TF-IDF 余弦 · 本地计算</span></div>
    <div class="pbody">
      ${rows ? `<div class="sim-list">${rows}</div>` : '<div class="muted" style="margin:2px 0">同库暂无足够相似的条目</div>'}
      <div class="hint">共比较 ${esc(d.total_candidates || 0)} 条同库候选；点击可跳转查看。相似推荐不发任何网络请求。</div>
    </div>
  </div>`;
  document.querySelectorAll('.sim-row').forEach(b => b.onclick = () => openItem(b.dataset.simId));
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
      <label class="chk"><input type="checkbox" id="impLocalize" checked> 正文图片本地化到 <code>附件/assets/</code></label>
      <label class="chk"><input type="checkbox" id="impSplit"> 混合内容按 <code>##</code> 章节拆为元素</label>
    </div>
    <div class="hint">只访问你提交的地址，不递归跟链、不登录、不绕过付费墙，遵守 robots.txt；同 URL 已入库时会提示是否仍要新建；单页最多本地化 12 张图片，失败图片保留原链接、不阻断入库；图片 / 拆分选项仅对 HTML 网页生效。抓取与入库全程记入软件日志。新条目默认为「公开」密级（抓取内容不做合规重构）。</div>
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
      return `<label class="sniff-mod ${it.keep ? 'on' : 'off'}" data-mid="${esc(it.id)}">
        <input type="checkbox" class="mod-check" data-mid="${esc(it.id)}" ${it.keep ? 'checked' : ''}>
        <span class="sniff-k">${esc(it.kind_label || it.kind)}</span>
        <span class="sniff-modbody"><span class="sniff-modtitle">${esc(it.id)} · ${esc(it.title)}${attTag}</span><span class="sniff-modsum">${esc(it.summary || it.reason || '')}</span></span>
        <code class="sniff-sel" title="页面内定位选择器">${esc(it.selector || '')}</code>
      </label>`;
    };
    const groupsHtml = (mods.groups || []).map(g => {
      const rows = (g.ids || []).map(id => byId[id]).filter(Boolean).map(modRow).join('');
      return `<div class="sniff-mgroup"><div class="sniff-mghead"><span class="sniff-mglabel">${esc(g.label)}</span><span class="muted">${(g.ids || []).length} 个模块 · 均可单独勾选</span></div><div class="sniff-mrows">${rows}</div></div>`;
    }).join('');
    const modHtml = `<div class="sniff-sec">检测到新页面结构 <span class="muted">按模块勾选本次要抓取的内容${mods.structure_key ? ' · 结构指纹 ' + esc(mods.structure_key) : ''}</span></div>
      ${ruleLine}
      <div class="sniff-modbar">
        <span class="sniff-modstat" id="snStats">已采用 <b>${keptN}</b> / 排除 <b>${items.length - keptN}</b>（共 ${items.length} 个模块）</span>
        <button class="btn small" type="button" id="snAll">全选</button>
        <button class="btn small" type="button" id="snDef">恢复默认</button>
      </div>
      <div class="sniff-scope sniff-mods" id="snMods">${groupsHtml || '<div class="muted" style="margin:2px 0">未识别到可勾选的模块（旧版嗅探记录），将按整页正文抓取</div>'}</div>
      <div class="sniff-sec" style="margin-top:10px">附加选项 <span class="muted">对本次按模块抓取生效</span></div>
      <div class="sniff-scope sniff-extra">
        <label class="chk"><input type="checkbox" id="snLocalize" ${sug.localize_images ? 'checked' : ''} ${(byKey.images || {}).available ? '' : 'disabled'}>
          <span class="sc-txt"><span>将所勾选模块里的图片本地化到 <code>附件/assets/</code></span><span class="sc-detail">${esc((byKey.images || {}).detail || '单页最多本地化 12 张，失败保留原链接')}</span></span></label>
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
    const st = $('#snStats'); if (st) st.innerHTML = `已采用 <b>${kept.length}</b> / 排除 <b>${items.length - kept.length}</b>（共 ${items.length} 个模块）`;
    const box = $('#sniffBox');
    if (box) box.querySelectorAll('.sniff-mod').forEach(el => {
      const cb = el.querySelector('.mod-check'); const on = !!(cb && cb.checked);
      el.classList.toggle('on', on); el.classList.toggle('off', !on);
    });
    const ni = $('#snRuleName');
    if (ni && !ni.dataset.touched) ni.value = suggestName(kept);
  };
  const bindSniffBox = () => {
    const box = $('#sniffBox'); if (!box) return;
    box.onchange = (ev) => {
      const t = ev.target;
      if (t && t.classList && t.classList.contains('mod-check')) {
        const mid = t.getAttribute('data-mid');
        const items = ((sniffRes && sniffRes.modules) || {}).items || [];
        const it = items.find(x => x.id === mid); if (it) it.keep = !!t.checked;
        syncModUI();
      }
    };
    box.oninput = (ev) => {
      const t = ev.target;
      if (t && t.id === 'snRuleName') t.dataset.touched = '1';
    };
    const ids = () => ((sniffRes && sniffRes.modules) || {}).items || [];
    const all = $('#snAll', box), def = $('#snDef', box);
    if (all) all.onclick = () => {
      ids().forEach(x => { x.keep = true; });
      box.querySelectorAll('.mod-check').forEach(cb => { cb.checked = true; });
      syncModUI();
    };
    if (def) def.onclick = () => {
      const mp = {}; ids().forEach(x => { mp[x.id] = x; });
      box.querySelectorAll('.mod-check').forEach(cb => { const it = mp[cb.getAttribute('data-mid')]; cb.checked = !!(it && it.default_keep); });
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
        const elN = (d.elements || []).length, imgN = (d.images || {}).localized || 0;
        const modN = (((d.modules || {}).selected) || []).length;
        toast(`已抓取并入库：${d.item.title}${kindTxt}${modN ? ' · 按 ' + modN + ' 个模块抽取' : ''}${imgN ? ' · 图片本地化 ' + imgN + ' 张' : ''}${elN ? ' · 拆为 ' + elN + ' 个元素' : ''}`);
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

async function openAiModal() {
  aiState = { step: 'pick', status: null, cand: null, picked: new Set(), direction: '', confirm: null, result: null, ledger: null, prevStep: 'pick', busy: false, err: '' };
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
    body = `<div class="ai-sec">1. 选择资料 <span class="muted" id="aiPickedCnt">已选 ${s.picked.size} 条</span></div>
      ${cd ? `<div class="hint">当前库：${esc(cd.library_name || '')}${cd.library_mode === 'sensitive' ? '（敏感库：全部不可选）' : ''} · 可选 ${cd.selectable} / 共 ${cd.total} 条 · 最多选 ${maxN} 条；受保护（白名单）、敏感库、私密 / 机密级资料永不被引用。</div>` : ''}
      <div class="ai-cand">${rows || '<div class="muted" style="margin:8px">当前库暂无可分析的条目</div>'}</div>
      <div class="field" style="margin-top:10px"><label class="lb" for="aiDir">分析方向（可选，≤300 字）</label>
        <input type="text" id="aiDir" maxlength="300" value="${esc(s.direction)}" placeholder="例：归纳核心观点与可执行动作，标出资料间的矛盾"></div>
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

  const dirEl = $('#aiDir');
  if (dirEl) dirEl.oninput = e => { aiState.direction = e.target.value; };
  document.querySelectorAll('.ai-cb').forEach(cb => {
    cb.onchange = () => {
      const id = cb.dataset.id;
      const maxN = (aiState.cand && aiState.cand.max_items) || 8;
      if (cb.checked) {
        if (aiState.picked.size >= maxN) { cb.checked = false; toast('最多选择 ' + maxN + ' 条资料'); return; }
        aiState.picked.add(id);
      } else aiState.picked.delete(id);
      const btn = $('#aiConfirmBtn'); if (btn) btn.disabled = !aiState.picked.size;
      const cnt = $('#aiPickedCnt'); if (cnt) cnt.textContent = `已选 ${aiState.picked.size} 条`;
    };
  });
  const bConfirm = $('#aiConfirmBtn');
  if (bConfirm) bConfirm.onclick = () => once(bConfirm, async () => {
    const dir = (($('#aiDir') && $('#aiDir').value) || '').trim();
    aiState.direction = dir;
    if (!aiState.picked.size) { toast('请先勾选至少一条资料'); return; }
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
function renderSideStore() {
  const cur = (state.libs || []).find(l => l.library_id === state.curLib) || {};
  const nameEl = $('#sideLibName'), metaEl = $('#sideLibMeta'), kindEl = $('#sideLibKind'), nc = $('#navCount');
  if (nameEl) { nameEl.textContent = cur.name || '—'; nameEl.title = cur.name || ''; }
  const sens = cur.mode === 'sensitive';
  const n = (state.items || []).length;
  if (kindEl) { kindEl.textContent = sens ? '敏感库' : '通用库'; kindEl.className = 'v5n-store-kind' + (sens ? ' sens' : ''); }
  if (metaEl) metaEl.textContent = `${n} 条条目 · 数据仅在本机`;
  if (nc) nc.textContent = String(n);
}
function updateShell() {
  const wb = state.view === 'workbench';
  const cur = (state.libs || []).find(l => l.library_id === state.curLib) || {};
  const t = $('#v5Title'), sub = $('#v5Sub');
  if (t) t.textContent = wb ? '工作台' : (state.q ? '搜索结果' : (state.tag ? '标签筛选' : '全部知识'));
  if (sub) sub.textContent = wb ? '本地知识库 · 全部在你这台电脑上'
    : `${cur.name || '知识库'} · ${(state.items || []).length} 条 · ${state.q ? '搜索「' + state.q + '」' : state.tag ? '标签「' + state.tag + '」' : '本地存储'}`;
  const bh = $('#btnHome'), ba = $('#btnAll');
  if (bh) bh.classList.toggle('on', wb);
  if (ba) ba.classList.toggle('on', !wb);
  renderSideStore();
}
function ensureLibraryView() {
  if (state.view === 'library') return;
  state.view = 'library';
  const wb = $('#workbenchView'), lib = $('#libraryLayout');
  if (wb) wb.hidden = true; if (lib) lib.hidden = false;
  updateShell();
}
function switchView(v) {
  state.view = v;
  const wb = $('#workbenchView'), lib = $('#libraryLayout');
  if (wb) wb.hidden = v !== 'workbench';
  if (lib) lib.hidden = v === 'workbench';
  updateShell();
  if (v === 'workbench') loadWorkbench();
}
async function loadWorkbench(silent) {
  const libQ = 'library_id=' + encodeURIComponent(state.curLib || '');
  try {
    const [wb, gp] = await Promise.all([
      api('/workbench?' + libQ),
      api('/graph?' + libQ + '&limit=30').catch(() => null)
    ]);
    state.wb = wb; state.graph = gp;
    if (state.view === 'workbench') renderWorkbench(wb, gp);
  } catch (e) {
    if (!silent && state.view === 'workbench') { const box = $('#workbenchView'); if (box) box.innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
  }
}
function renderWorkbench(wb, gp) {
  const box = $('#workbenchView'); if (!box) return;
  const st = wb.stats || {};
  const cur = wb.library || {};
  const card = (n, l, cls) => `<div class="stat-card ${cls || ''}"><div class="stat-n">${esc(n == null ? 0 : n)}</div><div class="stat-l">${esc(l)}</div></div>`;
  const acts = { import: openImportModal, new: openNewModal, ai: () => openAiModal().catch(e => toast(e.message)) };
  box.innerHTML = `<div class="wb-inner">
    <section class="wb-hero">
      <div class="wb-hello">
        <div class="wb-greet">${esc(wb.greeting)}，欢迎回到归墟</div>
        <div class="wb-sub">${esc(wb.date_text)} · 当前库「${esc(cur.name || '')}」${cur.mode === 'sensitive' ? '（敏感库 · 禁止出网）' : '（通用库）'}</div>
      </div>
      <div class="wb-quick">${(wb.quick_actions || []).map(a => `<button type="button" class="wb-qbtn ${a.id === 'new' ? 'primary' : ''}" data-wb-act="${esc(a.id)}" title="${esc(a.hint || '')}">${esc(a.label)}</button>`).join('')}</div>
    </section>
    <section class="wb-stats">
      ${card(st.items_in_library, '当前库条目')}${card(st.items_total, '全部条目')}${card(st.libraries, '知识库')}
      ${card(st.elements, '混合内容元素')}${card(st.tags, '标签')}${card(st.summaries, '总结页')}${card(st.protected, '受保护条目')}
    </section>
    <div class="wb-grid">
      <section class="wb-card">
        <div class="wb-card-h">最近条目 <span class="muted">当前库最近更新</span></div>
        <div class="wb-recent">${(wb.recent || []).length ? wb.recent.map(r => `<button type="button" class="wb-row" data-wb-item="${esc(r.id)}">
          <span class="wb-row-t">${r.protected ? '<span class="dot ok" title="受保护"></span> ' : ''}${esc(r.title)}</span>
          <span class="wb-row-m">${esc(r.category || '收件箱')}${r.topic ? ' / ' + esc(r.topic) : ''} · ${esc(fmtTime(r.updated))}</span>
          ${r.tags && r.tags.length ? `<span class="wb-row-tags">${r.tags.slice(0, 4).map(t => `<span class="tag">${esc(t)}</span>`).join('')}</span>` : ''}
        </button>`).join('') : '<div class="empty" style="height:auto;padding:24px">这个库还没有条目，点右上角快速导入或新建</div>'}</div>
      </section>
      <div class="wb-col">
        <section class="wb-card">
          <div class="wb-card-h">热门标签 <span class="muted">点击按标签筛选条目</span></div>
          <div class="wb-tags">${(wb.tags_top || []).length ? wb.tags_top.map(t => `<button type="button" class="tag-chip" data-wb-tag="${esc(t.tag)}">${esc(t.tag)}<i>${esc(t.count)}</i></button>`).join('') : '<span class="muted" style="margin:0">暂无标签</span>'}</div>
        </section>
        <section class="wb-card">
          <div class="wb-card-h">关键词关系谱 <span class="muted">标签 + 标题关键词共现 · 本地计算</span></div>
          <div class="graph-wrap" id="graphWrap"></div>
        </section>
      </div>
    </div>
  </div>`;
  box.querySelectorAll('[data-wb-act]').forEach(b => b.onclick = () => { const fn = acts[b.dataset.wbAct]; if (fn) fn(); });
  box.querySelectorAll('[data-wb-item]').forEach(b => b.onclick = async () => { switchView('library'); await openItem(b.dataset.wbItem); });
  box.querySelectorAll('[data-wb-tag]').forEach(b => b.onclick = async () => { switchView('library'); await filterByTag(b.dataset.wbTag); });
  renderGraph(gp);
  renderSideStore();
}
function renderGraph(gp) {
  const wrap = $('#graphWrap'); if (!wrap) return;
  if (!gp || !gp.nodes || !gp.nodes.length) { wrap.innerHTML = '<div class="muted" style="margin:8px 0">当前库暂无可绘制的标签或关键词</div>'; return; }
  const W = 520, H = 300, cx = W / 2, cy = H / 2, rx = 198, ry = 110;
  const nodes = gp.nodes.slice(0, 30);
  const pos = {};
  const n = nodes.length;
  nodes.forEach((nd, i) => { const ang = (-Math.PI / 2) + (2 * Math.PI * i) / n; pos[nd.id] = { x: cx + rx * Math.cos(ang), y: cy + ry * Math.sin(ang) }; });
  const maxW = Math.max(1, ...((gp.edges || []).map(e => e.weight)));
  const edgesSvg = (gp.edges || []).filter(e => pos[e.source] && pos[e.target]).map(e => {
    const a = pos[e.source], b = pos[e.target];
    const sw = (0.6 + 1.8 * (e.weight / maxW)).toFixed(2);
    const op = e.kind === 'tag_tag' ? 0.55 : e.kind === 'tag_keyword' ? 0.35 : 0.22;
    return `<line x1="${a.x.toFixed(1)}" y1="${a.y.toFixed(1)}" x2="${b.x.toFixed(1)}" y2="${b.y.toFixed(1)}" stroke="currentColor" stroke-width="${sw}" stroke-opacity="${op}"/>`;
  }).join('');
  const nodeSvg = nodes.map(nd => {
    const p = pos[nd.id]; const isTag = nd.type === 'tag';
    const r = Math.min(11, 4 + Math.sqrt(nd.count || 1) * 2.2);
    return `<g class="gnode ${isTag ? 'gtag' : 'gkw'}" data-gtag="${isTag ? esc(nd.label) : ''}">
      <circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${r.toFixed(1)}"></circle>
      <text x="${p.x.toFixed(1)}" y="${(p.y + r + 11).toFixed(1)}" text-anchor="middle">${esc(String(nd.label).slice(0, 9))}</text>
    </g>`;
  }).join('');
  wrap.innerHTML = `<svg viewBox="0 0 ${W} ${H}" class="graph-svg" role="img" aria-label="关键词关系谱">${edgesSvg}${nodeSvg}</svg>
    <div class="graph-legend"><span><i class="lg tag"></i>标签</span><span><i class="lg kw"></i>标题关键词</span><span class="muted" style="margin:0">${esc(gp.stats ? gp.stats.nodes + ' 节点 · ' + gp.stats.edges + ' 连线' : '')} · 点击标签可筛选条目</span></div>`;
  wrap.querySelectorAll('.gnode').forEach(g => {
    if (g.dataset.gtag) g.onclick = async () => { switchView('library'); await filterByTag(g.dataset.gtag); };
  });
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
  if (e.key === 'Escape') closeModal();
  if ((e.ctrlKey || e.metaKey) && String(e.key).toLowerCase() === 'k') { e.preventDefault(); const q = $('#qInput'); if (q) { q.focus(); q.select(); } }
});

/* ---------- 事件绑定与启动 ---------- */
function bind() {
  $('#libSelect').onchange = async e => {
    try { await api('/libraries/current', { method: 'POST', body: JSON.stringify({ library_id: e.target.value }) }); state.selected = null; state.item = null; await loadLibs(); await loadItems(); if (state.view === 'workbench') loadWorkbench(); else renderDetail(); }
    catch (err) { toast(err.message); }
  };
  $('#tagBar').onclick = e => { const b = e.target.closest('.tag-chip'); if (b) filterByTag(b.dataset.tag || '').catch(err => toast(err.message)); };
  $('#btnHome').onclick = () => switchView('workbench');
  $('#btnAll').onclick = async () => { switchView('library'); try { await loadItems(); } catch (err) { toast(err.message); } };
  $('#btnGraph').onclick = () => { switchView('workbench'); setTimeout(() => { const g = $('#graphWrap'); if (g) g.scrollIntoView({ behavior: 'smooth', block: 'center' }); }, 320); };
  $('#searchForm').onsubmit = async e => {
    e.preventDefault();
    const q = $('#qInput').value.trim();
    try { if (!q) await loadItems(); else await doSearch(q); } catch (err) { toast(err.message); }
  };
  $('#list').onclick = e => { const b = e.target.closest('.item-card'); if (b) openItem(b.dataset.id); };
  $('#btnNew').onclick = openNewModal;
  $('#btnImport').onclick = openImportModal;
  $('#btnAi').onclick = () => openAiModal().catch(e => toast(e.message));
  $('#btnNote').onclick = () => openNoteModal();
  $('#btnSettings').onclick = openSettingsModal;
  $('#btnLogs').onclick = () => openLogsModal().catch(e => toast(e.message));
}
(async function boot() {
  applyZoom(); bind();
  try {
    await loadSettings(); await loadLibs();
    const qs = new URLSearchParams(location.search || '');
    const wantLib = qs.get('lib');
    if (wantLib && wantLib !== state.curLib) {
      try {
        await api('/libraries/current', { method: 'POST', body: JSON.stringify({ library_id: wantLib }) });
        await loadLibs();
      } catch (e) { toast('打开指定知识库失败：' + e.message); }
    }
    await loadItems();
    switchView('workbench');
    const wantItem = qs.get('item');
    if (wantItem) { switchView('library'); await openItem(wantItem); }
    if (qs.get('settings')) openSettingsModal();
  } catch (e) { toast(e.message); }
})();
