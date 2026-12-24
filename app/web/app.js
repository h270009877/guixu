/* 归墟 v0.1.0 前端（原生 JS，无构建） */
'use strict';

const state = { libs: [], curLib: null, items: [], q: '', selected: null, item: null, logs: [] };
const ACTIONS = {
  app_start: '启动', vault_open: '打开库', library_create: '新建库', library_switch: '切换库',
  library_egress_change: '出站策略', item_create: '新建条目', item_edit: '编辑条目', search: '检索',
  whitelist_mark: '加白名单', whitelist_unmark: '移白名单', egress_allowed: '出站通过', egress_blocked: '出站拒绝'
};
const WL_TEXT = { unmarked: '未标记', active: '白名单生效', stale: '已过期（内容已变更）', pending: '待复核（标记来源异常）' };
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
  clearTimeout(toast._t); toast._t = setTimeout(() => el.classList.remove('show'), 2200);
}
async function api(path, opt = {}) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), 15000);
  try {
    const res = await fetch('/api/v1' + path, { headers: { 'Content-Type': 'application/json' }, signal: ctl.signal, ...opt });
    let data = {};
    try { data = await res.json(); } catch (e) { /* 非 JSON 响应按状态码报错 */ }
    if (!res.ok) throw new Error((data.error && data.error.message) || ('请求失败（' + res.status + '）'));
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
}

async function loadItems() {
  state.q = '';
  const qInput = $('#qInput'); if (qInput) qInput.value = '';
  const d = await api('/items?library_id=' + encodeURIComponent(state.curLib || ''));
  state.items = d.items;
  $('#listTitle').textContent = '全部条目';
  $('#listCount').textContent = ` ${state.items.length} 条`;
  renderList();
}
async function doSearch(q) {
  state.q = q;
  const d = await api('/search?q=' + encodeURIComponent(q) + '&library_id=' + encodeURIComponent(state.curLib || ''));
  state.items = d.results.map(r => ({ ...r, _search: true }));
  $('#listTitle').textContent = `搜索「${q}」`;
  $('#listCount').textContent = ` ${d.hits} 条命中`;
  renderList();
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
    return `<button class="item-card ${it.id === state.selected ? 'active' : ''}" data-id="${esc(it.id)}" type="button">
      <div class="t">${wlDot(wl)}<span class="tx">${esc(it.title)}</span></div>
      <div class="m"><span>${esc(cat)}</span><span>·</span><span>v${esc(it.version)}</span><span>·</span><span>${esc(fmtTime(it.updated))}</span></div>
      ${snip}
    </button>`;
  }).join('');
}

