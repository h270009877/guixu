/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
// 「提取问答」桌面插件主进程（Electron）
// 职责：主窗口 / 拖拽捕捉覆盖层 / Python 助手子进程 / 调用本机归墟 8765 接口。
// 环境变量：GX_QA_BASE 归墟地址（默认 http://127.0.0.1:8765）、GX_QA_PYTHON Python 路径、GX_QA_USERDATA 用户数据目录。
'use strict';

const { app, BrowserWindow, ipcMain, screen, shell } = require('electron');
const path = require('path');
const fs = require('fs');
const http = require('http');
const { spawn } = require('child_process');
const readline = require('readline');

if (process.env.GX_QA_USERDATA) {
  try { app.setPath('userData', process.env.GX_QA_USERDATA); } catch (e) { /* ignore */ }
}

const BASE = (process.env.GX_QA_BASE || 'http://127.0.0.1:8765').replace(/\/+$/, '');
const PRELOAD = path.join(__dirname, 'preload.js');
const RUN_OVERLAY = process.argv.includes('--qa-overlay') || process.argv.some((a) => a.endsWith('capture.html'));

let mainWin = null;
let overlayWin = null;
let helper = null;
let capture = null;          // 捕捉会话 { overlay, timer, startedAt, startCursor, moved, hover, lay, maxMs }
let probeBusy = false;
let lastHoverKey = '';

// ---------------------------------------------------------------- 单实例锁（v0.37.0）
// 主窗口只允许一个：已经在运行时再启动（连点 / 手动双击启动脚本 / 其它入口）只把已有窗口提到前台，
// 不会再开出第二个「提取问答」窗口。覆盖层（overlay）由主实例内部创建，不参与这里的单实例锁。
const HAS_SINGLE_LOCK = RUN_OVERLAY ? true : app.requestSingleInstanceLock();
if (!HAS_SINGLE_LOCK) {
  try { app.quit(); } catch (e) { /* ignore */ }
} else if (!RUN_OVERLAY) {
  app.on('second-instance', () => {
    if (mainWin && !mainWin.isDestroyed()) {
      try {
        if (mainWin.isMinimized()) mainWin.restore();
        mainWin.show();
        mainWin.focus();
      } catch (e) { /* ignore */ }
    }
  });
}

// ---------------------------------------------------------------- 主程序退出自保（v0.36.0）
// 归墟服务 / 桌面主程序退出后，插件不能变成「孤儿窗口」：
//   · 曾经连上过归墟服务，之后连续 3 次健康检查失败（约 6 秒）→ 自动安全退出；
//   · 启动时见到桌面主程序运行标记 running.json（pid 存活），之后标记消失 / 进程结束连续 3 次 → 自动安全退出。
// 自动退出同样走 app.quit()：关窗 → window-all-closed → before-quit 清理读取助手 Python 子进程。
const HB_MS = 2000;
const HB_FAIL_MAX = 3;
const DESKTOP_MARKER = path.join(process.env.APPDATA || app.getPath('appData'), 'guixu-desktop', 'running.json');
let hbTimer = null;
let hbBusy = false;
let hbFail = 0;
let hbSeen = false;
let deskSeen = false;
let deskMiss = 0;
let autoQuitStarted = false;

function qaLog(line) {
  try { console.log('[gx-qa] ' + line); } catch (_) { /* ignore */ }
}

function pidAlive(pid) {
  try { process.kill(pid, 0); return true; } catch (e) { return !!(e && e.code === 'EPERM'); }
}

function desktopMarkerAlive() {
  try {
    const j = JSON.parse(fs.readFileSync(DESKTOP_MARKER, 'utf8'));
    const pid = Number(j && j.pid) || 0;
    return pid > 0 && pidAlive(pid);
  } catch (_) {
    return false;
  }
}

function autoQuitPlugin(why) {
  if (autoQuitStarted) return;
  autoQuitStarted = true;
  qaLog('主程序已退出，插件自动安全关闭：' + why);
  stopHeartbeat();
  if (capture) { try { clearInterval(capture.timer); } catch (_) { /* ignore */ } }
  if (helper && helper.proc) { try { helper.proc.kill(); } catch (_) { /* ignore */ } }
  try { app.quit(); } catch (_) { /* ignore */ }
}

