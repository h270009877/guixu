/* 归墟浏览器插件 v1.1.0
 * 1) 工具栏徽标（✓ 命中规则 / ＋ 需嗅探 / ! 异常），页面切换时自动清除；
 * 2) 接收内容脚本的 gx-auto-learn：读取本机配对令牌，静默调用 /plugin/auto-learn。
 *    只后台学习结构规则：不调用 /capture、不建条目、不下载素材；不弹逐页确认。
 * 3) 插件故障记录与自愈：故障事件只上报阶段/错误码/状态码/宿主/消息与堆栈，
 *    不上报 HTML / 正文 / 查询参数。历史白名单动作 retry_once 才允许自动重试一次。 */
'use strict';

const GX_DEFAULT_BASE = 'http://127.0.0.1:8765';
const GX_FAULT_REPORTS = 'gx_fault_reports';
const GX_FAULT_RESOLUTIONS = 'gx_fault_resolutions';
const GX_FAULT_QUEUE_MAX = 30;

function gxLocalBase(raw) {
  const s = String(raw || GX_DEFAULT_BASE).trim().replace(/\/+$/, '') || GX_DEFAULT_BASE;
  try {
    const u = new URL(s);
    if (u.protocol !== 'http:' || !['127.0.0.1', 'localhost'].includes(u.hostname)) return '';
    return s;
  } catch (e) { return ''; }
}

function gxStorageGet(defaults) {
  return new Promise((resolve) => chrome.storage.local.get(defaults, (d) => resolve(d || {})));
}
function gxStorageSet(obj) {
  return new Promise((resolve) => chrome.storage.local.set(obj, () => resolve()));
}