async function openItem(id) {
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
  const wl = it.whitelist;
  const blocked = wl.library_blocked;
  const stateText = blocked ? `${WL_TEXT[wl.state] || wl.state} · 当前库为敏感库，白名单不生效` : (WL_TEXT[wl.state] || wl.state);
  const badgeCls = wl.state === 'active' && !blocked ? 'ok' : (wl.state === 'stale' || wl.state === 'pending' || blocked) ? 'warn' : 'neutral';
  const hasBlock = wl.state !== 'unmarked';
  const wlBtn = (wl.state === 'active' || wl.state === 'stale')
    ? `<button class="btn small" id="btnWl" type="button">${wl.state === 'stale' ? '按当前内容重新确认' : '修改白名单'}</button>`
    : `<button class="btn small" id="btnWl" type="button">加入白名单</button>`;
  box.innerHTML = `<article class="detail">
    <h1>${esc(it.title)}</h1>
    <div class="meta">
      <span>${esc(it.library_name)}${it.library_mode === 'sensitive' ? '（敏感库）' : ''}</span>
      <span>${esc(it.category || '收件箱')} / ${esc(it.topic || '通用')}</span>
      <span>v${esc(it.version)}</span><span>更新 ${esc(fmtTime(it.updated))}</span>
      <span><code>${esc(it.id)}</code></span>
    </div>
    <div class="tags">${(it.tags || []).map(t => `<span class="tag">${esc(t)}</span>`).join('') || '<span class="muted" style="margin:0">无标签</span>'}</div>
    <div class="actions">
      <button class="btn small" id="btnEdit" type="button">编辑</button>
      ${wlBtn}
      ${hasBlock ? '<button class="btn small danger" id="btnWlClear" type="button">移出白名单</button>' : ''}
      <button class="btn small" id="btnEgress" type="button">出站资格自检</button>
    </div>
    <div class="panel">
      <div class="ph">白名单标识 <span class="badge ${badgeCls}">${esc(stateText)}</span></div>
      <div class="pbody">
        <p>受信任范围：${wl.scopes && wl.scopes.length ? wl.scopes.map(s => `<code>${esc(s)}</code>`).join(' ') : '—'}</p>
        <p>标记编号：${wl.mark_id ? `<code>${esc(wl.mark_id)}</code>` : '—'}　绑定内容指纹：${wl.bound_content_hash ? `<code>${esc(String(wl.bound_content_hash).slice(0, 22))}…</code>` : '—'}</p>
        <p class="muted" style="margin-left:0">标记随 正文.md 持久保存；绑定 content_hash，正文或标题/标签/分类一改即失效（stale）；外部手改或只改清单判待复核（pending），一律不放行。</p>
        <div id="egressOut"></div>
      </div>
    </div>
    <pre class="body-text">${esc(it.body)}</pre>
  </article>`;
  $('#btnWl').onclick = openWlModal;
  if ($('#btnEdit')) $('#btnEdit').onclick = openEditModal;
  if ($('#btnWlClear')) $('#btnWlClear').onclick = clearWl;
  $('#btnEgress').onclick = runEgressCheck;
}

/* ---------- 白名单 ---------- */
function openWlModal() {
  const it = state.item;
  const scopes = (it.whitelist && it.whitelist.scopes && it.whitelist.scopes.length) ? it.whitelist.scopes : ['ai_analysis', 'summary_external'];
  modal(`<h2>${it.whitelist.state === 'unmarked' ? '加入白名单' : '确认白名单'}</h2>
    <div class="field"><div class="hint">条目：${esc(it.title)}</div></div>
    <div class="field">
      <label class="lb">受信任范围（标记后仅所选用途可读取该条目；默认全选）</label>
      <label class="check"><input type="checkbox" id="sc1" ${scopes.includes('ai_analysis') ? 'checked' : ''}> ai_analysis（智能分析）</label>
      <label class="check"><input type="checkbox" id="sc2" ${scopes.includes('summary_external') ? 'checked' : ''}> summary_external（总结页外部引擎）</label>
    </div>
    <div class="field"><label class="lb" for="wlReason">备注（可选，≤100 字）</label><input type="text" id="wlReason" maxlength="100" placeholder="例：对外可分享的验收规范"></div>
    <div class="hint">标记不升版本、不写快照；绑定当前内容指纹，之后任何修改都会让它失效，需要重新确认。</div>
    <div class="foot"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="wlSave" type="button">保存标记</button></div>`);
  $('#wlSave').onclick = () => once($('#wlSave'), async () => {
    const sc = [];
    if ($('#sc1').checked) sc.push('ai_analysis');
    if ($('#sc2').checked) sc.push('summary_external');
    if (!sc.length) { toast('至少选择一个受信任范围'); return; }
    try {
      const d = await api('/items/' + encodeURIComponent(it.id) + '/whitelist', { method: 'POST', body: JSON.stringify({ scopes: sc, reason: $('#wlReason').value.trim() }) });
      closeModal(); state.item = d.item; renderDetail(); toast('已加入白名单（标记不升版本）');
    } catch (e) { toast(e.message); }
  });
}
async function clearWl() {
  const it = state.item;
  try {
    const d = await api('/items/' + encodeURIComponent(it.id) + '/whitelist', { method: 'DELETE' });
    state.item = d.item; renderDetail(); toast('已移出白名单');
  } catch (e) { toast(e.message); }
}
async function runEgressCheck() {
  const it = state.item, out = $('#egressOut');
  out.innerHTML = '<div class="egress-result">正在本地判定…</div>';
  try {
    const r = await api('/egress/check', { method: 'POST', body: JSON.stringify({ library_id: it.library_id, item_ids: [it.id], purpose: 'ai_analysis' }) });
    const ok = r.allowed;
    let detail = '';
    if (!ok) {
      const map = { library_sensitive: '当前库是敏感库：禁止一切出站（白名单也不生效）', whitelist_unmarked: '条目未加入白名单', whitelist_stale: '白名单已过期：内容变了，需要重新确认', whitelist_pending: '标记待复核：来源异常或事件链不完整', scope_mismatch: '白名单范围不含 ai_analysis' };
      const ir = (r.items && r.items[0]) || {};
      detail = map[ir.reason] || map[r.reason] || r.reason;
    } else {
      detail = '判定通过（白名单生效 + 库为通用库 + 范围匹配）。注意：v0.1.0 未接入任何真实外部引擎，本次没有发出任何数据。';
    }
    out.innerHTML = `<div class="egress-result ${ok ? 'ok' : 'no'}"><b>${ok ? '允许出站（本地判定）' : '拒绝出站'}</b><br>${esc(detail)}<br><span class="muted" style="margin-left:0">决策：${esc(r.reason)} · 库策略：${esc(r.effective_mode)}（校验${r.policy_verified ? '通过' : '未通过'}） · 已写入软件日志</span></div>`;
  } catch (e) { out.innerHTML = `<div class="egress-result no">${esc(e.message)}</div>`; }
}

