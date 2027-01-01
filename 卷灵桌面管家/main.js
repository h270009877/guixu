/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
// 卷灵桌面管家 · Electron 主进程（v0.28）
// 职责：透明置顶悬浮窗、轮询归墟联动桥 /api/v1/pet/state、窗口拖动/鼠标穿透/右键菜单/配置。
// 网络请求都在主进程用 Node http 发出：不受 file:// 页面的 CORS 限制，也不依赖页面 fetch。
'use strict';

const { app, BrowserWindow, ipcMain, Menu, screen } = require('electron');
const path = require('path');
const fs = require('fs');
const http = require('http');
const { spawn, execFile } = require('child_process');
const { URL, pathToFileURL } = require('url');
const desktopLink = require('./desktop-link');

// 自动化测试隔离用：指定独立的用户数据目录（不影响正式卷灵的单实例锁与位置配置）
if (process.env.GX_PET_USERDATA) {
  try { app.setPath('userData', path.resolve(process.env.GX_PET_USERDATA)); } catch (_) { /* ignore */ }
}

const WIN_W = 170;     // v0.28.1：整体缩小到原来的一半（原 340×440，角色显示 150×150）
const RESTART_ARG = '--gx-restart';   // v0.54.0：菜单「重新启动」重启卷灵自身时带的参数（新进程据此自动把服务+主窗口拉回来）
const WIN_H = 250;     // v0.28.5：气泡从角色上方移到胶囊下方，窗口向下加高 30（原 170×220）
const SIZE_GEN = 3;    // 窗口尺寸代次：1=旧版 340×440，2=半尺寸 170×220，3=气泡下移 170×250（旧配置位置自动换算）
const STAGE_TOP = 2;             // 角色画布在窗口内的上边距（与 renderer/index.html 的 #stage top 一致）
const OLD_STAGE_TOP_GEN2 = 55;   // 170×220 时角色上边距（220 - 15 - 150）
const DEFAULTS = {
  baseUrl: 'http://127.0.0.1:8765',
  x: null,
  y: null,
  size: SIZE_GEN,
  clickThrough: true,   // 透明区域点击穿透（默认开）
  showPill: true,       // 底部状态小胶囊（显示库名 / 待办 / 离线）
  muted: false,         // 静音气泡（不弹文字）
  alwaysOnTop: true,
};

let cfg = { ...DEFAULTS };
let savedPos = { x: null, y: null };     // 磁盘里的位置（环境变量强制定位时不覆盖它）
let envXY = false;
let win = null;
let seq = 0;
let pollTimer = null;
let pollInFlight = false;
let lastState = null;
let dragTimer = null;
let dragOrigin = null;
let savePosTimer = null;

function cfgPath() {
  return path.join(app.getPath('userData'), 'config.json');
}

function loadConfig() {
  try {
    const raw = fs.readFileSync(cfgPath(), 'utf8');
    const j = JSON.parse(raw);
    if (j && typeof j === 'object') {
      const oldGen = Number(j.size || 1);
      cfg = { ...DEFAULTS, ...j, size: SIZE_GEN };
      if (oldGen < SIZE_GEN && Number.isFinite(j.x) && Number.isFinite(j.y)) {
        let nx = Math.round(j.x), ny = Math.round(j.y);
        if (oldGen < 2) {
          // 旧版 340×440 → 半尺寸 170×220：保持右下角原地不动（左上角往右下收半格）
          nx += 340 - 170;
          ny += 440 - 220;
        }
        if (oldGen < 3) {
          // v0.28.5：气泡从上方移到胶囊下方，角色在窗口内整体上移 53px（55 → 2）；
          // 窗口位置按「角色在屏幕上不动」换算，多出来的气泡区从窗口底部向下延伸
          ny += OLD_STAGE_TOP_GEN2 - STAGE_TOP;
        }
        cfg.x = nx;
        cfg.y = ny;
      }
    }
  } catch (_) { /* 首次运行无配置 */ }
  if (process.env.GX_PET_BASEURL) cfg.baseUrl = process.env.GX_PET_BASEURL;   // 仅当次有效，不写回配置
  if (process.env.GX_PET_CLICKTHROUGH === '0') cfg.clickThrough = false;
  if (process.env.GX_PET_X && process.env.GX_PET_Y) {
    cfg.x = parseInt(process.env.GX_PET_X, 10);
    cfg.y = parseInt(process.env.GX_PET_Y, 10);
    envXY = true;
  }
  savedPos = { x: Number.isFinite(cfg.x) ? cfg.x : null, y: Number.isFinite(cfg.y) ? cfg.y : null };
  cfg.baseUrl = String(cfg.baseUrl || DEFAULTS.baseUrl).replace(/\/+$/, '');
}

