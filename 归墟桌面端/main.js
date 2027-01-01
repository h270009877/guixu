/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
// 归墟桌面窗口 · Electron 主进程（v0.31.0）
// 职责：把归墟主界面（http://127.0.0.1:8765/）装进一个独立应用窗口：
//   - 正常系统窗口（标题栏、最小化/最大化/关闭、任务栏图标），没有地址栏/标签页，完全不影响浏览器；
//   - 启动时先显示本地等待页，归墟服务就绪后自动进入；服务没开/加载失败显示等待页并在恢复后自动连上；
//   - 外链用系统默认浏览器打开，同源新窗口（如读书卡）在应用内开子窗口；
//   - 单实例：再次启动只会把已有窗口提到前台；窗口大小/位置/最大化记忆在 %APPDATA%/guixu-desktop/window.json；
//   - v0.28.7：系统通知栏（托盘）图标 + 右键菜单（显示窗口 / 刷新 / 浏览器打开 / 数据文件夹 / 关于 / 退出归墟）；
//   - v0.28.8：点窗口 × 只收起界面到托盘（后台服务、卷灵、定时任务、托盘图标继续运行）；只有「退出归墟」/ 菜单退出 / --gx-quit 才真正退出程序；
//   - v0.28.9：下载文件设置（全局参数）——will-download 按同步过来的设置决定保存位置（每次询问 / 指定文件夹）、重名处理（自动重命名 / 覆盖）与完成后打开文件夹。
//   - v0.29.0：故障处理窗口「发送给 WORKBUDDY」经 IPC gx:open-workbuddy 唤起 WorkBuddy 客户端（workbuddy:// 协议，失败回退可执行文件）。
//   - v0.30.0：工程化版本（版本号统一到仓库根 VERSION、前端 ES Module 拆分、密钥 DPAPI 加密）；桌面端行为不变。
//   - v0.31.0：开发者信息（关于对话框 / 应用元数据 / EXE 版权栏来源）+ 帮助菜单直达离线使用手册（同一子窗口复用）。
'use strict';

const { app, BrowserWindow, Menu, Tray, nativeImage, shell, ipcMain, screen, dialog } = require('electron');
const path = require('path');
const fs = require('fs');
const http = require('http');

const APP_TITLE = '归墟 · 本地知识库';
const APP_ID = 'com.guixu.desktop';
// 开发者信息（关于对话框 / 托盘关于 / 帮助菜单；EXE 版权栏取自 package.json 的 author / copyright / homepage）
const DEV_NAME = 'jimmy-白石';
const DEV_URL = 'https://github.com/h270009877/';
const HOMEPAGE = 'https://github.com/h270009877/guixu';
const COPYRIGHT = 'Copyright (c) 2026-2027 jimmy-白石';
const DEFAULT_BASE = 'http://127.0.0.1:8765';
const MIN_W = 1024;
const MIN_H = 640;
const DEFAULT_W = 1500;        // > 1440：保证页面进入完整侧栏布局（窄了会切成图标栏）
const DEFAULT_H = 920;
const WIN_GEN = 2;             // 窗口尺寸代次：1=旧默认 1280×840，2=新默认 1500×920（旧配置自动迁移一次）
const QUIT_ARG = '--gx-quit';  // v0.28.4：卷灵菜单「退出归墟」用它向已运行的窗口发退出请求（走单实例 second-instance，优雅退出）

const BASE = String(process.env.GX_DESKTOP_BASEURL || DEFAULT_BASE).replace(/\/+$/, '');
const BASE_URL = new URL(BASE);
const BASE_ORIGIN = BASE_URL.origin;
const IS_DEBUG = process.env.GX_DESKTOP_DEBUG === '1';
const SHOT_DIR = process.env.GX_DESKTOP_SHOT_DIR || '';
const SHOT_MS = Math.max(200, Number(process.env.GX_DESKTOP_SHOT_MS || 700));
const OFFLINE_HTML = path.join(__dirname, 'offline.html');
const PRELOAD_JS = path.join(__dirname, 'preload.js');

// 自动化测试隔离用：指定独立的用户数据目录（不影响正式窗口的单实例锁与窗口记忆）
if (process.env.GX_DESKTOP_USERDATA) {
  try { app.setPath('userData', path.resolve(process.env.GX_DESKTOP_USERDATA)); } catch (_) { /* ignore */ }
}

let win = null;
const childWins = new Set();
let helpWin = null;            // v0.31.0：使用手册子窗口（重复打开只聚焦，不越开越多）
/** boot（启动等待）→ loading（正在载入界面）→ online（已进入）；加载失败 → offline（等待重连） */
let phase = 'boot';
let healthTimer = null;
let stateSaveTimer = null;
let shotTimer = null;
let winState = { x: null, y: null, width: DEFAULT_W, height: DEFAULT_H, maximized: false };
let quitting = false;
let tray = null;               // v0.28.7：系统通知栏（托盘）图标
let trayTip = '';
let trayMenuLabels = [];
let hideHintShown = false;     // 「收起后仍在后台运行」的气泡提示每次运行只弹一次
let dlPrefs = { mode: 'ask', dir: '', conflict: 'rename', open: false };   // v0.28.9：下载文件设置（全局参数），由页面同步过来
let pendingSaveAs = null;   // v0.41.0：附件右键「下载到本地（弹窗另存为）」的一次性保存任务 { target, resolve }

function log(...args) {
  if (IS_DEBUG) console.log('[gx-desktop]', ...args);
}

function stateFile() {
  return path.join(app.getPath('userData'), 'window.json');
}

// v0.28.3：运行中标记（供卷灵等外部程序判断「主窗口是否已经开着」；退出时清理，崩溃残留的旧 pid 会被判为未运行）
function runningMarkerFile() {
  return path.join(app.getPath('userData'), 'running.json');
}

function writeRunningMarker() {
  try {
    fs.mkdirSync(path.dirname(runningMarkerFile()), { recursive: true });
    fs.writeFileSync(runningMarkerFile(), JSON.stringify({
      pid: process.pid, started_at: new Date().toISOString(), base: BASE, version: app.getVersion(),
    }), 'utf8');
  } catch (e) {
    log('write running marker failed:', e && e.message);
  }
}

function clearRunningMarker() {
  try {
    const j = JSON.parse(fs.readFileSync(runningMarkerFile(), 'utf8'));
    if (Number(j && j.pid) === process.pid) fs.unlinkSync(runningMarkerFile());
  } catch (_) { /* 文件不存在或不是本进程写的：不动 */ }
}

function iconFile() {
  return path.join(__dirname, process.platform === 'win32' ? 'icon.ico' : 'icon.png');
}

