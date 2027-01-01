/* 归墟 · 网页采集插件 弹窗逻辑（v1.1.0）
 * 流程：配对 → 打开网页自动学习结构（后台，可关）；点图标才读取当前页 → 本机预检（查站点规则 + 闸门）→
 *       命中规则：一键按规则采集；未命中：逐项勾选模块（可同时保存为站点规则）→ 入库回执。
 * 只与本机 127.0.0.1 通信；不自动开启出站总开关；不向外部服务器发送任何内容。 */
'use strict';

const DEFAULT_BASE = 'http://127.0.0.1:8765';
const DOC_EXTS = new Set(['pdf', 'docx', 'xlsx', 'pptx', 'txt', 'md', 'csv', 'rtf']);
const S = {
  baseUrl: DEFAULT_BASE, token: '', deviceId: '', deviceName: '', libId: '',
  status: null, tab: null, html: '',
  pre: null, view: 'boot', loadingText: '正在加载…',
  mode: 'miss', selected: new Set(), ruleName: '', saveRule: true,
  progStep: 0, pendingPayload: null, pendingKind: 'page', captureBusy: false, progStartAt: 0,
  result: null, elapsedMs: 0, dup: null, dupElapsed: 0, lastFlowView: null, ruleSaved: null,
  err: null,
  pairNotice: '', pairErr: '', pairCode: '',
  rulesBack: 'hit', rulesAll: false, rules: [], rulesLoading: false, rulesErr: '',
  ruleEditId: '', ruleDelId: '', ruleEditName: null, ruleMsg: '',
  autoLearn: true, retryFaultId: '', retryFaultPath: '', retryFaultMethod: '', autoHealed: null,
  faultPending: false, refetchNote: '', refetchBusy: false,
};