function saveConfig() {
  try {
    fs.mkdirSync(path.dirname(cfgPath()), { recursive: true });
    const out = { ...cfg };
    if (process.env.GX_PET_BASEURL) {
      // 调试用的临时地址不落盘：磁盘上保留上次真实配置（读文件里的 baseUrl）
      try { out.baseUrl = JSON.parse(fs.readFileSync(cfgPath(), 'utf8')).baseUrl || DEFAULTS.baseUrl; } catch (_) { out.baseUrl = DEFAULTS.baseUrl; }
    }
    if (envXY) { out.x = savedPos.x; out.y = savedPos.y; }
    fs.writeFileSync(cfgPath(), JSON.stringify(out, null, 2), 'utf8');
  } catch (e) {
    console.error('[pet] save config failed:', e && e.message);
  }
}

function defaultPos() {
  const wa = screen.getPrimaryDisplay().workArea;
  return { x: wa.x + wa.width - WIN_W - 28, y: wa.y + wa.height - WIN_H - 24 };
}

function safePos() {
  if (Number.isFinite(cfg.x) && Number.isFinite(cfg.y)) {
    // 防止上次在副屏拔掉后窗口跑到屏幕外
    const displays = screen.getAllDisplays();
    const x0 = Math.round(cfg.x), y0 = Math.round(cfg.y);
    const hit = displays.find(d => {
      const b = d.workArea;
      return x0 + WIN_W > b.x + 40 && x0 < b.x + b.width - 40 && y0 + WIN_H > b.y + 20 && y0 < b.y + b.height - 20;
    });
    if (hit) {
      // v0.28.5：整窗（含下方气泡区）夹进工作区，避免气泡落到任务栏后面/屏幕外
      const b = hit.workArea;
      return {
        x: Math.min(Math.max(x0, b.x), Math.max(b.x, b.x + b.width - WIN_W)),
        y: Math.min(Math.max(y0, b.y), Math.max(b.y, b.y + b.height - WIN_H)),
      };
    }
  }
  return defaultPos();
}

function assetsDirUrl() {
  // 素材目录：归墟/卷灵管家/assets（与桌面端同级）
  const dir = path.join(__dirname, '..', '卷灵管家', 'assets');
  return pathToFileURL(dir + path.sep).href;
}

// ---------------------------------------------------------------- 轮询联动桥
function petFetch(since, hello) {
  return new Promise((resolve, reject) => {
    let url;
    try {
      url = new URL('/api/v1/pet/state?since=' + encodeURIComponent(since) + (hello ? '&hello=1' : ''), cfg.baseUrl);
    } catch (e) { reject(e); return; }
    const req = http.get(url, { timeout: 1600 }, (res) => {
      let body = '';
      res.setEncoding('utf8');
      res.on('data', (c) => { body += c; });
      res.on('end', () => {
        if (res.statusCode !== 200) { reject(new Error('HTTP ' + res.statusCode)); return; }
        try { resolve(JSON.parse(body)); } catch (e) { reject(e); }
      });
    });
    req.on('timeout', () => { req.destroy(new Error('timeout')); });
    req.on('error', reject);
  });
}

function sendState(s) {
  if (win && !win.isDestroyed()) win.webContents.send('pet:state', s);
}

let helloPending = true;   // 首连只对齐游标，不重放历史事件

async function pollOnce() {
  if (pollInFlight) return;
  pollInFlight = true;
  try {
    const st = await petFetch(seq, helloPending);
    if (!st || st.ok !== true) throw new Error('bad payload');
    const out = {
      offline: false,
      at: st.at, now_ms: st.now_ms, seq: st.seq, server: st.server || {},
      busy: st.busy || null, alerts: st.alerts || {}, events: Array.isArray(st.events) ? st.events : [],
    };
    helloPending = false;
    seq = Number(st.seq) || 0;
    lastState = out;
    sendState(out);
  } catch (e) {
    helloPending = true;
    seq = 0;          // 重连后由服务端对齐游标，不重放旧事件
    lastState = { offline: true, reason: String((e && e.message) || e), baseUrl: cfg.baseUrl };
    sendState(lastState);
  } finally {
    pollInFlight = false;
  }
}