/* ------------------------------------------------------------------ 窗口位置/大小记忆 */

function loadWindowState() {
  let raw = null;
  try { raw = JSON.parse(fs.readFileSync(stateFile(), 'utf8')); } catch (_) { /* 首次运行 */ }
  if (raw && typeof raw === 'object') {
    if (Number.isFinite(raw.width) && Number.isFinite(raw.height)) {
      winState.width = Math.round(raw.width);
      winState.height = Math.round(raw.height);
    }
    if (Number.isFinite(raw.x) && Number.isFinite(raw.y)) {
      winState.x = Math.round(raw.x);
      winState.y = Math.round(raw.y);
    }
    winState.maximized = raw.maximized === true;
    // 旧版默认 1280×840 首次升级：换成 1500×920 并重新居中（之后用户自己的调整都会记住）
    if (Number(raw.gen) !== WIN_GEN && winState.width === 1280 && winState.height === 840) {
      winState.width = DEFAULT_W;
      winState.height = DEFAULT_H;
      winState.x = null;
      winState.y = null;
    }
  }
  // 按当前屏幕工作区校正：尺寸不超屏；上次的位置若已不在可见区域（换过显示器/分辨率）则重新居中
  const primary = screen.getPrimaryDisplay().workArea;
  const displays = screen.getAllDisplays();
  winState.width = Math.max(MIN_W, Math.min(winState.width, primary.width));
  winState.height = Math.max(MIN_H, Math.min(winState.height, primary.height));
  let visible = false;
  if (Number.isFinite(winState.x) && Number.isFinite(winState.y)) {
    visible = displays.some((d) => {
      const wa = d.workArea;
      const ix = Math.min(winState.x + winState.width, wa.x + wa.width) - Math.max(winState.x, wa.x);
      const iy = Math.min(winState.y + winState.height, wa.y + wa.height) - Math.max(winState.y, wa.y);
      return ix >= 200 && iy >= 120;
    });
  }
  if (!visible) {
    winState.x = Math.round(primary.x + (primary.width - winState.width) / 2);
    winState.y = Math.round(primary.y + (primary.height - winState.height) / 2);
  }
}

function saveWindowStateNow() {
  if (stateSaveTimer) { clearTimeout(stateSaveTimer); stateSaveTimer = null; }
  if (!win || win.isDestroyed()) return;
  try {
    const b = win.isMaximized() || win.isFullScreen() ? win.getNormalBounds() : win.getBounds();
    const out = {
      x: b.x, y: b.y, width: b.width, height: b.height,
      maximized: win.isMaximized() || (win.isFullScreen() ? winState.maximized : false),
      gen: WIN_GEN,
    };
    fs.mkdirSync(path.dirname(stateFile()), { recursive: true });
    fs.writeFileSync(stateFile(), JSON.stringify(out, null, 2), 'utf8');
    winState = { ...out };
  } catch (e) {
    log('save window state failed:', e && e.message);
  }
}

function queueSaveWindowState() {
  if (stateSaveTimer) clearTimeout(stateSaveTimer);
  stateSaveTimer = setTimeout(saveWindowStateNow, 500);
}

/* ------------------------------------------------------------------ 健康检查 & 进出界面 */

function checkHealth() {
  return new Promise((resolve) => {
    let done = false;
    const finish = (v) => { if (!done) { done = true; resolve(v); } };
    try {
      const u = new URL(BASE + '/api/v1/health');
      const req = http.get({
        hostname: u.hostname,
        port: u.port || 80,
        path: u.pathname + u.search,
        timeout: 1600,
        headers: { Accept: 'application/json' },
      }, (res) => {
        let raw = '';
        res.setEncoding('utf8');
        res.on('data', (c) => { if (raw.length < 200000) raw += c; });
        res.on('end', () => {
          if (res.statusCode !== 200) return finish(false);
          try {
            const j = JSON.parse(raw);
            finish(!!(j && j.ok === true && j.name === '归墟'));
          } catch (_) { finish(false); }
        });
      });
      req.on('timeout', () => { req.destroy(); finish(false); });
      req.on('error', () => finish(false));
    } catch (_) { finish(false); }
  });
}

function stopHealthLoop() {
  if (healthTimer) { clearTimeout(healthTimer); healthTimer = null; }
}

let waitStart = 0;

function startHealthLoop(delayMs) {
  stopHealthLoop();
  healthTimer = setTimeout(async () => {
    healthTimer = null;
    if (!win || win.isDestroyed()) return;
    const ok = await checkHealth();
    if (!win || win.isDestroyed()) return;
    if (ok) {
      if (phase === 'boot' || phase === 'offline') gotoApp();
      // online/loading：不再轮询（加载失败由 did-fail-load 接手）
    } else {
      // 启动等待超过 4.5 秒还没连上：把提示切成「服务没有响应」，告诉用户该启动归墟
      if (phase === 'boot' && Date.now() - waitStart > 4500) {
        showWaitPage('offline');
        return;
      }
      startHealthLoop(900);
    }
  }, Math.max(80, Number(delayMs) || 0));
}

/** 显示本地等待页（s=boot 启动中 / s=offline 服务没连上），并开始轮询健康检查。 */
function showWaitPage(kind) {
  if (!win || win.isDestroyed()) return;
  const next = kind === 'offline' ? 'offline' : 'boot';
  if (phase === 'boot' && next === 'offline') waitStart = Date.now() - 4600;
  if (next === 'boot') waitStart = Date.now();
  phase = next;
  log('showWaitPage', phase);
  refreshTray();
  if (win.webContents.getURL().startsWith('file://') && /offline\.html/.test(win.webContents.getURL())) {
    // 已经是等待页：只更新一下提示文案（仍在同一本地页）
    win.webContents.executeJavaScript(
      'window.__gxSetPhase && window.__gxSetPhase(' + JSON.stringify(phase) + ')'
    ).catch(() => {});
  } else {
    win.loadFile(OFFLINE_HTML, { query: { s: phase, base: BASE } }).catch(() => {});
  }
  startHealthLoop(650);
}

function enterOffline() {
  if (!win || win.isDestroyed()) return;
  if (phase === 'offline') return;
  showWaitPage('offline');
}

function gotoApp() {
  if (!win || win.isDestroyed()) return;
  phase = 'loading';
  stopHealthLoop();
  log('gotoApp', BASE + '/');
  refreshTray();
  win.loadURL(BASE + '/').catch(() => { /* 失败会触发 did-fail-load 进入离线页 */ });
}

