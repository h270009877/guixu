/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 条目详情（ES Module；v0.30.0 从 app.js 拆出）
   拆分约定：本文件只放本模块的顶层函数 / 常量，并在文件末尾统一 export；
   需要的兄弟模块或 app.js 绑定全部在顶部 import（ES Module 原生机制，无打包步骤）。
   其它经典脚本（office-*.js / body-edit.js / fault-panel.js 等）仍按 window 上的原名访问，
   由 app.js 末尾的全局桥接统一挂回。 */
import { attDlBtn, attHref, attIcon, bindLocalOpen, openLocalAttachment, sideFilesHtml } from './attachments.js';
import { openSettingsModal } from './settings.js';
import {
  $, CATS, EL_TYPE, EV_LABEL, NEWFILE_KINDS, REL_TEXT, SEC, SEC_DESC, SUM_ST, api, applyItemFilter, bindBodyOfficeActs, changeSec, chunkCount, confirmBox, copyText, esc, exportItem, exportNoteHtml, fmtSize, fmtTime, isFav, itemJson, loadWorkbench, mountBodyEdit, onOfficeEmbedClosed, once, openEditModal, openItem, openOfficeItem, openUnprotectModal, openWlModal, patchItem, plainChars, refreshItems, renderList, reqStale, reqToken, rightHideState, runEgressCheck, runItemAction, state, syncRightHide, toast, toggleFav, toggleRightHide, typeOf,
} from '../app.js';

/* ---------- 详情：Markdown 渲染（本地附件离线展示） / 结构化数据 / 页签 ---------- */
/* 正文里的图片 / 视频在采集时保存到条目 附件/assets/，Markdown 中改写为相对路径（附件/assets/xxx）。
   这里把相对路径映射到本机条目资源接口 /api/v1/items/<id>/asset/<path>，离线也能显示；
   未本地化的外链图片不自动加载（CSP 只允许本地资源），改为可点击的原文链接。 */
const MD_ASSET_PREFIX = '/api/v1/items/';
const MD_VIDEO_EXT = /^(mp4|webm|mov|m4v|ogv)$/i;
const MD_AUDIO_EXT = /^(mp3|m4a|aac|wav|ogg|flac)$/i;

function mdAssetUrl(url, itemId) {
  const u = String(url == null ? '' : url).trim();
  if (!u) return '';
  if (/^data:image\/(?:png|jpe?g|gif|webp|bmp|avif);base64,/i.test(u)) return u;
  if (/^https?:\/\//i.test(u)) return '';
  const clean = u.split('#')[0].split('?')[0].replace(/\\/g, '/').replace(/^\.\//, '');
  if (!itemId || !clean.startsWith('附件/') || clean.includes('..') || clean.includes(':')) return '';
  return MD_ASSET_PREFIX + encodeURIComponent(itemId) + '/asset/' + clean.split('/').map(encodeURIComponent).join('/');
}

function mdExtOf(url) {
  const m = String(url || '').split(/[?#]/)[0].toLowerCase().match(/\.([a-z0-9]+)$/);
  return m ? m[1] : '';
}

function mdMediaBlock(line, itemId, edit) {
  /* 独立成行的 [视频：xxx.mp4](附件/assets/xxx.mp4) → 本地播放器（音频同理）；edit=true 时加原子属性（图文编辑模式） */
  const m = String(line || '').trim().match(/^\[((?:视频|音频)[^\]\n]*)\]\(([^)\s]+)\)$/);
  if (!m) return '';
  const label = m[1], src = m[2], ext = mdExtOf(src), local = mdAssetUrl(src, itemId);
  if (!local) return '';
  const at = edit ? ' contenteditable="false"' : '';
  if (MD_VIDEO_EXT.test(ext)) {
    return '<figure class="md-media md-video"' + at + '><video controls preload="metadata" playsinline src="' + esc(local) + '"></video>' +
      '<figcaption>' + esc(label) + '</figcaption></figure>';
  }
  if (MD_AUDIO_EXT.test(ext)) {
    return '<figure class="md-media md-audio"' + at + '><audio controls preload="metadata" src="' + esc(local) + '"></audio>' +
      '<figcaption>' + esc(label) + '</figcaption></figure>';
  }
  return '';
}

/* v0.17.0：图片属性注释行 <!--gx-img w=480 h=300 a=left s=round-->（编辑保存时写在图片上一行，读 / 写共用；只认白名单键值） */
const IMG_META_RE = /^<!--gx-img\s+([a-z0-9= ]+?)\s*-->$/i;
/* v0.23.0：图片图注注释行（紧跟在图片下一行）：<!--gx-cap 图注文字--> → figure 内 figcaption.fig-cap-live（读 / 写共用） */
const GX_CAP_RE = /^\s*<!--\s*gx-cap[ \t]+([\s\S]*?)\s*-->\s*$/;
function parseImgMeta(line) {
  const out = {};
  String(line || '').trim().split(/\s+/).forEach(kv => {
    const m = kv.match(/^(w|h|a|s)=([a-z0-9]+)$/i);
    if (!m) return;
    const k = m[1].toLowerCase(), v = m[2].toLowerCase();
    if (k === 'w' || k === 'h') { const n = parseInt(v, 10); if (n >= 16 && n <= 6000) out[k] = n; }
    else if (k === 'a' && (v === 'left' || v === 'center' || v === 'right')) out.a = v;
    else if (k === 's' && (v === 'round' || v === 'outline' || v === 'shadow')) out.s = v;
  });
  return out;
}
function mdImageBlock(line, itemId, edit, meta, caption) {
  /* 独立成行的图片，或原型常见的「图片外链原网页」写法：[![alt](img)](href)；edit=true 时加原子属性（图文编辑模式原样保留）
     v0.23.0：caption 非空时在 figure 内追加可见图注 figcaption.fig-cap-live（无图注时输出与旧版逐字节一致） */
  const rawLine = String(line || '').trim();
  let m = rawLine.match(/^\[!\[([^\]]*)\]\(([^)\s]+)\)\]\(([^)\s]+)\)$/);
  let alt, src, href = '';
  if (m) { alt = m[1]; src = m[2]; href = m[3]; }
  else {
    m = rawLine.match(/^!\[([^\]]*)\]\(([^)\s]+)\)$/);
    if (!m) return '';
    alt = m[1]; src = m[2];
  }
  const rawAttr = edit ? ' data-md-raw="' + esc(rawLine) + '"' : '';
  const local = mdAssetUrl(src, itemId);
  if (!local) {
    if (/^https?:\/\//i.test(src)) {
      return '<p class="md-ext-img"' + (edit ? ' contenteditable="false"' + rawAttr : '') + '><a class="md-ext-link" href="' + esc(href || src) +
        '" target="_blank" rel="noopener noreferrer">外链图片（未本地化）：' + esc(alt || src) + '</a></p>';
    }
    return '<p class="md-ext-img"' + (edit ? ' contenteditable="false"' + rawAttr : '') + '><span class="chip">' + esc(alt || '图片') + '</span></p>';
  }
  const mt = (meta && typeof meta === 'object') ? meta : null;
  const imgStyle = [];
  if (mt && mt.w) imgStyle.push('width:' + mt.w + 'px');
  if (mt && mt.h) imgStyle.push('height:' + mt.h + 'px');
  if (imgStyle.length) imgStyle.push('max-width:100%');
  const imgAttr = imgStyle.length ? ' style="' + imgStyle.join(';') + '"' : '';
  const figCls = 'md-media md-figure' + (mt && mt.s ? ' fig-st-' + mt.s : '');
  const figSty = (mt && (mt.a === 'left' || mt.a === 'right')) ? ' style="text-align:' + mt.a + '"' : '';
  const img = '<img src="' + esc(local) + '" alt="' + esc(alt) + '"' + imgAttr + ' loading="lazy" decoding="async">';
  const linked = /^https?:\/\//i.test(href);
  const inner = linked ? '<a href="' + esc(href) + '" target="_blank" rel="noopener noreferrer">' + img + '</a>' : img;
  // 编辑模式：图块整体作为原子块（外链现在由 [![alt](src)](href) 写法承载，编辑保存不再依赖 data-md-raw）
  const at = edit ? ' contenteditable="false"' : '';
  /* v0.17.0：同时回写 data-fig-style，重载后「样式」菜单能正确勾选当前项，再保存也不丢样式 */
  const figAttr = (mt && mt.s) ? ' data-fig-style="' + mt.s + '"' : '';
  const capTxt = String(caption == null ? '' : caption).replace(/\s+/g, ' ').trim();
  return '<figure class="' + figCls + '"' + at + figSty + figAttr + '>' + inner +
    (capTxt ? '<figcaption class="fig-cap-live">' + esc(capTxt) + '</figcaption>' : '') + '</figure>';
}

