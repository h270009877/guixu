/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 归墟 · 故障面板接入层（ES Module；v0.30.0 从 app.js 拆出）
   - fault-panel.js 是独立经典脚本，不直接依赖 app.js；
   - 这里负责把 app 的 UI 底座（api / modal / closeModal / toast / state）以 window.GxFaultUi 交给它；
   - 同时登记故障相关日志动作的中文名，供日志面板翻译动作。 */
export const FAULT_ACTION_LABELS = {
  fault_auto_update: '故障自动处理设置',
  fault_ai_fix: '智能处理故障',
  fault_ai_task: '故障任务单',
};

export function installFaultBridge(ui) {
  window.GxFaultUi = ui || {};
  return window.GxFaultUi;
}