function stopHeartbeat() {
  if (hbTimer) { clearInterval(hbTimer); hbTimer = null; }
}

function heartbeatTick() {
  if (autoQuitStarted || hbBusy) return;
  hbBusy = true;
  let finished = false;
  const done = () => { if (!finished) { finished = true; hbBusy = false; } };
  try {
    const req = http.get(BASE + '/api/v1/health', (res) => {
      res.resume();
      if (finished) return;
      if (res.statusCode === 200) { hbSeen = true; hbFail = 0; } else { hbFail += 1; }
      done();
      if (hbSeen && hbFail >= HB_FAIL_MAX) autoQuitPlugin('归墟服务已退出或无法连接');
    });
    req.on('error', () => {
      if (finished) return;
      hbFail += 1;
      done();
      if (hbSeen && hbFail >= HB_FAIL_MAX) autoQuitPlugin('归墟服务已退出或无法连接');
    });
    req.setTimeout(1500, () => {
      try { req.destroy(); } catch (_) { /* ignore */ }
      if (finished) return;
      hbFail += 1;
      done();
      if (hbSeen && hbFail >= HB_FAIL_MAX) autoQuitPlugin('归墟服务已退出或无法连接');
    });
  } catch (_) {
    hbFail += 1;
    done();
  }
  // 桌面主程序（归墟桌面端）运行标记：只有启动时见过（pid 存活）才跟踪
  const alive = desktopMarkerAlive();
  if (alive) {
    deskSeen = true;
    deskMiss = 0;
  } else if (deskSeen) {
    deskMiss += 1;
    if (deskMiss >= HB_FAIL_MAX) autoQuitPlugin('归墟桌面主程序已退出');
  }
}

function startHeartbeat() {
  if (hbTimer || autoQuitStarted) return;
  heartbeatTick();
  hbTimer = setInterval(heartbeatTick, HB_MS);
}

// ---------------------------------------------------------------- HTTP（调本机归墟）
function api(method, urlPath, body, timeoutMs = 20000) {
  return new Promise((resolve) => {
    let url;
    try { url = new URL(BASE + urlPath); } catch (e) {
      resolve({ ok: false, status: 0, error: 'bad_base', message: '归墟地址不合法：' + BASE });
      return;
    }
    const data = body === undefined || body === null ? null : Buffer.from(JSON.stringify(body), 'utf8');
    const req = http.request({
      hostname: url.hostname, port: url.port || 80, path: url.pathname + url.search, method,
      headers: Object.assign({ Accept: 'application/json' }, data ? { 'Content-Type': 'application/json', 'Content-Length': data.length } : {}),
    }, (res) => {
      const chunks = [];
      res.on('data', (c) => chunks.push(c));
      res.on('end', () => {
        let payload = null;
        try { payload = JSON.parse(Buffer.concat(chunks).toString('utf8')); } catch (e) { payload = null; }
        if (res.statusCode >= 200 && res.statusCode < 300 && payload) {
          resolve({ ok: true, status: res.statusCode, data: payload });
        } else {
          const errObj = payload && payload.error && typeof payload.error === 'object' ? payload.error : {};
          resolve({
            ok: false, status: res.statusCode, payload,
            error: errObj.code || 'http_' + res.statusCode,
            message: errObj.message || ('归墟返回了 ' + res.statusCode + ' 错误'),
          });
        }
      });
    });
    req.on('error', (e) => resolve({
      ok: false, status: 0, error: 'unreachable',
      message: '连不上归墟服务（' + BASE + '）。请先启动归墟，再重试。' + (e && e.code ? '（' + e.code + '）' : ''),
    }));
    req.setTimeout(timeoutMs, () => { req.destroy(new Error('timeout')); });
    if (data) req.write(data);
    req.end();
  });
}

// ---------------------------------------------------------------- Python 助手
function resolvePython() {
  // 插件位于 归墟/plugins/qa-extract（v0.34 起）：归墟根目录在两级之上；同时兼容旧的 归墟/提取问答插件 布局
  const projRoot = path.resolve(__dirname, '..', '..');
  const cands = [
    process.env.GX_QA_PYTHON,
    path.join(projRoot, 'app', '.venv', 'Scripts', 'python.exe'),
    path.join(projRoot, 'app', '.venv', 'bin', 'python'),
    path.join(__dirname, '..', 'app', '.venv', 'Scripts', 'python.exe'),
    path.join(__dirname, '..', 'app', '.venv', 'bin', 'python'),
  ].filter(Boolean);
  for (const c of cands) { try { if (fs.existsSync(c)) return c; } catch (e) { /* ignore */ } }
  return 'python';
}