/* ---------- 故障队列：所有读改写都走同一条 Promise 链，避免并发覆盖 ---------- */
let gxFaultChain = Promise.resolve();
function gxFaultExclusive(task) {
  const run = gxFaultChain.then(task, task);
  gxFaultChain = run.catch(() => {});
  return run;
}
async function gxQueueGet(key) {
  const d = await gxStorageGet({ [key]: [] });
  return Array.isArray(d[key]) ? d[key] : [];
}
async function gxQueueSet(key, rows) {
  await gxStorageSet({ [key]: (Array.isArray(rows) ? rows : []).slice(-GX_FAULT_QUEUE_MAX) });
}
function gxFaultHost(raw) {
  try {
    const u = new URL(String(raw || ''));
    return /^https?:$/.test(u.protocol) ? u.hostname.toLowerCase() : '';
  } catch (e) { return ''; }
}
function gxFaultEntry(raw) {
  const b = (raw && typeof raw === 'object') ? raw : {};
  const n = Number(b.http_status || b.status || 0);
  const status = Number.isFinite(n) && n >= 100 && n < 1000 ? Math.trunc(n) : 0;
  return {
    client_event_id: 'fx_' + Date.now().toString(36) + '_' + Math.random().toString(36).slice(2, 10),
    stage: String(b.stage || 'api').slice(0, 48),
    code: String(b.code || (status ? 'http_' + status : 'unknown')).slice(0, 64),
    http_status: status,
    message: String(b.message || '').slice(0, 1000),
    stack: String(b.stack || '').slice(0, 4000),
    url: gxFaultHost(b.url || b.page_url) ? ('http://' + gxFaultHost(b.url || b.page_url) + '/') : '',
    plugin_version: String(b.plugin_version || '').slice(0, 40),
    browser: String(b.browser || '').slice(0, 180),
    client_at: String(b.client_at || new Date().toISOString()).slice(0, 40),
  };
}
async function gxAddReportInternal(raw) {
  const entry = gxFaultEntry(raw);
  const q = await gxQueueGet(GX_FAULT_REPORTS);
  /* 离线时同一故障可能连续触发；队列里保留一条，避免恢复连接后人工放大发生次数。 */
  const same = q.find(x => x && x.stage === entry.stage && x.code === entry.code
    && Number(x.http_status || 0) === entry.http_status && x.url === entry.url && x.message === entry.message);
  if (same) return same;
  if (!q.some(x => x && x.client_event_id === entry.client_event_id)) q.push(entry);
  await gxQueueSet(GX_FAULT_REPORTS, q);
  return entry;
}
async function gxAddResolutionInternal(payload) {
  const b = (payload && typeof payload === 'object') ? payload : {};
  if (!b.fid) return null;
  const row = {
    fid: String(b.fid).slice(0, 80), result: b.result === 'ok' ? 'ok' : 'failed',
    action: String(b.action || 'retry_once').slice(0, 48),
    steps: Array.isArray(b.steps) ? b.steps.slice(0, 20).map(x => String(x || '').slice(0, 300)).filter(Boolean) : [],
    notes: String(b.notes || '').slice(0, 1000),
    automatic: b.automatic !== false,
    client_at: new Date().toISOString(),
  };
  const q = await gxQueueGet(GX_FAULT_RESOLUTIONS);
  q.push(row);
  await gxQueueSet(GX_FAULT_RESOLUTIONS, q);
  return row;
}
async function gxFaultPostReport(cfg, entry, allowHeal) {
  const base = gxLocalBase(cfg.gx_base_url);
  const token = String(cfg.gx_token || '').trim();
  if (!base || !token) return { ok: false, retryable: true };
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), 12000);
  try {
    const res = await fetch(base + '/api/v1/plugin/faults/report', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Guixu-Token': token },
      body: JSON.stringify(Object.assign({}, entry, { allow_heal: !!allowHeal })),
      signal: ctl.signal,
    });
    let data = {};
    try { data = await res.json(); } catch (e) { data = {}; }
    if (!res.ok) {
      const permanent = res.status >= 400 && res.status < 500 && res.status !== 401 && res.status !== 429;
      return { ok: false, retryable: !permanent, status: res.status };
    }
    if (!data || data.ok !== true || !data.record || !data.record.id) return { ok: false, retryable: true };
    return { ok: true, record_id: data.record.id, auto_heal: data.auto_heal || { available: false } };
  } catch (e) {
    return { ok: false, retryable: true };
  } finally { clearTimeout(timer); }
}
async function gxFaultPostResolution(cfg, row) {
  const base = gxLocalBase(cfg.gx_base_url);
  const token = String(cfg.gx_token || '').trim();
  if (!base || !token) return false;
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), 12000);
  try {
    const res = await fetch(base + '/api/v1/plugin/faults/' + encodeURIComponent(row.fid) + '/resolve', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Guixu-Token': token },
      body: JSON.stringify({
        result: row.result, action: row.action, steps: row.steps,
        notes: row.notes, automatic: row.automatic !== false,
      }),
      signal: ctl.signal,
    });
    let data = {};
    try { data = await res.json(); } catch (e) { data = {}; }
    if (res.ok && data && data.ok === true) return true;
    if (res.status === 404 || (res.status >= 400 && res.status < 500 && res.status !== 401 && res.status !== 429)) return true;
    return false;
  } catch (e) { return false; }
  finally { clearTimeout(timer); }
}
async function gxFaultFlushInternal(cfg, liveId) {
  let live = null;
  let pending = 0;
  let tasks = await gxQueueGet(GX_FAULT_RESOLUTIONS);
  let remain = [];
  for (let i = 0; i < tasks.length; i++) {
    const ok = await gxFaultPostResolution(cfg, tasks[i]);
    if (!ok) { remain = tasks.slice(i); break; }
  }
  await gxQueueSet(GX_FAULT_RESOLUTIONS, remain);
  const reports = await gxQueueGet(GX_FAULT_REPORTS);
  const kept = [];
  for (let i = 0; i < reports.length; i++) {
    const entry = reports[i];
    const allow = !!liveId && entry.client_event_id === liveId;
    const r = await gxFaultPostReport(cfg, entry, allow);
    if (r.ok) {
      if (allow) live = r;
      continue;
    }
    if (r.retryable) { kept.push(...reports.slice(i)); break; }
    /* 永久性 4xx（除 401/429）：该条格式或版本问题重发也不会成功，丢弃避免堵住后续队列 */
  }
  await gxQueueSet(GX_FAULT_REPORTS, kept);
  pending = kept.length;
  return { live, pending };
}
async function gxReportAndFlush(raw, allowHeal) {
  const cfg = await gxStorageGet({ gx_base_url: GX_DEFAULT_BASE, gx_token: '' });
  return gxFaultExclusive(async () => {
    const entry = await gxAddReportInternal(raw);
    const out = await gxFaultFlushInternal(cfg, allowHeal ? entry.client_event_id : '');
    return { live: out.live, pending: out.pending, queued: out.pending > 0 };
  });
}
async function gxResolveAndFlush(payload) {
  const cfg = await gxStorageGet({ gx_base_url: GX_DEFAULT_BASE, gx_token: '' });
  return gxFaultExclusive(async () => {
    await gxAddResolutionInternal(payload);
    return gxFaultFlushInternal(cfg, '');
  });
}
async function gxFaultFlushOnStartup() {
  const cfg = await gxStorageGet({ gx_base_url: GX_DEFAULT_BASE, gx_token: '' });
  return gxFaultExclusive(() => gxFaultFlushInternal(cfg, ''));
}

