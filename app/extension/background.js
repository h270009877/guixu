/* 归墟浏览器插件 v1.0.0：工具栏徽标（✓ 命中规则 / ＋ 需嗅探 / ! 异常），页面切换时自动清除 */
'use strict';

chrome.runtime.onMessage.addListener((msg) => {
  if (!msg || msg.type !== 'gx-badge' || typeof msg.tabId !== 'number') return;
  const text = String(msg.text || '');
  try {
    chrome.action.setBadgeText({ tabId: msg.tabId, text });
    if (text && msg.color) chrome.action.setBadgeBackgroundColor({ tabId: msg.tabId, color: msg.color });
  } catch (e) { /* 标签页已关闭时忽略 */ }
});

chrome.tabs.onUpdated.addListener((tabId, changeInfo) => {
  if (changeInfo && (changeInfo.status === 'loading' || changeInfo.url)) {
    try { chrome.action.setBadgeText({ tabId, text: '' }); } catch (e) { /* 忽略 */ }
  }
});