class Helper {
  constructor() {
    this.proc = null;
    this.pending = new Map();
    this.seq = 0;
    this.ready = false;
    this.lastErr = '';
    this.python = resolvePython();
    this.script = path.join(__dirname, 'helper', 'qa_helper.py');
  }

  start() {
    if (this.proc) return;
    try {
      this.proc = spawn(this.python, [this.script], { stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true });
    } catch (e) {
      this.lastErr = String(e && e.message || e);
      this.ready = false;
      setTimeout(() => this.start(), 2500);
      return;
    }
    this.ready = true;
    this.proc.stderr.on('data', (d) => { this.lastErr = String(d).slice(-300); });
    const rl = readline.createInterface({ input: this.proc.stdout });
    rl.on('line', (line) => {
      let msg;
      try { msg = JSON.parse(line); } catch (e) { return; }
      const p = this.pending.get(msg.id);
      if (p) {
        this.pending.delete(msg.id);
        clearTimeout(p.timer);
        p.resolve(msg);
      }
    });
    this.proc.on('exit', () => {
      this.ready = false;
      this.proc = null;
      for (const [, p] of this.pending) { clearTimeout(p.timer); p.resolve({ ok: false, error: 'helper_died', message: '窗口读取助手已退出，正在重启：' + this.lastErr }); }
      this.pending.clear();
      setTimeout(() => this.start(), 1200);
    });
  }

  call(cmd, args = {}, timeoutMs = 30000) {
    return new Promise((resolve) => {
      if (!this.proc || !this.ready) {
        resolve({ ok: false, error: 'helper_down', message: '窗口读取助手尚未就绪' });
        return;
      }
      const id = ++this.seq;
      const timer = setTimeout(() => {
        this.pending.delete(id);
        resolve({ ok: false, error: 'helper_timeout', message: '窗口读取超时，请重试' });
      }, timeoutMs);
      this.pending.set(id, { resolve, timer });
      try {
        this.proc.stdin.write(JSON.stringify(Object.assign({ id, cmd }, args)) + '\n');
      } catch (e) {
        clearTimeout(timer);
        this.pending.delete(id);
        resolve({ ok: false, error: 'helper_write', message: String(e && e.message || e) });
      }
    });
  }
}

function ownHwnds() {
  const out = [];
  try {
    for (const w of BrowserWindow.getAllWindows()) {
      if (w.isDestroyed()) continue;
      try {
        const buf = w.getNativeWindowHandle();
        const h = buf.length >= 8 ? Number(buf.readBigUInt64LE(0)) : buf.readUInt32LE(0);
        if (h && Number.isSafeInteger(h)) out.push(h);
      } catch (e) { /* ignore */ }
    }
  } catch (e) { /* ignore */ }
  return out;
}

function excludeSet() {
  return { exclude_pids: [process.pid], exclude_hwnds: ownHwnds() };
}

// ---------------------------------------------------------------- 分类与标签（轻量关键词规则）
const CATEGORY_RULES = [
  ['视觉设计', ['设计', '排版', '海报', '主图', '详情页', '配色', '构图', '渲染', '建模', 'Photoshop', '3D', 'OC渲染', '电商', 'KV', '字体', 'logo', '摄影', '修图', '模特', '包装', '展陈', '白模', '材质', '灯光', '视觉']],
  ['AI 与提示词', ['提示词', 'prompt', 'DeepSeek', 'GPT', 'ChatGPT', '豆包', '元宝', 'Kimi', '通义', '大模型', '模型', '智能体', 'Agent', 'AI', 'AIGC', 'RAG', '微调', 'token']],
  ['编程与技术', ['代码', '接口', 'API', 'Python', 'JavaScript', '数据库', 'SQL', '部署', '架构', '工程', 'bug', '插件', '脚本', '前端', '后端', 'Git', '服务器', '程序', '开发', '技术']],
  ['知识管理', ['知识库', '归墟', '活知识', '笔记', '整理', '归档', '标签', '索引', '检索', '分类', '知识原子', '摘录', '知识管理']],
  ['商业与运营', ['客户', '报价', '合同', '项目', '运营', '增长', '品牌', '营销', '销售', '预算', '成本', '利润', '投放', '订单', '商业']],
  ['职场与写作', ['汇报', '周报', '邮件', '文案', '简历', '面试', '会议', '总结', '报告', '方案', 'PPT', '演示', '写作']],
  ['健康与生活', ['健康', '减脂', '减肥', '饮食', '睡眠', '运动', '体重', '血压', '血糖', '体检', '脂肪肝', '湿气', '养生', '食谱']],
];
const TAG_RULES = CATEGORY_RULES;

