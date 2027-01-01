/* 归墟浏览器插件 v1.1.0 · 网页结构自动学习（内容脚本，仅 http/https 主文档）
 * 页面打开 / SPA 路由切换 / 切回标签页时，把当前已渲染 DOM 交给后台学习规则。
 * 不读取、不上传原页面到外部；只把 HTML 发往本机归墟；不采集入库、不下载图片。 */
(function () {
  'use strict';
  const DEFAULT_BASE = 'http://127.0.0.1:8765';
  let timer = 0;
  let sending = false;
  let pending = false;
  let lastHref = '';
  let lastSentAt = 0;

  function storageGet(defaults) {
    return new Promise((resolve) => {
      try { chrome.storage.local.get(defaults, (d) => resolve(d || defaults)); }
      catch (e) { resolve(defaults); }
    });
  }
  function sendToBackground(message) {
    return new Promise((resolve) => {
      try {
        chrome.runtime.sendMessage(message, (reply) => {
          if (chrome.runtime.lastError) resolve({ ok: false, status: 'error', error: 'extension_context' });
          else resolve(reply || { ok: false, status: 'error', error: 'no_reply' });
        });
      } catch (e) { resolve({ ok: false, status: 'error', error: 'extension_context' }); }
    });
  }
  function isOwnGuixu(baseUrl) {
    try {
      const b = new URL(String(baseUrl || DEFAULT_BASE));
      const here = new URL(location.href);
      return b.protocol === 'http:' && b.origin === here.origin;
    } catch (e) { return false; }
  }
  function schedule(delay) {
    if (timer) clearTimeout(timer);
    timer = setTimeout(() => { timer = 0; run(); }, Math.max(0, Number(delay) || 0));
  }

  async function run() {
    if (document.contentType && document.contentType !== 'text/html') return;
    const url = location.href;
    if (!/^https?:\/\//i.test(url) || !document.documentElement) return;
    const cfg = await storageGet({ gx_base_url: DEFAULT_BASE, gx_token: '', gx_auto_learn: true });
    if (cfg.gx_auto_learn === false || !String(cfg.gx_token || '').trim()) return;
    if (isOwnGuixu(cfg.gx_base_url)) return;        // 不在归墟自己的网页端上学习
    if (sending) { pending = true; return; }
    sending = true;
    try {
      lastHref = url;
      lastSentAt = Date.now();
      await sendToBackground({ type: 'gx-auto-learn', url, html: document.documentElement.outerHTML });
    } catch (e) { /* 静默：后台学习失败不打断网页浏览 */ }
    finally {
      sending = false;
      if (pending || location.href !== url) { pending = false; schedule(300); }
    }
  }

  function maybeRun(force) {
    if (!/^https?:\/\//i.test(location.href)) return;
    const hrefChanged = location.href !== lastHref;
    if (!force && !hrefChanged && Date.now() - lastSentAt < 2500) return;
    schedule(hrefChanged ? 300 : 80);
  }

  try {
    // 初始打开（document_idle 时 DOM 已可读）
    schedule(0);
    window.addEventListener('pageshow', () => maybeRun(true));
    window.addEventListener('popstate', () => maybeRun(true));
    window.addEventListener('hashchange', () => maybeRun(true));
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'visible') maybeRun(false);   // 切回标签页时再核对一次
    });
    // SPA 的 pushState/replaceState 不会触发 popstate；轮询地址只在变化时触发一次检测。
    setInterval(() => {
      if (location.href !== lastHref && !timer && !sending) schedule(150);
    }, 1000);
    if (chrome.storage && chrome.storage.onChanged) {
      chrome.storage.onChanged.addListener((changes, area) => {
        if (area !== 'local') return;
        const on = changes.gx_auto_learn;
        const tok = changes.gx_token;
        if ((on && on.newValue !== false) || (tok && tok.newValue)) maybeRun(true);
      });
    }
  } catch (e) { /* 受限页面 / 扩展重载后的旧上下文：静默忽略 */ }
})();
