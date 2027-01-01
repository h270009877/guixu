/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 设置中心（ES Module；v0.30.0 从 app.js 拆出）
   拆分约定：本文件只放本模块的顶层函数 / 常量，并在文件末尾统一 export；
   需要的兄弟模块或 app.js 绑定全部在顶部 import（ES Module 原生机制，无打包步骤）。
   其它经典脚本（office-*.js / body-edit.js / fault-panel.js 等）仍按 window 上的原名访问，
   由 app.js 末尾的全局桥接统一挂回。 */
import { bindDlSettings, dlSettingsFormHtml } from './attachments.js';
import {
  $, AI_PROVIDER, api, applyZoom, bindNavPane, closeModal, confirmBox, esc, fmtTime, loadItems, loadLibs, loadWorkbench, modal, navPaneHtml, once, openItem, state, toast,
} from '../app.js';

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

/* ---------- 设置 · 视觉模型下拉（数据来自本机 Ollama /api/tags） ---------- */
var GX_visionModels = [];   // 最近一次读到的本机模型清单，重开设置时先秒填再刷新

function visionModelOptionsHtml(rows, cur) {
  const list = (rows || []).filter(m => m && m.name);
  const curName = cur || '';
  const names = list.map(m => m.name);
  const html = [];
  if (curName && !names.includes(curName)) {
    html.push(`<option value="${esc(curName)}" selected>${esc(curName)}（当前已填，本机未找到）</option>`);
  }
  list.forEach(m => {
    const tag = m.vision === false ? '非视觉模型' : (m.vision ? '视觉' : '');
    const ps = m.parameter_size ? ' · ' + m.parameter_size : '';
    const lab = m.name + (tag ? '（' + tag + '）' : '') + ps;
    html.push(`<option value="${esc(m.name)}" ${m.name === curName ? 'selected' : ''}>${esc(lab)}</option>`);
  });
  html.push(`<option value="__custom__" ${curName ? '' : 'selected'}>其他（手动输入模型名）…</option>`);
  return html.join('');
}

function syncVisionModelCustom() {
  const sel = $('#visionModel'), box = $('#visionModelCustom');
  if (!sel || !box) return;
  const custom = sel.value === '__custom__';
  box.hidden = !custom;
  if (custom) { box.focus(); }
}

function visionModelValue() {
  const sel = $('#visionModel'), box = $('#visionModelCustom');
  if (!sel) return ((box && box.value) || '').trim();
  if (sel.value === '__custom__') return ((box && box.value) || '').trim();
  return (sel.value || '').trim();
}

function applyVisionModelList(v, cur) {
  const sel = $('#visionModel'), hint = $('#visionModelHint');
  if (!v) return false;
  const rows = (Array.isArray(v.model_list) && v.model_list.length)
    ? v.model_list
    : (Array.isArray(v.models) ? v.models.map(n => ({ name: n })) : []);
  if (!rows.length) return false;
  GX_visionModels = rows;
  if (sel) {
    sel.innerHTML = visionModelOptionsHtml(rows, cur);
    syncVisionModelCustom();
  }
  if (hint) {
    const vn = rows.filter(m => m.vision !== false).length;
    hint.textContent = `本机 Ollama 已装 ${rows.length} 个模型（其中视觉模型 ${vn} 个）；选好后点「保存视觉模型配置」生效。`;
    hint.className = 'hint xa-vm-hint';
  }
  return true;
}

async function loadVisionModelList(baseUrl, curModel) {
  const hint = $('#visionModelHint');
  const url = ((baseUrl || '').trim() || 'http://127.0.0.1:11434').replace(/\/+$/, '');
  try {
    const r = await api('/ai/vision/test', { method: 'POST', timeout: 12000, body: JSON.stringify({ vision_base_url: url, vision_model: curModel || '' }) });
    const v = (r && r.vision) || {};
    if (!applyVisionModelList(v, curModel) && hint) {
      hint.textContent = v.message || '没有读到模型列表：请检查 Ollama 地址后点「刷新模型列表」。';
      hint.className = 'hint xa-vm-hint fail';
    }
    return v;
  } catch (e) {
    if (hint) { hint.textContent = '读取模型列表失败：' + ((e && e.message) || '请求失败'); hint.className = 'hint xa-vm-hint fail'; }
    return null;
  }
}

/* ---------- 设置 · AI 模型下拉（数据来自 POST /api/v1/ai/models，读不到时给内置候选） ---------- */
var GX_aiModels = [];   // 最近一次读到的 AI 模型清单（含 note 标注「内置候选」）

function aiModelOptionsHtml(rows, cur) {
  const list = (rows || []).filter(m => m && m.name);
  const curName = cur || '';
  const names = list.map(m => m.name);
  const html = [];
  if (curName && !names.includes(curName)) {
    html.push(`<option value="${esc(curName)}" selected>${esc(curName)}（当前已填，列表里没有）</option>`);
  }
  list.forEach(m => {
    const note = m.note ? '（' + m.note + '）' : '';
    html.push(`<option value="${esc(m.name)}" ${m.name === curName ? 'selected' : ''}>${esc(m.name + note)}</option>`);
  });
  html.push(`<option value="__custom__" ${curName ? '' : 'selected'}>其他（手动输入模型名）…</option>`);
  return html.join('');
}

function syncAiModelCustom() {
  const sel = $('#aiModel'), box = $('#aiModelCustom');
  if (!sel || !box) return;
  const custom = sel.value === '__custom__';
  box.hidden = !custom;
  if (custom) { box.focus(); }
}

function aiModelValue() {
  const sel = $('#aiModel'), box = $('#aiModelCustom');
  if (!sel) return ((box && box.value) || '').trim();
  if (sel.value === '__custom__') return ((box && box.value) || '').trim();
  return (sel.value || '').trim();
}

function applyAiModelList(d, cur) {
  const sel = $('#aiModel'), hint = $('#aiModelHint');
  if (!sel || !d) return false;
  const live = (Array.isArray(d.models) ? d.models : []).map(id => ({ name: String(id) }));
  const seen = new Set(live.map(m => m.name));
  (Array.isArray(d.suggested) ? d.suggested : []).forEach(id => {
    if (id && !seen.has(id)) { seen.add(id); live.push({ name: String(id), note: '内置候选' }); }
  });
  if (!live.length) return false;
  GX_aiModels = live;
  sel.innerHTML = aiModelOptionsHtml(live, cur);
  syncAiModelCustom();
  if (hint) {
    hint.textContent = (d.message || '已读取模型列表') + '；选好后点「保存 AI 服务配置」生效。';
    hint.className = 'hint xa-vm-hint' + (d.ok ? '' : ' fail');
  }
  return true;
}

async function loadAiModelList(opts) {
  const hint = $('#aiModelHint');
  const o = opts || {};
  try {
    const body = { ai_provider: o.provider || 'deepseek', ai_base_url: o.base || '' };
    if (o.key) body.ai_api_key = o.key;
    const d = await api('/ai/models', { method: 'POST', timeout: 12000, body: JSON.stringify(body) });
    if (!applyAiModelList(d, o.cur) && hint) {
      hint.textContent = ((d && d.message) || '没有读到模型列表') + '；可点「其他（手动输入模型名）…」手填。';
      hint.className = 'hint xa-vm-hint fail';
    }
    return d;
  } catch (e) {
    if (hint) { hint.textContent = '读取模型列表失败：' + ((e && e.message) || '请求失败'); hint.className = 'hint xa-vm-hint fail'; }
    return null;
  }
}