function classify(q, a) {
  const hay = String(q || '') + '\n' + String(a || '');
  const low = hay.toLowerCase();
  let best = null;
  const matchedAny = [];
  for (const [cat, kws] of CATEGORY_RULES) {
    let score = 0;
    const hits = [];
    for (const kw of kws) {
      const k = kw.toLowerCase();
      let idx = low.indexOf(k);
      let cnt = 0;
      while (idx !== -1 && cnt < 6) { cnt += 1; idx = low.indexOf(k, idx + k.length); }
      if (cnt > 0) { score += cnt; hits.push(kw); }
    }
    if (hits.length) matchedAny.push.apply(matchedAny, hits.filter((h) => h.length >= 2));
    if (score > 0 && (!best || score > best.score)) best = { cat, score, hits };
  }
  const category = best ? best.cat : '其他';
  const tags = [];
  for (const h of matchedAny) {
    const t = h.replace(/^[A-Za-z]/, (c) => c.toUpperCase());
    if (tags.indexOf(t) === -1) tags.push(t);
    if (tags.length >= 4) break;
  }
  return { category, tags };
}

function normForDup(s) {
  return String(s || '').replace(/\r\n?/g, '\n').replace(/[\u200b-\u200f\u2060\ufeff]/g, '')
    .split('\n').map((l) => l.replace(/[ \t\u00a0\u3000]+/g, ' ').trim()).filter(Boolean).join('\n');
}

function buildPairs(rawPairs, winInfo) {
  const out = [];
  const seen = new Set();
  (rawPairs || []).forEach((p) => {
    const q = String(p && p.question || '').trim();
    const a = String(p && p.answer || '').trim();
    if (!q || !a) return;
    const key = normForDup(q) + '\u001f' + normForDup(a);
    if (seen.has(key)) return;          // 同一窗口里重复出现的同组问答只留一条
    seen.add(key);
    const cls = classify(q, a);
    out.push({
      qid: 'q' + (out.length + 1), question: q, answer: a,
      time: String(p && p.time || ''),
      category: cls.category, tags: cls.tags,
      chars: { question: q.length, answer: a.length },
      source: { window_title: winInfo.title || '', app: winInfo.app || '', hwnd: winInfo.hwnd || 0 },
      attachments: [],            // v0.33.0：这一轮问答生成的文件（见 detectFiles）
      archived: false, archivedItemId: '',
    });
  });
  return out;
}

// 生成文件检测（v0.33.0；v0.34 起支持 TXT/JSON/BAT 等）：读取问答之后，同步找出「问答过程中生成的文件」并归属到对应问答
async function detectFiles(pairs, win) {
  const ask = pairs.map((p) => ({ question: p.question, answer: p.answer, time: p.time || '' }));
  const det = await helper.call('detect_files', {
    pairs: ask,
    window: { title: win.title || '', app: win.app || '', exe: win.exe || '', hwnd: win.hwnd || 0 },
  }, 18000);
  if (det && det.ok && Array.isArray(det.by_index)) {
    det.by_index.forEach((lst, i) => {
      const p = pairs[i];
      if (!p || !Array.isArray(lst)) return;
      p.attachments = lst.map((a) => Object.assign({}, a, { selected: true }));
    });
    return {
      ok: true, stats: det.stats || {}, unmatched: det.unmatched || [], missing: det.missing || [],
      notes: det.notes || [], roots: det.roots || [], elapsed_ms: det.elapsed_ms || 0,
    };
  }
  // 检测失败不影响问答本身：把原因放进 files.error / notes，界面给出温和提示
  return {
    ok: false, error: (det && det.error) || 'detect_failed',
    message: (det && det.message) || '检测生成文件时出了点问题（不影响问答读取）',
    stats: {}, unmatched: [], missing: [], notes: [(det && det.message) || '检测生成文件失败（不影响问答读取）'],
    roots: [], elapsed_ms: (det && det.elapsed_ms) || 0,
  };
}