function startPolling() {
  if (pollTimer) clearInterval(pollTimer);
  pollOnce();
  pollTimer = setInterval(pollOnce, 600);
}

// ---------------------------------------------------------------- 窗口行为
// v0.28.3：双击卷灵 / 菜单「打开归墟」→ 拉起唯一的归墟独立桌面窗口（不再用默认浏览器打开）。
// 主窗口已经开着时：桌面端单实例锁会让新进程立刻退出并把已有窗口提到最前，这里返回 already=true 供气泡提示「软件已打开」。
function openMain() {
  return desktopLink.openMainWindow({ appDir: __dirname, env: process.env }).then((r) => {
    const kind = (r.ok && r.already) ? 'already' : (r.ok ? 'opening' : 'failed');
    if (win && !win.isDestroyed()) {
      if (kind === 'already') win.webContents.send('pet:notice', { kind, pid: r.pid || 0 });
      else if (kind === 'opening') win.webContents.send('pet:notice', { kind });
      else win.webContents.send('pet:notice', { kind, reason: r.reason || '' });
    }
    if (process.env.GX_PET_DEBUG === '1') {
      console.error('[pet] open-main', JSON.stringify(r));
      console.error('[pet] notice', kind);
    }
    return r;
  }).catch((e) => ({ ok: false, already: false, reason: String((e && e.message) || e) }));
}

// v0.28.4：右键菜单「退出归墟」→ 让唯一的主窗口（归墟桌面端）优雅退出。
// 主窗口没打开时不启动任何东西，只提示「归墟没有打开」；退出过程与结果通过 pet:notice 告诉气泡。
function quitMain() {
  const running = !!desktopLink.runningPid({ env: process.env });
  if (running && win && !win.isDestroyed()) {
    win.webContents.send('pet:notice', { kind: 'quitting' });
    if (process.env.GX_PET_DEBUG === '1') console.error('[pet] notice quitting');
  }
  return desktopLink.closeMainWindow({ appDir: __dirname, env: process.env }).then((r) => {
    const kind = r.closed ? 'quit' : (r.running ? 'quit-failed' : 'quit-none');
    if (win && !win.isDestroyed()) {
      if (kind === 'quit-failed') win.webContents.send('pet:notice', { kind, reason: r.reason || '' });
      else win.webContents.send('pet:notice', { kind });
    }
    if (process.env.GX_PET_DEBUG === '1') {
      console.error('[pet] quit-main', JSON.stringify(r));
      console.error('[pet] notice', kind);
    }
    return r;
  }).catch((e) => {
    const reason = String((e && e.message) || e);
    if (win && !win.isDestroyed()) win.webContents.send('pet:notice', { kind: 'quit-failed', reason });
    if (process.env.GX_PET_DEBUG === '1') console.error('[pet] quit-main error', reason);
    return { ok: false, running: true, closed: false, reason };
  });
}

// v0.41.0：右键菜单「启动归墟」→ 启动主程序（本地服务 + 独立桌面窗口）。
// 已经开着主窗口时与「打开归墟」一致：把现有窗口提到最前并提示「归墟已打开」；
// 没开时隐藏运行项目根目录的「启动归墟.bat」（脚本自带端口探测：服务在就只开窗口，不在就拉起服务 + 窗口），
// 然后轮询 /api/v1/health，连上后气泡提示「归墟已启动」，30 秒还没起来提示失败原因。
function healthOnce() {
  return new Promise((resolve) => {
    let url;
    try { url = new URL('/api/v1/health', cfg.baseUrl); } catch (_) { resolve(false); return; }
    const req = http.get(url, { timeout: 1200 }, (res) => {
      let body = '';
      res.setEncoding('utf8');
      res.on('data', (c) => { body += c; });
      res.on('end', () => {
        try {
          const j = JSON.parse(body);
          resolve(res.statusCode === 200 && j && j.ok === true && j.name === '归墟');
        } catch (_) { resolve(false); }
      });
    });
    req.on('timeout', () => { req.destroy(); resolve(false); });
    req.on('error', () => resolve(false));
  });
}

