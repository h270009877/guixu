/* 归墟 v0.13.0 · 正文「图文编辑模式」
   蓝工具栏（固定在页签正下方）：
     左侧 = 撤销 / 重做 · 段落样式 · 加粗 / 斜体 / 下划线 / 删除线 / 文字颜色 · 对齐 · 项目符号 / 编号 / 引用 · 表格 / 图片 / 分隔线
     右侧 = 状态 · 保存 · 菜单 ▾（v0.13.3 起「插入 ▾」按钮已按用户要求删除）
   编辑区 = mdToHtml(正文, itemId, officeBlocks, {edit:true}) 渲染出的 HTML（所见即所得）；
   保存时 editHtmlToMd 把 DOM 还原为 Markdown，PATCH /items/{id} 写回正文（升版本、写快照）。
   依赖 app.js 的全局：state / api / toast / esc / mdToHtml / NEWFILE_KINDS。 */
'use strict';
(function () {
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  let cur = null;

  function appState() { try { return state; } catch (e) { return null; } }

  /* ======================================================================
     一、编辑 HTML ↔ Markdown（与 app.js 的 mdToHtml 子集互逆）
     ====================================================================== */
  function escMd(s) { return String(s == null ? '' : s).replace(/[\\`*\[\]<>]/g, '\\$&'); }

  function assetRel(url, itemId) {
    const u = String(url || '').trim();
    if (!u) return '';
    if (/^data:image\//i.test(u)) return u;
    if (!itemId) return '';
    const pre = '/api/v1/items/' + encodeURIComponent(itemId) + '/asset/';
    if (u.indexOf(pre) === 0) {
      try { return u.slice(pre.length).split('/').map(decodeURIComponent).join('/'); } catch (e) { return u.slice(pre.length); }
    }
    return '';
  }
  function imgSrcOf(el, itemId) {
    const src = String(el.getAttribute('src') || '').trim();
    if (!src) return '';
    if (/^data:image\//i.test(src)) return src;
    const rel = assetRel(src, itemId);
    if (rel) return rel;
    if (/^https?:\/\//i.test(src)) return src.replace(/[)\s]/g, encodeURIComponent);
    return '';
  }
  function colorHex(c) {
    const s = String(c || '').trim().toLowerCase();
    if (!s) return '';
    let m = s.match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/);
    if (m) { let h = m[1]; if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2]; return '#' + h; }
    m = s.match(/^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/);
    if (m) { const h2 = n => Math.max(0, Math.min(255, Number(n))).toString(16).padStart(2, '0'); return '#' + h2(m[1]) + h2(m[2]) + h2(m[3]); }
    return '';
  }
  function alignOf(el) {
    if (!el || !el.getAttribute) return '';
    const a = String(el.getAttribute('align') || '').toLowerCase();
    if (a === 'center' || a === 'right') return a;
    const st = String((el.style && el.style.textAlign) || '').toLowerCase();
    if (st === 'center' || st === 'right') return st;
    return '';
  }
  function wrap(txt, pre, post) { return txt ? pre + txt + post : ''; }

  /* 行内节点 → Markdown（反斜杠转义字面字符；白名单行内 HTML：u / s / sub / sup / mark / span[color] / br） */
  function inlineToMd(node, itemId) {
    let out = '';
    const kids = node.childNodes;
    for (let i = 0; i < kids.length; i++) {
      const n = kids[i];
      if (n.nodeType === 3) { out += escMd(n.nodeValue || ''); continue; }
      if (n.nodeType !== 1) continue;
      const tag = n.tagName.toLowerCase();
      if (tag === 'br') { out += '<br>'; continue; }
      if (tag === 'strong' || tag === 'b') { out += wrap(inlineToMd(n, itemId), '**', '**'); continue; }
      if (tag === 'em' || tag === 'i') { out += wrap(inlineToMd(n, itemId), '*', '*'); continue; }
      if (tag === 'u' || tag === 'ins') { out += wrap(inlineToMd(n, itemId), '<u>', '</u>'); continue; }
      if (tag === 's' || tag === 'strike' || tag === 'del') { out += wrap(inlineToMd(n, itemId), '<s>', '</s>'); continue; }
      if (tag === 'sub' || tag === 'sup' || tag === 'mark') { out += wrap(inlineToMd(n, itemId), '<' + tag + '>', '</' + tag + '>'); continue; }
      if (tag === 'code') { const t = String(n.textContent || '').replace(/`/g, ''); out += t ? '`' + t + '`' : ''; continue; }
      if (tag === 'span' || tag === 'font') {
        let inner = inlineToMd(n, itemId);
        if (!inner) continue;
        const st = n.style || {};
        const deco = String(st.textDecorationLine || st.textDecoration || '').toLowerCase();
        const fw = String(st.fontWeight || '');
        if (tag === 'font' || fw === 'bold' || fw === 'bolder' || Number(fw) >= 600) inner = wrap(inner, '**', '**');
        if (st.fontStyle === 'italic' || st.fontStyle === 'oblique') inner = wrap(inner, '*', '*');
        if (deco.indexOf('underline') >= 0) inner = wrap(inner, '<u>', '</u>');
        if (deco.indexOf('line-through') >= 0) inner = wrap(inner, '<s>', '</s>');
        const col = colorHex(tag === 'font' ? n.getAttribute('color') : st.color);
        if (col) inner = '<span style="color:' + col + '">' + inner + '</span>';
        out += inner; continue;
      }
      if (tag === 'a') {
        const href = String(n.getAttribute('href') || '').trim();
        const inner = inlineToMd(n, itemId);
        if (!inner) continue;
        const rel = assetRel(href, itemId);
        if (rel) { out += '[' + inner + '](' + rel + ')'; continue; }
        if (/^https?:\/\//i.test(href)) { out += '[' + inner + '](' + href.replace(/[)\s]/g, encodeURIComponent) + ')'; continue; }
        out += inner; continue;
      }
      if (tag === 'img') {
        const s0 = imgSrcOf(n, itemId);
        if (s0) out += '![' + escMd(n.getAttribute('alt') || '') + '](' + s0 + ')';
        continue;
      }
      if (tag === 'div' || tag === 'p') {
        const inner = inlineToMd(n, itemId);
        if (inner) out += (out && !/\s$/.test(out) ? ' ' : '') + inner;
        continue;
      }
      out += inlineToMd(n, itemId);
    }
    return out;
  }

  /* 段落首字符若是 Markdown 语法字符（# - > 1. | 等）→ 加反斜杠转义，避免还原时被当成标题 / 列表 / 引用 / 表格 */
  function safePara(md) {
    const t = String(md || '');
    if (!t) return t;
    if (/^\s*#{1,6}\s/.test(t) || /^\s*[-+]\s/.test(t) || /^\s*>\s?/.test(t) || /^\s*\d+[.)]\s/.test(t)
      || /^\s*(?:-{3,}|\*{3,})\s*$/.test(t) || /^\s*\|.*\|\s*$/.test(t)) {
      return t.replace(/^(\s*)([\s\S])/, (m, sp, c) => sp + '\\' + c);
    }
    return t;
  }

  /* 编辑区 DOM → Markdown（顶层块逐个还原；办公块 → 占位标记；图片/视频 → Markdown 图/媒体块） */
  function editHtmlToMd(root, itemId) {
    const out = [];
    let inline = [];
    const flush = () => { const t = inline.join('').trim(); inline = []; if (t) out.push(safePara(t)); };
    const push = (md) => { flush(); if (md != null && md !== '') out.push(md); };
    const add = (s) => { if (s) inline.push(s); };

    const topBlocks = n => Array.from(n.children).some(c => /^(p|div|section|h[1-6]|ul|ol|blockquote|pre|table|figure|hr)$/i.test(c.tagName) || (c.classList && c.classList.contains('of-block')));

    const walk = (nodes) => {
      nodes.forEach(n => {
        if (n.nodeType === 3) { add(escMd(n.nodeValue || '')); return; }
        if (n.nodeType !== 1) return;
        const tag = n.tagName.toLowerCase();
        const cls = n.classList || { contains: () => false };
        if (cls.contains('of-block')) {
          const bid = String(n.getAttribute('data-bid') || '');
          if (/^blk_[a-z0-9]+$/.test(bid)) push('<!--office-block:' + bid + '-->');
          else if (n.classList.contains('of-block-missing')) push('<!--office-block:' + bid + '-->');
          return;
        }
        if (tag === 'figure') {
          const vid = n.querySelector('video, audio');
          if (vid) {
            const lab = String((n.querySelector('figcaption') || {}).textContent || '').trim();
            const src = String(vid.getAttribute('src') || '');
            const rel = assetRel(src, itemId) || src;
            if (rel) push('[' + lab.replace(/[\[\]\n]/g, ' ').replace(/\s+/g, ' ').trim() + '](' + rel + ')');
            return;
          }
          const img = n.querySelector('img');
          if (img) { const s0 = imgSrcOf(img, itemId); if (s0) push('![' + escMd(img.getAttribute('alt') || '') + '](' + s0 + ')'); return; }
          return;
        }
        if (tag === 'p') {
          if (cls.contains('md-ext-img')) { const raw = n.getAttribute('data-md-raw'); if (raw) push(raw); return; }
          const inner = inlineToMd(n, itemId);
          if (!inner.replace(/<br\s*\/?>/gi, '').trim() && !n.querySelector('img')) return;
          const al = alignOf(n);
          push(al ? '<p align="' + al + '">' + inner + '</p>' : safePara(inner));
          return;
        }
        if (/^h[1-6]$/.test(tag)) {
          const lvl = Math.max(2, Math.min(4, Number(tag.charAt(1)) || 2));
          const inner = inlineToMd(n, itemId);
          if (!inner.trim()) return;
          const al = alignOf(n);
          push(al ? '<h' + lvl + ' align="' + al + '">' + inner + '</h' + lvl + '>' : '#'.repeat(lvl) + ' ' + inner);
          return;
        }
        if (tag === 'ul' || tag === 'ol') {
          flush();
          const lines = []; let idx = 0;
          Array.from(n.children).forEach(li => {
            if (!li.tagName || li.tagName.toLowerCase() !== 'li') return;
            idx++;
            const t = inlineToMd(li, itemId).replace(/<br>/g, ' ').trim();
            if (!t) return;
            lines.push((tag === 'ol' ? idx + '. ' : '- ') + t);
          });
          if (lines.length) out.push(lines.join('\n'));
          return;
        }
        if (tag === 'blockquote') {
          const t = inlineToMd(n, itemId).replace(/<br>/g, ' ').trim();
          if (t) push(t.split('\n').map(x => '> ' + x).join('\n'));
          return;
        }
        if (tag === 'pre') {
          let code = String(n.textContent || '').replace(/\r\n?/g, '\n').replace(/\n$/, '');
          const fence = code.indexOf('```') >= 0 ? '````' : '```';
          push(fence + '\n' + code + '\n' + fence);
          return;
        }
        if (tag === 'hr') { push('---'); return; }
        if (tag === 'table') {
          flush();
          const rows = Array.from(n.querySelectorAll('tr')).map(tr => Array.from(tr.querySelectorAll('th,td')).map(c => {
            return inlineToMd(c, itemId).replace(/<br>/g, ' ').replace(/\s+/g, ' ').replace(/\|/g, '｜').trim();
          }));
          if (!rows.length || !rows[0].length) return;
          const w = rows[0].length;
          const norm = rows.map(r => { const r2 = r.slice(0, w); while (r2.length < w) r2.push(''); return r2; });
          const lines = ['| ' + norm[0].join(' | ') + ' |', '| ' + norm[0].map(() => '---').join(' | ') + ' |']
            .concat(norm.slice(1).map(r => '| ' + r.join(' | ') + ' |'));
          out.push(lines.join('\n'));
          return;
        }
        if (tag === 'div' || tag === 'section') {
          if (topBlocks(n)) { flush(); walk(Array.from(n.childNodes)); flush(); }
          else {
            const inner = inlineToMd(n, itemId);
            if (inner.trim()) push(safePara(inner));
          }
          return;
        }
        if (tag === 'img') { const s0 = imgSrcOf(n, itemId); if (s0) add('![' + escMd(n.getAttribute('alt') || '') + '](' + s0 + ')'); return; }
        add(inlineToMd(n, itemId));
      });
    };
    walk(Array.from(root.childNodes));
    flush();
    const md = out.join('\n\n').replace(/\n{3,}/g, '\n\n').trim();
    return md ? md + '\n' : '';
  }

  /* ======================================================================
     二、工具栏模板
     ====================================================================== */
  const ALIGN_IC = (d) => '<svg class="ic" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true">' + d + '</svg>';
  const TOOLBAR_HTML = `
    <div class="body-tb" id="bodyTb">
      <div class="body-tb-main" id="beTbMain">
        <button class="tb-btn" type="button" data-bcmd="undo" title="撤销（Ctrl+Z）"><svg class="ic"><use href="#i-undo"></use></svg></button>
        <button class="tb-btn" type="button" data-bcmd="redo" title="重做（Ctrl+Y）"><svg class="ic"><use href="#i-redo"></use></svg></button>
        <span class="tb-sep"></span>
        <select class="tb-sel bd" id="beStyle" title="段落样式" aria-label="段落样式">
          <option value="p">正文</option><option value="h2">标题 1</option><option value="h3">标题 2</option><option value="h4">标题 3</option><option value="blockquote">引用</option>
        </select>
        <button class="tb-btn" type="button" data-bcmd="bold" title="加粗（Ctrl+B）"><b style="font-family:Georgia,serif">B</b></button>
        <button class="tb-btn" type="button" data-bcmd="italic" title="斜体（Ctrl+I）"><i style="font-family:Georgia,serif">I</i></button>
        <button class="tb-btn" type="button" data-bcmd="underline" title="下划线（Ctrl+U）"><u>U</u></button>
        <button class="tb-btn" type="button" data-bcmd="strike" title="删除线"><s>S</s></button>
        <label class="tb-color" title="文字颜色"><span style="font-weight:600">A</span><input type="color" id="beColor" value="#C0392B" aria-label="文字颜色"></label>
        <span class="tb-sep"></span>
        <button class="tb-btn" type="button" data-bcmd="align-left" title="左对齐">${ALIGN_IC('<path d="M2.5 4h11M2.5 8h7.5M2.5 12h11"/>')}</button>
        <button class="tb-btn" type="button" data-bcmd="align-center" title="居中">${ALIGN_IC('<path d="M2.5 4h11M4.25 8h7.5M2.5 12h11"/>')}</button>
        <button class="tb-btn" type="button" data-bcmd="align-right" title="右对齐">${ALIGN_IC('<path d="M2.5 4h11M6 8h7.5M2.5 12h11"/>')}</button>
        <span class="tb-sep"></span>
        <button class="tb-btn txt" type="button" data-bcmd="bullet" title="项目符号列表">• 列表</button>
        <button class="tb-btn txt" type="button" data-bcmd="numbered" title="编号列表">1. 编号</button>
        <button class="tb-btn txt" type="button" data-bcmd="quote" title="引用">❝ 引用</button>
        <span class="tb-sep"></span>
        <button class="tb-btn txt" type="button" data-bcmd="table" title="插入 3×3 表格">▦ 表格</button>
        <button class="tb-btn txt" type="button" data-bcmd="image" title="插入图片（≤ 2 MB，随正文保存）">🖼 图片</button>
        <button class="tb-btn txt" type="button" data-bcmd="hr" title="插入分隔线">— 分隔线</button>
      </div>
      <div class="body-tb-right" id="beTbRight">
        <span class="bb-state" id="beState">已保存</span>
        <button class="bb-btn primary" id="beSave" type="button" title="保存正文（Ctrl+S）">保存</button>
        <span class="tb-sep"></span>
        <div class="bb-dd" id="beMenuDd">
          <button class="bb-btn" id="beMenu" type="button" aria-haspopup="true" aria-expanded="false">菜单<svg class="ic car"><use href="#i-chevron-down"></use></svg></button>
          <div class="bb-pop" id="beMenuPop" role="menu" hidden></div>
        </div>
      </div>
      <input type="file" id="beFile" accept="image/png,image/jpeg,image/gif,image/webp" hidden>
      <input type="file" id="beFigFile" accept="image/png,image/jpeg,image/gif,image/webp" hidden>
    </div>`;

  /* ======================================================================
     三、光标 / 撤销重做辅助
     ====================================================================== */
  function getRange() {
    if (!cur) return null;
    const sel = window.getSelection();
    if (!sel || !sel.rangeCount) return null;
    const r = sel.getRangeAt(0);
    if (!cur.article.contains(r.commonAncestorContainer)) return null;
    return r;
  }
  function topBlockOf(node) {
    if (!cur) return null;
    let n = node && node.nodeType === 3 ? node.parentElement : node;
    while (n && n.parentElement && n.parentElement !== cur.article) n = n.parentElement;
    return n && n.parentElement === cur.article ? n : null;
  }
  function selPath(root, node, offset) {
    const path = [];
    let n = node;
    while (n && n !== root) {
      const p = n.parentNode;
      if (!p) return null;
      path.unshift(Array.prototype.indexOf.call(p.childNodes, n));
      n = p;
    }
    if (n !== root) return null;
    return { path: path, offset: offset };
  }
  function nodeAt(root, path) {
    let n = root;
    for (let i = 0; i < path.length; i++) {
      if (!n || !n.childNodes[path[i]]) return null;
      n = n.childNodes[path[i]];
    }
    return n;
  }
  function snapshotSel() {
    if (!cur) return null;
    const sel = window.getSelection();
    if (!sel || !sel.rangeCount) return null;
    const r = sel.getRangeAt(0);
    if (!cur.article.contains(r.commonAncestorContainer)) return null;
    const s = selPath(cur.article, r.startContainer, r.startOffset);
    const e = selPath(cur.article, r.endContainer, r.endOffset);
    if (!s || !e) return null;
    return { s: s, e: e };
  }
  function restoreSel(p) {
    if (!cur || !p) return;
    const sc = nodeAt(cur.article, p.s.path), ec = nodeAt(cur.article, p.e.path);
    if (!sc || !ec) return;
    try {
      const r = document.createRange();
      const so = sc.nodeType === 3 ? Math.min(p.s.offset, sc.nodeValue.length) : Math.min(p.s.offset, sc.childNodes.length);
      const eo = ec.nodeType === 3 ? Math.min(p.e.offset, ec.nodeValue.length) : Math.min(p.e.offset, ec.childNodes.length);
      r.setStart(sc, so); r.setEnd(ec, eo);
      const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(r);
    } catch (e) { /* ignore */ }
  }
  function commitHistoryNow() {
    if (!cur) return;
    if (cur.hTimer) { clearTimeout(cur.hTimer); cur.hTimer = 0; }
    let html;
    try {
      /* 快照里不保存「图片选中」高亮类（.is-sel 只是交互态，不是正文内容） */
      const selfig = cur.selFig;
      if (selfig) selfig.classList.remove('is-sel');
      html = cur.article.innerHTML;
      if (selfig && cur.selFig === selfig) selfig.classList.add('is-sel');
    } catch (e) { return; }
    if (cur.hist[cur.hi] === html) return;
    cur.hist.splice(cur.hi + 1);
    cur.hist.push(html);
    cur.hi = cur.hist.length - 1;
    if (cur.hist.length > 60) { cur.hist.shift(); cur.hi--; }
  }
  function commitSoon() {
    if (!cur) return;
    if (cur.hTimer) clearTimeout(cur.hTimer);
    cur.hTimer = setTimeout(() => { cur.hTimer = 0; commitHistoryNow(); }, 450);
  }

  /* ======================================================================
     四、状态 / 下拉
     ====================================================================== */
  function setState(kind, msg) {
    if (!cur) return;
    const el = cur.bar.querySelector('#beState');
    if (!el) return;
    el.classList.remove('dirty', 'saving', 'ro');
    let t = '已保存';
    if (kind === 'ro') { t = '只读（已锁定）'; el.classList.add('ro'); }
    else if (kind === 'saving') { t = '保存中…'; el.classList.add('saving'); }
    else if (kind === 'dirty') { t = '● 未保存'; el.classList.add('dirty'); }
    else if (kind === 'err') { t = msg || '保存失败'; el.classList.add('ro'); }
    el.textContent = t;
    const sb = cur.bar.querySelector('#beSave');
    if (sb) sb.disabled = !!cur.readonly || !!cur.saving || kind === 'saving';
  }
  function closePops() {
    if (!cur) return;
    const p = cur.bar.querySelector('#beMenuPop'); if (p) p.hidden = true;
    const b = cur.bar.querySelector('#beMenu'); if (b) b.setAttribute('aria-expanded', 'false');
  }
  function openPop() {
    if (!cur) return;
    const pop = cur.bar.querySelector('#beMenuPop');
    const btn = cur.bar.querySelector('#beMenu');
    if (!pop || !btn) return;
    const willOpen = pop.hidden;
    closePops();
    if (willOpen) {
      pop.classList.remove('up');
      pop.hidden = false;
      btn.setAttribute('aria-expanded', 'true');
      /* 下拉在窗口底部放不下时改为向上展开（蓝工具栏吸顶后位于视口中段，底部可能不够高） */
      try { if (pop.getBoundingClientRect().bottom > window.innerHeight - 10) pop.classList.add('up'); } catch (e) { /* ignore */ }
    }
  }

  function buildPops() {
    if (!cur) return;
    const menu = cur.bar.querySelector('#beMenuPop');
    if (menu) {
      menu.innerHTML =
        '<button class="bb-menu-item" type="button" data-bm="save"><span>保存正文</span><kbd>Ctrl+S</kbd></button>' +
        '<button class="bb-menu-item" type="button" data-bm="undo"><span>撤销</span><kbd>Ctrl+Z</kbd></button>' +
        '<button class="bb-menu-item" type="button" data-bm="redo"><span>重做</span><kbd>Ctrl+Y</kbd></button>' +
        '<span class="bp-sep"></span>' +
        '<button class="bb-menu-item" type="button" data-bm="versions"><span>查看历史版本</span></button>' +
        '<button class="bb-menu-item" type="button" data-bm="ctx"><span>复制为 AI 上下文</span></button>' +
        '<button class="bb-menu-item" type="button" data-bm="export"><span>导出 Markdown 文件</span></button>';
    }
  }

  /* ======================================================================
     五、编辑命令
     ====================================================================== */
  function canEdit() { return !!(cur && !cur.readonly); }
  function focusArticle() { if (cur) { try { cur.article.focus({ preventScroll: true }); } catch (e) { /* ignore */ } } }

  function exec(cmd, val) {
    if (!canEdit()) return;
    const r = getRange();
    if (!r) { toast('请先把光标放到正文里'); return; }
    commitHistoryNow();
    try {
      const inlineCmd = ['bold', 'italic', 'underline', 'strikeThrough'].indexOf(cmd) >= 0;
      document.execCommand('styleWithCSS', false, !inlineCmd);
      document.execCommand(cmd, false, val == null ? null : val);
    } catch (e) { /* ignore */ }
    markDirty(); commitSoon(); syncTbState();
  }

  function setBlock(tag) {
    if (!canEdit()) return;
    const r = getRange();
    if (!r) { toast('请先把光标放到正文里'); return; }
    commitHistoryNow();
    try {
      document.execCommand('styleWithCSS', false, false);
      document.execCommand('formatBlock', false, '<' + tag + '>');
    } catch (e) { /* ignore */ }
    markDirty(); commitSoon(); syncTbState();
  }

  function insertHtmlAtCaret(html, fallbackAppend) {
    if (!canEdit()) return;
    commitHistoryNow();
    let ok = false;
    try { ok = document.execCommand('insertHTML', false, html); } catch (e) { ok = false; }
    if (!ok && fallbackAppend) {
      cur.article.insertAdjacentHTML('beforeend', html);
    }
    markDirty(); commitSoon();
  }

  function insertTable() {
    if (!canEdit()) return;
    if (!getRange()) { toast('请先把光标放到正文里再插入表格'); return; }
    const cell = '<td><br></td>';
    const html = '<table><thead><tr><th>列 1</th><th>列 2</th><th>列 3</th></tr></thead><tbody><tr>' + cell + cell + cell + '</tr><tr>' + cell + cell + cell + '</tr></tbody></table><p><br></p>';
    insertHtmlAtCaret(html, true);
    toast('已插入 3×3 表格：直接点单元格改字');
  }
  function insertHr() {
    if (!canEdit()) return;
    if (!getRange()) { toast('请先把光标放到正文里再插入分隔线'); return; }
    insertHtmlAtCaret('<hr><p><br></p>', true);
  }
  function restoreLastRange() {
    if (!cur || !cur.lastRange) return false;
    try {
      if (!cur.article.contains(cur.lastRange.startContainer)) return false;
      const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(cur.lastRange);
      return true;
    } catch (e) { return false; }
  }
  function insertImageFile(file) {
    if (!canEdit() || !file) return;
    if (file.size > 2 * 1024 * 1024) { toast('图片不能超过 2 MB（图片会随正文一起保存）'); return; }
    const rd = new FileReader();
    rd.onload = () => {
      if (!cur) return;
      const data = String(rd.result || '');
      if (!/^data:image\/(?:png|jpe?g|gif|webp|bmp|avif);base64,/i.test(data)) { toast('只支持 png / jpg / gif / webp 图片'); return; }
      restoreLastRange();
      const html = '<figure class="md-media md-figure" contenteditable="false"><img src="' + data + '" alt="图片" loading="lazy" decoding="async"></figure><p><br></p>';
      insertHtmlAtCaret(html, true);
      toast('已插入图片，保存后随正文一起写入');
    };
    rd.readAsDataURL(file);
  }

  /* ======================================================================
     五之一、图片对象（v0.13.5：像 Word 一样「点哪改哪」——点图片 = 选中这张图，
     浮条提供 替换图片 / 说明文字 / 删除；选中后按 Delete 也能删，不会整篇变成一个大黑框）
     ====================================================================== */
  let figBar = null;

  function hideFigBar() { if (figBar) figBar.hidden = true; }
  function clearFigSel() {
    if (cur && cur.selFig) { try { cur.selFig.classList.remove('is-sel'); } catch (e) { /* ignore */ } }
    if (cur) cur.selFig = null;
    hideFigBar();
  }
  function ensureFigBar() {
    if (figBar && figBar.isConnected) return figBar;
    figBar = document.createElement('div');
    figBar.id = 'beFigBar';
    figBar.className = 'fig-bar';
    figBar.setAttribute('role', 'toolbar');
    figBar.setAttribute('aria-label', '图片操作');
    figBar.hidden = true;
    figBar.innerHTML =
      '<button type="button" data-fig="replace" title="用本机图片替换这张图（≤ 2 MB，随正文保存）">替换图片</button>' +
      '<button type="button" data-fig="alt" title="修改图片说明（写入 Markdown 图片的说明文字）">说明文字</button>' +
      '<button type="button" data-fig="del" class="danger" title="删除这张图片（也可选中后按 Delete）">删除</button>';
    document.body.appendChild(figBar);
    /* 点浮条不抢走正文选区，图片保持选中 */
    figBar.addEventListener('mousedown', e => e.preventDefault());
    figBar.addEventListener('click', onFigBarClick);
    return figBar;
  }
  function onFigBarClick(e) {
    const b = e.target && e.target.closest ? e.target.closest('[data-fig]') : null;
    if (!b || !cur || cur.readonly) return;
    if (!cur.selFig || !cur.article.contains(cur.selFig)) { clearFigSel(); return; }
    const act = b.getAttribute('data-fig');
    if (act === 'replace') {
      const fi = cur.bar.querySelector('#beFigFile');
      if (fi) { fi.value = ''; fi.click(); }
      return;
    }
    if (act === 'alt') { editFigAlt(); return; }
    if (act === 'del') { deleteFig(); return; }
  }
  function moveCaretAfter(node) {
    if (!cur) return;
    try {
      const r = document.createRange();
      r.setStartAfter(node); r.collapse(true);
      const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(r);
      cur.lastRange = r.cloneRange();
    } catch (e) { /* ignore */ }
  }
  function positionFigBar() {
    if (!cur || !cur.selFig || !figBar) return;
    const fig = cur.selFig;
    if (!cur.article.contains(fig)) { clearFigSel(); return; }
    /* 以图片本身（img）为基准，而不是整行 figure：选中框与浮条都贴着这张图 */
    const r = (fig.querySelector('img') || fig).getBoundingClientRect();
    const pane = document.querySelector('#detailPane') || document.querySelector('.detail-pane');
    const paneTop = pane ? pane.getBoundingClientRect().top : 0;
    /* 图片滚出可视区：先收起浮条，滚回来再出现（选中状态保留） */
    if (r.bottom < paneTop + 56 || r.top > window.innerHeight) { figBar.hidden = true; return; }
    figBar.hidden = false;
    const bw = figBar.offsetWidth || 250, bh = figBar.offsetHeight || 40;
    const minTop = paneTop + 56; /* 吸顶栏（顶栏 + 页签 + 蓝工具栏）下方才放，避免盖住工具栏 */
    let top = r.top - bh - 10;
    if (top < minTop) top = Math.min(window.innerHeight - bh - 8, r.bottom + 10);
    let left = Math.max(8, Math.min(window.innerWidth - bw - 8, r.right - bw));
    figBar.style.left = Math.round(left) + 'px';
    figBar.style.top = Math.round(top) + 'px';
  }
  function selectFig(fig) {
    if (!cur || cur.readonly || !fig || !cur.article.contains(fig)) return;
    if (cur.selFig !== fig) {
      if (cur.selFig) cur.selFig.classList.remove('is-sel');
      cur.selFig = fig;
      fig.classList.add('is-sel');
    }
    /* 让键盘事件落在正文上（选中图片后 Delete / Backspace 删图、Esc 取消选中） */
    try { cur.article.focus({ preventScroll: true }); } catch (e) { /* ignore */ }
    /* 光标折叠到图片后面：直接打字 = 在图片后接着写 */
    moveCaretAfter(fig);
    ensureFigBar();
    positionFigBar();
  }
  function editFigAlt() {
    const fig = cur && cur.selFig ? cur.selFig : null;
    const img = fig ? fig.querySelector('img') : null;
    if (!img) return;
    const oldAlt = img.getAttribute('alt') || '';
    modal(`<h2>图片说明</h2>
      <div class="warn-box">说明文字会写进 Markdown 图片的方括号（读屏 / 图片加载失败时显示），不会盖在图片上。</div>
      <div class="field"><input class="input" id="figAltIn" maxlength="200" value="${esc(oldAlt)}" placeholder="例如：品牌主视觉" autocomplete="off"></div>
      <div class="foot"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="figAltOk" type="button">保存说明</button></div>`);
    const inp = document.getElementById('figAltIn');
    const ok = document.getElementById('figAltOk');
    if (inp) { inp.focus(); inp.select(); }
    const apply = () => {
      if (!cur || !cur.selFig || !cur.article.contains(cur.selFig)) return;
      const im = cur.selFig.querySelector('img'); if (!im) return;
      const v = String((inp && inp.value) || '').replace(/\s+/g, ' ').trim();
      closeModal();
      if (v === (im.getAttribute('alt') || '')) return;
      commitHistoryNow();
      im.setAttribute('alt', v);
      /* 外链图原样保留的 Markdown 作废：保存时按当前说明 / 图片地址重写 */
      cur.selFig.removeAttribute('data-md-raw');
      markDirty(); commitSoon();
      toast('已更新图片说明，保存后写入正文');
    };
    if (ok) ok.onclick = apply;
    if (inp) inp.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); apply(); } });
  }
  function deleteFig() {
    if (!cur || cur.readonly || !cur.selFig) return;
    const fig = cur.selFig;
    if (!cur.article.contains(fig)) { clearFigSel(); return; }
    commitHistoryNow();
    clearFigSel();
    fig.remove(); /* 选区已折叠在图片后面：删除后光标留在原位置 */
    markDirty(); commitSoon(); syncTbState();
  }

  function syncTbState() {
    if (!cur || cur.readonly || !cur.bar) return;
    const blk = cur.lastRange ? topBlockOf(cur.lastRange.startContainer) : null;
    let v = 'p';
    if (blk) {
      const tn = blk.tagName.toLowerCase();
      if (tn === 'h2') v = 'h2'; else if (tn === 'h3') v = 'h3'; else if (tn === 'h4') v = 'h4';
      else if (tn === 'h1') v = 'h2'; else if (tn === 'blockquote') v = 'blockquote';
    }
    const ss = cur.bar.querySelector('#beStyle');
    if (ss && ss.value !== v) ss.value = v;
    [['bold', 'bold'], ['italic', 'italic'], ['underline', 'underline'], ['strike', 'strikeThrough']].forEach(pair => {
      const b = cur.bar.querySelector('[data-bcmd="' + pair[0] + '"]');
      if (!b) return;
      let on = false;
      try { on = document.queryCommandState(pair[1]); } catch (e) { /* ignore */ }
      b.classList.toggle('on', !!on);
    });
  }

  function onSelChange() {
    if (!cur) return;
    /* 选中的图片已被删掉（Delete / 撤销等）：收起浮条与高亮 */
    if (cur.selFig && !cur.article.contains(cur.selFig)) clearFigSel();
    const r = getRange();
    if (!r) return;
    cur.lastRange = r.cloneRange();
    syncTbState();
  }

  /* ======================================================================
     六、脏标记 / 保存 / 撤销 / 重做
     ====================================================================== */
  function markDirty() {
    if (!cur || cur.readonly) return;
    const was = cur.dirty;
    cur.dirty = true;
    setState('dirty');
    const st = appState();
    if (st && !was) st.bodyDraft = { itemId: cur.item.id, md: null };
  }
  function markSaved() {
    if (!cur) return;
    cur.dirty = false;
    if (cur.hTimer) { clearTimeout(cur.hTimer); cur.hTimer = 0; }
    setState(cur.readonly ? 'ro' : 'saved');
    const st = appState();
    if (st && st.bodyDraft && st.bodyDraft.itemId === cur.item.id) st.bodyDraft = null;
  }
  function discard() {
    if (!cur) return;
    cur.dirty = false;
    if (cur.hTimer) { clearTimeout(cur.hTimer); cur.hTimer = 0; }
    setState(cur.readonly ? 'ro' : 'saved');
    const st = appState();
    if (st && st.bodyDraft && st.bodyDraft.itemId === cur.item.id) st.bodyDraft = null;
  }
  function getMarkdown() {
    if (!cur) return '';
    try { cur.lastRange = getRange() ? getRange().cloneRange() : cur.lastRange; } catch (e) { /* ignore */ }
    return editHtmlToMd(cur.article, cur.item.id);
  }
  async function save() {
    const inst = cur;
    if (!inst || inst.readonly) return false;
    if (inst.saving) return false;
    if (!inst.dirty) { toast('没有未保存的修改'); return true; }
    commitHistoryNow();
    const md = editHtmlToMd(inst.article, inst.item.id);
    const stt = appState();
    const it = stt && stt.item && stt.item.id === inst.item.id ? stt.item : inst.item;
    inst.saving = true; setState('saving');
    try {
      const d = await api('/items/' + encodeURIComponent(inst.item.id), { method: 'PATCH', body: JSON.stringify({ body: md, expected_version: it.version }) });
      if (cur !== inst) return true;
      inst.saving = false; inst.dirty = false;
      if (inst.hTimer) { clearTimeout(inst.hTimer); inst.hTimer = 0; }
      inst.savedMd = md;
      if (stt) {
        if (stt.item && stt.item.id === inst.item.id) Object.assign(stt.item, d.item);
        if (stt.bodyDraft && stt.bodyDraft.itemId === inst.item.id) stt.bodyDraft = null;
      }
      setState('saved');
      try { await refreshItems(); } catch (e) { /* 列表刷新失败不影响保存结果 */ }
      if (cur !== inst) return true;
      const vb = document.querySelector('#detailTabs .dtab[data-tab="ver"] .mono-n');
      const nv = (d.item && d.item.version) || (it && it.version) || '';
      if (vb) vb.textContent = String(nv);
      toast('已保存正文 · v' + nv);
      return true;
    } catch (e) {
      if (cur !== inst) return false;
      inst.saving = false; setState('dirty');
      if (e && e.code === 'version_conflict') toast('条目已在别处被修改：请刷新页面后再保存（当前修改仍保留在页面上）');
      else if (e && e.code === 'item_locked') toast('条目已锁定：请先解锁后再保存');
      else toast((e && e.message) || '保存失败');
      return false;
    }
  }
  function undo() {
    if (!canEdit()) return;
    commitHistoryNow();
    if (cur.hi <= 0) { toast('没有可撤销的操作'); return; }
    const p = snapshotSel();
    cur.hi--;
    clearFigSel();
    cur.article.innerHTML = cur.hist[cur.hi];
    Array.from(cur.article.querySelectorAll('.md-figure.is-sel')).forEach(f => f.classList.remove('is-sel'));
    focusArticle(); restoreSel(p);
    markDirty(); syncTbState();
  }
  function redo() {
    if (!canEdit()) return;
    commitHistoryNow();
    if (cur.hi >= cur.hist.length - 1) { toast('没有可重做的操作'); return; }
    const p = snapshotSel();
    cur.hi++;
    clearFigSel();
    cur.article.innerHTML = cur.hist[cur.hi];
    Array.from(cur.article.querySelectorAll('.md-figure.is-sel')).forEach(f => f.classList.remove('is-sel'));
    focusArticle(); restoreSel(p);
    markDirty(); syncTbState();
  }

  /* ======================================================================
     七、弹窗（离开未保存正文时由 app.js 调用）
     ====================================================================== */
  function unsavedBox(after, actLabel) {
    const it = appState() && appState().item;
    modal(`<h2>正文有未保存的修改</h2>
      <div class="warn-box">你在「正文」里改了内容，还没有保存。保存后会升一个版本（当前 v${esc(String((it && it.version) || 1))}）；放弃则会丢失这些修改。</div>
      <div class="foot"><button class="btn" type="button" data-close>继续编辑</button><button class="btn" id="ubDiscard" type="button">放弃修改</button><button class="btn primary" id="ubSave" type="button">保存${esc(actLabel || '')}</button></div>`);
    const bs = $('#ubSave');
    if (bs) bs.onclick = () => once(bs, async () => { const ok = await save(); if (ok) { closeModal(); if (after) after(); } });
    const bd = $('#ubDiscard');
    if (bd) bd.onclick = () => { discard(); closeModal(); if (after) after(); };
  }

  /* ======================================================================
     八、挂载 / 销毁
     ====================================================================== */
  function mount(barEl, articleEl, ctx) {
    if (!barEl || !articleEl) return null;
    if (cur) destroy();
    const ro = !!(ctx && ctx.readonly);
    barEl.innerHTML = TOOLBAR_HTML;
    // 只属于正文的蓝工具栏：清掉办公模式残留
    barEl.classList.remove('has-office');
    barEl.hidden = false;

    const inst = {
      bar: barEl, article: articleEl, ctx: ctx || {}, item: (ctx && ctx.item) || (appState() && appState().item),
      readonly: ro, dirty: false, saving: false, hist: [], hi: 0, hTimer: 0, lastRange: null,
    };
    cur = inst;
    /* v0.13.5：之前漏挂 .md-edit 类，导致 .md.md-edit:focus{outline:none} 不生效 —— 点正文就出现整圈黑色 focus 框，像整篇被选中成一个整体 */
    articleEl.classList.add('md-edit');
    buildPops();

    const tbMain = barEl.querySelector('#beTbMain');
    const tb = barEl.querySelector('#bodyTb');

    /* ---- 只读态 ---- */
    if (ro) {
      articleEl.setAttribute('contenteditable', 'false');
      articleEl.classList.add('is-ro');
      $$('button, select, input', tbMain).forEach(b => { b.disabled = true; });
      const sv = barEl.querySelector('#beSave'); if (sv) sv.style.display = 'none';
      const sy = barEl.querySelector('#beStyle'); if (sy) sy.disabled = true;
      setState('ro');
    } else {
      articleEl.setAttribute('contenteditable', 'true');
      articleEl.classList.remove('is-ro');
      articleEl.setAttribute('spellcheck', 'false');
      setState('saved');
    }

    /* ---- 引用事件（destroy 时移除） ---- */
    inst.onDocDown = (e) => {
      if (!cur || cur !== inst) return;
      if (e.target.closest && e.target.closest('.bb-dd')) return;
      closePops();
    };
    inst.onKeyDown = (e) => {
      if (!cur || cur !== inst) return;
      const mod = e.ctrlKey || e.metaKey;
      const k = String(e.key || '').toLowerCase();
      if (mod && k === 's') {
        if (!document.querySelector('#modalRoot .modal-mask')) {
          if (cur.readonly) return;
          e.preventDefault(); e.stopPropagation(); save();
        }
        return;
      }
      /* 选中图片时 Esc 取消选中（弹窗输入框里按 Esc 不算：交给弹窗自己关闭；焦点落在弹窗外也能取消） */
      if (k === 'escape' && cur.selFig) {
        const ae0 = document.activeElement;
        if (!ae0 || !/^(input|textarea|select)$/i.test(ae0.tagName)) { clearFigSel(); return; }
      }
      const active = document.activeElement;
      const inEditor = cur.article.contains(active) || cur.article === active;
      if (!inEditor) return;
      if (mod && k === 'z') { e.preventDefault(); e.stopPropagation(); if (e.shiftKey) redo(); else undo(); return; }
      if (mod && k === 'y') { e.preventDefault(); e.stopPropagation(); redo(); return; }
      if (k === 'escape') { if (cur.selFig) { clearFigSel(); return; } closePops(); return; }
      if (!canEdit()) return;
      /* 选中图片对象时：Delete / Backspace 直接删掉这张图（光标已折叠到图片后面，不拦的话只会删到相邻文字） */
      if (cur.selFig && (k === 'delete' || k === 'backspace')) { e.preventDefault(); e.stopPropagation(); deleteFig(); return; }
      if (k === 'enter' && !e.shiftKey) {
        const r = getRange();
        const blk = r ? topBlockOf(r.startContainer) : null;
        const tn = blk ? blk.tagName.toLowerCase() : '';
        if (tn === 'h1' || tn === 'h2' || tn === 'h3' || tn === 'h4' || tn === 'h5' || tn === 'h6' || tn === 'blockquote') {
          e.preventDefault();
          commitHistoryNow();
          try {
            document.execCommand('styleWithCSS', false, false);
            document.execCommand('insertParagraph');
            document.execCommand('formatBlock', false, '<p>');
          } catch (err) { /* ignore */ }
          markDirty(); commitSoon(); syncTbState();
        }
      }
    };
    document.addEventListener('keydown', inst.onKeyDown, true);
    document.addEventListener('mousedown', inst.onDocDown, true);
    /* 点在正文左右留白 / 底部空白（.md-main 的内边距）也能落光标：放到纵向最近那一段的末尾 —— 像 Word 一样点哪都能写 */
    const mainEl = articleEl.closest('.md-main');
    inst.onMainDown = (e) => {
      if (!cur || cur !== inst || cur.readonly || !mainEl || e.target !== mainEl) return;
      if (e.button !== 0) return;
      clearFigSel();
      const blocks = Array.from(articleEl.children);
      let best = null, bestD = Infinity;
      blocks.forEach(b => {
        const r = b.getBoundingClientRect();
        const d = e.clientY < r.top ? r.top - e.clientY : (e.clientY > r.bottom ? e.clientY - r.bottom : 0);
        if (d < bestD) { bestD = d; best = b; }
      });
      e.preventDefault();
      try { articleEl.focus({ preventScroll: true }); } catch (err) { /* ignore */ }
      try {
        const r = document.createRange();
        if (best) { r.selectNodeContents(best); r.collapse(false); } else { r.selectNodeContents(articleEl); r.collapse(false); }
        const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(r);
        cur.lastRange = r.cloneRange(); syncTbState();
      } catch (err) { /* ignore */ }
    };
    if (mainEl) mainEl.addEventListener('mousedown', inst.onMainDown);
    /* 图片选中浮条跟随图片：详情面板滚动 / 窗口缩放时重新定位（滚出视口自动收起） */
    inst.onReposition = () => { if (cur === inst) positionFigBar(); };
    const paneScr = document.getElementById('detailPane');
    if (paneScr) paneScr.addEventListener('scroll', inst.onReposition, { passive: true });
    window.addEventListener('resize', inst.onReposition);

    /* ---- 编辑区事件 ---- */
    inst.onInput = () => {
      if (!cur || cur !== inst) return;
      if (cur.selFig) clearFigSel(); /* 一旦在文字里开始敲键盘，就退出「图片选中」状态 */
      markDirty(); commitSoon();
    };
    articleEl.addEventListener('input', inst.onInput);
    articleEl.addEventListener('paste', e => {
      if (!cur || cur !== inst) return;
      e.preventDefault();
      if (cur.readonly) return;
      const txt = String(((e.clipboardData || window.clipboardData) || {}).getData ? e.clipboardData.getData('text/plain') : '').replace(/\r\n?/g, '\n');
      try { document.execCommand('insertText', false, txt); } catch (err) { /* ignore */ }
      markDirty(); commitSoon();
    });
    articleEl.addEventListener('drop', e => { if (cur === inst && !cur.readonly) e.preventDefault(); });
    articleEl.addEventListener('click', e => {
      if (!cur || cur !== inst || cur.readonly) return;
      const fig = e.target && e.target.closest ? e.target.closest('figure.md-figure') : null;
      const a = e.target && e.target.closest ? e.target.closest('a') : null;
      if (fig) {
        /* 图片 = 可选中对象：普通点击选中这张图（出现 替换图片 / 说明文字 / 删除 浮条）；Ctrl / Cmd + 点击外链图才打开原网页 */
        if (a && (e.ctrlKey || e.metaKey)) { const href = a.getAttribute('href') || ''; if (href && href !== '#') window.open(href, '_blank', 'noopener'); e.preventDefault(); return; }
        e.preventDefault();
        selectFig(fig);
        return;
      }
      if (cur.selFig) clearFigSel();
      if (!a) return;
      e.preventDefault();
      if (e.ctrlKey || e.metaKey) { const href = a.getAttribute('href') || ''; if (href && href !== '#') window.open(href, '_blank', 'noopener'); }
    });
    inst.onSelChange = onSelChange;
    document.addEventListener('selectionchange', onSelChange);

    /* ---- 工具栏事件 ---- */
    if (tbMain) tbMain.addEventListener('mousedown', e => { if (e.target.closest('button')) e.preventDefault(); });
    if (tb) tb.addEventListener('click', e => {
      if (!cur || cur !== inst) return;
      const b = e.target.closest('[data-bcmd]');
      if (b && !cur.readonly) {
        const c = b.dataset.bcmd;
        if (c === 'undo') { undo(); return; }
        if (c === 'redo') { redo(); return; }
        if (c === 'bold') { exec('bold'); return; }
        if (c === 'italic') { exec('italic'); return; }
        if (c === 'underline') { exec('underline'); return; }
        if (c === 'strike') { exec('strikeThrough'); return; }
        if (c === 'align-left') { exec('justifyLeft'); return; }
        if (c === 'align-center') { exec('justifyCenter'); return; }
        if (c === 'align-right') { exec('justifyRight'); return; }
        if (c === 'bullet') { exec('insertUnorderedList'); return; }
        if (c === 'numbered') { exec('insertOrderedList'); return; }
        if (c === 'quote') {
          const r = getRange(); const blk = r ? topBlockOf(r.startContainer) : null;
          setBlock(blk && blk.tagName.toLowerCase() === 'blockquote' ? 'p' : 'blockquote'); return;
        }
        if (c === 'table') { insertTable(); return; }
        if (c === 'image') { const fi = barEl.querySelector('#beFile'); if (fi) { fi.value = ''; fi.click(); } return; }
        if (c === 'hr') { insertHr(); return; }
      }
      const bm = e.target.closest('[data-bm]');
      if (bm) {
        const act = bm.dataset.bm;
        closePops();
        if (act === 'save') { if (!cur.readonly) save(); return; }
        if (act === 'undo') { undo(); return; }
        if (act === 'redo') { redo(); return; }
        if (cur.ctx.onMenu) cur.ctx.onMenu(act);
        return;
      }
      const menuB = e.target.closest('#beMenu');
      if (menuB) { openPop(); return; }
      const saveB = e.target.closest('#beSave');
      if (saveB) { save(); return; }
    });

    const styleSel = barEl.querySelector('#beStyle');
    if (styleSel) styleSel.addEventListener('change', () => {
      if (!cur || cur !== inst || cur.readonly) return;
      const v = styleSel.value || 'p';
      setBlock(v === 'blockquote' ? 'blockquote' : v);
    });
    const colorIn = barEl.querySelector('#beColor');
    if (colorIn) colorIn.addEventListener('change', () => {
      if (!cur || cur !== inst || cur.readonly) return;
      exec('foreColor', colorIn.value);
    });
    const fileIn = barEl.querySelector('#beFile');
    if (fileIn) fileIn.addEventListener('change', () => {
      if (!cur || cur !== inst) return;
      const f = fileIn.files && fileIn.files[0];
      insertImageFile(f);
      fileIn.value = '';
    });
    /* 替换选中的图片（≤ 2 MB，转 data URL 存进正文；外链图的 data-md-raw 作废） */
    const figFileIn = barEl.querySelector('#beFigFile');
    if (figFileIn) figFileIn.addEventListener('change', () => {
      const f = figFileIn.files && figFileIn.files[0];
      figFileIn.value = '';
      if (!f || !cur || cur !== inst || cur.readonly) return;
      if (f.size > 2 * 1024 * 1024) { toast('图片不能超过 2 MB（图片会随正文一起保存）'); return; }
      const rd = new FileReader();
      rd.onload = () => {
        if (!cur || cur !== inst || !cur.selFig || !cur.article.contains(cur.selFig)) return;
        const data = String(rd.result || '');
        if (!/^data:image\/(?:png|jpe?g|gif|webp|bmp|avif);base64,/i.test(data)) { toast('只支持 png / jpg / gif / webp 图片'); return; }
        const im = cur.selFig.querySelector('img'); if (!im) return;
        commitHistoryNow();
        im.setAttribute('src', data);
        cur.selFig.removeAttribute('data-md-raw');
        markDirty(); commitSoon(); positionFigBar();
        toast('已替换图片，保存后写入正文');
      };
      rd.readAsDataURL(f);
    });

    inst.hist = [articleEl.innerHTML];
    inst.hi = 0;
    /* 从暂存草稿恢复（详情因改分类 / 标签等重渲染后）：仍视为「未保存」，状态标脏 */
    if (ctx && ctx.draft && !ro) { inst.dirty = true; setState('dirty'); }
    // 初始光标状态
    return inst;
  }

  function destroy(opts) {
    const inst = cur;
    if (!inst) return;
    try { if (inst.selFig) inst.selFig.classList.remove('is-sel'); } catch (e) { /* ignore */ }
    hideFigBar();
    cur = null;
    if (inst.hTimer) { clearTimeout(inst.hTimer); inst.hTimer = 0; }
    try { document.removeEventListener('keydown', inst.onKeyDown, true); } catch (e) { /* ignore */ }
    try { document.removeEventListener('mousedown', inst.onDocDown, true); } catch (e) { /* ignore */ }
    try { document.removeEventListener('selectionchange', inst.onSelChange); } catch (e) { /* ignore */ }
    try {
      const paneScr = document.getElementById('detailPane');
      if (paneScr && inst.onReposition) paneScr.removeEventListener('scroll', inst.onReposition);
      if (inst.onReposition) window.removeEventListener('resize', inst.onReposition);
      const mainEl = inst.article && inst.article.closest ? inst.article.closest('.md-main') : null;
      if (mainEl && inst.onMainDown) mainEl.removeEventListener('mousedown', inst.onMainDown);
    } catch (e) { /* ignore */ }
    try {
      if (inst.article) {
        inst.article.removeAttribute('contenteditable');
        inst.article.classList.remove('md-edit', 'is-ro');
      }
    } catch (e) { /* ignore */ }
    const st = appState();
    if (inst.dirty && (!opts || opts.stash !== false)) {
      try {
        if (st) st.bodyDraft = {
          itemId: inst.item.id,
          md: editHtmlToMd(inst.article, inst.item.id),
          html: inst.article.innerHTML   /* v0.13.0 修复：重渲染后按 html 原样恢复编辑区（保留光标外的全部排版） */
        };
      } catch (e) { /* ignore */ }
    }
    if (inst.bar) { try { inst.bar.innerHTML = ''; } catch (e) { /* ignore */ } }
  }

  /* 卸载前提醒（未保存的正文修改） */
  window.addEventListener('beforeunload', e => { if (cur && cur.dirty) { e.preventDefault(); e.returnValue = ''; } });

  window.BodyEdit = {
    mount: mount, destroy: destroy,
    isActive: () => !!cur,
    isDirty: () => !!(cur && cur.dirty),
    getMarkdown: getMarkdown,
    markDirty: markDirty, markSaved: markSaved, discard: discard,
    save: save, undo: undo, redo: redo,
    unsavedBox: unsavedBox,
    /* 测试用：Markdown → 编辑态 HTML → Markdown 往返 */
    editHtmlToMd: editHtmlToMd,
    roundTrip: function (md, itemId, blocks) {
      const d = document.createElement('div');
      d.innerHTML = mdToHtml(md, itemId || 'kb_test', blocks || [], { edit: true });
      return editHtmlToMd(d, itemId || 'kb_test');
    }
  };
})();
