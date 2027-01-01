/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 归墟前端入口 app.js（v0.30.0 起改为原生 ES Module：条目详情 → modules/detail.js、设置 → modules/settings.js、附件与下载设置 → modules/attachments.js、故障面板接入 → modules/faults.js；浏览器实际加载 app/tools/build_frontend.py 打包进 dist 的单文件产物，本文件保持可读源码）。
   原说明：归墟 v0.9.0 前端（原生 JS，无构建；界面 1:1 复刻 原型 v5.0：宽侧栏 + 圆角窗口 + 胶囊搜索 + 工作台 hm-* / 列表 list-row / 详情 detail-inner + 五页签）：工作台 / 总结页 / 标签筛选 / 关系谱 / 相似推荐 / 合规 / 采集 / 页面结构嗅探 / 浏览器插件配对与站点规则库 / AI 智能分析 / 文本入库 / 图文笔记 / 备份中心 / 知识包 */
'use strict';

import {
  closeFindBar, findRun, findSt, findStep, flashBodyText, loadSimilar, loadSummary, openFindBar, paintSumBar, paintSummaryTab, renderDetail, renderTabBody, switchDetailTab,
} from './modules/detail.js';
import { closeAttMenu, syncDesktopDownloadPrefs } from './modules/attachments.js';
import { openSettingsModal } from './modules/settings.js';
import { FAULT_ACTION_LABELS, installFaultBridge } from './modules/faults.js';
import * as __gxDetail from './modules/detail.js';
import * as __gxAttachments from './modules/attachments.js';
import * as __gxSettings from './modules/settings.js';
import * as __gxFaults from './modules/faults.js';

const state = { libs: [], curLib: null, items: [], allItems: [], q: '', tag: '', cat: '', secFilter: '', onlyWl: false, tags: [], selected: null, checked: [], item: null, logs: [], trash: [], trashCount: 0, settings: { outbound_enabled: false }, view: 'home', wb: null, graph: null, summary: null, similar: null, detailTab: 'summary', itemEvents: null, versions: null, sort: 'updated', dirs: [], dirClosed: {}, _dirClosedFor: null, homeAiQ: '', tocTab: 'outline', reqSeq: { open: 0, summary: 0, similar: 0, events: 0, versions: 0 }, nav: { hidden: [], shortcuts: [] } };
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
  ai_config_update: 'AI 服务配置', ai_connection_test: 'AI 连接测试', ai_blocked: 'AI 出站拒绝', ai_request: 'AI 请求', ai_response: 'AI 响应',
  steward_ai_config_update: '智能管家 AI 配置', steward_ai_connection_test: '智能管家 AI 连接测试',
  vision_config_update: '视觉模型配置', xiao_a_failed: '图文总结失败',
  summary_generate: '生成总结', summary_confirm: '确认总结', summary_edit: '编辑总结',
  summary_stale: '总结过期', summary_remove: '移除总结页', summary_restore: '恢复总结历史',
  note_capture_start: '文本入库', note_capture_done: '入库完成',
  backup_run: '运行备份', backup_run_failed: '备份失败', backup_verify: '校验备份',
  kbpack_export: '导出知识包', kbpack_import: '导入知识包',
  sniff_start: '嗅探开始', sniff_done: '嗅探完成', sniff_failed: '嗅探失败', sniff_rule_save: '嗅探规则录入',
  sniff_rule_update: '修改站点规则', sniff_rule_delete: '删除站点规则',
  plugin_pair_code: '生成配对码', plugin_pair: '插件配对', plugin_revoke: '撤销插件', plugin_capture: '插件采集',
  category_create: '新建目录', category_rename: '重命名目录', category_delete: '删除目录',
  item_lock: '锁定条目', item_unlock: '解锁条目', item_duplicate: '复制条目', item_delete: '移入回收站', item_restore: '恢复历史版本', trash_restore: '从回收站还原', trash_purge: '彻底删除条目', trash_empty: '清空回收站', trash_empty_failed: '清空回收站失败', office_create: '新建办公文件', office_save: '保存办公文件',
  ask_query: '问归墟', ask_append: '问归墟追加到条目', task_create: '新建任务', task_update: '编辑任务', task_move: '任务流转',
  task_block: '任务阻塞', task_comment: '任务评论', task_delete: '删除任务', cron_run: '定时任务运行', cron_update: '修改定时任务',
  cron_create: '新建定时任务', cron_delete: '删除定时任务', skill_toggle: '技能启停', skill_trial: '技能试跑',
  skill_learn: '学习技能', skill_draft_trial: '技能草稿试跑', skill_register: '登记技能', skill_draft_delete: '删除技能草稿',
  download_config_update: '下载文件设置',
  automation_create: '新建自动化任务', automation_update: '修改自动化任务', automation_delete: '删除自动化任务',
  automation_run: '自动化任务运行'
};
Object.assign(ACTIONS, FAULT_ACTION_LABELS);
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
  syncDesktopDownloadPrefs();   /* v0.28.9：把下载文件设置（全局参数）同步给桌面独立窗口 */
}

/* ---------- v0.39.0：导航设置（侧栏入口显示/隐藏 + 快捷启动软件） ----------
   后端：GET/PATCH /api/v1/nav/settings（存 <数据目录>/设置/导航设置.json）、POST /api/v1/nav/launch。
   侧栏入口用 data-nav="<key>" 标记；hidden 里列出的 key 在侧栏隐藏（闭眼），其余显示（睁眼）。
   快捷启动 shortcuts：[{id, name, cmd, hidden}]，显示在侧栏「回收站」下方，点一下即启动对应程序。 */
const NAV_ENTRIES = [
  { key: 'import', label: '导入资料' }, { key: 'home', label: '工作台' }, { key: 'all', label: '全部知识' },
  { key: 'inbox', label: '收件箱' }, { key: 'graph', label: '关键词图谱' }, { key: 'mind', label: '活知识' },
  { key: 'ask', label: '总归墟' },
  { key: 'tasks', label: '任务看板' }, { key: 'cron', label: '定时巡检' }, { key: 'skills', label: '技能中心' },
  { key: 'reader', label: '阅读室' }, { key: 'assist', label: '外部协助' }, { key: 'ai', label: '智能分析' }, { key: 'log', label: '操作日志' },
  { key: 'trash', label: '回收站' }, { key: 'spec', label: '数据格式' }, { key: 'settings', label: '设置' },
];
function navHiddenSet() { return new Set((state.nav && state.nav.hidden) || []); }
async function loadNavSettings() {
  try {
    const d = await api('/nav/settings');
    state.nav = { hidden: Array.isArray(d.hidden) ? d.hidden : [], shortcuts: Array.isArray(d.shortcuts) ? d.shortcuts : [] };
  } catch (e) { /* 读取失败不阻断启动：按默认全部显示 */ }
  applyNavSettings();
}
function applyNavSettings() {
  const hid = navHiddenSet();
  document.querySelectorAll('#sideNav [data-nav]').forEach(el => { el.hidden = hid.has(el.dataset.nav); });
  renderSideShortcuts();
}
function renderSideShortcuts() {
  const box = $('#sideShortcuts');
  if (!box) return;
  const list = ((state.nav && state.nav.shortcuts) || []).filter(s => !s.hidden);
  box.hidden = !list.length;
  box.innerHTML = list.map(s => `<button class="v5n-item v5n-short" type="button" data-shortcut-id="${esc(s.id)}" title="快捷启动：${esc(s.cmd)}"><svg class="ic"><use href="#i-launch"></use></svg><span class="v5n-tx">${esc(s.name)}</span></button>`).join('');
}
async function launchNavShortcut(payload, btn) {
  if (btn && btn.dataset.busy === '1') return;
  if (btn) { btn.dataset.busy = '1'; btn.disabled = true; }
  try {
    const r = await api('/nav/launch', { method: 'POST', body: JSON.stringify(payload), timeout: 20000 });
    toast(r.message || '已启动');
  } catch (e) {
    toast(e.message || '启动失败');
  } finally {
    if (btn) { btn.dataset.busy = ''; btn.disabled = false; }
  }
}
function hasExePick() { return !!(window.guixuDesktop && typeof window.guixuDesktop.chooseExe === 'function'); }
async function pickExeInto(input) {
  if (!hasExePick() || !input) return '';
  try {
    const res = await window.guixuDesktop.chooseExe();
    if (res && res.ok && res.path) { input.value = res.path; return res.path; }
  } catch (e) { toast('打开程序选择框失败：' + ((e && e.message) || '未知错误')); }
  return '';
}
async function patchNavSettings(patch, okMsg) {
  const d = await api('/nav/settings', { method: 'PATCH', body: JSON.stringify(patch) });
  state.nav = { hidden: Array.isArray(d.hidden) ? d.hidden : [], shortcuts: Array.isArray(d.shortcuts) ? d.shortcuts : [] };
  applyNavSettings();
  if (okMsg) toast(okMsg);
  return d;
}
function navPaneHtml() {
  const hid = navHiddenSet();
  const rows = NAV_ENTRIES.map(en => {
    const off = hid.has(en.key);
    return `<div class="cfg-navrow${off ? ' is-off' : ''}">
      <span class="cfg-navrow-tx">${esc(en.label)}</span>
      <span class="cfg-navrow-st">${off ? '已隐藏' : '显示中'}</span>
      <button class="cfg-eye${off ? ' is-off' : ''}" type="button" data-nav-eye="${en.key}" aria-pressed="${off ? 'false' : 'true'}" title="${off ? '已隐藏：点一下恢复显示（睁眼）' : '显示中：点一下隐藏（闭眼）'}"><svg class="ic"><use href="#${off ? 'i-eye-off' : 'i-eye'}"></use></svg></button>
    </div>`;
  }).join('');
  const scs = ((state.nav && state.nav.shortcuts) || []).map(s => `<div class="cfg-sc${s.hidden ? ' is-off' : ''}" data-sc-id="${esc(s.id)}">
      <div class="cfg-sc-row">
        <button class="cfg-eye${s.hidden ? ' is-off' : ''}" type="button" data-sc-eye="${esc(s.id)}" aria-pressed="${s.hidden ? 'false' : 'true'}" title="${s.hidden ? '已隐藏：点一下显示到侧栏（睁眼）' : '显示在侧栏：点一下隐藏（闭眼）'}"><svg class="ic"><use href="#${s.hidden ? 'i-eye-off' : 'i-eye'}"></use></svg></button>
        <input type="text" class="cfg-sc-name" data-sc-name="${esc(s.id)}" maxlength="24" value="${esc(s.name)}" placeholder="名称（如 CC Switch）" aria-label="快捷启动名称">
        <button class="btn small" type="button" data-sc-run="${esc(s.id)}" title="立即启动这个软件">启动</button>
        <button class="btn small" type="button" data-sc-del="${esc(s.id)}" title="删除这个快捷启动">删除</button>
      </div>
      <div class="cfg-sc-row">
        <input type="text" class="cfg-sc-cmd" data-sc-cmd="${esc(s.id)}" maxlength="500" value="${esc(s.cmd)}" placeholder="路径/命令，如 C:\\Apps\\CC Switch\\cc-switch.exe" aria-label="路径/命令" autocomplete="off" spellcheck="false">
        <button class="btn small cfg-sc-pick" type="button" data-sc-pick="${esc(s.id)}"${hasExePick() ? '' : ' hidden'} title="选择要启动的程序（.exe / .lnk / .bat / .cmd）">选择…</button>
      </div>
    </div>`).join('');
  const pickAttr = hasExePick() ? '' : ' hidden';
  return `
    <h3>导航入口显示 / 隐藏（睁眼 = 显示 · 闭眼 = 隐藏）</h3>
    <div class="hint" style="margin-bottom:8px">点每行右侧的眼睛即可切换：闭眼后左侧侧栏不显示该入口，改动立即保存。若把「设置」也隐藏了，仍可点右上角的齿轮图标打开设置。</div>
    <div class="cfg-navlist" id="navEyeList">${rows}</div>
    <hr>
    <h3>快捷启动（自定义添加常用软件）</h3>
    <div class="hint" style="margin-bottom:8px">填上软件的「路径/命令」，它会作为快捷启动项出现在左侧导航「回收站」下方，点一下即打开该软件；不想看到时点闭眼隐藏。支持「程序路径 参数…」，路径带空格时用英文双引号包住。</div>
    <div class="cfg-scs" id="navScList">${scs || '<div class="hint">还没有快捷启动项，在下面添加一个。</div>'}</div>
    <div class="cfg-sc-add">
      <div class="cfg-sc-row">
        <input type="text" id="navNewName" maxlength="24" placeholder="名称（如 CC Switch）" aria-label="新快捷启动名称">
        <button class="btn small" type="button" id="navNewAdd">＋ 添加到侧栏</button>
      </div>
      <div class="cfg-sc-row">
        <input type="text" id="navNewCmd" maxlength="500" placeholder="路径/命令，如 C:\\Users\\…\\CC Switch\\cc-switch.exe" aria-label="新快捷启动路径或命令" autocomplete="off" spellcheck="false">
        <button class="btn small" type="button" id="navNewPick"${pickAttr} title="选择要启动的程序（.exe / .lnk / .bat / .cmd）">选择…</button>
      </div>
    </div>`;
}
function bindNavPane() {
  const root = document.querySelector('#modalRoot [data-set-pane="nav"]');
  if (!root) return;
  const panesBox = $('#setPanes');
  const rerender = () => {
    const keep = panesBox ? panesBox.scrollTop : 0;
    root.innerHTML = navPaneHtml();
    bindNavPane();
    if (panesBox) panesBox.scrollTop = keep;
  };
  root.querySelectorAll('[data-nav-eye]').forEach(btn => {
    btn.onclick = () => once(btn, async () => {
      const key = btn.dataset.navEye;
      const set = navHiddenSet();
      const off = !set.has(key);
      if (off) set.add(key); else set.delete(key);
      const hidden = NAV_ENTRIES.map(en => en.key).filter(k => set.has(k));
      try {
        await patchNavSettings({ hidden }, off ? '已隐藏该导航入口（闭眼）' : '已恢复显示该导航入口（睁眼）');
        rerender();
      } catch (e) { toast(e.message); }
    });
  });
  const scById = id => (((state.nav && state.nav.shortcuts) || []).find(s => s.id === id) || null);
  const saveList = async (list, okMsg) => {
    try { await patchNavSettings({ shortcuts: list }, okMsg); rerender(); return true; }
    catch (e) { toast(e.message); rerender(); return false; }
  };
  root.querySelectorAll('[data-sc-eye]').forEach(btn => {
    btn.onclick = () => once(btn, async () => {
      const s = scById(btn.dataset.scEye); if (!s) return;
      const list = state.nav.shortcuts.map(x => x.id === s.id ? Object.assign({}, x, { hidden: !x.hidden }) : Object.assign({}, x));
      await saveList(list, s.hidden ? `已显示快捷启动「${s.name}」（睁眼）` : `已隐藏快捷启动「${s.name}」（闭眼）`);
    });
  });
  root.querySelectorAll('[data-sc-name]').forEach(inp => {
    inp.onchange = async () => {
      const s = scById(inp.dataset.scName); if (!s) return;
      const name = (inp.value || '').trim();
      if (name === s.name) return;
      const list = state.nav.shortcuts.map(x => x.id === s.id ? Object.assign({}, x, { name }) : Object.assign({}, x));
      await saveList(list, '已保存名称');
    };
  });
  root.querySelectorAll('[data-sc-cmd]').forEach(inp => {
    inp.onchange = async () => {
      const s = scById(inp.dataset.scCmd); if (!s) return;
      const cmd = (inp.value || '').trim();
      if (cmd === s.cmd) return;
      const list = state.nav.shortcuts.map(x => x.id === s.id ? Object.assign({}, x, { cmd }) : Object.assign({}, x));
      await saveList(list, '已保存路径/命令');
    };
  });
  root.querySelectorAll('[data-sc-pick]').forEach(btn => {
    btn.onclick = async () => {
      const s = scById(btn.dataset.scPick); if (!s) return;
      const row = btn.closest('.cfg-sc');
      const inp = row && row.querySelector('[data-sc-cmd]');
      const p = await pickExeInto(inp);
      if (p && inp) await inp.onchange();
    };
  });
  root.querySelectorAll('[data-sc-run]').forEach(btn => {
    btn.onclick = async () => {
      const s = scById(btn.dataset.scRun); if (!s) return;
      const row = btn.closest('.cfg-sc');
      const inp = row && row.querySelector('[data-sc-cmd]');
      const cmd = ((inp && inp.value) || s.cmd || '').trim();
      if (!cmd) { toast('请先填写「路径/命令」，或点「选择…」挑选程序'); return; }
      await launchNavShortcut({ cmd, name: s.name }, btn);
    };
  });
  root.querySelectorAll('[data-sc-del]').forEach(btn => {
    btn.onclick = () => once(btn, async () => {
      const s = scById(btn.dataset.scDel); if (!s) return;
      if (!window.confirm(`删除快捷启动「${s.name}」？（只删这个入口，不会删除软件本身）`)) return;
      const list = state.nav.shortcuts.filter(x => x.id !== s.id).map(x => Object.assign({}, x));
      await saveList(list, `已删除快捷启动「${s.name}」`);
    });
  });
  if ($('#navNewPick')) $('#navNewPick').onclick = async () => {
    const inp = $('#navNewCmd');
    const p = await pickExeInto(inp);
    if (p && $('#navNewName') && !($('#navNewName').value || '').trim()) {
      const base = p.split(/[\\/]/).pop().replace(/\.[^.]+$/, '');
      $('#navNewName').value = base.slice(0, 24);
    }
  };
  if ($('#navNewAdd')) $('#navNewAdd').onclick = () => once($('#navNewAdd'), async () => {
    const name = (($('#navNewName').value || '').trim());
    const cmd = (($('#navNewCmd').value || '').trim());
    if (!name) { toast('请先填写快捷启动的「名称」（如 CC Switch）'); return; }
    if (!cmd) { toast('请先填写要启动的「路径/命令」，或点「选择…」挑选程序'); return; }
    const list = (state.nav.shortcuts || []).map(x => Object.assign({}, x)).concat([{ id: '', name, cmd, hidden: false }]);
    try {
      await patchNavSettings({ shortcuts: list }, `已添加快捷启动「${name}」，已显示在左侧导航`);
      rerender();
    } catch (e) { toast(e.message); }
  });
}

