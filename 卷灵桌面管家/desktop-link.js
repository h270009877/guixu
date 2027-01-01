/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
// 卷灵桌面管家 · 主程序（归墟独立桌面窗口）联动（v0.28.3）
// 规则：
//   1) 主程序（归墟桌面端 / Electron 独立窗口）全局只允许一个窗口 —— 它自身有单实例锁；
//   2) 双击卷灵只拉起这唯一窗口：已经开着就不再新建，而是让已有窗口走 second-instance 提到最前，
//      同时告诉调用方 already=true，由卷灵提示「软件已打开」；
//   3) 是否已打开：读桌面端写在 userData 里的 running.json（pid），再用 process.kill(pid, 0) 确认进程还活着
//      （崩溃残留的旧标记会因 pid 不存在被判为未运行）。
'use strict';

const fs = require('fs');
const path = require('path');
const { spawn } = require('child_process');

const DESKTOP_DIR_NAME = '归墟桌面端';
const QUIT_ARG = '--gx-quit';   // v0.28.4：让已运行的桌面端优雅退出的启动参数（见 归墟桌面端/main.js 的 second-instance）
const DEFAULT_QUIT_WAIT_MS = 8000;
const DEFAULT_QUIT_POLL_MS = 150;

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function desktopDirOf(appDir) {
  return path.join(appDir, '..', DESKTOP_DIR_NAME);
}

function exeName(platform) {
  return platform === 'win32' ? 'electron.exe' : 'electron';
}

function desktopLayout(appDir, platform = process.platform) {
  const dir = desktopDirOf(appDir);
  const exe = path.join(dir, 'node_modules', 'electron', 'dist', exeName(platform));
  return { dir, exe };
}

/** 桌面端未就位时给出原因，就位返回空串。 */
function desktopMissingReason(appDir, platform = process.platform) {
  const { dir, exe } = desktopLayout(appDir, platform);
  if (!fs.existsSync(dir)) return '没找到归墟桌面窗口目录：' + dir;
  if (!fs.existsSync(exe)) return '没找到归墟桌面窗口运行环境（Electron）：' + exe;
  if (!fs.existsSync(path.join(dir, 'main.js'))) return '归墟桌面窗口缺少 main.js：' + dir;
  return '';
}

/** 桌面端的 userData 目录（与归墟桌面端/main.js 的 GX_DESKTOP_USERDATA 约定保持一致）。 */
function userDataDir(env = process.env, platform = process.platform) {
  if (env.GX_DESKTOP_USERDATA) return path.resolve(env.GX_DESKTOP_USERDATA);
  if (platform === 'win32') {
    const appData = env.APPDATA || '';
    return appData ? path.join(appData, 'guixu-desktop') : '';
  }
  const home = env.HOME || '';
  return home ? path.join(home, '.config', 'guixu-desktop') : '';
}

function pidAlive(pid, killFn = (p, s) => process.kill(p, s)) {
  try {
    killFn(pid, 0);
    return true;
  } catch (e) {
    // EPERM：进程存在但当前用户无权发信号，也算活着
    return !!(e && e.code === 'EPERM');
  }
}

/** 返回正在运行的主程序 pid；没运行（无标记 / 标记损坏 / 进程已不存在）返回 0。 */
function runningPid(opts = {}) {
  const env = opts.env || process.env;
  const platform = opts.platform || process.platform;
  const killFn = opts.killFn || ((p, s) => process.kill(p, s));
  const dir = userDataDir(env, platform);
  if (!dir) return 0;
  try {
    const j = JSON.parse(fs.readFileSync(path.join(dir, 'running.json'), 'utf8'));
    const pid = Number(j && j.pid);
    if (!Number.isInteger(pid) || pid <= 0 || pid === process.pid) return 0;
    return pidAlive(pid, killFn) ? pid : 0;
  } catch (_) {
    return 0;
  }
}

/**
 * 双击卷灵 / 菜单「打开归墟」时调用：
 *   - 已打开：仍向桌面端发一次启动（触发它的 single-instance → second-instance 把现有窗口提到最前），返回 already=true；
 *   - 未打开：正常启动唯一的主窗口，返回 already=false；
 *   - 桌面端缺失 / 启动异常：返回 ok=false 与原因。
 */