/* ---------- 新建 / 编辑 ---------- */
function openNewModal() {
  modal(`<h2>新建条目</h2>
    <div class="field"><label class="lb" for="fTitle">标题（必填）</label><input type="text" id="fTitle" maxlength="120"></div>
    <div class="field"><label class="lb" for="fCat">类别（留空进 00_收件箱；首次出现的类别自动给序号）</label><input type="text" id="fCat" placeholder="如 设计规范"></div>
    <div class="field"><label class="lb" for="fTopic">主题（必填，决策 45-B）</label><input type="text" id="fTopic" placeholder="如 精修验收"></div>
    <div class="field"><label class="lb" for="fTags">标签（逗号分隔）</label><input type="text" id="fTags" placeholder="精修, SOP"></div>
    <div class="field"><label class="lb" for="fBody">正文（Markdown）</label><textarea id="fBody" placeholder="## 一、适用范围&#10;…"></textarea></div>
    <div class="foot"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="fSave" type="button">保存</button></div>`);
  $('#fSave').onclick = () => once($('#fSave'), async () => {
    try {
      const d = await api('/items', { method: 'POST', body: JSON.stringify({ library_id: state.curLib, title: $('#fTitle').value.trim(), category: $('#fCat').value.trim(), topic: $('#fTopic').value.trim(), tags: $('#fTags').value, body: $('#fBody').value }) });
      closeModal(); await loadItems(); await loadLibs(); openItem(d.item.id); toast('已创建 v1 并生成快照');
    } catch (e) { toast(e.message); }
  });
}
function openEditModal() {
  const it = state.item;
  modal(`<h2>编辑条目 <span class="muted" style="margin-left:0">当前 v${esc(it.version)}</span></h2>
    <div class="field"><label class="lb" for="fTitle">标题</label><input type="text" id="fTitle" value="${esc(it.title)}" maxlength="120"></div>
    <div class="field"><label class="lb" for="fCat">类别</label><input type="text" id="fCat" value="${esc(it.category)}"></div>
    <div class="field"><label class="lb" for="fTopic">主题</label><input type="text" id="fTopic" value="${esc(it.topic)}"></div>
    <div class="field"><label class="lb" for="fTags">标签（逗号分隔）</label><input type="text" id="fTags" value="${esc((it.tags || []).join(', '))}"></div>
    <div class="field"><label class="lb" for="fBody">正文</label><textarea id="fBody">${esc(it.body)}</textarea></div>
    <div class="hint">保存会升版本、写快照；若已加入白名单，内容变更会让白名单变为「已过期」。</div>
    <div class="foot"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="fSave" type="button">保存新版本</button></div>`);
  $('#fSave').onclick = () => once($('#fSave'), async () => {
    try {
      const d = await api('/items/' + encodeURIComponent(it.id), { method: 'PATCH', body: JSON.stringify({ title: $('#fTitle').value.trim(), category: $('#fCat').value.trim(), topic: $('#fTopic').value.trim(), tags: $('#fTags').value, body: $('#fBody').value, expected_version: it.version }) });
      closeModal(); state.item = d.item; renderDetail(); await loadItems(); await loadLibs(); toast(`已保存为 v${d.item.version}`);
    } catch (e) { toast(e.message); }
  });
}

