/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
// 归墟桌面窗口 · 预加载脚本（v0.31.0）
// 只向页面暴露极小的桌面端能力（信息 / 重试 / 下载文件设置），页面本身不依赖它也能正常运行。
'use strict';

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('guixuDesktop', {
  isDesktop: true,
  getInfo: () => ipcRenderer.invoke('gx:info'),
  retry: () => ipcRenderer.send('gx:retry'),
  onRetrying: (cb) => { ipcRenderer.on('gx:retrying', () => { try { cb(); } catch (_) { /* ignore */ } }); },
  // v0.28.9：下载文件设置（全局参数）——把设置同步给主进程（will-download 据此决定保存位置 / 重名处理 / 完成后打开文件夹）；以及在设置里选保存文件夹
  setDownloadPrefs: (prefs) => ipcRenderer.invoke('gx:download-prefs', prefs),
  // v0.41.0：附件右键「下载到本地（弹窗另存为）」——弹出系统「另存为」对话框，把附件存到用户选的位置（不受全局下载设置影响）
  saveAttachmentAs: (opts) => ipcRenderer.invoke('gx:save-as', opts || {}),
  chooseFolder: () => ipcRenderer.invoke('gx:choose-folder'),
  // v0.39.0：导航设置 › 快捷启动「选择…」——选要启动的程序（.exe / .lnk / .bat / .cmd）
  chooseExe: () => ipcRenderer.invoke('gx:choose-exe'),
  // v0.29.0：故障处理窗口「发送给 WORKBUDDY」生成任务单后，唤起 WorkBuddy 客户端（失败返回 ok:false）
  openWorkBuddy: () => ipcRenderer.invoke('gx:open-workbuddy'),
  // v0.30.0：正文工具栏「提取问答」——把主窗口隐藏起来等插件提取；插件窗口关闭后主进程会重新显示主窗口并回调 onExtractDone
  // v0.40.0：页面已改为一律不隐藏主界面（不再调用 hideForExtract），保留桥接以兼容旧页面
  hideForExtract: (opts) => ipcRenderer.invoke('gx:hide-for-extract', opts || {}),
  onExtractDone: (cb) => { ipcRenderer.on('gx:extract-done', (_e, d) => { try { cb(d || {}); } catch (_) { /* ignore */ } }); },
});