/* ---------- 设置 · 智能管家 AI 模型下拉（v0.30.1：独立缓存 / 独立接口 /ai/steward/models / 独立字段 steward_ai_*） ----------
   与上面的主 AI 模型下拉完全分开：GX_stewardAiModels、stewardAiModelValue()、/ai/steward/models
   都不与 GX_aiModels、aiModelValue()、/ai/models 共用，避免两套大模型配置互相串线。 */
var GX_stewardAiModels = [];

function syncStewardAiModelCustom() {
  const sel = $('#stewardAiModel'), box = $('#stewardAiModelCustom');
  if (!sel || !box) return;
  const custom = sel.value === '__custom__';
  box.hidden = !custom;
  if (custom) { box.focus(); }
}

function stewardAiModelValue() {
  const sel = $('#stewardAiModel'), box = $('#stewardAiModelCustom');
  if (!sel) return ((box && box.value) || '').trim();
  if (sel.value === '__custom__') return ((box && box.value) || '').trim();
  return (sel.value || '').trim();
}

function applyStewardAiModelList(d, cur) {
  const sel = $('#stewardAiModel'), hint = $('#stewardAiModelHint');
  if (!sel || !d) return false;
  const live = (Array.isArray(d.models) ? d.models : []).map(id => ({ name: String(id) }));
  const seen = new Set(live.map(m => m.name));
  (Array.isArray(d.suggested) ? d.suggested : []).forEach(id => {
    if (id && !seen.has(id)) { seen.add(id); live.push({ name: String(id), note: '内置候选' }); }
  });
  if (!live.length) return false;
  GX_stewardAiModels = live;
  sel.innerHTML = aiModelOptionsHtml(live, cur);
  syncStewardAiModelCustom();
  if (hint) {
    hint.textContent = (d.message || '已读取模型列表') + '；选好后点「保存智能管家 AI 配置」生效。';
    hint.className = 'hint xa-vm-hint' + (d.ok ? '' : ' fail');
  }
  return true;
}

async function loadStewardAiModelList(opts) {
  const hint = $('#stewardAiModelHint');
  const o = opts || {};
  try {
    const body = { steward_ai_provider: o.provider || 'deepseek', steward_ai_base_url: o.base || '' };
    if (o.key) body.steward_ai_api_key = o.key;
    const d = await api('/ai/steward/models', { method: 'POST', timeout: 12000, body: JSON.stringify(body) });
    if (!applyStewardAiModelList(d, o.cur) && hint) {
      hint.textContent = ((d && d.message) || '没有读到模型列表') + '；可点「其他（手动输入模型名）…」手填。';
      hint.className = 'hint xa-vm-hint fail';
    }
    return d;
  } catch (e) {
    if (hint) { hint.textContent = '读取模型列表失败：' + ((e && e.message) || '请求失败'); hint.className = 'hint xa-vm-hint fail'; }
    return null;
  }
}

/* ---------- v0.38.0：设置弹窗「左侧分组导航 + 右侧单组面板」（参考 Eagle 偏好设置） ----------
   设置项太多，原先一列长滚动很难找。现在按用途分成 10 组（SET_TABS）：左侧点哪组、右侧只显示哪组；
   每组仍由自己的「保存…」按钮单独保存（接口与字段完全不变）。settingsTab 记着上次看的分组，
   保存后弹窗重渲染、关掉再打开都仍停在该组。 */