/* ---------------- 基础工具 ---------------- */
function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
function $(sel, root) { return (root || document).querySelector(sel); }
function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
function storageGet(keys) { return new Promise(r => chrome.storage.local.get(keys, d => r(d || {}))); }
function storageSet(obj) { return new Promise(r => chrome.storage.local.set(obj, () => r())); }
function hostOf(url) { try { return new URL(url).hostname.toLowerCase(); } catch (e) { return ''; } }
function shortUrl(url) {
  try {
    const u = new URL(url);
    return u.hostname + (u.pathname === '/' ? '' : u.pathname) + (u.search ? u.search.slice(0, 24) : '');
  } catch (e) { return String(url || ''); }
}
function urlExt(url) {
  try {
    const seg = new URL(url).pathname.split('/').pop() || '';
    const i = seg.lastIndexOf('.');
    return i > 0 ? seg.slice(i + 1).toLowerCase() : '';
  } catch (e) { return ''; }
}
function p2(n) { return String(n).padStart(2, '0'); }
function fmtTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (isNaN(d.getTime())) return String(iso);
  return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())} ${p2(d.getHours())}:${p2(d.getMinutes())}`;
}
function errMsg(e) { return (e && e.message) || '未知错误'; }
function gxBgSend(message) {
  return new Promise((resolve) => {
    try {
      chrome.runtime.sendMessage(message, (reply) => {
        if (chrome.runtime.lastError) resolve(null);
        else resolve(reply || null);
      });
    } catch (e) { resolve(null); }
  });
}
function gxFaultStage(path) {
  const s = String(path || '').split('?')[0];
  if (s.indexOf('auto-learn') >= 0) return 'auto-learn';
  if (s.indexOf('capture-document') >= 0) return 'capture-document';
  if (s.indexOf('capture') >= 0) return 'capture';
  if (s.indexOf('precheck') >= 0) return 'precheck';
  if (s === '/status') return 'status';
  if (s.indexOf('pair') >= 0) return 'pair';
  if (s.indexOf('rules') >= 0) return 'rules';
  return 'api';
}
function gxFaultReportable(e) {
  if (!e || !S.token) return false;
  const code = String(e.code || '');
  if (e.status === 401 || code === 'plugin_unauthorized') return false;
  if (code === 'not_guixu' || code === 'network' || code === 'timeout') return true;
  if (!e.status) return true;
  return Number(e.status) >= 500 || code === 'bad_response' || code === 'invalid_response';
}
async function gxFaultReport(e, path) {
  const event = {
    stage: gxFaultStage(path),
    code: String((e && e.code) || 'unknown'),
    http_status: Number((e && e.status) || 0),
    message: errMsg(e),
    stack: String((e && e.stack) || ''),
    url: (S.tab && S.tab.url) || '',
    plugin_version: (chrome.runtime.getManifest && chrome.runtime.getManifest().version) || '',
    browser: navigator.userAgent || '',
    client_at: new Date().toISOString(),
  };
  const r = await gxBgSend({ type: 'gx-fault-report', fault: event, allow_heal: true });
  return (r && r.ok === true) ? r : null;
}
function gxFaultResolve(fid, info) {
  if (!fid) return Promise.resolve(null);
  const ok = !!(info && info.result === 'ok');
  if (ok) S.faultPending = false;
  /* 后台确认或排队都会把解决结果送达；先乐观减一，避免紧随其后的 render 仍显示旧数字。 */
  if (ok && S.status && S.status.faults) {
    S.status.faults.unresolved = Math.max(0, (Number(S.status.faults.unresolved) || 0) - 1);
  }
  return gxBgSend(Object.assign({ type: 'gx-fault-resolve', fid }, info || {}));
}
function rememberFault(e) {
  if (!e || !e.faultId) return;
  S.retryFaultId = String(e.faultId);
  S.retryFaultPath = String(e.faultPath || '');
  S.retryFaultMethod = String(e.faultMethod || 'GET');
  S.autoHealed = null;
}
function forgetFault() {
  S.retryFaultId = ''; S.retryFaultPath = ''; S.retryFaultMethod = ''; S.autoHealed = null;
}
function closeWin() { try { window.close(); } catch (e) { /* 忽略 */ } }
function openTab(url) { try { chrome.tabs.create({ url }); } catch (e) { /* 忽略 */ } }
function webBase() { return S.baseUrl.replace(/\/+$/, ''); }
function currentItems() { return (((S.pre || {}).modules || {}).items) || []; }
function currentGroups() { return (((S.pre || {}).modules || {}).groups) || []; }
function itemsById() { const m = {}; currentItems().forEach(x => { m[x.id] = x; }); return m; }
function currentLib() {
  const libs = (S.status && S.status.libraries) || [];
  return libs.find(l => l.library_id === S.libId) || libs.find(l => l.current) || null;
}
function setBadge(text, color) {
  if (!S.tab || typeof S.tab.id !== 'number') return;
  try { chrome.runtime.sendMessage({ type: 'gx-badge', tabId: S.tab.id, text: text || '', color: color || '#7E6438' }); } catch (e) { /* 忽略 */ }
}
function deviceLabel() {
  const ua = navigator.userAgent || '';
  const browser = /Edg\//.test(ua) ? 'Edge' : (/Chrome\//.test(ua) ? 'Chrome' : '浏览器');
  const pf = (navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || '';
  const os = /Win/i.test(pf) ? 'Windows' : (/Mac/i.test(pf) ? 'macOS' : (/Linux/i.test(pf) ? 'Linux' : ''));
  return os ? `${browser} · ${os}` : browser;
}
function chipLabel(it) {
  if (it.attachment) return `内嵌 ${it.attachment.label || '附件'}`;
  if (it.kind === 'image' || it.kind === 'gallery') return `${it.title || '图片'} ×${it.count || 1}`;
  return it.title || it.kind_label || it.kind;
}

/* ---------------- v0.13.6：模块行「内容统计」+「页面定位」 ---------------- */
/* 标题下方小字：把模块里有什么直接写成统计，如「图 2 张 · 文字 3333 字 · PDF 1 件」。
   数据来自后端模块字段 chars（字数）/ images（图数）/ count（段数 / 行数 / 链接数 / 条数）/ attachment（附件）。 */
function itemStats(it) {
  const parts = [];
  const kind = it.kind || '';
  const chars = Number(it.chars) || 0;
  const count = Number(it.count) || 0;
  const att = it.attachment || null;
  const imgs = Number(it.images) || ((kind === 'image' || kind === 'gallery') ? count : 0);
  if (imgs > 0) parts.push(`图 ${imgs} 张`);
  if (chars > 0) parts.push(`文字 ${chars} 字`);
  if (att) parts.push(`${att.label || (att.ext ? String(att.ext).toUpperCase() : '文档')} ${Math.max(1, count)} 件`);
  else if (kind === 'pdf') parts.push(`PDF ${Math.max(1, count)} 件`);
  if (kind === 'table' && count > 0) parts.push(`表格 ${count} 行`);
  else if ((kind === 'list' || kind === 'cards') && count > 0) parts.push(`共 ${count} 项`);
  else if (kind === 'form' && count > 0) parts.push(`字段 ${count} 个`);
  else if ((kind === 'header' || kind === 'nav') && count > 0) parts.push(`链接 ${count} 个`);
  else if (kind === 'video') parts.push(`视频 ${Math.max(1, count)} 个`);
  else if (kind === 'audio') parts.push(`音频 ${Math.max(1, count)} 个`);
  else if (kind === 'embed') parts.push(`嵌入 ${Math.max(1, count)} 个`);
  return parts.length ? parts.join(' · ') : (it.kind_label || '内容');
}

/* 注入到被采集页面里执行的定位函数（必须自包含：不能引用 popup 作用域里的任何变量）。
   做三件事：① 找到页面里对应模块的元素；② 平滑滚动到它（屏幕中间）；
   ③ 在它外侧画一个 1 秒一闪的蓝色光圈 + 模块名标签，9 秒后自动消失。
   同一个选择器可能命中多个元素（例如很多段落都叫 .translated）：传入模块摘要 hint，
   在候选元素里挑文字 / 链接 / alt 与摘要对得上的那个；都对不上才退回第一个可见元素。 */
function gxLocateModule(sel, label, hint) {
  const CLS = 'gx-locate-on';
  const STY = 'gx-locate-style';
  try { document.querySelectorAll('.' + CLS).forEach(n => n.remove()); } catch (e) { /* 忽略 */ }
  const oldSty = document.getElementById(STY); if (oldSty) oldSty.remove();
  if (window.__gxLocTimer) { clearTimeout(window.__gxLocTimer); window.__gxLocTimer = 0; }
  let list = [];
  try { list = Array.prototype.slice.call(document.querySelectorAll(sel)); } catch (e) { list = []; }
  const visible = list.filter(n => { const r = n.getBoundingClientRect(); return r.width > 1 && r.height > 1; });
  const pool = (visible.length ? visible : list).slice(0, 80);
  if (!pool.length) return { ok: false, reason: 'not_found' };
  const norm = (s) => String(s == null ? '' : s).replace(/\s+/g, '').toLowerCase();
  const clean = String(hint || '').replace(/（[^）]*）/g, '').replace(/…+/g, '');
  const toks = clean.split(' · ').map(norm).filter(t => t.length >= 4).map(t => (t.length > 16 ? t.slice(0, 16) : t));
  let el = pool[0], best = -1;
  pool.forEach((n, i) => {
    let sc = i === 0 ? 1 : 0;
    if (toks.length) {
      const txt = norm(n.innerText || n.textContent || '');
      const href = norm((n.getAttribute && (n.getAttribute('href') || n.getAttribute('src'))) || '');
      const alt = norm((n.getAttribute && n.getAttribute('alt')) || '');
      toks.forEach(t => {
        if (txt && txt.indexOf(t) >= 0) sc += 4;
        if (href && (href.indexOf(t) >= 0 || (t.length >= 8 && href.indexOf(t.slice(-12)) >= 0))) sc += 3;
        if (alt && alt.length >= 3 && (alt.indexOf(t) >= 0 || t.indexOf(alt) >= 0)) sc += 3;
      });
    }
    if (sc > best) { best = sc; el = n; }
  });
  const pad = 8;
  const r = el.getBoundingClientRect();
  const box = document.createElement('div');
  box.className = CLS;
  box.setAttribute('data-label', label || '定位区域');
  box.style.left = Math.max(0, Math.round(r.left + window.scrollX - pad)) + 'px';
  box.style.top = Math.max(0, Math.round(r.top + window.scrollY - pad)) + 'px';
  box.style.width = Math.max(12, Math.round(r.width + pad * 2)) + 'px';
  box.style.height = Math.max(12, Math.round(r.height + pad * 2)) + 'px';
  const sty = document.createElement('style');
  sty.id = STY;
  sty.textContent =
    '.' + CLS + '{position:absolute!important;z-index:2147483645!important;pointer-events:none!important;box-sizing:border-box!important;' +
    'border:2px solid #2F7BFF!important;border-radius:12px!important;background:rgba(47,123,255,.06)!important;' +
    'animation:gxLocBlink 1s ease-in-out infinite!important}' +
    '.' + CLS + '::after{content:attr(data-label);position:absolute;left:-2px;top:-34px;max-width:360px;white-space:nowrap;overflow:hidden;' +
    'text-overflow:ellipsis;background:#2F7BFF;color:#fff;font:600 12px/1.4 "Microsoft YaHei UI","PingFang SC",sans-serif;' +
    'padding:5px 10px;border-radius:7px;box-shadow:0 6px 16px rgba(20,70,180,.3)}' +
    '@keyframes gxLocBlink{0%,100%{border-color:#2F7BFF;box-shadow:0 0 0 3px rgba(47,123,255,.22),0 0 10px 2px rgba(47,123,255,.35)}' +
    '50%{border-color:#7FB2FF;box-shadow:0 0 0 12px rgba(47,123,255,0),0 0 30px 12px rgba(47,123,255,.9)}}';
  document.documentElement.appendChild(sty);
  document.body.appendChild(box);
  try { el.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' }); } catch (e) { el.scrollIntoView(); }
  window.__gxLocTimer = setTimeout(() => { try { box.remove(); const s = document.getElementById(STY); if (s) s.remove(); } catch (e) { /* 忽略 */ } }, 9000);
  return { ok: true, w: Math.round(r.width), h: Math.round(r.height) };
}

/* 点模块行右侧「瞄准」小图标：让被采集标签页滚到对应位置并闪烁蓝框 */
async function locateOnPage(mid) {
  const it = itemsById()[mid];
  if (!it || !S.tab || typeof S.tab.id !== 'number') return;
  const msg = $('#modMsg');
  if (msg) { msg.textContent = ''; msg.style.color = ''; }
  if (!it.selector) {
    if (msg) { msg.style.color = '#8E5046'; msg.textContent = '这个模块没有可定位的选择器，无法在页面中定位'; }
    return;
  }
  const btn = $('#modList .v5loc-btn[data-loc="' + String(mid).replace(/"/g, '') + '"]');
  const row = btn && btn.closest ? btn.closest('.v5st-reg') : null;
  if (btn) btn.classList.add('is-on');
  if (row) row.classList.add('is-loc');
  setTimeout(() => { if (btn) btn.classList.remove('is-on'); if (row) row.classList.remove('is-loc'); }, 1600);
  try {
    const rs = await chrome.scripting.executeScript({ target: { tabId: S.tab.id }, func: gxLocateModule, args: [it.selector, it.title || '', it.summary || ''] });
    const out = rs && rs[0] && rs[0].result;
    if (out && out.ok === false && msg) {
      msg.style.color = '#8E5046';
      msg.textContent = '页面上没有找到这个区域（页面可能已刷新或结构变化），可刷新页面后重试';
    }
  } catch (e) {
    if (msg) { msg.style.color = '#8E5046'; msg.textContent = '无法在当前标签页定位（页面可能已关闭或不允许脚本访问）'; }
  }
}

async function gxApiOnce(path, opts) {
  const o = opts || {};
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), o.timeout || 30000);
  let res, data = {};
  try {
    res = await fetch(webBase() + '/api/v1/plugin' + path, {
      method: o.method || 'GET',
      headers: { 'Content-Type': 'application/json', 'X-Guixu-Token': S.token || '' },
      body: o.body !== undefined ? JSON.stringify(o.body) : undefined,
      signal: ctl.signal,
    });
  } catch (e) {
    clearTimeout(timer);
    const err = new Error(e && e.name === 'AbortError' ? '请求超时：本机归墟服务未响应' : '无法连接本机归墟服务');
    err.code = e && e.name === 'AbortError' ? 'timeout' : 'network';
    throw err;
  } finally { clearTimeout(timer); }
  try { data = await res.json(); } catch (e) { data = {}; }
  if (!res.ok) {
    const serverMsg = data.error && data.error.message;
    const portMsg = res.status === 404
      ? ('连接异常（HTTP 404）：' + webBase() + ' 不是归墟服务，或服务版本过旧。请关闭占用该端口的程序后重新启动归墟。')
      : ('请求失败（' + res.status + '）');
    const err = new Error(serverMsg || portMsg);
    err.code = (data.error && data.error.code) || (res.status === 404 && !serverMsg ? 'not_guixu' : undefined);
    err.status = res.status;
    throw err;
  }
  return data;
}

async function gxApi(path, opts) {
  const o = opts || {};
  const method = String(o.method || 'GET').toUpperCase();
  let data;
  try {
    data = await gxApiOnce(path, o);
    /* 首次由用户点“重试”恢复的操作：成功本身记为 retry_once（manual），供下次自动自愈。 */
    if (S.retryFaultId && path === S.retryFaultPath && method === S.retryFaultMethod) {
      const fid = S.retryFaultId;
      forgetFault();
      gxFaultResolve(fid, { result: 'ok', action: 'retry_once', automatic: false,
        steps: ['在插件弹窗点击「重试」后，同一请求恢复正常'],
        notes: '用户点击重试后同一请求成功，已登记为可复用经验' });
    }
    return data;
  } catch (e) {
    if (!gxFaultReportable(e)) throw e;
    let info = null;
    try { info = await gxFaultReport(e, path); } catch (_) { info = null; }
    const heal = info && info.auto_heal;
    /* 采集类 POST 非幂等：超时/失败后绝不自动重试，避免重复入库（由服务端同 URL 串行锁兜底） */
    const canHeal = !o.noRetry && !(method === 'POST' && /^\/capture/.test(path));
    if (info && info.record_id && heal && heal.available === true && heal.action === 'retry_once' && canHeal) {
      try {
        const retry = await gxApiOnce(path, o);
        S.autoHealed = { history_id: heal.history_id || '', at: Date.now() };
        gxFaultResolve(info.record_id, { result: 'ok', action: 'retry_once', automatic: true,
          steps: Array.isArray(heal.steps) ? heal.steps : [],
          notes: '弹窗按历史故障 ' + (heal.history_id || '') + ' 自动重试一次成功' });
        return retry;
      } catch (e2) {
        gxFaultResolve(info.record_id, { result: 'failed', action: 'retry_once', automatic: true,
          steps: Array.isArray(heal.steps) ? heal.steps : [],
          notes: '弹窗按历史经验自动重试一次后仍失败：' + errMsg(e2) });
        S.faultPending = true;
        try {
          e2.faultId = info.record_id; e2.faultPath = path; e2.faultMethod = method;
        } catch (_) { /* 忽略 */ }
        throw e2;
      }
    }
    if (info && info.record_id) {
      try { e.faultId = info.record_id; e.faultPath = path; e.faultMethod = method; }
      catch (_) { /* 忽略 */ }
    }
    S.faultPending = true;
    throw e;
  }
}

/* ---------------- 启动 / 配对 ---------------- */
async function boot() {
  render();
  const d = await storageGet(['gx_base_url', 'gx_token', 'gx_device', 'gx_device_name', 'gx_lib', 'gx_auto_learn']);
  S.baseUrl = String(d.gx_base_url || DEFAULT_BASE).replace(/\/+$/, '');
  S.token = d.gx_token || '';
  S.deviceId = d.gx_device || '';
  S.deviceName = d.gx_device_name || '';
  S.libId = d.gx_lib || '';
  S.autoLearn = d.gx_auto_learn !== false;
  await initFlow();
}

async function persistSession() {
  await storageSet({
    gx_base_url: S.baseUrl, gx_token: S.token, gx_device: S.deviceId,
    gx_device_name: S.deviceName, gx_lib: S.libId, gx_auto_learn: S.autoLearn !== false,
  });
}

async function initFlow() {
  if (!S.token) { S.view = 'pair'; render(); return; }
  // 先清掉旧状态：/status 是连接成功的唯一凭据，失败时不能继续显示“已连接”。
  S.status = null; S.view = 'loading'; S.loadingText = '正在连接本机归墟…'; S.err = null; render();
  try {
    const st = await gxApi('/status', { timeout: 8000 });
    if (!st || st.ok !== true || !st.server || st.server.name !== '归墟' || !Array.isArray(st.libraries)) {
      const wrong = new Error('连接异常：当前地址返回的不是归墟插件状态，服务可能过旧，或端口被其他程序占用。');
      wrong.code = 'not_guixu';
      throw wrong;
    }
    S.status = st;
    const libs = st.libraries || [];
    if (!S.libId || !libs.some(l => l.library_id === S.libId)) {
      S.libId = st.current_library_id || (libs[0] && libs[0].library_id) || '';
    }
    await checkCurrentPage();
  } catch (e) {
    if (e && (e.status === 401 || e.code === 'plugin_unauthorized')) {
      S.token = ''; S.deviceId = ''; forgetFault();
      await storageSet({ gx_token: '', gx_device: '' });
      S.view = 'pair'; S.pairNotice = '配对已失效（令牌被撤销或已清除），请重新配对。'; S.pairErr = '';
      setBadge('!', '#8E5046'); render(); return;
    }
    // /status 的 404 只可能是旧服务缺少插件路由或别的程序占了端口，统一给可恢复的地址提示。
    rememberFault(e);
    S.err = { code: (e && e.status === 404) ? 'not_guixu' : ((e && e.code) || 'error'), message: errMsg(e),
      faultId: (e && e.faultId) || '' };
    S.view = 'error'; setBadge('!', '#8E5046'); render();
  }
}

async function checkCurrentPage() {
  let tab = null;
  try {
    const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
    tab = tabs && tabs[0];
  } catch (e) { tab = null; }
  if (!tab || !tab.url) {
    S.err = { code: 'page_not_allowed', message: '无法读取当前标签页；请切到普通 http / https 网页再点图标。' };
    S.view = 'error'; render(); return;
  }
  S.tab = tab;
  S.pre = null; S.html = ''; S.dup = null;
  const url = tab.url;
  if (DOC_EXTS.has(urlExt(url))) { S.view = 'doc'; S.err = null; render(); return; }
  if (!/^https?:\/\//i.test(url)) {
    S.err = { code: 'page_not_allowed', message: '浏览器限制插件读取 chrome://、扩展商店、本地文件等页面。请切到普通 http / https 网页再点图标。' };
    S.view = 'error'; setBadge('!', '#8E5046'); render(); return;
  }
  S.view = 'loading'; S.loadingText = '正在读取当前页面已渲染内容并检查规则库…'; S.err = null; render();
  try {
    const r = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: () => (document.documentElement ? document.documentElement.outerHTML : ''),
    });
    const html = (r && r[0] && typeof r[0].result === 'string') ? r[0].result : '';
    if (!html) {
      S.err = { code: 'extract_failed', message: '当前页面没有可读取的 HTML 内容（可能尚未加载完成）' };
      S.view = 'error'; setBadge('!', '#8E5046'); render(); return;
    }
    S.html = html;
    await runPrecheck();
  } catch (e) {
    const msg = (e && e.message) || '';
    const denied = /cannot access|cannot be scripted|permission|manifest|chrome:\/\/|extensions gallery/i.test(msg);
    S.err = denied
      ? { code: 'page_not_allowed', message: '浏览器不允许读取此页面（受限页面或未授权）。请切到普通 http / https 网页再点图标。' }
      : { code: 'extract_failed', message: '读取当前页面失败：' + (msg || '未知错误') + '；可刷新页面后再试' };
    S.view = 'error'; setBadge('!', '#8E5046'); render();
  }
}

async function runPrecheck() {
  if (!S.tab || !S.html) { await checkCurrentPage(); return; }
  S.view = 'loading'; S.loadingText = '正在检查站点规则与可采集模块…'; S.err = null; render();
  try {
    const d = await gxApi('/precheck', {
      method: 'POST', timeout: 45000,
      body: { url: S.tab.url, html: S.html, library_id: S.libId || undefined },
    });
    S.pre = d; S.err = null;
    if (d.library && d.library.library_id) S.libId = d.library.library_id;
    const gates = d.gates || {};
    if (gates.library_sensitive || !gates.outbound_enabled) {
      S.view = 'gate'; setBadge('!', '#8E5046'); render(); return;
    }
    if (d.rule && d.rule.matched) {
      /* 命中规则也直接进「全部模块」清单：列出页面全部区域，采用 / 排除状态按规则预选好，仍可逐项调整 */
      S.mode = 'hit'; S.view = 'modules';
      S.selected = new Set(currentItems().filter(x => x.keep).map(x => x.id));
      S.ruleName = ((d.rule && d.rule.name) || (d.modules || {}).suggested_name || '');
      S.saveRule = false;
      setBadge('✓', '#7E6438'); render(); return;
    }
    S.mode = 'miss'; S.view = 'modules';
    S.selected = new Set(currentItems().filter(x => x.default_keep).map(x => x.id));
    S.ruleName = ((d.modules || {}).suggested_name) || '';
    S.saveRule = true;
    setBadge('＋', '#6F6E69'); render();
  } catch (e) {
    handleErr(e);
  }
}

async function recheckPage() {
  S.err = null;
  if (!S.token) { S.view = 'pair'; render(); return; }
  if (S.pendingKind === 'document' && S.tab && DOC_EXTS.has(urlExt(S.tab.url))) { await recheckDoc(); return; }
  await initFlow();
}

async function recheckDoc() {
  render();
  try {
    const st = await gxApi('/status', { timeout: 8000 });
    S.status = st;
    const libs = st.libraries || [];
    if (!S.libId || !libs.some(l => l.library_id === S.libId)) {
      S.libId = st.current_library_id || (libs[0] && libs[0].library_id) || '';
    }
    S.view = 'doc'; S.err = null; render();
  } catch (e) { handleErr(e); }
}

async function switchLib(id) {
  if (!id) return;
  S.libId = id;
  await storageSet({ gx_lib: S.libId });
  if (S.view === 'doc') { await recheckDoc(); return; }
  if (S.tab && S.html) { await runPrecheck(); return; }
  await initFlow();
}

async function pairGo() {
  const baseInp = $('#pairBase'), codeInp = $('#pairCode'), msg = $('#pairMsg'), btn = $('#pairGo');
  const base = ((baseInp && baseInp.value) || '').trim().replace(/\/+$/, '');
  const code = ((codeInp && codeInp.value) || '').replace(/\D/g, '');
  S.pairCode = code;
  const fail = (t) => { if (msg) { msg.className = 'msg err'; msg.textContent = t; } };
  if (!/^https?:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/i.test(base)) { fail('服务地址请使用本机地址，如 http://127.0.0.1:8765（不支持其它主机）'); return; }
  if (!/^\d{6}$/.test(code)) { fail('请输入 6 位数字配对码（在归墟「设置 → 浏览器插件」里生成）'); if (codeInp) codeInp.focus(); return; }
  S.baseUrl = base;
  if (btn) { btn.disabled = true; btn.textContent = '正在配对…'; }
  if (msg) { msg.className = 'msg'; msg.textContent = '正在连接本机归墟并配对…'; }
  try {
    const d = await gxApi('/pair', { method: 'POST', timeout: 15000, body: { code, device_name: deviceLabel() } });
    S.token = d.token || '';
    S.deviceId = (d.device && d.device.device_id) || '';
    S.deviceName = (d.device && d.device.name) || deviceLabel();
    S.status = d;
    S.libId = d.current_library_id || ((d.libraries || [])[0] || {}).library_id || '';
    S.pairErr = ''; S.pairNotice = ''; S.pairCode = '';
    await persistSession();
    await initFlow();
  } catch (e) {
    S.pairErr = errMsg(e);
    S.pairCode = code;
    render();
  }
}

/* ---------------- 异常处理 ---------------- */
function handleErr(e, payload) {
  if (e && (e.status === 401 || e.code === 'plugin_unauthorized')) {
    S.token = ''; S.deviceId = ''; forgetFault();
    storageSet({ gx_token: '', gx_device: '' });
    S.view = 'pair'; S.pairNotice = '配对已失效（令牌被撤销或已清除），请重新配对。'; S.pairErr = '';
    setBadge('!', '#8E5046'); render(); return;
  }
  rememberFault(e);
  let msg = errMsg(e);
  if (e && e.code === 'timeout' && S.view === 'progress') {
    msg = '等待超时（已停止等待，防止卡死）：本机归墟可能仍在下载图片并写入，请稍后到归墟确认是否已入库，不要连续重复点击。';
  }
  S.err = { code: (e && e.code) || 'error', message: msg, faultId: (e && e.faultId) || '' };
  S.view = 'error';
  setBadge('!', '#8E5046');
  render();
}

/* ---------------- 采集 ---------------- */
function enterModules(mode) {
  const items = currentItems();
  S.mode = mode; S.view = 'modules';
  if (mode === 'miss') {
    S.selected = new Set(items.filter(x => x.default_keep).map(x => x.id));
    S.ruleName = ((S.pre && S.pre.modules && S.pre.modules.suggested_name) || '');
    S.saveRule = true;
  } else if (mode === 'hit') {
    S.selected = new Set(items.filter(x => x.keep).map(x => x.id));
    S.ruleName = ((S.pre && S.pre.rule && S.pre.rule.name) || (S.pre && S.pre.modules && S.pre.modules.suggested_name) || '');
    S.saveRule = false;
  } else {
    S.selected = new Set(items.filter(x => x.keep).map(x => x.id));
    if (mode === 'edit') {
      S.ruleName = ((S.pre && S.pre.rule && S.pre.rule.name) || (S.pre && S.pre.modules && S.pre.modules.suggested_name) || '');
      S.saveRule = true;
    } else {
      S.saveRule = false;
    }
  }
  render();
}

function defaultSet() {
  const items = currentItems();
  if (S.mode === 'miss') return new Set(items.filter(x => x.default_keep).map(x => x.id));
  return new Set(items.filter(x => x.keep).map(x => x.id));
}

function submitModules() {
  const msg = $('#modMsg');
  const items = currentItems();
  const ids = items.filter(x => S.selected.has(x.id)).map(x => x.id);
  if (!ids.length) {
    if (msg) msg.textContent = '请至少勾选一个页面模块再抓取（可点「恢复默认」快速还原默认勾选）';
    return;
  }
  const saveRule = S.mode === 'miss' ? !!S.saveRule : (S.mode === 'edit' ? true : (S.mode === 'hit' ? !!S.saveRule : false));
  const payload = {
    url: S.tab.url, html: S.html, library_id: S.libId || undefined,
    module_ids: ids, save_rule: saveRule, on_duplicate: 'skip',
  };
  if (S.mode !== 'adjust') payload.rule_name = (S.ruleName || '').trim() || undefined;
  startCapture(payload);
}

async function startCapture(payload) {
  if (S.captureBusy) return;
  S.captureBusy = true;
  if (['hit', 'modules', 'gate', 'doc'].includes(S.view)) S.lastFlowView = S.view;
  S.pendingPayload = payload; S.pendingKind = 'page';
  S.progStep = 0; S.progStartAt = Date.now(); S.view = 'progress'; S.err = null; render();
  const t0 = Date.now();
  const timer = setInterval(() => {
    if (S.view !== 'progress') return;
    S.progStep = Math.min(3, (S.progStep || 0) + 1);
    const box = $('#progSteps'); if (box) box.innerHTML = progressStepsHtml();
    const hint = $('#progHint'); if (hint) hint.textContent = progressHintText(Date.now() - t0);
  }, 650);
  try {
    const d = await gxApi('/capture', { method: 'POST', timeout: 120000, body: payload, noRetry: true });
    if (d.status === 'skipped') { S.dup = d; S.dupElapsed = Date.now() - t0; S.view = 'duplicate'; render(); return; }
    finishCapture(d, Date.now() - t0);
  } catch (e) {
    handleErr(e, payload);
  } finally {
    clearInterval(timer);
    S.captureBusy = false;
  }
}

async function startDocCapture(onDup) {
  if (S.captureBusy) return;
  S.captureBusy = true;
  if (['hit', 'modules', 'gate', 'doc'].includes(S.view)) S.lastFlowView = S.view;
  S.pendingPayload = { url: S.tab.url, library_id: S.libId || undefined, on_duplicate: onDup || 'skip' };
  S.pendingKind = 'document';
  S.progStep = 0; S.progStartAt = Date.now(); S.view = 'progress'; S.err = null; render();
  const t0 = Date.now();
  const timer = setInterval(() => {
    if (S.view !== 'progress') return;
    S.progStep = Math.min(2, (S.progStep || 0) + 1);
    const box = $('#progSteps'); if (box) box.innerHTML = progressStepsHtml();
    const hint = $('#progHint'); if (hint) hint.textContent = progressHintText(Date.now() - t0);
  }, 900);
  try {
    const d = await gxApi('/capture-document', { method: 'POST', timeout: 120000, body: S.pendingPayload, noRetry: true });
    if (d.status === 'skipped') { S.dup = d; S.dupElapsed = Date.now() - t0; S.view = 'duplicate'; render(); return; }
    finishCapture(d, Date.now() - t0);
  } catch (e) {
    handleErr(e, S.pendingPayload);
  } finally {
    clearInterval(timer);
    S.captureBusy = false;
  }
}

function finishCapture(d, ms) {
  S.result = d; S.elapsedMs = ms; S.view = 'done'; S.err = null;
  if (S.status && d.rule && typeof d.rule.rules_count === 'number') S.status.rules_count = d.rule.rules_count;
  if (d.item && d.item.library_id) S.libId = d.item.library_id;
  setBadge('✓', '#7E6438');
  render();
}

/* ---------------- 渲染：外框与页脚 ---------------- */
function hasUnresolvedFaults() {
  const n = Number((S.status && S.status.faults && S.status.faults.unresolved) || 0) || 0;
  return n > 0 || S.faultPending === true;
}

function faultTopWarningHtml() {
  if (!hasUnresolvedFaults()) return '';
  return `<div class="pop-faultwarn" id="faultTopWarn" role="alert">
    <span class="pop-faultwarn-ic" aria-hidden="true">!</span>
    <span class="pop-faultwarn-tx"><b>有插件故障尚未解决</b><span>请查看故障详情并登记解决方法</span></span>
    <button class="pop-faultwarn-btn" id="btnFaultsTop" type="button" title="打开归墟的故障处理面板">查看处理</button>
  </div>`;
}

function headerHtml() {
  const libs = (S.status && S.status.libraries) || [];
  const cur = libs.find(l => l.library_id === S.libId) || libs.find(l => l.current) || null;
  let right = '<span class="muted-hdr">未连接</span>';
  if (S.token && S.status && libs.length) {
    right = `<select id="libSel" class="lib-sel" title="写入哪个知识库">${libs.map(l =>
      `<option value="${esc(l.library_id)}" ${l.library_id === (cur && cur.library_id) ? 'selected' : ''}>${esc(l.name)}${l.mode === 'sensitive' ? '（敏感）' : ''}</option>`).join('')}</select>`;
  } else if (S.token && S.status) {
    right = '<span class="muted-hdr">已连接</span>';
  } else if (S.token && (S.view === 'loading' || S.view === 'boot')) {
    right = '<span class="muted-hdr">连接中…</span>';
  }
  const faultMark = hasUnresolvedFaults()
    ? '<span class="brand-fault-bang" id="brandFaultBang" role="img" aria-label="存在未解决的插件故障" title="存在未解决的插件故障">!</span>'
    : '';
  return `<div class="pop-bar"><span class="brand-wrap"><span class="brandsq">归</span>${faultMark}</span><span class="pop-title">归墟 · 网页采集</span><span class="sp"></span>${right}<button class="pop-x" id="btnClose" title="关闭" type="button">×</button></div>`;
}
function footerHtml() {
  if (!S.token || !S.status) return '';
  const v = (S.status.server && S.status.server.version) || '';
  const n = (typeof S.status.rules_count === 'number') ? S.status.rules_count : 0;
  const fu = Math.max(0, Number((S.status.faults && S.status.faults.unresolved) || 0) || 0);
  return `<div class="pop-footer">
    <div class="pf-left">
      <button class="linkbtn" id="btnRules" type="button">站点规则（${n} 条）· 管理</button>
      ${fu ? `<button class="linkbtn fault-link" id="btnFaults" type="button" title="查看并登记未解决的插件故障">未解决故障（${fu}）</button>` : ''}
    </div>
    <label class="al-toggle" title="默认开启：打开网页后在后台自动分析结构并保存规则；只学习页面结构，不抓图、不入库。关闭后仍可点图标手动预检和采集。">
      <input type="checkbox" id="autoLearnToggle" ${S.autoLearn !== false ? 'checked' : ''} aria-label="打开网页自动学习结构">
      <span class="al-track" aria-hidden="true"></span><span>自动学习</span>
    </label>
    <span class="muted pf-vers">本机服务 v${esc(v)}</span>
  </div>`;
}

function render() {
  const app = $('#app');
  if (!app) return;
  let body = '';
  switch (S.view) {
    case 'loading': case 'boot': body = loadingHtml(S.loadingText); break;
    case 'pair': body = pairHtml(); break;
    case 'gate': body = gateHtml(); break;
    case 'hit': body = hitHtml(); break;
    case 'modules': body = modulesHtml(); break;
    case 'progress': body = progressHtml(); break;
    case 'done': body = doneHtml(); break;
    case 'rulesaved': body = ruleSavedHtml(); break;
    case 'duplicate': body = duplicateHtml(); break;
    case 'error': body = errorHtml(); break;
    case 'rules': body = rulesHtml(); break;
    case 'doc': body = docHtml(); break;
    default: body = loadingHtml('正在加载…');
  }
  const heal = (S.autoHealed && !['loading', 'boot', 'error', 'pair'].includes(S.view))
    ? `<div class="banner gx-heal-note" role="status">已按历史故障经验自动重试一次并恢复${S.autoHealed.history_id ? ' · ' + esc(S.autoHealed.history_id) : ''}</div>`
    : '';
  app.innerHTML = headerHtml() + faultTopWarningHtml() + `<div class="pop-body" id="body">${heal}${body}</div>` + footerHtml();
  bindCommon();
  bindView();
}

function loadingHtml(text) {
  return `<div class="loading-box"><div class="spin"></div><div>${esc(text || '正在加载…')}</div></div>`;
}

/* ---------------- 配对视图 ---------------- */
function pairHtml() {
  return `<div class="ph4">连接本机归墟</div>
    <p class="pp">把插件和你电脑上的归墟连起来。只在本机通信（127.0.0.1），内容不会传到任何外部服务器。</p>
    ${S.pairNotice ? `<div class="banner warn">${esc(S.pairNotice)}</div>` : ''}
    <div class="field"><div class="lab"><span>服务地址</span><span>默认即可</span></div>
      <input class="inp" id="pairBase" value="${esc(S.baseUrl)}" spellcheck="false" autocomplete="off"></div>
    <div class="field"><div class="lab"><span>配对码（6 位数字）</span><button class="link" id="pairWhere" type="button">在哪找？</button></div>
      <input class="code-inp" id="pairCode" inputmode="numeric" maxlength="6" placeholder="6 位数字" value="${esc(S.pairCode || '')}" autocomplete="off"></div>
    <button class="btn primary block" id="pairGo" type="button">连接并配对</button>
    <div class="msg ${S.pairErr ? 'err' : ''}" id="pairMsg">${esc(S.pairErr || '')}</div>
    <div class="steps3">
      <div><b>1</b><span>打开归墟网页端，点右上角「设置」</span></div>
      <div><b>2</b><span>找到「浏览器插件」→ 点「生成配对码」</span></div>
      <div><b>3</b><span>5 分钟内把 6 位数字填到上面，配对成功即长期有效</span></div>
    </div>
    <div class="hint" style="margin-top:10px">● 无需账号 · 令牌只存在浏览器本机 · 可在归墟设置里随时撤销</div>`;
}
function bindPair() {
  const pw = $('#pairWhere');
  if (pw) pw.onclick = () => openTab(webBase() + '/?settings=1');
  const go = $('#pairGo');
  if (go) go.onclick = () => pairGo();
  const codeInp = $('#pairCode');
  if (codeInp) {
    codeInp.oninput = () => { codeInp.value = codeInp.value.replace(/\D/g, '').slice(0, 6); };
    codeInp.onkeydown = (e) => { if (e.key === 'Enter') pairGo(); };
    try { codeInp.focus(); } catch (e) { /* 忽略 */ }
  }
  const baseInp = $('#pairBase');
  if (baseInp) baseInp.onkeydown = (e) => { if (e.key === 'Enter' && codeInp) codeInp.focus(); };
}

/* ---------------- 闸门视图 ---------------- */
function gateHtml() {
  const g = (S.pre && S.pre.gates) || {};
  const lib = (S.pre && S.pre.library) || {};
  if (g.library_sensitive) {
    const generals = ((S.status && S.status.libraries) || []).filter(l => l.mode !== 'sensitive');
    return `<div class="alert-card warn"><div class="al-t"><span class="al-ic">!</span>敏感库禁止出网采集</div>
      <div class="al-m">当前知识库「${esc(lib.name || '')}」是敏感库，不能采集外部网页。<br><span class="muted">请切到通用库再试，或把正文复制后用归墟的「文本入库」。</span></div>
      ${generals.length
        ? `<div class="al-a">${generals.map(l => `<button class="btn sm" type="button" data-uselib="${esc(l.library_id)}">使用「${esc(l.name)}」</button>`).join('')}</div>`
        : `<div class="al-a"><button class="btn sm" type="button" data-act="open-web">打开归墟网页端</button></div>`}
      <div class="al-a"><button class="link" type="button" data-act="recheck">重新检查</button><button class="link muted-link" type="button" data-act="close">暂不采集</button></div>
    </div>`;
  }
  return `<div class="alert-card warn"><div class="al-t"><span class="al-ic">!</span>出站网络请求总开关未开启</div>
    <div class="al-m">采集需要先打开总开关；<b>插件不会自动开启</b>。<br><span class="muted">请到归墟「设置」中开启，然后回来点「重新检查」。</span></div>
    <div class="al-a"><button class="btn sm primary" type="button" data-act="open-settings">去归墟设置开启</button><button class="btn sm" type="button" data-act="recheck">重新检查</button><button class="link muted-link" type="button" data-act="close">暂不采集</button></div>
  </div>`;
}
function bindGate() {
  $$('[data-uselib]').forEach(b => { b.onclick = () => switchLib(b.dataset.uselib); });
  $$('[data-act]').forEach(b => {
    const a = b.dataset.act;
    if (a === 'open-settings') b.onclick = () => openTab(webBase() + '/?settings=1');
    else if (a === 'open-web') b.onclick = () => openTab(webBase() + '/');
    else if (a === 'recheck') b.onclick = () => recheckPage();
    else if (a === 'close') b.onclick = () => closeWin();
  });
}

/* ---------------- 命中规则视图 ---------------- */
function hitHtml() {
  const p = (S.pre && S.pre.page) || {};
  const r = (S.pre && S.pre.rule) || {};
  const items = currentItems();
  const kept = items.filter(x => x.keep);
  const total = (S.pre.modules && S.pre.modules.total) || items.length;
  const chips = kept.slice(0, 5).map(x => `<span class="chip ${x.attachment ? 'att' : ''}">${esc(chipLabel(x))}</span>`).join('');
  const more = kept.length > 5 ? `<span class="chip">+${kept.length - 5}</span>` : '';
  const meta = `结构指纹 ${esc(p.structure_key || '—')} · 采用 ${kept.length} / 排除 ${Math.max(0, total - kept.length)} · 用过 ${r.used_count || 0} 次`;
  const dup = (S.pre.duplicate && S.pre.duplicate.exists)
    ? `<div class="banner info">该链接已在知识库中：${esc((S.pre.duplicate.items[0] || {}).title || '')}${S.pre.duplicate.items.length > 1 ? ' 等 ' + S.pre.duplicate.items.length + ' 条' : ''}；点采集时仍会询问是否新建。</div>` : '';
  return `<div class="pagecard"><div class="fav">${esc(((p.site_label || p.host || '网') + '').slice(0, 1))}</div>
      <div class="pg-main"><div class="pg-t">${esc(p.title || '未命名页面')}</div><div class="pg-u">${esc(shortUrl(p.url || ''))}</div></div>
      <span class="pill ok">已命中</span></div>
    <div class="rulebox">
      <div class="rh">✓ 已命中站点规则</div>
      <div class="rname">${esc(r.name || '')}</div>
      <div class="rmeta">${meta}</div>
      <div class="keptchips">${chips}${more}</div>
      <div class="ract">
        <button class="link" type="button" data-act="edit-rule">修改规则</button>
        <button class="link" type="button" data-act="adjust">查看全部模块</button>
        <button class="link muted-link" type="button" data-act="rules">规则列表</button>
      </div>
    </div>
    <button class="btn primary block" id="goRule" type="button">按规则采集入库</button>
    <div class="row-between"><button class="link" type="button" data-act="adjust">调整本次勾选（不改规则）</button><span class="dot-ok"><i></i>出站已开启</span></div>
    ${dup}
    <div class="hint" style="margin-top:10px">采集时不会再次访问网站（直接用当前页已渲染内容）；图片本地化与内嵌附件下载受出站总开关约束。</div>`;
}
function bindHit() {
  const keptIds = currentItems().filter(x => x.keep).map(x => x.id);
  const go = $('#goRule');
  if (go) go.onclick = () => {
    if (!keptIds.length) { enterModules('adjust'); return; }
    S.selected = new Set(keptIds);
    startCapture({ url: S.tab.url, html: S.html, library_id: S.libId || undefined, module_ids: keptIds, save_rule: false, on_duplicate: 'skip' });
  };
  $$('[data-act]').forEach(b => {
    const a = b.dataset.act;
    if (a === 'edit-rule') b.onclick = () => enterModules('edit');
    else if (a === 'adjust') b.onclick = () => enterModules('adjust');
    else if (a === 'rules') b.onclick = () => openRules(false);
  });
}

/* ---------------- 模块勾选视图（未命中 / 调整 / 修改规则） ---------------- */
function modulesHtml() {
  const items = currentItems();
  const n = items.length;
  const keptN = items.filter(x => S.selected.has(x.id)).length;
  const ruleName = (S.pre && S.pre.rule && S.pre.rule.name) || '';
  const pageStruct = (S.pre && S.pre.page && S.pre.page.structure_key) || '';
  const ruleUsed = (S.pre && S.pre.rule && S.pre.rule.used_count) || 0;
  const meta = {
    hit: { head: '已命中站点规则', pill: '按规则预选', sub: `已命中「${ruleName}」（结构指纹 ${pageStruct || '—'} · 用过 ${ruleUsed} 次）：页面全部 ${n} 个模块都列在下方，采用 / 排除状态已按规则选好，可逐项调整；不勾选「同时更新规则」时，本次调整只影响这一次采集。` },
    miss: { head: '检测到新页面结构', pill: '未命中规则', sub: '没找到该页面的采集规则（新站点或新模板）· 请确认要入库的模块' },
    adjust: { head: '调整本次勾选', pill: '不改规则', sub: '只对这一次采集生效，不会修改站点规则；点「取消」返回规则卡' },
    edit: { head: '修改站点规则', pill: '覆盖原规则', sub: `保存时会更新原规则「${((S.pre.rule || {}).name || '')}」（同站点 + 同结构指纹只保留一条）` },
  }[S.mode] || { head: '勾选要入库的模块', pill: '', sub: '' };
  const rowsHtml = items.map(it => {
    const on = S.selected.has(it.id);
    const att = it.attachment;
    const tag = att ? `<span class="m-tag">内嵌 ${esc(att.label || '附件')}</span>` : '';
    /* v0.13.6：标题下方小字改为「内容统计」（图 N 张 · 文字 N 字 · PDF N 件…）；原始摘要保留在悬停提示里 */
    const stats = itemStats(it);
    const sum = (it.summary || it.reason || '') + (it.default_keep ? '' : ' · 默认排除');
    return `<div class="v5st-reg ${on ? 'is-use' : 'is-drop'}" data-mid="${esc(it.id)}" data-keep="${on ? '1' : '0'}" title="点击卡片或左侧按钮：在「采用」与「排除」之间切换">
      <button type="button" class="v5reg-tog ${on ? 'is-use' : ''}" data-mid="${esc(it.id)}" aria-pressed="${on ? 'true' : 'false'}" title="${on ? '当前：采用（点击改为排除）' : '当前：排除（点击改为采用）'}">${on ? '采用' : '排除'}</button>
      <div class="v5st-reg-tx"><b>${esc(it.title)}${tag}</b><span class="v5st-stats" title="${esc(sum || stats)}">${esc(stats)}</span></div>
      <code title="页面内定位选择器 · ${esc(it.kind_label || it.kind || '')}">${esc(it.selector || '')}</code>
      <button type="button" class="v5loc-btn" data-loc="${esc(it.id)}" title="在页面中定位：页面自动滚到这个区域，并用闪烁的蓝框标出" aria-label="在页面中定位这个模块"><svg viewBox="0 0 16 16" width="13" height="13" aria-hidden="true"><circle cx="8" cy="8" r="4" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M8 1.2v2.6M8 12.2v2.6M1.2 8h2.6M12.2 8h2.6" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><circle cx="8" cy="8" r="1" fill="currentColor"/></svg></button>
    </div>`;
  }).join('');
  const nameField = (S.mode === 'adjust' || S.mode === 'hit') ? '' : `<div class="field"><div class="lab"><span>规则名称</span><span>自动命名，可修改</span></div>
      <input class="inp" id="ruleNameIn" maxlength="80" value="${esc(S.ruleName || '')}" placeholder="如 站点名-图文正文提取" autocomplete="off"></div>`;
  const saveRow = S.mode === 'miss'
    ? `<label class="savechk"><input type="checkbox" id="saveRule" ${S.saveRule ? 'checked' : ''}><span><b>同时保存为站点规则</b><span class="sc-d">下次遇到相同结构的页面，点图标即可一键采集</span></span></label>`
    : (S.mode === 'edit'
      ? `<label class="savechk"><input type="checkbox" checked disabled><span><b>保存为站点规则（覆盖原规则）</b><span class="sc-d">同站点 + 同结构指纹只保留一条，本次勾选会写回规则库</span></span></label>`
      : (S.mode === 'hit'
        ? `<label class="savechk"><input type="checkbox" id="saveRule" ${S.saveRule ? 'checked' : ''}><span><b>同时更新站点规则「${esc(ruleName)}」（覆盖原规则）</b><span class="sc-d">不勾选则只按本次勾选采集，规则库保持不变；勾选后本次采用 / 排除会写回规则</span></span></label>`
        : ''));
  /* v0.13.5：未命中规则时，底部原「二合一长按钮」按用户批注拆成两个功能按钮：
     左「保存规则」= 只把当前勾选存为站点规则（不抓取、不入库）；右「抓取入库」= 按当前勾选采集入库
     （勾选了「同时保存为站点规则」时一并保存规则；取消勾选 → 按钮变为「仅本次抓取（不存规则）」） */
  const isMiss = S.mode === 'miss';
  const primaryText = isMiss
    ? (S.saveRule ? '抓取入库' : '仅本次抓取（不存规则）')
    : (S.mode === 'edit' ? '✓ 更新规则并采集'
      : (S.mode === 'hit' ? (S.saveRule ? '✓ 更新规则并采集' : '按本次勾选采集') : '按本次勾选采集'));
  const missFootNote = () => (S.saveRule
    ? '「保存规则」只存规则、不抓取不入库；「抓取入库」按当前勾选采集入库，并同时保存站点规则。'
    : '「保存规则」只存规则、不抓取不入库；「抓取入库」已变为「仅本次抓取（不存规则）」：只采集入库，不改规则库。');
  const footNote = isMiss ? `<div class="hint" id="modFootNote" style="margin-top:8px">${missFootNote()}</div>`
    : (S.mode === 'hit' ? `<div class="hint" style="margin-top:8px">不勾选「同时更新站点规则」→ 只按本次勾选采集，不改规则库</div>` : '');
  return `<div class="mod-head"><h4>${esc(meta.head)}</h4><span class="pill ${S.mode === 'miss' ? '' : 'warn'}">${esc(meta.pill)}</span></div>
    <p class="sub2">${esc(meta.sub)}</p>
    <div class="v5st-callout"><span>已对这个页面做<b>结构分析</b>：页面全部 <b>${n}</b> 个区域都列在下方（含导航 / 栏目 / 广告 / 互动回复等），其中 <b id="mUseN">${keptN}</b> 个当前采用、<b id="mDropN">${n - keptN}</b> 个当前排除。点卡片或「采用 / 排除」按钮即可切换，录入规则后同结构页面会自动套用。</span></div>
    <div class="v5st-head"><b>结构分析结果 · 点击卡片或按钮切换采用 / 排除</b>
      <div class="v5st-counts"><span class="is-use">采用 <b id="mKeepN">${keptN}</b></span><span class="is-drop">排除 <b id="mExclN">${n - keptN}</b></span></div>
    </div>
    <div class="v5st-acts"><button class="link" type="button" data-act="all">全选</button><button class="link" type="button" data-act="reset">恢复默认</button></div>
    <div class="v5st-regs mod-list" id="modList">${rowsHtml || `<div class="empty-note">未识别到可勾选的模块</div>`}</div>
    ${nameField}${saveRow}
    <div class="msg err" id="modMsg"></div>
    <div class="pop-foot" style="margin:12px 0 0;padding:10px 0 0;background:transparent">
      <button class="btn ghost" type="button" data-act="cancel">取消</button>
      ${isMiss ? '<button class="btn" type="button" id="modSaveRule" title="只保存站点规则，不抓取也不入库">保存规则</button>' : ''}
      <button class="btn primary" type="button" id="modGo" style="flex:1">${primaryText}</button>
    </div>
    ${footNote}`;
}
function syncModulesDom() {
  const items = currentItems();
  const k = items.filter(x => S.selected.has(x.id)).length;
  const a = $('#mKeepN'); if (a) a.textContent = k;
  const b = $('#mExclN'); if (b) b.textContent = items.length - k;
  const cu = $('#mUseN'); if (cu) cu.textContent = k;
  const cd = $('#mDropN'); if (cd) cd.textContent = items.length - k;
  $$('#modList .v5st-reg').forEach(row => {
    const on = S.selected.has(row.getAttribute('data-mid'));
    row.classList.toggle('is-use', on);
    row.classList.toggle('is-drop', !on);
    row.setAttribute('data-keep', on ? '1' : '0');
    const btn = row.querySelector('.v5reg-tog');
    if (btn) {
      btn.classList.toggle('is-use', on);
      btn.textContent = on ? '采用' : '排除';
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
      btn.title = on ? '当前：采用（点击改为排除）' : '当前：排除（点击改为采用）';
    }
  });
  const go = $('#modGo');
  if (go) {
    if (S.mode === 'miss') go.textContent = S.saveRule ? '抓取入库' : '仅本次抓取（不存规则）';
    else if (S.mode === 'edit') go.textContent = '✓ 更新规则并采集';
    else if (S.mode === 'hit') go.textContent = S.saveRule ? '✓ 更新规则并采集' : '按本次勾选采集';
    else go.textContent = '按本次勾选采集';
  }
  const fn = $('#modFootNote');
  if (fn && S.mode === 'miss') fn.textContent = S.saveRule
    ? '「保存规则」只存规则、不抓取不入库；「抓取入库」按当前勾选采集入库，并同时保存站点规则。'
    : '「保存规则」只存规则、不抓取不入库；「抓取入库」已变为「仅本次抓取（不存规则）」：只采集入库，不改规则库。';
}
function applySelection(set) {
  S.selected = new Set(set);
  syncModulesDom();
}
function bindModules() {
  const list = $('#modList');
  if (list) list.onclick = (ev) => {
    const t = ev.target;
    /* v0.13.6：点模块行右侧「瞄准」小图标 = 在页面上定位这个区域（不切换采用 / 排除） */
    const locBtn = (t && t.closest) ? t.closest('.v5loc-btn') : null;
    if (locBtn && list.contains(locBtn)) {
      ev.stopPropagation();
      locateOnPage(locBtn.getAttribute('data-loc'));
      return;
    }
    const btn = t && t.closest ? t.closest('.v5reg-tog') : null;
    const row = (!btn && t && t.closest) ? t.closest('.v5st-reg') : null;
    const hit = btn || row;
    if (!hit || !list.contains(hit)) return;
    if (!btn && t.closest && t.closest('code')) return; /* 点选择器代码不切换，方便复制 */
    const mid = hit.getAttribute('data-mid');
    if (!mid) return;
    if (S.selected.has(mid)) S.selected.delete(mid); else S.selected.add(mid);
    const msg = $('#modMsg'); if (msg) msg.textContent = '';
    syncModulesDom();
  };
  const nameInp = $('#ruleNameIn');
  if (nameInp) nameInp.oninput = () => { S.ruleName = nameInp.value; };
  const saveCb = $('#saveRule');
  if (saveCb) saveCb.onchange = () => { S.saveRule = !!saveCb.checked; syncModulesDom(); };
  $$('[data-act]').forEach(b => {
    const a = b.dataset.act;
    if (a === 'all') b.onclick = () => applySelection(currentItems().map(x => x.id));
    else if (a === 'reset') b.onclick = () => applySelection(defaultSet());
    else if (a === 'cancel') b.onclick = () => {
      if (S.mode === 'miss' || S.mode === 'hit') closeWin();
      else { S.view = 'hit'; render(); }
    };
  });
  const go = $('#modGo');
  if (go) go.onclick = () => submitModules();
  const saveRuleBtn = $('#modSaveRule');
  if (saveRuleBtn) saveRuleBtn.onclick = () => saveRuleOnly();
  syncModulesDom();
}

/* v0.13.5：「保存规则」按钮 —— 只把当前勾选存成站点规则（POST /plugin/rules），不抓取、不建条目 */
async function saveRuleOnly() {
  const msg = $('#modMsg');
  if (msg) msg.textContent = '';
  const items = currentItems();
  const ids = items.filter(x => S.selected.has(x.id)).map(x => x.id);
  if (!ids.length) {
    if (msg) msg.textContent = '请至少勾选一个页面模块再保存规则（可点「恢复默认」快速还原默认勾选）';
    return;
  }
  const btn = $('#modSaveRule');
  const old = btn ? btn.textContent : '';
  if (btn) { btn.disabled = true; btn.textContent = '保存中…'; }
  try {
    const d = await gxApi('/rules', { method: 'POST', body: {
      url: S.tab.url, html: S.html, module_ids: ids, rule_name: (S.ruleName || '').trim() || undefined,
    } });
    if (S.status && typeof d.rules_count === 'number') S.status.rules_count = d.rules_count;
    S.ruleSaved = d; S.err = null; S.view = 'rulesaved'; render();
  } catch (e) {
    if (btn) { btn.disabled = false; btn.textContent = old; }
    if (msg) msg.textContent = errMsg(e);
  }
}

function ruleSavedHtml() {
  const d = S.ruleSaved || {};
  const r = d.rule || d.saved_rule || {};
  const n = (typeof d.rules_count === 'number') ? d.rules_count : ((S.status && S.status.rules_count) || 0);
  const sel = (typeof d.selected_count === 'number') ? d.selected_count : (r.adopted_count || 0);
  const exc = (typeof d.excluded_count === 'number') ? d.excluded_count : (r.excluded_count || 0);
  return `<div class="done-wrap"><div class="bigok">✓</div><div class="done-t">站点规则已保存</div>
      <div class="done-title">「${esc(r.name || '')}」<span class="muted">· ${esc(r.site || '')}</span></div>
      <div class="done-chips"><span class="chip">采用 ${esc(sel)} 个</span><span class="chip">排除 ${esc(exc)} 个</span><span class="chip">规则库共 ${esc(n)} 条</span>${d.replaced ? '<span class="chip">已覆盖原规则</span>' : ''}</div>
      <div class="ruleok">✓ 下次遇到相同结构的页面，点插件图标即可一键采集</div>
      <div class="ma"><button class="btn primary" type="button" id="btnRuleCapture">抓取入库</button><button class="btn" type="button" id="btnRuleDone">完成</button></div>
      <div class="auto-note">本次只保存了规则，还没有入库：点「抓取入库」按当前勾选采集，或点「完成」关闭</div>
    </div>
    <div class="foot-note" style="margin:10px -14px -14px;border-radius:0 0 8px 8px"><span>规则只存在本机规则库 · 已写入软件日志</span></div>`;
}
function bindRuleSaved() {
  const cap = $('#btnRuleCapture');
  if (cap) cap.onclick = () => {
    const items = currentItems();
    const ids = items.filter(x => S.selected.has(x.id)).map(x => x.id);
    if (!ids.length) return;
    /* 规则已在库里：这里只按当前勾选采集入库（save_rule:false，不再重复写规则） */
    startCapture({ url: S.tab.url, html: S.html, library_id: S.libId || undefined, module_ids: ids,
      save_rule: false, on_duplicate: 'skip' });
  };
  const done = $('#btnRuleDone');
  if (done) done.onclick = () => closeWin();
}

/* ---------------- 进度 / 回执 / 重复 ---------------- */
function progressStepsHtml() {
  const doc = S.pendingKind === 'document';
  const step = S.progStep || 0;
  const lib = currentLib();
  const libTxt = lib ? '知识库 · ' + lib.name : '当前知识库';
  const steps = doc ? [
    ['连接目标文档', '由本机归墟下载 PDF / Office 文本（最长约 30 秒）'],
    ['抽取文档正文', '解析文字并转 Markdown'],
    ['写入知识库', libTxt + ' / 阅读剪藏'],
  ] : [
    ['读取页面结构', `${currentItems().length} 个模块，采用 ${S.selected.size} 个`],
    ['按模块抽取正文', '生成 Markdown（内嵌 PDF / Markdown 自动拼接）'],
    ['下载并本地化图片 / 附件', '保存到 附件/assets/，失败保留原链接'],
    ['写入知识库', libTxt + ' / 阅读剪藏'],
  ];
  return steps.map((st, i) => {
    const cls = i < step ? 'done' : (i === step ? 'now' : 'wait');
    return `<div class="pstep ${cls}"><i>${i < step ? '✓' : ''}</i><div><b>${esc(st[0])}</b><span>${esc(st[1])}</span></div></div>`;
  }).join('');
}
function progressHintText(ms) {
  const sec = Math.max(0, Math.floor((ms || 0) / 1000));
  return `正在按规则采集（已用 ${sec} 秒），请不要关闭弹窗…图片 / 附件下载超时会自动跳过并保留原链接，不会卡死；图片较多时最多约 1 分钟。`;
}
function progressHtml() {
  return `<div class="prog" id="progSteps">${progressStepsHtml()}</div><div class="pbar"><i></i></div>
    <div class="hint" id="progHint" style="margin-top:12px">${esc(progressHintText(0))}</div>`;
}

function doneHtml() {
  const r = S.result || {};
  const it = r.item || {};
  const c = r.capture || {};
  const imgs = (r.images && r.images.localized) || 0;
  const imgTotal = (r.images && r.images.total) || 0;
  const failedImgs = (r.images && r.images.failed) || [];
  const skippedImgs = (r.images && r.images.skipped) || [];
  const badImgs = failedImgs.length + skippedImgs.length;
  const prefetched = (r.images && r.images.prefetched) || 0;
  const atts = ((r.modules && r.modules.attachments) || []).filter(x => x.ok).length;
  const secs = S.elapsedMs >= 1000 ? (S.elapsedMs / 1000).toFixed(1) + ' 秒' : Math.max(1, Math.round(S.elapsedMs)) + ' 毫秒';
  const chips = [`正文 ${c.char_count || 0} 字`];
  if (imgTotal) chips.push(`图片本地化 ${imgs} / ${imgTotal} 张` + (prefetched ? `（缓存直取 ${prefetched}）` : ''));
  else if (imgs) chips.push(`图片本地化 ${imgs} 张`);
  if (atts) chips.push(`内嵌附件 ${atts} 份`);
  chips.push(`用时 ${secs}`);
  const rule = r.rule || {};
  let ruleLine = '';
  if (rule.saved && rule.saved_rule) {
    ruleLine = `<div class="ruleok">✓ ${rule.replaced ? '已更新规则' : '已保存规则'}「${esc(rule.saved_rule.name)}」· 下次同结构页面点图标即可一键采集</div>`;
  } else if (rule.used && rule.name) {
    ruleLine = `<div class="rulehit">已按站点规则「${esc(rule.name)}」采集 · 累计使用 ${rule.used_count || 0} 次</div>`;
  }
  let assetWarn = '';
  if (S.refetchNote) {
    assetWarn = `<div class="alert-card info" id="assetRefetchNote"><div class="al-m">${esc(S.refetchNote)}</div></div>`;
  } else if (badImgs > 0) {
    assetWarn = `<div class="alert-card warn" id="assetWarn">
        <div class="al-t"><span class="al-ic">!</span>有 ${badImgs} 张图片未本地化（离线看不到）</div>
        <div class="al-m">原因多为图片链接签名过期 / 防盗链；正文先保留了原链接。<br><span class="muted">可直接用当前浏览器页面现场补采，补齐后同样离线可看。</span></div>
        <div class="al-a"><button class="btn sm primary" type="button" id="btnRefetchAssets" ${S.refetchBusy ? 'disabled' : ''}>${S.refetchBusy ? '正在从浏览器取图…' : '从浏览器补采这 ' + badImgs + ' 张'}</button></div>
      </div>`;
  }
  const faultLine = (r.fault && r.fault.record_id)
    ? `<div class="auto-note">已登记插件故障记录 ${esc(r.fault.record_id)}（${esc(r.fault.code || '')}），下次同类问题按历史经验自愈</div>` : '';
  const lib = currentLib();
  const site = (it.source && it.source.site) || hostOf(S.tab && S.tab.url) || '';
  return `<div class="done-wrap"><div class="bigok">✓</div><div class="done-t">已采集入库</div>
      <div class="done-title">${esc(it.title || '')} <span class="muted">· ${esc(site)}</span></div>
      <div class="done-chips">${chips.map(x => `<span class="chip">${esc(x)}</span>`).join('')}</div>
      ${ruleLine}${assetWarn}${faultLine}
      <div class="ma"><button class="btn primary" type="button" id="btnOpenItem">打开条目查看</button><button class="btn" type="button" id="btnDone">完成</button></div>
      <div class="auto-note">条目位置：${esc(lib ? lib.name : '当前知识库')} / 阅读剪藏</div>
    </div>
    <div class="foot-note" style="margin:10px -14px -14px;border-radius:0 0 8px 8px"><span>用当前页已渲染内容采集 · 已写入本地知识库与软件日志</span></div>`;
}
async function refetchAssets() {
  const r = S.result || {};
  const item = r.item || {};
  const imgs = r.images || {};
  const urls = [];
  (imgs.failed || []).forEach(x => { if (x && x.url && /^https?:\/\//i.test(x.url)) urls.push(x.url); });
  (imgs.skipped || []).forEach(x => { if (x && x.url && /^https?:\/\//i.test(x.url)) urls.push(x.url); });
  if (!urls.length || !item.id || !S.tab) return;
  if (S.refetchBusy) return;
  S.refetchBusy = true; S.refetchNote = ''; render();
  try {
    /* 在页面上下文取图：同名图片优先用当前页 DOM 里的新签名地址，带页面 Cookie / Referer，可命中浏览器缓存 */
    const res = await chrome.scripting.executeScript({
      target: { tabId: S.tab.id },
      args: [urls.slice(0, 40)],
      func: async (list) => {
        const keyOf = (u) => {
          try { const x = new URL(u, location.href); return x.hostname.toLowerCase() + x.pathname; } catch (e) { return ''; }
        };
        const want = new Map();
        list.forEach(u => { const k = keyOf(u); if (k && !want.has(k)) want.set(k, u); });
        const fresh = new Map();
        try {
          Array.from(document.images || []).forEach(img => {
            [img.currentSrc, img.src].forEach(cand => {
              if (!cand || !/^https?:/i.test(cand)) return;
              const k = keyOf(cand);
              if (k && want.has(k) && !fresh.has(want.get(k))) fresh.set(want.get(k), cand);
            });
          });
        } catch (e) {}
        const toB64 = (buf) => {
          const bytes = new Uint8Array(buf); let s = ''; const chunk = 0x8000;
          for (let i = 0; i < bytes.length; i += chunk) s += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
          return btoa(s);
        };
        const out = [];
        for (const u of list) {
          const target = fresh.get(u) || u;
          try {
            const resp = await fetch(target, { credentials: 'include', cache: 'force-cache' });
            if (!resp.ok) { out.push({ url: target, error: 'http_' + resp.status }); continue; }
            const mime = (resp.headers.get('content-type') || '').split(';')[0].trim().toLowerCase();
            const isGif = mime === 'image/gif' || /\.gif(?:$|[?#])/i.test(target);
            const limit = isGif ? 2000 * 1024 * 1024 : 800 * 1024 * 1024;
            const buf = await resp.arrayBuffer();
            if (!buf || buf.byteLength > limit) { out.push({ url: target, error: 'too_large' }); continue; }
            out.push({ url: target, mime, data_b64: toB64(buf) });
          } catch (e) { out.push({ url: target, error: String((e && e.message) || e).slice(0, 120) }); }
        }
        return out;
      }
    });
    const rows = (res && res[0] && Array.isArray(res[0].result)) ? res[0].result : [];
    const assets = rows.filter(x => x && x.data_b64).map(x => ({ url: x.url, mime: x.mime || '', data_b64: x.data_b64 }));
    if (!assets.length) {
      S.refetchBusy = false;
      S.refetchNote = '补采失败：浏览器当前也取不到这些图片。可刷新原网页后再采集一次。';
      render(); return;
    }
    const d = await gxApi('/refetch-assets', { method: 'POST', timeout: 120000, body: { item_id: item.id, assets } });
    S.refetchBusy = false;
    S.refetchNote = `已从浏览器补采 ${d.replaced || 0} 处图片，剩余未本地化 ${d.remaining || 0} 张` +
      ((d.faults_resolved || 0) ? `；相关插件故障记录已登记为已解决` : '');
    render();
  } catch (e) {
    S.refetchBusy = false;
    S.refetchNote = '补采失败：' + errMsg(e);
    render();
  }
}
function bindDone() {
  const r = S.result || {};
  const it = r.item || {};
  const open = $('#btnOpenItem');
  if (open) open.onclick = () => openTab(webBase() + '/?lib=' + encodeURIComponent(S.libId || '') + '&item=' + encodeURIComponent(it.id || ''));
  const done = $('#btnDone');
  if (done) done.onclick = () => closeWin();
  const re = $('#btnRefetchAssets');
  if (re) re.onclick = () => refetchAssets();
}

function duplicateHtml() {
  const ex = (S.dup && S.dup.existing) || {};
  const nDup = ((S.dup && S.dup.duplicates) || []).length;
  return `<div class="alert-card info"><div class="al-t"><span class="al-ic">i</span>该链接已在知识库里</div>
    <div class="al-m">${esc(ex.title || '已有条目')}（<code>${esc(ex.id || '')}</code>）${nDup > 1 ? '，全库共 ' + nDup + ' 条同链接记录' : ''}。<br><span class="muted">默认不重复新建，避免同一篇文章存两份。</span></div>
    <div class="al-a"><button class="btn sm primary" type="button" data-act="open-exist">打开已有条目</button><button class="btn sm" type="button" data-act="force-new">仍然新建一条</button><button class="link muted-link" type="button" data-act="cancel-dup">取消</button></div>
  </div>`;
}
function bindDuplicate() {
  const ex = (S.dup && S.dup.existing) || {};
  $$('[data-act]').forEach(b => {
    const a = b.dataset.act;
    if (a === 'open-exist') b.onclick = () => openTab(webBase() + '/?lib=' + encodeURIComponent(S.libId || '') + '&item=' + encodeURIComponent(ex.id || ''));
    else if (a === 'force-new') b.onclick = () => {
      if (S.pendingKind === 'document') startDocCapture('new');
      else startCapture(Object.assign({}, S.pendingPayload || {}, { on_duplicate: 'new' }));
    };
    else if (a === 'cancel-dup') b.onclick = () => {
      if (S.lastFlowView === 'doc' && S.tab && DOC_EXTS.has(urlExt(S.tab.url))) { S.view = 'doc'; render(); return; }
      if (S.lastFlowView && ['hit', 'modules'].includes(S.lastFlowView)) { S.view = S.lastFlowView; render(); return; }
      if (S.pre) { S.view = (S.pre.rule && S.pre.rule.matched) ? 'hit' : 'modules'; render(); return; }
      closeWin();
    };
  });
}

/* ---------------- 文档直采视图 ---------------- */
function docHtml() {
  const url = (S.tab && S.tab.url) || '';
  let name = '文档';
  try { name = decodeURIComponent((new URL(url).pathname.split('/').pop() || '').split('?')[0]) || '文档'; } catch (e) { name = '文档'; }
  const ext = (urlExt(url) || 'doc').toUpperCase();
  const lib = currentLib();
  const outOn = !!(S.status && S.status.settings && S.status.settings.outbound_enabled);
  const sens = !!(lib && lib.mode === 'sensitive');
  let gate = '';
  if (sens) {
    gate = `<div class="banner bad">当前知识库「${esc(lib.name)}」是敏感库：禁止出网采集文档，请在上方切换通用库。</div>`;
  } else if (!outOn) {
    gate = `<div class="banner warn">「出站网络请求」总开关未开启：文档需要由本机下载；<b>插件不会自动开启</b>。请到归墟「设置」开启后再点采集。<br><button class="link" type="button" data-act="open-settings">去归墟设置开启</button> <button class="link muted-link" type="button" data-act="recheck-doc">重新检查</button></div>`;
  }
  return `<div class="mod-head"><h4>当前是 ${esc(ext)} 文档</h4><span class="pill">文档直采</span></div>
    <p class="sub2">这类页面不需要勾选模块，可直接按文档方式采集入库（与网页端「导入网页」一致）。</p>
    <div class="doc-card"><div class="doc-ico">${esc(ext.slice(0, 4))}</div><div class="pg-main"><div class="pg-t">${esc(name)}</div><div class="pg-u">${esc(shortUrl(url))}</div></div></div>
    ${gate}
    <button class="btn primary block" id="btnDocGo" type="button" ${(sens || !outOn) ? 'disabled' : ''}>直接采集文档入库</button>
    <div class="hint" style="margin-top:8px">由本机归墟下载该文档并抽取文字（PDF / Word / Excel / PPT / TXT），单文件上限 20 MB；链接已入库时会询问是否仍要新建。</div>`;
}
function bindDoc() {
  const go = $('#btnDocGo');
  if (go) go.onclick = () => startDocCapture('skip');
  $$('[data-act]').forEach(b => {
    const a = b.dataset.act;
    if (a === 'open-settings') b.onclick = () => openTab(webBase() + '/?settings=1');
    else if (a === 'recheck-doc') b.onclick = () => recheckDoc();
  });
}

/* ---------------- 异常视图 ---------------- */
function errorHtml() {
  const e = S.err || {};
  const code = e.code || 'error';
  const isNet = code === 'network' || code === 'timeout';
  const isWrongService = code === 'not_guixu';
  let cls = 'alert-card', ic = '!', title = '出问题了', body = esc(e.message || '未知错误'), actions = '';
  const btn = (act, label, primary) => `<button class="${primary ? 'btn sm primary' : 'btn sm'}" type="button" data-act="${act}">${esc(label)}</button>`;
  if (isNet || isWrongService) {
    title = isWrongService ? '这个端口上的不是归墟服务' : '连不上本机归墟服务';
    body = isWrongService
      ? `${esc(e.message || '当前地址返回了 404。')}<br><span class="muted">可关闭占用该端口的程序并重启归墟，或在下面改成真正的归墟服务地址。</span>`
      : `无法连接 <code>${esc(S.baseUrl)}</code>（服务未启动，或端口不是默认的 8765）。<br><span class="muted">请先启动归墟网页端；改过端口的话在下面修改服务地址。</span>`;
    actions = `<div class="field" style="margin-top:8px"><input class="inp" id="errBase" value="${esc(S.baseUrl)}" spellcheck="false" autocomplete="off"></div>
      <div class="al-a">${btn('retry-net', '重试连接', true)}<button class="link muted-link" type="button" data-act="close">关闭</button></div>`;
  } else if (code === 'page_not_allowed') {
    cls += ' info'; ic = 'i'; title = '此页面不允许读取';
    body = esc(e.message || '浏览器限制插件读取 chrome://、扩展商店、本地文件等页面。请切到普通 http / https 网页再点图标。');
    actions = `<div class="al-a">${btn('close', '关闭')}</div>`;
  } else if (code === 'extract_failed') {
    cls += ' warn'; title = '没抽到足够正文（登录墙 / 懒加载 / 反爬）';
    body = `${esc(e.message || '页面看起来是空壳或内容太少。')}<br><span class="muted">先在页面上滚到底等内容加载完再点重试；还不行就用归墟「文本入库」粘贴正文。</span>`;
    actions = `<div class="al-a">${btn('retry-capture', '重试', true)}${btn('open-web', '复制正文去文本入库')}<button class="link muted-link" type="button" data-act="close">关闭</button></div>`;
  } else if (code === 'outbound_disabled') {
    cls += ' warn'; title = '出站网络请求总开关未开启';
    body = `${esc(e.message || '')}<br><span class="muted">请到归墟「设置」中开启，然后回来点「重新检查」。</span>`;
    actions = `<div class="al-a">${btn('open-settings', '去归墟设置开启', true)}${btn('retry-capture', '重新检查')}<button class="link muted-link" type="button" data-act="close">暂不采集</button></div>`;
  } else if (code === 'library_sensitive') {
    cls += ' warn'; title = '敏感库禁止出网采集';
    body = esc(e.message || '');
    const gens = ((S.status && S.status.libraries) || []).filter(l => l.mode !== 'sensitive');
    actions = (gens.length ? `<div class="al-a">${gens.map(l => `<button class="btn sm" type="button" data-uselib="${esc(l.library_id)}">使用「${esc(l.name)}」</button>`).join('')}</div>` : '')
      + `<div class="al-a">${btn('open-web', '打开归墟网页端')}<button class="link muted-link" type="button" data-act="close">关闭</button></div>`;
  } else if (code === 'modules_mismatch') {
    cls += ' warn'; title = '规则与当前页面结构不一致（网站改版了）';
    body = `${esc(e.message || '')}<br><span class="muted">重新读取当前页面并更新这条规则即可。</span>`;
    actions = `<div class="al-a">${btn('retry-capture', '重新检查', true)}<button class="link muted-link" type="button" data-act="close">关闭</button></div>`;
  } else if (code === 'page_too_large') {
    cls += ' warn'; title = '页面内容过大';
    body = esc(e.message || '');
    actions = `<div class="al-a">${btn('open-web', '打开归墟网页端', true)}<button class="link muted-link" type="button" data-act="close">关闭</button></div>`;
  } else {
    actions = `<div class="al-a">${btn('retry-capture', '重试', true)}<button class="link muted-link" type="button" data-act="close">关闭</button></div>`;
  }
  const fid = e.faultId ? `<div class="gx-fault-ref">故障记录 ${esc(e.faultId)}（已保存现象与日志，下次遇到同类问题会参考历史解决方法）</div>` : '';
  return `<div class="${cls}"><div class="al-t"><span class="al-ic">${ic}</span>${esc(title)}</div><div class="al-m">${body}</div>${actions}${fid}</div>`;
}
function bindError() {
  $$('[data-uselib]').forEach(b => { b.onclick = () => switchLib(b.dataset.uselib); });
  $$('[data-act]').forEach(b => {
    const a = b.dataset.act;
    if (a === 'close') b.onclick = () => closeWin();
    else if (a === 'open-web') b.onclick = () => openTab(webBase() + '/');
    else if (a === 'open-settings') b.onclick = () => openTab(webBase() + '/?settings=1');
    else if (a === 'retry-net') b.onclick = async () => {
      const inp = $('#errBase');
      const base = ((inp && inp.value) || '').trim().replace(/\/+$/, '');
      if (!/^https?:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/i.test(base)) { if (inp) inp.value = S.baseUrl; return; }
      S.baseUrl = base; await storageSet({ gx_base_url: base });
      S.err = null; initFlow();
    };
    else if (a === 'retry-capture') b.onclick = () => recheckPage();
  });
}

/* ---------------- 规则管理视图 ---------------- */
function openRules(all) {
  if (S.view !== 'rules') S.rulesBack = S.view;
  S.rulesAll = !!all;
  S.rulesLoading = true; S.rulesErr = ''; S.ruleEditId = ''; S.ruleDelId = ''; S.ruleEditName = null; S.ruleMsg = '';
  S.view = 'rules';
  render();
  loadRules();
}
async function loadRules() {
  S.rulesLoading = true; S.rulesErr = ''; render();
  try {
    const site = (!S.rulesAll && S.pre && S.pre.page && S.pre.page.site) ? S.pre.page.site : '';
    const q = site ? ('?site=' + encodeURIComponent(site)) : '';
    const d = await gxApi('/rules' + q, { timeout: 15000 });
    S.rules = d.rules || [];
    S.rulesLoading = false;
    if (S.status) S.status.rules_count = S.rulesAll || !site ? S.rules.length : S.status.rules_count;
    render();
  } catch (e) {
    if (e && (e.status === 401 || e.code === 'plugin_unauthorized')) { handleErr(e); return; }
    S.rulesLoading = false; S.rulesErr = errMsg(e); render();
  }
}
function ruleRowHtml(r) {
  const rid = esc(r.rule_id || '');
  if (S.ruleEditId === r.rule_id) {
    const val = S.ruleEditName == null ? (r.name || '') : S.ruleEditName;
    return `<div class="rr edit" data-rid="${rid}">
      <input class="inp" id="ruleEditIn" maxlength="80" value="${esc(val)}" autocomplete="off">
      <button class="btn sm primary" type="button" data-ract="save-rename">保存</button>
      <button class="btn sm" type="button" data-ract="cancel-rename">取消</button>
    </div>`;
  }
  if (S.ruleDelId === r.rule_id) {
    return `<div class="rr confirm" data-rid="${rid}">
      <div class="rr-main"><div class="rr-name">删除「${esc(r.name || '')}」？</div><div class="rr-meta">删除后下次遇到该结构需重新嗅探 / 勾选；不影响已入库条目。</div></div>
      <div class="rr-act"><button class="link" style="color:var(--brick)" type="button" data-ract="confirm-del">删除</button><button class="link muted-link" type="button" data-ract="cancel-del">取消</button></div>
    </div>`;
  }
  const off = r.enabled === false;
  const src = r.source === 'auto' ? '自动学习' : '手动保存';
  const meta = `指纹 ${esc(r.structure_key || '—')} · 采用 ${r.adopted_count || 0}/${r.module_count || 0} · 用过 ${r.used_count || 0} 次 · ${src}${off ? ' · 已停用' : ''}`;
  return `<div class="rr" data-rid="${rid}">
    <div class="rr-main"><div class="rr-name ${off ? 'off' : ''}">${esc(r.name || '')}${off ? ' <span class="pill">已停用</span>' : ''}${r.key_version === 1 ? ' <span class="pill">旧版指纹</span>' : ''}</div><div class="rr-meta">${meta}</div></div>
    <div class="rr-act">
      <button class="link" type="button" data-ract="edit">改名</button>
      <button class="link" type="button" data-ract="toggle">${off ? '启用' : '停用'}</button>
      <button class="link" style="color:var(--brick)" type="button" data-ract="del">删除</button>
    </div>
  </div>`;
}
function rulesHtml() {
  const page = (S.pre && S.pre.page) || {};
  const hasSite = !!(page.site);
  const title = (S.rulesAll || !hasSite) ? '全部站点规则' : ('站点规则 · ' + (page.site_label || page.site));
  const head = `<div class="rules-head"><button class="link muted-link" type="button" data-act="rules-back">← 返回</button><h4>${esc(title)}</h4><span class="sp"></span>${S.rulesLoading ? '' : `<span class="pill">${S.rules.length} 条</span>`}</div>`;
  if (S.rulesLoading) return `${head}<div class="loading-box"><div class="spin"></div><div>正在读取站点规则库…</div></div>`;
  if (S.rulesErr) return `${head}<div class="banner bad">${esc(S.rulesErr)}</div><div class="al-a"><button class="btn sm" type="button" data-act="rules-reload">重试</button></div>`;
  const rows = S.rules.map(ruleRowHtml).join('');
  return `${head}
    <div class="msg err" id="ruleMsg">${esc(S.ruleMsg || '')}</div>
    <div class="rule-list" id="ruleList">${rows || '<div class="empty-note">这里还没有站点规则。<br>在未命中的页面勾选模块并「保存为站点规则」，下次同结构页面即可一键采集。</div>'}</div>
    <div class="row-between" style="align-items:flex-start">
      ${hasSite ? `<button class="link" type="button" data-act="rules-toggle-scope">${S.rulesAll ? '仅看本站点' : '查看全部规则'}</button>` : '<span></span>'}
      <span class="hint" style="text-align:right">删除后下次遇到该结构<br>会回到「嗅探 → 勾选」流程</span>
    </div>`;
}
function rulesBack() {
  S.ruleEditId = ''; S.ruleDelId = ''; S.ruleMsg = '';
  const back = S.rulesBack;
  if (back && back !== 'rules' && ['hit', 'modules', 'gate', 'doc', 'done', 'duplicate', 'error'].includes(back)) {
    S.view = back;
  } else if (S.pre) {
    const gates = S.pre.gates || {};
    if (gates.library_sensitive || !gates.outbound_enabled) { S.view = 'gate'; render(); return; }
    enterModules((S.pre.rule && S.pre.rule.matched) ? 'hit' : 'miss');
    return;
  } else if (S.tab && DOC_EXTS.has(urlExt(S.tab.url))) S.view = 'doc';
  else S.view = 'hit';
  render();
}
async function ruleAction(ract, rid) {
  const r = S.rules.find(x => x.rule_id === rid) || {};
  if (ract === 'edit') {
    S.ruleEditId = rid; S.ruleEditName = r.name || ''; S.ruleDelId = ''; S.ruleMsg = ''; render();
    const inp = $('#ruleEditIn'); if (inp) { inp.focus(); inp.select(); }
    return;
  }
  if (ract === 'cancel-rename') { S.ruleEditId = ''; S.ruleEditName = null; render(); return; }
  if (ract === 'del') { S.ruleDelId = rid; S.ruleEditId = ''; render(); return; }
  if (ract === 'cancel-del') { S.ruleDelId = ''; render(); return; }
  try {
    if (ract === 'save-rename') {
      const name = String(S.ruleEditName == null ? (r.name || '') : S.ruleEditName).trim();
      if (!name) { S.ruleMsg = '规则名称不能为空'; render(); return; }
      const d = await gxApi('/rules/' + encodeURIComponent(rid), { method: 'PATCH', body: { name } });
      S.ruleEditId = ''; S.ruleEditName = null; S.ruleMsg = '';
      if (S.status && typeof d.rules_count === 'number') S.status.rules_count = d.rules_count;
      if (S.pre && S.pre.rule && S.pre.rule.rule_id === rid) S.pre.rule.name = d.rule.name;
    } else if (ract === 'toggle') {
      const d = await gxApi('/rules/' + encodeURIComponent(rid), { method: 'PATCH', body: { enabled: !(r.enabled !== false) } });
      if (S.status && typeof d.rules_count === 'number') S.status.rules_count = d.rules_count;
    } else if (ract === 'confirm-del') {
      const d = await gxApi('/rules/' + encodeURIComponent(rid), { method: 'DELETE' });
      S.ruleDelId = ''; S.ruleMsg = '';
      if (S.status && typeof d.rules_count === 'number') S.status.rules_count = d.rules_count;
      if (S.pre && S.pre.rule && S.pre.rule.rule_id === rid) {
        S.pre.rule = { matched: false, rule_id: null, name: null, used_count: 0, rules_count: d.rules_count };
        currentItems().forEach(it => { it.keep = !!it.default_keep; });
        S.pre.modules.kept = currentItems().filter(x => x.keep).length;
        S.pre.modules.excluded = currentItems().length - S.pre.modules.kept;
        if (S.mode === 'hit') {
          S.mode = 'miss'; S.saveRule = true;
          S.ruleName = ((S.pre.modules || {}).suggested_name) || '';
          S.selected = new Set(currentItems().filter(x => x.default_keep).map(x => x.id));
        }
      }
    }
    await loadRules();
  } catch (e) {
    if (e && (e.status === 401 || e.code === 'plugin_unauthorized')) { handleErr(e); return; }
    S.ruleMsg = errMsg(e); render();
  }
}
function bindRules() {
  $$('[data-act]').forEach(b => {
    const a = b.dataset.act;
    if (a === 'rules-back') b.onclick = () => rulesBack();
    else if (a === 'rules-reload') b.onclick = () => loadRules();
    else if (a === 'rules-toggle-scope') b.onclick = () => { S.rulesAll = !S.rulesAll; render(); loadRules(); };
  });
  const list = $('#ruleList');
  if (list) list.onclick = (ev) => {
    const b = ev.target.closest('[data-ract]');
    if (!b) return;
    const row = b.closest('[data-rid]');
    if (!row) return;
    ruleAction(b.dataset.ract, row.dataset.rid);
  };
  const inp = $('#ruleEditIn');
  if (inp) {
    inp.oninput = () => { S.ruleEditName = inp.value; };
    inp.onkeydown = (e) => {
      if (e.key === 'Enter') { e.preventDefault(); ruleAction('save-rename', S.ruleEditId); }
      else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); S.ruleEditId = ''; S.ruleEditName = null; render(); }
    };
  }
}

/* ---------------- 公共绑定 ---------------- */
function bindCommon() {
  const cl = $('#btnClose'); if (cl) cl.onclick = () => closeWin();
  const sel = $('#libSel');
  if (sel) sel.onchange = async () => {
    const id = sel.value;
    S.libId = id;
    await storageSet({ gx_lib: id });
    if (S.view === 'rules' || S.view === 'pair') return;
    if (S.view === 'doc') { await recheckDoc(); return; }
    if (S.tab && S.html && ['hit', 'modules', 'gate', 'error'].includes(S.view)) { await runPrecheck(); return; }
    render();
  };
  const br = $('#btnRules'); if (br) br.onclick = () => openRules(false);
  ['#btnFaults', '#btnFaultsTop', '#brandFaultBang'].forEach(sel => {
    const b = $(sel);
    if (b) { b.style.cursor = 'pointer'; b.onclick = () => openTab(webBase() + '/?faults=1'); }
  });
  const al = $('#autoLearnToggle');
  if (al) al.onchange = async () => {
    S.autoLearn = !!al.checked;
    await storageSet({ gx_auto_learn: S.autoLearn });
    al.closest('.al-toggle').title = S.autoLearn
      ? '已开启：打开网页后在后台自动分析结构并保存规则；不抓图、不入库。'
      : '已关闭：不再后台自动学习；仍可点图标手动预检和采集。';
  };
}
function bindView() {
  switch (S.view) {
    case 'pair': bindPair(); break;
    case 'gate': bindGate(); break;
    case 'hit': bindHit(); break;
    case 'modules': bindModules(); break;
    case 'done': bindDone(); break;
    case 'rulesaved': bindRuleSaved(); break;
    case 'duplicate': bindDuplicate(); break;
    case 'error': bindError(); break;
    case 'rules': bindRules(); break;
    case 'doc': bindDoc(); break;
    default: break;
  }
}

boot();