async function loadItems() {
  state.q = ''; state.tag = ''; state.cat = ''; state.secFilter = ''; state.onlyWl = false;
  if (state.view === 'inbox') state.cat = '未分类';
  const qInput = $('#qInput'); if (qInput) qInput.value = '';
  const clr = $('#gclear'); if (clr) clr.hidden = true;
  const [d, tg, dc, tr] = await Promise.all([
    api('/items?library_id=' + encodeURIComponent(state.curLib || '')),
    api('/tags?library_id=' + encodeURIComponent(state.curLib || '')).catch(() => ({ tags: [] })),
    api('/categories?library_id=' + encodeURIComponent(state.curLib || '')).catch(() => ({ folders: [] })),
    api('/trash?library_id=' + encodeURIComponent(state.curLib || '')).catch(() => ({ entries: [] }))
  ]);
  state.allItems = d.items;
  state.tags = tg.tags || [];
  state.dirs = Array.isArray(dc.folders) ? dc.folders : [];
  state.trash = Array.isArray(tr.entries) ? tr.entries : [];
  state.trashCount = state.trash.length;
  applyItemFilter();
  $('#listTitle').textContent = state.view === 'inbox' ? '收件箱' : '全部知识';
  renderListFilters();
  renderList();
  updateShell();
}
/* 目录树 / 列表共用的排序（默认更新时间倒序；可选导入时间 / 标题；本机收藏置顶） */
function sortItemsForList(list) {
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
  return list;
}
function dirNormCat(c) { const s = String(c == null ? '' : c).trim(); return (!s || s === '未分类') ? '' : s; }
function inDirCat(cat, path) {
  if (path === '未分类') return !dirNormCat(cat);
  const c = dirNormCat(cat);
  return c === path || c.startsWith(path + '/');
}
function applyItemFilter() {
  let list = (state.allItems || []).slice();
  if (state.onlyWl) list = list.filter(it => (it.whitelist && it.whitelist.state !== 'unmarked') || it.protected);
  /* 目录树：选中目录时显示该目录及其子目录下的全部条目；未分类只看没有分类的条目 */
  if (state.cat) list = list.filter(it => inDirCat(it.category, state.cat));
  if (state.secFilter) list = list.filter(it => (it.security_level || 'public') === state.secFilter);
  if (state.tag) list = list.filter(it => (it.tags || []).some(t => String(t).toLowerCase() === state.tag.toLowerCase()));
  list = sortItemsForList(list);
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
/* 标签 chip 筛选（v0.20.4 修：不再用接口按标签过滤的结果覆盖 state.allItems——那会导致再点一次取消筛选时
   只剩上次命中的条目；改为保留全量 allItems，只切 state.tag，条目 / 目录计数都由 applyItemFilter 统一算） */
async function filterByTag(tag) {
  ensureLibraryView();
  state.tag = tag || ''; state.q = ''; clearListSearch();
  applyItemFilter();
  renderListFilters();
  if (state.tag) $('#listTitle').textContent = `标签「${state.tag}」`;
  renderList();
  updateShell();   /* 取消标签时由 updateShell 把标题恢复为 目录名 / 收件箱 / 全部知识 */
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
/* 条目单行模板：列表栏唯一行样式（v0.20.4 起目录树里也复用它）。
   depth ≥ 1 表示条目在目录树内（按 depth*12px 缩进、可拖到目录上移动）；平铺（搜索结果）传 0 或省略。 */
function itemRowHtml(it, depth) {
  const wl = it.whitelist || { state: 'unmarked' };
  const on = it.id === state.selected;
  const chk = (state.checked || []).includes(it.id);
  const locked = !!it.locked;
  const fav = isFav(it.id);
  const inDir = depth > 0;
  let mini = '';
  if (locked) mini += '<span class="li-mini li-mini-lock" title="已锁定：不可编辑、重命名、删除"><svg class="ic"><use href="#i-lock"></use></svg></span>';
  if (wl.state !== 'unmarked') {
    const wt = { active: '白名单 · 生效（受软件保护）', stale: '白名单 · 已失效（内容已变更）', pending: '白名单 · 待复核', blocked: '白名单 · 已拦截' }[wl.state] || '白名单';
    mini += `<span class="li-mini li-mini-wl ${esc(wl.state)}" title="${wt}"><svg class="ic"><use href="#i-shield"></use></svg></span>`;
  }
  if (it.security_level && it.security_level !== 'public') mini += `<span class="li-mini li-mini-sec" title="保密级别：${esc(SEC[it.security_level] || it.security_level)}">密</span>`;
  const tip = it.title + (it.category ? ' · ' + it.category : '');
  // v0.20.6：一级子条目缩进基线 24 + 12 = 36px（复选框列退到原标题起点），每深一级 +12px
  return `<div class="list-row${inDir ? ' in-dir' : ''}${locked ? ' is-locked' : ''}${fav ? ' is-fav' : ''}" role="listitem" data-id="${esc(it.id)}"${inDir ? ` draggable="${locked ? 'false' : 'true'}" style="--ind:${24 + depth * 12}px"` : ''}>
      <button class="li-check${chk ? ' on' : ''}" type="button" data-action="sel" data-id="${esc(it.id)}" title="选择以批量标记白名单" aria-label="选择"><svg class="ic"><use href="#i-check"></use></svg></button>
      <button class="list-item${on ? ' active' : ''}" type="button" data-action="open" data-id="${esc(it.id)}" title="${esc(tip)}">
        <span class="li-top">${typeIc(it.type)}<span class="li-title">${esc(it.title)}</span>${mini}<span class="li-date">${esc(shortDate(it.updated || it.created))}</span></span>
      </button>
      <button class="li-fav${fav ? ' on' : ''}" type="button" data-action="fav" data-id="${esc(it.id)}" title="${fav ? '已收藏（本机置顶）：点击取消收藏' : '收藏（仅存本机，置顶到最前）'}" aria-label="${fav ? '取消收藏' : '收藏'}" aria-pressed="${fav ? 'true' : 'false'}"><svg class="ic"><use href="#i-star"></use></svg></button>
    </div>`;
}
function emptyListHtml() {
  return `<div class="empty"><div class="em-ic"><svg class="ic"><use href="#i-book"></use></svg></div><h3>${state.q ? '没有命中' : state.onlyWl ? '没有受保护的条目' : '这个库还没有条目'}</h3><p>${state.q ? '换个词试试，或清空搜索查看全部' : '点左下角「导入资料」或「新建条目」开始收集'}</p></div>`;
}
function renderList() {
  const box = $('#list');
  if (!box) return;
  /* v0.20.4：目录树与条目融合（列表 = 目录分组 + 条目，侧栏不再放目录）。
     搜索结果仍是平铺列表；其余（全部知识 / 收件箱 / 标签筛选）都按目录树渲染。 */
  const searchMode = !!state.q || (state.items[0] && state.items[0]._search);
  if (!searchMode) {
    const treeHtml = renderDirTreeHtml();
    if (!state.items.length && treeHtml.indexOf('data-dir-path=') < 0) { box.innerHTML = emptyListHtml(); return; }
    box.innerHTML = treeHtml;
    return;
  }
  if (!state.items.length) { box.innerHTML = emptyListHtml(); return; }
  const selTools = dirSelToolsHtml();
  box.innerHTML = (selTools ? `<div class="dir-grp list-dir-grp"><span>${state.q ? '搜索结果' : '列表'}</span>${selTools}</div>` : '')
    + state.items.map(it => itemRowHtml(it, 0)).join('');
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
    /* v0.25：从任务「来源原句」回跳时，渲染后定位并高亮正文中的原句 */
    if (opts.highlight) setTimeout(() => { if (state.item && state.item.id === id) flashBodyText(opts.highlight); }, 180);
    /* v0.20.4：条目就在列表（目录树）里，直接切换行的选中态即可，不必重绘整棵树 */
    document.querySelectorAll('.list-row .list-item').forEach(el => el.classList.toggle('active', el.dataset.id === id));
    const pane = $('#detailPane'); if (pane) pane.scrollTop = 0;
    updateBackTop();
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
    /* v0.20.4：目录已并入列表栏，条目右键直接可移动到目录 / 移出目录 */
    ['move-dir', '移动到目录…', 'i-folder', locked ? '已锁定，先解锁' : ''],
    ...(dirNormCat(it.category) ? [['to-uncat', '移到「未分类」', 'i-inbox', locked ? '已锁定，先解锁' : '']] : []),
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
  if (act === 'move-dir') { openDirPicker(id); return; }
  if (act === 'to-uncat') { moveItemToDir(id, ''); return; }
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
    confirmBox('移入回收站', `将把「${it.title}」整个条目文件夹移到本库的 99_回收站/（同时从列表与检索中移除，原始文件仍保留在回收站里，可在左侧「回收站」还原）。确定继续？`, '移入回收站', async () => {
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
  const [d, tg, tr] = await Promise.all([
    api('/items?library_id=' + encodeURIComponent(state.curLib || '')),
    api('/tags?library_id=' + encodeURIComponent(state.curLib || '')).catch(() => ({ tags: [] })),
    api('/trash?library_id=' + encodeURIComponent(state.curLib || '')).catch(() => ({ entries: [] }))
  ]);
  state.allItems = d.items; state.tags = tg.tags || [];
  state.trash = Array.isArray(tr.entries) ? tr.entries : []; state.trashCount = state.trash.length;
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
/* ---------- v0.51：阅读区右键菜单（正文 / 总结）的源文读取与保存 ----------
   右键菜单只改 Markdown 源文再保存，不直接改 DOM，选区与批注都不受影响：
     · 正文：PATCH /items/{id}（expected_version 校验，升版本并写版本快照；正文编辑器有草稿先保存）
     · 总结：POST /items/{id}/summary { action:'save_markdown' }（升 revision，旧版归档到 扩展/总结历史/）
   视图形态 kind：body=正文；summary 下 xa=图文总结（精读）文字版（直接渲染 markdown），e0=提炼要点（固定七段结构） */
window.GxReadingDoc = {
  info() {
    const it = state.item; if (!it) return null;
    const art = (window.ReadingAnnotations && ReadingAnnotations.article) ? ReadingAnnotations.article() : null;
    if (!art) return null;
    const scope = art.getAttribute('data-ann-scope') === 'summary' ? 'summary' : 'body';
    const isXa = !!(art.closest('.xa-body') || art.classList.contains('xa-doc'));
    const kind = scope === 'summary' ? (isXa ? 'xa' : 'e0') : 'body';
    let md = '';
    if (scope === 'summary') md = (state.summary && state.summary.summary && state.summary.summary.markdown) || '';
    else if (window.BodyEdit && BodyEdit.isActive() && BodyEdit.isDirty()) md = BodyEdit.getMarkdown();
    else md = it.body || '';
    return { scope: scope, kind: kind, md: md, itemId: it.id, locked: !!it.locked, libId: state.curLib || '', title: it.title || '' };
  },
  async save(scope, newMd) {
    const it = state.item; if (!it) throw new Error('当前没有打开的条目');
    if (it.locked) throw new Error('条目已锁定：请先解锁后再编辑');
    if (scope === 'summary') {
      const meta = (state.summary && state.summary.summary && state.summary.summary.meta) || {};
      const payload = { action: 'save_markdown', markdown: newMd };
      if (meta.revision != null) payload.expected_revision = meta.revision;
      const res = await api('/items/' + encodeURIComponent(it.id) + '/summary', { method: 'POST', body: JSON.stringify(payload), timeout: 30000 });
      if (!state.item || state.item.id !== it.id) return res;
      state.summary = res;
      const pane = document.querySelector('.detail-pane'); const top = pane ? pane.scrollTop : 0;
      paintSummaryTab(); paintSumBar();
      requestAnimationFrame(() => { try { if (pane) pane.scrollTop = top; } catch (e) { /* ignore */ } });
      if (window.ReadingAnnotations && ReadingAnnotations.refresh) setTimeout(() => ReadingAnnotations.refresh(), 0);
      return res;
    }
    /* 正文：编辑器里有未保存的修改先保存，避免右键编辑覆盖草稿 */
    if (window.BodyEdit && BodyEdit.isActive() && BodyEdit.isDirty()) {
      const ok = await BodyEdit.save();
      if (!ok) throw new Error('正文有未保存的修改且保存失败，已取消本次右键编辑');
      if (!state.item || state.item.id !== it.id) return {};
    }
    const cur = (state.item && state.item.id === it.id) ? state.item : it;
    const res = await api('/items/' + encodeURIComponent(it.id), { method: 'PATCH', body: JSON.stringify({ body: newMd, expected_version: cur.version }), timeout: 30000 });
    if (!state.item || state.item.id !== it.id) return res;
    state.item = res.item;
    const pane = document.querySelector('.detail-pane'); const top = pane ? pane.scrollTop : 0;
    try { await refreshItems(); } catch (e) { /* 列表刷新失败不影响保存 */ }
    renderDetail();
    requestAnimationFrame(() => { try { if (pane) pane.scrollTop = top; } catch (e) { /* ignore */ } });
    return res;
  }
};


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
    <div class="hint">只访问你提交的地址，不递归跟链、不登录、不绕过付费墙，遵守 robots.txt；同 URL 已入库时会提示是否仍要新建；单页最多本地化 2000 张图片、8 个视频 / 音频，失败保留原链接、不阻断入库；图片 / 拆分选项仅对 HTML 网页生效。抓取与入库全程记入软件日志。新条目默认为「公开」密级（抓取内容不做合规重构）。</div>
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
          <span class="sc-txt"><span>将所勾选模块里的图片 / 视频本地化到 <code>附件/assets/</code></span><span class="sc-detail">${esc((byKey.images || {}).detail || '单页最多本地化 2000 张图片，失败保留原链接')}</span></span></label>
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
  /* v0.53：智能分析改为整页（#aiWrap 为滚动容器） */
  const sc = $('#aiWrap');
  const top = sc ? sc.scrollTop : 0;
  renderAiModal();
  const sc2 = $('#aiWrap');
  if (sc2) sc2.scrollTop = top;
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

/* v0.53：智能分析原为弹窗（.modal.ai-modal），现改为 workspace 内独立整页（#aiWrap / #aiPage）。
   函数名 openAiModal / renderAiModal 保留，避免打断既有调用点与测试；实际不再创建弹窗。 */
let aiBackView = '';
function aiNewState(pre) {
  return { step: 'pick', status: null, cand: null, picked: new Set(), local: [], aipSeq: 0, excluded: 0, direction: (state.homeAiQ || '').trim(), confirm: null, result: null, ledger: null, prevStep: 'pick', busy: false, err: '', pre };
}
async function enterAiPage(reset) {
  if (reset || !aiState) {
    if (state.view !== 'ai') aiBackView = state.view || 'home';
    aiState = aiNewState((state.checked || []).slice());
    state.homeAiQ = '';
    if (state.view !== 'ai') { switchView('ai'); return; }
    renderAiModal();
    await aiRefresh();
    return;
  }
  renderAiModal();
  if (!aiState.status && !aiState.cand) await aiRefresh();
}
async function openAiModal() {
  aiBackView = (state.view && state.view !== 'ai') ? state.view : (aiBackView || 'home');
  await enterAiPage(true);
}
function closeAiPage() {
  const back = (aiBackView && aiBackView !== 'ai') ? aiBackView : 'home';
  aiBackView = '';
  switchView(back);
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
  const wrap = $('#aiPage');
  if (!wrap) return;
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
        <p>在资料列表中勾选的条目会放入这里的<b>文件占位框</b>中；也可以把外部的图片、视频、PDF、音频、Word / Excel / PPT 等办公文件<b>拖到占位框</b>里（或点击空占位框选择文件）。「从当前库选择资料」可以不选——只要这里的占位框中有内容，就能点「生成确认卡」。</p>
        <p>占位框数量默认 <b>6 个</b>：第 6 个填满后自动出现第二行，第二行最后一个占位框填满时自动出现第三行，以此类推（第四行、第五行…）。占位框作为本次需要分析的文件占位池，供 AI 引用检索。</p>
        ${conn ? `<p class="v5aip-conn">${conn}</p>` : ''}
      </div>
      <div class="v5aip-sec">
        <div class="v5aip-lb">分析项目
          <span class="sub">已放入 <b>${pool.length}</b> 个文件 · 占位池 ${total} 格（${rowsN} 行，满 ${AIP_COLS} 个自动增行）</span>
          ${excl ? `<span class="v5aip-excl">另有 ${excl} 个所选条目受白名单保护 / 密级限制或超出单次 ${maxN} 条上限，未放入占位池（不可送 AI 分析）</span>` : ''}
        </div>
        <div class="v5aip-poolwrap" id="v5AiPoolWrap">${aipPoolHtml(pool)}</div>
        <div class="v5aip-tip">支持：图片（JPG / PNG / WebP / GIF）· 视频（MP4 / MOV / WebM）· PDF · 音频（MP3 / WAV / M4A）· Word / Excel / PPT · Markdown / TXT。把文件拖到上方占位池即可加入；外部文件仅记录文件名与大小，不读取真实内容（文件本身不随本次请求发送）。</div>
        <input type="file" id="v5AiFile" hidden multiple accept="${AIP_ACCEPT}">
      </div>
      <div class="v5aip-sec">
        <div class="v5aip-lb">分析方向</div>
        <textarea id="v5AiDir" class="v5aip-dir" rows="3" maxlength="300" spellcheck="false" placeholder="输入需要对文件进行的分析方向，如：对上述文件进行推断 XXX 的数据可能性，如果提高 XX，是否一样达成效果。">${esc(s.direction)}</textarea>
      </div>
    </div>
    <div class="ai-sec" style="margin-top:14px">从当前库选择资料 <span class="muted" id="aiPickedCnt">已选 ${s.picked.size} 条</span> <span class="muted">（可不选；只要上方「分析项目」中有内容即可确认）</span></div>
    ${cd ? `<div class="hint">当前库：${esc(cd.library_name || '')}${cd.library_mode === 'sensitive' ? '（敏感库：全部不可选）' : ''} · 可选 ${cd.selectable} / 共 ${cd.total} 条 · 最多选 ${maxN} 条；受保护（白名单）、敏感库、私密 / 机密级资料永不被引用。</div>` : ''}
    <div class="ai-cand">${rows || '<div class="muted" style="margin:8px">当前库暂无可分析的条目</div>'}</div>
    <div class="ai-msg ${s.err ? 'err' : ''}">${esc(s.err || (s.busy ? '正在本地构造上下文并生成确认卡（不联网）…' : ''))}</div>
    <div class="foot">
      <button class="btn" type="button" id="aiLedgerBtn">台账</button>
      <button class="btn" type="button" data-close>取消</button>
      <button class="btn primary" id="aiConfirmBtn" type="button" ${(!cd || !pool.length || s.busy) ? 'disabled' : ''} title="${pool.length ? '' : '请先在「分析项目」放入至少一个文件（勾选资料，或拖入 / 选择本机文件）'}">生成确认卡（不发送）</button>
    </div>`;
  } else if (s.step === 'confirm' && s.confirm) {
    const cc = s.confirm.confirm_card;
    const ctx = s.confirm.context || {};
    const ccAtt = cc.attachments || [];
    body = `<div class="ai-sec">2. 发送前确认卡 <span class="muted">此刻尚未发出任何数据</span></div>
      <div class="warn-box">${esc(cc.message)}</div>
      <div class="ai-kv">
        <div><span class="k">发送目标</span><span class="v">${esc(AI_PROVIDER[cc.provider] || cc.provider)} / ${esc(cc.model)} · <code>${esc(cc.base_url_host || cc.base_url)}</code></span></div>
        <div><span class="k">资料规模</span><span class="v">${cc.counts.items ? `纳入 ${esc(cc.counts.included)} / 共选 ${esc(cc.counts.items)} 条` : '知识库资料 0 条'}${ccAtt.length ? ` · 占位文件 ${esc(ccAtt.length)} 个` : ''} · 共 ${esc(cc.counts.chars)} 字${cc.truncated ? ' · 超出部分已截断节选' : ''}</span></div>
        <div><span class="k">最高密级</span><span class="v">${secBadge(cc.security_level)}</span></div>
        <div><span class="k">确认令牌</span><span class="v"><code>${esc(cc.confirm_token)}</code> · 有效至 ${esc(fmtTime(cc.expires_at))}（${esc(cc.ttl_s)} 秒，一次性）</span></div>
      </div>
      ${cc.security_notice ? `<div class="ai-notice">${esc(cc.security_notice)}</div>` : ''}
      ${(cc.warnings || []).length ? `<div class="ai-warn">${cc.warnings.map(w => '· ' + esc(w)).join('<br>')}</div>` : ''}
      <div class="ai-cand">${(cc.items || []).map(x => `<div class="ai-prow"><span class="ai-row-title">${esc(x.title)}</span>${secBadge(x.security_level, true)}<span class="muted">${esc(x.chars)} 字${x.included ? '' : ' · 未纳入'}</span></div>`).join('')}${ccAtt.map(a => `<div class="ai-prow"><span class="ai-row-title">${esc(a.name)}</span><span class="muted">外部占位文件 · ${esc(aipFmtSize(a.size || 0))} · 仅文件名与大小</span></div>`).join('')}</div>
      ${ccAtt.length ? `<div class="hint" style="margin-top:6px">外部占位文件仅记录文件名与大小，不读取真实内容：文件本身不随本次请求发送，随请求只发送文件名与大小。</div>` : ''}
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

  wrap.innerHTML = `<div class="ai-page-head">
      <div class="ai-page-title"><h2>智能分析</h2><span class="ai-page-sub">候选筛选 → 确认卡 → 确认发送 → 台账 · 唯一出站口：只有点「确认发送」才会把节选发往所配服务</span></div>
      <button class="btn" type="button" data-ai-back title="返回上一页（不会发送任何数据）">← 返回</button>
    </div>
    ${statusHtml}
    ${body}`;
  const backBtn = wrap.querySelector('[data-ai-back]');
  if (backBtn) backBtn.onclick = closeAiPage;
  /* 原弹窗的「取消 / 完成 / 关闭」按钮：整页里改为返回上一页 */
  wrap.querySelectorAll('[data-close]').forEach(b => { b.onclick = closeAiPage; });

  const dirEl = $('#v5AiDir');
  if (dirEl) dirEl.oninput = e => { aiState.direction = e.target.value; };
  wrap.querySelectorAll('.ai-cb').forEach(cb => {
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
  wrap.querySelectorAll('[data-aip-rm]').forEach(b => {
    b.onclick = e => {
      e.preventDefault(); e.stopPropagation();
      const uid = b.dataset.aipRm || '';
      if (uid.indexOf('aip_kb_') === 0) aiState.picked.delete(uid.slice('aip_kb_'.length));
      else aiState.local = (aiState.local || []).filter(x => x.uid !== uid);
      aiRerender();
    };
  });
  wrap.querySelectorAll('[data-aip-pick]').forEach(b => {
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
    const locals = aiState.local || [];
    if (!aiState.picked.size && !locals.length) { toast('请先在「分析项目」放入至少一个文件（勾选资料，或拖入 / 选择本机文件）'); return; }
    aiState.busy = true; aiState.err = ''; renderAiModal();
    try {
      const attachments = locals.map(f => ({ name: f.name, size: f.size || 0, ext: f.ext || '', kind: f.kind || '' }));
      const d = await api('/ai/confirm', { method: 'POST', body: JSON.stringify({ library_id: state.curLib, item_ids: [...aiState.picked], attachments, direction: dir }) });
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
  const tc = $('#trashCount'); if (tc) { const tn = state.trashCount || 0; tc.textContent = String(tn); tc.hidden = !tn; }
  const aiLock = $('#aiLock'); if (aiLock) aiLock.hidden = !sens;
}
/* ---------- v0.20.4：目录与条目融合（目录树从左侧栏移入列表栏，与条目同一棵树；分类 = 目录层级） ---------- */
function dirClosedKey() { return 'gx_dir_closed_' + (state.curLib || 'default'); }
function loadDirClosed() {
  state.dirClosed = {};
  try {
    const a = JSON.parse(localStorage.getItem(dirClosedKey()) || '[]');
    if (Array.isArray(a)) a.forEach(p => { state.dirClosed[String(p)] = 1; });
  } catch (e) { /* 本地存储损坏当作全部展开 */ }
}
function saveDirClosed() {
  try { localStorage.setItem(dirClosedKey(), JSON.stringify(Object.keys(state.dirClosed || {}))); } catch (e) { /* 忽略 */ }
}
function dirToggle(path) {
  /* v0.27.1：点目录行 / 箭头都只展开、折叠该目录的结构（不再是「进入目录只显示自己」） */
  if (!path) return;
  state.dirClosed = state.dirClosed || {};
  if (state.dirClosed[path]) delete state.dirClosed[path]; else state.dirClosed[path] = 1;
  saveDirClosed(); renderList();
}
function dirFilterOn() { return !!(state.onlyWl || state.secFilter || state.tag); }
/* 目录树模型：state.dirs（含空目录）+ 当前可见条目 state.items → {root, uncat}；目录 count 含子目录。
   用 state.items（已按目录 / 标签 / 白名单 / 保密级别过滤过）建树，计数与列表里实际看到的条目一致。 */
function dirTree() {
  const root = { path: '', name: '全部', items: [], children: [], count: 0 };
  const map = { '': root };
  const ensure = p => {
    if (map[p]) return map[p];
    const parts = p.split('/');
    const parent = ensure(parts.slice(0, -1).join('/'));
    const node = { path: p, name: parts[parts.length - 1], items: [], children: [], count: 0 };
    parent.children.push(node); map[p] = node; return node;
  };
  (state.dirs || []).slice().sort((a, b) => String(a).split('/').length - String(b).split('/').length).forEach(p => { if (p) ensure(String(p)); });
  const uncat = [];
  (state.items || []).forEach(it => {
    const c = dirNormCat(it.category);
    if (!c) { uncat.push(it); return; }
    ensure(c).items.push(it);
  });
  const calc = n => { n.count = n.items.length; n.children.forEach(ch => { n.count += calc(ch); }); return n.count; };
  let total = 0;
  root.children.forEach(ch => { total += calc(ch); });
  root.count = total + uncat.length;
  return { root, uncat };
}
function dirFindNode(root, path) {
  for (const ch of root.children) {
    if (ch.path === path) return ch;
    if (ch.path && path.indexOf(ch.path + '/') === 0) { const hit = dirFindNode(ch, path); if (hit) return hit; }
  }
  return null;
}
/* 目录行：折叠箭头 + 文件夹图标 + 名称 + 计数（含子目录）+ 悬停「+」新建子目录；展开时先列本目录条目（单行列表行），再列子目录 */
function dirNodeHtml(n, depth) {
  const closed = !!state.dirClosed[n.path];
  const on = state.cat === n.path;
  const isUncat = n.path === '未分类';
  const noKids = !n.items.length && !n.children.length;
  const pad = 4 + depth * 12;
  const tip = `${n.path}（${n.count} 条）${noKids ? (isUncat ? '' : ' · 空目录') : ` · 点击${closed ? '展开' : '折叠'}`}`;
  const caret = noKids
    ? '<span class="dir-caret is-empty" aria-hidden="true"></span>'
    : `<button class="dir-caret${closed ? ' is-closed' : ''}" type="button" data-dir-toggle="${esc(n.path)}" title="${closed ? '展开' : '折叠'}" aria-label="${closed ? '展开目录' : '折叠目录'}" aria-expanded="${closed ? 'false' : 'true'}"><svg class="ic"><use href="#i-chevron-down"></use></svg></button>`;
  let h = `<div class="dir-node" data-dir-node="${esc(n.path)}"><div class="dir-row${on ? ' on' : ''}${closed ? ' is-closed' : ''}" data-dir-path="${esc(n.path)}" style="padding-left:${pad}px" title="${esc(tip)}">${caret}<svg class="ic dir-folder-ic"><use href="#${closed ? 'i-folder' : 'i-folder-open'}"></use></svg><span class="dir-name">${esc(n.name)}</span><span class="dir-count">${n.count}</span>${isUncat ? '' : `<button class="dir-add" type="button" data-dir-new-sub="${esc(n.path)}" title="新建子目录" aria-label="新建子目录"><svg class="ic"><use href="#i-plus"></use></svg></button>`}</div>`;
  if (!closed) {
    h += '<div class="dir-kids">';
    h += n.items.map(it => itemRowHtml(it, depth)).join('');
    h += n.children.map(ch => dirNodeHtml(ch, depth + 1)).join('');
    h += '</div>';
  }
  h += '</div>';
  return h;
}
/* v0.20.7：多选后的上方编辑工具图标（显示在列表栏「目录」细行右侧、＋ 左边）：
   删除（选中几个删几个）/ 导出（在安全级别内导出）/ 移动（弹出选择位置） */
function checkedItemIds() { return (state.checked || []).filter(id => !!itemById(id)); }
function dirSelToolsHtml() {
  const n = checkedItemIds().length;
  if (!n) return '';
  return `<span class="dir-sel-tools" id="dirSelTools"><span class="dir-sel-n">已选 ${n}</span>` +
    `<button class="dir-tool danger" type="button" data-dir-sel="delete" title="删除选中的 ${n} 篇（移入回收站）" aria-label="删除选中的 ${n} 篇"><svg class="ic"><use href="#i-trash"></use></svg></button>` +
    `<button class="dir-tool" type="button" data-dir-sel="export" title="导出选中的 ${n} 篇（在安全级别内导出）" aria-label="导出选中的 ${n} 篇"><svg class="ic"><use href="#i-download"></use></svg></button>` +
    `<button class="dir-tool" type="button" data-dir-sel="move" title="移动选中的 ${n} 篇到目录…" aria-label="移动选中的 ${n} 篇到目录"><svg class="ic"><use href="#i-move"></use></svg></button>` +
    `</span>`;
}
/* 渲染到列表栏 #list：顶部「目录 + 新建根目录」细行 → 根行「全部」→ 目录分组（含条目）/ 未分类。
   v0.27.1：用户批注「点击目录是展开目录结构，不是进入目录后只显示当前目录内容；点击标题是展开目录结构，其它目录要同时显示」——
   默认始终展示全部目录（点目录行 / 箭头只做展开、折叠）；state.cat 只保留给收件箱与右键「只看未分类 / 只看这个目录」的显式聚焦。 */
function renderDirTreeHtml() {
  if (state._dirClosedFor !== state.curLib) { state._dirClosedFor = state.curLib; loadDirClosed(); }
  const { root, uncat } = dirTree();
  const filterOn = dirFilterOn();
  const cat = state.cat || '';
  const allOn = !state.cat && !state.tag && !state.secFilter;
  let h = `<div class="dir-grp list-dir-grp"><span>目录</span>${dirSelToolsHtml()}<button class="dir-new" type="button" data-dir-new="" title="新建目录" aria-label="新建目录"><svg class="ic"><use href="#i-plus"></use></svg></button></div>`;
  h += '<div class="dir-tree dir-fused" id="dirTree" role="tree" aria-label="知识库目录与条目">';
  h += `<div class="dir-row dir-root${allOn ? ' on' : ''}" data-dir-all="1" style="padding-left:6px" title="全部知识（${root.count} 条）· 点击展开全部目录并清空筛选"><span class="dir-caret is-empty" aria-hidden="true"></span><svg class="ic dir-folder-ic"><use href="#i-book"></use></svg><span class="dir-name">全部</span><span class="dir-count">${root.count}</span></div>`;
  if (cat === '未分类') {
    if (uncat.length) h += dirNodeHtml({ path: '未分类', name: '未分类', items: uncat, children: [], count: uncat.length }, 1);
  } else if (cat) {
    const node = dirFindNode(root, cat);
    if (node) h += dirNodeHtml(node, 1);
  } else {
    h += root.children.filter(ch => !filterOn || ch.count > 0).map(ch => dirNodeHtml(ch, 1)).join('');
    if (uncat.length) h += dirNodeHtml({ path: '未分类', name: '未分类', items: uncat, children: [], count: uncat.length }, 1);
  }
  h += '</div>';
  return h;
}
function clearListSearch() { state.q = ''; const qi = $('#qInput'); if (qi) qi.value = ''; const gc = $('#gclear'); if (gc) gc.hidden = true; }
function selectDir(path, force) {
  const p = path || '';
  state.cat = force ? p : (state.cat === p ? '' : p);
  state.tag = ''; clearListSearch();
  if (state.view === 'inbox') { state.view = 'library'; setWorkspaceMode(); }
  applyItemFilter(); renderListFilters(); renderList(); updateShell();
}
function openDirCreateModal(parent) {
  parent = parent || '';
  modal(`<h2>新建${parent ? '子目录' : '目录'}</h2>
    <p class="hint">${parent ? '上级目录：<b>' + esc(parent) + '</b>' : '目录显示在列表栏里（和条目同一棵树），用来给条目分层归类；条目可在列表里直接拖到目录上，也能在详情里改分类。'}</p>
    <div class="field"><label class="lb" for="dirName">目录名（1–20 字，最多 4 层）</label><input id="dirName" maxlength="20" placeholder="如：包装规范" autocomplete="off"></div>
    <div class="foot"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="dirOk" type="button">新建目录</button></div>`);
  const inp = $('#dirName'); setTimeout(() => { if (inp) inp.focus(); }, 30);
  const ok = async () => {
    const name = (inp.value || '').trim(); if (!name) { toast('请填写目录名'); return; }
    try {
      const d = await api('/categories', { method: 'POST', body: JSON.stringify({ name, parent, library_id: state.curLib || '' }) });
      state.dirs = d.folders || []; closeModal(); renderList(); renderSideStore(); toast('已新建目录「' + (d.path || name) + '」');
    } catch (e) { toast(e.message); }
  };
  $('#dirOk').onclick = ok;
  if (inp) inp.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); ok(); } };
}
function openDirRenameModal(path) {
  const cur = String(path).split('/').pop();
  modal(`<h2>重命名目录</h2>
    <p class="hint">目录 <b>${esc(path)}</b> 改名后，其下条目（含子目录）会一起移动；目录内有已锁定条目时需先解锁。</p>
    <div class="field"><label class="lb" for="dirNewName">新名称（1–20 字）</label><input id="dirNewName" maxlength="20" value="${esc(cur)}" autocomplete="off"></div>
    <div class="foot"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="dirRenOk" type="button">保存</button></div>`);
  const inp = $('#dirNewName'); setTimeout(() => { if (inp) { inp.focus(); inp.select(); } }, 30);
  const ok = async () => {
    const name = (inp.value || '').trim(); if (!name) { toast('请填写新名称'); return; }
    try {
      const d = await api('/categories', { method: 'PATCH', body: JSON.stringify({ path, new_name: name, library_id: state.curLib || '' }) });
      state.dirs = d.folders || [];
      if (state.cat === path) state.cat = d.to;
      else if (state.cat && state.cat.indexOf(path + '/') === 0) state.cat = d.to + state.cat.slice(path.length);
      closeModal();
      await refreshItems(); updateShell();
      toast('已改名为「' + d.to + '」' + (d.moved ? '，移动 ' + d.moved + ' 个条目' : ''));
    } catch (e) { toast(e.message); }
  };
  $('#dirRenOk').onclick = ok;
  if (inp) inp.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); ok(); } };
}
function confirmDeleteDir(path) {
  confirmBox('删除目录', '删除目录「' + path + '」及其子目录后，目录里的条目会移到「未分类」，条目本身不会被删除。若目录内有已锁定条目，需先解锁才能删除。', '删除目录', async () => {
    try {
      const d = await api('/categories?path=' + encodeURIComponent(path) + '&library_id=' + encodeURIComponent(state.curLib || ''), { method: 'DELETE' });
      state.dirs = d.folders || [];
      if (state.cat === path || (state.cat && state.cat.indexOf(path + '/') === 0)) state.cat = '';
      await refreshItems(); updateShell();
      toast('已删除目录「' + path + '」' + (d.moved_to_uncat ? '，' + d.moved_to_uncat + ' 个条目移到未分类' : ''));
    } catch (e) { toast(e.message); }
  });
}
async function moveItemToDir(id, target) {
  const it = itemById(id); if (!it) return;
  const cur = dirNormCat(it.category);
  const to = dirNormCat(target);
  if (cur === to) { toast(to ? '条目已经在目录「' + to + '」里' : '条目已经在「未分类」里'); return; }
  if (it.locked) { toast('条目已锁定：请先解锁后再移动（右键 → 解锁条目）'); return; }
  try {
    const d = await api('/items/' + encodeURIComponent(id), { method: 'PATCH', body: JSON.stringify({ category: to }) });
    if (state.item && state.item.id === id) {
      state.item = d.item || state.item;
      if (!(window.BodyEdit && BodyEdit.isActive()) && !(window.OfficeUI && OfficeUI.isEmbedOpen && OfficeUI.isEmbedOpen())) renderDetail();
    }
    await refreshItems(); updateShell();
    toast(to ? '已移到目录「' + to + '」' : '已移到「未分类」');
  } catch (e) { toast(e.message); }
}
function openDirPicker(itemId) {
  const it = itemById(itemId); if (!it) return;
  const cur = dirNormCat(it.category);
  const { root } = dirTree();
  const rows = [];
  const walk = (n, d) => { n.children.forEach(ch => { rows.push([ch.path, d]); walk(ch, d + 1); }); };
  walk(root, 0);
  let h = `<h2>移动条目到目录</h2><p class="hint"><b>${esc(it.title)}</b> 目前在：${cur ? '「' + esc(cur) + '」' : '「未分类」'}（也可以直接把它在列表里拖到目标目录上）。</p><div class="dir-pick">`;
  h += `<button class="dir-pick-row${!cur ? ' on' : ''}" type="button" data-dir-pick=""><svg class="ic"><use href="#i-inbox"></use></svg><span>未分类</span></button>`;
  rows.forEach(([p, d]) => { h += `<button class="dir-pick-row${cur === p ? ' on' : ''}" type="button" data-dir-pick="${esc(p)}" style="padding-left:${10 + d * 16}px"><svg class="ic"><use href="#i-folder"></use></svg><span>${esc(p.split('/').pop())}</span><span class="dir-pick-path">${esc(p)}</span></button>`; });
  h += '</div><div class="foot"><button class="btn" type="button" data-close>取消</button></div>';
  modal(h);
  document.querySelectorAll('#modalRoot [data-dir-pick]').forEach(b => { b.onclick = () => { const t = b.dataset.dirPick || ''; closeModal(); moveItemToDir(itemId, t); }; });
}
/* ---------- v0.20.7：多选工具图标（删除 / 导出 / 移动） ---------- */
function handleDirSelAct(act) {
  if (act === 'delete') batchDeleteSelected();
  else if (act === 'export') batchExportSelected();
  else if (act === 'move') openDirPickerBatch();
}
/* 删除：选中几个删除几个（逐个移入回收站；锁定条目跳过；列表 / 检索 / 角标 / 选择状态即时更新） */
function batchDeleteSelected() {
  const its = checkedItemIds().map(itemById).filter(Boolean);
  if (!its.length) { toast('请先在列表里勾选条目'); return; }
  const unlocked = its.filter(it => !it.locked), lockedN = its.length - unlocked.length;
  if (!unlocked.length) { toast('选中的条目都已锁定：请先解锁后再删除'); return; }
  confirmBox('移入回收站', `将把选中的 ${unlocked.length} 个条目文件夹移到本库的 99_回收站/（同时从列表与检索中移除，可在左侧「回收站」还原）${lockedN ? `；另有 ${lockedN} 个已锁定条目会被跳过` : ''}。确定继续？`, `移入回收站（${unlocked.length}）`, async () => {
    let ok = 0, fail = 0;
    for (const it of unlocked) {
      try {
        await api('/items/' + encodeURIComponent(it.id), { method: 'DELETE' });
        ok++;
        state.checked = (state.checked || []).filter(x => x !== it.id);
      } catch (e) { fail++; }
    }
    if (state.selected && !itemById(state.selected)) { state.selected = null; state.item = null; }
    if (state.item && !itemById(state.item.id)) { state.selected = null; state.item = null; }
    if (!(window.BodyEdit && BodyEdit.isActive()) && !(window.OfficeUI && OfficeUI.isEmbedOpen && OfficeUI.isEmbedOpen())) renderDetail();
    await refreshItems(); updateShell(); renderTabBar(); renderBatchBar();
    toast(`已移入回收站 ${ok} 篇` + (lockedN ? `，跳过锁定 ${lockedN} 篇` : '') + (fail ? `，失败 ${fail} 篇` : ''));
  });
}
/* 移动：弹出目录选择位置，选中条目一起移到目标目录（锁定条目跳过） */
function openDirPickerBatch() {
  const its = checkedItemIds().map(itemById).filter(Boolean);
  if (!its.length) { toast('请先在列表里勾选条目'); return; }
  const { root } = dirTree();
  const rows = [];
  const walk = (n, d) => { n.children.forEach(ch => { rows.push([ch.path, d]); walk(ch, d + 1); }); };
  walk(root, 0);
  const names = its.slice(0, 3).map(it => '「' + esc(it.title) + '」').join('、') + (its.length > 3 ? ` 等 ${its.length} 篇` : '');
  let h = `<h2>移动 ${its.length} 篇条目到目录</h2><p class="hint">选中：${names}。锁定条目会被跳过（右键 → 解锁后再移动）。</p><div class="dir-pick">`;
  h += `<button class="dir-pick-row" type="button" data-dir-pick=""><svg class="ic"><use href="#i-inbox"></use></svg><span>未分类</span></button>`;
  rows.forEach(([p, d]) => { h += `<button class="dir-pick-row" type="button" data-dir-pick="${esc(p)}" style="padding-left:${10 + d * 16}px"><svg class="ic"><use href="#i-folder"></use></svg><span>${esc(p.split('/').pop())}</span><span class="dir-pick-path">${esc(p)}</span></button>`; });
  h += '</div><div class="foot"><button class="btn" type="button" data-close>取消</button></div>';
  modal(h);
  document.querySelectorAll('#modalRoot [data-dir-pick]').forEach(b => { b.onclick = () => { const t = b.dataset.dirPick || ''; closeModal(); batchMoveSelected(t); }; });
}
async function batchMoveSelected(target) {
  const its = checkedItemIds().map(itemById).filter(Boolean);
  const to = dirNormCat(target);
  let moved = 0, same = 0, lockedN = 0, fail = 0;
  for (const it of its) {
    if (it.locked) { lockedN++; continue; }
    if (dirNormCat(it.category) === to) { same++; continue; }
    try {
      const d = await api('/items/' + encodeURIComponent(it.id), { method: 'PATCH', body: JSON.stringify({ category: to }) });
      if (state.item && state.item.id === it.id) state.item = d.item || state.item;
      moved++;
    } catch (e) { fail++; }
  }
  await refreshItems(); updateShell();
  if (state.item && !(window.BodyEdit && BodyEdit.isActive()) && !(window.OfficeUI && OfficeUI.isEmbedOpen && OfficeUI.isEmbedOpen())) renderDetail();
  toast(`已移动 ${moved} 篇到` + (to ? `目录「${to}」` : '「未分类」') + (same ? `，${same} 篇已在目标位置` : '') + (lockedN ? `，跳过锁定 ${lockedN} 篇` : '') + (fail ? `，失败 ${fail} 篇` : ''));
}
/* 导出：在安全级别内导出 —— 逐条走同一导出规则（白名单 / 敏感库 / 密级受限的跳过），可导出的合并为一个 Markdown 下载 */
async function batchExportSelected() {
  const its = checkedItemIds().map(itemById).filter(Boolean);
  if (!its.length) { toast('请先在列表里勾选条目'); return; }
  const got = [], skipped = [];
  for (const it of its) {
    try {
      const d = await api('/items/' + encodeURIComponent(it.id) + '/export?format=md');
      got.push({ it, d });
    } catch (e) { skipped.push({ it, msg: e.message || '受安全级别 / 保护限制，不可导出' }); }
  }
  if (!got.length) {
    const reasons = Array.from(new Set(skipped.map(s => s.msg)));
    modal(`<h2>没有可导出的条目</h2><p class="hint">选中的 ${its.length} 篇均受安全级别 / 受保护白名单 / 敏感库限制，未导出：</p><div class="warn-box">${reasons.map(esc).join('<br>')}</div><div class="foot"><button class="btn primary" type="button" data-close>知道了</button></div>`);
    return;
  }
  const now = new Date(); const p2 = n => String(n).padStart(2, '0');
  const stamp = `${now.getFullYear()}${p2(now.getMonth() + 1)}${p2(now.getDate())}_${p2(now.getHours())}${p2(now.getMinutes())}`;
  const content = got.map(({ it, d }) => `<!-- 归墟批量导出 · ${it.title} -->\n${d.content}`).join('\n\n---\n\n');
  downloadBlob(content, 'text/markdown;charset=utf-8', `批量导出_${got.length}篇_${stamp}.md`);
  toast(`已导出 ${got.length} 篇（安全级别内）` + (skipped.length ? `，跳过 ${skipped.length} 篇（受保护 / 敏感库 / 密级限制）` : ''));
}
function closeDirMenu() { const m = $('#dirMenu'); if (m) m.remove(); }
function openDirMenu(kind, key, x, y) {
  closeDirMenu(); closeItemMenu();
  let acts = [];
  if (kind === 'dir') {
    acts = key === '未分类' ? [['filter', '只看未分类', 'i-filter']]
      : [['filter-dir', '只看这个目录', 'i-filter'], ['new-sub', '新建子目录', 'i-folder-plus'], ['rename', '重命名目录', 'i-pencil'], ['sep', '', ''], ['delete', '删除目录（条目移到未分类）', 'i-trash', 'danger']];
  } else if (kind === 'item') {
    acts = [['open', '打开', 'i-book'], ['sep', '', ''], ['move', '移动到目录…', 'i-folder']];
    const it = itemById(key);
    if (it && dirNormCat(it.category)) acts.push(['to-uncat', '移到「未分类」', 'i-inbox']);
  } else if (kind === 'root') {
    acts = [['new-root', '新建目录', 'i-folder-plus'], ['filter-all', '只看全部知识', 'i-filter']];
  }
  const el = document.createElement('div');
  el.id = 'dirMenu'; el.className = 'ctx-menu'; el.setAttribute('role', 'menu');
  el.innerHTML = acts.map(a => {
    if (a[0] === 'sep') return '<div class="ctx-sep" role="separator"></div>';
    return `<button class="ctx-item${a[3] ? ' ' + a[3] : ''}" type="button" role="menuitem" data-dact="${a[0]}"><svg class="ic"><use href="#${a[2]}"></use></svg><span class="ctx-tx">${esc(a[1])}</span></button>`;
  }).join('');
  document.body.appendChild(el);
  const w = 238, hgt = acts.length * 34 + 14;
  el.style.left = Math.max(8, Math.min(x, window.innerWidth - w - 8)) + 'px';
  el.style.top = Math.max(8, Math.min(y, window.innerHeight - hgt - 8)) + 'px';
  el.onclick = e => {
    const b = e.target.closest('[data-dact]'); if (!b) return;
    const act = b.dataset.dact; closeDirMenu();
    if (act === 'new-sub') openDirCreateModal(key);
    else if (act === 'rename') openDirRenameModal(key);
    else if (act === 'delete') confirmDeleteDir(key);
    else if (act === 'open') openItem(key);
    else if (act === 'move') openDirPicker(key);
    else if (act === 'to-uncat') moveItemToDir(key, '');
    else if (act === 'new-root') openDirCreateModal('');
    else if (act === 'filter') selectDir('未分类', true);
    else if (act === 'filter-dir') selectDir(key, true);
    else if (act === 'filter-all') { state.cat = ''; state.tag = ''; clearListSearch(); applyItemFilter(); renderListFilters(); renderList(); updateShell(); }
  };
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
  } else if (v === 'mind') {
    if (t) t.textContent = '活知识';
    if (sub) sub.textContent = '让知识自己生长 · 证据可回溯，决定由你做';
  } else if (v === 'graph') {
    if (t) t.textContent = '关键词图谱';
    if (sub) sub.textContent = '以关键词为中心，看它关联了哪些条目';
  } else if (v === 'ask') {
    if (t) t.textContent = '总归墟';
    if (sub) sub.textContent = '向整个知识库提问 · 条目检索 / 原子精答 · 回答带可点引用，可存为新条目 / 追加 / 转任务 / 存思想卡';
  } else if (v === 'tasks') {
    if (t) t.textContent = '任务看板';
    if (sub) sub.textContent = '草案 → 待办 → 进行中 → 待验收 → 完成 · 来源原句可回跳';
  } else if (v === 'cron') {
    if (t) t.textContent = '定时巡检';
    if (sub) sub.textContent = '跟随服务启动的调度线程 · 每日备份校验 / 每周体检 / 批量总结 · 错过补跑一次';
  } else if (v === 'skills') {
    if (t) t.textContent = '技能中心';
    if (sub) sub.textContent = '归墟能力 启停 / 试跑 · 学习技能草稿 → 试跑 → 登记 · 只读列出 WorkBuddy 自建技能';
  } else if (v === 'reader') {
    if (t) t.textContent = '阅读室';
    if (sub) sub.textContent = '上传电子书 → 本地解析 · 三层阅读 → 带引用的读后草稿 → 审阅后确认入库「阅读心得」';
  } else if (v === 'assist') {
    if (t) t.textContent = '外部协助';
    if (sub) sub.textContent = '选一个 MCP 引擎，把难题交出去，把经过核验的结果留在归墟';
  } else if (v === 'ai') {
    if (t) t.textContent = '智能分析';
    if (sub) sub.textContent = '候选筛选 → 确认卡 → 确认发送 → 台账 · 唯一出站口';
  } else {
    if (t) t.textContent = state.q ? '搜索结果' : state.view === 'inbox' ? '收件箱' : state.tag ? '标签筛选' : state.cat ? (state.cat === '未分类' ? '未分类' : state.cat.split('/').join(' / ')) : '全部知识';
    const lt = $('#listTitle');
    if (lt && !state.q && !state.tag && (v === 'library' || v === 'inbox')) lt.textContent = v === 'inbox' ? '收件箱' : state.cat ? (state.cat === '未分类' ? '未分类' : state.cat.split('/').join(' / ')) : '全部知识';
    if (sub) sub.textContent = `${cur.name || '知识库'} · ${(state.items || []).length} 条${state.q ? ' · 搜索「' + state.q + '」' : state.tag ? ' · 标签「' + state.tag + '」' : ' · 本地存储'}`;
  }
  const mark = (id, on) => { const el = document.getElementById(id); if (el) el.classList.toggle('on', !!on); };
  mark('btnHome', v === 'home');
  mark('btnAll', v === 'library');
  mark('btnInbox', v === 'inbox');
  mark('btnGraph', v === 'graph');
  mark('btnMind', v === 'mind');
  mark('btnTasks', v === 'tasks');
  mark('btnCron', v === 'cron');
  mark('btnSkills', v === 'skills');
  mark('btnReader', v === 'reader');
  mark('btnAssist', v === 'assist');
  mark('btnAskNav', v === 'ask');
  mark('btnAiNav', v === 'ai');
  document.querySelectorAll('#sideNav .v5n-item[data-view]').forEach(b => {
    if (['btnHome', 'btnAll', 'btnInbox', 'btnGraph', 'btnMind', 'btnTasks', 'btnCron', 'btnSkills', 'btnReader', 'btnAssist', 'btnAskNav', 'btnAiNav'].includes(b.id)) return;
    b.classList.remove('on');
  });
  renderSideStore();
  updateBackTop();
}
function setWorkspaceMode() {
  const ws = $('#workspace'); if (!ws) return;
  const appWin = $('#appWin'); if (appWin) appWin.classList.toggle('mind-layout', state.view === 'mind');
  document.body.classList.toggle('assist-active', state.view === 'assist');
  ws.classList.toggle('home-mode', state.view === 'home');
  ws.classList.toggle('graph-mode', state.view === 'graph');
  ws.classList.toggle('mind-mode', state.view === 'mind');
  ws.classList.toggle('tasks-mode', state.view === 'tasks');
  ws.classList.toggle('cron-mode', state.view === 'cron');
  ws.classList.toggle('skills-mode', state.view === 'skills');
  ws.classList.toggle('reader-mode', state.view === 'reader');
  ws.classList.toggle('assist-mode', state.view === 'assist');
  ws.classList.toggle('askpage-mode', state.view === 'ask');
  ws.classList.toggle('ai-mode', state.view === 'ai');
  const showList = state.view === 'library' || state.view === 'inbox';
  const lp = $('#listPane'), dp = $('#detailPane'), hw = $('#homeWrap'), gw = $('#graphWrap'), mw = $('#mindWrap');
  if (lp) lp.hidden = !showList;
  if (dp) dp.hidden = !showList;
  if (hw) hw.hidden = state.view !== 'home';
  if (gw) gw.hidden = state.view !== 'graph';
  if (mw) mw.hidden = state.view !== 'mind';
  const tw = $('#tasksWrap'), cw = $('#cronWrap'), sw = $('#skillsWrap'), rw = $('#readerWrap'), asw = $('#assistWrap'), aw = $('#askWrap'), aiw = $('#aiWrap');
  if (tw) tw.hidden = state.view !== 'tasks';
  if (cw) cw.hidden = state.view !== 'cron';
  if (sw) sw.hidden = state.view !== 'skills';
  if (rw) rw.hidden = state.view !== 'reader';
  if (asw) asw.hidden = state.view !== 'assist';
  if (aw) aw.hidden = state.view !== 'ask';
  if (aiw) aiw.hidden = state.view !== 'ai';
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
  if (v === 'mind' && window.GxMind) window.GxMind.open();
  if (v === 'tasks' && window.GxTasks) window.GxTasks.open();
  if (v === 'cron' && window.GxCron) window.GxCron.open();
  if (v === 'skills' && window.GxSkills) window.GxSkills.open();
  if (v === 'reader' && window.GxReader) window.GxReader.open();
  if (v === 'assist' && window.GxAssist) window.GxAssist.open();
  if (v === 'ask' && window.GxAsk) window.GxAsk.enter();
  if (v === 'ai') enterAiPage(false);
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
    <button class="btn-black hm-ai-go" type="button" id="hmAiGo"><svg class="ic"><use href="#i-sparkle"></use></svg>问归墟</button>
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
  const aiGo = () => {
    const q = (($('#homeAiInput') || {}).value || '').trim();
    if (window.GxAsk) { window.GxAsk.open(q); return; }
    state.homeAiQ = q; openAiModal().catch(e => toast(e.message));
  };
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
  if (!ids.length) { bar.hidden = true; bar.innerHTML = ''; if (dp) dp.classList.remove('has-v5tabbar'); renderBatchBar(); return; }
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
  bar.innerHTML = `<span class="bb-tx">已选 ${n} 篇 · 上方图标可删除 / 导出 / 移动，${n >= 2 ? '也可点右侧「智能分析」汇总' : '或在详情页加入白名单'}</span><button class="btn btn-ghost sm" type="button" data-batch="clear">清空选择</button>${n >= 2 ? '<button class="btn btn-primary sm" type="button" data-batch="ai">智能分析</button>' : ''}`;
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

/* ---------- 回收站（v0.20.5）：侧栏「回收站」入口 → 列出本库 99_回收站/ 条目，可还原 / 彻底删除 / 清空 ---------- */
async function reloadAfterTrash() {
  await refreshItems();
  if (state.view === 'home') loadWorkbench(true);
  updateShell();
}
async function openTrashModal() {
  const libQ = 'library_id=' + encodeURIComponent(state.curLib || '');
  const d = await api('/trash?' + libQ);
  const entries = Array.isArray(d.entries) ? d.entries : [];
  state.trash = entries; state.trashCount = entries.length;
  renderSideStore();
  const totalSize = entries.reduce((sum, e) => sum + (Number(e.size) || 0), 0);
  const rows = entries.length ? entries.map(e => {
    const T = typeOf(e.type || '');
    const meta = [T.label, e.category || '未分类', e.topic || '', e.deleted ? fmtTime(e.deleted) + ' 移入' : '移入时间未知', fmtSize(e.size || 0)].filter(Boolean).join(' · ');
    return `<div class="trash-row" data-trash-row="${esc(e.name)}">
      <span class="type-ic"><svg class="ic"><use href="#${T.icon}"></use></svg></span>
      <span class="trash-main"><span class="trash-title" title="${esc(e.title)}">${esc(e.title || '（无标题）')}</span><span class="trash-meta">${esc(meta)}</span></span>
      <button class="btn-line trash-act" type="button" data-trash-act="restore" data-trash-name="${esc(e.name)}" title="还原回原分类"><svg class="ic"><use href="#i-restore"></use></svg>还原</button>
      <button class="btn-line trash-act danger" type="button" data-trash-act="purge" data-trash-name="${esc(e.name)}" title="彻底删除（不可恢复）"><svg class="ic"><use href="#i-trash"></use></svg>彻底删除</button>
    </div>`;
  }).join('') : `<div class="empty"><div class="em-ic"><svg class="ic"><use href="#i-trash"></use></svg></div><h3>回收站是空的</h3><p>在列表里右键条目「删除（移入回收站）」后会先放到这里，可随时还原</p></div>`;
  modal(`<h2>回收站 <span class="muted" style="margin-left:0">${entries.length} 条${entries.length ? ' · 共 ' + fmtSize(totalSize) : ''} · 当前库「${esc(curLibObj().name || '')}」</span></h2>
    <p class="hint">移入回收站的条目不会出现在列表与搜索里；<b>还原</b>会按原分类 / 主题放回知识库，<b>彻底删除</b>后无法恢复。</p>
    <div class="trash-list" id="trashList">${rows}</div>
    <div class="foot"><button class="btn" type="button" data-close>关闭</button>${entries.length ? '<button class="btn trash-empty" type="button" id="trashEmptyBtn" title="彻底删除回收站里的全部条目"><svg class="ic"><use href="#i-trash"></use></svg>清空回收站</button>' : ''}</div>`, 'lg');
  const list = $('#trashList');
  if (list) list.addEventListener('click', async ev2 => {
    const b = ev2.target.closest('[data-trash-act]'); if (!b) return;
    const name = b.dataset.trashName || '';
    const entry = entries.find(x => x.name === name) || { title: name, name };
    if (b.dataset.trashAct === 'restore') {
      b.disabled = true;
      try {
        const r = await api('/trash/restore', { method: 'POST', body: JSON.stringify({ name, library_id: state.curLib || '' }) });
        toast(`已还原「${r.title || entry.title}」` + (r.category ? `到目录「${r.category}」` : '到「未分类」'));
        await reloadAfterTrash();
        await openTrashModal();
      } catch (e) { b.disabled = false; toast(e.message); }
      return;
    }
    if (b.dataset.trashAct === 'purge') {
      confirmBox('彻底删除条目', `将彻底删除「${entry.title || name}」整个文件夹（含附件 / 版本），删除后无法恢复。确定继续？`, '彻底删除', async () => {
        try {
          const r = await api('/trash/purge', { method: 'POST', body: JSON.stringify({ name, library_id: state.curLib || '' }) });
          toast(`已彻底删除「${r.title || name}」`);
          await reloadAfterTrash();
          await openTrashModal();
        } catch (e) { toast(e.message); }
      });
    }
  });
  const emptyBtn = $('#trashEmptyBtn');
  if (emptyBtn) emptyBtn.onclick = () => {
    confirmBox('清空回收站', `将彻底删除当前库回收站里的 ${entries.length} 个条目（${fmtSize(totalSize)}，含附件 / 版本），清空后无法恢复。确定继续？`, '清空回收站', async () => {
      try {
        const r = await api('/trash/empty', { method: 'POST', body: JSON.stringify({ library_id: state.curLib || '' }) });
        toast(`已清空回收站（${r.removed || 0} 个条目）`);
        await reloadAfterTrash();
        await openTrashModal();
      } catch (e) { toast(e.message); }
    });
  };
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
  /* 右键菜单用捕获阶段：详情里的正文编辑器 / 浮层在 Esc 时会 stopPropagation，不能让它把菜单的 Esc 吞掉 */
  if (e.key === 'Escape') { closeItemMenu(); closeDirMenu(); closeAttMenu(); }
}, true);
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') { closeItemMenu(); closeDirMenu(); closeAttMenu(); closeModal(); }
  if ((e.ctrlKey || e.metaKey) && String(e.key).toLowerCase() === 'k') { e.preventDefault(); const q = $('#qInput'); if (q) { q.focus(); q.select(); } }
});

/* ---------- 帮助：离线使用手册（app/web/help.html 由 tools/build_manual.py 从 docs/manual/使用手册.md 生成） ----------
   顶栏「?」按钮 → 独立窗口打开；固定窗口名 gxHelp：浏览器重复点击只聚焦已打开的手册窗口，
   桌面端由主进程（归墟桌面端/main.js 的 openHelpWindow）复用同一个子窗口。 */
function openHelp() {
  let w = null;
  try { w = window.open('/help.html', 'gxHelp', 'width=1180,height=860'); } catch (e) { w = null; }
  if (w) { try { w.focus(); } catch (e) { /* 忽略：部分浏览器禁止脚本聚焦新窗口 */ } }
}

/* ---------- 事件绑定与启动 ---------- */
/* ---------- v0.20.8：详情栏「回到顶部」悬浮图标 ----------
   浏览超过一页（#detailPane 滚动距离 scrollTop > 可视高度 clientHeight）时在详情栏右下角显示；
   点击后平滑回到顶部并立即隐藏（回顶动画期间用 backTopJump 抑制 scroll 事件再次把它显示出来）。
   按钮在详情栏外（fixed 定位），位置按 #detailPane 的实测矩形写 right / bottom；首页 / 日志 / 图谱等不显示详情栏的视图里自动隐藏。 */
let backTopJump = false;
function updateBackTop() {
  const btn = $('#backTop'), pane = $('#detailPane');
  if (!btn || !pane) return;
  if (backTopJump && pane.scrollTop <= 0) backTopJump = false;
  const rect = pane.getBoundingClientRect();
  const paneVisible = !pane.hidden && rect.width > 0 && rect.height > 0;
  const overPage = paneVisible && pane.scrollTop > pane.clientHeight && !backTopJump;
  if (!overPage) { btn.hidden = true; return; }
  btn.style.right = (Math.max(12, Math.round(window.innerWidth - rect.right) + 22)) + 'px';
  btn.style.bottom = (Math.max(12, Math.round(window.innerHeight - rect.bottom) + 26)) + 'px';
  btn.hidden = false;
}
function backTopClick() {
  const pane = $('#detailPane'), btn = $('#backTop');
  if (!pane) return;
  backTopJump = true;
  if (btn) btn.hidden = true;
  try { pane.scrollTo({ top: 0, behavior: 'smooth' }); } catch (e) { pane.scrollTop = 0; }
  if (pane.scrollTop <= 0) backTopJump = false;
  updateBackTop();
}
function bindBackTop() {
  if (bindBackTop._bound) return;
  const btn = $('#backTop'), pane = $('#detailPane');
  if (!btn || !pane) return;
  bindBackTop._bound = true;
  btn.addEventListener('click', backTopClick);
  pane.addEventListener('scroll', updateBackTop, { passive: true });
  window.addEventListener('resize', updateBackTop);
  if (window.ResizeObserver) {
    const ro = new ResizeObserver(updateBackTop);
    ro.observe(pane);
    const detail = $('#detail'); if (detail) ro.observe(detail);
  }
}
/* ---------- 2026-12-29：三栏折叠开关 ----------
   ① 左侧导航 #btnSideMini：精简图标模式（不是隐藏：隐藏名称、宽度收窄到只放得下图标）→ #appWin.side-mini
   ② 列表栏 #btnListFold / #btnListUnfold：收起列表（留窄条展开按钮，把宽度让给阅读区）→ #workspace.list-collapsed
   ③ 右侧边栏 #btnSideHide：只隐藏 / 展开大纲、附件等侧栏模块（批注栏不在此列，由工具栏「显示/隐藏批注」独立控制）→ #detail.side-hidden
   三个偏好都记在 localStorage，刷新与切换条目后保持；批注显隐偏好由 reading-annotations.js 记在 gx_annot_shown（默认不显示）。 */
function _gxLsGet(k) { try { return localStorage.getItem(k) === '1'; } catch (e) { return false; } }
function _gxLsSet(k, v) { try { localStorage.setItem(k, v ? '1' : '0'); } catch (e) { /* 存储不可用时仅本次生效 */ } }
function sideMiniState() { if (typeof state.sideMini !== 'boolean') state.sideMini = _gxLsGet('gx_side_mini'); return state.sideMini; }
function syncSideMini() {
  const app = $('#appWin'), btn = $('#btnSideMini'), on = sideMiniState();
  if (app) app.classList.toggle('side-mini', on);
  if (!btn) return;
  btn.setAttribute('aria-expanded', on ? 'false' : 'true');
  btn.title = on ? '展开侧栏（恢复文字导航）' : '折叠侧栏（精简为图标）';
  btn.setAttribute('aria-label', btn.title);
  const tx = btn.querySelector('.smb-tx'); if (tx) tx.textContent = on ? '展开' : '收起';
}
function toggleSideMini() { state.sideMini = !sideMiniState(); _gxLsSet('gx_side_mini', state.sideMini); syncSideMini(); }
function listFoldState() { if (typeof state.listFolded !== 'boolean') state.listFolded = _gxLsGet('gx_list_folded'); return state.listFolded; }
function syncListFold() {
  const ws = $('#workspace'), btn = $('#btnListFold'), on = listFoldState();
  if (ws) ws.classList.toggle('list-collapsed', on);
  if (!btn) return;
  btn.setAttribute('aria-expanded', on ? 'false' : 'true');
  btn.title = on ? '展开列表栏' : '折叠列表栏（收起，把宽度让给阅读区）';
}
function toggleListFold() { state.listFolded = !listFoldState(); _gxLsSet('gx_list_folded', state.listFolded); syncListFold(); }
function rightHideState() { if (typeof state.rightHidden !== 'boolean') state.rightHidden = _gxLsGet('gx_right_hidden'); return state.rightHidden; }
function syncRightHide() {
  const det = $('#detail'), btn = $('#btnSideHide'), on = rightHideState();
  if (det) det.classList.toggle('side-hidden', on);
  if (!btn) return;
  btn.setAttribute('aria-expanded', on ? 'false' : 'true');
  btn.title = on ? '展开右侧边栏（大纲、附件等侧栏模块）' : '隐藏右侧边栏（只收起大纲、附件等侧栏模块，不影响批注）';
  const tx = btn.querySelector('.tf-tx'); if (tx) tx.textContent = on ? '展开侧边' : '隐藏侧边';
  const use = btn.querySelector('use'); if (use) use.setAttribute('href', on ? '#i-eye' : '#i-eye-off');
}
function toggleRightHide() { state.rightHidden = !rightHideState(); _gxLsSet('gx_right_hidden', state.rightHidden); syncRightHide(); }

function bind() {
  bindBackTop();
  if ($('#btnSideMini')) $('#btnSideMini').onclick = toggleSideMini;
  if ($('#btnListFold')) $('#btnListFold').onclick = toggleListFold;
  if ($('#btnListUnfold')) $('#btnListUnfold').onclick = toggleListFold;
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
  /* 侧栏导航（原型 v5：导入 + 导航项 + 设置 + 底部存储卡；v0.20.4 起目录树已移入右侧列表栏，侧栏不再出现目录） */
  $('#btnImport').onclick = openImportModal;
  $('#sideNav').addEventListener('click', async e => {
    /* v0.39.0：快捷启动（自定义添加的软件入口） */
    const scBtn = e.target.closest('[data-shortcut-id]');
    if (scBtn) { await launchNavShortcut({ id: scBtn.dataset.shortcutId }, scBtn); return; }
    const nav = e.target.closest('.v5n-item[data-view]');
    if (nav) {
      const v0 = nav.dataset.view;
      const v = v0 === 'all' ? 'library' : v0;
      try {
        if (v === 'library') { switchView('library'); await loadItems(); }
        else if (v === 'inbox') { switchView('inbox'); await loadItems(); }
        else if (v === 'ai') await openAiModal();
        else if (v === 'log') await openLogsModal();
        else if (v === 'trash') await openTrashModal();
        else if (v === 'spec') openSpecModal();
        else switchView(v);
      } catch (err) { toast(err.message); }
      return;
    }
    if (e.target.closest('[data-action="settings"]')) openSettingsModal();
  });
  if ($('#btnHelp')) $('#btnHelp').onclick = openHelp;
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
    if (act === 'onlywl') { state.onlyWl = !state.onlyWl; applyItemFilter(); renderListFilters(); renderList(); updateShell(); }
    else if (act === 'tag') { const t = b.dataset.tag || ''; filterByTag(state.tag && state.tag.toLowerCase() === t.toLowerCase() ? '' : t).catch(err => toast(err.message)); }
    else if (act === 'clearFilter') { state.tag = ''; state.cat = ''; state.secFilter = ''; state.onlyWl = false; applyItemFilter(); renderListFilters(); renderList(); updateShell(); }
  });
  /* 列表栏 = 目录树 + 条目（v0.20.4）：目录展开 / 折叠 / 新建子目录 / 新建目录 / 根行「全部」展开全部 */
  const listBox = $('#list');
  listBox.addEventListener('click', e => {
    const dsel = e.target.closest('[data-dir-sel]');
    if (dsel) { e.stopPropagation(); handleDirSelAct(dsel.dataset.dirSel); return; }
    const dtog = e.target.closest('[data-dir-toggle]');
    if (dtog) { e.stopPropagation(); dirToggle(dtog.dataset.dirToggle); return; }
    const dnewSub = e.target.closest('[data-dir-new-sub]');
    if (dnewSub) { openDirCreateModal(dnewSub.dataset.dirNewSub); return; }
    const dnew = e.target.closest('[data-dir-new]');
    if (dnew) { openDirCreateModal(''); return; }
    const dfolder = e.target.closest('.dir-row[data-dir-path]');
    if (dfolder) {
      /* v0.27.1：点目录标题 = 展开 / 折叠它的下级结构（其它目录照常显示，不进入、不筛选）；空目录点了不动作 */
      if (!dfolder.querySelector('.dir-caret.is-empty')) dirToggle(dfolder.dataset.dirPath || '');
      return;
    }
    const dall = e.target.closest('.dir-row[data-dir-all]');
    if (dall) {
      /* v0.27.1：「全部」= 展开全部目录 + 清空筛选 / 搜索（收件箱里点它回到全部知识） */
      if (state.view === 'inbox') { state.view = 'library'; setWorkspaceMode(); }
      state.cat = ''; state.tag = ''; state.dirClosed = {}; saveDirClosed(); clearListSearch();
      applyItemFilter(); renderListFilters(); renderList(); updateShell(); return;
    }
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
  /* 右键：目录行 → 新建子目录 / 重命名 / 删除；根行 → 新建目录 / 只看全部；条目行 → 条目菜单（含移动到目录 / 移到未分类） */
  listBox.addEventListener('contextmenu', e => {
    const drow = e.target.closest('.dir-row[data-dir-path]');
    if (drow) { e.preventDefault(); openDirMenu('dir', drow.dataset.dirPath, e.clientX, e.clientY); return; }
    const droot = e.target.closest('.dir-row[data-dir-all]');
    if (droot) { e.preventDefault(); openDirMenu('root', '', e.clientX, e.clientY); return; }
    const row = e.target.closest('.list-row[data-id]');
    if (!row) return;
    e.preventDefault();
    openItemMenu(row.dataset.id, e.clientX, e.clientY);
  });
  /* 拖拽：把列表里的条目拖到目录行 / 根行「全部」（= 移出目录回未分类）；锁定条目不可拖 */
  listBox.addEventListener('dragstart', e => {
    const row = e.target.closest && e.target.closest('.list-row[data-id]');
    if (!row) return;
    const it = itemById(row.dataset.id);
    if (!it || it.locked) { e.preventDefault(); return; }
    state._dragItem = row.dataset.id;
    try { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', state._dragItem); } catch (err) { /* 兼容 */ }
    row.classList.add('is-dragging');
  });
  listBox.addEventListener('dragend', () => {
    state._dragItem = null;
    listBox.querySelectorAll('.is-dragging, .drop-hover').forEach(x => x.classList.remove('is-dragging', 'drop-hover'));
  });
  listBox.addEventListener('dragover', e => {
    if (!state._dragItem) return;
    const row = e.target.closest && e.target.closest('.dir-row[data-dir-path], .dir-row[data-dir-all]');
    if (!row) return;
    e.preventDefault();
    try { e.dataTransfer.dropEffect = 'move'; } catch (err) { /* 兼容 */ }
    listBox.querySelectorAll('.drop-hover').forEach(x => { if (x !== row) x.classList.remove('drop-hover'); });
    row.classList.add('drop-hover');
  });
  listBox.addEventListener('dragleave', e => {
    const row = e.target.closest && e.target.closest('.dir-row');
    if (row && !(e.relatedTarget && row.contains(e.relatedTarget))) row.classList.remove('drop-hover');
  });
  listBox.addEventListener('drop', e => {
    const row = e.target.closest && e.target.closest('.dir-row[data-dir-path], .dir-row[data-dir-all]');
    const id = state._dragItem;
    listBox.querySelectorAll('.is-dragging, .drop-hover').forEach(x => x.classList.remove('is-dragging', 'drop-hover'));
    state._dragItem = null;
    if (!row || !id) return;
    e.preventDefault();
    let tp = row.hasAttribute('data-dir-path') ? (row.dataset.dirPath || '') : '';
    if (tp === '未分类') tp = '';
    moveItemToDir(id, tp);
  });
  document.addEventListener('mousedown', e => {
    const m = $('#ctxMenu');
    if (m && !m.contains(e.target)) closeItemMenu();
    const dm = $('#dirMenu');
    if (dm && !dm.contains(e.target)) closeDirMenu();
    const am = $('#attCtxMenu');
    if (am && !am.contains(e.target)) closeAttMenu();
  }, true);
  window.addEventListener('resize', closeDirMenu);
  window.addEventListener('blur', closeDirMenu);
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
/* 独立脚本（如 fault-panel.js）与本文件分属不同作用域；v0.30.0 起交给 modules/faults.js 统一登记 UI 底座。 */
installFaultBridge({ api, modal, closeModal, toast, state });

/* v0.35.0：正文工具栏「提取问答」完成回调（v0.40.0：启动插件不再隐藏主界面）
   - 页面轮询 launch-status（body-edit.js），插件窗口关闭（提取完成）后派发 gx:qa-extract-done；
   - 桌面端 onExtractDone 只作为旧版 hideForExtract 流程的兼容入口，同样转成 gx:qa-extract-done。
   刷新条目列表（保留当前筛选）与正在看的条目（提取可能新增条目或回填附件），再给一句反馈。 */
async function onQaExtractDone(d) {
  try { await refreshItems(); } catch (e) { /* 列表刷新失败不影响其它刷新 */ }
  try { if (state.item && state.item.id) await reloadLatestItem(state.item.id); } catch (e) { /* 当前条目刷新失败忽略 */ }
  toast('提取问答已完成，已刷新列表与当前正文');
}
window.addEventListener('gx:qa-extract-done', (e) => { onQaExtractDone((e && e.detail) || {}); });
if (window.guixuDesktop && typeof window.guixuDesktop.onExtractDone === 'function') {
  window.guixuDesktop.onExtractDone((d) => {
    window.dispatchEvent(new CustomEvent('gx:qa-extract-done', { detail: Object.assign({ via: 'desktop' }, d || {}) }));
  });
}
/* ═══ MCP 桥接状态：顶栏三灯 + 点开明细；只读状态，不接触令牌或配置 ═══ */
const MCP_BRIDGE_UI = { open: false, busy: false, updatedAt: 0, data: null, error: null };
const MCP_BRIDGE_META = [
  { id: 'stdio', name: '本地 stdio' },
  { id: 'remote', name: '远程 HTTP' },
  { id: 'agent', name: '智能体任务桥' },
];
const MCP_BRIDGE_STATE = { ready: '就绪', idle: '待命', active: '执行中', off: '未启用', degraded: '未运行', unknown: '状态未知' };
function mcpBridgeDetail(b) {
  const n = v => { const x = Number(v); return Number.isFinite(x) && x >= 0 ? Math.floor(x) : 0; };
  if (b.id === 'stdio') return b.state === 'ready' ? `已注册 ${n(b.tools)} 个工具 · 等待本机宿主接入` : b.state === 'degraded' ? '私有网关未就绪，请检查服务状态' : '本机 stdio 桥接状态未知';
  if (b.id === 'remote') return b.state === 'ready' ? '已挂载到 /mcp · Streamable HTTP + OAuth 2.1' : b.state === 'off' ? '未挂载 · 可通过 GUIXU_MCP_REMOTE_ENABLED=1 启用' : '远程桥接状态未知';
  if (b.id === 'agent') return b.state === 'active' ? `正在处理 ${n(b.active_tasks)} 个任务 · 已启用 ${n(b.enabled_agents)} 个智能体` : b.state === 'idle' ? `任务队列空闲 · 已启用 ${n(b.enabled_agents)} 个智能体` : b.state === 'degraded' ? '后台任务线程未运行，请检查服务日志' : '智能体任务桥状态未知';
  return MCP_BRIDGE_STATE[b.state] || '状态未知';
}
function renderMcpBridges(data) {
  const box = $('#mcpBridges'), chip = $('#mcpChip'), rows = $('#mcpRows'), foot = $('#mcpPopFoot');
  if (!box || !chip || !rows) return;
  const src = data && Array.isArray(data.bridges) ? data.bridges : [];
  const items = MCP_BRIDGE_META.map(meta => {
    const raw = src.find(b => b && b.id === meta.id) || {};
    return Object.assign({}, raw, { id: meta.id, name: meta.name, state: MCP_BRIDGE_STATE[raw.state] ? raw.state : 'unknown' });
  });
  const by = Object.fromEntries(items.map(b => [b.id, b]));
  let level = 'ready', sum = '就绪';
  if (items.some(b => b.state === 'degraded')) { level = 'degraded'; sum = '需检查'; }
  else if (by.agent.state === 'active') { level = 'active'; sum = '执行中'; }
  else if (items.every(b => b.state === 'unknown')) { level = 'unknown'; sum = '状态未知'; }
  box.dataset.level = level;
  $('#mcpSum').textContent = sum;
  box.querySelectorAll('#mcpLights i').forEach(light => { light.dataset.state = by[light.dataset.bridge] ? by[light.dataset.bridge].state : 'unknown'; });
  rows.innerHTML = items.map(b => `<div class="mcp-row" data-state="${esc(b.state)}"><i class="mcp-dot" data-state="${esc(b.state)}"></i><div class="mcp-row-tx"><div class="mcp-row-title"><b>${esc(b.name)}</b><span class="mcp-row-state">${esc(MCP_BRIDGE_STATE[b.state])}</span></div><span class="mcp-row-desc">${esc(mcpBridgeDetail(b))}</span></div></div>`).join('');
  const summary = items.map(b => `${b.name}：${MCP_BRIDGE_STATE[b.state]}`).join('；');
  chip.title = `MCP 桥接状态 — ${summary}。点击查看明细`;
  chip.setAttribute('aria-label', `MCP 桥接状态：${summary}。点击查看明细`);
  const d = new Date(MCP_BRIDGE_UI.updatedAt); const p = v => String(v).padStart(2, '0');
  foot.textContent = `更新于 ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())} · 仅显示桥接能力与任务计数，不含令牌或账号凭据。`;
}
function renderMcpBridgeError(err) {
  const box = $('#mcpBridges'), chip = $('#mcpChip'), rows = $('#mcpRows'), foot = $('#mcpPopFoot');
  if (!box || !chip || !rows) return;
  const notLoaded = err && (err.status === 404 || err.code === 'not_loaded'), noBridge = err && err.code === 'no_bridges';
  let reason = '无法连接本地服务，请确认服务正在运行后重试。';
  if (notLoaded) reason = '当前服务尚未加载 MCP 桥接接口，请更新并重启服务。';
  else if (noBridge) reason = '当前服务未提供 MCP 桥接信息，请更新服务后重试。';
  else if (err && err.message && err.message !== '请求超时：本地服务未响应') reason = err.message;
  box.dataset.level = notLoaded || noBridge ? 'unknown' : 'degraded';
  $('#mcpSum').textContent = notLoaded ? '未加载' : noBridge ? '待确认' : '不可用';
  box.querySelectorAll('#mcpLights i').forEach(light => { light.dataset.state = 'unknown'; });
  rows.innerHTML = `<div class="mcp-row is-error"><b>无法获取桥接状态</b><p>${esc(reason)}</p></div>`;
  chip.title = `MCP 桥接状态读取失败：${reason}`;
  chip.setAttribute('aria-label', chip.title);
  foot.textContent = '无法确认状态不代表桥接已关闭；请确认本地服务后点击右上角刷新。';
}
async function loadMcpBridges() {
  if (MCP_BRIDGE_UI.busy) return;
  const box = $('#mcpBridges'), refresh = $('#mcpRefresh');
  if (!box) return;
  MCP_BRIDGE_UI.busy = true;
  box.classList.add('is-loading'); box.setAttribute('aria-busy', 'true');
  if (refresh) refresh.disabled = true;
  try {
    const d = await api('/mcp/status', { timeout: 5000 });
    if (!d || !d.data || !Array.isArray(d.data.bridges)) { const e = new Error('当前服务未提供 MCP 桥接信息'); e.code = 'no_bridges'; throw e; }
    MCP_BRIDGE_UI.data = d.data; MCP_BRIDGE_UI.error = null; MCP_BRIDGE_UI.updatedAt = Date.now();
    renderMcpBridges(d.data);
  } catch (e) {
    MCP_BRIDGE_UI.data = null; MCP_BRIDGE_UI.error = e;
    renderMcpBridgeError(e);
  } finally {
    MCP_BRIDGE_UI.busy = false;
    box.classList.remove('is-loading'); box.removeAttribute('aria-busy');
    if (refresh) refresh.disabled = false;
  }
}
function setMcpBridgesOpen(open) {
  const box = $('#mcpBridges'), chip = $('#mcpChip'), pop = $('#mcpPopover');
  if (!box || !chip || !pop) return;
  MCP_BRIDGE_UI.open = !!open;
  pop.hidden = !open; box.classList.toggle('open', !!open);
  chip.setAttribute('aria-expanded', open ? 'true' : 'false');
}
function initMcpBridges() {
  const box = $('#mcpBridges'), chip = $('#mcpChip'), refresh = $('#mcpRefresh'), rows = $('#mcpRows');
  if (!box || !chip || !refresh) return;
  if (rows) rows.setAttribute('aria-live', 'polite');
  chip.addEventListener('click', () => { setMcpBridgesOpen(!MCP_BRIDGE_UI.open); if (MCP_BRIDGE_UI.open) loadMcpBridges(); });
  refresh.addEventListener('click', e => { e.stopPropagation(); loadMcpBridges(); });
  document.addEventListener('click', e => { if (MCP_BRIDGE_UI.open && !box.contains(e.target)) setMcpBridgesOpen(false); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && MCP_BRIDGE_UI.open) { setMcpBridgesOpen(false); chip.focus(); } });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) loadMcpBridges(); });
  loadMcpBridges();
  setInterval(() => { if (!document.hidden) loadMcpBridges(); }, 20000);
}
/* v0.30.0：ES Module 拆分后，把原先「全局脚本」时代挂在全局作用域的名字统一挂回 window，
   供仍按经典脚本加载的模块（office-*.js / body-edit.js / fault-panel.js / reader.js 等）按原名使用。 */
