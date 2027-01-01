/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 阅读区右键菜单（正文 / 总结）v0.51
   - 在正文或总结浏览区里选中文字后点右键：给出与 MD 正文一致的整套右键功能
     标题 H1–H6 / 加粗 / 斜体 / 删除线 / 行内代码 / 无序·有序·任务列表 / 引用 / 代码块 /
     AI 编辑 / 缩进（增加·减少）/ 创建副本 / 复制 / 剪切 / 删除
   - 所有操作都改写当前模块的 Markdown 源文并保存（正文 PATCH 条目；总结 POST save_markdown），不直接改 DOM：
     · 正文 → app.js GxReadingDoc.save('body', md)（升版本 + 快照）
     · 总结 → GxReadingDoc.save('summary', md)（升 revision + 旧版归档）
   - 提炼要点（E0）是固定七段结构视图：支持行内格式、AI 编辑、创建副本、复制 / 剪切 / 删除；
     块级格式（标题 / 列表 / 引用 / 代码块 / 缩进）会提示到正文或图文总结文字版里使用，避免破坏七段结构。
   - 选区解析复用 ReadingAnnotations.selection()（跳过按钮 / 批注卡片等非正文节点）。 */
(function () {
  'use strict';

  const esc = window.esc || (s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
  const state = { menu: null, ai: null, ctx: null, aiCtx: null, busy: false, aiBusy: false, booted: false };

  function toast(msg) {
    try { if (typeof window.toast === 'function') window.toast(msg); } catch (_) { /* ignore */ }
  }

  /* ======================================================================
     一、Markdown 纯文本映射：把阅读时看到的文字对应回源文位置
     ====================================================================== */
  function plainModel(md, opts) {
    const dropRefs = !!(opts && opts.dropRefs);
    let plain = '';
    const map = [];
    const push = (ch, at) => { plain += ch; map.push(at); };
    const lines = String(md || '').replace(/\r\n?/g, '\n').split('\n');
    let pos = 0, fence = false;
    for (const line of lines) {
      const lineStart = pos;
      pos += line.length + 1;
      if (/^\s*`{3,}/.test(line)) { fence = !fence; push('\n', lineStart); continue; }
      if (fence) {
        for (let k = 0; k < line.length; k++) push(line[k], lineStart + k);
        push('\n', lineStart + line.length);
        continue;
      }
      if (/^\s*$/.test(line)) { push('\n', lineStart); continue; }
      /* 表格分隔行 | --- | --- | 与分隔线 --- 渲染时没有文字 */
      if (/^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line)) continue;
      if (/^\s*([-*_])\s*(\1\s*){2,}$/.test(line)) continue;
      let i = 0;
      const hm = line.match(/^\s{0,3}#{1,6}\s+/); if (hm) i = hm[0].length;
      let qm; while ((qm = line.slice(i).match(/^>\s?/))) i += qm[0].length;
      const lm = line.slice(i).match(/^\s*([-*+]|\d+[.)])\s+(\[[ xX]\]\s+)?/);
      if (lm) i += lm[0].length;
      while (i < line.length) {
        const rest = line.slice(i);
        let m;
        if (rest.startsWith('<!--')) { const e2 = rest.indexOf('-->'); if (e2 >= 0) { i += e2 + 3; continue; } }
        if (rest.startsWith('![')) {
          m = rest.match(/^!\[([^\]]*)\]\([^)]*\)/);
          if (m) { for (let k = 0; k < m[1].length; k++) push(m[1][k], lineStart + i + 2 + k); i += m[0].length; continue; }
        }
        if (rest[0] === '[') {
          m = rest.match(/^\[([^\]]*)\]\([^)]*\)/);
          if (m) { for (let k = 0; k < m[1].length; k++) push(m[1][k], lineStart + i + 1 + k); i += m[0].length; continue; }
          if (dropRefs) { m = rest.match(/^\[c\d{1,3}\]/); if (m) { i += m[0].length; continue; } }
        }
        if (rest[0] === '|') { i++; continue; }
        if (rest.startsWith('**') || rest.startsWith('__') || rest.startsWith('~~')) { i += 2; continue; }
        if (rest[0] === '`') { i++; continue; }
        if (rest[0] === '*' || rest[0] === '_') { i++; continue; }
        if (rest[0] === '\\' && i + 1 < line.length) { push(line[i + 1], lineStart + i + 1); i += 2; continue; }
        if (rest[0] === '<') { m = rest.match(/^<\/?[a-zA-Z][^>]*>/); if (m) { i += m[0].length; continue; } }
        push(line[i], lineStart + i); i++;
      }
      push('\n', lineStart + line.length);
    }
    return { plain: plain, map: map };
  }

  /* 压缩连续空白为单个空格；idx[i] 记录规整后第 i 个字符在原文中的下标 */
  function normalizeWithMap(str) {
    let text = '';
    const idx = [];
    let lastSpace = false;
    for (let i = 0; i < str.length; i++) {
      const ch = str[i];
      if (/\s/.test(ch)) {
        if (text.length && !lastSpace) { text += ' '; idx.push(i); }
        lastSpace = true;
      } else { text += ch; idx.push(i); lastSpace = false; }
    }
    if (text.endsWith(' ')) { text = text.slice(0, -1); idx.pop(); }
    return { text: text, idx: idx };
  }
  function findAll(hay, needle) {
    const out = [];
    if (!needle) return out;
    let from = 0;
    while (from <= hay.length - needle.length) {
      const k = hay.indexOf(needle, from);
      if (k < 0) break;
      out.push(k);
      from = k + Math.max(1, needle.length);
    }
    return out;
  }
  function cleanBlockText(el) {
    try {
      const clone = el.cloneNode(true);
      clone.querySelectorAll('script,style,button:not(.sum-chk),textarea,select,.md-annot,.ann-ignore,.sum-cite,.sum-to-task,.ann-trigger').forEach(n => n.remove());
      return (clone.textContent || '').replace(/\s+/g, ' ').trim();
    } catch (_) { return ''; }
  }

  /* 在 md 中定位选区 → { s, e }（md 下标）；先按「阅读纯文本」映射，再退回原文精确匹配 */
  function locateSpan(md, sel, art, kind) {
    const quote = String((sel && sel.quote) || '');
    if (!quote.trim()) return null;
    let blockText = '';
    try {
      const s2 = window.getSelection();
      const node = s2 && s2.anchorNode;
      const el = node ? (node.nodeType === 3 ? node.parentElement : node) : null;
      const block = el && el.closest ? el.closest('p,li,h1,h2,h3,h4,h5,h6,blockquote,td,th,pre,figcaption,button.sum-chk') : null;
      if (block && art && art.contains(block)) blockText = cleanBlockText(block);
    } catch (_) { /* 拿不到块上下文时仅靠文字定位 */ }

    const pm = plainModel(md, { dropRefs: kind === 'e0' });
    const np = normalizeWithMap(pm.plain);
    const nq = normalizeWithMap(quote);
    if (nq.text) {
      const occ = findAll(np.text, nq.text);
      if (occ.length) {
        let pick = occ[0];
        if (occ.length > 1 && blockText) {
          const nb = normalizeWithMap(blockText).text;
          const bocc = nb ? findAll(np.text, nb) : [];
          if (bocc.length) {
            let inside = occ.find(o => o >= bocc[0] && o + nq.text.length <= bocc[0] + nb.length);
            if (inside == null) inside = occ.reduce((best, o) => Math.abs(o - bocc[0]) < Math.abs(best - bocc[0]) ? o : best, occ[0]);
            pick = inside;
          }
        }
        const mdStart = pm.map[np.idx[pick]];
        const mdLast = pm.map[np.idx[pick + nq.text.length - 1]];
        if (mdStart != null && mdLast != null && mdLast >= mdStart) return { s: mdStart, e: mdLast + 1 };
      }
    }
    /* 兜底：原文精确匹配（含下划线 / 代码等被纯文本近似跳过的字符） */
    const rawOcc = findAll(md, quote);
    if (rawOcc.length) {
      let pick = rawOcc[0];
      if (rawOcc.length > 1 && blockText) {
        const bt = blockText.slice(0, 20);
        const bpos = bt ? md.indexOf(bt) : -1;
        if (bpos >= 0) pick = rawOcc.reduce((best, o) => Math.abs(o - bpos) < Math.abs(best - bpos) ? o : best, rawOcc[0]);
      }
      return { s: pick, e: pick + quote.length };
    }
    return null;
  }

  /* ======================================================================
     二、Markdown 源文变换
     ====================================================================== */
  function lineBounds(md, s, e) {
    const ls = md.lastIndexOf('\n', s - 1) + 1;
    let le = md.indexOf('\n', e);
    if (le < 0) le = md.length;
    return { ls: ls, le: le };
  }
  function stripPrefix(l) {
    let t = l;
    t = t.replace(/^\s{0,3}#{1,6}\s+/, '');
    t = t.replace(/^\s*>\s?/, '');
    t = t.replace(/^\s*([-*+]|\d+[.)])\s+(\[[ xX]\]\s+)?/, '');
    return t;
  }
  function spliceLines(md, ls, le, nextLines) {
    const next = nextLines.join('\n');
    if (next === md.slice(ls, le)) return { md: md, changed: false };
    return { md: md.slice(0, ls) + next + md.slice(le), changed: true };
  }

  function wrapInline(md, s, e, kind) {
    let ss = s, ee = e;
    while (ss < ee && /\s/.test(md[ss])) ss++;
    while (ee > ss && /\s/.test(md[ee - 1])) ee--;
    if (ss >= ee) return { md: md, changed: false };
    if (md.slice(ss, ee).includes('\n')) return { md: md, changed: false, reason: '行内格式请在同一行内选择文字' };
    if (kind === 'bold') {
      if (md.slice(ss - 2, ss) === '**' && md.slice(ee, ee + 2) === '**') return { md: md.slice(0, ss - 2) + md.slice(ss, ee) + md.slice(ee + 2), changed: true, off: true };
      return { md: md.slice(0, ss) + '**' + md.slice(ss, ee) + '**' + md.slice(ee), changed: true };
    }
    if (kind === 'italic') {
      const pre = md.slice(ss - 1, ss), post = md.slice(ee, ee + 1);
      const pre2 = md.slice(ss - 2, ss), post2 = md.slice(ee, ee + 2);
      const wrapped = pre === '*' && post === '*' && pre2 !== '**' && post2 !== '**';
      if (wrapped) return { md: md.slice(0, ss - 1) + md.slice(ss, ee) + md.slice(ee + 1), changed: true, off: true };
      return { md: md.slice(0, ss) + '*' + md.slice(ss, ee) + '*' + md.slice(ee), changed: true };
    }
    if (kind === 'strike') {
      /* 与归墟正文编辑器一致：删除线保存为白名单行内标签 <s>…</s>（而不是 ~~） */
      if (md.slice(ss - 3, ss) === '<s>' && md.slice(ee, ee + 4) === '</s>') return { md: md.slice(0, ss - 3) + md.slice(ss, ee) + md.slice(ee + 4), changed: true, off: true };
      if (md.slice(ss - 2, ss) === '~~' && md.slice(ee, ee + 2) === '~~') return { md: md.slice(0, ss - 2) + md.slice(ss, ee) + md.slice(ee + 2), changed: true, off: true };
      return { md: md.slice(0, ss) + '<s>' + md.slice(ss, ee) + '</s>' + md.slice(ee), changed: true };
    }
    if (kind === 'code') {
      if (md.slice(ss - 1, ss) === '`' && md.slice(ee, ee + 1) === '`') return { md: md.slice(0, ss - 1) + md.slice(ss, ee) + md.slice(ee + 1), changed: true, off: true };
      const sel = md.slice(ss, ee);
      const mark = sel.includes('`') ? '``' : '`';
      return { md: md.slice(0, ss) + mark + sel + mark + md.slice(ee), changed: true };
    }
    return { md: md, changed: false };
  }

  function applyHeading(md, s, e, level) {
    const { ls, le } = lineBounds(md, s, e);
    const raw = md.slice(ls, le).split('\n');
    const nonEmpty = raw.filter(l => l.trim());
    if (!nonEmpty.length) return { md: md, changed: false };
    const already = nonEmpty.every(l => { const m = l.match(/^\s{0,3}(#{1,6})\s+/); return !!(m && m[1].length === level); });
    const out = raw.map(l => {
      if (!l.trim()) return l;
      const t = l.replace(/^\s{0,3}#{1,6}\s+/, '');
      return already ? t : ('#'.repeat(level) + ' ' + t.trimStart());
    });
    return spliceLines(md, ls, le, out);
  }

  function applyList(md, s, e, kind) {
    const { ls, le } = lineBounds(md, s, e);
    const raw = md.slice(ls, le).split('\n');
    const nonEmpty = raw.filter(l => l.trim());
    if (!nonEmpty.length) return { md: md, changed: false };
    const pat = { ul: /^\s*[-*+]\s+(?!\[[ xX]\])/, ol: /^\s*\d+[.)]\s+/, task: /^\s*[-*+]\s+\[[ xX]\]\s+/ }[kind];
    const all = nonEmpty.every(l => pat.test(l));
    let n = 0;
    const out = raw.map(l => {
      if (!l.trim()) return l;
      const t = stripPrefix(l).trim();
      if (all) return t;
      n++;
      if (kind === 'ol') return n + '. ' + t;
      if (kind === 'task') return '- [ ] ' + t;
      return '- ' + t;
    });
    return spliceLines(md, ls, le, out);
  }

  function applyQuote(md, s, e) {
    const { ls, le } = lineBounds(md, s, e);
    const raw = md.slice(ls, le).split('\n');
    const nonEmpty = raw.filter(l => l.trim());
    if (!nonEmpty.length) return { md: md, changed: false };
    const all = nonEmpty.every(l => /^\s*>\s?/.test(l));
    const out = raw.map(l => {
      if (!l.trim()) return l;
      if (all) return l.replace(/^(\s*)>\s?/, '$1');
      return '> ' + l.trimStart();
    });
    return spliceLines(md, ls, le, out);
  }

  function applyCodeBlock(md, s, e) {
    const { ls, le } = lineBounds(md, s, e);
    const lines = md.split('\n');
    const before = md.slice(0, ls);
    const li0 = (before.match(/\n/g) || []).length;
    const segLines = md.slice(ls, le).split('\n').length;
    const li1 = li0 + segLines - 1;
    const prevLine = li0 > 0 ? lines[li0 - 1] : '';
    const nextLine = li1 + 1 < lines.length ? lines[li1 + 1] : '';
    if (/^\s*`{3,}/.test(prevLine) && /^\s*`{3,}\s*$/.test(nextLine)) {
      /* 取消代码块：去掉上下两行围栏 */
      lines.splice(li1 + 1, 1);
      lines.splice(li0 - 1, 1);
      const next = lines.join('\n');
      return { md: next, changed: next !== md, off: true };
    }
    const out = lines.slice();
    out.splice(li1 + 1, 0, '```');
    out.splice(li0, 0, '```');
    return { md: out.join('\n'), changed: true };
  }

  function applyIndent(md, s, e, dir) {
    const { ls, le } = lineBounds(md, s, e);
    const raw = md.slice(ls, le).split('\n');
    let changed = false;
    const out = raw.map(l => {
      if (!l.trim()) return l;
      if (dir > 0) { changed = true; return '  ' + l; }
      const n = l.replace(/^( {1,2}|\t)/, '');
      if (n !== l) changed = true;
      return n;
    });
    if (!changed) return { md: md, changed: false, reason: dir < 0 ? '所选行没有可减少的缩进' : '' };
    return spliceLines(md, ls, le, out);
  }

  function applyDuplicate(md, s, e) {
    const { ls, le } = lineBounds(md, s, e);
    const lineText = md.slice(ls, le);
    const selText = md.slice(s, e);
    const isFull = selText.includes('\n') || lineText.trim() === selText.trim();
    if (isFull) {
      const sep = /^\s*([-*+]|\d+[.)]|>)/m.test(lineText) || /^\s*\|/.test(lineText) ? '\n' : '\n\n';
      return { md: md.slice(0, le) + sep + lineText + md.slice(le), changed: true };
    }
    return { md: md.slice(0, e) + selText + md.slice(e), changed: true };
  }

  function applyDelete(md, s, e) {
    return { md: md.slice(0, s) + md.slice(e), changed: true };
  }

  /* ======================================================================
     三、菜单 DOM 与交互
     ====================================================================== */
  function ico(d) {
    return '<svg class="rm-ico" viewBox="0 0 24 24" aria-hidden="true">' + d + '</svg>';
  }
  const IC = {
    bold: '<span class="rm-glyph rm-g-b">B</span>',
    italic: '<span class="rm-glyph rm-g-i">I</span>',
    strike: '<span class="rm-glyph rm-g-s">S</span>',
    code: '<span class="rm-glyph rm-g-code">&lt;/&gt;</span>',
    ul: ico('<circle cx="5" cy="7" r="1.3"/><circle cx="5" cy="12" r="1.3"/><circle cx="5" cy="17" r="1.3"/><path d="M10 7h10M10 12h10M10 17h10"/>'),
    ol: ico('<path d="M4.5 6.5l1.3-1v4.5M3.6 10h3.2M4 13.6c.5-.8 2.6-.9 2.6.4 0 1-1.7 1.7-2.6 2.8h3M3.8 19.4c1.6-.6 3.2.4 2.2 1.5M3.6 20.9h2.6M11 7h9M11 12h9M11 17h9"/>'),
    task: ico('<rect x="3.5" y="5.5" width="5" height="5" rx="1"/><path d="M4.9 8.1l1 1 1.5-1.8M12 8h8M3.5 15.5h5v5h-5zM12 18h8"/>'),
    quote: ico('<path d="M10 8H6a2 2 0 0 0-2 2v2a2 2 0 0 0 2 2h2v1a3 3 0 0 1-3 3M20 8h-4a2 2 0 0 0-2 2v2a2 2 0 0 0 2 2h2v1a3 3 0 0 1-3 3"/>'),
    codeblock: ico('<rect x="3" y="4.5" width="18" height="15" rx="2.5"/><path d="M9.2 9.5L6.8 12l2.4 2.5M14.8 9.5L17.2 12l-2.4 2.5"/>'),
    ai: ico('<path d="M12 3.5l1.7 4.3 4.3 1.7-4.3 1.7L12 15.5l-1.7-4.3L6 9.5l4.3-1.7z"/><path d="M18.5 14.5l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8z"/>'),
    indent: ico('<path d="M4 6h16M10 12h10M4 18h16M7 9.5L4.5 12 7 14.5"/>'),
    dup: ico('<rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5V6.2A1.7 1.7 0 0 0 13.8 4.5H6.2A1.7 1.7 0 0 0 4.5 6.2v7.6a1.7 1.7 0 0 0 1.7 1.7h2.3"/>'),
    copy: ico('<rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5V6.2A1.7 1.7 0 0 0 13.8 4.5H6.2A1.7 1.7 0 0 0 4.5 6.2v7.6a1.7 1.7 0 0 0 1.7 1.7h2.3"/>'),
    cut: ico('<circle cx="6.5" cy="7" r="2.5"/><circle cx="6.5" cy="17" r="2.5"/><path d="M8.6 8.6L20 18M8.6 15.4L20 6"/>'),
    del: ico('<path d="M4.5 7h15M9.5 7V5.2A1.2 1.2 0 0 1 10.7 4h2.6a1.2 1.2 0 0 1 1.2 1.2V7M6.5 7l.9 12.2a1.6 1.6 0 0 0 1.6 1.3h6a1.6 1.6 0 0 0 1.6-1.3L17.5 7M10 11v6M14 11v6"/>'),
    chev: '<svg class="rm-chev" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg>'
  };

  function ensureMenu() {
    if (state.menu && state.menu.isConnected) return state.menu;
    const m = document.createElement('div');
    m.id = 'readMenu';
    m.className = 'ctx-menu read-menu';
    m.setAttribute('role', 'menu');
    m.setAttribute('aria-label', '阅读区编辑菜单');
    m.hidden = true;
    m.innerHTML =
      '<div class="rm-row rm-heads" role="group" aria-label="标题级别">' +
        [1, 2, 3, 4, 5, 6].map(n => '<button class="rm-h" type="button" role="menuitem" data-rm="h' + n + '" title="把所选段落设为标题 ' + n + '（' + '#'.repeat(n) + '）">H' + n + '</button>').join('') +
      '</div>' +
      '<div class="rm-row rm-icons" role="group" aria-label="格式与列表">' +
        '<button class="rm-ic" type="button" role="menuitem" data-rm="bold" title="加粗（**文字**）" aria-label="加粗">' + IC.bold + '</button>' +
        '<button class="rm-ic" type="button" role="menuitem" data-rm="italic" title="斜体（*文字*）" aria-label="斜体">' + IC.italic + '</button>' +
        '<button class="rm-ic" type="button" role="menuitem" data-rm="strike" title="删除线（&lt;s&gt;文字&lt;/s&gt;）" aria-label="删除线">' + IC.strike + '</button>' +
        '<button class="rm-ic" type="button" role="menuitem" data-rm="code" title="行内代码（`文字`）" aria-label="行内代码">' + IC.code + '</button>' +
        '<span class="rm-vsep" aria-hidden="true"></span>' +
        '<button class="rm-ic" type="button" role="menuitem" data-rm="ul" title="无序列表" aria-label="无序列表">' + IC.ul + '</button>' +
        '<button class="rm-ic" type="button" role="menuitem" data-rm="ol" title="有序列表" aria-label="有序列表">' + IC.ol + '</button>' +
        '<button class="rm-ic" type="button" role="menuitem" data-rm="task" title="任务列表" aria-label="任务列表">' + IC.task + '</button>' +
        '<button class="rm-ic" type="button" role="menuitem" data-rm="quote" title="引用" aria-label="引用">' + IC.quote + '</button>' +
        '<button class="rm-ic" type="button" role="menuitem" data-rm="codeblock" title="代码块" aria-label="代码块">' + IC.codeblock + '</button>' +
      '</div>' +
      '<div class="rm-sep" role="separator"></div>' +
      '<button class="rm-item" type="button" role="menuitem" data-rm="ai"><span class="rm-ic-slot">' + IC.ai + '</span><span class="rm-lb">AI 编辑</span><span class="rm-hint">按指令改写所选文字</span></button>' +
      '<div class="rm-subwrap">' +
        '<button class="rm-item rm-has-sub" type="button" role="menuitem" aria-haspopup="menu" aria-expanded="false" data-rm="indent-menu"><span class="rm-ic-slot">' + IC.indent + '</span><span class="rm-lb">缩进</span>' + IC.chev + '</button>' +
        '<div class="rm-sub" role="menu" aria-label="缩进">' +
          '<button class="rm-item" type="button" role="menuitem" data-rm="indent-add"><span class="rm-lb">增加缩进</span><span class="rm-hint">每行前加两个空格</span></button>' +
          '<button class="rm-item" type="button" role="menuitem" data-rm="indent-sub"><span class="rm-lb">减少缩进</span><span class="rm-hint">去掉行首两个空格</span></button>' +
        '</div>' +
      '</div>' +
      '<button class="rm-item" type="button" role="menuitem" data-rm="dup"><span class="rm-ic-slot">' + IC.dup + '</span><span class="rm-lb">创建副本</span><span class="rm-hint">整行 / 整段复制，或复制所选文字</span></button>' +
      '<div class="rm-sep" role="separator"></div>' +
      '<button class="rm-item" type="button" role="menuitem" data-rm="copy"><span class="rm-ic-slot">' + IC.copy + '</span><span class="rm-lb">复制</span><kbd>Ctrl+C</kbd></button>' +
      '<button class="rm-item" type="button" role="menuitem" data-rm="cut"><span class="rm-ic-slot">' + IC.cut + '</span><span class="rm-lb">剪切</span><kbd>Ctrl+X</kbd></button>' +
      '<button class="rm-item danger" type="button" role="menuitem" data-rm="del"><span class="rm-ic-slot">' + IC.del + '</span><span class="rm-lb">删除</span><kbd>Del</kbd></button>';
    document.body.appendChild(m);
    m.addEventListener('mousedown', e => { e.preventDefault(); e.stopPropagation(); });
    m.addEventListener('contextmenu', e => e.preventDefault());
    m.addEventListener('click', e => {
      const btn = e.target.closest('[data-rm]');
      if (!btn) return;
      e.preventDefault(); e.stopPropagation();
      const act = btn.dataset.rm;
      if (act === 'indent-menu') {
        const wrap = btn.parentElement;
        const open = wrap.classList.toggle('open');
        btn.setAttribute('aria-expanded', open ? 'true' : 'false');
        return;
      }
      runAction(act, btn);
    });
    state.menu = m;
    return m;
  }

  function closeMenu() {
    if (!state.menu || state.menu.hidden) return;
    state.menu.hidden = true;
    state.menu.querySelectorAll('.rm-subwrap.open').forEach(w => { w.classList.remove('open'); const b = w.querySelector('.rm-has-sub'); if (b) b.setAttribute('aria-expanded', 'false'); });
    state.ctx = null;
  }

  function markActive(m, ctx) {
    m.querySelectorAll('[data-rm]').forEach(b => b.classList.remove('is-on'));
    const off = (act) => { const b = m.querySelector('[data-rm="' + act + '"]'); if (b) b.classList.add('is-on'); };
    const sp = ctx.span; if (!sp) return;
    const md = ctx.doc.md;
    const { ls, le } = lineBounds(md, sp.s, sp.e);
    const firstLine = md.slice(ls, le).split('\n').find(l => l.trim()) || '';
    const hm = firstLine.match(/^\s{0,3}(#{1,6})\s+/);
    if (hm) off('h' + hm[1].length);
    if (/^\s*[-*+]\s+(?!\[[ xX]\])/.test(firstLine)) off('ul');
    else if (/^\s*\d+[.)]\s+/.test(firstLine)) off('ol');
    else if (/^\s*[-*+]\s+\[[ xX]\]\s+/.test(firstLine)) off('task');
    if (/^\s*>\s?/.test(firstLine)) off('quote');
    const sel1 = md.slice(sp.s, sp.e);
    if (!sel1.includes('\n')) {
      let ss = sp.s, ee = sp.e;
      while (ss < ee && /\s/.test(md[ss])) ss++;
      while (ee > ss && /\s/.test(md[ee - 1])) ee--;
      if (md.slice(ss - 2, ss) === '**' && md.slice(ee, ee + 2) === '**') off('bold');
      else if (md.slice(ss - 1, ss) === '*' && md.slice(ee, ee + 1) === '*' && md.slice(ss - 2, ss) !== '**') off('italic');
      if ((md.slice(ss - 3, ss) === '<s>' && md.slice(ee, ee + 4) === '</s>') || (md.slice(ss - 2, ss) === '~~' && md.slice(ee, ee + 2) === '~~')) off('strike');
      if (md.slice(ss - 1, ss) === '`' && md.slice(ee, ee + 1) === '`') off('code');
    }
  }

  function openMenu(x, y, ctx) {
    const m = ensureMenu();
    ctx.span = locateSpan(ctx.doc.md, ctx.sel, ctx.art, ctx.doc.kind);
    state.ctx = ctx;
    hideAi();
    m.querySelectorAll('.rm-subwrap.open').forEach(w => w.classList.remove('open'));
    markActive(m, ctx);
    m.classList.remove('sub-left');
    m.hidden = false;
    m.style.left = '0px'; m.style.top = '0px';
    const w = m.offsetWidth, h = m.offsetHeight;
    let left = x, top = y;
    if (left + w > window.innerWidth - 8) left = Math.max(8, window.innerWidth - w - 8);
    if (left < 8) left = 8;
    if (top + h > window.innerHeight - 8) top = Math.max(8, window.innerHeight - h - 8);
    if (top < 8) top = 8;
    m.style.left = Math.round(left) + 'px';
    m.style.top = Math.round(top) + 'px';
    m.classList.toggle('sub-left', left + w + 190 > window.innerWidth);
    try { const first = m.querySelector('[data-rm]'); if (first) first.focus({ preventScroll: true }); } catch (_) { /* ignore */ }
  }

  function ensureSpan(ctx) {
    if (!ctx) return null;
    if (ctx.span) return ctx.span;
    ctx.span = locateSpan(ctx.doc.md, ctx.sel, ctx.art, ctx.doc.kind);
    if (!ctx.span) toast('未能在' + (ctx.doc.scope === 'summary' ? '总结' : '正文') + '源文中定位所选文字，请换一段再试');
    return ctx.span;
  }

  const BLOCK_ACTS = ['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'task', 'quote', 'codeblock', 'indent-add', 'indent-sub'];

  function copySelection(text, okMsg) {
    if (typeof window.copyText === 'function') { window.copyText(text, okMsg || '已复制所选文字'); return; }
    try { navigator.clipboard.writeText(text).then(() => toast(okMsg || '已复制所选文字'), () => toast('复制失败，请检查剪贴板权限')); }
    catch (_) { toast('复制失败，请检查剪贴板权限'); }
  }

  async function runAction(act) {
    const ctx = state.ctx;
    if (!ctx || !ctx.doc || state.busy) return;
    const doc = ctx.doc;
    const scope = doc.scope;
    if (act === 'copy') { closeMenu(); copySelection(ctx.sel.quote, '已复制所选文字'); return; }
    if (act === 'ai') { const sp = ensureSpan(ctx); if (!sp) { closeMenu(); return; } closeMenu(); openAi(ctx, sp); return; }
    if (act === 'indent-menu') return;
    if (doc.locked) { closeMenu(); toast('条目已锁定：请先解锁后再编辑'); return; }
    if (doc.kind === 'e0' && BLOCK_ACTS.includes(act)) {
      closeMenu();
      toast('提炼要点（E0）是固定的七段结构：标题 / 列表 / 引用 / 代码块 / 缩进请在正文或图文总结文字版里使用');
      return;
    }
    const sp = ensureSpan(ctx);
    if (!sp) { closeMenu(); return; }
    const md = doc.md;
    const s = sp.s, e = sp.e;
    let res = null, okMsg = '已保存', needCopyFirst = false;
    if (act === 'bold') { res = wrapInline(md, s, e, 'bold'); okMsg = res.off ? '已取消加粗' : '已加粗所选文字'; }
    else if (act === 'italic') { res = wrapInline(md, s, e, 'italic'); okMsg = res.off ? '已取消斜体' : '已设为斜体'; }
    else if (act === 'strike') { res = wrapInline(md, s, e, 'strike'); okMsg = res.off ? '已取消删除线' : '已加删除线'; }
    else if (act === 'code') { res = wrapInline(md, s, e, 'code'); okMsg = res.off ? '已取消行内代码' : '已设为行内代码'; }
    else if (/^h[1-6]$/.test(act)) { const lvl = Number(act.slice(1)); res = applyHeading(md, s, e, lvl); const nowLvl = (res.md.slice(lineBounds(res.md, s, e).ls, lineBounds(res.md, s, e).le).match(/^\s{0,3}(#{1,6})\s+/) || [])[1]; okMsg = (nowLvl && Number(nowLvl) === lvl) ? ('已设为标题 ' + lvl) : '已取消标题'; }
    else if (act === 'ul') { res = applyList(md, s, e, 'ul'); okMsg = /^\s*[-*+]\s+(?!\[[ xX]\])/.test(res.md.slice(lineBounds(res.md, s, e).ls, lineBounds(res.md, s, e).le)) ? '已设为无序列表' : '已取消无序列表'; }
    else if (act === 'ol') { res = applyList(md, s, e, 'ol'); okMsg = /^\s*\d+[.)]\s+/.test(res.md.slice(lineBounds(res.md, s, e).ls, lineBounds(res.md, s, e).le)) ? '已设为有序列表' : '已取消有序列表'; }
    else if (act === 'task') { res = applyList(md, s, e, 'task'); okMsg = /^\s*[-*+]\s+\[[ xX]\]\s+/.test(res.md.slice(lineBounds(res.md, s, e).ls, lineBounds(res.md, s, e).le)) ? '已设为任务列表' : '已取消任务列表'; }
    else if (act === 'quote') { res = applyQuote(md, s, e); okMsg = /^\s*>\s?/.test(res.md.slice(lineBounds(res.md, s, e).ls, lineBounds(res.md, s, e).le)) ? '已设为引用' : '已取消引用'; }
    else if (act === 'codeblock') { res = applyCodeBlock(md, s, e); okMsg = res.off ? '已取消代码块' : '已设为代码块'; }
    else if (act === 'indent-add') { res = applyIndent(md, s, e, 1); okMsg = '已增加缩进'; }
    else if (act === 'indent-sub') { res = applyIndent(md, s, e, -1); okMsg = '已减少缩进'; }
    else if (act === 'dup') { res = applyDuplicate(md, s, e); okMsg = '已创建副本'; }
    else if (act === 'cut') { res = applyDelete(md, s, e); okMsg = '已剪切所选文字'; needCopyFirst = true; }
    else if (act === 'del') { res = applyDelete(md, s, e); okMsg = '已删除所选文字'; }
    if (!res) { closeMenu(); return; }
    if (!res.changed) { closeMenu(); if (res.reason) toast(res.reason); return; }
    closeMenu();
    if (needCopyFirst) copySelection(ctx.sel.quote, '已剪切所选文字（已复制到剪贴板）');
    state.busy = true;
    try {
      await window.GxReadingDoc.save(scope, res.md);
      toast(okMsg);
    } catch (err) {
      toast((err && err.message) || '保存失败，请重试');
    } finally { state.busy = false; }
  }

  /* ======================================================================
     四、AI 编辑弹层
     ====================================================================== */
  function ensureAi() {
    if (state.ai && state.ai.isConnected) return state.ai;
    const box = document.createElement('div');
    box.id = 'readAi';
    box.className = 'read-ai ann-ignore';
    box.setAttribute('role', 'dialog');
    box.setAttribute('aria-label', 'AI 编辑所选文字');
    box.hidden = true;
    box.innerHTML =
      '<div class="rm-ai-head"><b>AI 编辑</b><span class="rm-ai-sub">对所选文字按指令改写，应用后自动保存</span></div>' +
      '<div class="rm-ai-quote"></div>' +
      '<textarea id="readAiInstr" class="rm-ai-input" rows="3" maxlength="600" placeholder="告诉 AI 怎么改，例如：润色得更简洁 / 改成三条要点 / 扩写成一段 / 改为更正式的书面语"></textarea>' +
      '<div class="rm-ai-chips">' +
        '<button type="button" class="rm-chip" data-rm-ai-fill="润色这段文字，使其更通顺、简洁，保持原意">润色</button>' +
        '<button type="button" class="rm-chip" data-rm-ai-fill="精简这段文字，保留关键信息，删去冗余">精简</button>' +
        '<button type="button" class="rm-chip" data-rm-ai-fill="把这段文字改写为条理清晰的项目符号要点">改成要点</button>' +
        '<button type="button" class="rm-chip" data-rm-ai-fill="扩写这段文字，补充必要的解释，但不编造原文没有的事实">扩写</button>' +
      '</div>' +
      '<div class="rm-ai-err" role="alert" hidden></div>' +
      '<div class="rm-ai-foot"><span class="rm-ai-hint">使用设置里的主 AI 模型（云端或本机 Ollama）</span>' +
        '<button type="button" class="btn btn-ghost sm" data-rm-ai-cancel>取消</button>' +
        '<button type="button" class="btn btn-primary sm" data-rm-ai-go>开始编辑</button></div>';
    document.body.appendChild(box);
    box.addEventListener('mousedown', e => { e.stopPropagation(); });
    box.addEventListener('click', e => {
      const fill = e.target.closest('[data-rm-ai-fill]');
      if (fill) { e.preventDefault(); const ta = box.querySelector('#readAiInstr'); ta.value = fill.dataset.rmAiFill; try { ta.focus(); } catch (_) { /* ignore */ } return; }
      if (e.target.closest('[data-rm-ai-cancel]')) { hideAi(); return; }
      if (e.target.closest('[data-rm-ai-go]')) { runAi(); return; }
    });
    box.querySelector('#readAiInstr').addEventListener('keydown', e => {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); hideAi(); }
      else if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); e.stopPropagation(); runAi(); }
    });
    state.ai = box;
    return box;
  }

  function hideAi() {
    if (!state.ai || state.ai.hidden) return;
    state.ai.hidden = true;
    state.aiCtx = null;
  }

  function openAi(ctx, sp) {
    const box = ensureAi();
    state.aiCtx = { ctx: ctx, sp: sp };
    box.querySelector('.rm-ai-quote').textContent = '“' + String(ctx.sel.quote || '') + '”';
    const ta = box.querySelector('#readAiInstr');
    ta.value = ''; ta.disabled = false;
    const err = box.querySelector('.rm-ai-err'); err.hidden = true; err.textContent = '';
    const go = box.querySelector('[data-rm-ai-go]'); go.disabled = false; go.textContent = '开始编辑';
    box.hidden = false;
    box.style.left = '0px'; box.style.top = '0px';
    const r = ctx.sel.rect || { left: 20, top: 80, right: 260, bottom: 100, width: 240, height: 20 };
    const w = box.offsetWidth, h = box.offsetHeight;
    let left = Math.max(8, Math.min(window.innerWidth - w - 8, r.left));
    let top = r.bottom + 10;
    if (top + h > window.innerHeight - 8) top = Math.max(8, r.top - h - 10);
    box.style.left = Math.round(left) + 'px';
    box.style.top = Math.round(top) + 'px';
    setTimeout(() => { try { ta.focus({ preventScroll: true }); } catch (_) { /* ignore */ } }, 20);
  }

  async function runAi() {
    const c = state.aiCtx;
    if (!c || state.aiBusy || !state.ai) return;
    const box = state.ai;
    const ta = box.querySelector('#readAiInstr');
    const errEl = box.querySelector('.rm-ai-err');
    const go = box.querySelector('[data-rm-ai-go]');
    const instruction = String(ta.value || '').trim();
    errEl.hidden = true; errEl.textContent = '';
    state.aiBusy = true; go.disabled = true; ta.disabled = true;
    const oldLb = go.textContent; go.textContent = 'AI 正在改写…';
    /* v0.58 防卡死：AI 改写最长等 60 秒，超时就中止并恢复按钮，避免输入框一直禁用、界面像卡死 */
    const ctl = (typeof AbortController !== 'undefined') ? new AbortController() : null;
    const timer = ctl ? setTimeout(() => { try { ctl.abort(); } catch (_) { /* ignore */ } }, 60000) : 0;
    try {
      let res;
      try {
        res = await fetch('/api/v1/ai/edit-text', {
          method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
          body: JSON.stringify({ text: String(c.ctx.sel.quote || ''), instruction: instruction, library_id: c.ctx.doc.libId || '' }),
          signal: ctl ? ctl.signal : undefined
        });
      } catch (fe) {
        if (fe && fe.name === 'AbortError') throw new Error('AI 改写超时：60 秒内没有响应，请稍后重试');
        throw fe;
      }
      let data = {};
      try { data = await res.json(); } catch (_) { /* 非 JSON */ }
      if (!res.ok) throw new Error((data && data.error && data.error.message) || ('AI 编辑失败（' + res.status + '）'));
      const out = String((data && data.text) || '');
      if (!out.trim()) throw new Error('AI 没有返回可用的改写结果，请换个指令再试');
      if (state.aiCtx !== c) return;
      const md = c.ctx.doc.md;
      const scope = c.ctx.doc.scope;
      /* AI 返回的是旧快照：请求期间正文/总结可能已输入或保存，或已切到别的条目。
         只有当原作用域、条目、视图与 Markdown 仍和请求前完全一致时，才允许用改写结果替换选区。 */
      const fresh = window.GxReadingDoc && typeof window.GxReadingDoc.info === 'function' ? window.GxReadingDoc.info() : null;
      const sameSource = fresh && fresh.md === md && fresh.scope === scope && fresh.libId === c.ctx.doc.libId
        && (c.ctx.doc.itemId == null || fresh.itemId === c.ctx.doc.itemId)
        && (c.ctx.doc.kind == null || fresh.kind === c.ctx.doc.kind);
      if (!sameSource) throw new Error('正文或条目已变化，AI 改写未应用，以免覆盖你的新内容。请重新选中文字后再试。');
      const next = md.slice(0, c.sp.s) + out + md.slice(c.sp.e);
      hideAi();
      await window.GxReadingDoc.save(scope, next);
      toast('AI 编辑已应用到' + (scope === 'summary' ? '总结' : '正文'));
    } catch (e) {
      errEl.textContent = (e && e.message) || 'AI 编辑失败，请稍后重试';
      errEl.hidden = false;
      ta.disabled = false; go.disabled = false; go.textContent = oldLb;
      try { ta.focus(); } catch (_) { /* ignore */ }
    } finally {
      if (timer) clearTimeout(timer);
      state.aiBusy = false;
      if (state.ai) { const g = state.ai.querySelector('[data-rm-ai-go]'); if (g && !g.disabled) g.textContent = '开始编辑'; }
    }
  }

  /* ======================================================================
     五、事件绑定
     ====================================================================== */
  function currentArticleFor(target) {
    const RA = window.ReadingAnnotations;
    const art = RA && typeof RA.article === 'function' ? RA.article() : null;
    if (!art || !art.contains(target)) return null;
    return art;
  }

  function onContextMenu(e) {
    if (state.menu && !state.menu.hidden && state.menu.contains(e.target)) return;
    if (state.ai && !state.ai.hidden && state.ai.contains(e.target)) return;
    const art = currentArticleFor(e.target);
    if (!art) return;
    const RA = window.ReadingAnnotations;
    if (!RA || typeof RA.selection !== 'function') return;
    const sel = RA.selection();
    if (!sel) return; /* 没有选中文字时不接管：保留浏览器默认右键 */
    const doc = window.GxReadingDoc && typeof window.GxReadingDoc.info === 'function' ? window.GxReadingDoc.info() : null;
    if (!doc || !doc.md) return;
    e.preventDefault();
    e.stopPropagation();
    openMenu(e.clientX, e.clientY, { sel: sel, doc: doc, art: art });
  }

  function boot() {
    if (state.booted) return;
    state.booted = true;
    ensureMenu();
    document.addEventListener('contextmenu', onContextMenu, true);
    document.addEventListener('mousedown', e => {
      if (state.menu && !state.menu.hidden && !state.menu.contains(e.target)) closeMenu();
      if (state.ai && !state.ai.hidden && !state.ai.contains(e.target)) hideAi();
    }, true);
    document.addEventListener('keydown', e => {
      if (e.key !== 'Escape') return;
      if (state.ai && !state.ai.hidden) { e.preventDefault(); e.stopPropagation(); hideAi(); return; }
      if (state.menu && !state.menu.hidden) { e.preventDefault(); e.stopPropagation(); closeMenu(); return; }
    }, true);
    window.addEventListener('scroll', e => {
      if (state.menu && e.target && (e.target === state.menu || state.menu.contains(e.target))) return;
      closeMenu();
      hideAi();
    }, true);
    window.addEventListener('resize', () => { closeMenu(); hideAi(); });
  }

  window.GxReadingMenu = {
    close: () => { closeMenu(); hideAi(); },
    isOpen: () => !!(state.menu && !state.menu.hidden),
    isAiOpen: () => !!(state.ai && !state.ai.hidden),
    _locate: locateSpan,
    _plain: plainModel
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