function sendNotice(kind, extra) {
  if (!win || win.isDestroyed()) return false;
  try { if (win.webContents.isLoading()) return false; } catch (_) { /* 页面尚未加载完不硬发，避免通知丢失 */ }
  win.webContents.send('pet:notice', Object.assign({ kind }, extra || {}));
  return true;
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

// 向本地服务发 JSON POST（短超时；服务不在时立刻失败，不卡菜单动作）
function postJson(pathname, obj, timeoutMs) {
  return new Promise((resolve) => {
    let url;
    try { url = new URL(pathname, cfg.baseUrl); } catch (_) { resolve({ ok: false }); return; }
    const payload = JSON.stringify(obj || {});
    const req = http.request(url, {
      method: 'POST',
      timeout: timeoutMs || 3000,
      headers: { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(payload) },
    }, (res) => {
      let body = '';
      res.setEncoding('utf8');
      res.on('data', (c) => { body += c; });
      res.on('end', () => {
        let json = null;
        try { json = JSON.parse(body); } catch (_) { /* 非 JSON 响应按失败处理 */ }
        resolve({ ok: res.statusCode === 200, status: res.statusCode, json });
      });
    });
    req.on('timeout', () => { req.destroy(); resolve({ ok: false, timeout: true }); });
    req.on('error', (e) => resolve({ ok: false, error: String((e && e.message) || e) }));
    req.end(payload);
  });
}

function basePort() {
  try {
    const u = new URL(cfg.baseUrl);
    return Number(u.port) || (u.protocol === 'https:' ? 443 : 80);
  } catch (_) { return 8765; }
}

// 谁在监听这个端口（Windows：netstat -ano 的 LISTENING 行；其它系统：lsof）
function listenPids(port) {
  return new Promise((resolve) => {
    const parseWin = (out) => {
      const pids = [];
      for (const ln of String(out || '').split(/\r?\n/)) {
        if (!/LISTENING/i.test(ln) || !ln.includes(':' + port)) continue;
        const m = ln.trim().split(/\s+/);
        const pid = Number(m[m.length - 1]);
        if (Number.isInteger(pid) && pid > 0 && pids.indexOf(pid) < 0) pids.push(pid);
      }
      return pids;
    };
    try {
      if (process.platform === 'win32') {
        execFile('netstat.exe', ['-ano'], { windowsHide: true, timeout: 5000 }, (_e, stdout) => resolve(parseWin(stdout)));
      } else {
        execFile('lsof', ['-ti', 'tcp:' + port], { windowsHide: true, timeout: 5000 }, (_e, stdout) => {
          resolve(String(stdout || '').split(/\r?\n/).map((x) => Number(x.trim())).filter((n) => Number.isInteger(n) && n > 0));
        });
      }
    } catch (_) { resolve([]); }
  });
}

function killPid(pid) {
  return new Promise((resolve) => {
    if (process.platform === 'win32') {
      try {
        execFile('taskkill.exe', ['/PID', String(pid), '/T', '/F'], { windowsHide: true, timeout: 8000 }, () => resolve(true));
        return;
      } catch (_) { /* 退回 process.kill */ }
    }
    try { process.kill(pid, 'SIGTERM'); resolve(true); } catch (_) { resolve(false); }
  });
}

// 停归墟本地服务：先请它安全退出（/api/v1/system/shutdown，会顺带关插件窗口、关数据库）；
// 6 秒还没退干净就按端口反查进程强杀兜底（服务卡死时也能退）。
async function stopServer() {
  if (!(await healthOnce())) return { ok: true, wasRunning: false };
  await postJson('/api/v1/system/shutdown', { reason: 'pet-quit-all' });
  let deadline = Date.now() + 6000;
  while (Date.now() < deadline) {
    await sleep(250);
    if (!(await healthOnce())) return { ok: true, wasRunning: true, graceful: true };
  }
  const pids = await listenPids(basePort());
  for (const pid of pids) await killPid(pid);
  deadline = Date.now() + 4000;
  while (Date.now() < deadline) {
    await sleep(200);
    const alive = (await listenPids(basePort())).length > 0;
    if (!alive && !(await healthOnce())) {
      if (process.env.GX_PET_DEBUG === '1') console.error('[pet] stop-server force-killed', JSON.stringify(pids));
      return { ok: true, wasRunning: true, graceful: false, killed: pids };
    }
  }
  return { ok: false, wasRunning: true, graceful: false, reason: '归墟服务没有响应退出请求，请稍后再试。' };
}

// 拉起归墟本地服务（app/.venv 的 python 跑 app/server/main.py，等价于「启动归墟.bat」）。
//   opts.window === false → 只起后台服务（GX_DESKTOP_WINDOW=0，不弹桌面窗口）
//   opts.pet === false    → 不让服务顺带拉起卷灵（GX_PET_AUTOSTART=0，卷灵已经在桌面）
function spawnServer(opts) {
  const o = opts || {};
  const root = path.join(__dirname, '..');
  const py = path.join(root, 'app', '.venv', 'Scripts', 'python.exe');
  const bat = path.join(root, '启动归墟.bat');
  const env = Object.assign({}, process.env, { GX_HIDDEN_LAUNCH: '1' });
  delete env.ELECTRON_RUN_AS_NODE;
  delete env.NODE_PATH;
  if (o.window === false) env.GX_DESKTOP_WINDOW = '0';
  if (o.pet === false) env.GX_PET_AUTOSTART = '0';
  try {
    let child;
    if (process.platform === 'win32' && fs.existsSync(py)) {
      child = spawn(py, [path.join('app', 'server', 'main.py')], { cwd: root, env, detached: true, stdio: 'ignore', windowsHide: true });
    } else if (fs.existsSync(bat)) {
      child = spawn('cmd.exe', ['/d', '/c', bat], { cwd: root, env, detached: true, stdio: 'ignore', windowsHide: true });
    } else {
      return { ok: false, reason: '没找到启动脚本或 Python 环境：' + root };
    }
    if (child && typeof child.on === 'function') child.on('error', () => {});
    if (child && typeof child.unref === 'function') child.unref();
    if (process.env.GX_PET_DEBUG === '1') {
      console.error('[pet] spawn-server', JSON.stringify({ window: o.window !== false, pet: o.pet !== false }), py);
    }
    return { ok: true };
  } catch (e) {
    return { ok: false, reason: String((e && e.message) || e) };
  }
}

function waitHealth(timeoutMs) {
  return new Promise((resolve) => {
    const deadline = Date.now() + timeoutMs;
    const tick = async () => {
      if (await healthOnce()) { resolve(true); return; }
      if (Date.now() >= deadline) { resolve(false); return; }
      setTimeout(tick, 800);
    };
    setTimeout(tick, 500);
  });
}

function startMain() {
  const running = !!desktopLink.runningPid({ env: process.env });
  if (running) return openMain();
  sendNotice('starting');
  // 直接拉起本地服务（等价于「启动归墟.bat」：服务就绪后自动打开桌面窗口 + 拉起卷灵）
  const go = async () => {
    if (await healthOnce()) return openMain();   // 服务已在跑、只是主窗口被关了：直接开窗口
    const sp = spawnServer({});
    if (!sp.ok) {
      const reason = '启动归墟失败：' + sp.reason;
      sendNotice('start-failed', { reason });
      return { ok: false, reason };
    }
    if (await waitHealth(30000)) { sendNotice('started'); return { ok: true }; }
    const reason = '30 秒内没有连上归墟本地服务，请稍后再点「重新连接归墟」，或双击项目目录的「启动归墟.bat」。';
    sendNotice('start-failed', { reason });
    return { ok: false, reason };
  };
  return go();
}

// v0.54.0：右键菜单「启动服务」→ 只拉起后台归墟服务（不弹主窗口、不再起卷灵）。
// 用途：软件报错 / 卷灵显示「归墟未连接」但服务没起来时，先把服务拉回来（卷灵会自动重连）。
async function startService() {
  const dbg = (m) => { if (process.env.GX_PET_DEBUG === '1') console.error('[pet] start-service', m); };
  if (await healthOnce()) {
    helloPending = true; seq = 0; pollOnce();
    sendNotice('service-online');
    dbg('already-online');
    return { ok: true, already: true };
  }
  sendNotice('service-starting');
  const sp = spawnServer({ window: false, pet: false });
  if (!sp.ok) {
    const reason = '启动服务失败：' + sp.reason;
    sendNotice('service-failed', { reason });
    dbg('failed ' + sp.reason);
    return { ok: false, reason };
  }
  if (await waitHealth(30000)) {
    helloPending = true; seq = 0; pollOnce();
    sendNotice('service-started');
    dbg('ok');
    return { ok: true };
  }
  const reason = '30 秒内服务没有启动起来，请再点一次「启动服务」，或双击项目目录的「启动归墟.bat」查看提示。';
  sendNotice('service-failed', { reason });
  dbg('timeout');
  return { ok: false, reason };
}

// v0.54.0：右键菜单「全部退出」→ 关主程序窗口 → 停本地服务 → 退出卷灵自己。
async function quitAll() {
  sendNotice('quitting-all');
  if (process.env.GX_PET_DEBUG === '1') console.error('[pet] quit-all');
  let winR = null;
  try { winR = await desktopLink.closeMainWindow({ appDir: __dirname, env: process.env }); } catch (_) { /* 窗口没开也继续 */ }
  let r = { ok: true };
  try { r = await stopServer(); } catch (e) { r = { ok: false, reason: String((e && e.message) || e) }; }
  if (process.env.GX_PET_DEBUG === '1') console.error('[pet] quit-all done', JSON.stringify({ win: winR, server: r }));
  setTimeout(() => { app.quit(); }, 250);
  return r;
}

// v0.54.0：右键菜单「重新启动」→ 主程序与卷灵全部退出后再全部拉起：
//   关主窗口 → 停本地服务 → app.relaunch 重启卷灵自身（带 --gx-restart），
//   新卷灵在 bootAfterRestart 里把归墟服务（连带桌面窗口）重新拉起来。
function restartAll() {
  sendNotice('restarting');
  if (process.env.GX_PET_DEBUG === '1') console.error('[pet] restart-all');
  const go = async () => {
    try { await desktopLink.closeMainWindow({ appDir: __dirname, env: process.env }); } catch (_) { /* ignore */ }
    let r = { ok: true };
    try { r = await stopServer(); } catch (e) { r = { ok: false, reason: String((e && e.message) || e) }; }
    if (process.env.GX_PET_DEBUG === '1') console.error('[pet] restart-all relaunch', JSON.stringify(r));
    try {
      app.relaunch({ args: [__dirname, RESTART_ARG] });
    } catch (e) {
      if (process.env.GX_PET_DEBUG === '1') console.error('[pet] relaunch failed', String((e && e.message) || e));
    }
    app.exit(0);
    return r;
  };
  return go();
}

// v0.54.0：被「重新启动」带 --gx-restart 拉起的新卷灵：自动把归墟服务（连带桌面窗口）拉回来。
async function bootAfterRestart() {
  const dbg = (m) => { if (process.env.GX_PET_DEBUG === '1') console.error('[pet] boot-after-restart', m); };
  if (await healthOnce()) { helloPending = true; seq = 0; pollOnce(); dbg('already-online'); return { ok: true, already: true }; }
  sendNotice('restarting-boot');
  const sp = spawnServer({ pet: false });
  if (!sp.ok) {
    const reason = '重启失败：' + sp.reason;
    sendNotice('restart-failed', { reason });
    dbg('failed ' + sp.reason);
    return { ok: false, reason };
  }
  if (await waitHealth(30000)) {
    helloPending = true; seq = 0; pollOnce();
    sendNotice('restarted');
    dbg('ok');
    return { ok: true };
  }
  const reason = '重启后 30 秒内服务没有起来，请双击项目目录的「启动归墟.bat」。';
  sendNotice('restart-failed', { reason });
  dbg('timeout');
  return { ok: false, reason };
}

function setIgnore(ignore) {
  if (!win || win.isDestroyed()) return;
  try {
    win.setIgnoreMouseEvents(!!ignore, { forward: true });
  } catch (_) { /* 某些平台忽略 forward 参数 */ }
}

function startDrag() {
  if (!win || win.isDestroyed() || dragTimer) return;
  const p = screen.getCursorScreenPoint();
  const [wx, wy] = win.getPosition();
  dragOrigin = { cx: p.x, cy: p.y, wx, wy };
  dragTimer = setInterval(() => {
    if (!win || win.isDestroyed() || !dragOrigin) return;
    const q = screen.getCursorScreenPoint();
    const nx = dragOrigin.wx + (q.x - dragOrigin.cx);
    const ny = dragOrigin.wy + (q.y - dragOrigin.cy);
    win.setPosition(Math.round(nx), Math.round(ny));
  }, 16);
}

function endDrag() {
  if (dragTimer) { clearInterval(dragTimer); dragTimer = null; }
  dragOrigin = null;
  if (win && !win.isDestroyed()) {
    const [x, y] = win.getPosition();
    if (!envXY) { cfg.x = x; cfg.y = y; savedPos = { x, y }; }
    if (savePosTimer) clearTimeout(savePosTimer);
    savePosTimer = setTimeout(() => { savePosTimer = null; saveConfig(); }, 300);
  }
}

function applyCfg() {
  if (!win || win.isDestroyed()) return;
  win.setAlwaysOnTop(!!cfg.alwaysOnTop, 'screen-saver');
  if (!cfg.clickThrough) setIgnore(false);
  if (win.webContents) win.webContents.send('pet:cfg', { ...cfg });
}

function toggleCfg(key) {
  cfg[key] = !cfg[key];
  saveConfig();
  applyCfg();
}

function showMenu() {
  if (!win || win.isDestroyed()) return;
  const lib = lastState && lastState.server && lastState.server.library ? lastState.server.library : null;
  const menu = Menu.buildFromTemplate([
    { label: lib && lib.name ? ('打开归墟 · ' + lib.name) : '打开归墟知识库', click: () => { openMain(); } },
    { label: '待我定夺（打开归墟）', click: () => { openMain(); } },
    { type: 'separator' },
    { label: '静音气泡', type: 'checkbox', checked: !!cfg.muted, click: () => toggleCfg('muted') },
    { label: '透明处点击穿透', type: 'checkbox', checked: !!cfg.clickThrough, click: () => toggleCfg('clickThrough') },
    { label: '窗口置顶', type: 'checkbox', checked: !!cfg.alwaysOnTop, click: () => toggleCfg('alwaysOnTop') },
    { label: '显示底部状态条', type: 'checkbox', checked: !!cfg.showPill, click: () => toggleCfg('showPill') },
    { type: 'separator' },
    { label: '重新连接归墟', click: () => { helloPending = true; seq = 0; pollOnce(); } },
    { label: '启动服务', click: () => { startService(); } },
    { label: '启动归墟', click: () => { startMain(); } },
    { type: 'separator' },
    { label: '重新启动', click: () => { restartAll(); } },
    { label: '全部退出', click: () => { quitAll(); } },
    { type: 'separator' },
    { label: '退出卷灵', click: () => app.quit() },
    { label: '退出归墟', click: () => { quitMain(); } },
  ]);
  menu.popup({ window: win });
}

function createWindow() {
  const pos = safePos();
  win = new BrowserWindow({
    width: WIN_W,
    height: WIN_H,
    x: pos.x,
    y: pos.y,
    frame: false,
    transparent: true,
    backgroundColor: '#00000000',
    resizable: false,
    maximizable: false,
    minimizable: false,
    fullscreenable: false,
    skipTaskbar: true,
    hasShadow: false,
    alwaysOnTop: !!cfg.alwaysOnTop,
    show: false,
    title: '卷灵 · 归墟桌面管家',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      backgroundThrottling: false,
      spellcheck: false,
    },
  });
  win.setMenuBarVisibility(false);
  try { win.setAlwaysOnTop(!!cfg.alwaysOnTop, 'screen-saver'); } catch (_) {}
  win.once('ready-to-show', () => {
    win.showInactive();
    sendState(lastState || { offline: true, reason: 'starting', baseUrl: cfg.baseUrl });
    if (win.webContents) win.webContents.send('pet:cfg', { ...cfg });
  });
  win.on('closed', () => { win = null; });
  win.on('moved', () => {
    if (!win || win.isDestroyed()) return;
    const [x, y] = win.getPosition();
    if (!envXY) { cfg.x = x; cfg.y = y; savedPos = { x, y }; }
  });
  if (process.env.GX_PET_DEBUG === '1') {
    win.webContents.on('console-message', (...args) => {
      const d = args[1];
      const msg = (d && typeof d === 'object' && d.message) ? d.message : args[2];
      console.error('[renderer]', msg);
    });
    win.webContents.on('did-fail-load', (_e, code, desc, url) => console.error('[load-fail]', code, desc, url));
    win.webContents.on('did-finish-load', () => console.error('[dbg] did-finish-load'));
    win.webContents.on('preload-error', (_e, pp, err) => console.error('[dbg] preload-error', pp, err && err.message));
    win.webContents.on('render-process-gone', (_e, d) => console.error('[dbg] render-gone', d && d.reason));
    if (process.env.GX_PET_SHOT) {
      setTimeout(async () => {
        try {
          const img = await win.webContents.capturePage();
          fs.writeFileSync(process.env.GX_PET_SHOT, img.toPNG());
          console.error('[dbg] shot saved', JSON.stringify(win.getBounds()), 'visible=' + win.isVisible(), 'url=' + win.webContents.getURL());
        } catch (e) { console.error('[dbg] shot-err', e && e.message); }
      }, 3500);
    }
  }
  win.loadFile(path.join(__dirname, 'renderer', 'index.html'));
}