(function gxBridgeGlobals() {
  const own = { state: state, TYPES: TYPES, CATS: CATS, SEC_DESC: SEC_DESC, EV_LABEL: EV_LABEL, ACTIONS: ACTIONS, WL_TEXT: WL_TEXT, SEC: SEC, EL_TYPE: EL_TYPE, $: $, reqToken: reqToken, reqStale: reqStale, invalidateDetailRequests: invalidateDetailRequests, favKey: favKey, favList: favList, isFav: isFav, toggleFav: toggleFav, esc: esc, fmtTime: fmtTime, toast: toast, api: api, once: once, wlDot: wlDot, secBadge: secBadge, shortDate: shortDate, typeOf: typeOf, typeIc: typeIc, curLibObj: curLibObj, plainChars: plainChars, chunkCount: chunkCount, hl: hl, loadLibs: loadLibs, loadSettings: loadSettings, NAV_ENTRIES: NAV_ENTRIES, navHiddenSet: navHiddenSet, loadNavSettings: loadNavSettings, applyNavSettings: applyNavSettings, renderSideShortcuts: renderSideShortcuts, launchNavShortcut: launchNavShortcut, hasExePick: hasExePick, pickExeInto: pickExeInto, patchNavSettings: patchNavSettings, navPaneHtml: navPaneHtml, bindNavPane: bindNavPane, loadItems: loadItems, sortItemsForList: sortItemsForList, dirNormCat: dirNormCat, inDirCat: inDirCat, applyItemFilter: applyItemFilter, renderListFilters: renderListFilters, filterByTag: filterByTag, doSearch: doSearch, itemRowHtml: itemRowHtml, emptyListHtml: emptyListHtml, renderList: renderList, openItem: openItem, reloadLatestItem: reloadLatestItem, itemById: itemById, fmtSize: fmtSize, downloadBlob: downloadBlob, closeItemMenu: closeItemMenu, openItemMenu: openItemMenu, exportItemById: exportItemById, runItemAction: runItemAction, NEWFILE_KINDS: NEWFILE_KINDS, openNewDocModal: openNewDocModal, openNewFileModal: openNewFileModal, buildNewFilePop: buildNewFilePop, closeNewFilePop: closeNewFilePop, openNewFilePop: openNewFilePop, toggleNewFilePop: toggleNewFilePop, onNewFilePick: onNewFilePick, leaveBodyEditForEmbed: leaveBodyEditForEmbed, mountBodyEdit: mountBodyEdit, revealStage: revealStage, openBlockEditor: openBlockEditor, openOfficeItem: openOfficeItem, insertOfficeBlock: insertOfficeBlock, onBodyMenu: onBodyMenu, onOfficeEmbedClosed: onOfficeEmbedClosed, bindBodyOfficeActs: bindBodyOfficeActs, SUM_ST: SUM_ST, REL_TEXT: REL_TEXT, itemJson: itemJson, copyText: copyText, fallbackCopy: fallbackCopy, refreshItems: refreshItems, patchItem: patchItem, changeSec: changeSec, exportItem: exportItem, exportNoteHtml: exportNoteHtml, openNoteModal: openNoteModal, openWlModal: openWlModal, openUnprotectModal: openUnprotectModal, runEgressCheck: runEgressCheck, renderReport: renderReport, openNewModal: openNewModal, openEditModal: openEditModal, openImportModal: openImportModal, AI_BLOCK: AI_BLOCK, AI_REASON: AI_REASON, AI_PROVIDER: AI_PROVIDER, aiState: aiState, AIP_COLS: AIP_COLS, AIP_EXT_KIND: AIP_EXT_KIND, AIP_KIND_LB: AIP_KIND_LB, AIP_KIND_CLS: AIP_KIND_CLS, AIP_ACCEPT: AIP_ACCEPT, aipKindOf: aipKindOf, aipFmtSize: aipFmtSize, aipKbExt: aipKbExt, aipPoolEntries: aipPoolEntries, aipSlotTotal: aipSlotTotal, aipSlotHtml: aipSlotHtml, aipPoolHtml: aipPoolHtml, aiRerender: aiRerender, aipAddFiles: aipAddFiles, aiBackView: aiBackView, aiNewState: aiNewState, enterAiPage: enterAiPage, openAiModal: openAiModal, closeAiPage: closeAiPage, aiRefresh: aiRefresh, renderAiModal: renderAiModal, applyZoom: applyZoom, renderSideStore: renderSideStore, dirClosedKey: dirClosedKey, loadDirClosed: loadDirClosed, saveDirClosed: saveDirClosed, dirToggle: dirToggle, dirFilterOn: dirFilterOn, dirTree: dirTree, dirFindNode: dirFindNode, dirNodeHtml: dirNodeHtml, checkedItemIds: checkedItemIds, dirSelToolsHtml: dirSelToolsHtml, renderDirTreeHtml: renderDirTreeHtml, clearListSearch: clearListSearch, selectDir: selectDir, openDirCreateModal: openDirCreateModal, openDirRenameModal: openDirRenameModal, confirmDeleteDir: confirmDeleteDir, moveItemToDir: moveItemToDir, openDirPicker: openDirPicker, handleDirSelAct: handleDirSelAct, batchDeleteSelected: batchDeleteSelected, openDirPickerBatch: openDirPickerBatch, batchMoveSelected: batchMoveSelected, batchExportSelected: batchExportSelected, closeDirMenu: closeDirMenu, openDirMenu: openDirMenu, updateShell: updateShell, setWorkspaceMode: setWorkspaceMode, ensureLibraryView: ensureLibraryView, switchView: switchView, loadWorkbench: loadWorkbench, renderWorkbench: renderWorkbench, GX: GX, GX_DEFAULT_KW: GX_DEFAULT_KW, GX_NS: GX_NS, GX_SCOPE_TEXT: GX_SCOPE_TEXT, GX_SAMPLE_WORDS: GX_SAMPLE_WORDS, gxScopeText: gxScopeText, gxTruncate: gxTruncate, gxResolveLocal: gxResolveLocal, gxUrl: gxUrl, gxSvgEl: gxSvgEl, gxMatchText: gxMatchText, graphLayout: graphLayout, graphLabelPos: graphLabelPos, graphEdgeXY: graphEdgeXY, graphTipHide: graphTipHide, graphShowTip: graphShowTip, graphSetHover: graphSetHover, graphApplyView: graphApplyView, graphZoomBy: graphZoomBy, graphFit: graphFit, graphUpdateNode: graphUpdateNode, graphDraw: graphDraw, graphChipsList: graphChipsList, renderGraphChips: renderGraphChips, updateGraphMatch: updateGraphMatch, graphSkeleton: graphSkeleton, renderGraphView: renderGraphView, loadGraphView: loadGraphView, graphRun: graphRun, graphSubmit: graphSubmit, graphOpenFile: graphOpenFile, graphMoveTick: graphMoveTick, graphEndDrag: graphEndDrag, bindGraphStage: bindGraphStage, bindGraphWrap: bindGraphWrap, graphSvgString: graphSvgString, gxDownloadBlob: gxDownloadBlob, graphExport: graphExport, toggleCheck: toggleCheck, renderTabBar: renderTabBar, renderBatchBar: renderBatchBar, openSpecModal: openSpecModal, openLogsModal: openLogsModal, reloadAfterTrash: reloadAfterTrash, openTrashModal: openTrashModal, modal: modal, closeModal: closeModal, confirmBox: confirmBox, backTopJump: backTopJump, updateBackTop: updateBackTop, backTopClick: backTopClick, bindBackTop: bindBackTop, _gxLsGet: _gxLsGet, _gxLsSet: _gxLsSet, sideMiniState: sideMiniState, syncSideMini: syncSideMini, toggleSideMini: toggleSideMini, listFoldState: listFoldState, syncListFold: syncListFold, toggleListFold: toggleListFold, rightHideState: rightHideState, syncRightHide: syncRightHide, toggleRightHide: toggleRightHide, bind: bind, onQaExtractDone: onQaExtractDone, MCP_BRIDGE_UI: MCP_BRIDGE_UI, MCP_BRIDGE_META: MCP_BRIDGE_META, MCP_BRIDGE_STATE: MCP_BRIDGE_STATE, mcpBridgeDetail: mcpBridgeDetail, renderMcpBridges: renderMcpBridges, renderMcpBridgeError: renderMcpBridgeError, loadMcpBridges: loadMcpBridges, setMcpBridgesOpen: setMcpBridgesOpen, initMcpBridges: initMcpBridges };
  Object.assign(window, own, __gxDetail, __gxAttachments, __gxSettings, __gxFaults);
})();