function wireMainContents() {
  const wc = win.webContents;

  wc.on('did-start-navigation', (_e, url, isInPlace, isMainFrame) => {
    if (isMainFrame && isInPlace === false) log('nav ->', url);
  });

  wc.on('did-finish-load', () => {
    const u = wc.getURL();
    if (u.startsWith(BASE_ORIGIN)) {
      phase = 'online';
      stopHealthLoop();
      refreshTray();
      log('online:', u, '|', wc.getTitle());
    }
  });

  wc.on('did-fail-load', (_e, code, desc, url, isMainFrame) => {
    if (isMainFrame === false) return;
    if (code === -3) return;                     // ERR_ABORTED：被新的导航替换，不算失败
    const u = String(url || '');
    log('did-fail-load', code, desc, u);
    if (u.startsWith(BASE)) enterOffline();
  });

  wc.on('render-process-gone', (_e, details) => {
    log('render-process-gone', details && details.reason);
    if (win && !win.isDestroyed() && phase === 'online') {
      // 渲染进程崩了：等一下重新载入
      setTimeout(() => { if (win && !win.isDestroyed()) gotoApp(); }, 800);
    }
  });

  wc.on('before-input-event', (event, input) => {
    if (!IS_DEBUG || input.type !== 'keyDown') return;
    if (input.key === 'F12' || (input.control && input.shift && String(input.key).toLowerCase() === 'i')) {
      wc.toggleDevTools();
      event.preventDefault();
    }
  });
}

/* ------------------------------------------------------------------ 子窗口 / 外链 / 右键菜单 */

function isInternal(u) {
  try { return new URL(u).origin === BASE_ORIGIN; } catch (_) { return false; }
}

function openExternalSafe(u) {
  const s = String(u || '');
  if (/^https?:\/\//i.test(s) || /^mailto:/i.test(s)) {
    shell.openExternal(s).catch(() => {});
  }
}

function createChildWindow(url, opts) {
  const o = opts || {};
  const c = new BrowserWindow({
    width: o.width || 1060, height: o.height || 780, minWidth: 720, minHeight: 520,
    title: o.title || APP_TITLE,
    icon: iconFile(),
    backgroundColor: '#F2F2F0',
    autoHideMenuBar: true,
    webPreferences: {
      preload: PRELOAD_JS,
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
    },
  });
  try { c.setMenuBarVisibility(false); } catch (_) { /* ignore */ }
  childWins.add(c);
  c.on('closed', () => childWins.delete(c));
  c.loadURL(url).catch(() => {});
  return c;
}

/** v0.31.0：打开离线使用手册（/help.html）；已打开则只还原并聚焦同一个子窗口。 */
function openHelpWindow() {
  if (helpWin && !helpWin.isDestroyed()) {
    if (helpWin.isMinimized()) helpWin.restore();
    helpWin.show();
    helpWin.focus();
    return;
  }
  helpWin = createChildWindow(BASE + '/help.html', { title: '归墟使用手册 · v' + app.getVersion(), width: 1120, height: 840 });
  helpWin.on('closed', () => { helpWin = null; });
  if (typeof helpWin.removeMenu === 'function') { try { helpWin.removeMenu(); } catch (_) { /* ignore */ } }
}