// ---------------------------------------------------------------- IPC
function registerIpc() {
  ipcMain.handle('pet:get-boot', () => ({
    cfg: { ...cfg },
    assetsUrl: assetsDirUrl(),
    window: { width: WIN_W, height: WIN_H },
    version: app.getVersion(),
    electron: process.versions.electron,
  }));

  ipcMain.handle('pet:open-main', () => openMain());
  ipcMain.handle('pet:quit-main', () => quitMain());
  ipcMain.handle('pet:quit', () => { app.quit(); return true; });
  ipcMain.handle('pet:save-cfg', (_e, patch) => {
    if (patch && typeof patch === 'object') {
      for (const k of Object.keys(DEFAULTS)) {
        if (k in patch && patch[k] !== undefined && k !== 'baseUrl' && k !== 'x' && k !== 'y') cfg[k] = !!patch[k];
      }
    }
    saveConfig();
    applyCfg();
    return { ...cfg };
  });

  ipcMain.on('pet:set-ignore', (_e, ignore) => {
    if (cfg.clickThrough || !ignore) setIgnore(!!ignore);
  });
  ipcMain.on('pet:context-menu', () => showMenu());
  ipcMain.on('pet:drag-start', () => startDrag());
  ipcMain.on('pet:drag-end', () => endDrag());
  ipcMain.on('pet:reconnect', () => { helloPending = true; seq = 0; pollOnce(); });
}