(async function boot() {
  applyZoom(); bind();
  initMcpBridges();
  syncSideMini(); syncListFold(); syncRightHide();
  try {
    await loadSettings(); await loadNavSettings(); await loadLibs();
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
    if (wantItem) { switchView('library'); await loadItems(); await openItem(wantItem, { highlight: qs.get('highlight') || '' }); }
    /* 深链参数：?item=ID&tab=summary 可直接落在总结页签（默认打开正文） */
    const wantTab = qs.get('tab');
    if (wantItem && state.item && (wantTab === 'summary' || wantTab === 'body') && state.detailTab !== wantTab) switchDetailTab(wantTab);
    const wantView = qs.get('view');
    if (wantView && ['tasks', 'cron', 'skills', 'reader', 'assist', 'ask', 'ai'].includes(wantView)) switchView(wantView);
    if (window.GxAsk) window.GxAsk.init();
    if (window.GxTasks) window.GxTasks.refreshBadge();
    if (window.GxCron) window.GxCron.watch();
    if (window.GxReader) window.GxReader.init();
    if (qs.get('settings')) openSettingsModal();
  } catch (e) { toast(e.message); }
})();


export { state, TYPES, CATS, SEC_DESC, EV_LABEL, ACTIONS, WL_TEXT, SEC, EL_TYPE, $, reqToken, reqStale, invalidateDetailRequests, favKey, favList, isFav, toggleFav, esc, fmtTime, toast, api, once, wlDot, secBadge, shortDate, typeOf, typeIc, curLibObj, plainChars, chunkCount, hl, loadLibs, loadSettings, NAV_ENTRIES, navHiddenSet, loadNavSettings, applyNavSettings, renderSideShortcuts, launchNavShortcut, hasExePick, pickExeInto, patchNavSettings, navPaneHtml, bindNavPane, loadItems, sortItemsForList, dirNormCat, inDirCat, applyItemFilter, renderListFilters, filterByTag, doSearch, itemRowHtml, emptyListHtml, renderList, openItem, reloadLatestItem, itemById, fmtSize, downloadBlob, closeItemMenu, openItemMenu, exportItemById, runItemAction, NEWFILE_KINDS, openNewDocModal, openNewFileModal, buildNewFilePop, closeNewFilePop, openNewFilePop, toggleNewFilePop, onNewFilePick, leaveBodyEditForEmbed, mountBodyEdit, revealStage, openBlockEditor, openOfficeItem, insertOfficeBlock, onBodyMenu, onOfficeEmbedClosed, bindBodyOfficeActs, SUM_ST, REL_TEXT, itemJson, copyText, fallbackCopy, refreshItems, patchItem, changeSec, exportItem, exportNoteHtml, openNoteModal, openWlModal, openUnprotectModal, runEgressCheck, renderReport, openNewModal, openEditModal, openImportModal, AI_BLOCK, AI_REASON, AI_PROVIDER, aiState, AIP_COLS, AIP_EXT_KIND, AIP_KIND_LB, AIP_KIND_CLS, AIP_ACCEPT, aipKindOf, aipFmtSize, aipKbExt, aipPoolEntries, aipSlotTotal, aipSlotHtml, aipPoolHtml, aiRerender, aipAddFiles, aiBackView, aiNewState, enterAiPage, openAiModal, closeAiPage, aiRefresh, renderAiModal, applyZoom, renderSideStore, dirClosedKey, loadDirClosed, saveDirClosed, dirToggle, dirFilterOn, dirTree, dirFindNode, dirNodeHtml, checkedItemIds, dirSelToolsHtml, renderDirTreeHtml, clearListSearch, selectDir, openDirCreateModal, openDirRenameModal, confirmDeleteDir, moveItemToDir, openDirPicker, handleDirSelAct, batchDeleteSelected, openDirPickerBatch, batchMoveSelected, batchExportSelected, closeDirMenu, openDirMenu, updateShell, setWorkspaceMode, ensureLibraryView, switchView, loadWorkbench, renderWorkbench, GX, GX_DEFAULT_KW, GX_NS, GX_SCOPE_TEXT, GX_SAMPLE_WORDS, gxScopeText, gxTruncate, gxResolveLocal, gxUrl, gxSvgEl, gxMatchText, graphLayout, graphLabelPos, graphEdgeXY, graphTipHide, graphShowTip, graphSetHover, graphApplyView, graphZoomBy, graphFit, graphUpdateNode, graphDraw, graphChipsList, renderGraphChips, updateGraphMatch, graphSkeleton, renderGraphView, loadGraphView, graphRun, graphSubmit, graphOpenFile, graphMoveTick, graphEndDrag, bindGraphStage, bindGraphWrap, graphSvgString, gxDownloadBlob, graphExport, toggleCheck, renderTabBar, renderBatchBar, openSpecModal, openLogsModal, reloadAfterTrash, openTrashModal, modal, closeModal, confirmBox, backTopJump, updateBackTop, backTopClick, bindBackTop, _gxLsGet, _gxLsSet, sideMiniState, syncSideMini, toggleSideMini, listFoldState, syncListFold, toggleListFold, rightHideState, syncRightHide, toggleRightHide, bind, onQaExtractDone, MCP_BRIDGE_UI, MCP_BRIDGE_META, MCP_BRIDGE_STATE, mcpBridgeDetail, renderMcpBridges, renderMcpBridgeError, loadMcpBridges, setMcpBridgesOpen, initMcpBridges };