async function lockAndExtract(hwnd) {
  const list = await helper.call('list_windows', excludeSet(), 8000);
  let win = null;
  if (list && list.ok) win = (list.windows || []).find((w) => Number(w.hwnd) === Number(hwnd));
  if (!win) {
    return { ok: false, error: 'window_gone', message: '这个窗口已经关闭或隐藏了，请重新捕捉一个窗口。' };
  }
  const t0 = Date.now();
  // v0.37.0：读取超时 16s → 60s（长会话辅助功能树大，首次读取会慢；配套 helper 里也放宽了）
  const r = await helper.call('extract_qa', { hwnd: Number(hwnd), timeout: 60 }, 80000);
  if (!r || !r.ok) {
    return { ok: false, error: (r && r.error) || 'extract_failed', message: (r && r.message) || '读取窗口内容失败，请点「重新读取」再试一次。', window: win };
  }
  const pairs = buildPairs(r.pairs, win);
  // 同步检测：问答读出后立刻找「问答过程中生成的文件」，并归属到产生它的那轮问答
  const files = await detectFiles(pairs, win);
  return {
    ok: true, window: win, pairs, method: r.method, blocks: r.blocks || 0,
    files: files,
    elapsed_ms: Date.now() - t0, extracted_at: new Date().toISOString(),
  };
}

// ---------------------------------------------------------------- 捕捉会话（把标记拖到目标窗口）
function getLayout() {
  const displays = screen.getAllDisplays();
  const scale = screen.getPrimaryDisplay().scaleFactor || 1;
  const x = Math.min.apply(null, displays.map((d) => d.bounds.x));
  const y = Math.min.apply(null, displays.map((d) => d.bounds.y));
  const r = Math.max.apply(null, displays.map((d) => d.bounds.x + d.bounds.width));
  const b = Math.max.apply(null, displays.map((d) => d.bounds.y + d.bounds.height));
  return { x, y, w: r - x, h: b - y, scale };
}

function toLocalDip(lay, px, py) {
  return { x: px / lay.scale - lay.x, y: py / lay.scale - lay.y };
}

function winToLocalDip(lay, w) {
  const a = toLocalDip(lay, w.x, w.y);
  const b = toLocalDip(lay, w.x + w.w, w.y + w.h);
  return { x: a.x, y: a.y, w: b.x - a.x, h: b.y - a.y };
}

function hitTest(windows, cx, cy) {
  for (const w of windows || []) {
    if (cx >= w.x && cx <= w.x + w.w && cy >= w.y && cy <= w.y + w.h) return w;
  }
  return null;
}

