/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
// 卷灵桌面管家 · 预加载脚本：只暴露最小 IPC 能力给页面，不开 Node 集成。
'use strict';

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('gxPet', {
  boot: () => ipcRenderer.invoke('pet:get-boot'),
  openMain: (libId) => ipcRenderer.invoke('pet:open-main', libId || ''),
  quit: () => ipcRenderer.invoke('pet:quit'),
  saveCfg: (patch) => ipcRenderer.invoke('pet:save-cfg', patch || {}),
  setIgnore: (ignore) => ipcRenderer.send('pet:set-ignore', !!ignore),
  menu: () => ipcRenderer.send('pet:context-menu'),
  dragStart: () => ipcRenderer.send('pet:drag-start'),
  dragEnd: () => ipcRenderer.send('pet:drag-end'),
  reconnect: () => ipcRenderer.send('pet:reconnect'),
  onState: (cb) => { ipcRenderer.on('pet:state', (_e, s) => cb(s)); },
  onCfg: (cb) => { ipcRenderer.on('pet:cfg', (_e, c) => cb(c)); },
  onWake: (cb) => { ipcRenderer.on('pet:wake', () => cb()); },
  onNotice: (cb) => { ipcRenderer.on('pet:notice', (_e, n) => cb(n)); },
});