function mdInline(t, itemId) {
  const codes = [], lits = [];
  let s = String(t == null ? '' : t).replace(/`([^`]+)`/g, (m, c) => { codes.push(c); return '\u0000' + (codes.length - 1) + '\u0000'; });
  /* 反斜杠转义的字面字符（图文编辑模式保存时对 * _ [ ] < > 等做了转义）：先占位保护，最后按普通文字还原 */
  s = s.replace(/\\([\\`*_[\]<>#+\-.!>~|()])/g, (m, c) => { lits.push(c); return '\u0001' + (lits.length - 1) + '\u0001'; });
  s = esc(s);
  // 1) 图片外链原网页：[![alt](img)](href)
  s = s.replace(/\[!\[([^\]]*)\]\(([^)\s]+)\)\]\(([^)\s]+)\)/g, (m, alt, src, href) => {
    const local = mdAssetUrl(src, itemId);
    if (local) {
      const img = '<img class="md-inline-img" src="' + esc(local) + '" alt="' + alt + '" loading="lazy" decoding="async">';
      return /^https?:\/\//i.test(href) ? '<a href="' + esc(href) + '" target="_blank" rel="noopener noreferrer">' + img + '</a>' : img;
    }
    return /^https?:\/\//i.test(src) ? '<a href="' + esc(href || src) + '" target="_blank" rel="noopener noreferrer">外链图片：' + (alt || src) + '</a>' : (alt || '图片');
  });
  // 2) 行内图片
  s = s.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (m, alt, src) => {
    const local = mdAssetUrl(src, itemId);
    if (local) return '<img class="md-inline-img" src="' + esc(local) + '" alt="' + alt + '" loading="lazy" decoding="async">';
    return /^https?:\/\//i.test(src) ? '<a href="' + esc(src) + '" target="_blank" rel="noopener noreferrer">外链图片：' + (alt || src) + '</a>' : (alt || '图片');
  });
  // 3) 链接：本地附件（含音视频）→ 条目资源地址；http(s) → 新窗口打开
  s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (m, label, url) => {
    const local = mdAssetUrl(url, itemId);
    if (local) return '<a class="md-file-link" href="' + esc(local) + '" target="_blank" rel="noopener noreferrer">' + label + '</a>';
    if (/^https?:\/\//i.test(url)) return '<a href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">' + label + '</a>';
    return m;
  });
  s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  s = s.replace(/\*([^*\n]+)\*/g, '<em>$1</em>');
  /* 行内 HTML 白名单（图文编辑模式保存的下划线 / 删除线 / 文字颜色 / 换行 / 上下标 / 高亮）：只放行这几种固定写法，其余 < > 仍是普通文字 */
  s = s.replace(/&lt;(\/?)(u|s|sub|sup|mark)&gt;/g, '<$1$2>');
  s = s.replace(/&lt;br\s*\/?&gt;/g, '<br>');
  s = s.replace(/&lt;span style=&quot;color:\s*(#[0-9a-fA-F]{3,6})&quot;&gt;/g, '<span style="color:$1">');
  s = s.replace(/&lt;\/span&gt;/g, '</span>');
  /* 还原反斜杠转义字面字符（esc 后再输出，仍是普通文字） */
  s = s.replace(/\u0001(\d+)\u0001/g, (m, n) => esc(lits[Number(n)]));
  return s.replace(/\u0000(\d+)\u0000/g, (m, n) => '<code>' + esc(codes[Number(n)]) + '</code>');
}

/* v0.51：行内 Markdown → HTML（总结页结构化要点用；先整体转义，再只放行固定的几种行内标记） */
function inlineMd(s) {
  const codes = [];
  let h = esc(String(s == null ? '' : s));
  h = h.replace(/`([^`]+)`/g, (m, c) => { codes.push(c); return '\u0000' + (codes.length - 1) + '\u0000'; });
  h = h.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  h = h.replace(/__([^_]+)__/g, '<strong>$1</strong>');
  h = h.replace(/~~([^~]+)~~/g, '<del>$1</del>');
  /* 归墟正文规范：下划线 / 删除线保存为白名单行内标签 <u> / <s>（与正文编辑器一致） */
  h = h.replace(/&lt;s&gt;([\s\S]*?)&lt;\/s&gt;/g, '<s>$1</s>');
  h = h.replace(/&lt;u&gt;([\s\S]*?)&lt;\/u&gt;/g, '<u>$1</u>');
  h = h.replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, '$1<em>$2</em>');
  h = h.replace(/(^|[^_])_([^_\n]+)_(?!_)/g, '$1<em>$2</em>');
  return h.replace(/\u0000(\d+)\u0000/g, (m, i) => '<code>' + codes[Number(i)] + '</code>');
}

/* 办公块原件兼容说明（卡片元信息行用）：思维导图是标准 .xmind，其余是标准 Office 原件 */
function kindCompat(kind, ext) {
  if (kind === 'mind') return '标准 XMind 原件（.xmind），XMind / WPS 思维导图可打开';
  if (kind === 'board') return '标准 draw.io 画板原件（.drawio），draw.io / diagrams.net 可打开';
  return `标准 Office 原件（${ext || ''}），WPS / Office 可打开`;
}

/* 正文里的办公块：正文.md 中单独一行 <!--office-block:blk_xxx--> → 渲染为内嵌办公块卡片（属于当前知识文档） */
const OF_BLOCK_RE = /^\s*<!--\s*office-block:(blk_[a-z0-9]+)\s*-->\s*$/;
function officeBlockCard(bid, itemId, b, edit) {
  if (!b) {
    return `<div class="of-block of-block-missing" data-bid="${esc(bid)}"${edit ? ' contenteditable="false"' : ''}><div class="ofb-ic"><svg class="ic"><use href="#i-doc"></use></svg></div><div class="ofb-main"><div class="ofb-top"><b class="ofb-title">办公块数据缺失</b></div><div class="ofb-desc">正文里有这块办公内容的占位标记，但本文的办公块清单里找不到它（可能被外部程序改动过清单）。</div></div></div>`;
  }
  const K = NEWFILE_KINDS[b.kind] || {};
  const ic = K.icon || 'i-doc';
  const locked = !!(state.item && state.item.id === itemId && state.item.locked);
  const label = b.label || K.label || '办公块';
  const ext = b.ext || K.ext || '';
  const pv = String(b.preview || '').trim() || '（空白，打开编辑器开始编辑）';
  const href = attHref({ id: itemId }, { rel: b.file || '' });
  if (edit && window.OfficeInline && OfficeInline.supports(b.kind)) {
    /* v0.19.0：数据表 / 思维导图 / 画板在正文里就地显示并编辑；其余办公块仍是附件卡片。 */
    const hdel = locked ? ' disabled title="已锁定：请先解锁"' : '';
    return '<div class="of-block of-inline k-' + esc(b.kind) + '" data-bid="' + esc(b.id) + '" data-kind="' + esc(b.kind) + '" contenteditable="false">' +
      '<div class="ofi-head"><span class="ofi-ic"><svg class="ic" aria-hidden="true"><use href="#' + esc(ic) + '"></use></svg></span>' +
      '<span class="ofi-title" title="' + esc(b.title || b.filename || '未命名') + '">' + esc(b.title || b.filename || '未命名') + '</span>' +
      '<span class="ofi-kind">' + esc(label) + '</span><span class="ofi-status" role="status"></span>' +
      '<span class="ofi-acts"><button class="ofi-btn" type="button" data-ofb="open" data-bid="' + esc(b.id) + '" title="在独立编辑器中打开">' + (locked ? '只读打开' : '独立打开') + '</button>' +
      '<a class="ofi-btn" href="' + esc(href) + '" download title="下载这块办公内容的标准 Office 原件">下载</a>' +
      '<button class="ofi-btn danger" type="button" data-ofb="del" data-bid="' + esc(b.id) + '" title="删除办公块"' + hdel + '>删除</button></span></div>' +
      '<div class="ofi-body" contenteditable="false"><div class="ofi-loading">正在载入办公内容…</div></div>' +
      '<div class="ofi-resize" aria-hidden="true" title="拖动调整高度"></div></div>';
  }
  return `<div class="of-block k-${esc(b.kind || 'doc')}" data-bid="${esc(b.id)}" data-kind="${esc(b.kind || '')}"${edit ? ' contenteditable="false"' : ''}>` +
    `<div class="ofb-ic"><svg class="ic"><use href="#${esc(ic)}"></use></svg></div>` +
    `<div class="ofb-main"><div class="ofb-top"><b class="ofb-title">${esc(b.title || b.filename || '未命名')}</b><span class="ofb-kind">${esc(label)} · ${esc(ext)}</span></div>` +
    `<div class="ofb-desc">${esc(pv)}</div>` +
    `<div class="ofb-meta">${esc(b.filename || '')} · ${esc(fmtSize(b.size || 0))}${b.saved ? ' · 保存于 ' + esc(fmtTime(b.saved)) : ''} · ${esc(kindCompat(b.kind, ext))}</div></div>` +
    `<div class="ofb-acts"><button class="btn btn-soft sm" type="button" data-ofb="open" data-bid="${esc(b.id)}">${locked ? '只读打开' : '打开编辑'}</button>` +
    `<a class="btn sm" href="${esc(href)}" download title="下载这块办公内容的标准 Office 原件">下载</a>` +
    `<button class="btn btn-ghost sm" type="button" data-ofb="del" data-bid="${esc(b.id)}"${locked ? ' disabled title="已锁定：请先解锁"' : ''}>删除</button></div></div>`;
}

/* ---------- v0.14.0 正文「代码区 / 代码块 Code Block」渲染 ----------
   节点模型（与正文编辑区 body-edit.js 共用）：围栏代码块 → 容器 + 标题栏 + 正文
     <div class="code-block" data-language="cmd">
       <div class="code-block__header" contenteditable="false">…标签 + 复制按钮（编辑器 UI，不属于文档正文）…</div>
       <pre class="code-block__body"><code class="language-cmd">…纯文本…</code></pre>
     </div>
   标题栏只是 chrome：不进入正文模型 / Markdown 序列化 / 选区复制；复制按钮只读取 <code> 的纯文本 */
const CODE_LANG_LABELS = {
  plaintext: 'text', text: 'text', txt: 'text',
  cmd: 'CMD', bat: 'CMD', batch: 'CMD',
  powershell: 'PowerShell', ps1: 'PowerShell',
  bash: 'Bash', sh: 'Bash', shell: 'Bash', zsh: 'Bash',
  python: 'Python', 'python-repl': 'Python', py: 'Python',
  javascript: 'JavaScript', js: 'JavaScript',
  json: 'JSON', sql: 'SQL'
};
function codeNormLang(v) {
  const raw = String(v == null ? '' : v).trim().toLowerCase();
  if (!raw) return 'plaintext';
  return /^[a-z0-9][a-z0-9_+#.-]{0,23}$/.test(raw) ? raw : 'plaintext';
}
function codeLabelOf(lang, label) {
  const lb = String(label == null ? '' : label).trim();
  if (lb) return lb;
  const k = codeNormLang(lang);
  if (CODE_LANG_LABELS[k]) return CODE_LANG_LABELS[k];
  return k.toUpperCase(); /* 其他语言：大写 language（去掉了内联代码 / 脚本等非常规字符） */
}
function codeBlockHtml(text, lang, label) {
  const raw = String(text == null ? '' : text).replace(/\u200B/g, '').replace(/\r\n?/g, '\n');
  const lg = codeNormLang(lang);
  const lb = codeLabelOf(lg, label);
  const empty = raw === '';
  const icCopy = '<svg class="ic code-copy-ic" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5.4" y="5.4" width="7.8" height="7.8" rx="1.7"></rect><path d="M10.6 5.4V4.1A1.5 1.5 0 0 0 9.1 2.6H4.1A1.5 1.5 0 0 0 2.6 4.1v5a1.5 1.5 0 0 0 1.5 1.5h1.3"></path></svg>';
  const icCheck = '<svg class="ic code-check-ic" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.2 8.4l3.1 3.1 6.5-6.4"></path></svg>';
  return '<div class="code-block" data-language="' + esc(lg) + '"' + (label ? ' data-label="' + esc(String(label).trim()) + '"' : '') + (empty ? ' data-empty="1"' : '') + '>' +
    '<div class="code-block__header" contenteditable="false">' +
    '<span class="code-block__label" title="' + esc(lb) + '">' + esc(lb) + '</span>' +
    '<button class="code-block__copy" type="button" title="复制代码" aria-label="复制 ' + esc(lb) + ' 代码"' + (empty ? ' aria-disabled="true"' : '') + '>' + icCopy + icCheck + '</button>' +
    '</div>' +
    '<pre class="code-block__body"><code class="language-' + esc(lg) + '">' + esc(raw) + '</code></pre>' +
    '</div>';
}

/* v0.18.0 彩色文本框：正文里用一对独立注释行包裹普通 Markdown（段落 / 列表 / 引用等）
   <!--gx-box #EAF6E3-->
   - 做得好的点
   <!--/gx-box-->
   读模式与编辑模式都渲染为 div.gx-box（背景色取注释里的 #RRGGBB）；没有闭合行时按普通内容继续解析。 */
const GX_BOX_OPEN_RE = /^\s*<!--\s*gx-box\s+(#[0-9a-fA-F]{6})\s*-->\s*$/;
const GX_BOX_CLOSE_RE = /^\s*<!--\s*\/gx-box\s*-->\s*$/;
/* v0.20.0：文末空段落的持久化锚点（body-edit 保存时写入；仅编辑模式还原为可获焦的空段落） */
const GX_TAIL_RE = /^\s*<!--\s*gx-tail\s*-->\s*$/;

function mdToHtml(md, itemId, blocks, opts) {
  const edit = !!(opts && opts.edit);
  let blkMap = null;
  if (Array.isArray(blocks)) { blkMap = {}; blocks.forEach(b => { if (b && b.id) blkMap[b.id] = b; }); }
  else if (typeof state !== 'undefined' && state.item && state.item.id === itemId) { blkMap = {}; (state.item.office_blocks || []).forEach(b => { if (b && b.id) blkMap[b.id] = b; }); }
  const lines = String(md || '').replace(/\r\n?/g, '\n').split('\n');
  const out = []; let i = 0; const para = [];
  let imgMeta = null; /* v0.17.0：紧挨在图片上一行的 gx-img 属性注释，只作用于下一张图片 */
  const flushP = () => { if (para.length) { out.push('<p>' + mdInline(para.join(' '), itemId) + '</p>'); para.length = 0; } };
  while (i < lines.length) {
    const ln = lines[i];
    const mm = ln.match(IMG_META_RE);
    if (mm) { flushP(); imgMeta = parseImgMeta(mm[1]); i++; continue; }
    /* v0.17.0 修复：gx-img 注释与图片之间允许空行（手工编辑 / 旧版序列化会留空行），空行不消耗待用属性 */
    if (imgMeta && /^\s*$/.test(ln)) { flushP(); i++; continue; }
    const metaHere = imgMeta; imgMeta = null;
    if (GX_TAIL_RE.test(ln)) { flushP(); if (edit) out.push('<p><br></p>'); i++; continue; }
    const bm = ln.match(OF_BLOCK_RE);
    if (bm) { flushP(); out.push(officeBlockCard(bm[1], itemId, blkMap ? (blkMap[bm[1]] || null) : null, edit)); i++; continue; }
    /* v0.18.0 彩色文本框：<!--gx-box #RRGGBB--> …普通 Markdown… <!--/gx-box--> → div.gx-box（编辑 / 只读同一套结构） */
    const gxb = ln.match(GX_BOX_OPEN_RE);
    if (gxb) {
      let j = i + 1;
      while (j < lines.length && !GX_BOX_CLOSE_RE.test(lines[j])) j++;
      if (j < lines.length) {
        flushP();
        const bg = gxb[1].toUpperCase();
        const innerMd = lines.slice(i + 1, j).join('\n');
        const innerHtml = innerMd.trim() ? mdToHtml(innerMd, itemId, blocks, opts) : '<p><br></p>';
        out.push('<div class="gx-box" data-box-color="' + bg + '" style="background-color:' + bg + '">' + innerHtml + '</div>');
        i = j + 1; continue;
      }
    }
    /* 带对齐的段落 / 标题（图文编辑模式的居左 / 居中 / 右对齐）：<p align="center">…</p>、<h2 align="right">…</h2> */
    const am = ln.match(/^<(p|h[2-4])(?:\s+align="(center|right|left)")?>([\s\S]*)<\/\1>\s*$/);
    if (am) {
      flushP();
      const tg = am[1], al = am[2];
      const st = (al && al !== 'left') ? ' style="text-align:' + al + '"' : '';
      out.push('<' + tg + st + '>' + mdInline(am[3], itemId) + '</' + tg + '>'); i++; continue;
    }
    /* v0.14.0 围栏代码块 → 代码区节点（标题栏 + 深色正文区；```lang 中的 language 写入 data-language 与 code.language-xxx；无 language → plaintext 显示 text） */
    if (/^```/.test(ln)) {
      flushP();
      const info = ln.replace(/^```+/, '').trim();
      const lang = info ? info.split(/[\s{]/)[0] : 'plaintext';
      const buf = []; i++; while (i < lines.length && !/^```/.test(lines[i])) { buf.push(lines[i]); i++; } i++;
      out.push(codeBlockHtml(buf.join('\n'), lang, ''));
      continue;
    }
    if (/^\s*$/.test(ln)) { flushP(); i++; continue; }
    if (/^#{1,6}\s+/.test(ln)) { flushP(); const lvl = Math.max(2, Math.min(6, ln.match(/^#+/)[0].length)); const tx = ln.replace(/^#{1,6}\s+/, ''); out.push('<h' + lvl + '>' + mdInline(tx, itemId) + '</h' + lvl + '>'); i++; continue; }
    if (/^\s*[-*]\s+\[[ xX]\]\s+/.test(ln)) {
      /* v0.51：任务列表（阅读区右键「任务列表」）：- [ ] / - [x] → ul.md-tasks > li.md-task；方框不参与编辑输入，保存时还原为 Markdown */
      flushP();
      const items = [];
      while (i < lines.length && /^\s*[-*]\s+\[[ xX]\]\s+/.test(lines[i])) {
        const tm = lines[i].match(/^\s*[-*]\s+\[([ xX])\]\s+(.*)$/);
        const on = tm[1].toLowerCase() === 'x';
        items.push('<li class="md-task' + (on ? ' is-done' : '') + '"><span class="md-task-box" contenteditable="false" aria-hidden="true">' + (on ? '☑' : '☐') + '</span>' + mdInline(tm[2], itemId) + '</li>');
        i++;
      }
      out.push('<ul class="md-tasks">' + items.join('') + '</ul>');
      continue;
    }
    if (/^\s*[-*]\s+/.test(ln)) { flushP(); const items = []; while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) { items.push('<li>' + mdInline(lines[i].replace(/^\s*[-*]\s+/, ''), itemId) + '</li>'); i++; } out.push('<ul>' + items.join('') + '</ul>'); continue; }
    if (/^\s*\d+[.)]\s+/.test(ln)) { flushP(); const items = []; while (i < lines.length && /^\s*\d+[.)]\s+/.test(lines[i])) { items.push('<li>' + mdInline(lines[i].replace(/^\s*\d+[.)]\s+/, ''), itemId) + '</li>'); i++; } out.push('<ol>' + items.join('') + '</ol>'); continue; }
    if (/^>\s?/.test(ln)) {
      flushP(); const buf = []; while (i < lines.length && /^>\s?/.test(lines[i])) { buf.push(lines[i].replace(/^>\s?/, '')); i++; }
      /* v0.13.8（用户批注：上方灰底「来源…站点…抓取时间…」不再显示）：网页采集自动写在正文开头的来源引用块不再渲染；
         只过滤这一段固定格式（来源：开头 + 站点： + 抓取时间：），正文里自己的普通引用块照常显示。来源信息仍保留在条目元信息与正文底部来源链接 */
      const qt = buf.join(' ').replace(/\s+/g, ' ').trim();
      if (/^来源[:：]/.test(qt) && /站点[:：]/.test(qt) && /抓取时间[:：]/.test(qt) && qt.length <= 400) continue;
      out.push('<blockquote><p>' + mdInline(buf.join(' '), itemId) + '</p></blockquote>'); continue;
    }
    if (/^\s*(-{3,}|\*{3,})\s*$/.test(ln)) { flushP(); out.push('<hr>'); i++; continue; }
    if (/^\s*\|.*\|\s*$/.test(ln) && i + 1 < lines.length && /^\s*\|[\s:|-]+\|\s*$/.test(lines[i + 1])) {
      flushP();
      const cells = r => r.trim().replace(/^\||\|$/g, '').split('|').map(c => mdInline(c.trim(), itemId));
      const head = cells(ln); i += 2; const rows = [];
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) { rows.push(cells(lines[i])); i++; }
      out.push('<table><thead><tr>' + head.map(h => '<th>' + h + '</th>').join('') + '</tr></thead><tbody>' + rows.map(r => '<tr>' + r.map(c => '<td>' + c + '</td>').join('') + '</tr>').join('') + '</tbody></table>');
      continue;
    }
    const mediaHtml = mdMediaBlock(ln, itemId, edit);
    if (mediaHtml) { flushP(); out.push(mediaHtml); i++; continue; }
    const imgHtml = mdImageBlock(ln, itemId, edit, metaHere);
    if (imgHtml) {
      flushP();
      /* v0.23.0：图片下一行（允许隔空行）的 <!--gx-cap …--> 作为这张图的图注，消费掉该注释行 */
      let j = i + 1;
      while (j < lines.length && /^\s*$/.test(lines[j])) j++;
      const cm = j < lines.length ? lines[j].match(GX_CAP_RE) : null;
      const cap = cm ? String(cm[1] || '').replace(/\s+/g, ' ').trim() : '';
      out.push(cap ? mdImageBlock(ln, itemId, edit, metaHere, cap) : imgHtml);
      i = cap ? j + 1 : i + 1;
      continue;
    }
    if (GX_CAP_RE.test(ln)) { flushP(); i++; continue; }   /* 不紧跟图片的图注注释行：忽略 */
    para.push(ln.trim()); i++;
  }
  flushP();
  return out.join('\n');
}

function renderDetail() {
  const it = state.item, box = $('#detail');
  if (!it) { box.innerHTML = '<div class="detail-empty"><svg class="ic"><use href="#i-book"></use></svg><span>从左侧选一篇资料开始阅读</span></div>'; return; }
  /* v0.13.0：重渲染详情前，先把正文里的两种编辑态安顿好 ——
     ① 图文编辑模式：卸下工具栏与监听；若有未保存修改，暂存到 state.bodyDraft，渲染后原样恢复（不丢字）
     ② 嵌入的办公编辑器：把外壳与蓝工具栏内容取下来放内存，渲染后由 OfficeUI.reattachEmbed() 原位装回（不打断编辑） */
  const keepEmbed = !!(window.OfficeUI && OfficeUI.isEmbedOpen && OfficeUI.isEmbedOpen());
  if (keepEmbed && OfficeUI.detachEmbed) OfficeUI.detachEmbed();
  if (window.BodyEdit && BodyEdit.isActive()) BodyEdit.destroy();
  const T = typeOf(it.type);
  const wl = it.whitelist || { state: 'unmarked' };
  const lvl = it.security_level || 'public';
  const chars = plainChars(it.body);
  const chunks = (it.elements && it.elements.length) ? it.elements.length : chunkCount(it.body);
  const srcLabel = it.source ? (it.source.label || it.source.site || it.source.url || '网页') : '手记';
  const cat = it.category || '未分类';
  const catList = Array.from(new Set([cat].concat(CATS).filter(Boolean)));
  const tags = (it.tags || []).map(t => `<span class="tag-chip">#${esc(t)}<button type="button" data-action="untag" data-tag="${esc(t)}" title="移除标签">×</button></span>`).join('');
  const WLB = { active: ['active', '白名单 · 受软件保护'], stale: ['stale', '白名单 · 已失效'], pending: ['pending', '白名单 · 待复核'], blocked: ['blocked', '白名单 · 拦截'], unmarked: ['', '未加入白名单'] };
  const wb = WLB[wl.state] || WLB.unmarked;
  let wlTxt, wlActs;
  if (wl.state === 'active') {
    wlTxt = `受软件保护：禁止导出，不接受外部 AI 引用与分析 · 用途：智能分析、总结页外部引擎${wl.mark_id ? ' · 标记号 ' + esc(wl.mark_id) : ''}${wl.marked_at ? ' · ' + esc(fmtTime(wl.marked_at)) : ''}`;
    wlActs = '<button class="btn btn-ghost sm" id="btnWlClear" type="button">移出白名单</button>';
  } else if (wl.state === 'stale') {
    wlTxt = '内容在标记后被修改：白名单标记已失效（仍视为受保护），请重新确认或移出白名单。';
    wlActs = '<button class="btn btn-soft sm" id="btnWl" type="button">重新确认保护</button><button class="btn btn-ghost sm" id="btnWlClear" type="button">移出白名单</button>';
  } else if (wl.state === 'pending') {
    wlTxt = '标记未经软件写入或事件链不完整，保护不生效；请重新标记。';
    wlActs = '<button class="btn btn-soft sm" id="btnWl" type="button">重新标记</button><button class="btn btn-ghost sm" id="btnWlClear" type="button">移出</button>';
  } else {
    wlTxt = '未加入白名单：可导出、可被外部 AI 引用（需通用库 + 出站总开关开启）。加入后禁止导出、不被外部 AI 引用与分析。';
    wlActs = '<button class="btn btn-ghost sm" id="btnWl" type="button">加入白名单</button>';
  }
  const secOpts = ['public', 'internal', 'private', 'confidential'].map(k => `<button type="button" class="sec-opt lv-${k}${k === lvl ? ' on' : ''}" data-sec="${k}" title="${esc(SEC_DESC[k])}" aria-pressed="${k === lvl}">${SEC[k]}</button>`).join('');
  const lockRow = it.locked ? `<div class="lock-row" id="docLockRow"><span class="lock-badge"><svg class="ic"><use href="#i-lock"></use></svg>已锁定</span><div class="lock-txt">条目已锁定${it.locked_at ? '（' + esc(fmtTime(it.locked_at)) + '）' : ''}：不可编辑、重命名、删除；复制与导出不受影响。</div><button class="btn btn-ghost sm" id="btnUnlock" type="button">解锁</button></div>` : '';
  const lockDis = it.locked ? ' disabled title="已锁定：请先解锁"' : '';
  const tab = state.detailTab || 'summary';
  const fav = isFav(it.id);
  const tabs = [['summary', '总结', '<span class="mono-n" id="tabSumBadge"></span>'], ['body', '正文', ''], ['json', '结构化数据', '<span class="mono-n">JSON</span>'], ['ver', '版本', `<span class="mono-n">${esc(it.version || 1)}</span>`], ['log', '操作日志', '<span class="mono-n" id="tabLogN"></span>']];
  box.innerHTML = `
    <div class="detail-top">
      <div class="crumbs"><span>${esc(it.library_name || '知识库')}</span><i>›</i><span>${esc(cat)}</span><i>›</i><span class="cur">${esc(it.title)}</span></div>
      <div class="detail-actions">
        <button class="btn btn-soft sm" id="btnCtx" type="button" title="复制为 AI 上下文：打包成 AI 可直接读取的格式"><svg class="ic"><use href="#i-sparkle"></use></svg><span class="btn-tx">复制为 AI 上下文</span></button>
        <button class="icon-btn" id="btnExport" type="button" title="导出为 Markdown 文件"${it.export_blocked ? ' disabled style="opacity:.4;cursor:not-allowed"' : ''}><svg class="ic"><use href="#i-download"></use></svg></button>
        <button class="icon-btn" id="btnNoteExport" type="button" title="导出图文笔记（自包含 HTML）"${it.export_blocked ? ' disabled style="opacity:.4;cursor:not-allowed"' : ''}><svg class="ic"><use href="#i-note"></use></svg></button>
        <button class="icon-btn" id="btnEdit" type="button" title="${it.locked ? '条目已锁定：解锁后可编辑' : '编辑标题 / 主题 / 正文'}"${it.locked ? ' disabled style="opacity:.4;cursor:not-allowed"' : ''}><svg class="ic"><use href="#i-pencil"></use></svg></button>
        <button class="icon-btn" id="btnEgress" type="button" title="出站资格自检（本地判定）"><svg class="ic"><use href="#i-shield"></use></svg></button>
      </div>
    </div>
    <div class="detail-inner detail-head" id="detailHead">
      <div class="doc-title-row">
        <h1 class="doc-title" id="docTitle">${esc(it.title)}</h1>
        <button class="side-hide-btn" id="btnSideHide" type="button" aria-controls="mdToc" aria-expanded="${rightHideState() ? 'false' : 'true'}" title="${rightHideState() ? '展开右侧边栏（大纲、附件等侧栏模块）' : '隐藏右侧边栏（只收起大纲、附件等侧栏模块，不影响批注）'}"><svg class="ic" aria-hidden="true"><use href="#${rightHideState() ? 'i-eye' : 'i-eye-off'}"></use></svg><span class="tf-tx">${rightHideState() ? '展开侧边' : '隐藏侧边'}</span></button>
        <button class="tabs-fold fav-btn${fav ? ' on' : ''}" id="btnFav" type="button" aria-pressed="${fav ? 'true' : 'false'}" title="${fav ? '已收藏（本机置顶）：点击取消收藏' : '收藏（仅存本机，置顶到最前）'}"><svg class="ic"><use href="#i-star"></use></svg><span class="tf-tx">${fav ? '已收藏' : '收藏'}</span></button>
        <button class="tabs-fold" id="btnInfoFold" type="button" aria-controls="detailInfo" aria-expanded="true"><span class="tf-tx">折叠信息区</span><svg class="ic"><use href="#i-chevron-down"></use></svg></button>
      </div>
      <div class="detail-info" id="detailInfo">
        <div class="doc-meta">
          <span class="badge" style="color:#4A4A45;background:#EFEFEA">${esc(T.label)}</span>
          <span class="meta-cat">分类 <span class="sel-wrap"><select id="metaCat" aria-label="分类"${lockDis}>${catList.map(c => `<option value="${esc(c)}"${c === cat ? ' selected' : ''}>${esc(c)}</option>`).join('')}</select><svg class="ic"><use href="#i-chevron-down"></use></svg></span></span>
          <span class="sep">·</span><span>主题 <b class="src">${esc(it.topic || '通用')}</b></span>
          <span class="sep">·</span><span>来源 <b class="src">${esc(srcLabel)}</b></span>
          <span class="sep">·</span><span>导入 ${esc(String(it.created || it.updated || '').slice(0, 10))}</span>
          <span class="sep">·</span><span>${chars} 字 · ${chunks} 个分块</span>
          ${(it.elements && it.elements.length) ? '<span class="sep">·</span><span>混合内容 · ' + it.elements.length + ' 个元素</span>' : ''}
          ${it.export_blocked ? '<span class="sep">·</span><span class="type-chip protect">' + (wl.protected ? '受保护 · 禁止导出' : '敏感库 · 禁止导出') + '</span>' : ''}
        </div>
        <div class="tag-row">${tags}<input class="tag-input" id="tagInput" type="text" placeholder="＋ 标签，回车" maxlength="14" autocomplete="off"${lockDis}></div>
        <div class="doc-path">存放位置 <code>data/${esc(it.folder || '')}/</code> · 条目 ID <code>${esc(it.id)}</code></div>
        <div class="wl-row"><span class="wl-badge ${wb[0]}">${wb[1]}</span><div class="wl-txt">${wlTxt}</div><div class="wl-acts">${wlActs}</div></div>
        ${lockRow}
        <div class="sec-row" id="v5SecRow" data-v5sec-item="${esc(it.id)}">
          <span class="sec-ic"><svg class="ic"><use href="#i-shield"></use></svg></span>
          <div class="sec-tx"><div class="sec-t"><b>保密级别</b><span class="sec-badge lv-${esc(lvl)}">${esc(SEC[lvl] || lvl)}</span>${it.library_mode === 'sensitive' ? '<span class="sec-inlib">敏感库 · 禁止出网</span>' : ''}</div><span class="sec-desc">${esc(SEC_DESC[lvl] || '')}</span></div>
          <div class="sec-opts" id="secOpts" role="group" aria-label="保密级别">${secOpts}</div>
        </div>
        <div id="sumBarSlot"></div>
      </div>
    </div>
    <div class="detail-tabs" id="detailTabs" role="tablist">
      ${tabs.map(([k, label, extra]) => `<button class="dtab${k === tab ? ' active' : ''}" type="button" role="tab" data-tab="${k}">${label}${extra}</button>`).join('')}
    </div>
    <div class="body-bar" id="bodyBar" hidden></div>
    <div class="detail-inner detail-body" id="detailBody">
      <div class="tab-body" id="tabBody"></div>
      <div id="egressOut"></div>
    </div>`;
  paintSumBar();
  renderTabBody();
  syncInfoFold();
  if ($('#btnInfoFold')) $('#btnInfoFold').onclick = () => toggleInfoFold();
  if ($('#btnFav')) $('#btnFav').onclick = () => {
    const on = toggleFav(it.id);
    const b = $('#btnFav');
    if (b) {
      b.classList.toggle('on', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
      b.title = on ? '已收藏（本机置顶）：点击取消收藏' : '收藏（仅存本机，置顶到最前）';
      const tx = b.querySelector('.tf-tx'); if (tx) tx.textContent = on ? '已收藏' : '收藏';
    }
    toast(on ? '已收藏：本机置顶（只存在这台电脑）' : '已取消收藏');
    /* 列表置顶顺序变化：只重画列表，不动详情 */
    if (!state.q) { try { applyItemFilter(); } catch (e) { /* ignore */ } }
    renderList();
  };
  syncTabsPad();
  if (keepEmbed && window.OfficeUI && OfficeUI.reattachEmbed) {
    if (!OfficeUI.reattachEmbed()) {
      /* 原则上不会走到：新详情里没有正文舞台时，放弃嵌入编辑并按最新数据重渲染正文 */
      try { if (OfficeUI.state) { OfficeUI.state.dirty = false; OfficeUI._closeNow().then(() => { if (state.detailTab === 'body') renderTabBody(); }); } } catch (e) { /* ignore */ }
    }
  }
  // —— 绑定 ——
  const catSel = $('#metaCat');
  if (catSel) catSel.onchange = () => patchItem({ category: catSel.value }, '已修改分类');
  const tagIn = $('#tagInput');
  if (tagIn) tagIn.onkeydown = e => {
    if (e.key !== 'Enter') return;
    e.preventDefault();
    const parts = tagIn.value.split(/[,，、\s]+/).map(x => x.replace(/^#/, '').trim()).filter(Boolean);
    if (!parts.length) return;
    const cur = (it.tags || []).slice();
    parts.forEach(p => { if (!cur.includes(p)) cur.push(p); });
    patchItem({ tags: cur }, '已添加标签');
  };
  box.querySelectorAll('[data-action="untag"]').forEach(b => b.onclick = () => {
    const t = b.dataset.tag;
    patchItem({ tags: (it.tags || []).filter(x => x !== t) }, '已移除标签 #' + t);
  });
  const bindWl = () => { if ($('#btnWl')) $('#btnWl').onclick = openWlModal; if ($('#btnWlClear')) $('#btnWlClear').onclick = openUnprotectModal; };
  bindWl();
  if ($('#btnUnlock')) $('#btnUnlock').onclick = () => runItemAction('lock', it.id);
  if ($('#btnEdit')) $('#btnEdit').onclick = openEditModal;
  if ($('#btnExport')) $('#btnExport').onclick = () => { if (!it.export_blocked) exportItem(); };
  if ($('#btnNoteExport')) $('#btnNoteExport').onclick = () => { if (!it.export_blocked) exportNoteHtml(); };
  if ($('#btnCtx')) $('#btnCtx').onclick = async () => { try { const d = await api('/items/' + encodeURIComponent(it.id) + '/export?format=md'); copyText(d.content, '已复制 AI 上下文（Markdown 全文）'); } catch (e) { toast(e.message); } };
  if ($('#btnEgress')) $('#btnEgress').onclick = runEgressCheck;
  if ($('#btnSideHide')) $('#btnSideHide').onclick = toggleRightHide;
  box.querySelectorAll('#secOpts .sec-opt').forEach(b => b.onclick = () => changeSec(b.dataset.sec));
  box.querySelectorAll('#detailTabs .dtab').forEach(b => b.onclick = () => switchDetailTab(b.dataset.tab));
  syncRightHide();
}

function switchDetailTab(k) {
  if (k === state.detailTab) return;
  const go = () => doSwitchDetailTab(k);
  /* 离开正文页签前：嵌入的办公编辑器 / 图文编辑有未保存修改先询问（保存并切换 / 放弃 / 继续编辑） */
  if (window.OfficeUI && OfficeUI.isEmbedOpen && OfficeUI.isEmbedOpen()) { OfficeUI.closeEmbed(go); return; }
  if (window.BodyEdit && BodyEdit.isActive() && BodyEdit.isDirty()) { BodyEdit.unsavedBox(go, '并切换'); return; }
  go();
}
function doSwitchDetailTab(k) {
  if (k === 'body') state._officeFail = null;
  state.detailTab = k;
  document.querySelectorAll('#detailTabs .dtab').forEach(b => b.classList.toggle('active', b.dataset.tab === k));
  renderTabBody();
  syncTabsPad();
}
function paintSumBar() {
  const slot = $('#sumBarSlot'); const s = state.summary;
  const badge = $('#tabSumBadge');
  if (!slot) return;
  if (!s || !s.present || !s.parse_ok) { slot.innerHTML = ''; if (badge) badge.textContent = s && s.present ? '解析失败' : '未生成'; return; }
  const stt = s.status || 'draft';
  const info = SUM_ST[stt] || SUM_ST.draft;
  const one = ((s.summary && s.summary.structured) || {}).one_liner || '';
  slot.innerHTML = `<div class="sum-bar"><span class="sb-lb">总结</span><span class="sb-tx"><b>一句话：</b>${esc(one)}</span><span class="sum-badge ${info[0]}">${info[1]}</span><button class="link-mini" type="button" id="sumBarGo">查看总结页 →</button></div>`;
  const go = $('#sumBarGo'); if (go) go.onclick = () => switchDetailTab('summary');
  if (badge) badge.textContent = info[1];
}

function renderTabBody() {
  const box = $('#tabBody'); const it = state.item; if (!box || !it) return;
  if (findSt.open) closeFindBar(true); /* v0.16.0：换页签 / 重绘详情时旧的查找范围作废 */
  setDetailWide(false);
  state.tocHeads = null;
  const tab = state.detailTab || 'summary';
  if (tab !== 'body') {
    /* 非正文页签：蓝工具栏隐藏、图文编辑卸下 */
    box.classList.remove('of-only');
    if (window.BodyEdit && BodyEdit.isActive()) BodyEdit.destroy();
    const bar = $('#bodyBar'); if (bar) { bar.hidden = true; bar.innerHTML = ''; bar.classList.remove('has-office'); }
  }
  if (tab === 'summary') {
    box.innerHTML = '<div id="summaryPanel"><div class="detail-loading">正在读取总结页…</div></div><div id="similarPanel"></div>';
    paintSummaryTab();
    paintSimilar();
    return;
  }
  if (tab === 'body') {
    if (window.BodyEdit && BodyEdit.isActive()) BodyEdit.destroy();
    /* 关闭嵌入编辑器后的回调（app.js 先于 office-core.js 加载，这里挂上确保一定生效） */
    if (window.OfficeUI) OfficeUI.onEmbedClosed = onOfficeEmbedClosed;
    const flist = it.attachments || [];
    const of = (it.office && it.office.editable) ? it.office : null;
    const embedOn = !!(window.OfficeUI && OfficeUI.isEmbedOpen && OfficeUI.isEmbedOpen(it.id));
    const skipMount = state._skipBodyMount === it.id;
    /* v0.13.4（用户批注：文档条目要像 Word 一样在画面里直接编辑，不要先点「打开编辑器」）：
       独立办公文件条目（it.office.editable）的「正文」就是编辑器本身 —— 不再显示「打开编辑器」卡片与只读预览，
       打开条目 / 切回「正文」时自动进入嵌入编辑器（蓝工具栏 = 该类型编辑器工具条 + 标题·状态·下载·保存），点哪改哪 */
    if (of && window.OfficeUI) {
      box.classList.add('of-only');
      state.tocHeads = null;
      const fail = state._officeFail === it.id;
      box.innerHTML = '<div class="body-stage" id="bodyStage">' +
        (fail ? '<div class="detail-loading of-fail">编辑器打开失败：请检查该文件是否损坏，或刷新页面后重试。</div>'
              : '<div class="detail-loading">正在打开编辑器…</div>') + '</div>';
      const obar = $('#bodyBar');
      if (obar) {
        if (fail) { obar.hidden = true; obar.innerHTML = ''; obar.classList.remove('has-office'); }
        else if (!embedOn) { obar.hidden = false; obar.innerHTML = ''; obar.classList.add('has-office'); }
      }
      if (!embedOn && !fail && !skipMount) {
        /* 从其它页签切回「正文」：自动重新进入编辑器（openItem 首次打开由 autoOffice 定时器负责，避免重复调用） */
        setTimeout(() => {
          if (!state.item || state.item.id !== it.id || state.detailTab !== 'body') return;
          if (OfficeUI.isEmbedOpen && OfficeUI.isEmbedOpen()) return;
          openOfficeItem(it.id);
        }, 30);
      }
      return;
    }
    box.classList.remove('of-only');
    let inner = '<div class="body-stage" id="bodyStage" hidden></div>';
    inner += '<div class="md-wrap" id="mdWrap"><div class="md-main">';
    /* v0.13.0：正文 = 图文编辑模式（内容由 mdToHtml(..., {edit:true}) 渲染后交给 BodyEdit.mount 接管）；旧的「正文内办公块」插入条已移除；v0.13.3 起蓝工具栏右侧「插入 ▾」也按用户要求移除，只保留「菜单 ▾」 */
    inner += '<article class="md" id="mdArticle"></article>';
    // 正文底部的附件下载条：窄屏（≤1460，右侧栏隐藏）时可见；宽屏由右侧「附件」模块展示
    // v0.11.1：与右侧「附件」一致——点文件名用本机默认程序打开，右侧独立下载按钮
    if (flist.length) {
      const files = flist.map(f => `<span class="doc-file"><a class="df-open" href="#" data-tflocal="${esc(f.rel || '')}" title="用本机默认程序打开 ${esc(f.name)}（${esc(fmtSize(f.size))}）"><svg class="ic"><use href="#${attIcon(f)}"></use></svg><span class="df-name">${esc(f.name)}</span><i>${esc(fmtSize(f.size))}</i></a>${attDlBtn('df-dl', it, f)}</span>`).join('');
      inner += `<div class="doc-files" id="docFilesBar"><span class="df-lb">附件文件</span>${files}<button class="df-all" type="button" data-att-act="all" title="把全部附件打包成一个 ZIP 下载"><svg class="ic"><use href="#i-download"></use></svg>全部下载</button></div>`;
    }
    if (it.elements && it.elements.length) {
      inner += `<section class="md-pool"><div class="mp-head"><div><h3>混合内容元素（${it.elements.length}）</h3><p>正文按章节拆为独立元素（各自带 内容.md / 版本/ / 操作日志.jsonl），可被全文检索独立命中</p></div></div><div class="el-list">` +
        it.elements.map(e => `<div class="el-row"><span class="el-ord">${esc(e.order)}</span><span class="type-chip">${esc(EL_TYPE[e.type] || e.type)}</span><span class="el-title">${esc(e.title)}</span><code>${esc(e.el_id)}</code></div>`).join('') + '</div></section>';
    }
    if (it.source && it.source.url) inner += `<div class="doc-path" style="margin-top:12px">来源链接：<a href="${esc(it.source.url)}" target="_blank" rel="noopener noreferrer" style="color:#8B5A26;word-break:break-all">${esc(it.source.url)}</a>${it.source.site ? ' · ' + esc(it.source.site) : ''}${it.source.captured_at ? ' · 抓取于 ' + esc(fmtTime(it.source.captured_at)) : ''}</div>`;
    inner += '</div><aside class="md-toc" id="mdToc" aria-label="正文大纲与附件" hidden></aside></div>';
    box.innerHTML = inner;
    const art = $('#mdArticle');
    if (art) { art.dataset.itemId = it.id; art.dataset.annArticle = ''; art.dataset.annScope = 'body'; } /* 阅读批注据此加载本条目的「批注.json」 */
    /* 有暂存的未保存草稿（如改了分类 / 标签导致详情重渲染）：原样恢复编辑区内容，不丢字 */
    const draft = (!embedOn && state.bodyDraft && state.bodyDraft.itemId === it.id && (typeof state.bodyDraft.html === 'string' || typeof state.bodyDraft.md === 'string')) ? state.bodyDraft : null;
    if (art) art.innerHTML = draft ? (typeof draft.html === 'string' ? draft.html : mdToHtml(draft.md || '', it.id, it.office_blocks || [], { edit: true })) : mdToHtml(it.body || '', it.id, it.office_blocks || [], { edit: true });
    bindLocalOpen($('#docFilesBar'), it);
    bindBodyOfficeActs(it);
    if (embedOn) {
      /* 办公编辑器仍嵌在正文里（详情因改分类 / 标签等重渲染）：舞台与蓝工具栏由 renderDetail 里的 OfficeUI.reattachEmbed() 原位装回 */
      const mw = $('#mdWrap'); if (mw) mw.hidden = true;
      paintOutline();
      return;
    }
    if (!skipMount) {
      mountBodyEdit(!!draft);
      if (window.OfficeInline) OfficeInline.hydrate(art, it);
    }
    else {
      const bar = $('#bodyBar'); if (bar) { bar.hidden = false; bar.innerHTML = ''; bar.classList.remove('has-office'); }
    }
    paintOutline();
    return;
  }
  if (tab === 'json') {
    const txt = JSON.stringify(itemJson(it), null, 2);
    box.innerHTML = `<div class="code-panel"><div class="cp-head"><span>${esc(it.id)} · frontmatter.json</span><button class="cp-copy" type="button" id="jsonCopy">复制</button></div><pre class="json-pre">${esc(txt)}</pre></div><p class="code-note">以上为条目的结构化元信息（YAML 头 + 清单）；正文以 Markdown 保存在 <code>正文.md</code>。</p>`;
    const b = $('#jsonCopy'); if (b) b.onclick = () => copyText(txt, '已复制结构化数据 JSON');
    return;
  }
  if (tab === 'ver') {
    /* v0.15.0（P1-1）：历史版本页签 —— 读 GET /items/{id}/versions 画列表 / 查看 / 对比 / 恢复；
       接口不可用（旧服务 / 读取失败）时退回原来的静态「当前版本」页，外观与之前完全一样 */
    const vs = state.versions;
    if (vs && vs.itemId === it.id && vs.itemVersion === it.version) {
      if (vs.ok) { paintVersions(); return; }
      renderVerLegacy(it); return;
    }
    const tok = reqToken('versions');
    box.innerHTML = '<div class="detail-loading">正在读取历史版本…</div>';
    api('/items/' + encodeURIComponent(it.id) + '/versions').then(d => {
      if (reqStale('versions', tok) || !state.item || state.item.id !== it.id) return;
      state.versions = { itemId: it.id, itemVersion: it.version, ok: true, data: d, cache: {}, view: {}, cmp: null, diff: null };
      if (state.detailTab === 'ver' && state.item && state.item.id === it.id) paintVersions();
    }).catch(() => {
      if (reqStale('versions', tok) || !state.item || state.item.id !== it.id) return;
      state.versions = { itemId: it.id, itemVersion: it.version, ok: false };
      if (state.detailTab === 'ver' && state.item && state.item.id === it.id) renderVerLegacy(it);
    });
    return;
  }
  if (tab === 'log') {
    if (!state.itemEvents) {
      box.innerHTML = '<div class="detail-loading">正在读取条目操作日志…</div>';
      const logTok = reqToken('events'); /* v0.15.0（P0-3）：日志读取同样带令牌，慢响应不写入别的条目 */
      api('/items/' + encodeURIComponent(it.id) + '/events').then(d => {
        if (reqStale('events', logTok) || !state.item || state.item.id !== it.id) return;
        state.itemEvents = d.events || [];
        const n = $('#tabLogN'); if (n) n.textContent = String(state.itemEvents.length);
        if (state.detailTab === 'log' && state.item && state.item.id === it.id) renderTabBody();
      }).catch(e => {
        if (reqStale('events', logTok) || !state.item || state.item.id !== it.id || state.detailTab !== 'log') return;
        box.innerHTML = `<div class="detail-loading">读取失败：${esc(e.message)}</div>`;
      });
      return;
    }
    const evs = state.itemEvents.slice().reverse();
    if (!evs.length) { box.innerHTML = '<div class="detail-loading">该条目暂无操作日志</div>'; return; }
    box.innerHTML = `<div class="ev-list">${evs.map(e => `<div class="ev-row"><span class="ev-seq">#${esc(e.seq)}</span><span class="ev-act">${esc(EV_LABEL[e.action] || e.action)}</span><span class="ev-time">${esc(fmtTime(e.at))}</span><code class="ev-hash" title="${esc(e.event_hash || '')}">${esc(String(e.event_hash || '').slice(0, 18))}…</code></div>`).join('')}</div><p class="code-note">以上事件来自条目自身的 <code>操作日志.jsonl</code>（哈希链，只追加不修改）。</p>`;
  }
}

/* ---------- v0.15.0（P1-1）：历史版本 —— 列表 / 单版查看 / 行级差异对比 / 恢复为新版本 ---------- */
/* 接口不可用时的原静态页（与 v0.14.1 及以前完全一致：只显示当前版本卡片） */
function renderVerLegacy(it) {
  const box = $('#tabBody'); if (!box) return;
  const v = it.version || 1;
  box.innerHTML = `<div class="ver-list"><div class="ver-item cur"><span class="ver-dot"></span><div><div class="ver-top">v${esc(v)} <span class="ver-now">当前版本</span><span class="ver-time">${esc(fmtTime(it.updated))}</span></div><div class="ver-note">当前正文 ${plainChars(it.body)} 字 · 内容指纹 <code>${esc(String(it.content_hash || '').slice(0, 24))}…</code></div></div></div></div><p class="code-note">每次保存都会在条目的 <code>版本/</code> 目录写一份完整快照（<code>v0001.md</code>、<code>v0002.md</code> …）；历史版本不参与默认检索。</p>`;
}
async function getVersionMd(itemId, n, st) {
  if (st && st.cache && st.cache[n] != null) return st.cache[n];
  const d = await api('/items/' + encodeURIComponent(itemId) + '/versions/' + encodeURIComponent(n));
  const md = String(d.markdown || '');
  if (st && st.cache) st.cache[n] = md;
  return md;
}
/* 行级差异：LCS 动态规划（文档过大时退化为首尾相同 + 中段删 / 增，避免占内存）；输出 + 行 / - 行 / 未变行 */
function versionLineDiff(a, b) {
  const A = String(a == null ? '' : a).replace(/\r\n?/g, '\n').split('\n');
  const B = String(b == null ? '' : b).replace(/\r\n?/g, '\n').split('\n');
  if (A.length && A[A.length - 1] === '') A.pop();
  if (B.length && B[B.length - 1] === '') B.pop();
  const n = A.length, m = B.length, ops = [];
  if (n * m > 600000 || Math.max(n, m) > 4000) {
    let p = 0; while (p < n && p < m && A[p] === B[p]) p++;
    let s = 0; while (s < n - p && s < m - p && A[n - 1 - s] === B[m - 1 - s]) s++;
    for (let i = 0; i < p; i++) ops.push([' ', A[i]]);
    for (let i = p; i < n - s; i++) ops.push(['-', A[i]]);
    for (let j = p; j < m - s; j++) ops.push(['+', B[j]]);
    for (let i = n - s; i < n; i++) ops.push([' ', A[i]]);
  } else {
    const dp = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
    for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) {
      dp[i][j] = A[i] === B[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
    let i = 0, j = 0;
    while (i < n && j < m) {
      if (A[i] === B[j]) { ops.push([' ', A[i]]); i++; j++; }
      else if (dp[i + 1][j] >= dp[i][j + 1]) { ops.push(['-', A[i]]); i++; }
      else { ops.push(['+', B[j]]); j++; }
    }
    while (i < n) ops.push(['-', A[i++]]);
    while (j < m) ops.push(['+', B[j++]]);
  }
  let adds = 0, dels = 0;
  const html = ops.map(([t, line]) => {
    if (t === '+') adds++; else if (t === '-') dels++;
    const cls = t === '+' ? 'vd-add' : (t === '-' ? 'vd-del' : 'vd-same');
    const sig = t === '+' ? '+' : (t === '-' ? '-' : ' ');
    return `<div class="vd-line ${cls}"><span class="vd-sig">${sig}</span><span class="vd-tx">${line === '' ? ' ' : esc(line)}</span></div>`;
  }).join('');
  return { adds, dels, html: (adds || dels) ? html : '<div class="vd-empty">两个版本内容相同。</div>' };
}
function paintVersions() {
  const box = $('#tabBody'), it = state.item, st = state.versions;
  if (!box || !it || !st || !st.ok) return;
  const vs = (st.data && st.data.versions) || [];
  if (!vs.length) { renderVerLegacy(it); return; }
  if (!st.view) st.view = {};
  const curV = (vs.find(v => v.current) || vs[0]).version;
  if (!st.cmp) st.cmp = { old: vs.length > 1 ? vs[1].version : curV, neu: curV };
  const opts = (sel) => vs.map(v => `<option value="${esc(v.version)}"${v.version === sel ? ' selected' : ''}>v${esc(v.version)}${v.current ? '（当前）' : ''}</option>`).join('');
  const rows = vs.map(v => {
    const open = !!st.view[v.version];
    const body = st.cache && st.cache[v.version] != null ? st.cache[v.version] : '';
    return `<div class="ver-item${v.current ? ' cur' : ''}" data-ver="${esc(v.version)}">
      <span class="ver-dot"></span>
      <div class="ver-main">
        <div class="ver-top">v${esc(v.version)}${v.current ? ' <span class="ver-now">当前版本</span>' : ''}<span class="ver-time">${esc(fmtTime(v.updated_at))}</span>
          <span class="ver-acts">
            <button class="btn btn-ghost sm" type="button" data-ver-view="${esc(v.version)}" aria-expanded="${open ? 'true' : 'false'}">${open ? '收起' : '查看'}</button>
            ${v.current ? '' : `<button class="btn btn-ghost sm" type="button" data-ver-restore="${esc(v.version)}">恢复为此版本</button>`}
          </span>
        </div>
        <div class="ver-note">正文 ${esc(v.chars)} 字 · 内容指纹 <code>${esc(String(v.sha256 || '').slice(7, 19))}…</code></div>
        <pre class="ver-md" data-ver-box="${esc(v.version)}"${open ? '' : ' hidden'}>${esc(body)}</pre>
      </div>
    </div>`;
  }).join('');
  const diff = st.diff;
  box.innerHTML = `<div class="ver-list ver-history">
    <div class="ver-tools">
      <span class="ver-tools-lb">对比版本</span>
      <span class="sel-wrap"><select id="verOld" aria-label="旧版本">${opts(st.cmp.old)}</select><svg class="ic"><use href="#i-chevron-down"></use></svg></span>
      <span class="ver-arrow">→</span>
      <span class="sel-wrap"><select id="verNew" aria-label="新版本">${opts(st.cmp.neu)}</select><svg class="ic"><use href="#i-chevron-down"></use></svg></span>
      <button class="btn btn-soft sm" id="verDiffBtn" type="button">对比差异</button>
      <span class="ver-diffstat" id="verDiffStat">${diff ? esc(diff.stat) : ''}</span>
    </div>
    <div class="ver-diff" id="verDiff"${diff ? '' : ' hidden'}>${diff ? diff.html : ''}</div>
    ${rows}
  </div>
  <p class="code-note">版本快照保存在条目的 <code>版本/</code> 目录（<code>v0001.md</code>、<code>v0002.md</code> …）；「恢复为此版本」会把该版正文存为新版本（旧快照全部保留、标题 / 分类 / 标签不变），历史版本不参与默认检索。</p>`;
  bindVersionTab(it, st);
}
function bindVersionTab(it, st) {
  const box = $('#tabBody'); if (!box) return;
  const diffBtn = $('#verDiffBtn');
  if (diffBtn) diffBtn.onclick = () => once(diffBtn, async () => {
    const so = $('#verOld'), sn = $('#verNew');
    const a = parseInt(so ? so.value : '', 10), b = parseInt(sn ? sn.value : '', 10);
    if (!a || !b) return;
    if (a === b) {
      st.cmp = { old: a, neu: b };
      st.diff = { stat: '请选择两个不同的版本', html: '<div class="vd-empty">请选择两个不同的版本再对比。</div>' };
      if (state.versions === st && state.detailTab === 'ver') paintVersions();
      return;
    }
    try {
      const [ma, mb] = await Promise.all([getVersionMd(it.id, a, st), getVersionMd(it.id, b, st)]);
      if (state.versions !== st || !state.item || state.item.id !== it.id) return;
      const d = versionLineDiff(ma, mb);
      st.cmp = { old: a, neu: b };
      st.diff = { stat: `v${a} → v${b}：+${d.adds} 行 / -${d.dels} 行`, html: d.html };
      if (state.detailTab === 'ver') paintVersions();
    } catch (e) { toast(e.message); }
  });
  box.querySelectorAll('[data-ver-view]').forEach(b => b.onclick = () => once(b, async () => {
    const n = parseInt(b.dataset.verView, 10);
    const pre = box.querySelector('[data-ver-box="' + n + '"]');
    if (!pre) return;
    const open = pre.hidden;
    if (open && !(st.cache && st.cache[n] != null)) {
      try {
        const md = await getVersionMd(it.id, n, st);
        if (state.versions !== st) return;
        pre.textContent = md;
      } catch (e) { toast(e.message); return; }
    }
    pre.hidden = !open;
    st.view[n] = open;
    b.textContent = open ? '收起' : '查看';
    b.setAttribute('aria-expanded', open ? 'true' : 'false');
  }));
  box.querySelectorAll('[data-ver-restore]').forEach(b => b.onclick = () => {
    const n = parseInt(b.dataset.verRestore, 10);
    if (n) versionRestorePrompt(it, n);
  });
}
/* 恢复前守卫：正文有未保存修改 → P0-2 同一套三选一（继续编辑 / 放弃修改 / 保存并恢复）；有暂存草稿 → 确认是否丢弃 */
function versionRestorePrompt(it, ver) {
  const go = () => doRestoreVersion(it.id, ver);
  if (window.BodyEdit && BodyEdit.isActive() && BodyEdit.isDirty()) { BodyEdit.unsavedBox(go, '并恢复'); return; }
  if (state.bodyDraft && state.bodyDraft.itemId === it.id) {
    confirmBox('正文有未保存的修改', '恢复历史版本会丢弃你尚未保存的正文草稿（不会影响其它条目）。确定继续？', '丢弃草稿并恢复', () => { state.bodyDraft = null; go(); });
    return;
  }
  go();
}
async function doRestoreVersion(itemId, ver) {
  const it = state.item; if (!it || it.id !== itemId) return;
  const curV = it.version || 1;
  confirmBox('恢复历史版本', `将把「${it.title}」的正文恢复为 v${ver} 的内容，并保存为新版本 v${curV + 1}。\n旧版本快照（v1 … v${curV}）都会保留、不会删除；标题 / 分类 / 主题 / 标签保持不变。`, `恢复为 v${ver} → v${curV + 1}`, async () => {
    try {
      const d = await api('/items/' + encodeURIComponent(itemId) + '/versions/' + encodeURIComponent(ver) + '/restore', {
        method: 'POST', body: JSON.stringify({ expected_version: curV })
      });
      if (!state.item || state.item.id !== itemId) return;
      state.item = d.item;
      state.versions = null;
      state.summary = null; state.similar = null; state.itemEvents = null;
      renderDetail();
      loadSummary(itemId); loadSimilar(itemId);
      try { await refreshItems(); } catch (e) { /* 列表刷新失败不影响恢复结果 */ }
      toast(`已从 v${d.restored_from || ver} 恢复为新版本 v${d.version || ''}`.trim());
    } catch (e) {
      toast(e.message);
      if (e && e.code === 'version_conflict') {
        /* 别人刚保存过：重新拉取条目并重画版本列表 */
        try {
          const f = await api('/items/' + encodeURIComponent(itemId));
          if (state.item && state.item.id === itemId) {
            state.item = f.item; state.versions = null;
            renderDetail();
            loadSummary(itemId); loadSimilar(itemId);
          }
        } catch (e2) { /* ignore */ }
      }
    }
  });
}

/* ---------- 正文右侧栏：大纲（参考语雀：点击跳转 + 滚动高亮 + 可收起）+ 附件模块（贴底，无附件显示「无」） ---------- */
function setDetailWide(on) {
  const h = $('#detailHead'), b = $('#detailBody');
  if (h) h.classList.toggle('has-toc', !!on);
  if (b) b.classList.toggle('has-toc', !!on);
  syncTabsPad();
}
/* 页签栏全宽白底，但页签文字与正文内容左缘对齐（按当前内容容器实测偏移设置 --tabs-pad）；
   v0.13.0：蓝工具栏（#bodyBar）紧贴页签栏正下方吸顶，--bar-top = 顶栏高度 + 页签栏实测高度 */
function syncTabsPad() {
  const tabs = $('#detailTabs'), pane = $('#detailPane'), body = $('#detailBody'), detail = $('#detail');
  if (!tabs || !pane || !body) return;
  const pad = body.getBoundingClientRect().left - pane.getBoundingClientRect().left + (parseFloat(getComputedStyle(body).paddingLeft) || 0);
  const padPx = Math.max(16, Math.round(pad)) + 'px';
  if (detail) {
    detail.style.setProperty('--tabs-pad', padPx);
    const topEl = document.querySelector('#detail .detail-top');
    const topH = topEl ? Math.round(topEl.getBoundingClientRect().height) || 53 : 53;
    const th = Math.round(tabs.getBoundingClientRect().height || 41);
    detail.style.setProperty('--tabs-top', topH + 'px');
    detail.style.setProperty('--bar-top', (topH + th) + 'px');
  } else {
    tabs.style.setProperty('--tabs-pad', padPx);
  }
}
/* v0.14.1（用户批注：按钮放在标题后面；折叠不包含标题）：
   按钮 #btnInfoFold 位于标题行 .doc-title-row（h1#docTitle 之后）；
   信息区 = #detailInfo（分类·主题·来源·字数、标签、存放位置、白名单、保密级别、一句话总结），折叠只收起它，标题始终保留；
   折叠状态记在 localStorage（所有条目共用同一偏好，刷新后保持）；折叠时 #detail 挂 .info-folded，按钮文案在「折叠信息区 / 展开信息区」间切换 */
function infoFoldState() {
  if (typeof state.infoFold !== 'boolean') {
    let f = false;
    try { f = localStorage.getItem('gx_info_fold') === '1'; } catch (e) { /* ignore */ }
    state.infoFold = f;
  }
  return state.infoFold;
}
function syncInfoFold() {
  const det = $('#detail'), btn = $('#btnInfoFold');
  const fold = infoFoldState();
  if (det) det.classList.toggle('info-folded', !!fold);
  if (!btn) return;
  btn.setAttribute('aria-expanded', fold ? 'false' : 'true');
  btn.title = fold ? '展开信息区（分类标签、存放位置、白名单、保密级别、一句话总结）' : '折叠信息区（分类标签、存放位置、白名单、保密级别、一句话总结）';
  const tx = btn.querySelector('.tf-tx'); if (tx) tx.textContent = fold ? '展开信息区' : '折叠信息区';
}
function toggleInfoFold() {
  state.infoFold = !infoFoldState();
  try { localStorage.setItem('gx_info_fold', state.infoFold ? '1' : '0'); } catch (e) { /* ignore */ }
  syncInfoFold();
  syncTabsPad();
}
function sizeSideToc() {
  const toc = $('#mdToc'), pane = $('#detailPane');
  if (!toc || !pane) return;
  /* v0.13.1：大纲与附件区顶部与正文资料区对齐（吸顶栏下方 X）；高度 = 面板可视高 − 顶部占位（顶栏 + 页签 + 蓝工具栏 + X）− 底部余量 */
  const det = $('#detail');
  const barTop = parseFloat((det && det.style.getPropertyValue('--bar-top')) || '') || 95;
  let x = 32;
  const main = document.querySelector('#detail .md-main');
  if (main) { const pt = parseFloat(getComputedStyle(main).paddingTop); if (!isNaN(pt)) x = pt; }
  toc.style.height = Math.max(240, pane.clientHeight - (barTop + 48 + x) - 18) + 'px';
  applySideTocTabs();
}
/* 右侧栏顶部切换标签（大纲 / 附件）：任一模块内容自然高度超过模块总高度 50% 时启用，否则上下排布 */
function tocTabsHtml() {
  const tab = state.tocTab === 'files' ? 'files' : 'outline';
  return '<div class="toc-tabs" role="tablist" aria-label="大纲与附件切换">' +
    `<button class="toc-tab${tab === 'outline' ? ' on' : ''}" type="button" role="tab" data-toctab="outline" aria-selected="${tab === 'outline'}">大纲</button>` +
    `<button class="toc-tab${tab === 'files' ? ' on' : ''}" type="button" role="tab" data-toctab="files" aria-selected="${tab === 'files'}">附件</button>` +
    '<button class="toc-caret" type="button" id="tocCaret" title="切换大纲 / 附件" aria-label="切换大纲 / 附件"><svg class="ic"><use href="#i-chevron-down"></use></svg></button>' +
    '</div>';
}
function measureSideToc() {
  const toc = $('#mdToc'); if (!toc) return { outline: 0, files: 0 };
  const head = toc.querySelector('.toc-head'), list = toc.querySelector('#tocList');
  const fhead = toc.querySelector('.tf-head'), flist = toc.querySelector('.tf-list');
  const outline = (head && list) ? (head.offsetHeight + 8 + list.scrollHeight) : 0;
  const files = flist ? ((fhead ? fhead.offsetHeight + 6 : 0) + flist.scrollHeight + 18) : ((fhead ? fhead.offsetHeight + 8 : 0) + 12);
  return { outline, files };
}
function syncTocToggleTitle() {
  const toc = $('#mdToc'), tg = $('#tocToggle');
  if (!toc || !tg) return;
  const col = toc.classList.contains('is-collapsed');
  tg.title = col ? '展开大纲' : '收起大纲';
  tg.setAttribute('aria-label', tg.title);
  tg.setAttribute('aria-expanded', String(!col));
}
function setSideTocTab(tab) {
  const toc = $('#mdToc'); if (!toc) return;
  state.tocTab = tab === 'files' ? 'files' : 'outline';
  if (toc.classList.contains('is-tabbed')) toc.dataset.toctab = state.tocTab;
  toc.querySelectorAll('.toc-tab').forEach(b => {
    const on = b.dataset.toctab === state.tocTab;
    b.classList.toggle('on', on);
    b.setAttribute('aria-selected', String(on));
  });
}
function applySideTocTabs() {
  const toc = $('#mdToc'); if (!toc) return;
  const nat = toc._nat || { outline: 0, files: 0 };
  const H = toc.clientHeight || 0;
  const hasOutline = !toc.classList.contains('no-outline');
  /* v0.41.0（用户要求）：「大纲 / 附件」始终做成标签卡切换，不再按内容高度 50% 决定是否合并上下排布 */
  const need = hasOutline;
  toc.classList.toggle('is-tabbed', need);
  if (need) {
    toc.classList.remove('is-collapsed');
    setSideTocTab(toc.dataset.toctab || state.tocTab);
  } else {
    toc.removeAttribute('data-toctab');
    let collapsed = false;
    try { collapsed = localStorage.getItem('gx_toc_collapsed') === '1'; } catch (e) { /* 本地存储不可用则默认展开 */ }
    toc.classList.toggle('is-collapsed', collapsed && hasOutline);
  }
  syncTocToggleTitle();
}
/* v0.11.1：附件行 = 左侧「序号 + 图标 + 文件名」点击用本机默认关联程序打开 + 右侧独立下载按钮 */

function paintOutline() {
  const art = $('#mdArticle'), toc = $('#mdToc');
  if (!art || !toc) return;
  const it = state.item || {};
  const hs = Array.from(art.querySelectorAll('h2, h3, h4'));
  const hasOutline = hs.length >= 2;
  let outlineHtml = '';
  if (hasOutline) {
    hs.forEach((h, i) => { h.id = 'md-h' + (i + 1); h.classList.add('md-heading'); });
    const minLvl = Math.min.apply(null, hs.map(h => Number(h.tagName.slice(1))));
    outlineHtml = '<div class="toc-main"><div class="toc-head"><span class="toc-lb">大纲</span><button class="toc-toggle" type="button" id="tocToggle" title="收起大纲" aria-label="收起大纲"><svg class="ic"><use href="#i-chevron-right"></use></svg></button></div><nav class="toc-list" id="tocList">' +
      hs.map(h => {
        const lv = Math.max(0, Math.min(2, Number(h.tagName.slice(1)) - minLvl));
        const tx = (h.textContent || '').trim();
        return `<button class="toc-item lv${lv}" type="button" data-toc-id="${esc(h.id)}" title="${esc(tx)}">${esc(tx)}</button>`;
      }).join('') + '</nav></div>';
  }
  toc.hidden = false;
  toc.classList.remove('is-collapsed', 'is-tabbed');
  toc.removeAttribute('data-toctab');
  toc.classList.toggle('no-outline', !hasOutline);
  toc.innerHTML = tocTabsHtml() + outlineHtml + sideFilesHtml(it);
  /* 先在「未折叠、未切标签」的完整状态下测两个模块的自然高度，再由 sizeSideToc 决定是否启用顶部切换标签 */
  toc._nat = measureSideToc();
  bindLocalOpen(toc, () => state.item || it);
  setDetailWide(true);
  sizeSideToc();
  bindTocScroll();
  if (!hasOutline) { state.tocHeads = null; return; }
  const tg = $('#tocToggle');
  if (tg) tg.onclick = () => {
    const col = toc.classList.toggle('is-collapsed');
    try { localStorage.setItem('gx_toc_collapsed', col ? '1' : '0'); } catch (e) { /* ignore */ }
    syncTocToggleTitle();
  };
  const tabs = toc.querySelector('.toc-tabs');
  if (tabs) tabs.onclick = e => {
    const b = e.target.closest('.toc-tab');
    if (b) { setSideTocTab(b.dataset.toctab); return; }
    if (e.target.closest('#tocCaret')) setSideTocTab(toc.dataset.toctab === 'files' ? 'outline' : 'files');
  };
  syncTocToggleTitle();
  const list = $('#tocList');
  if (list) list.onclick = e => { const b = e.target.closest('.toc-item'); if (b) scrollToHeading(b.dataset.tocId); };
  state.tocHeads = hs;
  state.tocSpyLock = false;
  updateTocActive();
}
function scrollToHeading(id) {
  const pane = $('#detailPane'), h = document.getElementById(id);
  if (!pane || !h) return;
  const top = pane.scrollTop + h.getBoundingClientRect().top - pane.getBoundingClientRect().top - 118;
  state.tocSpyLock = true;
  try { pane.scrollTo({ top: Math.max(0, top), behavior: 'smooth' }); } catch (e) { pane.scrollTop = Math.max(0, top); }
  document.querySelectorAll('#tocList .toc-item').forEach(b => {
    const on = b.dataset.tocId === id;
    b.classList.toggle('on', on);
    if (on) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current');
  });
  clearTimeout(scrollToHeading._t);
  scrollToHeading._t = setTimeout(() => { state.tocSpyLock = false; }, 650);
}
function updateTocActive() {
  if (state.detailTab !== 'body' || !state.tocHeads || !state.tocHeads.length) return;
  const pane = $('#detailPane'); if (!pane) return;
  const line = pane.getBoundingClientRect().top + 132;
  let cur = state.tocHeads[0].id;
  for (let i = 0; i < state.tocHeads.length; i++) {
    const h = state.tocHeads[i];
    if (h.getBoundingClientRect().top <= line) cur = h.id; else break;
  }
  const nearBottom = pane.scrollTop + pane.clientHeight >= pane.scrollHeight - 4;
  if (nearBottom) cur = state.tocHeads[state.tocHeads.length - 1].id;
  document.querySelectorAll('#tocList .toc-item').forEach(b => {
    const on = b.dataset.tocId === cur;
    b.classList.toggle('on', on);
    if (on) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current');
  });
}
function bindTocScroll() {
  if (bindTocScroll._bound) return;
  bindTocScroll._bound = true;
  const pane = $('#detailPane'); if (!pane) return;
  let raf = 0;
  pane.addEventListener('scroll', () => {
    if (state.detailTab !== 'body' || state.tocSpyLock) return;
    if (raf) return;
    raf = requestAnimationFrame(() => { raf = 0; updateTocActive(); });
  }, { passive: true });
  window.addEventListener('resize', () => { syncTabsPad(); sizeSideToc(); });
}

/* ---------- 总结页（M5：E0 本地规则抽取；界面按原型 .sum-* 结构） ---------- */
async function loadSummary(id) {
  /* v0.15.0（P0-3）：带令牌 —— 快速切条目时旧条目的慢响应不写入新条目 */
  const tok = reqToken('summary');
  try {
    const s = await api('/items/' + encodeURIComponent(id) + '/summary');
    if (reqStale('summary', tok) || !state.item || state.item.id !== id) return;
    state.summary = s;
    paintSummaryTab(); paintSumBar();
    xaSchedulePoll(id, s);
  } catch (e) {
    if (reqStale('summary', tok) || !state.item || state.item.id !== id) return;
    const box = $('#summaryPanel');
    if (box) box.innerHTML = `<div class="sum-empty">读取总结页失败：${esc(e.message || '')}</div>`;
  }
}
/* 旧总结记录里存的是改名前（XIAO-A 图文深析 / 规则速抽）的引擎名，展示时统一成新名称 */
function prettyEngineName(name) {
  return String(name || '')
    .replace(/XIAO-A 图文深析（视觉 /g, '图文总结（精读 · 视觉 ')
    .replace(/XIAO-A 图文深析（本地视觉模型 Ollama）/g, '图文总结（精读 · 本地视觉模型 Ollama）')
    .replace(/XIAO-A 图文深析/g, '图文总结（精读）')
    .replace(/规则速抽/g, '提炼要点')
    .replace(/规则抽取 E0/g, '提炼要点');
}
function paintSummaryTab() {
  const box = $('#summaryPanel'); if (!box) return;
  const s = state.summary, it = state.item; if (!it) return;
  if (!s) { box.innerHTML = '<div class="detail-loading">正在读取总结页…</div>'; return; }
  const xa = s.xiao_a || {};
  const xaJob = xa.job || null;
  const xaRunning = !!(xaJob && (xaJob.status === 'queued' || xaJob.status === 'running'));
  if (!s.present) {
    if (xaRunning) { box.innerHTML = xiaoAProgressHtml(s); bindSummary(s); paintSumBar(); return; }
    const failNote = (xaJob && xaJob.status === 'failed') ? `<div class="sum-note warn xa-fail">上一次图文总结（精读）失败：${esc(xaJob.error || xaJob.message || '未知原因')}</div>` : '';
    const xaState = xa.enabled
      ? `视觉模型已启用：<b>${esc(xa.model || '')}</b>（本地 Ollama · ${esc(xa.base_url || '')}）`
      : '视觉模型尚未启用：请到 <button class="link-mini" type="button" id="sumXaCfg">设置 › 视觉模型</button> 勾选启用（本地 Ollama，不花钱、不出网）';
    box.innerHTML = `<div class="sum-wrap"><div class="sum-empty xa-pick">${failNote}
      <div class="xa-pick-h">尚未生成总结 · 选一个引擎</div>
      <p>「提炼要点」由<b>本地规则引擎 E0</b> 从文字里抽七段要点（秒出、不联网、零依赖）；「图文总结（精读）」由<b>本地视觉模型（Ollama）</b>逐张看图拆解，生成图文总结，并把 HTML / PDF / ZIP / 标注图放进总结附件区。</p>
      <div class="xa-pick-btns"><button class="btn btn-primary sm" id="sumGenX" type="button">图文总结（精读）</button><button class="btn btn-ghost sm" id="sumGen" type="button">提炼要点</button></div>
      <div class="xa-cfgline">${xaState}</div></div></div>`;
    bindSummary(s); paintSumBar(); return;
  }
  if (!s.parse_ok) {
    box.innerHTML = `<div class="sum-wrap"><div class="sum-head"><div><h2>总结：${esc(it.title)}</h2><div class="sum-meta">格式无法解析：${esc(s.parse_error || '格式异常')} · 原文件未被覆盖，可重新生成修复</div></div></div><div class="sum-note warn">总结页格式无法解析，请重新生成或移除损坏的总结页。</div>${s.md_text ? `<pre class="sum-raw">${esc(s.md_text)}</pre>` : ''}<div style="display:flex;gap:8px;margin-top:10px"><button class="btn btn-primary sm" id="sumGen" type="button">重新生成总结</button><button class="btn btn-ghost sm" id="sumRemove" type="button">移除损坏的总结页</button></div></div>`;
    bindSummary(s); paintSumBar(); return;
  }
  const eng = (s.summary && s.summary.meta && s.summary.meta.engine) || {};
  if (eng.kind === 'vision' || (xa.present === true && !!(s.summary && s.summary.structured && s.summary.structured.xiao_a))) {
    box.innerHTML = xiaoASummaryHtml(s);
    bindSummary(s); bindXiaoASummary(s); paintSumBar(); return;
  }
  const st = (s.summary && s.summary.structured) || {};
  const meta = (s.summary && s.summary.meta) || {};
  const stt = s.status || 'draft';
  const info = SUM_ST[stt] || SUM_ST.draft;
  /* v0.16.0：总结引用小标签从「死按钮」变可点 —— 跳到正文对应小节并高亮（对照表直接用总结接口自带的 citations） */
  const cits = (s.summary && s.summary.citations) || {};
  const refBtn = x => (x.refs || []).map(r => {
    const hd = cits[r] && cits[r].heading ? '：' + cits[r].heading : '';
    return `<button class="sum-cite" type="button" data-cite-ref="${esc(r)}" title="${esc('跳到正文小节' + hd + '（点一下定位）')}">${esc(r)}</button>`;
  }).join('');
  const vp = (st.viewpoints || []).map(x => `<li>${inlineMd(x.text || x)}${refBtn(x)}</li>`).join('');
  const cp = (st.concepts || []).map(x => `<li><b>${inlineMd(x.term || '')}</b>：${inlineMd(x.definition || '')}${refBtn(x)}</li>`).join('');
  const cn = (st.conclusions || []).map(x => `<li>${inlineMd(x.text || x)}${refBtn(x)}</li>`).join('');
  const acts = st.actions || [];
  const actDone = acts.filter(a => a.done).length;
  const sc = (st.scenarios || []).map(x => `<li><b>${inlineMd(x.title || '')}</b>：${inlineMd(x.how || '')}</li>`).join('');
  const rel = (st.related || []).map(r => `<button class="sum-rel" type="button" data-rel-id="${esc(r.item_id)}"><div class="sr-top"><span>${esc(r.title || r.item_id)}</span><span class="sr-tag">${esc(REL_TEXT[r.relation] || r.relation || '相关')}</span></div><div class="sr-meta">${esc(r.item_id)}</div>${r.why ? `<div class="sr-why">${esc(r.why)}</div>` : ''}</button>`).join('');
  const cov = meta.coverage || {};
  box.innerHTML = `<div class="sum-wrap">
    <div class="sum-head">
      <div><h2>总结：${esc(it.title)}</h2>
        <div class="sum-meta">总结 v${esc(meta.summary_version || 1)} · 基于正文 v${esc(meta.source_version || it.version || 1)} · ${esc(prettyEngineName((meta.engine && (meta.engine.name || meta.engine.id)) || '提炼要点'))} · 生成于 ${esc(fmtTime(meta.generated_at))}${meta.user_edited ? ' · 已人工编辑' : ''}</div></div>
      <div class="sum-h-r"><span class="sum-badge ${info[0]}">${info[1]}</span>
        <button class="btn btn-ghost sm ann-toggle-btn" type="button" data-ann-toggle aria-pressed="false" title="显示批注（显示右侧批注栏与文中高亮；开启后可在正文 / 总结中划词写批注）"><svg class="ic" aria-hidden="true"><use href="#i-eye-off"></use></svg><span class="ann-tg-tx">显示批注</span></button>
        ${stt === 'confirmed' ? '<button class="btn btn-ghost sm" id="sumUnconfirm" type="button">撤回确认</button>' : '<button class="btn btn-ghost sm" id="sumConfirm" type="button">确认总结</button>'}
        <button class="btn btn-ghost sm" id="sumGen" type="button">${s.stale ? '重新生成' : '重新生成'}</button>
        <button class="btn btn-ghost sm" id="sumRemove" type="button">移除</button></div>
    </div>
    ${s.stale ? '<div class="sum-note warn">正文在生成后被修改：此总结已过期（stale），内容仍是旧版。建议点「重新生成」；旧版会先归档到 <code>扩展/总结历史/</code>。</div>' : ''}
    <div class="sum-grid">
      <div class="sum-main" data-ann-article data-ann-scope="summary" data-item-id="${esc(it.id)}">
        <p class="sum-oneliner"><span class="lb">一句话</span>${inlineMd(st.one_liner || '（未提取到一句话总结）')}</p>
        <section class="sum-sec"><h3>一、内容概要</h3><p>${inlineMd(st.overview || '（无内容概要）')}</p></section>
        <section class="sum-sec"><h3>二、重点提炼</h3>
          <h4>2.1 核心观点</h4>${vp ? `<ul class="sum-list">${vp}</ul>` : '<p class="sum-gen">（原文未识别到明确观点句）</p>'}
          <h4>2.2 关键概念</h4>${cp ? `<ul class="sum-list">${cp}</ul>` : '<p class="sum-gen">（原文未识别到定义型概念）</p>'}
          <h4>2.3 重要结论</h4>${cn ? `<ul class="sum-list">${cn}</ul>` : '<p class="sum-gen">（原文未识别到明确结论）</p>'}
          <h4>2.4 可执行要点<span class="sum-count" id="sumActCount">${actDone}/${acts.length}</span></h4>
          ${acts.length ? `<div class="sum-acts">${acts.map((a, i) => `<div class="sum-act-row"><button class="sum-chk${a.done ? ' on' : ''}" type="button" data-idx="${i}"><span class="box"><svg class="ic"><use href="#i-check"></use></svg></span><span class="tx">${inlineMd(a.text || '')}</span></button><button class="sum-to-task" type="button" data-act-idx="${i}" title="把这条可执行要点转成任务（草案）">转任务</button></div>`).join('')}</div>` : '<p class="sum-gen">（原文未给出明确的清单 / 祈使句要点）</p>'}
        </section>
        <section class="sum-sec"><h3>三、应用场景</h3>${sc ? `<ul class="sum-list">${sc}</ul>` : '<p class="sum-gen">（未识别到应用场景）</p>'}</section>
        <section class="sum-sec"><h3>四、关联提示</h3>${rel ? `<div class="sum-rel-list">${rel}</div>` : '<p class="sum-gen">（暂无可关联条目）</p>'}</section>
      </div>
      <aside class="sum-side">
        <div class="ss-blk"><div class="sum-meta">覆盖 ${esc(cov.chunks_used != null ? cov.chunks_used : '—')} / ${esc(cov.chunks_total != null ? cov.chunks_total : '—')} 块 · 读取 ${esc(cov.chars_read != null ? cov.chars_read : '—')} 字</div></div>
        <div class="ss-blk"><div class="sum-meta">模板 ${esc((meta.template && meta.template.id) || 'generic')}</div></div>
        <div class="ss-blk"><button class="link-mini" type="button" id="sumRawToggle">查看 总结.md 全文</button></div>
      </aside>
    </div>
    <div id="sumRawBox" hidden><pre class="sum-raw">${esc((s.summary && s.summary.markdown) || '')}</pre></div>
  </div>`;
  bindSummary(s);
  paintSumBar();
}
/* ---------- v0.16.0：总结引用回跳 —— 点总结里的引用小标签（如 c01）跳到正文对应标题并高亮 ---------- */
function jumpToCitation(ref) {
  const it = state.item; if (!it) return;
  const s = state.summary;
  const cits = (s && s.summary && s.summary.citations) || {};
  const info = cits[ref];
  const heading = info && info.heading ? String(info.heading).trim() : '';
  if (!heading) { toast('未找到引用 ' + ref + ' 对应的小节（总结可能生成于旧版本）'); return; }
  const norm = t => String(t || '').replace(/\s+/g, ' ').trim();
  const locate = () => {
    const stage = $('#mdArticle') || $('#bodyStage');
    if (!stage) return false;
    const want = norm(heading);
    let hit = null;
    Array.from(stage.querySelectorAll('h1,h2,h3,h4,h5,h6')).some(h => {
      if (norm(h.textContent) === want) { hit = h; return true; }
      return false;
    });
    if (!hit) { toast('正文已改动，未找到对应小节：「' + heading + '」'); return true; }
    Array.from(document.querySelectorAll('.ref-flash')).forEach(el => el.classList.remove('ref-flash'));
    hit.classList.add('ref-flash');
    try { hit.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch (e) { try { hit.scrollIntoView(); } catch (e2) { /* ignore */ } }
    clearTimeout(jumpToCitation._t);
    jumpToCitation._t = setTimeout(() => { try { hit.classList.remove('ref-flash'); } catch (e) { /* ignore */ } }, 2600);
    toast('已定位到正文小节：' + heading);
    return true;
  };
  if (state.detailTab !== 'body') {
    if (window.OfficeUI && OfficeUI.isEmbedOpen && OfficeUI.isEmbedOpen()) { toast('当前正在办公编辑器里，请先返回正文再定位'); return; }
    doSwitchDetailTab('body');
    const ok = locate();
    if (!ok) setTimeout(locate, 80);
  } else {
    locate();
  }
}
/* ---------- v0.25：来源回跳 —— 在正文里找到任务记录的「原句」并高亮（任务来源：条目名 · 小节 · 原句） ---------- */
function flashBodyText(quote) {
  const q = String(quote || '').replace(/\s+/g, ' ').trim();
  if (!q) return false;
  const stage = $('#mdArticle') || $('#bodyStage');
  if (!stage) return false;
  const norm = t => String(t || '').replace(/\s+/g, ' ').trim();
  const short = q.length > 36 ? q.slice(0, 36) : q;
  let hit = null;
  Array.from(stage.querySelectorAll('p,li,td,th,blockquote,h1,h2,h3,h4,h5,h6,figcaption')).some(el => {
    const t = norm(el.textContent);
    if (t && (t.includes(q) || (short.length >= 4 && t.includes(short)))) { hit = el; return true; }
    return false;
  });
  if (!hit) { toast('正文里没有找到这条来源原句（正文可能已被修改）：' + short.slice(0, 18) + '…'); return false; }
  Array.from(document.querySelectorAll('.ref-flash')).forEach(el => el.classList.remove('ref-flash'));
  hit.classList.add('ref-flash');
  try { hit.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch (e) { try { hit.scrollIntoView(); } catch (e2) { /* ignore */ } }
  clearTimeout(flashBodyText._t);
  flashBodyText._t = setTimeout(() => { try { hit.classList.remove('ref-flash'); } catch (e) { /* ignore */ } }, 4000);
  toast('已定位到来源原句');
  return true;
}
function bindSummary(s) {
  const it = state.item;
  if (!it) return;
  const post = (body, okMsg) => api('/items/' + encodeURIComponent(it.id) + '/summary', { method: 'POST', body: JSON.stringify(body) })
    .then(d => { state.summary = d; paintSummaryTab(); paintSumBar(); xaSchedulePoll(it.id, d); if (okMsg !== null) toast(okMsg || '已更新'); return d; });
  const bX = $('#sumGenX');
  if (bX) {
    const doStart = () => once($('#sumGenX'), async () => {
      try {
        await post({ action: 'generate_xiao_a' }, null);
        toast('图文总结（精读）已开始（本地视觉模型后台分析，页面自动刷新进度）');
      } catch (e) { toast(e.message); }
    });
    bX.onclick = () => {
      const cur = state.summary;
      if (cur && cur.present) confirmBox('重新生成图文总结（精读）', '将重新调用本地视觉模型逐张看图并重写总结：旧总结先归档到 扩展/总结历史/，旧的图文总结附件会被新版覆盖。耗时约 1–3 分钟，确认继续？', '开始重新生成', doStart);
      else doStart();
    };
  }
  const bE0 = $('#sumGenE0');
  if (bE0) bE0.onclick = () => confirmBox('改用提炼要点（E0）', '将用本地规则引擎 E0 重新生成七段文字总结，并清除图文总结的图文产物与附件（HTML / PDF / ZIP / 标注图）；不改动正文。确认切换？', '确认切换', async () => {
    try { await post({ action: 'generate' }, '已用提炼要点（E0）重新生成'); loadWorkbench(true); refreshItems(); } catch (e) { toast(e.message); }
  });
  const bCfg = $('#sumXaCfg');
  if (bCfg) bCfg.onclick = () => openSettingsModal();
  const bGen = $('#sumGen');
  if (bGen) bGen.onclick = () => once(bGen, async () => {
    try {
      const d = await post({ action: 'generate' }, null);
      const v = (d.summary && d.summary.meta) ? 'v' + d.summary.meta.summary_version : '';
      toast('总结页已生成' + (v ? '：' + v + '（提炼要点）' : ''));
      loadWorkbench(true); refreshItems();
    } catch (e) { toast(e.message); }
  });
  const bC = $('#sumConfirm');
  if (bC) bC.onclick = () => once(bC, async () => { try { await post({ action: 'confirm' }, '已确认总结'); loadWorkbench(true); refreshItems(); } catch (e) { toast(e.message); } });
  const bU = $('#sumUnconfirm');
  if (bU) bU.onclick = () => once(bU, async () => { try { await post({ action: 'unconfirm' }, '已撤回确认'); loadWorkbench(true); refreshItems(); } catch (e) { toast(e.message); } });
  const bR = $('#sumRemove');
  if (bR) bR.onclick = () => confirmBox('移除总结页', '将删除 总结.md、扩展/总结记录.json 与 扩展/总结历史/，并清除 清单.json 的 summary 登记；不会改动正文，也不会降低正文版本。确认移除？', '确认移除', async () => {
    try {
      const d = await api('/items/' + encodeURIComponent(it.id) + '/summary', { method: 'DELETE' });
      state.summary = d; paintSummaryTab(); paintSumBar(); toast('总结页已移除（正文未改动）'); loadWorkbench(true); refreshItems();
    } catch (e) { toast(e.message); }
  });
  document.querySelectorAll('.sum-chk').forEach(b => b.onclick = () => once(b, async () => {
    const idx = parseInt(b.dataset.idx, 10);
    try { await post({ action: 'toggle_action', index: idx }, '已更新可执行要点'); } catch (e) { toast(e.message); }
  }));
  /* v0.25：总结页「可执行要点」每行可转成任务（草案） */
  document.querySelectorAll('.sum-to-task[data-act-idx]').forEach(b => b.onclick = () => {
    const acts = (((state.summary || {}).summary || {}).structured || {}).actions || [];
    const a = acts[parseInt(b.dataset.actIdx, 10)]; if (!a) return;
    if (window.GxTasks) GxTasks.quickFrom({ text: a.text || '', item_id: it.id, item_title: it.title, section: '总结 · 可执行要点' });
  });
  document.querySelectorAll('.sum-rel[data-rel-id]').forEach(b => b.onclick = () => openItem(b.dataset.relId));
  /* v0.16.0：引用小标签点击 → 跳到正文对应小节 */
  document.querySelectorAll('.sum-cite[data-cite-ref]').forEach(b => b.onclick = () => jumpToCitation(b.dataset.citeRef));
  const rawT = $('#sumRawToggle');
  if (rawT) rawT.onclick = () => { const rb = $('#sumRawBox'); if (rb) rb.hidden = !rb.hidden; };
}


/* ---------- v0.23.0：总结页 · 图文总结（精读）（本地 Ollama 视觉模型；进度轮询 / 图文渲染 / 总结附件区） ---------- */
let xaPollTimer = null;
/* 总结页签内嵌的图文总结笔记：接收作品 HTML 上报的高度，自动撑开 iframe */
window.addEventListener('message', ev => {
  const d = ev && ev.data;
  if (!d || d.type !== 'gx-xa-height') return;
  const fr = document.getElementById('xaFrame');
  if (!fr || ev.source !== fr.contentWindow) return;
  const h = parseInt(d.h, 10) || 0;
  if (h > 200) fr.style.height = Math.min(60000, h + 14) + 'px';
});
function xaSchedulePoll(id, s) {
  if (xaPollTimer) { clearTimeout(xaPollTimer); xaPollTimer = null; }
  const j = s && s.xiao_a && s.xiao_a.job;
  if (!j || (j.status !== 'queued' && j.status !== 'running')) return;
  xaPollTimer = setTimeout(() => {
    xaPollTimer = null;
    if (state.item && state.item.id === id) loadSummary(id);
  }, 2500);
}
function xaPreviewMd(md) {
  return String(md || '')
    .replace(/^\s*#\s*总结[:：][^\n]*\n+/, '') /* 顶部已有标题，去掉正文里重复的一级标题 */
    .replace(/^- \[ \] /gm, '- ☐ ')
    .replace(/^- \[[xX]\] /gm, '- ☑ ')
    .replace(/^\s*```text\s*$/gm, '```');
}
function xiaoAProgressHtml(s) {
  const j = (s.xiao_a || {}).job || {};
  const cur = Number(j.current || 0), tot = Number(j.total || 0);
  const pct = tot > 0 ? Math.max(6, Math.min(100, Math.round(cur / tot * 100))) : 12;
  const stageTxt = ({ queued: '排队中', text: '第 1 步 · 读原文', image: '第 2 步 · 逐张看图', synthesize: '第 3 步 · 横向归纳', render: '第 4 步 · 本地排版出附件' })[j.stage] || '分析中';
  return `<div class="sum-wrap"><div class="xa-prog">
    <div class="xa-prog-head"><span class="xa-spin"></span><b>图文总结（精读）进行中</b><span class="xa-prog-stage">${esc(stageTxt)}${tot ? ' · ' + cur + '/' + tot : ''}</span></div>
    <div class="xa-bar"><i style="width:${pct}%"></i></div>
    <div class="xa-prog-msg">${esc(j.message || '')}</div>
    <div class="xa-prog-tip">本地视觉模型 ${esc(j.model || '')} 正在分析本条的图文；页面会自动刷新进度，也可切到别的条目稍后回来查看。超时或失败后可在总结页重试。</div>
  </div></div>`;
}
function xiaoASummaryHtml(s) {
  const it = state.item; const xa = s.xiao_a || {}; const j = xa.job || null;
  const meta = (s.summary && s.summary.meta) || {};
  const eng = meta.engine || {};
  const stt = s.status || 'draft'; const info = SUM_ST[stt] || SUM_ST.draft;
  const running = !!(j && (j.status === 'queued' || j.status === 'running'));
  const atts = xa.attachments || [];
  const xaActs = (((s.summary || {}).structured || {}).actions) || [];
  const attHtml = atts.length ? `<div class="xa-att"><div class="xa-att-h"><b>总结附件</b><span class="muted">${atts.length} 个 · 由图文总结生成：点文件名用本机程序打开，点右侧按钮下载</span></div>${atts.map(a => {
    const rel = a.rel || ('附件/' + a.name);
    const href = MD_ASSET_PREFIX + encodeURIComponent(it.id) + '/file/' + String(rel).split('/').map(encodeURIComponent).join('/');
    return `<div class="xa-att-row"><span class="xa-att-kind k-${esc(String(a.kind || 'file').toLowerCase())}">${esc(String(a.kind || 'file').toUpperCase())}</span><button class="link-mini xa-att-open" type="button" data-xa-rel="${esc(rel)}" title="用本机默认程序打开">${esc(a.name)}</button><span class="xa-att-lb">${esc(a.label || '')}</span><span class="xa-att-sz">${esc(fmtSize(a.size || 0))}</span><a class="xa-dl" href="${esc(href)}" download title="下载 ${esc(a.name)}" aria-label="下载 ${esc(a.name)}"><svg class="ic"><use href="#i-download"></use></svg></a></div>`;
  }).join('')}</div>` : '';
  return `<div class="sum-wrap">
    <div class="sum-head">
      <div><h2>总结：${esc(it.title)}</h2>
        <div class="sum-meta">总结 v${esc(meta.summary_version || 1)} · 基于正文 v${esc(meta.source_version || it.version || 1)} · 引擎 ${esc(prettyEngineName(eng.name || '图文总结（精读）'))}${eng.model ? ' · 模型 ' + esc(eng.model) : ''} · 生成于 ${esc(fmtTime(meta.generated_at))}${meta.user_edited ? ' · 已人工编辑' : ''}</div></div>
      <div class="sum-h-r"><span class="sum-badge ${info[0]}">${info[1]}</span>
        <button class="btn btn-ghost sm ann-toggle-btn" type="button" data-ann-toggle aria-pressed="false" title="显示批注（显示右侧批注栏与文中高亮；开启后可在正文 / 总结中划词写批注）"><svg class="ic" aria-hidden="true"><use href="#i-eye-off"></use></svg><span class="ann-tg-tx">显示批注</span></button>
        ${stt === 'confirmed' ? '<button class="btn btn-ghost sm" id="sumUnconfirm" type="button">撤回确认</button>' : '<button class="btn btn-ghost sm" id="sumConfirm" type="button">确认总结</button>'}
        <button class="btn btn-ghost sm" id="sumGenX" type="button">重新生成（图文总结）</button>
        <button class="btn btn-ghost sm" id="sumGenE0" type="button" title="改用提炼要点（本地规则引擎 E0；会清除图文总结的图文产物与附件）">改用提炼要点</button>
        <button class="btn btn-ghost sm" id="sumRemove" type="button">移除</button></div>
    </div>
    ${s.stale ? '<div class="sum-note warn">正文在生成后被修改：此总结已过期（stale），内容仍是旧版。建议点「重新生成（图文总结）」；旧版会先归档到 <code>扩展/总结历史/</code>。</div>' : ''}
    ${xaActs.length ? `<div class="xa-acts"><div class="xa-acts-h"><b>验收清单</b><span class="muted">${xaActs.length} 条 · 每行可转成任务（草案），来源记为本条总结</span></div>${xaActs.map((a, i) => `<div class="sum-act-row"><span class="xa-act-dot${a.done ? ' on' : ''}">${a.done ? '✓' : '○'}</span><span class="xa-act-tx">${esc(a.text || '')}</span><button class="sum-to-task" type="button" data-xa-act="${i}" title="把这条验收项转成任务（草案）">转任务</button></div>`).join('')}</div>` : ''}
    ${running ? `<div class="xa-prog xa-prog-inline"><div class="xa-prog-head"><span class="xa-spin"></span><b>正在重新生成（图文总结）</b><span class="xa-prog-stage">${esc(j.message || '')}</span></div></div>` : ''}
    ${(j && j.status === 'failed') ? `<div class="sum-note warn">上一次图文总结重新生成失败：${esc(j.error || j.message || '')}（当前显示的仍是上一版总结）</div>` : ''}
    <div class="xa-body" id="xaBody"><div class="xa-main">
    ${xa.has_html
      ? `<div class="xa-viewbar"><button class="xa-vtab on" type="button" data-xav="rich">图文版（推荐）</button><button class="xa-vtab" type="button" data-xav="text">文字版</button><span class="xa-vhint">图文版与「总结附件」里的《XIAO-A-图文笔记.html》是同一份：可点击图片放大、复制提示词；切到文字版并开启「显示批注」后可在总结正文上划词批注</span></div>
         <iframe class="xa-frame" id="xaFrame" src="/api/v1/items/${encodeURIComponent(it.id)}/summary/preview?v=${encodeURIComponent(String(meta.summary_version || 1))}" sandbox="allow-scripts allow-popups allow-popups-to-escape-sandbox" title="图文总结笔记"></iframe>
         <div class="xa-doc md" id="xaDocText" hidden data-ann-article data-ann-scope="summary" data-item-id="${esc(it.id)}">${mdToHtml(xaPreviewMd((s.summary && s.summary.markdown) || ''), it.id, [], {})}</div>`
      : `<div class="xa-doc md" data-ann-article data-ann-scope="summary" data-item-id="${esc(it.id)}">${mdToHtml(xaPreviewMd((s.summary && s.summary.markdown) || ''), it.id, [], {})}</div>`}
    </div></div>
    ${attHtml}
    <div class="xa-meta"><button class="link-mini" type="button" id="sumRawToggle">查看 总结.md 全文</button><span class="muted"> · 图文由本地视觉模型分析生成，要点请人工过一遍后点「确认总结」</span></div>
    <div id="sumRawBox" hidden><pre class="sum-raw">${esc((s.summary && s.summary.markdown) || '')}</pre></div>
  </div>`;
}
function bindXiaoASummary(s) {
  const it = state.item; if (!it) return;
  document.querySelectorAll('.xa-vtab[data-xav]').forEach(t => {
    t.onclick = () => {
      const rich = t.dataset.xav === 'rich';
      document.querySelectorAll('.xa-vtab[data-xav]').forEach(x => x.classList.toggle('on', x === t));
      const fr = $('#xaFrame'), tx = $('#xaDocText');
      if (fr && tx) { fr.hidden = !rich; tx.hidden = rich; }
      /* 总结文字版显示后，批注脚本才能挂到 #xaDocText 上 */
      if (window.ReadingAnnotations && typeof window.ReadingAnnotations.refresh === 'function') window.ReadingAnnotations.refresh();
    };
  });
  /* 深链参数：?xav=text 直接在文字版打开（总结文字版可划词批注）；须在 onclick 绑定之后触发 */
  if (/[?&]xav=text(?:&|$)/.test(location.search || '')) {
    const txBtn = document.querySelector('.xa-vtab[data-xav="text"]');
    if (txBtn && !txBtn.classList.contains('on')) txBtn.click();
  }
  const doc = $('#summaryPanel .xa-doc');
  if (doc) doc.querySelectorAll('.code-block__copy').forEach(b => {
    b.onclick = e => {
      e.preventDefault(); e.stopPropagation();
      const blk = b.closest('.code-block'); const code = blk && blk.querySelector('.code-block__body code');
      copyText(code ? code.textContent : '', '已复制提示词');
      b.classList.add('copied'); setTimeout(() => { try { b.classList.remove('copied'); } catch (x) {} }, 1500);
    };
  });
  document.querySelectorAll('.xa-att-open[data-xa-rel]').forEach(b => {
    b.onclick = () => openLocalAttachment(it, b.dataset.xaRel);
  });
  /* v0.25：图文总结验收清单每行可转成任务（草案） */
  document.querySelectorAll('.sum-to-task[data-xa-act]').forEach(b => b.onclick = () => {
    const acts = (((state.summary || {}).summary || {}).structured || {}).actions || [];
    const a = acts[parseInt(b.dataset.xaAct, 10)]; if (!a) return;
    if (window.GxTasks) GxTasks.quickFrom({ text: a.text || '', item_id: it.id, item_title: it.title, section: '总结 · 图文总结验收清单' });
  });
}

/* ---------- 相似推荐（M5；渲染在总结页签下方，原型 .sum-rel 样式） ---------- */
async function loadSimilar(id) {
  const tok = reqToken('similar');
  try {
    const d = await api('/items/' + encodeURIComponent(id) + '/similar?limit=5');
    if (reqStale('similar', tok) || !state.item || state.item.id !== id) return;
    state.similar = d; paintSimilar();
  } catch (e) { if (!reqStale('similar', tok)) state.similar = null; }
}
function renderSimilarPanel(d) { state.similar = d; paintSimilar(); }
function paintSimilar() {
  const box = $('#similarPanel'); if (!box) return;
  const d = state.similar; if (!d) { box.innerHTML = ''; return; }
  const rows = (d.similar || []).map(x => `<button class="sum-rel" type="button" data-sim-id="${esc(x.id)}"><div class="sr-top"><span>${esc(x.title)}</span><span class="sr-tag" title="TF-IDF 余弦相似度">${esc(x.similarity)}%</span></div><div class="sr-meta">${esc(x.reason || '相似推荐')}${x.tags && x.tags.length ? ' · ' + esc(x.tags.slice(0, 3).join('、')) : ''}</div></button>`).join('');
  box.innerHTML = rows ? `<section class="sum-sec"><h3>相似推荐 <span class="sum-count">同库 ${esc(d.total_candidates || 0)} 条候选 · TF-IDF 本地计算</span></h3><div class="sum-rel-list">${rows}</div></section>` : '';
  box.querySelectorAll('.sum-rel[data-sim-id]').forEach(b => b.onclick = () => openItem(b.dataset.simId));
}

/* ---------- v0.16.0：页内查找（Ctrl+F，只在焦点位于详情区域内时接管；不修改正文，只移动选区与滚动） ---------- */
const findSt = { q: '', idx: 0, ranges: [], open: false, lastFocus: null };
function findScope() {
  /* 办公编辑器有自己的内容模型，不在这里扫它的 DOM */
  if (window.OfficeUI && OfficeUI.isEmbedOpen && OfficeUI.isEmbedOpen()) return null;
  return $('#tabBody');
}
function findCollect(q) {
  const root = findScope();
  const out = [];
  const query = String(q || '');
  if (!root || !query) return out;
  const lq = query.toLowerCase();
  /* 跳过按钮 / 代码区标题栏这类编辑器外壳文字，避免查到「复制」「代码复制」等 UI 标签 */
  const skip = 'button, script, style, .fig-bar, .code-block__header';
  let walker = null;
  try {
    walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode(n) {
        if (!n.nodeValue || !n.nodeValue.trim()) return NodeFilter.FILTER_SKIP;
        let p = n.parentElement;
        while (p && p !== root) {
          try { if (p.matches && p.matches(skip)) return NodeFilter.FILTER_REJECT; } catch (e) { /* ignore */ }
          p = p.parentElement;
        }
        return NodeFilter.FILTER_ACCEPT;
      }
    });
  } catch (e) { return out; }
  let node;
  while ((node = walker.nextNode())) {
    const lv = String(node.nodeValue || '').toLowerCase();
    let from = 0;
    while (true) {
      const pos = lv.indexOf(lq, from);
      if (pos < 0) break;
      try { const r = document.createRange(); r.setStart(node, pos); r.setEnd(node, pos + query.length); out.push(r); } catch (e) { /* ignore */ }
      from = pos + Math.max(1, query.length);
      if (out.length >= 2000) return out;
    }
  }
  return out;
}
function findPaint() {
  const c = $('#findCount'); if (!c) return;
  if (!findSt.q) { c.textContent = ''; }
  else c.textContent = findSt.ranges.length ? ((findSt.idx % findSt.ranges.length) + 1) + ' / ' + findSt.ranges.length + ' 处' : '无匹配';
  try {
    if (window.CSS && CSS.highlights && typeof Highlight === 'function') {
      if (findSt.ranges.length) CSS.highlights.set('gx-find', new Highlight(...findSt.ranges));
      else CSS.highlights.delete('gx-find');
    }
  } catch (e) { /* 老浏览器没有「全部高亮」：仅当前一处用选区高亮 */ }
}
function findFocusMatch() {
  const r = findSt.ranges[findSt.idx];
  if (!r) { findPaint(); return; }
  try { const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(r); } catch (e) { /* ignore */ }
  const pane = $('#detailPane');
  try {
    const rect = r.getBoundingClientRect();
    if (pane && rect && (rect.top || rect.bottom || rect.height)) {
      const pr = pane.getBoundingClientRect();
      if (rect.top < pr.top + 80 || rect.bottom > pr.bottom - 40) pane.scrollTop += (rect.top - pr.top) - pane.clientHeight * 0.38;
    }
  } catch (e) { /* ignore */ }
  findPaint();
}
function findRun(q) {
  findSt.q = String(q || '');
  findSt.idx = 0;
  findSt.ranges = findSt.q ? findCollect(findSt.q) : [];
  findFocusMatch();
}
function findStep(dir) {
  if (!findSt.open) return;
  if (!findSt.ranges.length && findSt.q) findRun(findSt.q);
  if (!findSt.ranges.length) { findPaint(); return; }
  const n = findSt.ranges.length;
  findSt.idx = ((findSt.idx + dir) % n + n) % n;
  findFocusMatch();
}
function openFindBar() {
  const bar = $('#findBar'), inp = $('#findInput');
  if (!bar || !inp || !state.item) return false;
  if (!findScope()) return false; /* 办公编辑器内：交回浏览器自带查找 */
  if (!findSt.open) {
    findSt.lastFocus = document.activeElement;
    findSt.open = true;
    bar.hidden = false;
    let pre = '';
    try {
      const sel = window.getSelection();
      const s = sel ? String(sel.toString() || '') : '';
      const tb = findScope();
      if (s && s.length <= 60 && !/[\n\r]/.test(s) && tb && sel.anchorNode && tb.contains(sel.anchorNode)) pre = s;
    } catch (e) { /* ignore */ }
    if (pre) inp.value = pre;
    try { inp.focus(); inp.select(); } catch (e) { /* ignore */ }
    if (inp.value) findRun(inp.value);
    else { findSt.q = ''; findSt.idx = 0; findSt.ranges = []; findPaint(); }
  } else {
    try { inp.focus(); inp.select(); } catch (e) { /* ignore */ }
  }
  return true;
}
function closeFindBar(silent) {
  const bar = $('#findBar');
  if (bar) bar.hidden = true;
  const was = findSt.open;
  findSt.open = false; findSt.q = ''; findSt.idx = 0; findSt.ranges = [];
  try { if (window.CSS && CSS.highlights) CSS.highlights.delete('gx-find'); } catch (e) { /* ignore */ }
  const c = $('#findCount'); if (c) c.textContent = '';
  /* 关掉查找时把"当前匹配"的选区收成光标，避免接下来一敲字就把匹配词替换掉 */
  try {
    const sel = window.getSelection();
    const tb = findScope();
    if (sel && sel.rangeCount && tb) {
      const r = sel.getRangeAt(0);
      if (tb.contains(r.commonAncestorContainer) && !r.collapsed) { r.collapse(false); sel.removeAllRanges(); sel.addRange(r); }
    }
  } catch (e) { /* ignore */ }
  if (was && !silent) {
    if (window.BodyEdit && BodyEdit.isActive() && $('#mdArticle')) { try { $('#mdArticle').focus({ preventScroll: true }); } catch (e) { /* ignore */ } }
    else if (findSt.lastFocus && findSt.lastFocus.focus) { try { findSt.lastFocus.focus(); } catch (e) { /* ignore */ } }
  }
  findSt.lastFocus = null;
}


export { MD_ASSET_PREFIX, MD_VIDEO_EXT, MD_AUDIO_EXT, mdAssetUrl, mdExtOf, mdMediaBlock, IMG_META_RE, GX_CAP_RE, parseImgMeta, mdImageBlock, mdInline, inlineMd, kindCompat, OF_BLOCK_RE, officeBlockCard, CODE_LANG_LABELS, codeNormLang, codeLabelOf, codeBlockHtml, GX_BOX_OPEN_RE, GX_BOX_CLOSE_RE, GX_TAIL_RE, mdToHtml, renderDetail, switchDetailTab, doSwitchDetailTab, paintSumBar, renderTabBody, renderVerLegacy, getVersionMd, versionLineDiff, paintVersions, bindVersionTab, versionRestorePrompt, doRestoreVersion, setDetailWide, syncTabsPad, infoFoldState, syncInfoFold, toggleInfoFold, sizeSideToc, tocTabsHtml, measureSideToc, syncTocToggleTitle, setSideTocTab, applySideTocTabs, paintOutline, scrollToHeading, updateTocActive, bindTocScroll, loadSummary, prettyEngineName, paintSummaryTab, jumpToCitation, flashBodyText, bindSummary, xaPollTimer, xaSchedulePoll, xaPreviewMd, xiaoAProgressHtml, xiaoASummaryHtml, bindXiaoASummary, loadSimilar, renderSimilarPanel, paintSimilar, findSt, findScope, findCollect, findPaint, findFocusMatch, findRun, findStep, openFindBar, closeFindBar };