async function beginCapture() {
  if (capture) return { ok: true, already: true };
  if (!helper || !helper.ready) return { ok: false, error: 'helper_down', message: '窗口读取助手还没准备好，请稍等一秒再试。' };
  if (!mainWin || mainWin.isDestroyed()) return { ok: false, error: 'no_window', message: '主窗口不可用' };
  const lay = getLayout();
  const overlay = new BrowserWindow({
    x: lay.x, y: lay.y, width: lay.w, height: lay.h,
    transparent: true, frame: false, show: false, resizable: false, movable: false,
    minimizable: false, maximizable: false, fullscreenable: false, skipTaskbar: true,
    alwaysOnTop: true, hasShadow: false, roundedCorners: false, backgroundColor: '#00000000',
    webPreferences: { preload: PRELOAD, contextIsolation: true, nodeIntegration: false, sandbox: false, additionalArguments: ['--qa-overlay'] },
  });
  overlayWin = overlay;
  try { overlay.setAlwaysOnTop(true, 'screen-saver'); } catch (e) { /* ignore */ }
  try { overlay.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true }); } catch (e) { /* ignore */ }
  await overlay.loadFile(path.join(__dirname, 'renderer', 'capture.html'));
  overlay.show();
  // Windows 下创建时给的超屏尺寸会被压回主屏工作区，show 之后再用 setBounds 撑满整个虚拟桌面
  try { overlay.setBounds({ x: lay.x, y: lay.y, width: lay.w, height: lay.h }); } catch (e) { /* ignore */ }
  overlay.focus();

  capture = { overlay, startedAt: Date.now(), startCursor: null, moved: false, armed: false, hover: null, lay, maxMs: 90000, done: false };
  mainWin.hide();

  const tick = async () => {
    if (!capture || capture.done) return;
    if (Date.now() - capture.startedAt > capture.maxMs) { finishCapture({ ok: false, error: 'timeout', message: '捕捉超时，已取消。' }); return; }
    if (probeBusy) return;
    probeBusy = true;
    try {
      const probe = await helper.call('drag_probe', excludeSet(), 3000);
      if (!capture || capture.done) return;
      if (!probe || !probe.ok) return;
      const cur = probe.cursor || [0, 0];
      if (!capture.startCursor) capture.startCursor = { x: cur[0], y: cur[1] };
      const dist = Math.hypot(cur[0] - capture.startCursor.x, cur[1] - capture.startCursor.y);
      if (dist > 10) capture.moved = true;
      const hit = hitTest(probe.windows, cur[0], cur[1]);
      capture.hover = hit;
      const lay2 = capture.lay;
      const focus = hit ? winToLocalDip(lay2, hit) : null;
      const cLocal = toLocalDip(lay2, cur[0], cur[1]);
      const key = (hit ? hit.hwnd : 0) + '|' + Math.round(cLocal.x / 4) + '|' + Math.round(cLocal.y / 4);
      if (key !== lastHoverKey) {
        lastHoverKey = key;
        if (!capture.overlay.isDestroyed()) {
          capture.overlay.webContents.send('qa:hover', {
            valid: !!hit, cursor: cLocal, focus: focus,
            window: hit ? { hwnd: hit.hwnd, title: hit.title, app: hit.app } : null,
          });
        }
      }
      const elapsed = Date.now() - capture.startedAt;
      if (probe.button_down) capture.armed = true;   // 先见到“按下”才算一次拖拽，避免开窗瞬间被当成松手
      if (!probe.button_down && capture.armed && elapsed > 90) {
        if (!capture.moved) {
          finishCapture({ ok: false, error: 'short_drag', message: '把捕捉标记按住拖到目标窗口上再松开（不要只是点一下）。' });
        } else if (hit) {
          finishCapture({ ok: true, window: { hwnd: hit.hwnd, title: hit.title, app: hit.app, exe: hit.exe, x: hit.x, y: hit.y, w: hit.w, h: hit.h } });
        } else {
          finishCapture({ ok: false, error: 'no_window', message: '松手的位置没有可锁定的窗口，请把标记拖到目标窗口内部再松开。' });
        }
      }
    } catch (e) { /* 下一次再试 */ } finally { probeBusy = false; }
  };
  capture.timer = setInterval(tick, 70);
  return { ok: true };
}

function finishCapture(result) {
  if (!capture || capture.done) return;
  capture.done = true;
  clearInterval(capture.timer);
  const ov = capture.overlay;
  const sess = capture;
  capture = null;
  lastHoverKey = '';
  try { if (ov && !ov.isDestroyed()) ov.destroy(); } catch (e) { /* ignore */ }
  if (overlayWin === ov) overlayWin = null;
  if (mainWin && !mainWin.isDestroyed()) {
    mainWin.show();
    mainWin.focus();
    mainWin.webContents.send('qa:capture-result', result);
  }
  return sess;
}

function cancelCapture(reason, message) {
  if (!capture) return { ok: true };
  finishCapture({ ok: false, error: reason || 'cancel', message: message || '已取消捕捉。' });
  return { ok: true };
}

// ---------------------------------------------------------------- 窗口
function createMainWindow() {
  const display = screen.getPrimaryDisplay();
  const wa = display.workArea;
  const width = Math.min(1060, Math.max(940, wa.width - 80));
  const height = Math.min(760, Math.max(640, wa.height - 80));
  mainWin = new BrowserWindow({
    width, height,
    x: Math.round(wa.x + (wa.width - width) / 2), y: Math.round(wa.y + (wa.height - height) / 2),
    minWidth: 900, minHeight: 620,
    show: false, backgroundColor: '#F2F2F0',
    title: '提取问答',
    autoHideMenuBar: true,
    titleBarStyle: 'hidden',
    titleBarOverlay: { color: '#F4F4F1', symbolColor: '#1B1B19', height: 52 },
    webPreferences: { preload: PRELOAD, contextIsolation: true, nodeIntegration: false, sandbox: false },
  });
  mainWin.loadFile(path.join(__dirname, 'renderer', 'index.html'));
  mainWin.once('ready-to-show', () => { if (mainWin) mainWin.show(); });
  mainWin.on('closed', () => { mainWin = null; });
}

