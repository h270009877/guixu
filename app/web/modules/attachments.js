/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 附件与下载设置（ES Module；v0.30.0 从 app.js 拆出）
   拆分约定：本文件只放本模块的顶层函数 / 常量，并在文件末尾统一 export；
   需要的兄弟模块或 app.js 绑定全部在顶部 import（ES Module 原生机制，无打包步骤）。
   其它经典脚本（office-*.js / body-edit.js / fault-panel.js 等）仍按 window 上的原名访问，
   由 app.js 末尾的全局桥接统一挂回。 */
import { MD_ASSET_PREFIX } from './detail.js';
import { openSettingsModal } from './settings.js';
import {
  $, api, closeDirMenu, closeItemMenu, esc, fmtSize, modal, once, state, toast,
} from '../app.js';

function attIcon(f) {
  const e = String(f.ext || '').toLowerCase();
  if (e === 'xlsx' || e === 'xls' || e === 'csv') return 'i-table';
  if (e === 'pptx' || e === 'ppt') return 'i-slides';
  if (e === 'xmind') return 'i-mind';
  if (e === 'drawio') return 'i-board';
  if (e === 'png' || e === 'jpg' || e === 'jpeg' || e === 'gif' || e === 'webp') return 'i-img';
  return 'i-doc';
}
function attHref(it, f) {
  return MD_ASSET_PREFIX + encodeURIComponent(it.id) + '/file/' + String(f.rel || '').split('/').map(encodeURIComponent).join('/');
}