function attachContentsPolicy(contents) {
  // 新窗口请求：同源（如读书卡预览）→ 应用内子窗口；外链 → 系统默认浏览器；其它丢弃
  contents.setWindowOpenHandler(({ url }) => {
    const u = String(url || '');
    if (u === 'about:blank') return { action: 'allow' };
    if (isInternal(u)) {
      if (/\/help\.html(?:[?#]|$)/.test(u)) openHelpWindow();
      else createChildWindow(u);
      return { action: 'deny' };
    }
    openExternalSafe(u);
    return { action: 'deny' };
  });

  // 当前窗口内的整页跳转：同源/本地页放行，外链交给系统浏览器，不把归墟窗口带离
  contents.on('will-navigate', (event, url) => {
    const u = String(url || '');
    if (isInternal(u) || u.startsWith('file://') || u === 'about:blank') return;
    event.preventDefault();
    openExternalSafe(u);
  });

  contents.on('will-attach-webview', (event) => { event.preventDefault(); });

  // 中文右键菜单（输入框：撤销/剪切/复制/粘贴/全选；链接：打开；普通：复制/刷新）
  contents.on('context-menu', (_e, p) => {
    const items = [];
    const u = String(p.linkURL || '');
    if (u) {
      if (u === 'about:blank') { /* 忽略 */ }
      else if (isInternal(u)) items.push({ label: '在新窗口打开', click: () => createChildWindow(u) });
      else if (/^https?:\/\//i.test(u) || /^mailto:/i.test(u)) items.push({ label: '在浏览器中打开链接', click: () => openExternalSafe(u) });
      if (items.length) items.push({ type: 'separator' });
    }
    if (p.isEditable) {
      const ef = p.editFlags || {};
      items.push(
        { label: '撤销', role: 'undo', enabled: ef.canUndo !== false },
        { label: '重做', role: 'redo', enabled: ef.canRedo !== false },
        { type: 'separator' },
        { label: '剪切', role: 'cut', enabled: ef.canCut !== false },
        { label: '复制', role: 'copy', enabled: ef.canCopy !== false },
        { label: '粘贴', role: 'paste', enabled: ef.canPaste !== false },
        { type: 'separator' },
        { label: '全选', role: 'selectAll', enabled: ef.canSelectAll !== false }
      );
    } else {
      if (p.selectionText && String(p.selectionText).trim()) {
        items.push({ label: '复制', role: 'copy' }, { type: 'separator' });
      }
      items.push({ label: '刷新', click: () => contents.reload() });
    }
    while (items.length && items[items.length - 1].type === 'separator') items.pop();
    if (!items.length) return;
    const owner = BrowserWindow.fromWebContents(contents) || win;
    Menu.buildFromTemplate(items).popup({ window: owner || undefined });
  });
}

/* ------------------------------------------------------------------ 应用菜单 */

function showAbout() {
  const opts = {
    type: 'info',
    title: '关于归墟',
    message: '归墟 · 本地知识库',
    detail: '桌面窗口 v' + app.getVersion() + '\n'
      + '归墟服务：' + BASE + '\n'
      + '开发者：' + DEV_NAME + ' · ' + DEV_URL + '\n'
      + '项目仓库：' + HOMEPAGE + '\n'
      + '© ' + COPYRIGHT + '\n'
      + '运行环境：Electron ' + process.versions.electron + ' · Chromium ' + process.versions.chrome + '\n'
      + '数据只保存在这台电脑上，不会上传。',
    buttons: ['好'],
    noLink: true,
  };
  if (win && !win.isDestroyed()) dialog.showMessageBox(win, opts);
  else dialog.showMessageBox(opts);
}

function openDataFolder() {
  const dir = path.resolve(__dirname, '..', 'app', 'data');
  shell.openPath(dir).then((err) => {
    if (err) dialog.showErrorBox('打不开数据文件夹', dir + '\n' + err);
  }).catch(() => {});
}

function buildMenu() {
  const viewItems = [
    { label: '刷新', accelerator: 'F5', click: (_i, w) => { if (w && !w.isDestroyed()) w.reload(); } },
    { label: '强制刷新（忽略缓存）', accelerator: 'CommandOrControl+F5', click: (_i, w) => { if (w && !w.isDestroyed()) w.reloadIgnoringCache(); } },
    { type: 'separator' },
    { label: '放大', role: 'zoomIn' },
    { label: '缩小', role: 'zoomOut' },
    { label: '实际大小', role: 'resetZoom' },
    { type: 'separator' },
    { label: '全屏', accelerator: 'F11', click: (_i, w) => { if (w && !w.isDestroyed()) w.setFullScreen(!w.isFullScreen()); } },
  ];
  if (IS_DEBUG) viewItems.push({ type: 'separator' }, { label: '开发者工具', accelerator: 'F12', click: (_i, w) => { if (w && !w.isDestroyed()) w.webContents.toggleDevTools(); } });

  const template = [
    {
      label: '文件(&F)',
      submenu: [
        { label: '重新载入首页', click: () => { if (win && !win.isDestroyed()) gotoApp(); } },
        { label: '在浏览器中打开', click: () => openExternalSafe(BASE + '/') },
        { label: '打开数据文件夹', click: openDataFolder },
        { type: 'separator' },
        { label: '退出', role: 'quit' },
      ],
    },
    {
      label: '编辑(&E)',
      submenu: [
        { label: '撤销', role: 'undo' },
        { label: '重做', role: 'redo' },
        { type: 'separator' },
        { label: '剪切', role: 'cut' },
        { label: '复制', role: 'copy' },
        { label: '粘贴', role: 'paste' },
        { label: '全选', role: 'selectAll' },
      ],
    },
    { label: '视图(&V)', submenu: viewItems },
    {
      label: '帮助(&H)',
      submenu: [
        { label: '使用手册', click: openHelpWindow },
        { label: '关于归墟', click: showAbout },
        { label: '说明文档（README）', click: () => shell.openPath(path.resolve(__dirname, 'README.md')).catch(() => {}) },
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

/* ------------------------------------------------------------------ 系统托盘（v0.28.7） */

function trayStatusText() {
  if (phase === 'online') {
    const host = BASE_URL.host;
    return '服务状态：已连接（' + host + '）';
  }
  if (phase === 'loading') return '服务状态：正在载入界面…';
  return '服务状态：未连接，正在重连…';
}

function trayMenuTemplate() {
  return [
    { label: '归墟 · 本地知识库', enabled: false },
    { label: trayStatusText(), enabled: false },
    { type: 'separator' },
    {
      label: '显示归墟窗口',
      click: () => { if (!quitting) bringToFront(); },
    },
    {
      label: '刷新界面',
      click: () => { if (win && !win.isDestroyed()) win.reload(); },
    },
    {
      label: '在浏览器中打开',
      click: () => openExternalSafe(BASE + '/'),
    },
    {
      label: '打开数据文件夹',
      click: openDataFolder,
    },
    { type: 'separator' },
    { label: '使用手册', click: openHelpWindow },
    { label: '关于归墟', click: showAbout },
    { type: 'separator' },
    {
      label: '退出归墟',
      click: () => quitByRequest(),
    },
  ];
}

function updateTrayMenuItemList() {
  trayMenuLabels = trayMenuTemplate().map((it) => (it.type === 'separator' ? '---' : it.label));
}

/** 重建托盘右键菜单 & 提示文字（服务状态变化时调用）。 */
function refreshTray() {
  if (!tray || (typeof tray.isDestroyed === 'function' && tray.isDestroyed())) return;
  const tpl = trayMenuTemplate();
  trayMenuLabels = tpl.map((it) => (it.type === 'separator' ? '---' : it.label));
  try { tray.setContextMenu(Menu.buildFromTemplate(tpl)); } catch (e) { log('tray setContextMenu failed:', e && e.message); }
  trayTip = '归墟 · 本地知识库' + (phase === 'online' ? '（运行中）' : '（连接中…）');
  try { tray.setToolTip(trayTip); } catch (_) { /* ignore */ }
  writeTrayProbe();
}

/** 测试钩子：GX_DESKTOP_TRAY_PROBE=<文件路径> 时把托盘状态写成 JSON，供自动化验收读取。 */
function writeTrayProbe() {
  const out = process.env.GX_DESKTOP_TRAY_PROBE;
  if (!out) return;
  try {
    fs.mkdirSync(path.dirname(out), { recursive: true });
    fs.writeFileSync(out, JSON.stringify({
      created: !!tray && !(typeof tray.isDestroyed === 'function' && tray.isDestroyed()),
      tooltip: trayTip,
      menu: trayMenuLabels,
      phase,
      icon: trayIconFile(),
      bounds: (() => { try { return tray.getBounds(); } catch (_) { return null; } })(),
    }, null, 2), 'utf8');
  } catch (e) {
    log('tray probe write failed:', e && e.message);
  }
}

/**
 * 托盘专用图标 tray-icon.png（32×32）：白色圆底 + 黑色螺旋（Logo 反白）。
 * 不用系统原图标：Logo 母版是纯黑螺旋，放在深色任务栏上几乎看不见；
 * 白底 + 黑螺旋在深色、浅色任务栏上都能看清（深底靠白圆，浅底靠黑线）。
 */
function trayIconFile() {
  const f = path.join(__dirname, 'tray-icon.png');
  return fs.existsSync(f) ? f : iconFile();
}

function trayImage() {
  let img = nativeImage.createFromPath(trayIconFile());
  if (img.isEmpty()) img = nativeImage.createFromPath(iconFile());
  if (process.platform !== 'win32' && !img.isEmpty()) img = img.resize({ width: 16, height: 16 });
  return img;
}

/**
 * v0.36.0 测试钩子：GX_DESKTOP_TRAY_QUIT_FILE=<文件路径> —— 该文件一出现，就调用托盘右键菜单「退出归墟」
 * 的同一个 click（与鼠标点菜单项完全等价），供自动化验收「托盘右键退出 → 安全退出」。
 * 正常使用不设此变量时本函数直接返回，无任何影响。
 */
function watchTrayQuitFile() {
  const trigger = process.env.GX_DESKTOP_TRAY_QUIT_FILE;
  if (!trigger) return;
  const timer = setInterval(() => {
    let hit = false;
    try { hit = fs.existsSync(trigger); } catch (_) { /* ignore */ }
    if (!hit) return;
    clearInterval(timer);
    try { fs.unlinkSync(trigger); } catch (_) { /* ignore */ }
    const item = trayMenuTemplate().find((m) => m && m.label === '退出归墟');
    log('tray menu click (test hook): 退出归墟');
    try { if (item && typeof item.click === 'function') item.click(); } catch (e) { log('tray quit hook failed:', e && e.message); }
  }, 200);
  if (timer.unref) timer.unref();
}

function createTray() {
  if (tray) return tray;
  try {
    tray = new Tray(trayImage());
    tray.on('click', () => { if (!quitting) bringToFront(); });         // 左键单击：显示/还原主窗口
    tray.on('double-click', () => { if (!quitting) bringToFront(); });
    tray.on('balloon-click', () => { if (!quitting) bringToFront(); });
    updateTrayMenuItemList();
    refreshTray();
    watchTrayQuitFile();
    log('tray created');
  } catch (e) {
    tray = null;
    log('tray create failed:', e && e.message);
  }
  return tray;
}

function destroyTray() {
  if (!tray) return;
  try { tray.destroy(); } catch (_) { /* ignore */ }
  tray = null;
}

/* ------------------------------------------------------------------ 主窗口 */

/**
 * v0.28.8：点窗口 ×（或 Alt+F4）只收起界面，不退出程序——后台服务、卷灵、定时任务、托盘图标都继续运行。
 * 真正退出只有三条路：托盘右键「退出归墟」、窗口菜单 文件→退出、卷灵右键「退出归墟」（--gx-quit）。
 */
function hideToTray() {
  if (!win || win.isDestroyed()) return;
  saveWindowStateNow();
  win.hide();
  if (!hideHintShown && tray && !(typeof tray.isDestroyed === 'function' && tray.isDestroyed())) {
    hideHintShown = true;
    if (process.platform === 'win32') {
      try {
        tray.displayBalloon({
          iconType: 'info',
          title: '归墟仍在后台运行',
          content: '窗口已收起；后台服务、卷灵和托盘图标都还在。左键单击托盘图标可重新打开，右键可退出。',
        });
      } catch (_) { /* 气泡不支持时忽略 */ }
    }
  }
  log('window close → hide to tray');
}

function createMainWindow() {
  loadWindowState();
  win = new BrowserWindow({
    x: winState.x,
    y: winState.y,
    width: winState.width,
    height: winState.height,
    minWidth: MIN_W,
    minHeight: MIN_H,
    show: false,
    title: APP_TITLE,
    icon: iconFile(),
    backgroundColor: '#F2F2F0',
    autoHideMenuBar: true,
    webPreferences: {
      preload: PRELOAD_JS,
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
    },
  });
  try { win.setMenuBarVisibility(false); } catch (_) { /* ignore */ }

  wireMainContents();

  win.once('ready-to-show', () => {
    if (!win || win.isDestroyed()) return;
    win.show();
    if (winState.maximized) win.maximize();
    startDebugShots();
  });
  win.on('resize', queueSaveWindowState);
  win.on('move', queueSaveWindowState);
  win.on('maximize', queueSaveWindowState);
  win.on('unmaximize', queueSaveWindowState);
  win.on('close', (event) => {
    // v0.28.8：非退出流程的关闭（点 × / Alt+F4）→ 拦下来只隐藏到托盘；退出流程（quitting）才真正关窗
    if (!quitting) {
      event.preventDefault();
      hideToTray();
      return;
    }
    saveWindowStateNow();
  });
  win.on('closed', () => {
    win = null;
    stopHealthLoop();
    for (const c of Array.from(childWins)) {
      try { if (!c.isDestroyed()) c.close(); } catch (_) { /* ignore */ }
    }
  });

  // 先显示本地等待页；健康检查通过后自动进入归墟界面
  showWaitPage('boot');
}

function bringToFront() {
  if (quitting) return;
  if (!win || win.isDestroyed()) {
    if (app.isReady()) createMainWindow();
    return;
  }
  if (win.isMinimized()) win.restore();
  if (!win.isVisible()) win.show();
  win.focus();
  if (phase === 'boot' || phase === 'offline') startHealthLoop(80);
}

/* ------------------------------------------------------------------ 提取问答（v0.30.0）
   正文工具栏「提取问答」：页面调 hideForExtract(pid) 隐藏主窗口 → 这里轮询服务端 launch-status
   （失败时兜底看插件进程是否还活着）→ 插件窗口关闭（提取完成）后自动 bringToFront 并通知页面 gx:extract-done。
   v0.40.0：页面启动「提取问答」时不再隐藏主界面（不调 hideForExtract）；本段 IPC / 轮询保留作兼容，不会被触发。 */
let extractWatch = null;      // { pid, timer, since, failures }

function stopExtractWatch() {
  if (extractWatch && extractWatch.timer) clearInterval(extractWatch.timer);
  extractWatch = null;
}
function extractPidAlive(pid) {
  try { process.kill(pid, 0); return true; } catch (e) { return !!(e && e.code === 'EPERM'); }
}
function queryExtractStatus(cb) {
  let done = false;
  const once = (v) => { if (!done) { done = true; cb(v); } };
  try {
    const req = http.get(BASE + '/api/v1/skills/qa_extract/launch-status', (res) => {
      let buf = '';
      res.setEncoding('utf8');
      res.on('data', (c) => { buf += c; });
      res.on('end', () => { try { once(JSON.parse(buf)); } catch (_) { once(null); } });
      res.on('error', () => once(null));
    });
    req.on('error', () => once(null));
    req.setTimeout(1500, () => { try { req.destroy(); } catch (_) { /* ignore */ } once(null); });
  } catch (_) { once(null); }
}
function finishExtractWatch(pid, why) {
  const w = extractWatch;
  const waited = w ? Math.round((Date.now() - w.since) / 1000) : 0;
  stopExtractWatch();
  log('extract watch done', JSON.stringify({ pid, why, waited_s: waited }));
  if (quitting) return;
  bringToFront();
  if (win && !win.isDestroyed() && win.webContents) {
    try { win.webContents.send('gx:extract-done', { pid, waited_s: waited, why }); } catch (_) { /* ignore */ }
  }
}
function startExtractWatch(pid) {
  stopExtractWatch();
  extractWatch = { pid, since: Date.now(), failures: 0, timer: null };
  const tick = () => {
    if (!extractWatch) return;
    queryExtractStatus((d) => {
      if (!extractWatch) return;
      if (d && d.ok) {
        extractWatch.failures = 0;
        const stPid = Number(d.pid) || 0;
        if (d.running === false && (!stPid || stPid === pid)) { finishExtractWatch(pid, 'exited'); return; }
        if (d.running === true && stPid && stPid !== pid) { finishExtractWatch(pid, 'replaced'); return; }
      } else {
        extractWatch.failures += 1;
        // 服务暂时不可达时兜底：连续失败后看插件进程是否还在（还开着就继续等，退出了就返回）
        if (extractWatch.failures >= 2 && !extractPidAlive(pid)) { finishExtractWatch(pid, 'gone'); return; }
      }
    });
  };
  extractWatch.timer = setInterval(tick, 700);
  setTimeout(tick, 700);
}

// v0.28.4：卷灵菜单「退出归墟」→ 优雅退出（窗口 close 照常保存大小位置；will-quit 清 running.json）
// v0.36.0：真正退出前先走安全退出流程（关插件技能 → 本地服务优雅停机 → 再退出窗口），见 gracefulShutdown()
function quitByRequest() {
  if (quitting) return;
  quitting = true;
  app.quit();
}

/* ------------------------------------------------------------------ 安全退出（v0.36.0）
   托盘右键「退出归墟」/ 窗口菜单 文件→退出 / 卷灵 --gx-quit：都先拦在 before-quit，
   依次做三件事后再真正 app.quit()：
     1) POST /api/v1/skills/plugins/close-all —— 让技能中心打开的插件（提取问答）正常关窗退出（Electron 走完
        window-all-closed → app.quit() → 清理读取助手），不是直接杀进程；
     2) POST /api/v1/system/shutdown —— 让本地归墟服务优雅停机（uvicorn should_exit → 停自动化/定时/阅读线程 → 关库）；
     3) 等服务进程真的退出（最多 9 秒；超时才兜底强杀服务进程并写日志）。
   BASE 不在本机（远程服务）时跳过 2/3；服务不可达 / 旧版接口 404 时也直接继续退出，不会卡住。 */
let shutdownReady = false;
let shutdownTask = null;

function isLocalBase() {
  const h = String(BASE_URL.hostname || '').toLowerCase();
  return h === '127.0.0.1' || h === 'localhost' || h === '::1' || h === '[::1]';
}

function httpJson(method, urlPath, body, timeoutMs) {
  return new Promise((resolve) => {
    let done = false;
    const finish = (v) => { if (!done) { done = true; resolve(v); } };
    try {
      const payload = (body === undefined || body === null) ? '' : JSON.stringify(body);
      const u = new URL(BASE + urlPath);
      const headers = { Accept: 'application/json' };
      if (payload) {
        headers['Content-Type'] = 'application/json';
        headers['Content-Length'] = Buffer.byteLength(payload);
      }
      const req = http.request({
        hostname: u.hostname, port: u.port || 80, path: u.pathname + u.search, method, headers,
      }, (res) => {
        let buf = '';
        res.setEncoding('utf8');
        res.on('data', (c) => { buf += c; });
        res.on('end', () => {
          let j = null;
          try { j = JSON.parse(buf); } catch (_) { /* ignore */ }
          finish({ status: res.statusCode, body: j });
        });
        res.on('error', () => finish(null));
      });
      req.on('error', () => finish(null));
      req.setTimeout(Math.max(200, Number(timeoutMs) || 4000), () => {
        try { req.destroy(); } catch (_) { /* ignore */ }
        finish(null);
      });
      if (payload) req.write(payload);
      req.end();
    } catch (_) {
      finish(null);
    }
  });
}

function waitServerExit(serverPid, timeoutMs) {
  return new Promise((resolve) => {
    const deadline = Date.now() + Math.max(500, Number(timeoutMs) || 9000);
    const tick = () => {
      if (serverPid && !extractPidAlive(serverPid)) { resolve('pid-gone'); return; }
      httpJson('GET', '/api/v1/health', null, 900).then((r) => {
        if (!r || r.status !== 200) { resolve('health-down'); return; }
        if (Date.now() >= deadline) {
          if (serverPid && extractPidAlive(serverPid)) {
            try {
              const { spawnSync } = require('child_process');
              spawnSync('taskkill', ['/F', '/T', '/PID', String(serverPid)], { windowsHide: true, timeout: 8000 });
            } catch (_) { /* ignore */ }
            log('safe exit: server did not stop in time, force killed pid', serverPid);
            resolve('force-killed');
            return;
          }
          resolve('timeout');
          return;
        }
        setTimeout(tick, 250);
      });
    };
    tick();
  });
}

async function gracefulShutdown() {
  const t0 = Date.now();
  log('safe exit: begin');
  stopExtractWatch();
  // 1) 安全关闭技能中心打开的插件窗口（提取问答等）
  const r1 = await httpJson('POST', '/api/v1/skills/plugins/close-all', {}, 9000);
  if (r1 && r1.status === 200) {
    log('safe exit: plugins', JSON.stringify({ closed: (r1.body || {}).closed, running: (r1.body || {}).running }));
  } else {
    log('safe exit: close-all unavailable', r1 ? r1.status : 'no-response');
  }
  // 2) 让本地归墟服务优雅停机，并等它真的退出（远程服务 / 旧版接口 404 时跳过等待）
  if (isLocalBase()) {
    const r2 = await httpJson('POST', '/api/v1/system/shutdown',
      { reason: 'desktop_exit', close_plugins: true }, 12000);
    if (r2 && r2.status === 200) {
      const pid = Number((r2.body || {}).pid) || 0;
      const how = await waitServerExit(pid, 9000);
      log('safe exit: server stopped', JSON.stringify({ how, pid }));
    } else {
      log('safe exit: shutdown endpoint unavailable', r2 ? r2.status : 'no-response');
    }
  }
  log('safe exit: done in', Date.now() - t0, 'ms');
}

function startGracefulShutdown() {
  if (shutdownTask) return shutdownTask;
  shutdownTask = gracefulShutdown()
    .catch((e) => { log('safe exit error:', e && e.message); })
    .then(() => {
      shutdownReady = true;
      try { app.quit(); } catch (_) { /* ignore */ }
    });
  return shutdownTask;
}

/* ------------------------------------------------------------------ 下载文件设置（v0.28.9 · 全局参数）
   页面（设置弹窗 / 附件区齿轮弹窗）保存下载设置后通过 preload 同步到这里；所有下载（单个附件、全部下载 ZIP）
   都经过 Electron 的 will-download：
     mode=ask    → 不设置保存路径，沿用系统「另存为」对话框（默认）；
     mode=folder → 直接保存到 dir（留空 = 系统默认「下载」文件夹），不存在自动创建；
                   conflict=rename 重名自动加 (1)(2)…，conflict=overwrite 覆盖同名文件；
     open=true   → 下载完成后在资源管理器中打开所在文件夹。 */
function normalizeDlPrefs(p) {
  const o = (p && typeof p === 'object') ? p : {};
  return {
    mode: o.mode === 'folder' ? 'folder' : 'ask',
    dir: typeof o.dir === 'string' ? o.dir.trim().slice(0, 500) : '',
    conflict: o.conflict === 'overwrite' ? 'overwrite' : 'rename',
    open: !!o.open,
  };
}

function dlSafeName(name) {
  const base = path.basename(String(name || '')).replace(/[\\/:*?"<>|\x00-\x1f]/g, '_').trim();
  return base && base !== '.' && base !== '..' ? base : '下载文件';
}

function dlTargetPath(dir, name, overwrite) {
  const base = dlSafeName(name);
  const first = path.join(dir, base);
  if (overwrite) return first;
  const ext = path.extname(base);
  const stem = base.slice(0, base.length - ext.length) || '下载文件';
  const exists = p => { try { return fs.existsSync(p); } catch (_) { return false; } };
  let target = first;
  let i = 1;
  while (exists(target) && i <= 9999) {
    target = path.join(dir, stem + ' (' + i + ')' + ext);
    i += 1;
  }
  return target;
}

function handleWillDownload(item) {
  try {
    // v0.41.0：附件右键「下载到本地（弹窗另存为）」——忽略全局下载设置，直接存到用户在「另存为」里选的位置
    if (pendingSaveAs) {
      const task = pendingSaveAs;
      pendingSaveAs = null;
      item.setSavePath(task.target);
      log('save-as → dialog', task.target);
      item.once('done', (_e, state) => {
        log('save-as done', state, task.target);
        task.resolve({ ok: state === 'completed', state: state || '', path: task.target });
      });
      return;
    }
    const p = normalizeDlPrefs(dlPrefs);
    const name = item.getFilename() || '下载文件';
    let target = '';
    if (p.mode === 'folder') {
      const dir = p.dir || app.getPath('downloads');
      try {
        fs.mkdirSync(dir, { recursive: true });
        target = dlTargetPath(dir, name, p.conflict === 'overwrite');
        item.setSavePath(target);
        log('download → folder', target);
      } catch (e) {
        target = '';
        log('download folder failed, fallback to ask dialog:', e && e.message);
      }
    } else {
      log('download → ask dialog', name);
    }
    item.once('done', (_e, state) => {
      log('download done', state, target || name);
      if (state === 'completed' && p.open) {
        let saved = target;
        if (!saved) { try { saved = item.getSavePath(); } catch (_) { saved = ''; } }
        if (saved) { try { shell.showItemInFolder(saved); } catch (_) { /* ignore */ } }
      }
    });
  } catch (e) {
    log('will-download handler failed:', e && e.message);
  }
}

/* ------------------------------------------------------------------ 调试截图（GX_DESKTOP_SHOT_DIR） */

function startDebugShots() {
  if (!SHOT_DIR) return;
  try { fs.mkdirSync(SHOT_DIR, { recursive: true }); } catch (_) { /* ignore */ }
  let n = 0;
  let busy = false;
  shotTimer = setInterval(async () => {
    if (!win || win.isDestroyed() || busy) return;
    busy = true;
    try {
      const img = await win.webContents.capturePage();
      const png = img.toPNG();
      if (png && png.length) {
        n += 1;
        fs.writeFileSync(path.join(SHOT_DIR, 'shot_' + String(n).padStart(2, '0') + '.png'), png);
        if (n === 1) {
          fs.writeFileSync(path.join(SHOT_DIR, 'first_meta.json'),
            JSON.stringify({ phase, url: win.webContents.getURL(), title: win.webContents.getTitle() }), 'utf8');
        }
      }
    } catch (_) { /* ignore */ }
    busy = false;
  }, SHOT_MS);
}

/* ------------------------------------------------------------------ 启动流程 */

const wantQuit = process.argv.includes(QUIT_ARG);
const gotLock = wantQuit
  ? app.requestSingleInstanceLock({ action: 'quit' })
  : app.requestSingleInstanceLock();
if (!gotLock) {
  // 已有窗口在跑：把自己关掉（已有实例会收到 second-instance：普通启动→提到前台；带 --gx-quit→退出）
  app.quit();
} else if (wantQuit) {
  // 带着「退出归墟」请求启动，但当前没有任何实例在跑：直接结束，绝不新开窗口
  app.quit();
} else {
  app.on('second-instance', (_e, argv, _wd, additionalData) => {
    const quitRequested = (additionalData && additionalData.action === 'quit')
      || (Array.isArray(argv) && argv.includes(QUIT_ARG));
    if (quitRequested) {
      log('second-instance → quit');
      quitByRequest();
      return;
    }
    log('second-instance → bringToFront');
    bringToFront();
  });

  app.on('web-contents-created', (_e, contents) => attachContentsPolicy(contents));

  app.whenReady().then(() => {
    if (process.platform === 'win32') app.setAppUserModelId(APP_ID);
    try {
      app.setAboutPanelOptions({
        applicationName: '归墟',
        applicationVersion: app.getVersion(),
        copyright: '© ' + COPYRIGHT + ' · ' + DEV_URL,
        authors: [DEV_NAME],
        website: HOMEPAGE,
      });
    } catch (_) { /* 部分平台不支持 setAboutPanelOptions，忽略 */ }
    buildMenu();
    createTray();                  // v0.28.7：通知栏托盘图标（图标 + 右键菜单）
    writeRunningMarker();          // 只有拿到单实例锁的这一个进程才写

    const ALLOW = new Set([
      'clipboard-read', 'clipboard-write', 'clipboard-sanitized-write',
      'fullscreen', 'notifications', 'media',
    ]);
    try {
      const { session } = require('electron');
      session.defaultSession.setPermissionRequestHandler((_wc, permission, callback) => callback(ALLOW.has(permission)));
      session.defaultSession.setPermissionCheckHandler((_wc, permission) => ALLOW.has(permission));
      // v0.28.9：下载文件设置（全局参数）——所有下载经 will-download 按页面同步的设置决定保存位置
      session.defaultSession.on('will-download', (_event, item) => handleWillDownload(item));
    } catch (e) {
      log('permission setup failed:', e && e.message);
    }

    ipcMain.handle('gx:info', () => ({
      base: BASE, state: phase, version: app.getVersion(), title: APP_TITLE, debug: IS_DEBUG,
    }));
    ipcMain.handle('gx:download-prefs', (_e, prefs) => {   // v0.28.9：页面同步全局下载设置
      dlPrefs = normalizeDlPrefs(prefs);
      log('download prefs', JSON.stringify(dlPrefs));
      return { ok: true, prefs: dlPrefs };
    });
    ipcMain.handle('gx:save-as', async (_e, opts) => {      // v0.41.0：附件右键「下载到本地（弹窗另存为）」
      const o = (opts && typeof opts === 'object') ? opts : {};
      let url = String(o.url || '');
      if (url.startsWith('/')) url = BASE + url;
      if (!url.startsWith(BASE + '/')) return { ok: false, reason: '只允许保存本机归墟服务里的附件' };
      const name = dlSafeName(o.filename || '');
      try {
        const dlg = await dialog.showSaveDialog(win || undefined, {
          title: '另存为',
          defaultPath: path.join(app.getPath('downloads'), name),
          buttonLabel: '保存',
        });
        if (dlg.canceled || !dlg.filePath) return { ok: false, canceled: true };
        return await new Promise((resolve) => {
          let done = false;
          const finish = (v) => { if (!done) { done = true; resolve(v); } };
          pendingSaveAs = { target: dlg.filePath, resolve: finish };
          try {
            win.webContents.downloadURL(url);
          } catch (err) {
            pendingSaveAs = null;
            finish({ ok: false, reason: String((err && err.message) || err) });
            return;
          }
          setTimeout(() => {
            if (pendingSaveAs && pendingSaveAs.resolve === finish) { pendingSaveAs = null; finish({ ok: false, reason: '保存超时' }); }
          }, 60000);
        });
      } catch (e) {
        return { ok: false, reason: String((e && e.message) || e) };
      }
    });
    ipcMain.handle('gx:open-workbuddy', async () => {      // v0.29.0：故障任务单 → 唤起 WorkBuddy 客户端
      try {
        await shell.openExternal('workbuddy://home');
        log('open workbuddy via protocol');
        return { ok: true, via: 'protocol' };
      } catch (e) {
        log('open workbuddy protocol failed:', e && e.message);
      }
      try {
        const { spawn } = require('child_process');
        const cands = [process.env.GX_WORKBUDDY_EXE, 'C:/Program Files/WorkBuddy/WorkBuddy.exe',
          'C:/Program Files/WorkBuddy/versions/5.13.2/WorkBuddy-app.exe'].filter(Boolean);
        for (const exe of cands) {
          if (!fs.existsSync(exe)) continue;
          const env = { ...process.env }; delete env.ELECTRON_RUN_AS_NODE; delete env.NODE_PATH;
          spawn(exe, [], { cwd: path.dirname(exe), env, detached: true, stdio: 'ignore' }).unref();
          log('open workbuddy via exe', exe);
          return { ok: true, via: 'exe' };
        }
      } catch (e2) {
        log('open workbuddy exe failed:', e2 && e2.message);
      }
      return { ok: false };
    });
    ipcMain.handle('gx:choose-folder', async () => {       // v0.28.9：设置里的「选择文件夹…」
      try {
        const opts = { title: '选择下载保存文件夹', properties: ['openDirectory', 'createDirectory'] };
        const r = (win && !win.isDestroyed()) ? await dialog.showOpenDialog(win, opts) : await dialog.showOpenDialog(opts);
        if (!r || r.canceled || !r.filePaths || !r.filePaths.length) return { ok: false, canceled: true, path: '' };
        return { ok: true, path: r.filePaths[0] };
      } catch (e) {
        return { ok: false, error: (e && e.message) || '选择文件夹失败' };
      }
    });
    ipcMain.handle('gx:choose-exe', async () => {          // v0.39.0：导航设置 › 快捷启动「选择…」——选要启动的程序
      try {
        const opts = {
          title: '选择要启动的程序',
          properties: ['openFile'],
          filters: [
            { name: '程序（.exe / .lnk / .bat / .cmd）', extensions: ['exe', 'lnk', 'bat', 'cmd', 'com'] },
            { name: '所有文件', extensions: ['*'] },
          ],
        };
        const r = (win && !win.isDestroyed()) ? await dialog.showOpenDialog(win, opts) : await dialog.showOpenDialog(opts);
        if (!r || r.canceled || !r.filePaths || !r.filePaths.length) return { ok: false, canceled: true, path: '' };
        return { ok: true, path: r.filePaths[0] };
      } catch (e) {
        return { ok: false, error: (e && e.message) || '选择程序失败' };
      }
    });
    ipcMain.on('gx:retry', async () => {
      if (!win || win.isDestroyed() || phase === 'online') return;
      stopHealthLoop();
      win.webContents.send('gx:retrying');
      const ok = await checkHealth();
      if (!win || win.isDestroyed()) return;
      if (ok) gotoApp(); else startHealthLoop(700);
    });
    // v0.30.0：正文工具栏「提取问答」——隐藏主界面，等插件窗口关闭（提取完成）后自动返回
    // v0.40.0：页面不再调用（启动插件不隐藏主界面），保留 handler 兼容旧页面
    ipcMain.handle('gx:hide-for-extract', (_e, opts) => {
      const pid = Number(opts && opts.pid) || 0;
      if (!win || win.isDestroyed()) return { ok: false, error: '主窗口不存在' };
      if (!pid) return { ok: false, error: '缺少插件进程号' };
      try { if (win.isMinimized()) win.restore(); } catch (_) { /* ignore */ }
      saveWindowStateNow();
      win.hide();
      startExtractWatch(pid);
      log('hide for extract, pid=' + pid);
      return { ok: true, pid };
    });

    createMainWindow();
    log('window created', JSON.stringify({ base: BASE, w: winState.width, h: winState.height }));
  });

  app.on('window-all-closed', () => { app.quit(); });
  app.on('activate', () => { if (!quitting && BrowserWindow.getAllWindows().length === 0) createMainWindow(); });
  // v0.28 起的约定不变：进入退出流程先置 quitting，窗口 close 不再拦成收起；顺手停掉提取问答的轮询与截图定时器
  app.on('before-quit', () => { quitting = true;
    stopExtractWatch();
    if (shotTimer) { clearInterval(shotTimer); shotTimer = null; }
  });
  // v0.36.0：所有退出路径（托盘「退出归墟」/ 窗口菜单 文件→退出 / --gx-quit）都先拦住，
  // 等安全退出流程（关插件 → 停服务 → 等服务进程真正退出）走完、shutdownReady 置真后，才放行第二次 app.quit()
  app.on('before-quit', (event) => {
    if (!shutdownReady) {
      event.preventDefault();
      startGracefulShutdown();
    }
  });
  app.on('will-quit', clearRunningMarker);
  app.on('will-quit', destroyTray);
}