/* ---------- 设置 ---------- */
function openSettingsModal() {
  const cur = state.libs.find(l => l.library_id === state.curLib) || {};
  const zoom = localStorage.getItem('gx_zoom') || '100';
  const eff = cur.mode === 'sensitive' ? '敏感库（禁止一切出网）' : '通用库';
  modal(`<h2>设置</h2>
    <div class="field"><label class="lb" for="setZoom">界面缩放（决策 51-B：四档）</label>
      <select id="setZoom">${['90', '100', '110', '125'].map(z => `<option value="${z}" ${z === zoom ? 'selected' : ''}>${z}%</option>`).join('')}</select></div>
    <hr>
    <h3>当前知识库 · 出站策略</h3>
    <div class="hint" style="margin-bottom:6px">${esc(cur.name || '')}：<b>${esc(eff)}</b>（代次 ${esc(cur.generation || 1)}，校验${cur.verified ? '通过' : '未通过：' + esc(cur.reason)}）</div>
    ${cur.mode === 'sensitive'
      ? `<div class="hint">敏感库禁止该库内容触发任何出网请求（智能分析、总结页外部引擎、网页抓取等），白名单在敏感库也不生效。切回通用库需要输入库名确认。</div>
         <div class="field" style="margin-top:6px"><input type="text" id="egConfirm" placeholder="输入库名以确认：${esc(cur.name || '')}"></div>
         <button class="btn small" id="egToStd" type="button">改为通用库</button>`
      : `<div class="hint">通用库下，条目仍需白名单生效且用途匹配，才会被允许作为外部引擎输入（v0.1.0 尚未接入真实外部引擎）。</div>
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
function applyZoom() {
  const z = parseInt(localStorage.getItem('gx_zoom') || '100', 10);
  document.body.style.zoom = (z / 100).toString();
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
function modal(inner) {
  const root = $('#modalRoot');
  root.innerHTML = `<div class="modal-mask" data-mask><div class="modal" role="dialog" aria-modal="true">${inner}</div></div>`;
  root.querySelectorAll('[data-close]').forEach(b => b.onclick = closeModal);
  root.querySelector('[data-mask]').addEventListener('mousedown', e => { if (e.target.hasAttribute('data-mask')) closeModal(); });
}
function closeModal() { $('#modalRoot').innerHTML = ''; }
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeModal(); });

/* ---------- 事件绑定与启动 ---------- */
function bind() {
  $('#libSelect').onchange = async e => {
    try { await api('/libraries/current', { method: 'POST', body: JSON.stringify({ library_id: e.target.value }) }); state.selected = null; state.item = null; await loadLibs(); await loadItems(); renderDetail(); }
    catch (err) { toast(err.message); }
  };
  $('#searchForm').onsubmit = async e => {
    e.preventDefault();
    const q = $('#qInput').value.trim();
    try { if (!q) await loadItems(); else await doSearch(q); } catch (err) { toast(err.message); }
  };
  $('#list').onclick = e => { const b = e.target.closest('.item-card'); if (b) openItem(b.dataset.id); };
  $('#btnNew').onclick = openNewModal;
  $('#btnSettings').onclick = openSettingsModal;
  $('#btnLogs').onclick = () => openLogsModal().catch(e => toast(e.message));
}
(async function boot() {
  applyZoom(); bind();
  try { await loadLibs(); await loadItems(); } catch (e) { toast(e.message); }
})();
