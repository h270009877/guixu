/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
// 「提取问答」预加载脚本：只向页面暴露 window.qa 这一组白名单方法，不开放 Node 能力。
'use strict';

const { contextBridge, ipcRenderer } = require('electron');

const invoke = (channel, ...args) => ipcRenderer.invoke(channel, ...args);

contextBridge.exposeInMainWorld('qa', {
  // —— 基础信息与目标库 ——
  appInfo: () => invoke('qa:app-info'),
  targets: () => invoke('qa:targets'),
  // —— 窗口锁定 / 读取 ——
  lock: (hwnd) => invoke('qa:lock', hwnd),
  refresh: (hwnd) => invoke('qa:refresh', hwnd),
  activate: (hwnd) => invoke('qa:activate', hwnd),
  listWindows: () => invoke('qa:list-windows'),
  // —— 知识库 ——
  check: (payload) => invoke('qa:check', payload),
  archive: (payload) => invoke('qa:archive', payload),
  // —— 捕捉 ——
  beginCapture: () => invoke('qa:begin-capture'),
  cancelCapture: () => invoke('qa:cancel-capture'),
  // —— 其他 ——
  openExternal: (url) => invoke('qa:open-external', url),
  isOverlay: process.argv.includes('--qa-overlay'),

  // —— 主进程 → 渲染层事件（返回取消订阅函数）——
  onHover: (cb) => {
    const fn = (_e, data) => { try { cb(data); } catch (err) { /* ignore */ } };
    ipcRenderer.on('qa:hover', fn);
    return () => ipcRenderer.removeListener('qa:hover', fn);
  },
  onCaptureResult: (cb) => {
    const fn = (_e, data) => { try { cb(data); } catch (err) { /* ignore */ } };
    ipcRenderer.on('qa:capture-result', fn);
    return () => ipcRenderer.removeListener('qa:capture-result', fn);
  },

  // —— 覆盖层 → 主进程 ——
  overlayReady: () => ipcRenderer.send('qa:overlay-ready'),
  overlayCancel: () => ipcRenderer.send('qa:overlay-cancel'),
  overlayDblclick: () => ipcRenderer.send('qa:overlay-dblclick'),
});