function openMainWindow(opts = {}) {
  const appDir = opts.appDir || path.join(__dirname);
  const env = Object.assign({}, opts.env || process.env);
  const platform = opts.platform || process.platform;
  const spawnFn = opts.spawnFn || spawn;
  const missing = desktopMissingReason(appDir, platform);
  if (missing) return Promise.resolve({ ok: false, already: false, reason: missing });

  const alivePid = runningPid({ env, platform, killFn: opts.killFn });
  const { dir, exe } = desktopLayout(appDir, platform);
  // 子进程不继承这两个变量：ELECTRON_RUN_AS_NODE=1 会让 Electron 变成普通 Node 进程
  delete env.ELECTRON_RUN_AS_NODE;
  delete env.NODE_PATH;
  try {
    const child = spawnFn(exe, [dir], { cwd: dir, env, detached: true, stdio: 'ignore', windowsHide: false });
    if (child && typeof child.on === 'function') child.on('error', () => {});
    if (child && typeof child.unref === 'function') child.unref();
  } catch (e) {
    return Promise.resolve({ ok: false, already: !!alivePid, reason: '启动归墟失败：' + ((e && e.message) || e) });
  }
  return Promise.resolve(alivePid
    ? { ok: true, already: true, pid: alivePid }
    : { ok: true, already: false });
}

/**
 * 卷灵菜单「退出归墟」（v0.28.4）：让唯一的主窗口优雅退出（桌面端保存窗口大小位置并清理 running.json）。
 *   - 主窗口没在运行：返回 { ok:true, running:false, closed:false }（不启动新窗口）；
 *   - 在运行：带 --gx-quit 拉起一次桌面端（拿不到单实例锁即退），已运行的实例会在 second-instance 里
 *     app.quit()；这里轮询 pid 直到进程真正消失或超时。
 */
async function closeMainWindow(opts = {}) {
  const appDir = opts.appDir || __dirname;
  const env = Object.assign({}, opts.env || process.env);
  const platform = opts.platform || process.platform;
  const killFn = opts.killFn || ((p, s) => process.kill(p, s));
  const spawnFn = opts.spawnFn || spawn;
  const waitMs = Number.isFinite(opts.waitMs) ? opts.waitMs : DEFAULT_QUIT_WAIT_MS;
  const pollMs = Number.isFinite(opts.pollMs) && opts.pollMs > 0 ? opts.pollMs : DEFAULT_QUIT_POLL_MS;
  const sleepFn = opts.sleepFn || sleep;

  const pid = runningPid({ env, platform, killFn });
  if (!pid) return { ok: true, running: false, closed: false };

  const missing = desktopMissingReason(appDir, platform);
  if (missing) return { ok: false, running: true, closed: false, pid, reason: missing };

  const { dir, exe } = desktopLayout(appDir, platform);
  delete env.ELECTRON_RUN_AS_NODE;
  delete env.NODE_PATH;
  try {
    const child = spawnFn(exe, [dir, QUIT_ARG], { cwd: dir, env, detached: true, stdio: 'ignore', windowsHide: false });
    if (child && typeof child.on === 'function') child.on('error', () => {});
    if (child && typeof child.unref === 'function') child.unref();
  } catch (e) {
    return { ok: false, running: true, closed: false, pid, reason: '退出归墟失败：' + ((e && e.message) || e) };
  }

  const deadline = Date.now() + waitMs;
  for (;;) {
    if (!pidAlive(pid, killFn)) return { ok: true, running: true, closed: true, pid };
    if (Date.now() >= deadline) break;
    await sleepFn(pollMs);
  }
  return { ok: false, running: true, closed: false, pid, reason: '归墟没有响应退出请求，请手动关闭窗口' };
}

module.exports = {
  desktopDirOf, desktopLayout, desktopMissingReason, userDataDir,
  pidAlive, runningPid, openMainWindow, closeMainWindow, QUIT_ARG,
};