let settingsTab = 'general';
const SET_TABS = [
  { id: 'general', label: '通用', icon: 'i-settings', title: '通用', sub: '界面缩放（决策 51-B：四档）' },
  { id: 'nav', label: '导航设置', icon: 'i-grid', title: '导航设置', sub: '侧栏入口显示 / 隐藏（睁眼 / 闭眼切换）· 自定义快捷启动软件' },
  { id: 'download', label: '下载与文件', icon: 'i-download', title: '下载文件设置（全局参数）', sub: '所有知识库 / 条目的单个下载与「全部下载」共用' },
  { id: 'network', label: '网络与出站', icon: 'i-globe', title: '出站网络请求（总开关）', sub: '敏感库始终禁止出站 · 开关变更写软件日志' },
  { id: 'ai', label: 'AI 智能分析', icon: 'i-sparkle', title: 'AI 智能分析（唯一出站口）', sub: 'OpenAI 兼容服务 · 确认发送后才会把节选发往以下服务' },
  { id: 'vision', label: '视觉模型', icon: 'i-img', title: '视觉模型（本地 Ollama · 图文总结精读）', sub: '只连本机 Ollama · 不出网、不花钱' },
  { id: 'steward', label: '智能管家 AI', icon: 'i-clock', title: '智能管家 AI 大模型接入', sub: '只给活知识「管家代管」与「自动化」用 · 独立配置' },
  { id: 'mcp', label: 'MCP 连接', icon: 'i-link', title: 'MCP 连接（AI 助手接入）', sub: '小白向导 · 自动配置 WorkBuddy，无需手动填写令牌' },
  { id: 'plugin', label: '浏览器插件', icon: 'i-link', title: '浏览器插件', sub: 'Chrome / Edge MV3 · 本机轻量采集入口' },
  { id: 'rules', label: '站点规则库', icon: 'i-filter', title: '站点规则库', sub: '导入弹窗与浏览器插件共用 · 可改名 / 启停 / 删除' },
  { id: 'backup', label: '备份与迁移', icon: 'i-shield', title: '备份与迁移', sub: '本地版本化备份 · 知识包（.kbpack）导出 / 导入' },
  { id: 'library', label: '知识库管理', icon: 'i-folder', title: '知识库管理', sub: '当前知识库出站策略 · 新建知识库' },
];
function openSettingsModal() {
  const cur = state.libs.find(l => l.library_id === state.curLib) || {};
  const zoom = localStorage.getItem('gx_zoom') || '100';
  const eff = cur.mode === 'sensitive' ? '敏感库（禁止一切出网）' : '通用库';
  const outbound = !!(state.settings && state.settings.outbound_enabled);
  const ai = Object.assign({ ai_enabled: false, ai_provider: 'deepseek', ai_base_url: 'https://api.deepseek.com', ai_model: 'deepseek-chat', ai_api_key_set: false, ai_api_key_masked: '' }, state.settings || {});
  const vis = Object.assign({ vision_enabled: false, vision_provider: 'ollama', vision_base_url: 'http://127.0.0.1:11434', vision_model: 'qwen2.5vl:7b', vision_timeout: 300 }, state.settings || {});
  /* v0.30.1：智能管家 AI 大模型接入（独立一套配置，只给活知识「管家代管」用；与「AI 智能分析」「视觉模型」互不读取） */
  const stw = Object.assign({ steward_ai_enabled: false, steward_ai_provider: 'deepseek', steward_ai_base_url: 'https://api.deepseek.com', steward_ai_model: 'deepseek-chat', steward_ai_api_key_set: false, steward_ai_api_key_masked: '', steward_ai_daily_budget: 40000 }, state.settings || {});

  /* 各组内容：与原「一列长滚动」里的各节一一对应，只是拆开；单小节组去掉重复的 h3，组名改由右侧面板头部显示 */
  const paneGeneral = `
    <div class="field"><label class="lb" for="setZoom">界面缩放（决策 51-B：四档）</label>
      <select id="setZoom">${['90', '100', '110', '125'].map(z => `<option value="${z}" ${z === zoom ? 'selected' : ''}>${z}%</option>`).join('')}</select></div>
`;
  const paneNav = navPaneHtml();
  const paneDownload = `
    ${dlSettingsFormHtml('set')}
`;
  const paneNetwork = `
    <div class="hint" style="margin-bottom:6px">当前：<b>${outbound ? '已开启' : '已关闭（默认）'}</b>。开启后外部请求（网页抓取 / AI 分析）才会出站；敏感库始终禁止出站；开关变更写软件日志。</div>
    <button class="btn small ${outbound ? 'danger' : ''}" id="swOutbound" type="button">${outbound ? '关闭出站网络请求' : '开启出站网络请求'}</button>
`;
  const paneAi = `
    <div class="hint" style="margin-bottom:6px">仅在你生成确认卡并点「确认发送」后，才会把所选资料的节选发往以下服务；敏感库、受保护（白名单）、私密 / 机密级资料永不被选中；关闭出站总开关时零请求。API Key 仅保存在本机设置文件，界面只显示脱敏值；配置变更写入软件日志（不含密钥）。</div>
    <div class="field"><label class="chk"><input type="checkbox" id="aiEnabled" ${ai.ai_enabled ? 'checked' : ''}> 启用 AI 智能分析</label></div>
    <div class="grid2">
      <div class="field"><label class="lb" for="aiProvider">服务商</label>
        <select id="aiProvider">${Object.keys(AI_PROVIDER).map(k => `<option value="${k}" ${k === ai.ai_provider ? 'selected' : ''}>${esc(AI_PROVIDER[k])}</option>`).join('')}</select></div>
      <div class="field"><label class="lb" for="aiModel">模型（从服务商模型列表选择）</label>
        <select id="aiModel" data-cur="${esc(ai.ai_model || '')}"></select>
        <input type="text" id="aiModelCustom" maxlength="80" placeholder="手动输入模型名，如 deepseek-chat" hidden style="margin-top:6px">
        <div class="xa-vm-row"><div class="hint xa-vm-hint" id="aiModelHint">正在读取模型列表…</div><button class="xa-mini-link" id="aiModelRefresh" type="button" title="按当前表单的服务商 / 接口地址 / API Key 重新读取模型列表">刷新模型列表</button></div>
      </div>
    </div>
    <div class="field"><label class="lb" for="aiBase">接口地址（OpenAI 兼容，https）</label><input type="text" id="aiBase" maxlength="500" value="${esc(ai.ai_base_url || '')}" placeholder="https://api.deepseek.com"></div>
    <div class="field"><label class="lb" for="aiKey">API Key ${ai.ai_api_key_set ? '（已配置，留空不修改）' : '（未配置）'}</label>
      <input type="password" id="aiKey" maxlength="300" autocomplete="off" placeholder="${ai.ai_api_key_set ? '已保存：' + esc(ai.ai_api_key_masked || '') + '（留空不改）' : 'sk-…'}"></div>
    <div class="ai-acts">
      <button class="btn small" id="aiSave" type="button">保存 AI 服务配置</button>
      <button class="btn small" id="aiTest" type="button" title="用当前表单里的服务商 / 接口地址 / 模型 / API Key 发一条 ping 验证连通性；不携带任何知识库资料，不写分析台账">测试连接</button>
      <span class="ai-acts-tip">按当前表单值实测：只发一条 ping，不带资料；未保存也能测</span>
    </div>
    <div id="aiTestOut" class="ai-test-out" hidden></div>
`;
  const paneVision = `
    <div class="hint" style="margin-bottom:6px">只连<b>本机</b> Ollama（默认 <code>127.0.0.1:11434</code>，不出网、不花钱），用于总结页的「图文总结（精读）」：逐张看图拆解，生成图文总结并把 HTML / PDF / ZIP / 标注图放进总结附件区。与「AI 智能分析」的 DeepSeek 文字分析<b>互不影响</b>。先在本机装好视觉模型：推荐 <code>ollama pull qwen2.5vl:7b</code>（12GB 显存可跑、单图约 5 秒）；<code>qwen3-vl:8b</code> 更聪明但本机实测单图常超 300 秒，不建议默认用。</div>
    <div class="field"><label class="chk"><input type="checkbox" id="visionEnabled" ${vis.vision_enabled ? 'checked' : ''}> 启用视觉模型（图文总结 · 精读）</label></div>
    <div class="grid2">
      <div class="field"><label class="lb" for="visionBase">Ollama 接口地址</label><input type="text" id="visionBase" maxlength="500" value="${esc(vis.vision_base_url || 'http://127.0.0.1:11434')}" placeholder="http://127.0.0.1:11434"></div>
      <div class="field"><label class="lb" for="visionModel">视觉模型（从本机已装模型中选择）</label>
        <select id="visionModel" data-cur="${esc(vis.vision_model || 'qwen2.5vl:7b')}"></select>
        <input type="text" id="visionModelCustom" maxlength="80" placeholder="手动输入模型名，如 qwen2.5vl:7b" hidden style="margin-top:6px">
        <div class="xa-vm-row"><div class="hint xa-vm-hint" id="visionModelHint">正在读取本机 Ollama 的模型列表…</div><button class="xa-mini-link" id="visionRefresh" type="button" title="按本页的地址重新读取本机 Ollama 已装的模型">刷新模型列表</button></div>
      </div>
    </div>
    <div class="field"><label class="lb" for="visionTimeout">单次调用超时（秒，30–600）</label><input type="number" id="visionTimeout" min="30" max="600" step="10" value="${esc(vis.vision_timeout || 300)}"></div>
    <div class="field"><label class="lb" for="visionWriter">文字归纳引擎（原文复盘 / 规则卡 / 提示词 / 验收清单）</label>
      <select id="visionWriter">
        <option value="auto"${(vis.vision_writer || 'auto') === 'auto' ? ' selected' : ''}>自动：有可用的文字模型（DeepSeek）就用它写（推荐，更会写）</option>
        <option value="local"${vis.vision_writer === 'local' ? ' selected' : ''}>只用本地视觉模型（不联网、不花钱）</option>
      </select>
      <div class="hint">看图的四维拆解始终用本页的本地视觉模型；这里只决定「读原文 → 写复盘」与「横向归纳成规则卡 / 提示词 / 清单」由谁写。选「自动」时，若 AI 服务未启用或没填密钥，会自动回退本地视觉模型。</div>
    </div>
    <div class="ai-acts">
      <button class="btn small" id="visionSave" type="button">保存视觉模型配置</button>
      <button class="btn small" id="aiVisionTest" type="button" title="按当前表单地址与模型名探测本机 Ollama（只读模型列表，不发送任何资料）">测试连接</button>
      <span class="ai-acts-tip">只用表单值探测本机 Ollama 的模型列表，不发送资料、不写台账</span>
    </div>
    <div id="visionTestOut" class="ai-test-out" hidden></div>
`;
  const paneSteward = `
    <div class="hint" style="margin-bottom:6px">这是单独的一套大模型接入，只决定活知识 › 待我定夺 ›「管家代管」以及活知识 ›「自动化」到点自动执行任务能不能用、用哪个模型。它与「AI 智能分析」「视觉模型」<b>分开保存、互不读取、互不覆盖</b>：改这里只影响管家，不会动到那两项；改那两项也不会影响管家。管家不占用活知识的 AI 授权与每日预算，单独计自己的每日 token 上限；敏感 / 受保护来源的候选照旧永不外发。API Key 仅保存在本机设置文件，界面只显示脱敏值；配置变更写软件日志（不含密钥）。</div>
    <div class="field"><label class="chk"><input type="checkbox" id="stewardAiEnabled" ${stw.steward_ai_enabled ? 'checked' : ''}> 启用智能管家 AI（用于「管家代管」与「自动化」）</label></div>
    <div class="grid2">
      <div class="field"><label class="lb" for="stewardAiProvider">服务商</label>
        <select id="stewardAiProvider">${Object.keys(AI_PROVIDER).map(k => `<option value="${k}" ${k === stw.steward_ai_provider ? 'selected' : ''}>${esc(AI_PROVIDER[k])}</option>`).join('')}</select></div>
      <div class="field"><label class="lb" for="stewardAiModel">模型（从管家这套配置的模型列表选择）</label>
        <select id="stewardAiModel" data-cur="${esc(stw.steward_ai_model || '')}"></select>
        <input type="text" id="stewardAiModelCustom" maxlength="80" placeholder="手动输入模型名，如 deepseek-chat" hidden style="margin-top:6px">
        <div class="xa-vm-row"><div class="hint xa-vm-hint" id="stewardAiModelHint">正在读取模型列表…</div><button class="xa-mini-link" id="stewardAiModelRefresh" type="button" title="按管家这一套的服务商 / 接口地址 / API Key 读取模型列表（与主 AI 的模型列表分开）">刷新模型列表</button></div>
      </div>
    </div>
    <div class="field"><label class="lb" for="stewardAiBase">接口地址（OpenAI 兼容，https）</label><input type="text" id="stewardAiBase" maxlength="500" value="${esc(stw.steward_ai_base_url || '')}" placeholder="https://api.deepseek.com"></div>
    <div class="field"><label class="lb" for="stewardAiKey">API Key ${stw.steward_ai_api_key_set ? '（智能管家已配置，留空不修改）' : '（智能管家未配置）'}</label>
      <input type="password" id="stewardAiKey" maxlength="300" autocomplete="off" placeholder="${stw.steward_ai_api_key_set ? '已保存：' + esc(stw.steward_ai_api_key_masked || '') + '（留空不改）' : 'sk-…（只填给管家用的 Key，不影响「AI 智能分析」的 Key）'}"></div>
    <div class="field"><label class="lb" for="stewardAiBudget">智能管家每日 token 上限（只统计管家自己的用量）</label>
      <input type="number" id="stewardAiBudget" min="0" max="10000000" step="1000" value="${esc(stw.steward_ai_daily_budget == null ? 40000 : stw.steward_ai_daily_budget)}">
      <div class="hint">0 表示不允许管家调用；管家用掉的 token 不计入活知识的「每日 AI 预算」，两边互不影响。</div></div>
    <div class="ai-acts">
      <button class="btn small" id="stewardAiSave" type="button">保存智能管家 AI 配置</button>
      <button class="btn small" id="stewardAiTest" type="button" title="用管家这一套的服务商 / 接口地址 / 模型 / API Key 发一条 ping 验证连通性；不携带任何知识库资料，不写分析台账">测试连接</button>
      <span class="ai-acts-tip">按管家这一套的表单值实测：只发一条 ping，不带资料；未保存也能测</span>
    </div>
    <div id="stewardAiTestOut" class="ai-test-out" hidden></div>
`;
  const panePlugin = `
    <div class="hint" style="margin-bottom:6px">安装：Chrome / Edge 打开扩展管理页 → 开启「开发者模式」→「加载已解压的扩展程序」→ 选择 <code>app/extension</code> 文件夹。插件只在本机通信（<code>127.0.0.1:8765</code>），点图标才读取当前页、不后台运行；出站总开关仍需在「网络与出站」里手动开启，插件不会自动开启。</div>
    <div class="plug-pair">
      <button class="btn small primary" id="pairGen" type="button">生成配对码</button>
      <span class="muted" style="margin:0">6 位数字 · 5 分钟内有效 · 一次有效；在插件弹窗里填入即可配对</span>
    </div>
    <div id="pairOut" class="plug-pair-out" hidden></div>
    <div class="plug-dev-head"><span>已配对设备</span><span class="muted" id="devCount"></span></div>
    <div id="devList" class="plug-devs"><div class="muted" style="margin:4px 0">正在读取…</div></div>
`;
  const paneRules = `
    <div class="cfg-lead">已保存规则：<span id="ruleCount"></span></div>
    <div class="hint" style="margin-bottom:6px">与导入弹窗「录入规则库」、浏览器插件共用同一份 <code>设置/嗅探规则库.json</code>；可改名 / 启停 / 删除。删除后下次遇到同结构页面会回到「嗅探 → 勾选」流程；停用后不参与命中（规则保留）。</div>
    <div id="ruleMgr" class="rule-mgr"><div class="muted" style="margin:4px 0">正在读取规则…</div></div>
`;
  const paneBackup = `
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
`;
  const paneLibrary = `
    <h3>当前知识库 · 出站策略</h3>
    <div class="hint" style="margin-bottom:6px">${esc(cur.name || '')}：<b>${esc(eff)}</b>（代次 ${esc(cur.generation || 1)}，校验${cur.verified ? '通过' : '未通过：' + esc(cur.reason)}）</div>
    ${cur.mode === 'sensitive'
      ? `<div class="hint">敏感库禁止该库内容触发任何出网请求（智能分析、总结页外部引擎、网页抓取等），且库内全部条目禁止导出。切回通用库需要输入库名确认。</div>
         <div class="field" style="margin-top:6px"><input type="text" id="egConfirm" placeholder="输入库名以确认：${esc(cur.name || '')}"></div>
         <button class="btn small" id="egToStd" type="button">改为通用库</button>`
      : `<div class="hint">通用库下：网页抓取已可用（仍需在「网络与出站」里开启「出站网络请求」总开关）。白名单已对齐为「受软件保护」（禁止导出、不被外部 AI 引用）；导出拦截与密级已生效。</div>
         <div class="field" style="margin-top:6px"><input type="text" id="egReason" maxlength="100" placeholder="改为敏感库的原因（可选）"></div>
         <button class="btn small danger" id="egToSens" type="button">改为敏感库</button>`}
    <hr>
    <h3>新建知识库</h3>
    <div class="field"><label class="lb" for="nlName">库名</label><input type="text" id="nlName" maxlength="40" placeholder="如 项目资料库"></div>
    <div class="field"><label class="lb" for="nlDesc">说明（可选）</label><input type="text" id="nlDesc" maxlength="80"></div>
    <div class="field"><label class="lb" for="nlMode">初始出站策略</label><select id="nlMode"><option value="standard">通用库（standard）</option><option value="sensitive">敏感库（sensitive，禁止出网）</option></select></div>
    <button class="btn small" id="nlSave" type="button">创建知识库</button>
`;
  const paneMcp = `
    <div class="mcp-set" id="mcpSetRoot">
      <div class="mcp-set-top">
        <div class="mcp-set-intro">
          <span class="mcp-kicker">WORKBUDDY · 本机直连</span>
          <h3>三步选好，让 AI 用上你的知识库</h3>
          <p>归墟会自动生成凭据并写好 WorkBuddy 配置，不用填写令牌、地址或 JSON。</p>
        </div>
        <div class="mcp-set-state loading" id="mcpSetState"><i></i><span>检查中</span></div>
      </div>
      <div class="mcp-set-msg" id="mcpSetMsg" role="status">正在检查本机连接…</div>
      <div class="mcp-reload-tip" id="mcpSetReloadTip" hidden><b>连上了但查询还慢？请彻底重启 WorkBuddy</b><span>只关窗口不算退出：请从任务栏托盘退出（或结束任务）后重新打开，再新建对话。没重启时它会继续使用旧工具，查询会明显更慢。</span></div>
      <div class="mcp-set-form" id="mcpSetForm">
        <div class="field">
          <label class="lb" for="mcpSetLib"><span class="mcp-step-num">1</span> 允许查看的知识库</label>
          <select id="mcpSetLib" disabled><option>正在读取知识库…</option></select>
          <div class="hint" id="mcpSetLibHint">只列出通用知识库；敏感库不会在这里授权。</div>
        </div>
        <div class="mcp-set-grid">
          <div class="field">
            <label class="lb" for="mcpSetPreset"><span class="mcp-step-num">2</span> 可以做什么</label>
            <select id="mcpSetPreset" disabled><option>正在读取选项…</option></select>
          </div>
          <div class="field">
            <label class="lb" for="mcpSetSecurity"><span class="mcp-step-num">3</span> 能读取什么级别</label>
            <select id="mcpSetSecurity" disabled><option>正在读取选项…</option></select>
          </div>
        </div>
        <div class="mcp-set-desc" id="mcpSetPresetHint">正在读取可选范围…</div>
        <div class="mcp-set-actions">
          <button class="btn primary mcp-set-main" id="mcpSetConnect" type="button" disabled>连接 WorkBuddy</button>
          <button class="btn mcp-set-withdraw" id="mcpSetDisconnect" type="button" hidden>断开并撤销凭据</button>
          <span class="mcp-set-assure">凭据只保存在本机配置里，页面不会再显示</span>
        </div>
      </div>
      <div class="mcp-set-usage">连接后：彻底退出并重开 WorkBuddy → 新建对话 → 问它「用归墟查一下……」。<button type="button" class="mcp-set-refresh" id="mcpSetRefresh">刷新状态</button></div>
      <details class="mcp-set-more" id="mcpSetMore">
        <summary>已授权的 AI 连接 <span id="mcpSetCount"></span></summary>
        <div id="mcpSetProfiles" class="mcp-set-profiles"><div class="muted">正在读取…</div></div>
      </details>
    </div>
  `;

  const active = SET_TABS.some(t => t.id === settingsTab) ? settingsTab : 'general';
  const curTab = SET_TABS.find(t => t.id === active) || SET_TABS[0];
  const panes = { general: paneGeneral, nav: paneNav, download: paneDownload, network: paneNetwork, ai: paneAi, vision: paneVision, steward: paneSteward, mcp: paneMcp, plugin: panePlugin, rules: paneRules, backup: paneBackup, library: paneLibrary };
  modal(`<div class="cfg-2col">
    <aside class="cfg-nav">
      <div class="cfg-nav-title">偏好设置</div>
      <nav class="cfg-nav-list" role="tablist" aria-label="设置分组">
        ${SET_TABS.map(t => `<button class="cfg-nav-item${t.id === active ? ' active' : ''}" type="button" role="tab" aria-selected="${t.id === active ? 'true' : 'false'}" data-set-tab="${t.id}"><svg class="ic"><use href="#${t.icon}"></use></svg><span>${esc(t.label)}</span></button>`).join('')}
      </nav>
    </aside>
    <section class="cfg-main">
      <div class="cfg-head">
        <h2 id="setTitle">${esc(curTab.title)}</h2>
        <span class="cfg-sub" id="setSub">${esc(curTab.sub || '')}</span>
        <button class="cfg-x" type="button" data-close title="关闭" aria-label="关闭">×</button>
      </div>
      <div class="cfg-panes" id="setPanes">
        ${SET_TABS.map(t => `<div class="cfg-pane" role="tabpanel" data-set-pane="${t.id}"${t.id === active ? '' : ' hidden'}>${panes[t.id] || ''}</div>`).join('')}
      </div>
      <div class="cfg-foot">
        <span class="cfg-foot-tip">各项设置单独保存、立即生效；保存后仍停在本组。<br>
          <span class="cfg-foot-dev">归墟 · 开发者 <b>jimmy-白石</b> · <a href="https://github.com/h270009877/" target="_blank" rel="noopener">github.com/h270009877</a> · <a href="/help.html" target="_blank" rel="noopener" data-gx-help>使用手册</a></span></span>
        <button class="btn primary" type="button" data-close>完成</button>
      </div>
    </section>
  </div>`, 'set-modal');
  /* 左侧导航切换：只切显示、不重建 DOM（各组表单与已填内容原样保留） */
  const setActiveTab = id => {
    if (!panes[id]) return;
    settingsTab = id;
    const t = SET_TABS.find(x => x.id === id) || SET_TABS[0];
    document.querySelectorAll('#modalRoot .cfg-nav-item').forEach(b => {
      const on = b.dataset.setTab === id;
      b.classList.toggle('active', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    document.querySelectorAll('#modalRoot .cfg-pane').forEach(p => { p.hidden = p.dataset.setPane !== id; });
    const tt = $('#setTitle'), sb = $('#setSub'), ps = $('#setPanes');
    if (tt) tt.textContent = t.title;
    if (sb) sb.textContent = t.sub || '';
    if (ps) ps.scrollTop = 0;
  };
  document.querySelectorAll('#modalRoot .cfg-nav-item').forEach(b => { b.onclick = () => setActiveTab(b.dataset.setTab); });
  $('#setZoom').onchange = e => { localStorage.setItem('gx_zoom', e.target.value); applyZoom(); };
  /* 视觉模型：先用手头清单秒填下拉，再按当前地址向本机 Ollama 拉最新列表 */
  const vsSel = $('#visionModel');
  if (vsSel) {
    const curVm = vsSel.dataset.cur || 'qwen2.5vl:7b';
    const cached = GX_visionModels.length ? GX_visionModels : [{ name: curVm, vision: null }];
    vsSel.innerHTML = visionModelOptionsHtml(cached, curVm);
    vsSel.onchange = syncVisionModelCustom;
    if ($('#visionModelCustom')) {
      $('#visionModelCustom').value = '';
      $('#visionModelCustom').hidden = true;
      $('#visionModelCustom').oninput = () => {
        const hint = $('#visionModelHint');
        if (hint && !hint.classList.contains('fail')) hint.textContent = '手动填写的模型名：保存前请确认本机已 ollama pull 过该模型。';
      };
    }
    syncVisionModelCustom();
    if ($('#visionRefresh')) $('#visionRefresh').onclick = e => {
      e.preventDefault();
      const b = $('#visionRefresh');
      if (b.disabled) return;
      b.disabled = true; b.textContent = '读取中…';
      loadVisionModelList(($('#visionBase').value || '').trim(), visionModelValue() || curVm).finally(() => {
        const b2 = $('#visionRefresh'); if (b2) { b2.disabled = false; b2.textContent = '刷新模型列表'; }
      });
    };
    loadVisionModelList(vis.vision_base_url || 'http://127.0.0.1:11434', curVm);
  }
  /* AI 模型：先秒填缓存，再按当前表单向服务商读取模型列表（读不到给内置候选） */
  const aiSel = $('#aiModel');
  if (aiSel) {
    const curAi = aiSel.dataset.cur || '';
    const aiCached = GX_aiModels.length ? GX_aiModels : [{ name: curAi || 'deepseek-chat' }];
    aiSel.innerHTML = aiModelOptionsHtml(aiCached, curAi);
    aiSel.onchange = syncAiModelCustom;
    if ($('#aiModelCustom')) {
      $('#aiModelCustom').value = '';
      $('#aiModelCustom').hidden = true;
      $('#aiModelCustom').oninput = () => {
        const hint = $('#aiModelHint');
        if (hint) { hint.textContent = '手动填写的模型名：保存前请确认服务商确实提供该模型。'; hint.className = 'hint xa-vm-hint'; }
      };
    }
    syncAiModelCustom();
    const readAiForm = keepCur => ({
      provider: ($('#aiProvider') && $('#aiProvider').value) || 'deepseek',
      base: (($('#aiBase') && $('#aiBase').value) || '').trim(),
      key: (($('#aiKey') && $('#aiKey').value) || '').trim(),
      cur: keepCur ? curAi : (aiModelValue() || curAi)
    });
    if ($('#aiModelRefresh')) $('#aiModelRefresh').onclick = e => {
      e.preventDefault();
      const b = $('#aiModelRefresh');
      if (b.disabled) return;
      b.disabled = true; b.textContent = '读取中…';
      loadAiModelList(readAiForm(false)).finally(() => {
        const b2 = $('#aiModelRefresh'); if (b2) { b2.disabled = false; b2.textContent = '刷新模型列表'; }
      });
    };
    if ($('#aiProvider')) $('#aiProvider').onchange = () => { loadAiModelList(readAiForm(true)); };
    loadAiModelList(readAiForm(true));
  }
  /* 智能管家 AI 模型：独立下拉（只读 steward_ai_* 这套配置；不与「AI 智能分析」的模型列表共用） */
  const stwSel = $('#stewardAiModel');
  if (stwSel) {
    const curStw = stwSel.dataset.cur || '';
    const stwCached = GX_stewardAiModels.length ? GX_stewardAiModels : [{ name: curStw || 'deepseek-chat' }];
    stwSel.innerHTML = aiModelOptionsHtml(stwCached, curStw);
    stwSel.onchange = syncStewardAiModelCustom;
    if ($('#stewardAiModelCustom')) {
      $('#stewardAiModelCustom').value = '';
      $('#stewardAiModelCustom').hidden = true;
      $('#stewardAiModelCustom').oninput = () => {
        const hint = $('#stewardAiModelHint');
        if (hint) { hint.textContent = '手动填写的模型名：保存前请确认服务商确实提供该模型。'; hint.className = 'hint xa-vm-hint'; }
      };
    }
    syncStewardAiModelCustom();
    const readStwForm = keepCur => ({
      provider: ($('#stewardAiProvider') && $('#stewardAiProvider').value) || 'deepseek',
      base: (($('#stewardAiBase') && $('#stewardAiBase').value) || '').trim(),
      key: (($('#stewardAiKey') && $('#stewardAiKey').value) || '').trim(),
      cur: keepCur ? curStw : (stewardAiModelValue() || curStw)
    });
    if ($('#stewardAiModelRefresh')) $('#stewardAiModelRefresh').onclick = e => {
      e.preventDefault();
      const b = $('#stewardAiModelRefresh');
      if (b.disabled) return;
      b.disabled = true; b.textContent = '读取中…';
      loadStewardAiModelList(readStwForm(false)).finally(() => {
        const b2 = $('#stewardAiModelRefresh'); if (b2) { b2.disabled = false; b2.textContent = '刷新模型列表'; }
      });
    };
    if ($('#stewardAiProvider')) $('#stewardAiProvider').onchange = () => { loadStewardAiModelList(readStwForm(true)); };
    loadStewardAiModelList(readStwForm(true));
  }
  if ($('#aiSave')) $('#aiSave').onclick = () => once($('#aiSave'), async () => {
    const pickedAi = aiModelValue();
    if (!pickedAi) { toast('请先选择一个模型，或选「其他」手动填写模型名'); return; }
    const patch = {
      ai_enabled: $('#aiEnabled').checked,
      ai_provider: $('#aiProvider').value,
      ai_base_url: ($('#aiBase').value || '').trim(),
      ai_model: pickedAi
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
  if ($('#aiTest')) $('#aiTest').onclick = async () => {
    const btn = $('#aiTest'), out = $('#aiTestOut');
    if (!btn || btn.disabled) return;
    const patch = {
      ai_provider: $('#aiProvider').value,
      ai_base_url: ($('#aiBase').value || '').trim(),
      ai_model: aiModelValue()
    };
    const key = ($('#aiKey').value || '').trim();
    if (key) patch.ai_api_key = key;
    const keySrc = key ? '本次输入的 API Key' : ((state.settings && state.settings.ai_api_key_set) ? '已保存的 API Key' : '未填写 API Key');
    btn.disabled = true; btn.textContent = '测试中…';
    if (out) { out.hidden = false; out.className = 'ai-test-out testing'; out.textContent = '正在测试连接（仅发送一条 ping，不携带任何知识库资料，不写分析台账）…'; }
    try {
      const r = await api('/ai/test', { method: 'POST', timeout: 30000, body: JSON.stringify(patch) });
      if (r && r.ok) {
        const detail = r.mock ? '本地离线模拟，未联网' : `HTTP ${r.http_status} · ${r.elapsed_ms} ms · ${keySrc}`;
        const msg = `✓ 连接成功：${AI_PROVIDER[r.provider] || r.provider} / ${r.model}（${detail}）`;
        if (out) { out.className = 'ai-test-out ok'; out.textContent = msg; }
        toast('AI 服务连接正常');
      } else {
        const msg = `× 连接失败：${(r && r.message) || '未知错误'}`;
        if (out) { out.className = 'ai-test-out fail'; out.textContent = msg; }
        toast('AI 服务连接失败，详见设置页提示');
      }
    } catch (e) {
      const msg = `× 测试失败：${(e && e.message) || '请求失败'}`;
      if (out) { out.className = 'ai-test-out fail'; out.textContent = msg; }
      toast('AI 服务连接失败，详见设置页提示');
    } finally {
      btn.disabled = false; btn.textContent = '测试连接';
    }
  };
  /* v0.30.1：智能管家 AI 大模型接入（只 PATCH steward_ai_* 字段，不触碰 ai_* / vision_*） */
  if ($('#stewardAiSave')) $('#stewardAiSave').onclick = () => once($('#stewardAiSave'), async () => {
    const pickedStw = stewardAiModelValue();
    if (!pickedStw) { toast('请先为智能管家选择一个模型，或选「其他」手动填写模型名'); return; }
    const budgetRaw = (($('#stewardAiBudget') && $('#stewardAiBudget').value) || '').trim();
    const budget = parseInt(budgetRaw, 10);
    if (!/^\d+$/.test(budgetRaw) || !isFinite(budget) || budget < 0 || budget > 10000000) { toast('智能管家每日 token 上限必须是 0–10000000 的整数'); return; }
    const patch = {
      steward_ai_enabled: $('#stewardAiEnabled').checked,
      steward_ai_provider: $('#stewardAiProvider').value,
      steward_ai_base_url: ($('#stewardAiBase').value || '').trim(),
      steward_ai_model: pickedStw,
      steward_ai_daily_budget: budget
    };
    const key = ($('#stewardAiKey').value || '').trim();
    if (key) patch.steward_ai_api_key = key;
    try {
      const s = await api('/settings', { method: 'PATCH', body: JSON.stringify(patch) });
      state.settings = Object.assign({}, state.settings, s.settings || {});
      toast('智能管家 AI 配置已保存（不影响其它 AI 设置）' + (key ? '（管家 Key 已更新）' : ''));
      openSettingsModal();
    } catch (e) { toast(e.message); }
  });
  if ($('#stewardAiTest')) $('#stewardAiTest').onclick = async () => {
    const btn = $('#stewardAiTest'), out = $('#stewardAiTestOut');
    if (!btn || btn.disabled) return;
    const patch = {
      steward_ai_provider: $('#stewardAiProvider').value,
      steward_ai_base_url: ($('#stewardAiBase').value || '').trim(),
      steward_ai_model: stewardAiModelValue()
    };
    const key = ($('#stewardAiKey').value || '').trim();
    if (key) patch.steward_ai_api_key = key;
    const keySrc = key ? '本次输入的 API Key' : ((state.settings && state.settings.steward_ai_api_key_set) ? '已保存的智能管家 API Key' : '未填写 API Key');
    btn.disabled = true; btn.textContent = '测试中…';
    if (out) { out.hidden = false; out.className = 'ai-test-out testing'; out.textContent = '正在测试智能管家 AI 连接（仅发送一条 ping，不携带任何知识库资料，不写分析台账）…'; }
    try {
      const r = await api('/ai/steward/test', { method: 'POST', timeout: 30000, body: JSON.stringify(patch) });
      if (r && r.ok) {
        const detail = r.mock ? '本地离线模拟，未联网' : `HTTP ${r.http_status} · ${r.elapsed_ms} ms · ${keySrc}`;
        const msg = `✓ 连接成功：${AI_PROVIDER[r.provider] || r.provider} / ${r.model}（${detail}）`;
        if (out) { out.className = 'ai-test-out ok'; out.textContent = msg; }
        toast('智能管家 AI 连接正常');
      } else {
        const msg = `× 连接失败：${(r && r.message) || '未知错误'}`;
        if (out) { out.className = 'ai-test-out fail'; out.textContent = msg; }
        toast('智能管家 AI 连接失败，详见设置页提示');
      }
    } catch (e) {
      const msg = `× 测试失败：${(e && e.message) || '请求失败'}`;
      if (out) { out.className = 'ai-test-out fail'; out.textContent = msg; }
      toast('智能管家 AI 连接失败，详见设置页提示');
    } finally {
      btn.disabled = false; btn.textContent = '测试连接';
    }
  };
  if ($('#visionSave')) $('#visionSave').onclick = () => once($('#visionSave'), async () => {
    const picked = visionModelValue();
    if (!picked) { toast('请先选择一个视觉模型，或选「其他」手动填写模型名'); return; }
    const patch = {
      vision_enabled: $('#visionEnabled').checked,
      vision_provider: 'ollama',
      vision_base_url: ($('#visionBase').value || '').trim() || 'http://127.0.0.1:11434',
      vision_model: picked,
      vision_timeout: parseInt($('#visionTimeout').value, 10) || 300,
      vision_writer: ($('#visionWriter') && $('#visionWriter').value) || 'auto'
    };
    try {
      const s = await api('/settings', { method: 'PATCH', body: JSON.stringify(patch) });
      state.settings = Object.assign({}, state.settings, s.settings || {});
      toast('视觉模型配置已保存');
      openSettingsModal();
    } catch (e) { toast(e.message); }
  });
  if ($('#aiVisionTest')) $('#aiVisionTest').onclick = async () => {
    const btn = $('#aiVisionTest'), out = $('#visionTestOut');
    if (!btn || btn.disabled) return;
    const patch = { vision_base_url: ($('#visionBase').value || '').trim(), vision_model: visionModelValue() };
    btn.disabled = true; btn.textContent = '测试中…';
    if (out) { out.hidden = false; out.className = 'ai-test-out testing'; out.textContent = '正在探测本机 Ollama（只读模型列表，不发送任何资料）…'; }
    try {
      const r = await api('/ai/vision/test', { method: 'POST', timeout: 20000, body: JSON.stringify(patch) });
      const v = (r && r.vision) || {};
      if (v.reachable) applyVisionModelList(v, visionModelValue() || v.model || '');
      const msg = (v.ok ? '✓ ' : '× ') + (v.message || '未知结果') + (v.models && v.models.length ? '（已装模型：' + v.models.slice(0, 8).join('、') + '）' : '');
      if (out) { out.className = 'ai-test-out ' + (v.ok ? 'ok' : 'fail'); out.textContent = msg; }
      toast(v.ok ? '视觉模型连接正常' : '视觉模型连接失败，详见设置页提示');
    } catch (e) {
      const msg = '× 测试失败：' + ((e && e.message) || '请求失败');
      if (out) { out.className = 'ai-test-out fail'; out.textContent = msg; }
      toast('视觉模型连接失败');
    } finally { btn.disabled = false; btn.textContent = '测试连接'; }
  };
  loadBackupList();
  bindDlSettings($('#modalRoot'), 'set');   /* v0.28.9：设置页里的「下载文件设置（全局参数）」一节 */
  bindPluginSettings();
  bindMcpSettings();
  bindRuleManager();
  bindNavPane();   /* v0.39.0：导航设置（显示/隐藏 + 快捷启动） */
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
/* ---------- MCP 连接：三步向导（自动凭据 / WorkBuddy 本机配置） ---------- */
function mcpScopeLabel(scope) {
  return ({ 'knowledge.read': '查看知识', 'analysis.ingest': '收集 AI 分析', 'knowledge.write': '整理知识', 'knowledge.archive': '归档 / 恢复',
            'agents.read': '查看智能体', 'agents.dispatch': '派发任务', 'agents.cancel': '取消任务' })[scope] || scope;
}
function bindMcpSettings() {
  const root = $('#mcpSetRoot'); if (!root) return;
  let data = null, busy = false, retryTimer = null, retryCount = 0;
  const stateEl = $('#mcpSetState'), msgEl = $('#mcpSetMsg'), libSel = $('#mcpSetLib'), presetSel = $('#mcpSetPreset'), secSel = $('#mcpSetSecurity');
  const connectBtn = $('#mcpSetConnect'), disconnectBtn = $('#mcpSetDisconnect');
  const setTone = (text, tone) => { if (!msgEl) return; msgEl.textContent = text || ''; msgEl.className = 'mcp-set-msg' + (tone ? ' ' + tone : ''); };
  const setState = (tone, text) => { if (!stateEl) return; stateEl.className = 'mcp-set-state ' + tone; stateEl.querySelector('span').textContent = text; };
  const sync = () => {
    if (!root.isConnected) return;
    const wb = data && data.workbuddy;
    connectBtn.disabled = busy || !wb || !wb.available || wb.state === 'error' || !data.libraries.length;
    disconnectBtn.disabled = busy;
    disconnectBtn.hidden = !(wb && wb.configured && wb.state !== 'error');
    $('#mcpSetRefresh').disabled = busy;
    connectBtn.textContent = busy ? '正在连接…' : (wb && wb.connected ? '更新连接设置' : (wb && wb.needs_repair ? '重新连接' : '连接 WorkBuddy'));
  };
  const presetHint = () => {
    if (!data) return;
    const p = data.presets.find(x => x.id === presetSel.value);
    $('#mcpSetPresetHint').textContent = p ? p.description : '';
  };
  const libHint = () => {
    const l = data && data.libraries.find(x => x.id === libSel.value);
    $('#mcpSetLibHint').textContent = l ? (l.description ? l.name + '：' + l.description : '仅允许 WorkBuddy 访问「' + l.name + '」这一个知识库。') : '只列出通用知识库；敏感库不会在这里授权。';
  };
  const fill = plain => {
    data = plain;
    const wb = data.workbuddy;
    const reloadTip = $('#mcpSetReloadTip');
    if (reloadTip) reloadTip.hidden = !wb.connected;
    const states = { connected: ['ok', '已连接'], needs_repair: ['warn', wb.configured ? '需要更新' : '需要重新连接'],
      not_connected: ['idle', '未连接'], not_detected: ['idle', '未检测到 WorkBuddy'], error: ['bad', '配置需检查'] };
    const st = states[wb.state] || ['idle', '状态未知'];
    setState(st[0], st[1]);
    setTone(wb.message, wb.connected ? 'ok' : (wb.state === 'needs_repair' ? 'warn' : (wb.state === 'error' ? 'bad' : '')));
    const oldLib = libSel.value, oldPreset = presetSel.value, oldSec = secSel.value;
    libSel.innerHTML = data.libraries.length ? data.libraries.map(x => `<option value="${esc(x.id)}">${esc(x.name)}</option>`).join('') : '<option value="">没有可用的通用知识库</option>';
    if (data.libraries.some(x => x.id === oldLib)) libSel.value = oldLib;
    else if (data.current_library_id) libSel.value = data.current_library_id;
    presetSel.innerHTML = data.presets.map(x => `<option value="${esc(x.id)}">${esc(x.label)}</option>`).join('');
    if (data.presets.some(x => x.id === oldPreset)) presetSel.value = oldPreset;
    else if (data.presets.some(x => x.id === 'collect')) presetSel.value = 'collect';
    secSel.innerHTML = data.security_options.map(x => `<option value="${esc(x.id)}">${esc(x.label)}</option>`).join('');
    if (data.security_options.some(x => x.id === oldSec)) secSel.value = oldSec;
    else if (data.security_options.some(x => x.id === 'internal')) secSel.value = 'internal';
    presetHint(); libHint();
    const names = {}; data.libraries.forEach(x => { names[x.id] = x.name; });
    const active = data.profiles || [];
    $('#mcpSetCount').textContent = active.length ? `（${active.length}）` : '';
    const box = $('#mcpSetProfiles');
    if (!active.length) {
      box.innerHTML = '<div class="mcp-set-empty">还没有授权。选好上面三项，点「连接 WorkBuddy」就会自动创建。</div>';
    } else {
      const level = { public: '仅公开级', internal: '公开 + 内部普通', private: '含私密级', confidential: '含机密级' };
      box.innerHTML = active.map(p => `<div class="mcp-profile">
        <div class="mcp-profile-text"><b>${esc(p.name || 'AI 连接')}</b><span>${esc((p.scopes || []).map(mcpScopeLabel).join('、'))}</span>
        <small>${esc((p.library_ids || []).map(id => names[id] || id).join('、'))} · ${esc(level[p.max_security] || p.max_security || '')}${p.last_used_at ? ' · 最近使用 ' + esc(fmtTime(p.last_used_at)) : ' · 尚未被使用'}</small></div>
        <button class="btn small mcp-profile-revoke" type="button" data-mcp-revoke="${esc(p.id)}">撤销授权</button></div>`).join('');
    }
  };
  const refresh = async () => { const r = await api('/mcp/ui/overview', { timeout: 15000 }); if (!root.isConnected) return false; fill((r && r.data) || {}); return true; };
  const load = async (autoRetry = 0) => {
    if (retryTimer) { clearTimeout(retryTimer); retryTimer = null; }
    busy = true; sync();
    try { await refresh(); retryCount = 0; autoRetry = 0; sync(); }
    catch (e) {
      if (!root.isConnected) return;
      const transient = !e.status || e.status === 404 || e.status >= 500;
      if (transient && autoRetry < 3) {
        /* 更新归墟后本地服务可能还在重启；短暂自动重读，避免界面一直停在“读取失败”。 */
        retryCount = autoRetry + 1;
        setState('loading', '重新读取中');
        setTone(`本地服务正在恢复，自动重试（${retryCount}/3）…`);
        retryTimer = setTimeout(() => { if (root.isConnected) load(retryCount); }, [800, 1500, 2500][autoRetry]);
      } else {
        retryCount = 0;
        setTone(((e && e.message) || '读取 MCP 连接状态失败') + '；请确认归墟已重启，再点「刷新状态」重试。', 'bad');
        setState('bad', '读取失败');
      }
    }
    finally { busy = false; if (root.isConnected) sync(); }
  };
  presetSel.onchange = presetHint;
  libSel.onchange = libHint;
  $('#mcpSetRefresh').onclick = () => { if (!busy) { retryCount = 0; load(0); } };
  connectBtn.onclick = async () => {
    if (busy || !data) return;
    if (!libSel.value) { setTone('请先选择一个可用的通用知识库', 'bad'); return; }
    busy = true; sync();
    try {
      const r = await api('/mcp/ui/workbuddy/connect', { method: 'POST', timeout: 20000, body: JSON.stringify({ preset: presetSel.value, library_ids: [libSel.value], max_security: secSel.value }) });
      if (root.isConnected) toast((r && r.data && r.data.message) || 'WorkBuddy 已连接，请重启 WorkBuddy 生效');
      try { await refresh(); } catch (ignore) {
        /* 写入已经成功，不能把“状态刷新失败”误报成“连接失败”。 */
        if (root.isConnected) { setTone('连接已成功，但状态还没刷新；请点「刷新状态」查看最新结果。', 'warn'); }
      }
    } catch (e) { if (root.isConnected) { setTone((e && e.message) || '连接失败，请稍后重试', 'bad'); toast((e && e.message) || '连接失败'); } }
    finally { busy = false; if (root.isConnected) sync(); }
  };
  disconnectBtn.onclick = async () => {
    if (busy || !data) return;
    busy = true; sync();
    try {
      const r = await api('/mcp/ui/workbuddy/disconnect', { method: 'POST', timeout: 15000, body: '{}' });
      if (root.isConnected) toast((r && r.data && r.data.message) || '已断开 WorkBuddy 并撤销凭据');
      try { await refresh(); } catch (ignore) {
        if (root.isConnected) { setTone('已断开并撤销凭据，但状态还没刷新；请点「刷新状态」查看最新结果。', 'warn'); }
      }
    } catch (e) { if (root.isConnected) { setTone((e && e.message) || '断开失败，请稍后重试', 'bad'); toast((e && e.message) || '断开失败'); } }
    finally { busy = false; if (root.isConnected) sync(); }
  };
  $('#mcpSetProfiles').onclick = async e => {
    const btn = e.target.closest('[data-mcp-revoke]'); if (!btn || busy || !data) return;
    busy = true; btn.disabled = true; sync();
    try {
      await api('/mcp/ui/profiles/' + encodeURIComponent(btn.dataset.mcpRevoke) + '/revoke', { method: 'POST', timeout: 15000, body: '{}' });
      if (root.isConnected) toast('已撤销该连接；对应凭据立即失效');
      try { await refresh(); } catch (ignore) {
        if (root.isConnected) { setTone('已撤销该连接，但状态还没刷新；请点「刷新状态」查看最新结果。', 'warn'); }
      }
    } catch (err) { if (root.isConnected) { btn.disabled = false; setTone((err && err.message) || '撤销失败，请稍后重试', 'bad'); toast((err && err.message) || '撤销失败'); } }
    finally { busy = false; if (root.isConnected) sync(); }
  };
  load();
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


export { _ruleEditId, _ruleList, bindPluginSettings, loadPluginDevices, renderPluginDevices, bindRuleManager, loadWebRules, renderWebRules, GX_visionModels, visionModelOptionsHtml, syncVisionModelCustom, visionModelValue, applyVisionModelList, loadVisionModelList, GX_aiModels, aiModelOptionsHtml, syncAiModelCustom, aiModelValue, applyAiModelList, loadAiModelList, GX_stewardAiModels, syncStewardAiModelCustom, stewardAiModelValue, applyStewardAiModelList, loadStewardAiModelList, settingsTab, SET_TABS, openSettingsModal, mcpScopeLabel, bindMcpSettings, loadBackupList, runBackupNow, verifyBackupVersion, b64ToBlob, exportKbpack, handleKbpackResult, sendKbpackImport, importKbpack };
