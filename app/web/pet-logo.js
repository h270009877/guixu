/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 归墟 v0.28.1 · 左上角 Logo = 唤起 / 重启卷灵桌面管家
 * 点击左上角程序 LOGO → POST /api/v1/pet/launch：
 *   - 卷灵开着：Electron 单实例机制把它唤到最前并招手打招呼（气泡「我在这儿呢」）
 *   - 卷灵被关掉了：主程序重新拉起一个（约 1 秒后出现在桌面右下角）
 */
(function () {
  'use strict';

  function notify(msg) {
    try {
      if (typeof toast === 'function') { toast(msg); return; }
    } catch (_) { /* 忽略 */ }
    var el = document.getElementById('toast');
    if (el) {
      el.textContent = msg;
      el.classList.add('show');
      clearTimeout(notify._t);
      notify._t = setTimeout(function () { el.classList.remove('show'); }, 2400);
    }
  }

  function bind() {
    var logo = document.querySelector('.v5-logo');
    if (!logo || logo.dataset.petBound === '1') return;
    logo.dataset.petBound = '1';
    logo.setAttribute('role', 'button');
    logo.setAttribute('tabindex', '0');
    logo.setAttribute('aria-label', '唤起卷灵桌面管家');
    logo.title = '点击唤起卷灵桌面管家（桌面悬浮小管家；关掉了点这里重新打开）';
    logo.style.cursor = 'pointer';

    var busy = false;
    function launch() {
      if (busy) return;
      busy = true;
      fetch('/api/v1/pet/launch', { method: 'POST', headers: { 'Content-Type': 'application/json' } })
        .then(function (res) {
          return res.json().catch(function () { return {}; }).then(function (d) { return { res: res, d: d }; });
        })
        .then(function (x) {
          var res = x.res, d = x.d || {};
          if (!res.ok || d.ok === false) {
            var msg = (d.error && d.error.message) || ('HTTP ' + res.status);
            notify('卷灵没起来：' + msg);
            return;
          }
          notify('已唤起卷灵，看看桌面右下角');
          logo.classList.remove('pet-pulse');
          void logo.offsetWidth;               // 重启动画
          logo.classList.add('pet-pulse');
        })
        .catch(function (e) {
          notify('卷灵启动失败：' + ((e && e.message) || e));
        })
        .then(function () { setTimeout(function () { busy = false; }, 700); });
    }

    logo.addEventListener('click', launch);
    logo.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); launch(); }
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', bind);
  else bind();
})();