// ---------------------------------------------------------------- IPC
function registerIpc() {
  ipcMain.handle('qa:app-info', () => ({
    ok: true, base: BASE, python: helper ? helper.python : '', helperReady: !!(helper && helper.ready),
    version: app.getVersion(), electron: process.versions.electron, platform: process.platform,
  }));

  ipcMain.handle('qa:targets', async () => {
    const r = await api('GET', '/api/v1/qa/targets', null, 6000);
    if (r.ok) return { ok: true, data: r.data };
    return { ok: false, error: r.error, message: r.message };
  });

  // v0.37.1：读取时助手可能会把目标窗口临时带到前台（Chromium 窗口被挡住时读不出正文），读完把本窗口再拉回前面
  const refocusMain = () => { try { if (mainWin && !mainWin.isDestroyed()) { mainWin.show(); mainWin.focus(); } } catch (_) { /* ignore */ } };
  ipcMain.handle('qa:lock', async (event, hwnd) => { const r = await lockAndExtract(hwnd); refocusMain(); return r; });
  ipcMain.handle('qa:refresh', async (event, hwnd) => { const r = await lockAndExtract(hwnd); refocusMain(); return r; });
  ipcMain.handle('qa:activate', async (event, hwnd) => helper.call('activate', { hwnd: Number(hwnd) }, 5000));
  ipcMain.handle('qa:list-windows', async () => helper.call('list_windows', excludeSet(), 8000));

  ipcMain.handle('qa:check', async (event, payload) => {
    const r = await api('POST', '/api/v1/qa/check', payload, 8000);
    if (r.ok) return { ok: true, data: r.data };
    return { ok: false, error: r.error, message: r.message };
  });

  ipcMain.handle('qa:archive', async (event, payload) => {
    const r = await api('POST', '/api/v1/qa/archive', payload, 60000);
    if (r.ok) return { ok: true, data: r.data };
    return { ok: false, error: r.error, message: r.message, retryable: r.error !== 'bad_origin' };
  });

  ipcMain.handle('qa:begin-capture', async () => beginCapture());
  ipcMain.handle('qa:cancel-capture', async () => cancelCapture('cancel', '已取消捕捉。'));
  ipcMain.handle('qa:open-external', async (event, url) => {
    try {
      if (typeof url === 'string' && /^https?:\/\//i.test(url)) { shell.openExternal(url); return { ok: true }; }
    } catch (e) { /* ignore */ }
    return { ok: false };
  });

  ipcMain.on('qa:overlay-cancel', () => cancelCapture('cancel', '已取消捕捉。'));
  ipcMain.on('qa:overlay-ready', () => {
    if (capture && capture.overlay && !capture.overlay.isDestroyed()) {
      capture.overlay.webContents.send('qa:hover', { valid: false, cursor: null, focus: null, window: null });
    }
  });
  ipcMain.on('qa:overlay-dblclick', () => {
    // 在覆盖层上双击空白处也可取消（容错）
    cancelCapture('cancel', '已取消捕捉。');
  });
}

app.whenReady().then(() => {
  if (RUN_OVERLAY || !HAS_SINGLE_LOCK) return;   // 覆盖层 / 抢不到单实例锁的重复实例都不建窗口
  helper = new Helper();
  helper.start();
  registerIpc();
  createMainWindow();
  startHeartbeat();             // v0.36.0：盯住归墟服务 / 桌面主程序，任一退出即自动安全关闭
});

app.on('window-all-closed', () => {
  if (helper && helper.proc) { try { helper.proc.kill(); } catch (e) { /* ignore */ } }
  app.quit();
});
app.on('before-quit', () => {
  stopHeartbeat();
  if (capture) { try { clearInterval(capture.timer); } catch (e) { /* ignore */ } }
  if (helper && helper.proc) { try { helper.proc.kill(); } catch (e) { /* ignore */ } }
});