// ---------------------------------------------------------------- 生命周期
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    // 已在运行又有人点了「启动卷灵」或主程序左上角 LOGO：唤到最前并让角色打个招呼
    if (win && !win.isDestroyed()) {
      win.showInactive();
      if (win.webContents) win.webContents.send('pet:wake');
    }
  });

  app.whenReady().then(() => {
    loadConfig();
    registerIpc();
    createWindow();
    startPolling();
    if (process.env.GX_PET_TEST_OPEN) {
      // 自动化测试钩子（GX_PET_TEST_OPEN=1800,5200）：按毫秒时刻模拟「双击卷灵打开主程序」
      for (const ms of String(process.env.GX_PET_TEST_OPEN).split(',').map((x) => Number(x.trim())).filter((n) => Number.isFinite(n) && n >= 0)) {
        setTimeout(() => { openMain(); }, ms);
      }
    }
    if (process.env.GX_PET_TEST_QUIT) {
      // 自动化测试钩子（GX_PET_TEST_QUIT=4000）：按毫秒时刻模拟「右键菜单 → 退出归墟」
      for (const ms of String(process.env.GX_PET_TEST_QUIT).split(',').map((x) => Number(x.trim())).filter((n) => Number.isFinite(n) && n >= 0)) {
        setTimeout(() => { quitMain(); }, ms);
      }
    }
    if (process.env.GX_PET_TEST_START) {
      // 自动化测试钩子（v0.41.0，GX_PET_TEST_START=3000）：按毫秒时刻模拟「右键菜单 → 启动归墟」
      for (const ms of String(process.env.GX_PET_TEST_START).split(',').map((x) => Number(x.trim())).filter((n) => Number.isFinite(n) && n >= 0)) {
        setTimeout(() => { startMain(); }, ms);
      }
    }
    if (process.env.GX_PET_TEST_START_SERVICE) {
      // 自动化测试钩子（v0.54.0，GX_PET_TEST_START_SERVICE=3000）：按毫秒时刻模拟「右键菜单 → 启动服务」
      for (const ms of String(process.env.GX_PET_TEST_START_SERVICE).split(',').map((x) => Number(x.trim())).filter((n) => Number.isFinite(n) && n >= 0)) {
        setTimeout(() => { startService(); }, ms);
      }
    }
    if (process.env.GX_PET_TEST_QUIT_ALL) {
      // 自动化测试钩子（v0.54.0，GX_PET_TEST_QUIT_ALL=4000）：按毫秒时刻模拟「右键菜单 → 全部退出」
      for (const ms of String(process.env.GX_PET_TEST_QUIT_ALL).split(',').map((x) => Number(x.trim())).filter((n) => Number.isFinite(n) && n >= 0)) {
        setTimeout(() => { quitAll(); }, ms);
      }
    }
    if (process.argv.includes(RESTART_ARG)) {
      // v0.54.0：菜单「重新启动」拉起的新卷灵进程 → 自动把归墟服务 + 桌面窗口重新拉起来
      setTimeout(() => { bootAfterRestart(); }, 800);
    }
    app.on('activate', () => {
      if (BrowserWindow.getAllWindows().length === 0) createWindow();
    });
  });

  app.on('window-all-closed', () => { app.quit(); });
  app.on('before-quit', () => {
    if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
    endDrag();
    if (savePosTimer) { clearTimeout(savePosTimer); savePosTimer = null; }
    saveConfig();
  });
}