/* ---------- 自动学习：失败先上报，只有命中的历史经验允许自动 retry_once ---------- */
async function gxAutoLearnOnce(msg, cfg) {
  const base = gxLocalBase(cfg.gx_base_url);
  const token = String(cfg.gx_token || '').trim();
  if (!base) return { ok: false, status: 'error', error: 'invalid_base', http_status: 0, message: '配置的服务地址不是本机 http 地址' };
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), 15000);
  try {
    const res = await fetch(base + '/api/v1/plugin/auto-learn', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Guixu-Token': token },
      body: JSON.stringify({ url: msg.url, html: msg.html }),
      signal: ctl.signal,
    });
    let data = {};
    try { data = await res.json(); } catch (e) { data = {}; }
    if (!res.ok) {
      const code = (data.error && data.error.code) || ('http_' + res.status);
      return { ok: false, status: 'error', error: code, http_status: res.status,
        message: (data.error && data.error.message) || ('请求失败（' + res.status + '）') };
    }
    if (!data || typeof data !== 'object') return { ok: false, status: 'error', error: 'bad_response', message: '服务返回了无法解析的内容' };
    return {
      ok: true, status: data.status || 'ok', saved: !!data.saved,
      reason: data.reason || '', rule_name: (data.rule && data.rule.name) || '',
      rules_count: Number(data.rules_count) || 0,
    };
  } catch (e) {
    const timeout = e && e.name === 'AbortError';
    return { ok: false, status: 'error', error: timeout ? 'timeout' : 'local_service_unavailable', http_status: 0,
      message: timeout ? '自动学习请求超时（15 秒）' : '无法连接本机归墟服务',
      stack: e && e.stack ? String(e.stack) : '' };
  } finally { clearTimeout(timer); }
}
async function gxHandleAutoLearn(msg) {
  if (!msg || typeof msg.url !== 'string' || typeof msg.html !== 'string' || !msg.url || !msg.html.trim()) {
    return { ok: false, status: 'error', error: 'bad_request' };
  }
  if (!/^https?:\/\//i.test(msg.url)) return { ok: true, status: 'skipped', reason: 'not_web_page' };
  const cfg = await gxStorageGet({ gx_base_url: GX_DEFAULT_BASE, gx_token: '', gx_auto_learn: true });
  if (cfg.gx_auto_learn === false) return { ok: true, status: 'skipped', reason: 'disabled' };
  const token = String(cfg.gx_token || '').trim();
  if (!token) return { ok: true, status: 'skipped', reason: 'unpaired' };
  const base = gxLocalBase(cfg.gx_base_url);
  if (!base) return { ok: false, status: 'error', error: 'invalid_base' };

  const first = await gxAutoLearnOnce(msg, cfg);
  if (first.ok) return first;
  const event = {
    stage: 'auto-learn', code: first.error || 'unknown', http_status: first.http_status || 0,
    message: first.message || '自动学习失败', stack: first.stack || '', url: msg.url,
    plugin_version: (chrome.runtime.getManifest && chrome.runtime.getManifest().version) || '',
    browser: (typeof navigator !== 'undefined' && navigator.userAgent) || '',
  };
  let meta = null;
  try { meta = await gxReportAndFlush(event, true); } catch (e) { meta = null; }
  const live = meta && meta.live;
  const heal = live && live.auto_heal;
  if (live && live.record_id && heal && heal.available === true && heal.action === 'retry_once') {
    const second = await gxAutoLearnOnce(msg, cfg);
    const res = {
      fid: live.record_id, action: 'retry_once', steps: Array.isArray(heal.steps) ? heal.steps : [],
      automatic: true,
      notes: second.ok
        ? ('按历史故障 ' + (heal.history_id || '') + ' 的成功经验自动重试一次成功')
        : ('按历史故障 ' + (heal.history_id || '') + ' 自动重试一次后仍失败：' + (second.error || second.message || '')),
      result: second.ok ? 'ok' : 'failed',
    };
    try { await gxResolveAndFlush(res); } catch (e) { /* 结果会在下次 flush 重试 */ }
    if (second.ok) return Object.assign({}, second, { retried: true, healed: true });
    return Object.assign({}, second, { retried: true, healed: false });
  }
  return Object.assign({}, first, { retried: false, healed: false });
}

async function gxFaultReportMessage(msg) {
  try {
    const out = await gxReportAndFlush((msg && msg.fault) || {}, msg && msg.allow_heal !== false);
    const live = out.live || null;
    return {
      ok: true, queued: !!out.queued,
      record_id: (live && live.record_id) || '',
      auto_heal: (live && live.auto_heal) || { available: false },
    };
  } catch (e) { return { ok: false, queued: true, auto_heal: { available: false } }; }
}
async function gxFaultResolveMessage(msg) {
  try {
    const out = await gxResolveAndFlush({
      fid: msg && msg.fid, result: msg && msg.result, action: msg && msg.action,
      steps: (msg && msg.steps) || [], notes: msg && msg.notes, automatic: msg && msg.automatic,
    });
    return { ok: true, pending: out.pending };
  } catch (e) { return { ok: false, pending: true }; }
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg && msg.type === 'gx-auto-learn') {
    gxHandleAutoLearn(msg).then((r) => { try { sendResponse(r); } catch (e) { /* 页面已关闭 */ } });
    return true;                      // 异步回执；让消息通道保持到后台学习请求结束
  }
  if (msg && msg.type === 'gx-fault-report') {
    gxFaultReportMessage(msg).then((r) => { try { sendResponse(r); } catch (e) { /* 忽略 */ } });
    return true;
  }
  if (msg && msg.type === 'gx-fault-resolve') {
    gxFaultResolveMessage(msg).then((r) => { try { sendResponse(r); } catch (e) { /* 忽略 */ } });
    return true;
  }
  if (!msg || msg.type !== 'gx-badge' || typeof msg.tabId !== 'number') return;
  const text = String(msg.text || '');
  try {
    chrome.action.setBadgeText({ tabId: msg.tabId, text });
    if (text && msg.color) chrome.action.setBadgeBackgroundColor({ tabId: msg.tabId, color: msg.color });
  } catch (e) { /* 标签页已关闭时忽略 */ }
});

chrome.tabs.onUpdated.addListener((tabId, changeInfo) => {
  if (changeInfo && (changeInfo.status === 'loading' || changeInfo.url)) {
    try { chrome.action.setBadgeText({ tabId, text: '' }); } catch (e) { /* 忽略 */ }
  }
});

/* Service Worker 每次唤醒先补发离线期间积压的报告 / 解决结果。 */
try { gxFaultFlushOnStartup().catch(() => {}); } catch (e) { /* 忽略 */ }