function attDlBtn(cls, it, f, label) {
  return `<a class="${cls}" href="${esc(attHref(it, f))}" download title="下载 ${esc(f.name)}" aria-label="下载 ${esc(label || f.name)}"><svg class="ic"><use href="#i-download"></use></svg></a>`;
}
/* 调用本机默认程序打开附件（后端 POST /items/{id}/file/open → os.startfile / open / xdg-open） */
function openLocalAttachment(it, rel) {
  if (!it || !rel) return Promise.resolve(false);
  return api('/items/' + encodeURIComponent(it.id) + '/file/open', { method: 'POST', body: JSON.stringify({ rel }) })
    .then(d => { toast('已用本机默认程序打开：' + (d.name || String(rel).split('/').pop() || '附件')); return true; })
    .catch(e => { toast('打不开：' + ((e && e.message) || '未知错误') + '（可点右侧下载按钮另存后手动打开）'); return false; });
}
/* v0.41.0（用户要求）：附件右键菜单 —— 默认程序打开 / 下载到本地（弹窗另存为）/ 定位文件位置 */
function closeAttMenu() {
  const m = $('#attCtxMenu'); if (m) m.remove();
  document.querySelectorAll('.tf-row.menu-open').forEach(r => r.classList.remove('menu-open'));
}
function openAttMenu(it, f, x, y) {
  if (!it || !f) return;
  closeAttMenu(); closeItemMenu(); closeDirMenu();
  const acts = [
    ['open', '默认程序打开', 'i-doc'],
    ['saveas', '下载到本地（弹窗另存为）', 'i-download'],
    ['reveal', '定位文件位置', 'i-folder-open'],
  ];
  const el = document.createElement('div');
  el.id = 'attCtxMenu'; el.className = 'ctx-menu'; el.setAttribute('role', 'menu');
  el.innerHTML = acts.map(([k, label, ic]) =>
    `<button class="ctx-item" type="button" role="menuitem" data-attctx="${k}"><svg class="ic"><use href="#${ic}"></use></svg><span class="ctx-tx">${esc(label)}</span></button>`
  ).join('');
  el.addEventListener('contextmenu', ev => ev.preventDefault());
  document.body.appendChild(el);
  const w = el.offsetWidth, h = el.offsetHeight;
  el.style.left = Math.max(8, Math.min(x, window.innerWidth - w - 8)) + 'px';
  el.style.top = Math.max(8, Math.min(y, window.innerHeight - h - 8)) + 'px';
  el.addEventListener('click', ev => {
    const b = ev.target.closest('[data-attctx]'); if (!b) return;
    ev.stopPropagation();
    const act = b.dataset.attctx;
    closeAttMenu();
    if (act === 'open') openLocalAttachment(it, f.rel);
    else if (act === 'saveas') saveAttachmentAs(it, f);
    else if (act === 'reveal') revealAttachment(it, f);
  });
}
/* 下载到本地（弹窗另存为）：桌面独立窗口走系统「另存为」对话框（不受全局下载设置影响）；浏览器里退回普通下载 */
function saveAttachmentAs(it, f) {
  if (!it || !f) return;
  const url = attHref(it, f);
  const d = window.guixuDesktop;
  if (d && typeof d.saveAttachmentAs === 'function') {
    d.saveAttachmentAs({ url: location.origin + url, filename: f.name || '' }).then(r => {
      if (r && r.ok) toast('已另存为：' + (r.path || f.name || '附件'));
      else if (r && r.canceled) { /* 用户在「另存为」里点了取消：不打扰 */ }
      else toast('另存为失败：' + ((r && r.reason) || '未知错误'));
    }).catch(e => toast('另存为失败：' + ((e && e.message) || '未知错误')));
    return;
  }
  const a = document.createElement('a');
  a.href = url; a.download = f.name || '';
  document.body.appendChild(a); a.click(); a.remove();
  toast('已开始下载：' + (f.name || '附件'));
}
/* 定位文件位置：在系统资源管理器里打开附件所在文件夹并选中该文件（后端 POST /items/{id}/file/reveal） */
function revealAttachment(it, f) {
  if (!it || !f || !f.rel) return;
  api('/items/' + encodeURIComponent(it.id) + '/file/reveal', { method: 'POST', body: JSON.stringify({ rel: f.rel }) })
    .then(d => toast('已定位文件位置：' + (d.name || f.name || '附件')))
    .catch(e => toast('定位失败：' + ((e && e.message) || '未知错误')));
}
/* 事件委托：点 [data-tflocal]（附件文件名区域）→ 用本机默认程序打开；右键 → 附件菜单；纯修饰键点击不拦截 */
function bindLocalOpen(root, getItem) {
  if (!root) return;
  root.oncontextmenu = e => {
    const a = e.target.closest('[data-tflocal]');
    if (!a) return;
    e.preventDefault();
    const it = typeof getItem === 'function' ? getItem() : getItem;
    const files = (it && it.attachments) || [];
    const f = files.find(x => x.rel === a.dataset.tflocal) || { rel: a.dataset.tflocal, name: (a.textContent || '').trim() };
    const row = a.closest('.tf-row'); if (row) row.classList.add('menu-open');
    openAttMenu(it, f, e.clientX, e.clientY);
  };
  root.onclick = e => {
    /* v0.28.9：附件区「全部下载」「下载设置」按钮（右侧附件模块 + 窄屏正文底部附件条共用同一套委托） */
    const act = e.target.closest('[data-att-act]');
    if (act) {
      e.preventDefault();
      const item = typeof getItem === 'function' ? getItem() : getItem;
      if (act.dataset.attAct === 'all') downloadAllAttachments(item);
      else if (act.dataset.attAct === 'settings') openDownloadSettingsModal();
      return;
    }
    const a = e.target.closest('[data-tflocal]');
    if (!a || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
    e.preventDefault();
    const it = typeof getItem === 'function' ? getItem() : getItem;
    openLocalAttachment(it, a.dataset.tflocal);
  };
}
/* v0.28.9：全部下载（打包成一个 ZIP，后端 GET /items/{id}/attachments.zip） */
function attAllHref(it) {
  return MD_ASSET_PREFIX + encodeURIComponent((it && it.id) || '') + '/attachments.zip';
}
function downloadAllAttachments(it) {
  if (!it || !it.id) return;
  const files = it.attachments || [];
  if (!files.length) { toast('这篇条目没有可下载的附件'); return; }
  const a = document.createElement('a');
  a.href = attAllHref(it);
  a.download = '';
  document.body.appendChild(a);
  a.click();
  a.remove();
  toast('正在打包下载全部附件（' + files.length + ' 个）…');
}
/* v0.28.9：附件区标题行 = 「附件：」+ 右侧「全部下载」+「下载设置 ⚙」（空列表时不显示「全部下载」） */
function tfHeadHtml(hasFiles) {
  return '<div class="tf-head"><span class="tf-lb">附件：</span><span class="tf-acts">' +
    (hasFiles ? '<button class="tf-act tf-act-all" type="button" data-att-act="all" title="把全部附件打包成一个 ZIP 下载">全部下载</button>' : '') +
    '<button class="tf-act tf-act-set" type="button" data-att-act="settings" title="下载文件设置（全局参数）" aria-label="下载文件设置"><svg class="ic"><use href="#i-settings"></use></svg></button>' +
    '</span></div>';
}
function sideFilesHtml(it) {
  const files = (it && it.attachments) || [];
  if (!files.length) return '<div class="toc-files is-empty">' + tfHeadHtml(false) + '<div class="tf-none">无</div></div>';
  return '<div class="toc-files">' + tfHeadHtml(true) + '<ol class="tf-list">' + files.map((f, i) =>
    `<li class="tf-row"><a class="tf-item tf-open" href="#" data-tflocal="${esc(f.rel || '')}" title="用本机默认程序打开 ${esc(f.name)}（${esc(fmtSize(f.size))}）"><span class="tf-no">${i + 1}、</span><svg class="ic"><use href="#${attIcon(f)}"></use></svg><span class="tf-name">${esc(f.name)}</span></a><i class="tf-size">${esc(fmtSize(f.size))}</i>${attDlBtn('tf-dl', it, f)}</li>`
  ).join('') + '</ol></div>';
}

/* ---------- v0.28.9：下载文件设置（全局参数） ----------
   两处入口共用同一套表单与保存逻辑：
     ① 设置弹窗（openSettingsModal）里的「下载文件设置（全局参数）」一节；
     ② 正文右侧附件区「附件：」旁边的齿轮按钮（openDownloadSettingsModal）。
   全局生效：不区分知识库 / 条目，单个附件下载与「全部下载」打包都遵循；保存在 data/设置/设置.json。
     download_mode：ask=每次下载弹系统「另存为」对话框；folder=直接保存到 download_dir（留空=系统默认下载文件夹）；
     download_conflict：rename=同名自动加 (1)(2)…；overwrite=覆盖同名文件；
     download_open：下载完成后自动打开所在文件夹。
   桌面独立窗口由 Electron 主进程的 will-download 按同步过去的参数执行；浏览器里由浏览器自己的下载设置决定。 */
const DL_DEFAULTS = { download_mode: 'ask', download_dir: '', download_conflict: 'rename', download_open: false };
function dlSettings() { return Object.assign({}, DL_DEFAULTS, state.settings || {}); }
function dlSettingsFormHtml(p) {
  const d = dlSettings();
  return `<div class="dl-set" data-dlset="${esc(p)}">
    <div class="field"><label class="lb" for="${p}DlMode">下载保存方式</label>
      <select id="${p}DlMode">
        <option value="ask"${d.download_mode !== 'folder' ? ' selected' : ''}>每次下载时询问保存位置（弹出系统「另存为」）</option>
        <option value="folder"${d.download_mode === 'folder' ? ' selected' : ''}>直接保存到指定文件夹（不弹窗）</option>
      </select></div>
    <div class="field"><label class="lb" for="${p}DlDir">保存文件夹（选「直接保存到指定文件夹」时使用）</label>
      <div class="dl-dir-row"><input type="text" id="${p}DlDir" maxlength="500" value="${esc(d.download_dir || '')}" placeholder="留空 = 系统默认「下载」文件夹，如 D:\\归墟下载" autocomplete="off"><button class="btn small" id="${p}DlPick" type="button" title="选择保存文件夹">选择文件夹…</button></div>
      <div class="hint">仅桌面独立窗口生效；文件夹不存在时首次下载会自动创建。</div></div>
    <div class="field"><label class="lb" for="${p}DlConflict">同名文件处理（保存到固定文件夹时）</label>
      <select id="${p}DlConflict">
        <option value="rename"${d.download_conflict !== 'overwrite' ? ' selected' : ''}>自动重命名，保留两份（如 报告 (1).docx）</option>
        <option value="overwrite"${d.download_conflict === 'overwrite' ? ' selected' : ''}>覆盖已有同名文件</option>
      </select></div>
    <div class="field"><label class="chk"><input type="checkbox" id="${p}DlOpen"${d.download_open ? ' checked' : ''}> 下载完成后打开所在文件夹</label></div>
    <div class="ai-acts"><button class="btn small" id="${p}DlSave" type="button">保存下载设置</button><span class="ai-acts-tip">全局参数：所有知识库 / 条目的单个下载与「全部下载」都遵循；保存后立即生效</span></div>
    <div class="hint" style="margin-top:4px">浏览器窗口（非桌面独立窗口）里，保存位置 / 重名处理 / 完成后打开由浏览器自身的下载设置决定。</div>
  </div>`;
}
function bindDlSettings(root, p, afterSave) {
  const r = root || document;
  const q = id => r.querySelector('#' + id);
  const mode = q(p + 'DlMode'), dir = q(p + 'DlDir'), pick = q(p + 'DlPick'), conflict = q(p + 'DlConflict'),
        open = q(p + 'DlOpen'), save = q(p + 'DlSave');
  if (!mode || !save) return;
  const hasBridge = !!(window.guixuDesktop && typeof window.guixuDesktop.chooseFolder === 'function');
  const sync = () => {
    const folder = mode.value === 'folder';
    if (dir) dir.disabled = !folder;
    if (conflict) conflict.disabled = !folder;
    if (pick) { pick.hidden = !hasBridge; pick.disabled = !folder || !hasBridge; }
  };
  mode.onchange = sync;
  sync();
  if (pick) pick.onclick = async () => {
    try {
      const res = await window.guixuDesktop.chooseFolder();
      if (res && res.ok && res.path && dir) dir.value = res.path;
    } catch (e) { toast('打开文件夹选择框失败：' + ((e && e.message) || '未知错误')); }
  };
  save.onclick = () => once(save, async () => {
    const patch = {
      download_mode: mode.value === 'folder' ? 'folder' : 'ask',
      download_dir: ((dir && dir.value) || '').trim(),
      download_conflict: (conflict && conflict.value) === 'overwrite' ? 'overwrite' : 'rename',
      download_open: !!(open && open.checked)
    };
    try {
      const s = await api('/settings', { method: 'PATCH', body: JSON.stringify(patch) });
      state.settings = Object.assign({}, state.settings, s.settings || {});
      syncDesktopDownloadPrefs();
      toast('下载设置已保存（全局生效）');
      if (typeof afterSave === 'function') afterSave(state.settings);
    } catch (e) { toast(e.message); }
  });
}
function openDownloadSettingsModal() {
  modal(`<h2>下载文件设置 <span class="muted" style="font-weight:400">全局参数</span></h2>
    <div class="hint" style="margin-bottom:8px">对所有知识库、所有条目的附件下载生效：单个附件的下载按钮与「全部下载」打包都遵循这里的设置。</div>
    ${dlSettingsFormHtml('dlm')}
    <div class="foot"><button class="btn primary" type="button" data-close>关闭</button></div>`);
  bindDlSettings($('#modalRoot'), 'dlm');
}
/* 把全局下载设置同步给桌面独立窗口（Electron 主进程 will-download 据此决定保存位置 / 重名处理 / 完成后打开文件夹） */
function syncDesktopDownloadPrefs() {
  try {
    const d = window.guixuDesktop;
    if (!d || typeof d.setDownloadPrefs !== 'function') return;
    const s = dlSettings();
    const p = d.setDownloadPrefs({ mode: s.download_mode, dir: s.download_dir, conflict: s.download_conflict, open: !!s.download_open });
    if (p && typeof p.catch === 'function') p.catch(() => {});
  } catch (e) { /* 非桌面窗口 / 桥不可用：忽略（浏览器下载由浏览器自身设置决定） */ }
}


export { attIcon, attHref, attDlBtn, openLocalAttachment, closeAttMenu, openAttMenu, saveAttachmentAs, revealAttachment, bindLocalOpen, attAllHref, downloadAllAttachments, tfHeadHtml, sideFilesHtml, DL_DEFAULTS, dlSettings, dlSettingsFormHtml, bindDlSettings, openDownloadSettingsModal, syncDesktopDownloadPrefs };
