/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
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

  /* 编辑区 DOM → Markdown（顶层块逐个还原；办公块 → 占位标记；图片/视频 → Markdown 图/媒体块）
     最后一个空段落写入 <!--gx-tail-->：空段落本身不产生 Markdown，但它是文末块（表格/办公块等）
     之后继续输入的落点，不能随保存丢弃；读模式隐藏该标记，编辑模式由 app.js 还原为 <p><br></p>。 */
  function editHtmlToMd(root, itemId) {
    const out = [];
    let inline = [];
    const lastEl = root.lastElementChild;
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
        /* v0.18.0 彩色文本框：div.gx-box → <!--gx-box #RRGGBB--> + 内部 Markdown（递归复用同一套块序列化） + <!--/gx-box--> */
        if (cls.contains('gx-box')) {
          const bg = boxColorOf(n);
          const inner = editHtmlToMd(n, itemId).trim();
          push('<!--gx-box ' + bg + '-->\n' + inner + '\n<!--/gx-box-->');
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
          if (img) {
            const s0 = imgSrcOf(img, itemId);
            if (!s0) return;
            const a = n.querySelector('a[href]');
            const href = a ? String(a.getAttribute('href') || '').trim() : '';
            const one = '![' + escMd(img.getAttribute('alt') || '') + '](' + s0 + ')';
            const line = /^https?:\/\//i.test(href) ? '[' + one + '](' + href.replace(/[)\s]/g, encodeURIComponent) + ')' : one;
            /* v0.17.0：宽高 / 对齐 / 样式写在图片上一行的 gx-img 注释里（默认外观不写，普通图片输出不变） */
            const gm = figMetaLine(n);
            /* v0.23.0：可见图注（figcaption.fig-cap-live）写在图片下一行 <!--gx-cap 文字--> */
            const capEl = Array.from(n.children || []).find(c => c.tagName === 'FIGCAPTION' && c.classList.contains('fig-cap-live'));
            const capTx = capEl ? String(capEl.textContent || '').replace(/\s+/g, ' ').trim() : '';
            /* v0.17.0：注释行必须紧贴图片上一行（同一块输出，不能隔空行） */
            push((gm ? ('<!--gx-img ' + gm + '-->\n') : '') + line + (capTx ? ('\n<!--gx-cap ' + capTx + '-->') : ''));
            return;
          }
          return;
        }
        if (tag === 'p') {
          if (cls.contains('md-ext-img')) { const raw = n.getAttribute('data-md-raw'); if (raw) push(raw); return; }
          const inner = inlineToMd(n, itemId);
          if (!inner.replace(/<br\s*\/?>/gi, '').trim() && !n.querySelector('img')) {
            if (n === lastEl) push('<!--gx-tail-->');
            return;
          }
          const al = alignOf(n);
          push(al ? '<p align="' + al + '">' + inner + '</p>' : safePara(inner));
          return;
        }
        if (/^h[1-6]$/.test(tag)) {
          /* v0.51：支持 H5 / H6（阅读区右键标题 H1–H6 可无损往返）；H1 仍按 H2 输出，兼容旧正文 */
          const lvl = Math.max(2, Math.min(6, Number(tag.charAt(1)) || 2));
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
            /* v0.51：任务列表 li.md-task → - [ ] / - [x]（方框 .md-task-box 只是渲染标记，不进 Markdown） */
            if (li.classList && li.classList.contains('md-task')) {
              const on = li.classList.contains('is-done') || /☑/.test((li.querySelector('.md-task-box') || {}).textContent || '');
              const clone = li.cloneNode(true);
              const bx = clone.querySelector('.md-task-box'); if (bx) bx.remove();
              const tt = inlineToMd(clone, itemId).replace(/<br>/g, ' ').trim();
              if (tt) lines.push('- [' + (on ? 'x' : ' ') + '] ' + tt);
              return;
            }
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
        /* v0.14.0 代码区（Code Block）：只序列化正文 <code> 的纯文本为围栏代码块（三个反引号 + language），
           标题栏（标签 / 复制按钮）是编辑器 chrome，不进入 Markdown；正文含 ``` 时外层改用四个反引号 */
        if (cls.contains('code-block')) {
          const codeEl = n.querySelector('.code-block__body code') || n.querySelector('.code-block__body') || n.querySelector('code') || n.querySelector('pre');
          const lg = codeNormLang(n.getAttribute('data-language') || '');
          const txt = String(codeEl ? (codeEl.textContent || '') : '').replace(/\u200B/g, '').replace(/\r\n?/g, '\n');
          const fence = txt.indexOf('```') >= 0 ? '````' : '```';
          push(fence + (lg && lg !== 'plaintext' ? lg : '') + '\n' + txt + '\n' + fence);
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
        <button class="tb-btn txt" type="button" data-bcmd="hl" title="高亮所选文字（黄色底色，保存为 Markdown 里的 mark 标签；Ctrl+Shift+H）">高亮</button>
        <button class="tb-btn txt" type="button" data-bcmd="clearformat" title="清除所选文字的格式（加粗 / 斜体 / 下划线 / 删除线 / 高亮 / 颜色）">清格式</button>
        <button class="tb-btn txt" type="button" data-bcmd="formatbrush" title="格式刷：把光标放到带格式的文字上（或选中它）→ 点格式刷 → 再选中要套用格式的文字；Esc 取消">格式刷</button>
        <span class="tb-sep"></span>
        <button class="tb-btn" type="button" data-bcmd="align-left" title="左对齐">${ALIGN_IC('<path d="M2.5 4h11M2.5 8h7.5M2.5 12h11"/>')}</button>
        <button class="tb-btn" type="button" data-bcmd="align-center" title="居中">${ALIGN_IC('<path d="M2.5 4h11M4.25 8h7.5M2.5 12h11"/>')}</button>
        <button class="tb-btn" type="button" data-bcmd="align-right" title="右对齐">${ALIGN_IC('<path d="M2.5 4h11M6 8h7.5M2.5 12h11"/>')}</button>
        <span class="tb-sep"></span>
        <button class="tb-btn txt" type="button" data-bcmd="bullet" title="项目符号列表">• 列表</button>
        <button class="tb-btn txt" type="button" data-bcmd="numbered" title="编号列表">1. 编号</button>
        <button class="tb-btn txt" type="button" data-bcmd="quote" title="引用">❝ 引用</button>
        <span class="tb-sep"></span>
        <div class="bb-dd be-ins-dd" id="beAddDd">
          <button class="tb-btn txt" type="button" id="beAddBtn" aria-haspopup="dialog" aria-expanded="false" title="插入内容：表格 / 数据表 / 导图 / 画板 / 图片等（也可在空段落输入 /）">＋ 插入<svg class="ic car"><use href="#i-chevron-down"></use></svg></button>
        </div>
        <button class="tb-btn txt be-qa" type="button" id="beQaExtract" title="提取问答：打开「提取问答」插件窗口，把问答及其生成的文件（MD / HTML / PDF / TXT / JSON / BAT 等）归档进归墟；启动时主界面不隐藏，关闭插件窗口后自动刷新列表与当前正文"><span class="be-qa-dot" aria-hidden="true"></span>提取问答</button>
        <!-- 2026-12-29：显示/隐藏批注开关（批注默认不显示；点击由 reading-annotations.js 统一接管并记到 localStorage） -->
        <button class="tb-btn txt be-annot" type="button" id="beAnnotToggle" data-ann-toggle aria-pressed="false" title="显示批注（显示右侧批注栏与文中高亮；开启后可在正文 / 总结中划词写批注）"><svg class="ic" aria-hidden="true"><use href="#i-eye-off"></use></svg><span class="ann-tg-tx">显示批注</span></button>
      </div>
      <div class="body-tb-right" id="beTbRight">
        <span class="bb-state" id="beState" role="status" aria-live="polite" aria-atomic="true">已保存</span>
        <button class="bb-btn primary" id="beSave" type="button" title="保存正文（Ctrl+S）">保存</button>
        <span class="tb-sep"></span>
        <div class="bb-dd" id="beMenuDd">
          <button class="bb-btn" id="beMenu" type="button" aria-haspopup="true" aria-expanded="false">菜单<svg class="ic car"><use href="#i-chevron-down"></use></svg></button>
          <div class="bb-pop" id="beMenuPop" role="menu" hidden></div>
        </div>
      </div>
      <div class="bb-pop code-pop" id="beCodePop" role="menu" aria-label="代码区" hidden></div>
      <input type="file" id="beFile" accept="image/png,image/jpeg,image/gif,image/webp" hidden>
      <input type="file" id="beFigFile" accept="image/png,image/jpeg,image/gif,image/webp" hidden>
    </div>`;

  /* v0.35.0：正文工具栏「提取问答」（按钮在「＋ 插入」后面）
     - 点一下 = 先保存未保存的正文 → POST /api/v1/skills/qa_extract/launch 打开归墟功能插件 plugins/qa-extract；
     - v0.40.0：启动时不再隐藏归墟主界面 —— 主窗口留在原地可以继续用；页面在后台轮询 launch-status，
       插件窗口关闭（提取完成）后派发 gx:qa-extract-done，app.js 收到后刷新列表与当前条目。 */
  let qaStarting = false;
  let qaPollTimer = 0;
  function qaEmitDone(detail) {
    try { window.dispatchEvent(new CustomEvent('gx:qa-extract-done', { detail: detail || {} })); } catch (e) { /* ignore */ }
  }
  function qaPollPlugin(pid) {
    if (qaPollTimer) clearInterval(qaPollTimer);
    const t0 = Date.now();
    const tick = async () => {
      if (Date.now() - t0 > 6 * 3600 * 1000) { clearInterval(qaPollTimer); qaPollTimer = 0; return; }
      let st = null;
      try { st = await api('/skills/qa_extract/launch-status', { timeout: 5000 }); } catch (e) { return; }
      if (!st || !st.ok) return;
      const stPid = Number(st.pid) || 0;
      const done = (st.running === false && (!stPid || stPid === Number(pid)))
        || (st.running === true && stPid && stPid !== Number(pid));
      if (!done) return;
      clearInterval(qaPollTimer); qaPollTimer = 0;
      qaEmitDone({ pid: pid, via: 'browser' });
    };
    qaPollTimer = setInterval(tick, 1500);
    tick();
  }
  async function qaExtractStart() {
    if (qaStarting) return;
    qaStarting = true;
    try {
      /* 有未保存的正文 / 办公块修改先保存：插件读取与回填都以库里的内容为准，避免草稿丢失 */
      const inlineDirty = !!(cur && window.OfficeInline && typeof OfficeInline.hasDirty === 'function' && OfficeInline.hasDirty(cur.item.id));
      if (cur && (cur.dirty || inlineDirty)) {
        const saved = await save();
        if (!saved) { toast('正文还没保存成功，先处理保存提示再打开「提取问答」'); return; }
      }
      let r = null;
      try {
        r = await api('/skills/qa_extract/launch', { method: 'POST', body: '{}', timeout: 30000 });
      } catch (e) {
        toast((e && e.message) || '启动「提取问答」插件失败');
        return;
      }
      if (!r || !r.ok) { toast((r && r.message) || '启动「提取问答」插件失败'); return; }
      /* v0.40.0：只打开插件窗口，不隐藏主界面（不再调用桌面端的隐藏接口）；
         插件窗口关闭后由轮询派发 gx:qa-extract-done 刷新列表与当前条目。 */
      toast(r.reused ? ((r.message || '「提取问答」窗口已经打开') + '（主界面不会隐藏）')
                     : '「提取问答」已打开（主界面不会隐藏）；关闭插件窗口后这里会自动刷新');
      qaPollPlugin(r.pid);
    } finally {
      qaStarting = false;
    }
  }

  /* ======================================================================
     三、光标 / 撤销重做辅助
     ====================================================================== */
  function getRange() {
    if (!cur) return null;
    const sel = window.getSelection();
    if (!sel || !sel.rangeCount) return null;
    const r = sel.getRangeAt(0);
    if (!cur.article.contains(r.commonAncestorContainer)) return null;
    const rc = r.commonAncestorContainer.nodeType === 1 ? r.commonAncestorContainer : r.commonAncestorContainer.parentElement;
    if (rc && rc.closest && rc.closest('.of-inline')) return null;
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
      /* v0.14.0：代码区复制按钮的「已复制」对勾反馈也不进入历史 / 草稿快照 */
      const copied = Array.from(cur.article.querySelectorAll('.code-block__copy.is-copied'));
      copied.forEach(b => b.classList.remove('is-copied'));
      html = window.OfficeInline ? OfficeInline.historyHtml(cur.article) : cur.article.innerHTML;
      copied.forEach(b => b.classList.add('is-copied'));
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
    const cp = cur.bar.querySelector('#beCodePop'); if (cp) cp.hidden = true;
    const cbtn = cur.bar.querySelector('#beCodeBtn'); if (cbtn) cbtn.setAttribute('aria-expanded', 'false');
  }
  /* v0.20.0：「＋ 插入」与空段落输入 "/" 共用语雀式搜索插入中心 */
  function toggleAddPop() {
    if (!cur || cur.readonly) return;
    const btn = cur.bar.querySelector('#beAddBtn');
    if (!btn) return;
    if (slashOpen && !insFromSlash) { closeSlash(); return; }
    closePops();
    closeSlash();
    restoreLastRange();
    openSlash(btn, false);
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
        '<button class="bb-menu-item" type="button" data-bm="find"><span>页内查找</span><kbd>Ctrl+F</kbd></button>' +
        '<button class="bb-menu-item" type="button" data-bm="keys"><span>快捷键</span><kbd>?</kbd></button>' +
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

  function insertTable(rows, cols) {
    if (!canEdit()) return;
    if (!getRange()) { toast('请先把光标放到正文里再插入表格'); return; }
    rows = Math.max(1, Math.min(INS_GRID_MAX, Math.round(Number(rows) || 3)));
    cols = Math.max(1, Math.min(INS_GRID_MAX, Math.round(Number(cols) || 3)));
    const cell = '<td><br></td>';
    const head = [];
    for (let c = 1; c <= cols; c++) head.push('<th>列 ' + c + '</th>');
    const bodyRows = [];
    for (let r = 1; r < rows; r++) {
      let tr = '';
      for (let c = 0; c < cols; c++) tr += cell;
      bodyRows.push('<tr>' + tr + '</tr>');
    }
    const html = '<table><thead><tr>' + head.join('') + '</tr></thead>' +
      (bodyRows.length ? '<tbody>' + bodyRows.join('') + '</tbody>' : '') + '</table><p><br></p>';
    insertHtmlAtCaret(html, true);
    toast('已插入 ' + rows + '×' + cols + ' 表格：直接点单元格改字');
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
  /* v0.16.0：粘贴 / 拖入的图片文件识别（MIME 或常见后缀；真正是否受支持仍由 insertImageFile 的 data URL 校验兜底） */
  function isImageFile(f) {
    if (!f) return false;
    if (/^image\//i.test(f.type || '')) return true;
    return /\.(png|jpe?g|gif|webp|bmp|avif)$/i.test(f.name || '');
  }
  /* v0.17.0：图片大小上限放宽到 100 MB（用户要求；仍转 data URL 随正文保存） */
  const MAX_IMG_BYTES = 100 * 1024 * 1024;
  function insertImageFile(file) {
    if (!canEdit() || !file) return;
    if (file.size > MAX_IMG_BYTES) { toast('图片不能超过 100 MB（图片会随正文一起保存）'); return; }
    const rd = new FileReader();
    rd.onload = () => {
      if (!cur) return;
      const data = String(rd.result || '');
      if (!/^data:image\/(?:png|jpe?g|gif|webp|bmp|avif);base64,/i.test(data)) { toast('只支持 png / jpg / gif / webp 图片'); return; }
      restoreLastRange();
      const html = '<figure class="md-media md-figure" contenteditable="false"><img src="' + data + '" alt="图片" loading="lazy" decoding="async"></figure><p><br></p>';
      insertHtmlAtCaret(html, true);
      rememberInsert('image');
      toast('已插入图片，保存后随正文一起写入');
    };
    rd.readAsDataURL(file);
  }

  /* ======================================================================
     五之零、v0.16.0 文字格式三件套：高亮（mark）/ 清除格式 / 格式刷
     —— 只处理 Markdown 能保真往返的行内格式（加粗/斜体/下划线/删除线/高亮/文字颜色）；
        字号/字体族/复杂背景色序列化会丢，不做假按钮；图片缩放拖动同样不做
     ====================================================================== */
  function inlineHost(node) {
    if (!cur || !node) return null;
    const el = node.nodeType === 3 ? node.parentElement : (node.nodeType === 1 ? node : null);
    if (!el || !cur.article.contains(el)) return null;
    return el;
  }
  function closestInside(node, sel) {
    let el = inlineHost(node);
    while (el && el !== cur.article) {
      try { if (el.matches && el.matches(sel)) return el; } catch (e) { /* ignore */ }
      el = el.parentElement;
    }
    return null;
  }
  function blockOfRange(r) {
    if (!r) return null;
    const a = topBlockOf(r.startContainer), b = topBlockOf(r.endContainer);
    return (a && a === b && cur && cur.article.contains(a)) ? a : null;
  }
  function unwrapInlineEl(el) {
    const p = el && el.parentNode;
    if (!p) return;
    while (el.firstChild) p.insertBefore(el.firstChild, el);
    p.removeChild(el);
    try { if (p.normalize) p.normalize(); } catch (e) { /* ignore */ }
  }
  function selectNodes(first, last) {
    if (!cur || !first || !last) return;
    try {
      const r2 = document.createRange();
      r2.setStartBefore(first); r2.setEndAfter(last);
      const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(r2);
      cur.lastRange = r2.cloneRange();
    } catch (e) { /* ignore */ }
  }

  /* 高亮：选中文字 -> 包 mark；选区已在高亮内 -> 拆掉 mark（只允许同一段落内，避免跨块包成非法嵌套） */
  function toggleHighlight() {
    if (!canEdit()) return;
    const r = getRange();
    if (!r) { toast('请先把光标放到正文里'); return; }
    if (r.collapsed) { toast('请先选中要设置高亮的文字'); return; }
    if (!blockOfRange(r)) { toast('请在同一段内选择文字后再设置高亮'); return; }
    const mkS = closestInside(r.startContainer, 'mark');
    const mkE = closestInside(r.endContainer, 'mark');
    if (mkS && mkS === mkE) {
      commitHistoryNow();
      unwrapInlineEl(mkS);
      markDirty(); commitSoon(); syncTbState();
      return;
    }
    /* 选区正好落在整段高亮的「外沿」（点完高亮后编辑器把选区设成 startBefore(mark)..endAfter(mark)）：
       再点一次 / 再按一次 Ctrl+Shift+H = 取消高亮，避免 <mark><mark> 套娃 */
    let wholeMk = null;
    if (!mkS && !mkE) {
      const hits = Array.from(cur.article.querySelectorAll('mark')).filter(m => { try { return r.intersectsNode(m); } catch (e) { return false; } });
      if (hits.length === 1) {
        const m = hits[0];
        try {
          const rm = document.createRange(); rm.selectNode(m);
          const covers = r.compareBoundaryPoints(Range.START_TO_START, rm) <= 0 && r.compareBoundaryPoints(Range.END_TO_END, rm) >= 0;
          if (covers && r.toString() === String(m.textContent || '')) wholeMk = m;
        } catch (e) { /* ignore */ }
      }
    }
    if (wholeMk) {
      commitHistoryNow();
      const kFirst = wholeMk.firstChild, kLast = wholeMk.lastChild;
      unwrapInlineEl(wholeMk);
      if (kFirst && kLast && kFirst.parentNode) selectNodes(kFirst, kLast);
      markDirty(); commitSoon(); syncTbState();
      return;
    }
    if (mkS || mkE) { toast('选区跨了高亮边界：请把要设置高亮的文字选完整'); return; }
    commitHistoryNow();
    try {
      const frag = r.extractContents();
      const mk = document.createElement('mark');
      mk.appendChild(frag);
      r.insertNode(mk);
      selectNodes(mk, mk);
    } catch (e) { toast('设置高亮失败：请缩小选区后重试'); return; }
    markDirty(); commitSoon(); syncTbState();
  }

  /* 清除格式：去掉选区里的行内格式标签（链接 / 行内代码属于语义，保留） */
  const FMT_UNWRAP_SEL = 'b,strong,i,em,u,ins,s,strike,del,mark,sub,sup,span,font';
  function clearFormat() {
    if (!canEdit()) return;
    const r = getRange();
    if (!r) { toast('请先把光标放到正文里'); return; }
    if (r.collapsed) { toast('请先选中要清除格式的文字'); return; }
    if (!blockOfRange(r)) { toast('请在同一段内选择文字后再清除格式'); return; }
    commitHistoryNow();
    try {
      const frag = r.extractContents();
      const box = document.createElement('span');
      box.appendChild(frag);
      Array.from(box.querySelectorAll(FMT_UNWRAP_SEL)).forEach(el => unwrapInlineEl(el));
      if (!box.firstChild) { toast('所选内容没有可清除的格式'); return; }
      const first = box.firstChild, last = box.lastChild;
      r.insertNode(box);
      const parent = box.parentNode;
      while (box.firstChild) parent.insertBefore(box.firstChild, box);
      parent.removeChild(box);
      if (parent.normalize) parent.normalize();
      /* 选区边界正好落在格式标签里（extractContents 不会把外层标签带进片段）时，再拆掉起点祖先格式 */
      const r2 = getRange();
      if (r2) {
        let el = closestInside(r2.startContainer, FMT_UNWRAP_SEL);
        while (el && cur.article.contains(el)) {
          const up = el.parentElement;
          unwrapInlineEl(el);
          /* 只继续拆「仍是行内格式标签」的父级；p / 正文容器绝不能被当成格式标签拆掉 */
          el = up ? closestInside(up, FMT_UNWRAP_SEL) : null;
        }
      }
      selectNodes(first, last);
    } catch (e) { toast('清除格式失败：请缩小选区后重试'); return; }
    markDirty(); commitSoon(); syncTbState();
    toast('已清除所选文字的格式');
  }

  /* 格式刷：先取光标/选区处的格式 -> 再选中目标文字套用（与高亮一样限定单段） */
  function captureFormatAt(r) {
    const fmt = { bold: false, italic: false, underline: false, strike: false, mark: false, color: '' };
    if (!cur || !r) return fmt;
    const blk = topBlockOf(r.startContainer);
    if (!blk || !cur.article.contains(blk)) return fmt;
    let el = r.startContainer.nodeType === 3 ? r.startContainer.parentElement : r.startContainer;
    while (el && el !== blk && el !== cur.article) {
      const tn = el.tagName ? el.tagName.toLowerCase() : '';
      if (tn === 'b' || tn === 'strong') fmt.bold = true;
      else if (tn === 'i' || tn === 'em') fmt.italic = true;
      else if (tn === 'u' || tn === 'ins') fmt.underline = true;
      else if (tn === 's' || tn === 'strike' || tn === 'del') fmt.strike = true;
      else if (tn === 'mark') fmt.mark = true;
      else if (tn === 'span' || tn === 'font') {
        const st = el.style || {};
        const c = colorHex(tn === 'font' ? el.getAttribute('color') : st.color);
        if (c) fmt.color = c;
        const deco = String(st.textDecorationLine || st.textDecoration || '').toLowerCase();
        if (deco.indexOf('underline') >= 0) fmt.underline = true;
        if (deco.indexOf('line-through') >= 0) fmt.strike = true;
        const fw = String(st.fontWeight || '');
        if (fw === 'bold' || fw === 'bolder' || Number(fw) >= 600) fmt.bold = true;
        if (st.fontStyle === 'italic' || st.fontStyle === 'oblique') fmt.italic = true;
      }
      el = el.parentElement;
    }
    return fmt;
  }
  function formatHasAny(f) { return !!(f && (f.bold || f.italic || f.underline || f.strike || f.mark || f.color)); }
  function cancelFormatBrush(msg) {
    if (cur && cur.fmtBrush) { cur.fmtBrush = null; syncTbState(); if (msg) toast(msg); }
  }
  function startFormatBrush() {
    if (!canEdit()) return;
    if (cur.fmtBrush) { cancelFormatBrush('已取消格式刷'); return; }
    const r = getRange();
    if (!r) { toast('请先把光标放到带格式的文字上（或选中它），再点格式刷'); return; }
    const f = captureFormatAt(r);
    if (!formatHasAny(f)) { toast('光标所在的文字没有任何格式可复制：请放到加粗 / 斜体 / 颜色 / 高亮等文字上'); return; }
    cur.fmtBrush = f;
    syncTbState();
    toast('格式刷已开启：请选中要套用格式的文字（Esc 取消）');
  }
  function applyFormatBrush(r) {
    if (!canEdit() || !cur.fmtBrush || !r || r.collapsed) return false;
    const f = cur.fmtBrush;
    if (!blockOfRange(r)) { toast('请在同一段内选择要套用格式的文字'); return false; }
    commitHistoryNow();
    try {
      const frag = r.extractContents();
      const text = String(frag.textContent || '');
      if (!text) { cancelFormatBrush(); return false; }
      /* 覆盖式套用：把选区内容摊平为纯文本，再按捕获的格式重新包裹 */
      let node = document.createTextNode(text);
      const wrapEl = (tag) => { const el = document.createElement(tag); el.appendChild(node); node = el; };
      if (f.bold) wrapEl('strong');
      if (f.italic) wrapEl('em');
      if (f.mark) wrapEl('mark');
      if (f.underline) wrapEl('u');
      if (f.strike) wrapEl('s');
      if (f.color) { const sp = document.createElement('span'); sp.style.color = f.color; sp.appendChild(node); node = sp; }
      r.insertNode(node);
      selectNodes(node, node);
    } catch (e) { toast('套用格式失败：请缩小选区后重试'); return false; }
    cur.fmtBrush = null;
    markDirty(); commitSoon(); syncTbState();
    toast('已套用格式（格式刷已关闭）');
    return true;
  }

  /* ======================================================================
     五之零二、v0.20.0 插入中心（语雀风）：空段落输入 "/" 或点「＋ 插入」唤起，
     支持分组、搜索、最近使用、表格行列网格，以及数据表 / 思维导图 / 画板原位直插。
     ====================================================================== */
  const INS_RECENT_KEY = 'gx.insertRecent.v1';
  const INS_RECENT_MAX = 5;
  const INS_GRID_MAX = 8;
  const INSERT_ITEMS = [
    { key: 'image', group: '基础', title: '图片', desc: '插入本机图片（≤ 100 MB），随正文保存', icon: 'image', hint: '/image', keywords: '图片 照片 image photo img' },
    { key: 'table', group: '基础', title: '表格', desc: '选择行列，像文档一样填写', icon: 'table', hint: '/table', keywords: '表格 网格 行列 table grid', hasGrid: true },
    { key: 'hr', group: '基础', title: '分隔线', desc: '一条轻量分隔线', icon: 'hr', hint: '/hr', keywords: '分割线 分隔线 横线 hr line' },
    { key: 'code', group: '内容块', title: '代码块', desc: '带语言标签与复制的代码区', icon: 'code', hint: '/code', keywords: '代码块 代码区 代码 code' },
    { key: 'code-options', group: '内容块', title: '代码区选项', desc: '包裹所选文字、选语言、取消代码区', icon: 'code', hint: '/code-wrap', keywords: '代码区 选区 语言 高亮 插入 取消 包裹 文字保留 code wrap language' },
    { key: 'box', group: '内容块', title: '彩色文本框', desc: '用底色强调一段内容', icon: 'box', hint: '/box', keywords: '文本框 彩色文本框 强调框 底色 添加 插入 删除 样式 文字保留 box' },
    { key: 'datatable', group: '数据表', title: '数据表', desc: '字段、筛选、排序，直接在正文里编辑', icon: 'db', hint: '/db', keywords: '数据表 多维表 数据库 datatable database table', officeKind: 'table', officeTitle: '数据表' },
    { key: 'mind', group: '画板类', title: '思维导图', desc: '中心主题与分支，原位展开思路', icon: 'mind', hint: '/mind', keywords: '思维导图 脑图 导图 mind map mindmap', officeKind: 'mind', officeTitle: '思维导图' },
    { key: 'board', group: '画板类', title: '画板', desc: '自由绘制图形、连线与便签', icon: 'board', hint: '/board', keywords: '画板 白板 流程图 架构图 board drawio', officeKind: 'board', officeTitle: '画板' },
    { key: 'h2', group: '排版', title: '标题', desc: '将当前段落变成大标题', icon: 'h', hint: '/h2', keywords: '标题 heading h2', format: true },
    { key: 'quote', group: '排版', title: '引用', desc: '将当前段落变成引用', icon: 'quote', hint: '/quote', keywords: '引用 quote', format: true },
    { key: 'bullet', group: '排版', title: '项目符号', desc: '插入项目符号列表', icon: 'bullet', hint: '/ul', keywords: '列表 项目符号 无序 bullet ul', format: true },
    { key: 'numbered', group: '排版', title: '编号列表', desc: '插入编号列表', icon: 'num', hint: '/ol', keywords: '列表 编号 有序 numbered ol', format: true }
  ];
  const INSERT_BY_KEY = {};
  INSERT_ITEMS.forEach(it => { INSERT_BY_KEY[it.key] = it; });
  const INSERT_SVG = {
    image: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><circle cx="8.5" cy="9" r="1.5"/><path d="m21 15-4.5-4.5L7 20"/>',
    table: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M3 14h18M9 4v16M15 4v16"/>',
    hr: '<path d="M3 12h18"/><path d="M5 7h14M5 17h14" opacity=".35"/>',
    code: '<path d="m8 6-5 6 5 6M16 6l5 6-5 6M14 4l-4 16"/>',
    box: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M7 9h10M7 13h7"/>',
    db: '<ellipse cx="12" cy="5.5" rx="8" ry="3"/><path d="M4 5.5v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6M4 11.5v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/>',
    mind: '<circle cx="12" cy="12" r="3"/><path d="M12 9V5M15 12h4M10.2 14.2l-3 3M10.2 9.8l-3-3M15 8.5l2.5-2.5M15 15.5l2.5 2.5"/><circle cx="12" cy="4" r="1.3"/><circle cx="20" cy="12" r="1.3"/><circle cx="7" cy="17" r="1.3"/><circle cx="7" cy="7" r="1.3"/><circle cx="18" cy="6" r="1.3"/><circle cx="18" cy="18" r="1.3"/>',
    board: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/><path d="M10 7h4a2 2 0 0 1 2 2v5M7 10v4a2 2 0 0 0 2 2h5"/>',
    h: '<path d="M5 4v16M19 4v16M5 12h14"/>',
    quote: '<path d="M10 8H6a2 2 0 0 0-2 2v2a2 2 0 0 0 2 2h2v1a3 3 0 0 1-3 3M20 8h-4a2 2 0 0 0-2 2v2a2 2 0 0 0 2 2h2v1a3 3 0 0 1-3 3"/>',
    bullet: '<circle cx="5" cy="7" r="1"/><circle cx="5" cy="12" r="1"/><circle cx="5" cy="17" r="1"/><path d="M10 7h10M10 12h10M10 17h10"/>',
    num: '<path d="M4 5l1.5-1v4M3.5 8h3M3.5 12.5c.6-1 3-1.1 3 .5 0 1-2 1.8-3 3h3.2M3.6 17h2a1.3 1.3 0 0 1 0 2.6h-1 1.2a1.2 1.2 0 0 1 0 2.4H3.5M12 7h9M12 12h9M12 18h9"/>'
  };
  function insIcon(it) {
    return '<span class="bi-ico bi-ico-' + esc(it.icon) + '" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">' + (INSERT_SVG[it.icon] || '') + '</svg></span>';
  }

  let slashEl = null;
  let insGridEl = null;
  let slashOpen = false;
  let insFromSlash = false;
  let insQuery = '';
  let insVisible = [];
  let insActive = '';
  let insGridMode = false;
  let insGridR = 3;
  let insGridC = 3;
  let insRecent = [];
  let insLastAnchor = null;
  let insHideTimer = 0;

  /* v0.20.2 下拉结构：把「代码区选项」「彩色文本框」的嵌套悬浮子菜单摊平为列表内联选项
     （操作行 + 右侧说明，代码语言 / 文本框底色做成胶囊与色块行），选中即执行，不再弹二级浮层。 */
  const INS_BOX_COLOR_KEY = 'gx.insBoxColor.v1';
  let insBoxColor = (function () {
    try {
      const c = String(localStorage.getItem(INS_BOX_COLOR_KEY) || '').toUpperCase();
      if (/^#[0-9A-F]{6}$/.test(c)) return c;
    } catch (e) { /* 存储不可用时回退默认色 */ }
    return '#EAF6E3';
  })();
  function insAnchorRange() {
    const r = getRange();
    if (r && cur && cur.article.contains(r.commonAncestorContainer)) return r;
    try {
      if (insLastAnchor && cur && cur.article.contains(insLastAnchor.startContainer) && cur.article.contains(insLastAnchor.endContainer)) return insLastAnchor;
    } catch (e) { /* ignore */ }
    return null;
  }
  function insTopBlocksInRange(r) {
    if (!cur || !r) return [];
    const sb = topBlockOf(r.startContainer), eb = topBlockOf(r.endContainer);
    if (!sb || !eb) return [];
    const blocks = Array.from(cur.article.children);
    let si = blocks.indexOf(sb), ei = blocks.indexOf(eb);
    if (si < 0 || ei < 0) return [];
    if (ei < si) { const t = si; si = ei; ei = t; }
    return blocks.slice(si, ei + 1);
  }
  function insCodeState() {
    const st = { wrap: false, insert: false, unwrap: false, lang: lastCodeLang, inCode: false };
    if (!cur) return st;
    st.insert = canEdit();
    const r = insAnchorRange();
    if (!r) return st;
    const cb = cbBlockOf(r.startContainer);
    st.inCode = !!cb;
    st.wrap = canEdit() && !r.collapsed && !!topBlockOf(r.startContainer) && !!topBlockOf(r.endContainer);
    st.unwrap = canEdit() && (!!cb || cbBlocksInRange(r).length > 0);
    st.lang = cb ? cbLang(cb.getAttribute('data-language') || 'plaintext') : lastCodeLang;
    return st;
  }
  function insBoxState() {
    const st = { wrap: false, insert: false, unwrap: false, inBox: false, color: insBoxColor };
    if (!cur) return st;
    st.insert = canEdit();
    const r = insAnchorRange();
    if (!r) return st;
    const span = insTopBlocksInRange(r);
    const boxes = span.filter(function (b) { return b.classList && b.classList.contains('gx-box'); });
    st.inBox = boxes.length > 0;
    st.unwrap = canEdit() && st.inBox;
    st.wrap = canEdit() && !r.collapsed && span.length > 0 && !st.inBox;
    if (boxes.length === 1) st.color = boxColorOf(boxes[0]);
    return st;
  }
  function insOptRow(act, label, hint, ok) {
    return '<button class="bi-opt" type="button" data-bi-act="' + act + '"' + (ok ? '' : ' disabled aria-disabled="true"') +
      '><span class="bi-opt-t">' + label + '</span><span class="bi-opt-h">' + hint + '</span></button>';
  }
  function insCodeOptsHtml() {
    const st = insCodeState();
    return insOptRow('code-wrap', '包裹选区为代码区', st.wrap ? '选中文字即可' : '先选中文字', st.wrap) +
      insOptRow('code-insert', '插入代码区', '在光标处插入', st.insert) +
      insOptRow('code-unwrap', '取消代码区', st.unwrap ? '文字保留' : '光标在代码区内', st.unwrap) +
      '<div class="bi-pal bi-pal-col"><span class="bi-pal-head"><span class="bi-pal-lb">代码语言</span><span class="bi-pal-sub">当前代码区 / 下一个</span></span>' +
      '<span class="bi-langs" role="group" aria-label="代码语言">' +
      CODE_LANGS.map(function (p) {
        return '<button class="bi-lang' + (st.lang === p[0] ? ' on' : '') + '" type="button" data-ins-lang="' + p[0] + '" aria-pressed="' + (st.lang === p[0]) + '">' + p[1] + '</button>';
      }).join('') + '</span></div>';
  }
  function insBoxOptsHtml() {
    const st = insBoxState();
    return insOptRow('box-wrap', '添加彩色文本框样式', '先选中文字', st.wrap) +
      insOptRow('box-insert', '插入彩色文本框样式', '在光标处插入', st.insert) +
      insOptRow('box-unwrap', '删除彩色文本框样式', '文字保留去效果', st.unwrap) +
      '<div class="bi-pal"><span class="bi-pal-lb">文本框底色</span><span class="bi-sws" role="group" aria-label="文本框底色">' +
      BOX_COLORS.map(function (c) {
        const on = String(st.color || '').toUpperCase() === c[0];
        return '<button class="bi-sw' + (on ? ' on' : '') + '" type="button" data-ins-box-c="' + c[0] + '" style="background:' + c[0] + '" title="' + c[1] + ' ' + c[0] + '" aria-label="' + c[1] + '" aria-pressed="' + on + '"></button>';
      }).join('') +
      '<label class="bi-sw-cus" title="自定义文本框底色"><input type="color" id="beInsBoxColor" value="' + String(st.color || '#EAF6E3').toLowerCase() + '" aria-label="自定义文本框底色"></label>' +
      '</span></div>';
  }
  function insOptsFor(it) {
    if (!it) return '';
    if (it.key === 'code-options') return '<div class="bi-opts" data-opts="code" role="group" aria-label="代码区选项">' + insCodeOptsHtml() + '</div>';
    if (it.key === 'box') return '<div class="bi-opts" data-opts="box" role="group" aria-label="彩色文本框样式">' + insBoxOptsHtml() + '</div>';
    return '';
  }
  function paintInsOpts() {
    if (!slashEl) return;
    const c = slashEl.querySelector('[data-opts="code"]'); if (c) c.innerHTML = insCodeOptsHtml();
    const b = slashEl.querySelector('[data-opts="box"]'); if (b) b.innerHTML = insBoxOptsHtml();
  }
  /* 内联语言胶囊：面板打开时焦点在搜索框里，按打开面板时记下的锚点选区判断当前代码区 */
  function insSetLang(lang) {
    const lg = cbLang(lang);
    lastCodeLang = lg;
    const r = insAnchorRange();
    const blk = r ? cbBlockOf(r.startContainer) : null;
    if (!blk) { toast('已选择语言：' + cbLabel(lg) + '（将用于下一个新代码区）'); return true; }
    if (!canEdit()) return false;
    commitHistoryNow();
    blk.setAttribute('data-language', lg);
    blk.removeAttribute('data-label');
    cbSync(blk);
    markDirty(); commitHistoryNow(); syncTbState(); cbUpdateMenuIfOpen();
    toast('代码区语言已切换为 ' + cbLabel(lg));
    return true;
  }
  function setInsBoxColor(hex, quiet) {
    const raw = String(hex || '').trim();
    if (!/^#[0-9a-fA-F]{6}$/.test(raw)) return false;
    insBoxColor = raw.toUpperCase();
    try { localStorage.setItem(INS_BOX_COLOR_KEY, insBoxColor); } catch (e) { /* ignore */ }
    const r = insAnchorRange();
    if (r && canEdit()) {
      insTopBlocksInRange(r).forEach(function (b) {
        if (b.classList && b.classList.contains('gx-box') && boxColorOf(b) !== insBoxColor) applyBoxColor(b, insBoxColor);
      });
    }
    if (!quiet) paintInsOpts();
    return true;
  }

  function readInsertRecent() {
    let arr = [];
    try { arr = JSON.parse(localStorage.getItem(INS_RECENT_KEY) || '[]'); } catch (e) { arr = []; }
    if (!Array.isArray(arr)) arr = [];
    insRecent = arr.filter(function (k, i) {
      return INSERT_BY_KEY[k] && !INSERT_BY_KEY[k].format && arr.indexOf(k) === i;
    }).slice(0, INS_RECENT_MAX);
    return insRecent;
  }
  function saveInsertRecent() {
    try { localStorage.setItem(INS_RECENT_KEY, JSON.stringify(insRecent)); } catch (e) { /* 隐私模式或禁用存储时只保留本次会话内存 */ }
  }
  function rememberInsert(key) {
    const it = INSERT_BY_KEY[key];
    if (!it || it.format) return;
    readInsertRecent();
    insRecent = [key].concat(insRecent.filter(function (k) { return k !== key; })).slice(0, INS_RECENT_MAX);
    saveInsertRecent();
  }
  readInsertRecent();

  function insQueryNorm(v) {
    return String(v == null ? '' : v).trim().toLowerCase().replace(/^\/+/, '');
  }
  function insMatches(it, q) {
    if (!q) return true;
    const hay = [it.title, it.group, it.desc, it.keywords, it.hint, it.key].join(' ').toLowerCase();
    return q.split(/\s+/).every(function (w) { return hay.indexOf(w) >= 0; });
  }
  function cancelInsGridHide() {
    if (insHideTimer) { clearTimeout(insHideTimer); insHideTimer = 0; }
  }
  function renderInsertRecent() {
    if (!slashEl) return;
    const box = slashEl.querySelector('#beInsRecent');
    if (!box) return;
    if (insQueryNorm(insQuery) || !insRecent.length) { box.hidden = true; box.innerHTML = ''; return; }
    box.hidden = false;
    box.innerHTML = '<div class="bi-recent-lb">最近使用</div><div class="bi-recent-list">' + insRecent.map(function (k) {
      const it = INSERT_BY_KEY[k];
      return '<button class="bi-recent-chip" type="button" data-recent="' + esc(k) + '">' + esc(it.title) + '</button>';
    }).join('') + '</div>';
  }

  function ensureSlashEl() {
    if (slashEl && slashEl.isConnected) return slashEl;
    slashEl = document.createElement('div');
    slashEl.id = 'beInsertPop';
    slashEl.className = 'be-insert-pop';
    slashEl.setAttribute('role', 'dialog');
    slashEl.setAttribute('aria-label', '插入内容');
    slashEl.hidden = true;
    slashEl.innerHTML =
      '<div class="bi-search"><svg class="bi-search-ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="6.5"/><path d="m16 16 4 4"/></svg>' +
      '<input id="beInsSearch" type="text" autocomplete="off" spellcheck="false" placeholder="搜索可插入的内容，或输入 / 指令" aria-label="搜索插入内容" aria-controls="beInsList" aria-describedby="beInsHint">' +
      '<span class="bi-esc" aria-hidden="true">Esc</span></div>' +
      '<div class="be-ins-recent" id="beInsRecent" hidden></div>' +
      '<div class="be-ins-scroll"><div class="be-ins-list" id="beInsList" role="listbox" aria-label="插入项"></div><div class="be-ins-empty" id="beInsEmpty" role="status" hidden></div></div>' +
      '<div class="be-ins-foot" id="beInsHint"><span><kbd>↑</kbd><kbd>↓</kbd> 选择</span><span><kbd>Enter</kbd> 插入</span><span><kbd>→</kbd> 选表格行列</span><span><kbd>Esc</kbd> 关闭</span></div>';
    document.body.appendChild(slashEl);
    const input = slashEl.querySelector('#beInsSearch');
    input.addEventListener('input', function () {
      insQuery = input.value;
      insGridMode = false;
      renderInsertItems();
    });
    slashEl.addEventListener('input', function (e) {
      if (e.target && e.target.id === 'beInsBoxColor') setInsBoxColor(e.target.value, true);
    });
    slashEl.addEventListener('change', function (e) {
      if (e.target && e.target.id === 'beInsBoxColor') setInsBoxColor(e.target.value, false);
    });
    slashEl.addEventListener('mousedown', function (e) { if (!e.target.closest('input')) e.preventDefault(); });
    slashEl.addEventListener('mouseenter', cancelInsGridHide);
    slashEl.addEventListener('mouseover', function (e) {
      const b = e.target.closest('[data-ins]');
      if (!b) return;
      if (b.dataset.ins === insActive) {
        const it0 = INSERT_BY_KEY[insActive];
        if (it0 && it0.hasGrid && (!insGridEl || insGridEl.hidden)) showInsGrid(b);
        return;
      }
      insGridMode = false;
      setInsActive(b.dataset.ins, true);
    });
    slashEl.addEventListener('click', function (e) {
      if (!cur || cur.readonly) return;
      const r = e.target.closest('[data-recent]');
      if (r) { e.stopPropagation(); execSlashAt(r.dataset.recent); return; }
      const act = e.target.closest('[data-bi-act]');
      if (act) { e.stopPropagation(); if (!act.disabled) execInsAct(act.getAttribute('data-bi-act')); return; }
      const lg = e.target.closest('[data-ins-lang]');
      if (lg) { e.stopPropagation(); insSetLang(lg.getAttribute('data-ins-lang')); paintInsOpts(); return; }
      const sw = e.target.closest('[data-ins-box-c]');
      if (sw) { e.stopPropagation(); setInsBoxColor(sw.getAttribute('data-ins-box-c')); return; }
      const b = e.target.closest('[data-ins]');
      if (b) { e.stopPropagation(); execSlashAt(b.dataset.ins); }
    });
    slashEl.addEventListener('mouseleave', function () {
      if (insGridMode) return;
      cancelInsGridHide();
      insHideTimer = setTimeout(function () { insHideTimer = 0; if (!insGridMode) hideInsGrid(true); }, 180);
    });
    const list = slashEl.querySelector('#beInsList');
    list.addEventListener('scroll', function () { if (!insGridMode) hideInsGrid(true); }, { passive: true });
    return slashEl;
  }

  function renderInsertItems() {
    if (!slashEl) return;
    const list = slashEl.querySelector('#beInsList');
    const empty = slashEl.querySelector('#beInsEmpty');
    const q = insQueryNorm(insQuery);
    insVisible = INSERT_ITEMS.filter(function (it) { return insMatches(it, q); });
    if (!insVisible.length) {
      list.innerHTML = '';
      if (empty) { empty.hidden = false; empty.textContent = '没有匹配「' + String(insQuery || '').trim() + '」的插入项'; }
      insActive = '';
      if (insGridEl) { insGridEl.hidden = true; insGridMode = false; }
      const inp0 = slashEl.querySelector('#beInsSearch'); if (inp0) inp0.removeAttribute('aria-activedescendant');
      return;
    }
    if (empty) empty.hidden = true;
    const groups = [];
    const seen = {};
    INSERT_ITEMS.forEach(function (it) {
      if (insVisible.indexOf(it) < 0) return;
      if (!seen[it.group]) { seen[it.group] = true; groups.push({ name: it.group, items: [] }); }
      groups[groups.length - 1].items.push(it);
    });
    list.innerHTML = groups.map(function (g) {
      return '<div class="bi-group" role="group" aria-label="' + esc(g.name) + '"><div class="bi-group-title">' + esc(g.name) + '</div>' +
        g.items.map(function (it) {
          const hint = it.hint ? '<kbd class="bi-hint">' + esc(it.hint) + '</kbd>' : '';
          return '<button class="bi-item" type="button" role="option" id="bi-opt-' + esc(it.key) + '" data-ins="' + esc(it.key) + '" aria-selected="false">' +
            insIcon(it) + '<span class="bi-main"><span class="bi-title">' + esc(it.title) + '</span><span class="bi-desc">' + esc(it.desc) + '</span></span>' + hint + '</button>' + insOptsFor(it);
        }).join('') + '</div>';
    }).join('');
    if (!insVisible.some(function (it) { return it.key === insActive; })) insActive = insVisible[0].key;
    renderInsertRecent();
    paintSlash(true);
  }

  function ensureInsGrid() {
    if (insGridEl && insGridEl.isConnected) return insGridEl;
    insGridEl = document.createElement('div');
    insGridEl.id = 'beInsGrid';
    insGridEl.className = 'be-ins-grid';
    insGridEl.setAttribute('role', 'dialog');
    insGridEl.setAttribute('aria-label', '选择表格行列');
    insGridEl.hidden = true;
    insGridEl.innerHTML = '<div class="be-ig-head"><span>插入表格</span><b id="beIgSize">3 × 3</b></div><div class="be-ig-grid" id="beIgGrid"></div><div class="be-ig-tip">悬停选行列 · 点击插入</div>';
    document.body.appendChild(insGridEl);
    insGridEl.addEventListener('mousedown', function (e) { e.preventDefault(); });
    insGridEl.addEventListener('mouseenter', cancelInsGridHide);
    insGridEl.addEventListener('mouseover', function (e) {
      const c = e.target.closest('[data-gr]');
      if (!c) return;
      paintInsGrid(Number(c.dataset.r) || 1, Number(c.dataset.c) || 1);
    });
    insGridEl.addEventListener('click', function (e) {
      const c = e.target.closest('[data-gr]');
      if (!c) return;
      e.stopPropagation();
      execSlashAt('table', { rows: Number(c.dataset.r) || 1, cols: Number(c.dataset.c) || 1 });
    });
    insGridEl.addEventListener('mouseleave', function () {
      if (insGridMode) return;
      cancelInsGridHide();
      insHideTimer = setTimeout(function () { insHideTimer = 0; if (!insGridMode) hideInsGrid(true); }, 180);
    });
    return insGridEl;
  }
  function paintInsGrid(rows, cols, cellsOnly) {
    const grid = ensureInsGrid();
    insGridR = Math.max(1, Math.min(INS_GRID_MAX, Number(rows) || 1));
    insGridC = Math.max(1, Math.min(INS_GRID_MAX, Number(cols) || 1));
    if (!cellsOnly) {
      let h = '';
      for (let r = 1; r <= INS_GRID_MAX; r++) {
        for (let c = 1; c <= INS_GRID_MAX; c++) {
          h += '<span class="be-ig-cell" data-gr="1" data-r="' + r + '" data-c="' + c + '" aria-hidden="true"></span>';
        }
      }
      const host = grid.querySelector('#beIgGrid');
      if (host && host.children.length !== INS_GRID_MAX * INS_GRID_MAX) host.innerHTML = h;
    }
    Array.from(grid.querySelectorAll('.be-ig-cell')).forEach(function (c) {
      const rr = Number(c.dataset.r), cc = Number(c.dataset.c);
      c.classList.toggle('on', rr <= insGridR && cc <= insGridC);
      c.classList.toggle('cur', rr === insGridR && cc === insGridC);
    });
    const size = grid.querySelector('#beIgSize'); if (size) size.textContent = insGridR + ' × ' + insGridC;
  }
  function showInsGrid(row, keyboard) {
    if (!slashEl || !row) return;
    const grid = ensureInsGrid();
    cancelInsGridHide();
    if (!grid.querySelector('.be-ig-cell')) paintInsGrid(insGridR, insGridC);
    grid.classList.toggle('is-key', !!keyboard);
    grid.hidden = false;
    paintInsGrid(insGridR, insGridC, true);
    const w = grid.offsetWidth || 230, h = grid.offsetHeight || 252;
    const vw = window.innerWidth || document.documentElement.clientWidth || 1200;
    const vh = window.innerHeight || document.documentElement.clientHeight || 800;
    const p = slashEl.getBoundingClientRect(), r = row.getBoundingClientRect();
    let left = p.right + 10;
    if (left + w > vw - 8) left = p.left - w - 10;
    if (left < 8) left = Math.max(8, Math.min(vw - w - 8, p.right - w));
    let top = r.top - 8;
    if (top + h > vh - 8) top = vh - h - 8;
    top = Math.max(8, top);
    grid.style.left = Math.round(left) + 'px';
    grid.style.top = Math.round(top) + 'px';
  }
  function hideInsGrid(force) {
    if (!insGridEl) return;
    if (insGridMode && !force) return;
    insGridEl.hidden = true;
    insGridEl.classList.remove('is-key');
  }
  function setInsActive(key, fromPointer) {
    if (!key || !INSERT_BY_KEY[key] || !insVisible.some(function (it) { return it.key === key; })) return;
    insActive = key;
    paintSlash(!fromPointer);
  }
  function paintSlash(scroll) {
    if (!slashEl) return;
    const row = slashEl.querySelector('[data-ins="' + insActive + '"]');
    Array.from(slashEl.querySelectorAll('[data-ins]')).forEach(function (b) {
      const on = b === row;
      b.classList.toggle('on', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    const inp = slashEl.querySelector('#beInsSearch');
    if (inp) { if (row) inp.setAttribute('aria-activedescendant', row.id); else inp.removeAttribute('aria-activedescendant'); }
    const it = INSERT_BY_KEY[insActive];
    if (row && it && it.hasGrid) showInsGrid(row, insGridMode);
    else hideInsGrid(true);
    if (row && scroll) { try { row.scrollIntoView({ block: 'nearest' }); } catch (e) { /* ignore */ } }
  }
  function closeSlash() {
    cancelInsGridHide();
    insGridMode = false;
    if (insGridEl) { insGridEl.hidden = true; insGridEl.classList.remove('is-key'); }
    if (slashEl) {
      if (slashEl.contains(document.activeElement)) { try { document.activeElement.blur(); } catch (e) { /* ignore */ } }
      slashEl.hidden = true;
    }
    slashOpen = false;
    if (cur) { const b = cur.bar.querySelector('#beAddBtn'); if (b) b.setAttribute('aria-expanded', 'false'); }
  }
  function restoreInsertAnchor(range) {
    if (!cur) return false;
    const target = range || insLastAnchor;
    let ok = false;
    try {
      if (target && target.startContainer && target.endContainer && cur.article.contains(target.startContainer) && cur.article.contains(target.endContainer)) {
        const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(target); cur.lastRange = target.cloneRange(); ok = true;
      }
    } catch (e) { ok = false; }
    if (!ok) {
      try {
        if (cur.lastRange && cur.article.contains(cur.lastRange.startContainer)) {
          const sel2 = window.getSelection(); sel2.removeAllRanges(); sel2.addRange(cur.lastRange); ok = true;
        }
      } catch (e) { /* ignore */ }
    }
    if (ok) focusArticle();
    return ok;
  }
  function openSlash(anchorEl, viaSlash) {
    if (!cur || cur.readonly) return;
    const el = ensureSlashEl();
    readInsertRecent();
    insQuery = '';
    insGridMode = false;
    insActive = '';
    insFromSlash = !!viaSlash;
    const inp = el.querySelector('#beInsSearch');
    if (inp) inp.value = '';
    let ar = null;
    try {
      const rr = getRange();
      if (rr) ar = rr.cloneRange();
      else if (cur.lastRange && cur.article.contains(cur.lastRange.startContainer)) ar = cur.lastRange.cloneRange();
    } catch (e) { ar = null; }
    insLastAnchor = ar;
    if (ar) { try { cur.lastRange = ar.cloneRange(); } catch (e) { /* ignore */ } }
    el.hidden = false;
    slashOpen = true;
    const btn = cur.bar.querySelector('#beAddBtn'); if (btn) btn.setAttribute('aria-expanded', 'true');
    renderInsertItems();
    const pad = 8;
    const vw = window.innerWidth || document.documentElement.clientWidth || 1200;
    const vh = window.innerHeight || document.documentElement.clientHeight || 800;
    const w = el.offsetWidth || 372, h = el.offsetHeight || 480;
    let rect = null;
    try { rect = anchorEl && anchorEl.getBoundingClientRect ? anchorEl.getBoundingClientRect() : (ar && ar.getBoundingClientRect ? ar.getBoundingClientRect() : null); } catch (e) { rect = null; }
    let left = 24, top = 96;
    if (anchorEl && rect) { left = rect.left; top = rect.bottom + 6; }
    else if (rect && (rect.left || rect.top || rect.bottom)) { left = rect.left; top = rect.bottom + 6; }
    else if (cur.bar) { try { const br = cur.bar.getBoundingClientRect(); left = br.left + 120; top = br.bottom + 6; } catch (e) { /* ignore */ } }
    if (left + w > vw - pad) left = vw - w - pad;
    left = Math.max(pad, left);
    if (top + h > vh - pad) top = Math.max(pad, (rect && (rect.top || rect.bottom) ? rect.top : top) - h - 8);
    top = Math.max(pad, Math.min(vh - h - pad, top));
    el.style.left = Math.round(left) + 'px';
    el.style.top = Math.round(top) + 'px';
    if (inp) { try { inp.focus({ preventScroll: true }); } catch (e) { try { inp.focus(); } catch (e2) { /* ignore */ } } }
  }
  /* 空段落里刚敲下 "/" 时唤出；别的输入一律收起 */
  function maybeSlash() {
    if (!canEdit()) { closeSlash(); return; }
    const r = getRange();
    if (!r || !r.collapsed) { closeSlash(); return; }
    const blk = topBlockOf(r.startContainer);
    if (!blk || cbBlockOf(r.startContainer) || blk.querySelector('table, .of-block, .code-block, .gx-box')) { closeSlash(); return; }
    const tn = r.startContainer;
    if (!tn || tn.nodeType !== 3) { closeSlash(); return; }
    const off = r.startOffset;
    const v = String(tn.nodeValue || '');
    if (v.slice(0, off) !== '/' || v.slice(off) !== '' || String(blk.textContent || '') !== '/') { closeSlash(); return; }
    if (!slashOpen) openSlash(null, true);
  }
  function deleteSlashPlaceholder() {
    const r = getRange();
    if (!r || !r.collapsed || r.startContainer.nodeType !== 3 || r.startOffset < 1) return;
    const tn = r.startContainer, blk = topBlockOf(tn), off = r.startOffset;
    if (!blk || String(blk.textContent || '') !== '/') return;
    const rr = document.createRange();
    rr.setStart(tn, off - 1); rr.setEnd(tn, off);
    const sel = window.getSelection();
    try { sel.removeAllRanges(); sel.addRange(rr); document.execCommand('delete', false, null); }
    catch (e) { const v = String(tn.nodeValue || ''); tn.nodeValue = v.slice(0, off - 1) + v.slice(off); }
    try {
      const r2 = document.createRange();
      if (tn.isConnected && cur.article.contains(tn)) r2.setStart(tn, Math.min(Math.max(0, String(tn.nodeValue || '').length), Math.max(0, off - 1)));
      else if (blk && blk.isConnected && cur.article.contains(blk)) r2.setStart(blk, 0);
      else r2.setStart(cur.article, 0);
      r2.collapse(true);
      focusArticle(); sel.removeAllRanges(); sel.addRange(r2); cur.lastRange = r2.cloneRange();
    } catch (e) { /* ignore */ }
  }
  function liftOfficeBlock(node) {
    if (!cur || !node) return;
    let guard = 0;
    while (node.parentElement && node.parentElement !== cur.article && guard++ < 20) {
      const p = node.parentElement;
      if (!p.parentNode) break;
      p.parentNode.insertBefore(node, p.nextSibling);
      if (p !== cur.article && !String(p.textContent || '').trim() && !p.querySelector('img,table,hr,.code-block,.gx-box,.of-block,figure')) {
        try { p.remove(); } catch (e) { /* ignore */ }
      }
    }
  }
  /* 创建数据表 / 导图 / 画板后，把服务端返回的办公块标记按当前光标原位插入并立即保存。 */
  async function insertInlineOfficeBlock(item) {
    if (!canEdit() || !item || !item.officeKind) return;
    const inst = cur;
    const kind = item.officeKind;
    const title = item.officeTitle || item.title;
    if (!(window.OfficeInline && OfficeInline.supports(kind))) {
      if (inst && inst.ctx && inst.ctx.onInsert) inst.ctx.onInsert(kind);
      return;
    }
    if (!getRange()) { toast('请先把光标放到正文里再插入' + title); return; }
    if (inst._insertingOffice) { toast('正在插入，请稍候…'); return; }
    inst._insertingOffice = true;
    try {
      const d = await api('/items/' + encodeURIComponent(inst.item.id) + '/office-blocks', {
        method: 'POST', timeout: 30000, body: JSON.stringify({ kind: kind, title: title })
      });
      if (cur !== inst || !inst.article.isConnected || !d || !d.block) return;
      const stt = appState();
      const live = stt && stt.item && stt.item.id === inst.item.id ? stt.item : inst.item;
      if (d.item) { Object.assign(live, d.item); Object.assign(inst.item, d.item); }
      if (!Array.isArray(live.office_blocks)) live.office_blocks = [];
      if (d.block && !live.office_blocks.some(function (x) { return x && x.id === d.block.id; })) live.office_blocks.push(d.block);
      let rr = null;
      try { rr = insLastAnchor && insLastAnchor.cloneRange(); } catch (e) { rr = null; }
      if (!rr || !inst.article.contains(rr.startContainer)) {
        try { const cr = getRange(); if (cr) rr = cr.cloneRange(); } catch (e) { /* ignore */ }
      }
      if (!rr || !inst.article.contains(rr.startContainer)) {
        toast(title + '已创建，但光标位置失效；请刷新后重新插入'); return;
      }
      try {
        const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(rr); inst.lastRange = rr.cloneRange(); focusArticle();
      } catch (e) { /* ignore */ }
      const marker = '<!--office-block:' + d.block.id + '-->';
      /* 与表格 / 图片 / 分隔线一样补一个可编辑尾段：办公块是文末最后一项时，
         用户点下方即可继续输入，不必再想办法把光标移到 contenteditable=false 的块外。 */
      const html = mdToHtml(marker, live.id, live.office_blocks, { edit: true }) + '<p><br></p>';
      insertHtmlAtCaret(html, true);
      const node = inst.article.querySelector('.of-block[data-bid="' + d.block.id + '"]');
      if (node) liftOfficeBlock(node);
      try { OfficeInline.hydrate(inst.article, live); } catch (e) { /* 单独 hydrate 失败不破坏正文 */ }
      if (node) {
        try { node.classList.add('ofb-flash'); setTimeout(function () { node.classList.remove('ofb-flash'); }, 1500); } catch (e) { /* ignore */ }
      }
      rememberInsert(item.key);
      toast('已插入' + title + '：直接在正文里编辑，保存后写入条目');
      if (cur === inst) await save();
    } catch (e) {
      if (cur === inst) toast((e && e.message) || ('插入' + title + '失败'));
    } finally {
      inst._insertingOffice = false;
    }
  }

  /* 执行插入项：先删掉占位的 "/"，再调与工具栏完全相同的命令函数 */
  function execSlashAt(key, opts) {
    if (!canEdit() || !key) { closeSlash(); return; }
    const hadSlash = insFromSlash;
    const item = INSERT_BY_KEY[key] || null;
    closeSlash();
    restoreInsertAnchor();
    if (hadSlash) deleteSlashPlaceholder();
    markDirty(); commitSoon();
    if (key === 'table') { insertTable(opts && opts.rows, opts && opts.cols); rememberInsert('table'); }
    else if (key === 'image') { const fi = cur.bar.querySelector('#beFile'); if (fi) { fi.value = ''; fi.click(); } }
    else if (key === 'hr') { insertHr(); rememberInsert('hr'); }
    else if (key === 'code') { cbInsert(); rememberInsert('code'); }
    else if (key === 'code-options') {
      /* 旧悬浮子菜单仅留给显式 legacy 调用；插入中心已把三项操作 + 语言内联到列表下方 */
      if (opts && opts.legacy) { if (cur) cbOpenPopAt(cur.bar.querySelector('#beAddBtn')); }
      else { cbInsert(); rememberInsert('code'); }
    }
    else if (key === 'box') { insertBox(); rememberInsert('box'); }
    else if (item && item.officeKind) { insertInlineOfficeBlock(item); return; }
    else if (key === 'h2') setBlock('h2');
    else if (key === 'quote') setBlock('blockquote');
    else if (key === 'bullet') exec('insertUnorderedList');
    else if (key === 'numbered') exec('insertOrderedList');
    syncTbState();
  }
  /* v0.20.2 内联选项（代码区选项 / 彩色文本框样式）：与工具栏同一套命令，执行后收起面板 */
  function execInsAct(act) {
    if (!canEdit() || !act) { closeSlash(); return; }
    const hadSlash = insFromSlash;
    closeSlash();
    restoreInsertAnchor();
    if (hadSlash) deleteSlashPlaceholder();
    markDirty(); commitSoon();
    if (act === 'code-wrap') { cbWrap(); rememberInsert('code'); }
    else if (act === 'code-insert') { cbInsert(); rememberInsert('code'); }
    else if (act === 'code-unwrap') { cbUnwrap(); rememberInsert('code'); }
    else if (act === 'box-wrap') { wrapSelectionInBox(insBoxColor); rememberInsert('box'); }
    else if (act === 'box-insert') { insertBox(); rememberInsert('box'); }
    else if (act === 'box-unwrap') { unwrapBoxAtSelection(); rememberInsert('box'); }
    syncTbState();
  }
  function handleSlashKey(e) {
    if (!slashOpen) return false;
    if (e.isComposing || e.keyCode === 229) return false;
    const k = String(e.key || '');
    if (k === 'Escape') { e.preventDefault(); e.stopPropagation(); closeSlash(); restoreInsertAnchor(); return true; }
    if (k === 'Tab') { e.preventDefault(); e.stopPropagation(); closeSlash(); restoreInsertAnchor(); return true; }
    if (k === 'Enter') {
      e.preventDefault(); e.stopPropagation();
      if (insGridMode) { const r = insGridR, c = insGridC; execSlashAt('table', { rows: r, cols: c }); return true; }
      if (insActive) execSlashAt(insActive);
      return true;
    }
    if (insGridMode) {
      let used = true;
      if (k === 'ArrowUp') insGridR = Math.max(1, insGridR - 1);
      else if (k === 'ArrowDown') insGridR = Math.min(INS_GRID_MAX, insGridR + 1);
      else if (k === 'ArrowLeft') insGridC = Math.max(1, insGridC - 1);
      else if (k === 'ArrowRight') insGridC = Math.min(INS_GRID_MAX, insGridC + 1);
      else used = false;
      if (used) { e.preventDefault(); e.stopPropagation(); paintInsGrid(insGridR, insGridC, true); return true; }
    }
    if (k === 'ArrowDown' || k === 'ArrowUp') {
      e.preventDefault(); e.stopPropagation();
      if (!insVisible.length) return true;
      const found = insVisible.findIndex(function (it) { return it.key === insActive; });
      const i = Math.max(0, found);
      const next = k === 'ArrowDown' ? (i + 1) % insVisible.length : (i - 1 + insVisible.length) % insVisible.length;
      insGridMode = false;
      setInsActive(insVisible[next].key, false);
      return true;
    }
    if (k === 'ArrowRight' && !insGridMode) {
      const it = INSERT_BY_KEY[insActive];
      if (it && it.hasGrid) {
        e.preventDefault(); e.stopPropagation();
        insGridMode = true;
        const row = slashEl.querySelector('[data-ins="' + insActive + '"]');
        showInsGrid(row, true);
        return true;
      }
    }
    return false;
  }

  /* ======================================================================
     五之零三、v0.16.0 快捷键帮助（只读弹窗：只列当前版本真实可用的键位）
     ====================================================================== */
  function showKeysPanel() {
    const groups = [
      ['保存与撤销', [
        ['Ctrl + S', '保存正文（弹窗打开时不触发）'],
        ['Ctrl + Z', '撤销'],
        ['Ctrl + Y / Ctrl + Shift + Z', '重做']
      ]],
      ['文字格式（光标在正文编辑区里）', [
        ['Ctrl + B', '加粗'],
        ['Ctrl + I', '斜体'],
        ['Ctrl + U', '下划线'],
        ['Ctrl + Shift + H', '高亮所选文字（再按一次取消）'],
        ['Esc', '关闭下拉菜单 / 取消图片选中 / 取消格式刷']
      ]],
      ['代码区（光标在代码区内）', [
        ['Enter', '代码内换行，不跳出代码区'],
        ['Tab', '缩进 2 个空格'],
        ['Shift + Tab', '减少缩进'],
        ['Backspace', '在代码区第一行行首：取消代码区（文字保留）']
      ]],
      ['选中图片时', [
        ['Delete / Backspace', '删除选中的图片'],
        ['Esc', '取消选中图片']
      ]],
      ['插入与查找', [
        ['在空段落输入 / 或点「＋ 插入」', '搜索并插入表格、数据表、导图、画板、图片、代码块、彩色文本框等'],
        ['/table /db /mind /board', '也可直接键入斜杠指令搜索；表格用 → 选行列'],
        ['Ctrl + F', '页内查找（焦点在详情区域时；不会抢左侧列表的浏览器查找）'],
        ['Enter / Shift + Enter', '查找下一处 / 上一处'],
        ['↑ / ↓ + Enter / Esc', '在插入面板里选择、执行或退出']
      ]]
    ];
    modal(`<h2>快捷键 <span class="muted" style="margin-left:0;font-weight:400">仅列出当前版本真实可用的键位</span></h2>
      <div class="keys-panel">${groups.map(g => `<div class="keys-g"><div class="keys-gt">${esc(g[0])}</div>${g[1].map(r => `<div class="keys-row"><kbd>${esc(r[0])}</kbd><span>${esc(r[1])}</span></div>`).join('')}</div>`).join('')}</div>
      <div class="foot"><button class="btn primary" type="button" data-close>知道了</button></div>`);
  }

  /* ======================================================================
     五之零四、v0.18.0 彩色文本框（gx-box）
     - 结构：<div class="gx-box" data-box-color="#RRGGBB" style="background-color:#RRGGBB"> 内部普通段落 / 列表 </div>
     - 保存为 Markdown 注释包裹：<!--gx-box #RRGGBB--> …普通 Markdown… <!--/gx-box-->（读模式 mdToHtml 同样还原）
     - 浮动条（光标 / 选区在文本框内时出现在文本框右上方）：6 个底色 + 自定义取色 + 添加文本框 + 删除文本框
     - 「＋ 插入 → 彩色文本框」与斜杠命令都调用 insertBox；文本框不能嵌套，光标在框内再插入时自动放到它下方
     ====================================================================== */
  const BOX_COLORS = [['#EAF6E3', '绿色'], ['#FDECEC', '红色'], ['#FFF6DC', '黄色'], ['#E8F2FC', '蓝色'], ['#F1EBFB', '紫色'], ['#F1F3F5', '灰色']];
  let boxBar = null;
  function boxColorOf(el) {
    const c = String((el && el.getAttribute && el.getAttribute('data-box-color')) || '').trim();
    if (/^#[0-9a-fA-F]{6}$/.test(c)) return c.toUpperCase();
    const cc = colorHex(el && el.style && el.style.backgroundColor);
    if (/^#[0-9a-f]{6}$/.test(cc)) return cc.toUpperCase();
    return '#EAF6E3';
  }
  function boxOf(node) {
    if (!cur || !node) return null;
    const el = node.nodeType === 3 ? node.parentElement : (node.nodeType === 1 ? node : null);
    const b = el && el.closest ? el.closest('.gx-box') : null;
    return b && cur.article.contains(b) ? b : null;
  }
  function nextBoxColor(color) {
    const c = String(color || '').toUpperCase();
    for (let i = 0; i < BOX_COLORS.length; i++) {
      if (BOX_COLORS[i][0] === c) return BOX_COLORS[(i + 1) % BOX_COLORS.length][0];
    }
    return BOX_COLORS[0][0];
  }
  function activeBox() {
    if (!cur) return null;
    if (cur.selBox && cur.article.contains(cur.selBox)) return cur.selBox;
    const r = getRange();
    return r ? (boxOf(r.startContainer) || boxOf(r.endContainer)) : null;
  }
  function ensureBoxBar() {
    if (boxBar && boxBar.isConnected) return boxBar;
    boxBar = document.createElement('div');
    boxBar.id = 'beBoxBar'; boxBar.className = 'box-bar'; boxBar.hidden = true;
    boxBar.setAttribute('role', 'toolbar'); boxBar.setAttribute('aria-label', '彩色文本框');
    boxBar.innerHTML = '<span class="box-lb">文本框底色</span>' +
      BOX_COLORS.map(c => '<button type="button" class="box-sw" data-bbox-c="' + c[0] + '" style="background:' + c[0] + '" title="' + c[1] + ' ' + c[0] + '" aria-label="' + c[1] + '"></button>').join('') +
      '<label class="box-clr" title="自定义文本框底色"><input type="color" id="beBoxColor" value="#eaf6e3" aria-label="自定义文本框底色"></label>' +
      '<span class="box-sep"></span>' +
      '<button type="button" data-bbox="add" title="再添加一个彩色文本框（紧接着当前框下方）"><b>＋ 添加文本框</b></button>' +
      '<button type="button" data-bbox="del" title="删除当前彩色文本框（内部文字一并删除，可撤销）">删除文本框</button>';
    boxBar.addEventListener('mousedown', e => { if (e.target && e.target.closest && e.target.closest('input')) return; e.preventDefault(); e.stopPropagation(); });
    boxBar.addEventListener('click', e => {
      const b = activeBox(); if (!b || !canEdit()) return;
      const sw = e.target.closest('[data-bbox-c]');
      if (sw) { applyBoxColor(b, sw.getAttribute('data-bbox-c')); return; }
      const hit = e.target.closest('[data-bbox]');
      if (!hit) return;
      const a = hit.getAttribute('data-bbox');
      if (a === 'add') insertBox(b);
      else if (a === 'del') deleteBox(b);
    });
    const ci = boxBar.querySelector('#beBoxColor');
    if (ci) ci.addEventListener('change', () => { const b = activeBox(); if (b && canEdit()) applyBoxColor(b, ci.value); });
    document.body.appendChild(boxBar);
    return boxBar;
  }
  function hideBoxBar() {
    if (boxBar) boxBar.hidden = true;
    if (cur) cur.selBox = null;
  }
  function destroyBoxBar() {
    hideBoxBar();
    if (boxBar && boxBar.parentNode) boxBar.parentNode.removeChild(boxBar);
    boxBar = null;
  }
  function positionBoxBar() {
    if (!boxBar || boxBar.hidden || !cur) return;
    const box = activeBox(); if (!box) { boxBar.hidden = true; return; }
    const r = box.getBoundingClientRect(); const vw = window.innerWidth || 1200, vh = window.innerHeight || 800;
    if (!r || (!r.width && !r.height) || r.bottom < 0 || r.top > vh) { boxBar.style.visibility = 'hidden'; return; }
    const bw = boxBar.offsetWidth || 380, bh = boxBar.offsetHeight || 36;
    let left = Math.max(8, Math.min(vw - bw - 8, r.left + r.width - bw));
    let top = r.top - bh - 6;
    if (top < 8) top = Math.max(8, r.top + 6);
    boxBar.style.visibility = '';
    boxBar.style.left = Math.round(left) + 'px'; boxBar.style.top = Math.round(top) + 'px';
  }
  function syncBoxBar() {
    if (!cur || !boxBar) return;
    if (cur.readonly) { hideBoxBar(); return; }
    if (document.activeElement && boxBar.contains(document.activeElement)) return; /* 正在取色：不收起 */
    const r = getRange();
    const box = r ? (boxOf(r.startContainer) || boxOf(r.endContainer)) : null;
    if (!box) { hideBoxBar(); return; }
    cur.selBox = box;
    boxBar.hidden = false;
    const c = boxColorOf(box);
    Array.from(boxBar.querySelectorAll('[data-bbox-c]')).forEach(b => b.classList.toggle('on', String(b.getAttribute('data-bbox-c')).toUpperCase() === c));
    const ci = boxBar.querySelector('#beBoxColor'); if (ci) ci.value = c.toLowerCase();
    positionBoxBar();
  }
  function applyBoxColor(box, hex) {
    if (!canEdit() || !box) return false;
    const raw = String(hex || '').trim();
    if (!/^#[0-9a-fA-F]{6}$/.test(raw)) return false;
    const c = raw.toUpperCase();
    commitHistoryNow();
    box.setAttribute('data-box-color', c);
    box.style.backgroundColor = c;
    if (boxBar && !boxBar.hidden) {
      Array.from(boxBar.querySelectorAll('[data-bbox-c]')).forEach(b => b.classList.toggle('on', String(b.getAttribute('data-bbox-c')).toUpperCase() === c));
      const ci = boxBar.querySelector('#beBoxColor'); if (ci) ci.value = c.toLowerCase();
      positionBoxBar();
    }
    markDirty(); commitSoon(); syncTbState();
    return true;
  }
  function insertBox(afterBox) {
    if (!canEdit()) return false;
    const r = getRange();
    if (!afterBox && !r) { toast('请先把光标放到正文里再插入彩色文本框'); return false; }
    commitHistoryNow();
    const tmp = document.createElement('div');
    tmp.innerHTML = '<div class="gx-box" data-box-color="#EAF6E3" style="background-color:#EAF6E3"><p><br></p></div>';
    const box = tmp.firstElementChild;
    let anchor = (afterBox && afterBox.parentNode === cur.article) ? afterBox : null;
    const color = anchor ? nextBoxColor(boxColorOf(anchor)) : insBoxColor;
    if (!anchor && r) {
      const blk = topBlockOf(r.startContainer);
      if (blk && blk.parentNode === cur.article) anchor = blk;
    }
    box.setAttribute('data-box-color', color);
    box.style.backgroundColor = color;
    if (anchor) anchor.parentNode.insertBefore(box, anchor.nextSibling);
    else cur.article.appendChild(box);
    if (!box.nextSibling) { const p = document.createElement('p'); p.innerHTML = '<br>'; box.parentNode.appendChild(p); }
    focusArticle();
    try {
      const p0 = box.querySelector('p') || box;
      const rr = document.createRange(); rr.selectNodeContents(p0); rr.collapse(true);
      const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(rr);
      cur.lastRange = rr.cloneRange();
    } catch (e) { /* ignore */ }
    cur.selBox = box;
    ensureBoxBar();
    syncBoxBar();
    markDirty(); commitHistoryNow(); syncTbState();
    toast(afterBox ? '已添加彩色文本框（沿用下一个底色）' : '已插入彩色文本框：点上方色块换底色，或直接输入');
    return true;
  }
  function deleteBox(box) {
    if (!canEdit() || !box) return false;
    commitHistoryNow();
    const p = document.createElement('p'); p.innerHTML = '<br>';
    box.parentNode.replaceChild(p, box);
    hideBoxBar();
    focusArticle();
    try {
      const rr = document.createRange(); rr.setStart(p, 0); rr.collapse(true);
      const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(rr);
      cur.lastRange = rr.cloneRange();
    } catch (e) { /* ignore */ }
    markDirty(); commitHistoryNow(); syncTbState();
    toast('已删除彩色文本框（可撤销）');
    return true;
  }
  /* v0.20.2：把选中的整段（可跨多段）包进彩色文本框（添加彩色文本框样式） */
  function wrapSelectionInBox(color) {
    if (!canEdit()) return false;
    const r = getRange();
    if (!r) { toast('请先把光标放到正文里'); return false; }
    if (r.collapsed) { toast('请先选中要放进彩色文本框的文字'); return false; }
    const span = insTopBlocksInRange(r);
    if (!span.length) { toast('请先选中要放进彩色文本框的文字'); return false; }
    if (span.some(function (b) { return b.classList && b.classList.contains('gx-box'); })) { toast('所选文字已在彩色文本框里'); return false; }
    const c = /^#[0-9a-fA-F]{6}$/.test(String(color || '')) ? String(color).toUpperCase() : BOX_COLORS[0][0];
    commitHistoryNow();
    const box = document.createElement('div');
    box.className = 'gx-box';
    box.setAttribute('data-box-color', c);
    box.style.backgroundColor = c;
    const first = span[0];
    first.parentNode.insertBefore(box, first);
    span.forEach(function (b) { box.appendChild(b); });
    if (!box.nextSibling) { const p = document.createElement('p'); p.innerHTML = '<br>'; box.parentNode.appendChild(p); }
    focusArticle();
    boxCaretTo(box, true);
    cur.selBox = box;
    ensureBoxBar();
    syncBoxBar();
    markDirty(); commitHistoryNow(); syncTbState();
    toast('已添加彩色文本框（可撤销）');
    return true;
  }
  /* 文本框内末尾落光标（包装 / 拆掉文本框后保持可继续输入） */
  function boxCaretTo(el, toEnd) {
    if (!cur || !el) return;
    try {
      const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null);
      let first = null, last = null, n;
      while ((n = w.nextNode())) {
        if (String(n.nodeValue || '').length) { if (!first) first = n; last = n; }
      }
      const rr = document.createRange();
      if (toEnd && last) rr.setStart(last, String(last.nodeValue || '').length);
      else if (first) rr.setStart(first, 0);
      else rr.setStart(el, 0);
      rr.collapse(true);
      const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(rr);
      cur.lastRange = rr.cloneRange();
    } catch (e) { /* ignore */ }
  }
  /* v0.20.2：只拆掉彩色文本框的外壳与底色，内部文字 / 列表原样保留（删除彩色文本框样式 · 文字保留去效果） */
  function unwrapBoxAtSelection() {
    if (!canEdit()) return false;
    const r = getRange();
    if (!r) { toast('请先把光标放到正文里'); return false; }
    const boxes = insTopBlocksInRange(r).filter(function (b) { return b.classList && b.classList.contains('gx-box'); });
    if (!boxes.length) { toast('光标不在彩色文本框里，或选区没有选中彩色文本框'); return false; }
    commitHistoryNow();
    let caretHost = null;
    boxes.forEach(function (box) {
      const parent = box.parentNode;
      if (!parent) return;
      const kids = Array.from(box.childNodes);
      if (!kids.length) {
        const p = document.createElement('p'); p.innerHTML = '<br>';
        parent.insertBefore(p, box);
        caretHost = p;
      } else {
        kids.forEach(function (k) { parent.insertBefore(k, box); });
        caretHost = kids[kids.length - 1];
      }
      parent.removeChild(box);
    });
    hideBoxBar();
    if (cur.selBox && !cur.article.contains(cur.selBox)) cur.selBox = null;
    focusArticle();
    if (caretHost) {
      if (caretHost.nodeType === 1) boxCaretTo(caretHost, true);
      else {
        try {
          const rr = document.createRange(); rr.setStart(caretHost, String(caretHost.nodeValue || '').length); rr.collapse(true);
          const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(rr); cur.lastRange = rr.cloneRange();
        } catch (e) { /* ignore */ }
      }
    }
    markDirty(); commitHistoryNow(); syncTbState();
    toast('已删除彩色文本框样式（文字保留，可撤销）');
    return true;
  }
  /* ======================================================================
     五之一、图片对象（v0.13.5 点图选中；v0.17.0 升级为语雀风格图片悬浮工具栏）
     - 选中图片：蓝框 + 图片上方居中白底悬浮条，按组分隔：
       [裁剪] [旋转 90°] [宽高] ‖ [链接] [描述] ‖ [对齐 ▾] [样式 ▾] [更多 ▾]
       更多 = 替换图片… / 恢复默认样式 / 删除图片
     - 裁剪 / 旋转：canvas 重绘后把图片本体写回新 data URL（保存仍是普通图片行）
     - 宽高 / 对齐 / 样式：写进 figure / img DOM；保存时在图片上一行写属性注释
       gx-img w=480 h=300 a=left s=round（读模式 mdToHtml 认这一行还原；默认外观不写）
     - 链接：figure 内包 a href（Markdown 复用外链图写法），仅允许 http(s)
     ====================================================================== */
  let figBar = null, figPop = null, figSizePop = null, figCrop = null;

  function figSvg(d) {
    return '<svg class="fb-svg" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + d + '</svg>';
  }
  const FIG_CHV = '<svg class="fb-chev" viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9.5l6 6 6-6"/></svg>';
  const FIG_CHK = '<svg class="fp-chk" viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.2 8.4l3.1 3.1 6.5-6.4"/></svg>';
  const FIG_ICO = {
    crop: '<path d="M6.2 1.6v14a2.2 2.2 0 0 0 2.2 2.2h14"/><path d="M1.6 6.2h14a2.2 2.2 0 0 1 2.2 2.2v14"/>',
    rotate: '<polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>',
    ruler: '<path d="M3.2 15.2l12-12 5.6 5.6-12 12z"/><path d="M6.6 11.8l2 2"/><path d="M9.4 9l2 2"/><path d="M12.2 6.2l2 2"/>',
    link: '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
    desc: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/><path d="M8 8.5h8"/><path d="M8 12h5"/>',
    cap: '<path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/>',
    ocr: '<path d="M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8"/><path d="M16 4h2.5A1.5 1.5 0 0 1 20 5.5V8"/><path d="M20 16v2.5a1.5 1.5 0 0 1-1.5 1.5H16"/><path d="M8 20H5.5A1.5 1.5 0 0 1 4 18.5V16"/><path d="M7.5 9h9"/><path d="M7.5 12h9"/><path d="M7.5 15h5"/>',
    align: '<path d="M4 6h16"/><path d="M4 12h11"/><path d="M4 18h16"/>',
    style: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    more: '<rect x="3" y="3" width="18" height="18" rx="4"/><path d="M8 12.4l2.8 2.8L16.2 9.6"/>'
  };
  const FIG_BAR_HTML =
    '<button type="button" class="fb-btn fb-ic" data-fig="crop" title="裁剪（拖动边角或内部调整保留区域；Enter 完成，Esc 取消）" aria-label="裁剪">' + figSvg(FIG_ICO.crop) + '</button>' +
    '<button type="button" class="fb-btn fb-ic" data-fig="rotate" title="顺时针旋转 90°" aria-label="顺时针旋转 90 度">' + figSvg(FIG_ICO.rotate) + '</button>' +
    '<button type="button" class="fb-btn fb-tx" data-fig="size" title="宽高：设置图片显示尺寸（像素）" aria-label="宽高">' + figSvg(FIG_ICO.ruler) + '<span>宽高</span></button>' +
    '<span class="fb-sep" aria-hidden="true"></span>' +
    '<button type="button" class="fb-btn fb-ic" data-fig="link" title="链接：给图片加网址（留空可移除；编辑时 Ctrl / Cmd + 点击预览）" aria-label="链接">' + figSvg(FIG_ICO.link) + '</button>' +
    '<button type="button" class="fb-btn fb-tx" data-fig="alt" title="描述：写入 Markdown 图片的 alt（读屏与图片加载失败时显示）" aria-label="描述">' + figSvg(FIG_ICO.desc) + '<span>描述</span></button>' +
    '<button type="button" class="fb-btn fb-tx" data-fig="ocr" title="OCR：识别图片里的文字，填入图片下方图注（识别结果可先修改，确认后随正文保存）" aria-label="OCR 识别图片文字">' + figSvg(FIG_ICO.ocr) + '<span>OCR</span></button>' +
    '<button type="button" class="fb-btn fb-tx" data-fig="cap" title="图注：编辑图片下方的文字说明（也可直接点击图片下方的图注文字修改）" aria-label="编辑图注">' + figSvg(FIG_ICO.cap) + '<span>图注</span></button>' +
    '<span class="fb-sep" aria-hidden="true"></span>' +
    '<button type="button" class="fb-btn fb-tx fb-menu-btn" data-fig="align" aria-haspopup="menu" aria-expanded="false" title="对齐方式：左对齐 / 居中 / 右对齐" aria-label="对齐方式">' + figSvg(FIG_ICO.align) + FIG_CHV + '</button>' +
    '<button type="button" class="fb-btn fb-tx fb-menu-btn" data-fig="style" aria-haspopup="menu" aria-expanded="false" title="样式：默认 / 圆角 / 描边 / 阴影" aria-label="样式">' + figSvg(FIG_ICO.style) + '<span>样式</span>' + FIG_CHV + '</button>' +
    '<button type="button" class="fb-btn fb-tx fb-menu-btn fb-more" data-fig="more" aria-haspopup="menu" aria-expanded="false" title="更多：替换图片 / 恢复默认样式 / 删除图片" aria-label="更多">' + figSvg(FIG_ICO.more) + FIG_CHV + '</button>';

  /* ---------- 图片属性（DOM <-> Markdown 注释行） ---------- */
  function figImgOf(fig) { return fig && fig.querySelector ? fig.querySelector('img') : null; }
  function figAlignOf(fig) {
    const al = String((fig && fig.style && fig.style.textAlign) || '').toLowerCase();
    return (al === 'left' || al === 'right') ? al : 'center';
  }
  function figApplyAlign(fig, al) {
    if (!fig) return;
    if (al === 'left' || al === 'right') fig.style.textAlign = al; else fig.style.removeProperty('text-align');
  }
  function figStyleOf(fig) {
    const a = String((fig && fig.getAttribute && fig.getAttribute('data-fig-style')) || '');
    if (a) return a;
    if (fig && fig.classList) {
      if (fig.classList.contains('fig-st-round')) return 'round';
      if (fig.classList.contains('fig-st-outline')) return 'outline';
      if (fig.classList.contains('fig-st-shadow')) return 'shadow';
    }
    return '';
  }
  function figApplyStyle(fig, s) {
    if (!fig) return;
    ['round', 'outline', 'shadow'].forEach(k => { try { fig.classList.toggle('fig-st-' + k, s === k); } catch (e) { /* ignore */ } });
    if (s === 'round' || s === 'outline' || s === 'shadow') fig.setAttribute('data-fig-style', s);
    else fig.removeAttribute('data-fig-style');
  }
  function figApplySize(img, w, h) {
    if (!img) return;
    if (w > 0) img.style.width = Math.round(w) + 'px'; else img.style.removeProperty('width');
    if (h > 0) img.style.height = Math.round(h) + 'px'; else img.style.removeProperty('height');
  }
  function figMetaLine(fig) {
    const img = figImgOf(fig);
    if (!img) return '';
    const parts = [];
    const w = parseInt(img.style.width, 10), h = parseInt(img.style.height, 10);
    if (w > 0 && w <= 6000) parts.push('w=' + w);
    if (h > 0 && h <= 6000) parts.push('h=' + h);
    const al = figAlignOf(fig);
    if (al === 'left' || al === 'right') parts.push('a=' + al);
    const st = figStyleOf(fig);
    if (st === 'round' || st === 'outline' || st === 'shadow') parts.push('s=' + st);
    return parts.join(' ');
  }
  function figSetLink(fig, href) {
    const img = figImgOf(fig);
    if (!img) return;
    let a = fig.querySelector('a');
    if (!href) { if (a) { fig.insertBefore(img, a); a.remove(); } return; }
    if (!a) { a = document.createElement('a'); fig.insertBefore(a, img); a.appendChild(img); }
    a.setAttribute('href', href);
    a.setAttribute('target', '_blank');
    a.setAttribute('rel', 'noopener noreferrer');
  }
  /* ---------- 悬浮条 / 下拉菜单 / 宽高面板 ---------- */
  function hideFigBar() { if (figBar) figBar.hidden = true; closeFigPops(); }
  function clearFigSel() {
    cancelFigCrop(true);
    if (cur && cur.figCap) figCapFinish(true, false);
    if (cur && cur.selFig) { try { cur.selFig.classList.remove('is-sel'); } catch (e) { /* ignore */ } }
    if (cur) cur.selFig = null;
    hideFigBar();
  }
  function hideFigPop() {
    if (figPop) figPop.hidden = true;
    if (figSizePop) figSizePop.hidden = true;
    if (figBar) figBar.querySelectorAll('[aria-expanded="true"]').forEach(b => b.setAttribute('aria-expanded', 'false'));
  }
  function closeFigPops() { hideFigPop(); }
  function ensureFigBar() {
    if (figBar && figBar.isConnected) return figBar;
    figBar = document.createElement('div');
    figBar.id = 'beFigBar';
    figBar.className = 'fig-bar';
    figBar.setAttribute('role', 'toolbar');
    figBar.setAttribute('aria-label', '图片工具');
    figBar.hidden = true;
    figBar.innerHTML = FIG_BAR_HTML;
    document.body.appendChild(figBar);
    /* 点浮条不抢走正文选区，图片保持选中 */
    figBar.addEventListener('mousedown', e => e.preventDefault());
    figBar.addEventListener('click', onFigBarClick);
    return figBar;
  }
  function ensureFigPop() {
    if (figPop && figPop.isConnected) return figPop;
    figPop = document.createElement('div');
    figPop.id = 'beFigPop';
    figPop.className = 'fig-pop';
    figPop.setAttribute('role', 'menu');
    figPop.hidden = true;
    document.body.appendChild(figPop);
    figPop.addEventListener('mousedown', e => e.preventDefault());
    figPop.addEventListener('click', onFigPopClick);
    return figPop;
  }
  function figPopItems(kind) {
    const fig = cur && cur.selFig;
    if (!fig) return '';
    if (kind === 'align') {
      return [['left', '左对齐'], ['center', '居中'], ['right', '右对齐']].map(it => {
        const on = figAlignOf(fig) === it[0];
        return '<button type="button" class="fp-item' + (on ? ' on' : '') + '" role="menuitemradio" aria-checked="' + (on ? 'true' : 'false') + '" data-fm="a:' + it[0] + '"><span class="fp-sw fp-swa fp-a-' + it[0] + '"></span><span>' + it[1] + '</span>' + FIG_CHK + '</button>';
      }).join('');
    }
    if (kind === 'style') {
      const curS = figStyleOf(fig);
      return [['', '默认'], ['round', '圆角'], ['outline', '描边'], ['shadow', '阴影']].map(it => {
        const on = curS === it[0];
        return '<button type="button" class="fp-item' + (on ? ' on' : '') + '" role="menuitemradio" aria-checked="' + (on ? 'true' : 'false') + '" data-fm="s:' + it[0] + '"><span class="fp-sw fp-swb fp-s-' + (it[0] || 'none') + '"></span><span>' + it[1] + '</span>' + FIG_CHK + '</button>';
      }).join('');
    }
    if (kind === 'more') {
      return '<button type="button" class="fp-item" role="menuitem" data-fm="x:replace"><span>替换图片…</span></button>' +
        '<button type="button" class="fp-item" role="menuitem" data-fm="x:reset"><span>恢复默认样式</span></button>' +
        '<button type="button" class="fp-item danger" role="menuitem" data-fm="x:del"><span>删除图片</span></button>';
    }
    return '';
  }
  function openFigPop(kind, btn) {
    if (!cur || !cur.selFig) return null;
    const pop = ensureFigPop();
    pop.innerHTML = figPopItems(kind);
    pop.setAttribute('data-kind', kind);
    pop.setAttribute('aria-label', kind === 'align' ? '对齐方式' : (kind === 'style' ? '图片样式' : '更多操作'));
    pop.hidden = false;
    const ar = btn.getBoundingClientRect();
    const pw = pop.offsetWidth || 150, ph = pop.offsetHeight || 120;
    let left = ar.left + ar.width / 2 - pw / 2;
    left = Math.max(8, Math.min(window.innerWidth - pw - 8, left));
    let top = ar.bottom + 6;
    if (top + ph > window.innerHeight - 8) top = Math.max(8, ar.top - ph - 6);
    pop.style.left = Math.round(left) + 'px';
    pop.style.top = Math.round(top) + 'px';
    btn.setAttribute('aria-expanded', 'true');
    const first = pop.querySelector('.fp-item');
    if (first) { try { first.focus({ preventScroll: true }); } catch (e) { /* ignore */ } }
    return pop;
  }
  function toggleFigMenu(kind, btn) {
    const same = figPop && !figPop.hidden && btn.getAttribute('aria-expanded') === 'true' && figPop.getAttribute('data-kind') === kind;
    closeFigPops();
    if (same) return;
    openFigPop(kind, btn);
  }
  function onFigBarClick(e) {
    const b = e.target && e.target.closest ? e.target.closest('[data-fig]') : null;
    if (!b || !cur || cur.readonly) return;
    if (!cur.selFig || !cur.article.contains(cur.selFig)) { clearFigSel(); return; }
    const act = b.getAttribute('data-fig');
    if (act === 'crop') { closeFigPops(); startFigCrop(); return; }
    if (act === 'rotate') { closeFigPops(); rotateFig(); return; }
    if (act === 'size') {
      const same = figSizePop && !figSizePop.hidden && figSizePop.getAttribute('data-anchor') === 'size';
      closeFigPops();
      if (!same) openFigSizePop(b);
      return;
    }
    if (act === 'alt') { closeFigPops(); editFigAlt(); return; }
    if (act === 'ocr') { closeFigPops(); runFigOcr(); return; }
    if (act === 'cap') { closeFigPops(); editFigCaption(); return; }
    if (act === 'link') { closeFigPops(); editFigLink(); return; }
    if (act === 'align' || act === 'style' || act === 'more') { toggleFigMenu(act, b); return; }
  }
  function onFigPopClick(e) {
    const it = e.target && e.target.closest ? e.target.closest('[data-fm]') : null;
    if (!it || !cur || cur.readonly) return;
    if (!cur.selFig || !cur.article.contains(cur.selFig)) { clearFigSel(); return; }
    const v = it.getAttribute('data-fm') || '';
    const fig = cur.selFig;
    closeFigPops();
    if (v.indexOf('a:') === 0) {
      const al = v.slice(2);
      if (al === figAlignOf(fig)) return;
      commitHistoryNow(); figApplyAlign(fig, al);
      markDirty(); commitSoon(); positionFigBar();
      toast('对齐方式已更新，保存后写入正文');
      return;
    }
    if (v.indexOf('s:') === 0) {
      const st = v.slice(2);
      if (st === figStyleOf(fig)) return;
      commitHistoryNow(); figApplyStyle(fig, st);
      markDirty(); commitSoon(); positionFigBar();
      toast('图片样式已更新，保存后写入正文');
      return;
    }
    if (v === 'x:replace') {
      const fi = cur.bar.querySelector('#beFigFile');
      if (fi) { fi.value = ''; fi.click(); }
      return;
    }
    if (v === 'x:reset') {
      commitHistoryNow();
      figApplySize(figImgOf(fig), 0, 0);
      figApplyAlign(fig, 'center');
      figApplyStyle(fig, '');
      figSetLink(fig, '');
      markDirty(); commitSoon(); positionFigBar();
      toast('已恢复图片默认样式，保存后写入正文');
      return;
    }
    if (v === 'x:del') { deleteFig(); return; }
  }
  function ensureFigSizePop() {
    if (figSizePop && figSizePop.isConnected) return figSizePop;
    figSizePop = document.createElement('div');
    figSizePop.id = 'beFigSizePop';
    figSizePop.className = 'fig-pop fig-size-pop';
    figSizePop.setAttribute('role', 'dialog');
    figSizePop.setAttribute('aria-label', '宽高');
    figSizePop.hidden = true;
    document.body.appendChild(figSizePop);
    return figSizePop;
  }
  function openFigSizePop(btn) {
    const fig = cur && cur.selFig;
    const img = figImgOf(fig);
    if (!img) return;
    const pop = ensureFigSizePop();
    const r = img.getBoundingClientRect();
    const ow = img.naturalWidth || Math.round(r.width), oh = img.naturalHeight || Math.round(r.height);
    const cw = Math.round(r.width) || ow, ch = Math.round(r.height) || oh;
    pop._ratio = (ow && oh) ? ow / oh : (cw / Math.max(1, ch));
    pop.innerHTML =
      '<div class="fps-row"><label>宽 <input id="figSizeW" type="number" min="16" max="6000" step="1" inputmode="numeric" aria-label="宽度（像素）" value="' + cw + '"> px</label>' +
      '<label>高 <input id="figSizeH" type="number" min="16" max="6000" step="1" inputmode="numeric" aria-label="高度（像素）" value="' + ch + '"> px</label></div>' +
      '<label class="fps-lock"><input id="figSizeLock" type="checkbox" checked> <span>锁定比例（改宽自动算高）</span></label>' +
      '<div class="fps-tip">单位为像素（16–6000）；保存后写入正文，换设备同样生效</div>' +
      '<div class="fps-foot"><button type="button" class="fp-btn" data-fs="reset">恢复原尺寸</button><button type="button" class="fp-btn primary" data-fs="ok">应用</button></div>';
    pop.hidden = false;
    pop.setAttribute('data-anchor', 'size');
    btn.setAttribute('aria-expanded', 'true');
    const ar = btn.getBoundingClientRect(), pw = pop.offsetWidth || 250, ph = pop.offsetHeight || 140;
    let left = ar.left + ar.width / 2 - pw / 2;
    left = Math.max(8, Math.min(window.innerWidth - pw - 8, left));
    let top = ar.bottom + 6;
    if (top + ph > window.innerHeight - 8) top = Math.max(8, ar.top - ph - 6);
    pop.style.left = Math.round(left) + 'px';
    pop.style.top = Math.round(top) + 'px';
    const iw = pop.querySelector('#figSizeW'), ih = pop.querySelector('#figSizeH'), lk = pop.querySelector('#figSizeLock');
    const num = (el, d) => { const n = Math.round(Number(el && el.value)); return isFinite(n) ? n : d; };
    if (iw) iw.addEventListener('input', () => { if (!lk || !lk.checked || !ih) return; const n = num(iw, 0); if (n > 0) ih.value = String(Math.max(1, Math.round(n / pop._ratio))); });
    if (ih) ih.addEventListener('input', () => { if (!lk || !lk.checked || !iw) return; const n = num(ih, 0); if (n > 0) iw.value = String(Math.max(1, Math.round(n * pop._ratio))); });
    if (iw) { iw.focus({ preventScroll: true }); iw.select(); }
    pop.onclick = (e) => {
      const b = e.target.closest ? e.target.closest('[data-fs]') : null;
      if (!b || !cur || cur.readonly) return;
      const fig2 = cur.selFig; const img2 = figImgOf(fig2);
      if (!img2) return;
      const act = b.getAttribute('data-fs');
      if (act === 'ok') {
        const w = num(iw, 0), h = num(ih, 0);
        if (w < 16 || w > 6000 || h < 16 || h > 6000) { toast('宽 / 高清在 16–6000 像素之间'); return; }
        commitHistoryNow();
        img2.style.width = Math.round(w) + 'px';
        img2.style.height = (lk && lk.checked) ? 'auto' : (Math.round(h) + 'px');
        closeFigPops(); positionFigBar();
        markDirty(); commitSoon();
        toast('已设置图片宽高（' + (lk && lk.checked ? Math.round(w) + ' × 按比例' : Math.round(w) + ' × ' + Math.round(h)) + '），保存后写入正文');
        return;
      }
      if (act === 'reset') {
        commitHistoryNow();
        figApplySize(img2, 0, 0);
        closeFigPops(); positionFigBar();
        markDirty(); commitSoon();
        toast('已恢复图片原始尺寸，保存后写入正文');
        return;
      }
    };
    pop.onkeydown = (e) => {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeFigPops(); }
      else if (e.key === 'Enter') { e.preventDefault(); const ok = pop.querySelector('[data-fs="ok"]'); if (ok) ok.click(); }
    };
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
  /* 浮条定位（v0.23.1 起避让图注 / 描述文字）：默认贴图片上方 10px（原行为）；上方空间不够（图片贴到编辑区顶）
     改放图片下方时，放到「图注 / 描述文字（含编辑框 figcaption）下方 10px」，不再压在文字上；
     上下都放不下时贴编辑区顶部（宁可压住图片本身，也不遮住图片下方的文字） */
  function positionFigBar() {
    if (!figBar) return;
    if (figCrop) { figBar.hidden = true; return; }
    if (!cur || !cur.selFig) { figBar.hidden = true; return; }
    const fig = cur.selFig;
    if (!cur.article.contains(fig)) { clearFigSel(); return; }
    /* 以图片本身（img）为基准：选中框与浮条都贴着这张图；浮条水平居中 */
    const r = (fig.querySelector('img') || fig).getBoundingClientRect();
    const pane = document.querySelector('#detailPane') || document.querySelector('.detail-pane');
    const paneTop = pane ? pane.getBoundingClientRect().top : 0;
    if (r.bottom < paneTop + 56 || r.top > window.innerHeight) { figBar.hidden = true; closeFigPops(); return; }
    figBar.hidden = false;
    const bw = figBar.offsetWidth || 360, bh = figBar.offsetHeight || 40;
    const minTop = paneTop + 56;
    const gap = 10, pad = 8;
    /* 图注文字底部（可见图注 fig-cap-live / 描述编辑框 fig-cap-edit 都算）；没有图注时就是图片底边 */
    let textBottom = r.bottom;
    fig.querySelectorAll('figcaption').forEach(c => {
      const cr = c.getBoundingClientRect();
      if (cr.height > 0 && cr.bottom > textBottom) textBottom = cr.bottom;
    });
    const above = r.top - bh - gap;              /* 图片上方 10px */
    const below = textBottom + gap;              /* 图注 / 描述文字下方 10px */
    let top;
    if (above >= minTop) top = above;            /* 首选：图片上方（不挡图注文字） */
    else if (below + bh <= window.innerHeight - pad) top = below;   /* 上方放不下：放到图注文字下方 */
    else top = minTop;                           /* 上下都放不下：贴编辑区顶部（只可能盖住图片，不盖文字） */
    let left = r.left + r.width / 2 - bw / 2;
    left = Math.max(8, Math.min(window.innerWidth - bw - 8, left));
    figBar.style.left = Math.round(left) + 'px';
    figBar.style.top = Math.round(top) + 'px';
  }
  function selectFig(fig) {
    if (!cur || cur.readonly || !fig || !cur.article.contains(fig)) return;
    if (cur.figCap) figCapFinish(true, false);
    if (cur.selFig !== fig) {
      closeFigPops();
      if (cur.selFig) cur.selFig.classList.remove('is-sel');
      cur.selFig = fig;
      fig.classList.add('is-sel');
    }
    try { cur.article.focus({ preventScroll: true }); } catch (e) { /* ignore */ }
    moveCaretAfter(fig);
    ensureFigBar();
    syncFigBarState();
    positionFigBar();
  }
  function syncFigBarState() {
    if (!figBar) return;
    const fig = cur && cur.selFig;
    const linkB = figBar.querySelector('[data-fig="link"]');
    if (linkB) linkB.classList.toggle('on', !!(fig && fig.querySelector('a[href]')));
  }
  /* v0.17.0：图片描述原位编辑 —— 点浮条「描述」在图片下方居中显示可编辑区（灰色占位「添加图片描述」，输入后消失）；
     回车 / 失焦把文字写进 img alt（Markdown 方括号），Esc 取消；描述为空则清空 alt
     v0.23.0：同一套原位编辑框也用于图片「图注」（figcaption.fig-cap-live，OCR 识别结果预填）：
     描述写 img alt；图注在 Markdown 里紧跟在图片下一行写 <!--gx-cap 文字-->，读 / 写模式都显示在图片下方 */
  function figLiveCapOf(fig) {
    if (!fig || !fig.children) return null;
    for (let i = 0; i < fig.children.length; i++) {
      const c = fig.children[i];
      if (c.tagName === 'FIGCAPTION' && c.classList.contains('fig-cap-live')) return c;
    }
    return null;
  }
  function figCapSetLive(fig, text) {
    const v = String(text == null ? '' : text).replace(/\s+/g, ' ').trim();
    let live = figLiveCapOf(fig);
    if (!v) { if (live) live.remove(); return; }
    if (!live) {
      live = document.createElement('figcaption');
      live.className = 'fig-cap-live';
      fig.appendChild(live);
    }
    live.style.display = '';
    live.textContent = v;
    live.title = '点击文字即可编辑图注';
  }
  /* v0.23.2：编辑区里已有的图注都挂上提示，提示用户可以直接点文字修改 */
  function figCapInitHints(root) {
    if (!root || !root.querySelectorAll) return;
    root.querySelectorAll('figcaption.fig-cap-live').forEach(c => { c.title = '点击文字即可编辑图注'; });
  }
  function figCapPlaceCaret(el, toEnd) {
    try { el.focus({ preventScroll: false }); } catch (e) { /* ignore */ }
    try {
      const r = document.createRange();
      r.selectNodeContents(el);
      r.collapse(!toEnd);
      const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(r);
      if (cur) cur.lastRange = null;
    } catch (e) { /* ignore */ }
  }
  function figCapAbort() {
    const st = cur && cur.figCap;
    if (!st) return;
    cur.figCap = null;
    if (st.live && st.live.isConnected) st.live.style.display = '';
    if (st.el && st.el.isConnected) st.el.remove();
    positionFigBar();   /* 编辑框收起、图注恢复显示后重新摆放浮条（它可能正贴着编辑框下方） */
  }
  function figCapFinish(commit, refocus) {
    const st = cur && cur.figCap;
    if (!st) return;
    cur.figCap = null;
    const el = st.el, fig = st.fig;
    const v = String((el && el.textContent) || '').replace(/\s+/g, ' ').trim();
    if (el && el.isConnected) el.remove();
    if (st.live && st.live.isConnected) st.live.style.display = '';
    const alive = !!(fig && fig.isConnected && cur && cur.article.contains(fig));
    if (commit && alive && v !== st.old) {
      if (st.mode === 'cap') {
        commitHistoryNow();
        figCapSetLive(fig, v);
        fig.removeAttribute('data-md-raw');
        markDirty(); commitSoon();
        toast(v ? '已更新图片图注，保存后写入正文' : '已清除图片图注，保存后写入正文');
      } else {
        const img = fig.querySelector('img');
        if (img) {
          commitHistoryNow();
          img.setAttribute('alt', v);
          fig.removeAttribute('data-md-raw');
          markDirty(); commitSoon();
          toast('已更新图片描述，保存后写入正文');
        }
      }
    }
    if (refocus && cur) {
      focusArticle();
      if (fig && fig.isConnected && cur.article.contains(fig)) moveCaretAfter(fig);
    }
    positionFigBar();   /* 编辑框关闭 / 图注增删改后高度有变，浮条跟着重算（不压住图注文字） */
  }
  /* 在 figure 末尾挂可编辑框（.fig-cap-edit）：initial 是编辑框初始内容，old 是当前已保存的值（用于判断是否改动） */
  function figCapOpen(fig, mode, initial, old) {
    closeFigPops();
    fig.querySelectorAll('.fig-cap-edit').forEach(n => n.remove());
    const live = figLiveCapOf(fig);
    if (live) live.style.display = 'none';   /* 编辑期间先藏起已有图注，避免上下出现两条 */
    const cap = document.createElement('figcaption');
    cap.className = 'fig-cap-edit' + (initial ? '' : ' is-empty');
    cap.setAttribute('contenteditable', 'true');
    cap.setAttribute('spellcheck', 'false');
    cap.setAttribute('role', 'textbox');
    cap.setAttribute('aria-label', mode === 'cap' ? '图片图注' : '图片描述');
    cap.setAttribute('data-ph', mode === 'cap' ? '添加图片图注（可先点 OCR 识别图中文字）' : '添加图片描述');
    if (initial) cap.textContent = initial;
    cap.addEventListener('input', () => {
      cap.classList.toggle('is-empty', !String(cap.textContent || '').trim());
      positionFigBar();   /* 换行让编辑框变高时，贴在下面的浮条同步下移，不盖住文字 */
    });
    cap.addEventListener('blur', () => {
      if (cur && cur.figCap && cur.figCap.el === cap) figCapFinish(true, false);
    });
    cap.addEventListener('paste', e => {
      e.preventDefault();
      const dt = e.clipboardData || window.clipboardData;
      const t = String((dt && dt.getData ? dt.getData('text/plain') : '') || '').replace(/\s+/g, ' ').trim();
      if (t) { try { document.execCommand('insertText', false, t); } catch (err) { /* ignore */ } }
    });
    fig.appendChild(cap);
    /* 描述框 / 图注框跟随图片对齐：左 / 右对齐时贴齐图片同侧（居中时由 CSS margin:auto 精确居中） */
    const figAl = figAlignOf(fig);
    if (figAl === 'left') { cap.style.marginLeft = '0'; cap.style.marginRight = 'auto'; }
    else if (figAl === 'right') { cap.style.marginLeft = 'auto'; cap.style.marginRight = '0'; }
    cur.figCap = { fig: fig, el: cap, old: old, mode: mode, live: live };
    figCapPlaceCaret(cap, true);
    positionFigBar();   /* 编辑框出现后图注变高：若浮条在下方，改贴到编辑框下面 */
  }
  function editFigAlt() {
    if (!cur || cur.readonly) return;
    const fig = cur && cur.selFig ? cur.selFig : null;
    const img = fig ? fig.querySelector('img') : null;
    if (!img) return;
    if (cur.figCap && cur.figCap.fig === fig && cur.figCap.mode === 'alt' && cur.figCap.el && cur.figCap.el.isConnected) {
      figCapPlaceCaret(cur.figCap.el, true);
      return;
    }
    if (cur.figCap) figCapFinish(true, false);
    const old = img.getAttribute('alt') || '';
    figCapOpen(fig, 'alt', old, old);
  }
  /* v0.23.0：图片图注原位编辑 —— preset 为预填文字（OCR 识别结果）；确认前不落库，Esc / 取消保留原图注 */
  function editFigCaption(fig, preset) {
    if (!cur || cur.readonly) return false;
    fig = fig || (cur && cur.selFig);
    if (!fig || !cur.article.contains(fig) || !fig.querySelector('img')) return false;
    if (cur.figCap && cur.figCap.fig === fig && cur.figCap.mode === 'cap' && cur.figCap.el && cur.figCap.el.isConnected) {
      figCapPlaceCaret(cur.figCap.el, true);
      return true;
    }
    if (cur.figCap) figCapFinish(true, false);
    const live = figLiveCapOf(fig);
    const old = live ? String(live.textContent || '').replace(/\s+/g, ' ').trim() : '';
    const initial = preset == null ? old : String(preset).replace(/\s+/g, ' ').trim();
    figCapOpen(fig, 'cap', initial, old);
    return true;
  }
  /* v0.23.2：点击图注文字 → 打开图注编辑框，并尽量把光标落到点击位置（点哪改哪）；落不到就放末尾 */
  function figCapCaretAtPoint(cap, x, y) {
    if (!cap) return false;
    try {
      let rng = null;
      if (document.caretRangeFromPoint) rng = document.caretRangeFromPoint(x, y);
      else if (document.caretPositionFromPoint) {
        const p = document.caretPositionFromPoint(x, y);
        if (p) { rng = document.createRange(); rng.setStart(p.offsetNode, p.offset); rng.collapse(true); }
      }
      if (rng && cap.contains(rng.startContainer)) {
        const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(rng);
        if (cur) cur.lastRange = null;
        return true;
      }
    } catch (e) { /* ignore */ }
    return false;
  }
  function editFigCaptionAt(fig, x, y) {
    if (!editFigCaption(fig)) return false;
    const cap = cur && cur.figCap && cur.figCap.el;
    if (!cap) return true;
    if (!figCapCaretAtPoint(cap, x, y)) figCapPlaceCaret(cap, true);
    return true;
  }
  /* v0.23.0：图片「OCR」—— 把当前图片发给本地 /api/v1/ocr（RapidOCR 离线识别），识别结果预填到图片下方图注编辑框；
     识别结果只是预填，用户确认（回车 / 失焦）后才写入正文，Esc 取消保留原图注 */
  let figOcrBusy = false;
  function figImageDataUrl(img) {
    const src = String((img && img.getAttribute('src')) || '').trim();
    if (!src) return Promise.reject(new Error('未找到图片'));
    if (/^data:image\//i.test(src)) return Promise.resolve(src);
    if (/^https?:\/\//i.test(src)) return Promise.reject(new Error('外链图片请先本地化后再识别'));
    return fetch(src, { credentials: 'same-origin' }).then(res => {
      if (!res.ok) throw new Error('读取图片失败（' + res.status + '）');
      return res.blob();
    }).then(blob => new Promise((resolve, reject) => {
      const fr = new FileReader();
      fr.onload = () => resolve(String(fr.result || ''));
      fr.onerror = () => reject(new Error('读取图片失败'));
      fr.readAsDataURL(blob);
    }));
  }
  function runFigOcr() {
    if (!cur || cur.readonly) return;
    const fig = cur && cur.selFig ? cur.selFig : null;
    const img = fig ? fig.querySelector('img') : null;
    if (!fig || !img) return;
    if (figOcrBusy) { toast('正在识别图片文字，请稍候…'); return; }
    figOcrBusy = true;
    const btn = figBar ? figBar.querySelector('[data-fig="ocr"]') : null;
    if (btn) { btn.disabled = true; btn.classList.add('is-busy'); }
    toast('正在识别图片文字…');
    figImageDataUrl(img).then(dataUrl => api('/ocr', {
      method: 'POST', body: JSON.stringify({ image: dataUrl }), timeout: 120000
    })).then(d => {
      const txt = String((d && d.text) || '').replace(/\r/g, '').split('\n').map(s => s.trim()).filter(Boolean).join(' ').trim();
      if (!cur || !cur.article.contains(fig)) return;
      if (!txt) { toast('图片里没有识别到文字，可直接手写图注'); return; }
      if (cur.selFig !== fig) selectFig(fig);   /* 识别期间若点了别的图片：切回发起识别的那张，结果落在它下面 */
      editFigCaption(fig, txt);
    }).catch(e => {
      toast((e && e.message) || '图片文字识别失败');
    }).finally(() => {
      figOcrBusy = false;
      if (btn) { btn.disabled = false; btn.classList.remove('is-busy'); }
    });
  }
  function editFigLink() {
    const fig = cur && cur.selFig ? cur.selFig : null;
    if (!fig || !figImgOf(fig)) return;
    const a = fig.querySelector('a[href]');
    const old = a ? String(a.getAttribute('href') || '') : '';
    modal(`<h2>图片链接</h2>
      <div class="warn-box">链接只允许 http:// 或 https:// 开头：正文里点图片仍是选中图片，按住 Ctrl / Cmd 点击可预览；留空并保存即可移除链接。</div>
      <div class="field"><input class="input" id="figLinkIn" maxlength="600" value="${esc(old)}" placeholder="https://" autocomplete="off"></div>
      <div class="foot"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="figLinkOk" type="button">保存链接</button></div>`);
    const inp = document.getElementById('figLinkIn');
    const ok = document.getElementById('figLinkOk');
    if (inp) { inp.focus(); inp.select(); }
    const apply = () => {
      if (!cur || !cur.selFig || !cur.article.contains(cur.selFig)) return;
      const f = cur.selFig;
      const v = String((inp && inp.value) || '').trim();
      if (v && !/^https?:\/\/[^\s]+$/i.test(v)) { toast('链接需以 http:// 或 https:// 开头'); return; }
      closeModal();
      if (v === old) return;
      commitHistoryNow();
      figSetLink(f, v);
      f.removeAttribute('data-md-raw');
      syncFigBarState();
      markDirty(); commitSoon();
      positionFigBar();
      toast(v ? '已设置图片链接，保存后写入正文' : '已移除图片链接，保存后生效');
    };
    if (ok) ok.onclick = apply;
    if (inp) inp.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); apply(); } });
  }
  function deleteFig() {
    if (!cur || cur.readonly || !cur.selFig) return;
    const fig = cur.selFig;
    if (!cur.article.contains(fig)) { clearFigSel(); return; }
    commitHistoryNow();
    if (cur.figCap) figCapAbort(); /* 正在编辑描述：随图一起丢弃，不单独提交 */
    clearFigSel();
    fig.remove();
    markDirty(); commitSoon(); syncTbState();
  }
  function figOutType(img) {
    const s = String((img && img.getAttribute('src')) || '');
    return (/^data:image\/jpe?g/i.test(s) || /\.jpe?g(\?|#|$)/i.test(s)) ? 'image/jpeg' : 'image/png';
  }
  function figRewriteImage(data, msg, before) {
    if (!cur || !cur.selFig) return;
    const fig = cur.selFig, img = figImgOf(fig);
    if (!img) return;
    commitHistoryNow();
    if (typeof before === 'function') before(img);
    img.setAttribute('src', data);
    if (img.style.width && img.style.height) img.style.height = '';
    fig.removeAttribute('data-md-raw');
    markDirty(); commitSoon(); positionFigBar();
    if (msg) toast(msg);
  }
  function rotateFig() {
    if (!cur || cur.readonly || !cur.selFig) return;
    const img = figImgOf(cur.selFig);
    if (!img) return;
    if (!img.naturalWidth || !img.naturalHeight) { toast('图片还没加载完，稍后再旋转'); return; }
    const w = img.naturalWidth, h = img.naturalHeight;
    const cv = document.createElement('canvas'); cv.width = h; cv.height = w;
    const ctx = cv.getContext('2d');
    if (!ctx) { toast('当前浏览器不支持旋转图片'); return; }
    ctx.translate(h, 0); ctx.rotate(Math.PI / 2); ctx.drawImage(img, 0, 0);
    const data = cv.toDataURL(figOutType(img));
    if (!/^data:image\/(?:png|jpe?g|webp);base64,/.test(data)) { toast('旋转失败，请重试'); return; }
    figRewriteImage(data, '已顺时针旋转 90°，保存后写入正文', function (im) {
      if (im.style.width && im.style.height) { const sw = im.style.width; im.style.width = im.style.height; im.style.height = sw; }
    });
  }
  /* ---------- 裁剪（遮罩 + 8 个拖动点 + Enter 完成 / Esc 取消） ---------- */
  const FIG_CROP_HANDLES = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'];
  function figCropHandleHtml() {
    return FIG_CROP_HANDLES.map(h => '<span class="fch fch-' + h + '" data-ch="' + h + '"></span>').join('');
  }
  function figCropHudHtml() {
    return '<div class="fig-crop-hud" id="figCropHud"><span>裁剪 <b id="figCropDim"></b></span><span class="fc-hint">拖动边角或内部调整保留区域</span><button type="button" class="fc-btn" data-fc="cancel">取消</button><button type="button" class="fc-btn primary" data-fc="ok">完成</button></div>';
  }
  function startFigCrop() {
    if (!cur || cur.readonly || !cur.selFig) return;
    const fig = cur.selFig, img = figImgOf(fig);
    if (!img) return;
    if (!img.naturalWidth || !img.naturalHeight) { toast('图片还没加载完，稍后再裁剪'); return; }
    if (figCrop) cancelFigCrop(true);
    const r = img.getBoundingClientRect();
    if (r.width < 48 || r.height < 48) { toast('图片显示面积太小，无法裁剪'); return; }
    const layer = document.createElement('div');
    layer.id = 'beFigCrop';
    layer.className = 'fig-crop-layer';
    layer.innerHTML = '<div class="fig-crop-box" id="figCropBox">' + figCropHandleHtml() + '</div>' + figCropHudHtml();
    document.body.appendChild(layer);
    figCrop = { fig: fig, img: img, rect: r, x: r.left, y: r.top, w: r.width, h: r.height, layer: layer, drag: null };
    closeFigPops();
    if (figBar) figBar.hidden = true;
    layer.addEventListener('mousedown', onFigCropDown);
    layer.addEventListener('click', onFigCropClick);
    window.addEventListener('scroll', onFigCropScroll, true);
    window.addEventListener('resize', onFigCropScroll, true);
    drawFigCropBox();
    toast('拖动边角调整裁剪区域，Enter 完成，Esc 取消');
  }
  function drawFigCropBox() {
    const c = figCrop;
    if (!c) return;
    const box = c.layer.querySelector('#figCropBox');
    if (box) {
      box.style.left = Math.round(c.x) + 'px';
      box.style.top = Math.round(c.y) + 'px';
      box.style.width = Math.round(c.w) + 'px';
      box.style.height = Math.round(c.h) + 'px';
    }
    const dim = c.layer.querySelector('#figCropDim');
    if (dim) {
      const sx = c.img.naturalWidth / c.rect.width, sy = c.img.naturalHeight / c.rect.height;
      dim.textContent = Math.max(1, Math.round(c.w * sx)) + ' × ' + Math.max(1, Math.round(c.h * sy)) + ' px';
    }
  }
  function onFigCropDown(e) {
    const c = figCrop;
    if (!c) return;
    if (e.target && e.target.closest && e.target.closest('.fig-crop-hud')) return;
    e.preventDefault();
    e.stopPropagation();
    const box = c.layer.querySelector('#figCropBox');
    const hEl = e.target && e.target.closest ? e.target.closest('.fch') : null;
    if (!hEl && box && !box.contains(e.target)) { applyFigCrop(); return; }
    c.drag = { hd: hEl ? hEl.getAttribute('data-ch') : 'move', sx: e.clientX, sy: e.clientY, x: c.x, y: c.y, w: c.w, h: c.h };
    document.addEventListener('mousemove', onFigCropMove, true);
    document.addEventListener('mouseup', onFigCropUp, true);
  }
  function onFigCropMove(e) {
    const c = figCrop;
    if (!c || !c.drag) return;
    const d = c.drag, R = c.rect, MIN = 24;
    const dx = e.clientX - d.sx, dy = e.clientY - d.sy;
    let x = d.x, y = d.y, w = d.w, h = d.h;
    if (d.hd === 'move') {
      x = Math.max(R.left, Math.min(R.right - w, d.x + dx));
      y = Math.max(R.top, Math.min(R.bottom - h, d.y + dy));
    } else {
      let l = d.x, t = d.y, r = d.x + d.w, b = d.y + d.h;
      if (d.hd.indexOf('w') >= 0) l = Math.max(R.left, Math.min(r - MIN, d.x + dx));
      if (d.hd.indexOf('e') >= 0) r = Math.min(R.right, Math.max(l + MIN, d.x + d.w + dx));
      if (d.hd.indexOf('n') >= 0) t = Math.max(R.top, Math.min(b - MIN, d.y + dy));
      if (d.hd.indexOf('s') >= 0) b = Math.min(R.bottom, Math.max(t + MIN, d.y + d.h + dy));
      x = l; y = t; w = r - l; h = b - t;
    }
    c.x = x; c.y = y; c.w = w; c.h = h;
    drawFigCropBox();
  }
  function onFigCropUp() {
    if (!figCrop) return;
    figCrop.drag = null;
    try { document.removeEventListener('mousemove', onFigCropMove, true); document.removeEventListener('mouseup', onFigCropUp, true); } catch (e) { /* ignore */ }
  }
  function onFigCropClick(e) {
    const b = e.target && e.target.closest ? e.target.closest('[data-fc]') : null;
    if (!b) return;
    e.preventDefault(); e.stopPropagation();
    if (b.getAttribute('data-fc') === 'ok') applyFigCrop(); else cancelFigCrop();
  }
  function onFigCropScroll() {
    if (!figCrop) return;
    cancelFigCrop(true);
    toast('页面滚动了，已退出裁剪');
  }
  function finishFigCrop() {
    const c = figCrop;
    if (!c) return;
    figCrop = null;
    try {
      document.removeEventListener('mousemove', onFigCropMove, true);
      document.removeEventListener('mouseup', onFigCropUp, true);
      window.removeEventListener('scroll', onFigCropScroll, true);
      window.removeEventListener('resize', onFigCropScroll, true);
    } catch (e) { /* ignore */ }
    if (c.layer && c.layer.parentNode) c.layer.parentNode.removeChild(c.layer);
    if (cur && cur.selFig === c.fig) { ensureFigBar(); positionFigBar(); }
  }
  function cancelFigCrop(silent) {
    if (!figCrop) return;
    const had = figCrop.fig;
    finishFigCrop();
    if (!silent && had && cur && cur.selFig === had) toast('已取消裁剪');
  }
  function applyFigCrop() {
    const c = figCrop;
    if (!c) return;
    const img = c.img, R = c.rect;
    const full = Math.abs(c.x - R.left) < 1 && Math.abs(c.y - R.top) < 1 && Math.abs(c.w - R.width) < 1 && Math.abs(c.h - R.height) < 1;
    if (full) { cancelFigCrop(true); toast('裁剪区域仍然是整张图：先拖动边角选出一块再点完成'); return; }
    const sx = img.naturalWidth / R.width, sy = img.naturalHeight / R.height;
    const px = Math.max(0, Math.round((c.x - R.left) * sx)), py = Math.max(0, Math.round((c.y - R.top) * sy));
    const pw = Math.max(1, Math.round(c.w * sx)), ph = Math.max(1, Math.round(c.h * sy));
    const cw = Math.min(pw, img.naturalWidth - px), ch = Math.min(ph, img.naturalHeight - py);
    if (cw < 1 || ch < 1) { cancelFigCrop(true); toast('裁剪区域太小，请重新选择'); return; }
    const cv = document.createElement('canvas'); cv.width = cw; cv.height = ch;
    const ctx = cv.getContext('2d');
    if (!ctx) { cancelFigCrop(true); toast('当前浏览器不支持裁剪图片'); return; }
    ctx.drawImage(img, px, py, cw, ch, 0, 0, cw, ch);
    const data = cv.toDataURL(figOutType(img));
    if (!/^data:image\/(?:png|jpe?g|webp);base64,/.test(data)) { cancelFigCrop(true); toast('裁剪失败，请重试'); return; }
    finishFigCrop();
    figRewriteImage(data, '已裁剪图片（' + cw + ' × ' + ch + '），保存后写入正文');
  }

  /* ======================================================================
     五之二、代码区 / 代码块（v0.14.0 · Code Block）
     节点模型（与 app.js mdToHtml 共用）：
       <div class="code-block" data-language="cmd">
         <div class="code-block__header" contenteditable="false">标签 + 复制按钮（编辑器 UI，不属于正文）</div>
         <pre class="code-block__body"><code class="language-cmd">…纯文本…</code></pre>
       </div>
     菜单命令：包裹选区为代码区（wrap）/ 插入代码区（insert）/ 取消代码区（unwrap）+ 切换语言；
     复制按钮只复制正文 <code> 的纯文本（含空格 / 缩进 / 换行），对勾反馈 1.5s，不进撤销历史与选区。
     ====================================================================== */
  const CODE_LANGS = [['plaintext', 'text'], ['cmd', 'CMD'], ['powershell', 'PowerShell'], ['bash', 'Bash'],
    ['python', 'Python'], ['json', 'JSON'], ['sql', 'SQL']];
  let lastCodeLang = 'plaintext';
  const CB_COPY_ICONS = '<svg class="ic code-copy-ic" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5.4" y="5.4" width="7.8" height="7.8" rx="1.7"></rect><path d="M10.6 5.4V4.1A1.5 1.5 0 0 0 9.1 2.6H4.1A1.5 1.5 0 0 0 2.6 4.1v5a1.5 1.5 0 0 0 1.5 1.5h1.3"></path></svg>' +
    '<svg class="ic code-check-ic" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.2 8.4l3.1 3.1 6.5-6.4"></path></svg>';

  function cbLang(lang) { return codeNormLang(lang); }
  function cbLabel(lang, label) { return codeLabelOf(lang, label); }
  function cbCodeOf(block) {
    return block ? (block.querySelector('.code-block__body code') || block.querySelector('pre.code-block__body') || block.querySelector('code')) : null;
  }
  /* 正文区文本节点 / <br>（<br> 按 1 个换行计；不含标题栏） */
  function cbItems(code) {
    const out = [];
    const walk = (parent) => {
      for (const ch of parent.childNodes) {
        if (ch.nodeType === 3) out.push({ node: ch, len: (ch.nodeValue || '').length, br: false });
        else if (ch.nodeType === 1) {
          if (ch.tagName === 'BR') out.push({ node: ch, len: 1, br: true });
          else walk(ch);
        }
      }
    };
    if (code) walk(code);
    return out;
  }
  function cbText(code) {
    return cbItems(code).map(it => it.br ? '\n' : (it.node.nodeValue || '')).join('').replace(/\u200B/g, '');
  }
  function cbSetText(code, txt) {
    while (code.firstChild) code.removeChild(code.firstChild);
    const s = String(txt == null ? '' : txt);
    if (s) code.appendChild(document.createTextNode(s));
  }
  /* 片段 / 范围 → 纯文本（<br> → 换行；跳过标题栏 / 办公块 / 图片等非文字 chrome） */
  function cbFragText(frag) {
    let out = '';
    const BLOCK = /^(P|DIV|LI|H[1-6]|BLOCKQUOTE|TABLE|TR|UL|OL|SECTION|ARTICLE)$/;
    const walk = (node) => {
      for (const ch of node.childNodes) {
        if (ch.nodeType === 3) { out += ch.nodeValue || ''; continue; }
        if (ch.nodeType !== 1) continue;
        const tag = ch.tagName;
        if (ch.classList && (ch.classList.contains('code-block__header') || ch.classList.contains('of-block') || ch.classList.contains('md-figure'))) continue;
        if (tag === 'BR') { out += '\n'; continue; }
        if (tag === 'IMG' || tag === 'HR' || tag === 'VIDEO' || tag === 'AUDIO') continue;
        if (ch.classList && ch.classList.contains('code-block__body')) { out += ch.textContent || ''; continue; }
        if (ch.classList && ch.classList.contains('code-block')) { walk(ch); continue; }
        const blk = BLOCK.test(tag);
        if (blk && out && !/\n$/.test(out)) out += '\n';
        walk(ch);
        if (blk && out && !/\n$/.test(out)) out += '\n';
      }
    };
    walk(frag);
    return out.replace(/\u200B/g, '');
  }
  /* 把选区边界换算成代码区纯文本里的字符偏移（换行按 1 计） */
  function cbOffsetInCode(code, range, which) {
    if (!code || !range) return 0;
    const c = which === 'end' ? range.endContainer : range.startContainer;
    const o = which === 'end' ? range.endOffset : range.startOffset;
    if (!(c === code || (c && code.contains(c)))) {
      try { return range.comparePoint(code, 0) > 0 ? cbText(code).length : 0; } catch (e) { return 0; }
    }
    const r = document.createRange();
    r.selectNodeContents(code);
    try { r.setEnd(c, o); } catch (e) { return 0; }
    if (r.collapsed) return 0;
    try { return cbFragText(r.cloneContents()).length; } catch (e) { return 0; }
  }
  /* 把光标放到代码区正文的指定字符偏移处（0 = 首行行首，cbText.length = 末尾） */
  function cbSetCaret(code, pos) {
    if (!code) return;
    const sel = window.getSelection();
    if (!sel) return;
    const r = document.createRange();
    const items = cbItems(code);
    let acc = 0, done = false;
    for (const it of items) {
      const end = acc + it.len;
      if (pos <= end) {
        if (it.br) r.setStartBefore(it.node);
        else r.setStart(it.node, Math.max(0, Math.min(it.len, pos - acc)));
        r.collapse(true); done = true; break;
      }
      acc = end;
    }
    if (!done) { r.selectNodeContents(code); r.collapse(false); }
    sel.removeAllRanges(); sel.addRange(r);
    if (cur) cur.lastRange = r.cloneRange();
  }
  function cbSetCaretPara(p, pos) {
    const sel = window.getSelection();
    if (!sel) return;
    const r = document.createRange();
    let acc = 0, done = false;
    for (const ch of p.childNodes) {
      if (ch.nodeType === 3) {
        const len = (ch.nodeValue || '').length;
        if (pos <= acc + len) { r.setStart(ch, Math.max(0, pos - acc)); r.collapse(true); done = true; break; }
        acc += len;
      } else if (ch.nodeType === 1 && ch.tagName === 'BR') {
        if (pos <= acc) { r.setStartBefore(ch); r.collapse(true); done = true; break; }
        acc += 1;
      }
    }
    if (!done) { r.selectNodeContents(p); r.collapse(false); }
    sel.removeAllRanges(); sel.addRange(r);
    if (cur) cur.lastRange = r.cloneRange();
  }
  function cbBlockOf(node) {
    if (!cur) return null;
    const el = node && node.nodeType === 1 ? node : (node && node.parentElement);
    const b = el && el.closest ? el.closest('.code-block') : null;
    return b && cur.article.contains(b) ? b : null;
  }
  function cbBlocksInRange(r) {
    if (!cur || !r) return [];
    const sb = topBlockOf(r.startContainer), eb = topBlockOf(r.endContainer);
    if (!sb || !eb) return [];
    const blocks = Array.from(cur.article.children);
    let si = blocks.indexOf(sb), ei = blocks.indexOf(eb);
    if (si < 0 || ei < 0) return [];
    if (ei < si) { const t = si; si = ei; ei = t; }
    return blocks.slice(si, ei + 1).filter(b => b.classList && b.classList.contains('code-block'));
  }
  function cbClip(r, b) {
    const rr = document.createRange();
    rr.selectNodeContents(b);
    try {
      if (r.compareBoundaryPoints(Range.START_TO_START, rr) > 0) rr.setStart(r.startContainer, r.startOffset);
      if (r.compareBoundaryPoints(Range.END_TO_END, rr) < 0) rr.setEnd(r.endContainer, r.endOffset);
    } catch (e) { return null; }
    return rr;
  }
  /* 同步单个代码区：标签（label 覆盖 > language 映射）、code 类名、空态占位 / 复制按钮禁用、缺标题栏自动补齐 */
  function cbSync(block) {
    if (!block || !block.classList || !block.classList.contains('code-block')) return;
    const rawLang = block.getAttribute('data-language') || '';
    const lg = cbLang(rawLang);
    if (block.getAttribute('data-language') !== lg) block.setAttribute('data-language', lg);
    const labelAttr = String(block.getAttribute('data-label') || '').trim();
    const lb = cbLabel(lg, labelAttr);
    const code = block.querySelector('.code-block__body code') || block.querySelector('code');
    if (!code) return;
    if (code.className !== 'language-' + lg) code.className = 'language-' + lg;
    let header = block.firstElementChild && block.firstElementChild.classList && block.firstElementChild.classList.contains('code-block__header') ? block.firstElementChild : null;
    if (!header) header = block.querySelector('.code-block__header');
    if (!header) {
      header = document.createElement('div');
      header.className = 'code-block__header';
      header.setAttribute('contenteditable', 'false');
      header.innerHTML = '<span class="code-block__label"></span><button class="code-block__copy" type="button" title="复制代码">' + CB_COPY_ICONS + '</button>';
      block.insertBefore(header, block.firstChild);
    } else if (block.firstElementChild !== header) {
      block.insertBefore(header, block.firstChild);
    }
    const lbEl = header.querySelector('.code-block__label');
    if (lbEl) { lbEl.textContent = lb; lbEl.title = lb; }
    const btn = header.querySelector('.code-block__copy');
    const raw = cbText(code);
    const empty = raw === '';
    block.setAttribute('data-empty', empty ? '1' : '0');
    if (btn) {
      btn.setAttribute('title', '复制代码');
      btn.setAttribute('aria-label', '复制 ' + lb + ' 代码');
      if (empty) {
        btn.setAttribute('aria-disabled', 'true');
        if (btn._copyTimer) { clearTimeout(btn._copyTimer); btn._copyTimer = 0; }
        btn.classList.remove('is-copied');
      } else {
        btn.removeAttribute('aria-disabled');
      }
    }
  }
  function cbSyncAll() {
    if (!cur || !cur.article) return;
    cur.article.querySelectorAll('.code-block').forEach(cbSync);
  }
  function cbSyncFromNode(node) {
    const b = cbBlockOf(node);
    if (b) cbSync(b);
  }
  function cbClearTimers(rootEl) {
    if (!rootEl) return;
    rootEl.querySelectorAll('.code-block__copy').forEach(b => {
      if (b._copyTimer) { clearTimeout(b._copyTimer); b._copyTimer = 0; }
      b.classList.remove('is-copied');
    });
  }
  function cbMake(lang, text) {
    const tmp = document.createElement('div');
    tmp.innerHTML = codeBlockHtml(text == null ? '' : text, cbLang(lang), '');
    const blk = tmp.firstElementChild;
    cbSync(blk);
    return blk;
  }
  function cbEmptyPara(p) {
    if (!p || p.tagName !== 'P') return false;
    if (p.querySelector('img,hr,table,video,audio,.of-block,.code-block')) return false;
    return String(p.textContent || '').replace(/\u200B/g, '').trim() === '';
  }
  /* 代码区落在正文末尾时补一个空段落（否则之后无处落光标继续写普通段落） */
  function cbEnsureTail(blk) {
    if (!blk || !cur || blk.parentNode !== cur.article) return;
    if (blk === cur.article.lastElementChild) {
      const p = document.createElement('p'); p.innerHTML = '<br>';
      cur.article.appendChild(p);
    }
  }
  function cbInsertPlain(range, text) {
    if (!cur || !range) return;
    try {
      range.deleteContents();
      const tn = document.createTextNode(text);
      range.insertNode(tn);
      const after = document.createRange();
      after.setStart(tn, tn.nodeValue.length);
      after.collapse(true);
      const sel = window.getSelection();
      if (sel) { sel.removeAllRanges(); sel.addRange(after); }
      cur.lastRange = after.cloneRange();
    } catch (e) { /* ignore */ }
  }
  /* Shift+Tab：当前行 / 选中各行去掉最多 2 个前导空格（或 1 个制表符） */
  function cbOutdent(code, range) {
    const txt = cbText(code);
    const a = cbOffsetInCode(code, range, 'start'), b = cbOffsetInCode(code, range, 'end');
    const lineStart = (pos) => pos <= 0 ? 0 : (txt.lastIndexOf('\n', pos - 1) + 1);
    const start = lineStart(a);
    let endProbe = b;
    if (b > a && lineStart(b) === b) endProbe = b - 1;
    let end = txt.indexOf('\n', Math.max(start, endProbe));
    if (end < 0) end = txt.length;
    let removed = 0;
    const lines = txt.slice(start, end).split('\n').map(line => {
      const m = line.match(/^( {1,2}|\t)/);
      if (m) { removed += m[0].length; return line.slice(m[0].length); }
      return line;
    });
    if (!removed) return false;
    cbSetText(code, txt.slice(0, start) + lines.join('\n') + txt.slice(end));
    cbSetCaret(code, Math.max(start, a - Math.min(2, removed)));
    return true;
  }

  /* ---- 菜单命令 1：包裹选区为代码区（CreateCodeBlock） ---- */
  function cbPartial(block, range) {
    if (!range || range.collapsed) return null;
    let frag;
    try { frag = range.cloneContents(); } catch (e) { return null; }
    if (block.classList && block.classList.contains('code-block')) {
      const txt = cbFragText(frag);
      if (!txt) return null;
      return cbMake(cbLang(block.getAttribute('data-language') || 'plaintext'), txt);
    }
    const sh = block.cloneNode(false);
    if (sh.removeAttribute) sh.removeAttribute('id');
    sh.appendChild(frag);
    if (!String(sh.textContent || '').replace(/\u200B/g, '').trim() && !sh.querySelector('img,hr,table,video,audio')) return null;
    return sh;
  }
  function cbWrap() {
    if (!canEdit()) return false;
    const r = getRange();
    if (!r) { toast('请先把光标放到正文里'); return false; }
    if (r.collapsed) { toast('请先选中要变成代码区的文字'); return false; }
    const sb = topBlockOf(r.startContainer), eb = topBlockOf(r.endContainer);
    if (!sb || !eb) { toast('请先选中要变成代码区的文字'); return false; }
    const blocks = Array.from(cur.article.children);
    let si = blocks.indexOf(sb), ei = blocks.indexOf(eb);
    if (si < 0 || ei < 0) return false;
    if (ei < si) { const t = si; si = ei; ei = t; }
    const span = blocks.slice(si, ei + 1);
    const startB = span[0], endB = span[span.length - 1];
    /* language 继承原代码区，否则 plaintext */
    let lang = 'plaintext';
    for (const b of span) {
      if (b.classList && b.classList.contains('code-block')) { lang = cbLang(b.getAttribute('data-language') || 'plaintext'); break; }
    }
    /* 逐块取选中的纯文本（跨块按原顺序，块间以换行衔接） */
    const texts = [];
    span.forEach(b => {
      const sub = cbClip(r, b);
      if (!sub || sub.collapsed) return;
      try { texts.push(cbFragText(sub.cloneContents())); } catch (e) { /* ignore */ }
    });
    const codeTxt = texts.join('\n').replace(/^\n+/, '').replace(/\n+$/, '');
    /* 选区边界在块中间时：前后余下内容保留为普通块（拆分原块） */
    const preR = document.createRange();
    preR.selectNodeContents(startB);
    try { preR.setEnd(r.startContainer, r.startOffset); } catch (e) { /* ignore */ }
    const beforeNode = cbPartial(startB, preR);
    const postR = document.createRange();
    try { postR.setStart(r.endContainer, r.endOffset); } catch (e) { /* ignore */ }
    postR.setEnd(endB, endB.childNodes.length);
    const afterNode = cbPartial(endB, postR);
    commitHistoryNow();
    const parent = startB.parentNode;
    if (!parent) return false;
    const codeBlock = cbMake(lang, codeTxt);
    if (beforeNode) parent.insertBefore(beforeNode, startB);
    parent.insertBefore(codeBlock, startB);
    if (afterNode) parent.insertBefore(afterNode, startB);
    span.forEach(b => { if (b.parentNode) b.parentNode.removeChild(b); });
    cbEnsureTail(codeBlock);
    cbSyncAll();
    focusArticle();
    cbSetCaret(cbCodeOf(codeBlock), cbText(cbCodeOf(codeBlock)).length);
    markDirty(); commitHistoryNow(); syncTbState(); cbUpdateMenuIfOpen();
    toast('已包裹为代码区');
    return true;
  }

  /* ---- 菜单命令 2：插入代码区（InsertCodeBlock） ---- */
  function cbInsert(lang) {
    if (!canEdit()) return false;
    const r = getRange();
    if (!r) { toast('请先把光标放到正文里再插入代码区'); return false; }
    const lg = cbLang(lang || lastCodeLang);
    commitHistoryNow();
    const blk = topBlockOf(r.startContainer);
    const nb = cbMake(lg, '');
    if (blk && blk.parentNode === cur.article && cbEmptyPara(blk)) {
      blk.parentNode.replaceChild(nb, blk); /* 空段落：原位转换 */
    } else if (blk && blk.parentNode === cur.article) {
      blk.parentNode.insertBefore(nb, blk.nextSibling); /* 否则在光标所在块之后插入 */
    } else {
      cur.article.appendChild(nb);
    }
    cbEnsureTail(nb);
    lastCodeLang = lg;
    cbSyncAll();
    focusArticle();
    cbSetCaret(cbCodeOf(nb), 0);
    markDirty(); commitHistoryNow(); syncTbState(); cbUpdateMenuIfOpen();
    return true;
  }

  /* ---- 菜单命令 3：取消代码区（UnwrapCodeBlock） ---- */
  function cbUnwrap() {
    if (!canEdit()) return false;
    const r = getRange();
    if (!r) { toast('请先把光标放到正文里'); return false; }
    const targets = cbBlocksInRange(r);
    if (!targets.length) { toast('光标不在代码区里，或选区没有选中代码区'); return false; }
    const startBlk = cbBlockOf(r.startContainer);
    const caretInfo = (r.collapsed && startBlk) ? { blk: startBlk, pos: cbOffsetInCode(cbCodeOf(startBlk), r, 'start') } : null;
    commitHistoryNow();
    let lastP = null, caretPara = null;
    targets.forEach(blk => {
      const code = cbCodeOf(blk);
      const txt = code ? cbText(code) : '';
      const p = document.createElement('p');
      if (!txt) p.innerHTML = '<br>';
      else {
        txt.split('\n').forEach((ln, idx) => {
          if (idx) p.appendChild(document.createElement('br'));
          if (ln) p.appendChild(document.createTextNode(ln));
        });
      }
      if (blk.parentNode) blk.parentNode.replaceChild(p, blk);
      lastP = p;
      if (caretInfo && caretInfo.blk === blk) caretPara = p;
    });
    cbSyncAll();
    focusArticle();
    if (caretPara) cbSetCaretPara(caretPara, caretInfo.pos);
    else if (lastP) cbSetCaretPara(lastP, String(lastP.textContent || '').length);
    markDirty(); commitHistoryNow(); syncTbState(); cbUpdateMenuIfOpen();
    toast('已取消代码区（文字保留为普通段落）');
    return true;
  }

  /* ---- 可选扩展：切换平台 / 语言标签（写入 data-language；仅影响标签与高亮，不改正文） ---- */
  function cbSetLang(lang) {
    const lg = cbLang(lang);
    lastCodeLang = lg;
    const r = getRange();
    const blk = r ? cbBlockOf(r.startContainer) : null;
    if (!blk) { toast('已选择语言：' + cbLabel(lg) + '（将用于下一个新代码区）'); cbUpdateMenuIfOpen(); return true; }
    if (!canEdit()) return false;
    if (cbLang(blk.getAttribute('data-language') || 'plaintext') === lg && !blk.getAttribute('data-label')) { cbUpdateMenuIfOpen(); return true; }
    commitHistoryNow();
    blk.setAttribute('data-language', lg);
    blk.removeAttribute('data-label');
    cbSync(blk);
    markDirty(); commitHistoryNow(); syncTbState(); cbUpdateMenuIfOpen();
    toast('代码区语言已切换为 ' + cbLabel(lg));
    return true;
  }

  /* ---- 粘贴 <pre><code> / 外部带标题栏示例 → 识别为代码区 ---- */
  function cbPasteCodeInfo(html, plain) {
    const h = String(html || '');
    if (!h || !/<pre\b/i.test(h)) return null;
    let doc = null;
    try { doc = new DOMParser().parseFromString(h, 'text/html'); } catch (e) { return null; }
    if (!doc) return null;
    const pre = doc.querySelector('pre');
    if (!pre) return null;
    const codeEl = pre.querySelector('code') || pre;
    let text = String(codeEl.textContent || '').replace(/\r\n?/g, '\n');
    /* 只取代码正文：<pre> 末尾用于闭合排版的单个换行不算内容 */
    if (/\n$/.test(text)) text = text.replace(/\n$/, '');
    if (!text.trim() && !String(plain || '').trim()) return null;
    let lang = '';
    const cls = String(codeEl.getAttribute('class') || '') + ' ' + String(pre.getAttribute('class') || '');
    const m = cls.match(/\b(?:language|lang)-([a-z0-9_+#.-]+)/i);
    if (m) lang = m[1];
    let label = '';
    const host = pre.closest ? pre.closest('[data-language], .code-block') : null;
    if (!lang && host) lang = host.getAttribute('data-language') || '';
    if (host) label = host.getAttribute('data-label') || '';
    return { text, lang: cbLang(lang || 'plaintext'), label };
  }
  function cbPasteAsCodeBlock(info) {
    if (!canEdit() || !info) return;
    const r = getRange();
    if (!r) return;
    commitHistoryNow();
    const blk = topBlockOf(r.startContainer);
    const nb = cbMake(info.lang, info.text);
    if (info.label) nb.setAttribute('data-label', info.label);
    if (blk && blk.parentNode === cur.article && cbEmptyPara(blk)) blk.parentNode.replaceChild(nb, blk);
    else if (blk && blk.parentNode === cur.article) blk.parentNode.insertBefore(nb, blk.nextSibling);
    else cur.article.appendChild(nb);
    cbEnsureTail(nb);
    cbSync(nb);
    focusArticle();
    const code = cbCodeOf(nb);
    cbSetCaret(code, cbText(code).length);
    markDirty(); commitHistoryNow(); syncTbState();
    toast('已粘贴为代码区');
  }

  /* ---- 「代码区 ▾」下拉菜单 ---- */
  function cbMenuState() {
    const st = { wrap: false, insert: false, unwrap: false, lang: lastCodeLang, inCode: false };
    if (!cur) return st;
    st.insert = canEdit();
    const r = getRange();
    if (!r) return st;
    st.wrap = canEdit() && !r.collapsed;
    const cb = cbBlockOf(r.startContainer);
    st.inCode = !!cb;
    st.unwrap = canEdit() && (!!cb || cbBlocksInRange(r).length > 0);
    st.lang = cb ? cbLang(cb.getAttribute('data-language') || 'plaintext') : lastCodeLang;
    return st;
  }
  function cbMenuHtml() {
    const st = cbMenuState();
    const item = (act, label, hint, on) => '<button class="bb-menu-item code-mi" type="button" role="menuitem" data-code="' + act + '"' + (on ? '' : ' disabled aria-disabled="true"') + '><span class="cmi-t">' + label + '</span><kbd>' + hint + '</kbd></button>';
    return '<span class="bb-pop-lb">代码区</span>' +
      item('wrap', '包裹选区为代码区', st.wrap ? '选中文字即可' : '先选中文字', st.wrap) +
      item('insert', '插入代码区', '在光标处插入', st.insert) +
      item('unwrap', '取消代码区', st.unwrap ? '文字保留' : '光标在代码区内', st.unwrap) +
      '<span class="bp-sep"></span>' +
      '<span class="bb-pop-lb">代码语言<span class="cpl-sub">当前代码区 / 下一个</span></span>' +
      '<div class="code-langs" role="group" aria-label="代码语言">' +
      CODE_LANGS.map(([v, lb]) => '<button class="code-lang' + (st.lang === v ? ' on' : '') + '" type="button" data-clang="' + v + '" aria-pressed="' + (st.lang === v) + '">' + lb + '</button>').join('') +
      '</div>';
  }
  function cbPopEl() { return cur && cur.bar ? cur.bar.querySelector('#beCodePop') : null; }
  function cbBtnEl() { return cur && cur.bar ? cur.bar.querySelector('#beCodeBtn') : null; }
  function cbClosePop() {
    const p = cbPopEl(), b = cbBtnEl();
    if (p) p.hidden = true;
    if (b) b.setAttribute('aria-expanded', 'false');
  }
  function cbUpdateMenuIfOpen() {
    const p = cbPopEl();
    if (p && !p.hidden) p.innerHTML = cbMenuHtml();
  }
  /* v0.17.0：代码区菜单入口并入「＋ 插入」下拉（工具栏不再单列重复的代码区按钮）；anchor = 触发按钮 */
  function cbOpenPopAt(anchor) {
    const pop = cbPopEl();
    if (!pop || !cur || cur.readonly) return;
    closePops();
    pop.innerHTML = cbMenuHtml();
    pop.hidden = false;
    let r;
    try { r = anchor.getBoundingClientRect(); } catch (e) { return; }
    const pw = pop.offsetWidth || 252, ph = pop.offsetHeight || 250;
    const left = Math.max(8, Math.min(window.innerWidth - pw - 8, r.left));
    let top = r.bottom + 6;
    if (top + ph > window.innerHeight - 8) top = Math.max(8, r.top - ph - 6);
    pop.style.left = Math.round(left) + 'px';
    pop.style.top = Math.round(top) + 'px';
  }
  function cbTogglePop(anchor) {
    const pop = cbPopEl(), btn = anchor || cbBtnEl();
    if (!pop || !btn) return;
    if (!pop.hidden) { cbClosePop(); return; }
    cbOpenPopAt(btn);
  }

  /* ---- 代码区复制按钮（全局委托，只读 / 锁定也能复制） ---- */
  function cbLiveRegion() {
    let el = document.getElementById('codeCopyLive');
    if (!el) {
      el = document.createElement('div');
      el.id = 'codeCopyLive';
      el.className = 'sr-only';
      el.setAttribute('aria-live', 'polite');
      el.setAttribute('aria-atomic', 'true');
      document.body.appendChild(el);
    }
    return el;
  }
  function cbAnnounce(msg) {
    try {
      const el = cbLiveRegion();
      el.textContent = '';
      setTimeout(() => { try { el.textContent = msg; } catch (e) { /* ignore */ } }, 30);
    } catch (e) { /* ignore */ }
  }
  function cbFallbackCopy(text) {
    const sel = window.getSelection();
    const saved = [];
    try { for (let i = 0; i < sel.rangeCount; i++) saved.push(sel.getRangeAt(i).cloneRange()); } catch (e) { /* ignore */ }
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', 'readonly');
    ta.setAttribute('aria-hidden', 'true');
    ta.style.cssText = 'position:fixed;left:-9999px;top:0;opacity:0;';
    document.body.appendChild(ta);
    let ok = false;
    try { ta.select(); ta.setSelectionRange(0, text.length); ok = document.execCommand('copy') === true; } catch (e) { ok = false; }
    try { ta.remove(); } catch (e) { /* ignore */ }
    try {
      if (saved.length && sel) { sel.removeAllRanges(); saved.forEach(r => sel.addRange(r)); }
    } catch (e) { /* ignore */ }
    return ok;
  }
  function cbCopyPlain(text, onOk, onFail) {
    let settled = false;
    const ok = () => { if (!settled) { settled = true; onOk(); } };
    const fail = () => { if (!settled) { settled = true; onFail(); } };
    const fallback = () => { try { if (cbFallbackCopy(text)) ok(); else fail(); } catch (e) { fail(); } };
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        const p = navigator.clipboard.writeText(text);
        if (p && typeof p.then === 'function') { p.then(ok, fallback); return; }
        if (p === undefined) { ok(); return; }
        fallback(); return;
      }
    } catch (e) { /* ignore → fallback */ }
    fallback();
  }
  function cbOnCopyClick(btn) {
    const blk = btn.closest('.code-block');
    if (!blk) return;
    const code = cbCodeOf(blk);
    if (!code) return;
    const text = cbText(code);
    if (!text) { cbSync(blk); return; } /* 空代码区：禁用，不复制、不反馈 */
    if (btn.getAttribute('aria-disabled') === 'true') return;
    cbCopyPlain(text, () => {
      if (btn._copyTimer) clearTimeout(btn._copyTimer);
      btn.classList.add('is-copied');
      btn._copyTimer = setTimeout(() => { btn._copyTimer = 0; btn.classList.remove('is-copied'); }, 1500);
      cbAnnounce('代码已复制');
      try { btn.focus({ preventScroll: true }); } catch (e) { /* ignore */ }
    }, () => toast('复制失败，请手动选择代码复制'));
  }
  /* 标题栏空白处 mousedown 不移动光标 / 不改选区 / 不进输入法；复制按钮允许获得焦点 */
  document.addEventListener('mousedown', (e) => {
    const t = e.target;
    if (!t || !t.closest) return;
    if (t.closest('.code-block__copy')) return;
    if (t.closest('.code-block__header')) { e.preventDefault(); e.stopPropagation(); }
  }, true);
  document.addEventListener('click', (e) => {
    const t = e.target;
    const btn = t && t.closest ? t.closest('.code-block__copy') : null;
    if (!btn) return;
    e.preventDefault();
    e.stopPropagation();
    cbOnCopyClick(btn);
  }, true);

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
    /* v0.16.0：高亮 / 格式刷的按下态 */
    const hlB = cur.bar.querySelector('[data-bcmd="hl"]');
    if (hlB) {
      let on = false;
      try { const r = getRange(); if (r) on = !!(closestInside(r.startContainer, 'mark') || closestInside(r.endContainer, 'mark')); } catch (e) { /* ignore */ }
      hlB.classList.toggle('on', on);
    }
    const fb = cur.bar.querySelector('[data-bcmd="formatbrush"]');
    if (fb) fb.classList.toggle('on', !!cur.fmtBrush);
  }

  function onSelChange() {
    if (!cur) return;
    /* 选中的图片已被删掉（Delete / 撤销等）：收起浮条与高亮 */
    if (cur.selFig && !cur.article.contains(cur.selFig)) clearFigSel();
    const r = getRange();
    if (!r) { syncBoxBar(); return; }
    syncBoxBar();
    /* v0.17.0：光标在图片描述原位框里时不记 lastRange（描述框用完即移除），免得还原选区时指向已移除的节点 */
    const rcEl = r.commonAncestorContainer && r.commonAncestorContainer.nodeType === 1 ? r.commonAncestorContainer : (r.commonAncestorContainer ? r.commonAncestorContainer.parentElement : null);
    if (rcEl && rcEl.closest && rcEl.closest('.fig-cap-edit')) return;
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
    if (window.OfficeInline) { try { OfficeInline.discard(cur.item.id); } catch (e) { /* ignore */ } }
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
  async function save(after) {
    const inst = cur;
    if (!inst || inst.readonly) return false;
    if (inst.saving) return false;
    /* 数据表单元格在失焦时才触发 change；Ctrl+S 时先把这种暂存输入提交，避免误判无修改。 */
    if (window.OfficeInline && typeof OfficeInline.flush === 'function') {
      try { OfficeInline.flush(inst.item.id); } catch (e) { /* ignore */ }
    }
    const inlineDirty = !!(window.OfficeInline && OfficeInline.hasDirty(inst.item.id));
    if (!inst.dirty && !inlineDirty) { toast('没有未保存的修改'); return true; }
    commitHistoryNow();
    const md = editHtmlToMd(inst.article, inst.item.id);
    const stt = appState();
    /* 以“开始保存这个动作时”的条目版本为基准。块保存会合法地让服务端版本 +1，
       但绝不能让它掩盖此前别人已经写入的新版本；expected_item_version 由服务端
       在第一块保存前校验。 */
    const itAtStart = stt && stt.item && stt.item.id === inst.item.id ? stt.item : inst.item;
    const expectedVersion = itAtStart && itAtStart.version;
    let inlineSaved = 0;
    let inlineVersion = expectedVersion;
    inst.saving = true; setState('saving');
    try {
      /* 先保存正文中挂载的办公块（各自独立接口、各自版本），再用最新条目版本保存正文标记。 */
      if (window.OfficeInline) {
        const io = await OfficeInline.saveAll(inst.item.id, { expectedItemVersion: expectedVersion });
        if (cur !== inst) return false;
        if (io && io.ok === false) {
          inlineSaved = Number(io.savedCount) || 0;
          inst.dirty = true; inst.saving = false; setState('dirty');
          const ie = io.error || {};
          if (ie.code === 'version_conflict') { conflictBox(inst, after, { savedCount: inlineSaved }); return false; }
          if (ie.code === 'item_locked') toast('条目已锁定：请先解锁后再保存');
          else {
            const partly = inlineSaved ? '；此前已保存 ' + inlineSaved + ' 个办公块，其余修改尚未保存' : '';
            toast((io.title ? '「' + io.title + '」' : '办公块') + '保存失败：' + (ie.message || '请重试') + partly);
          }
          return false;
        }
        inlineSaved = (io && Number(io.savedCount)) || 0;
        inlineVersion = io && io.itemVersion != null ? io.itemVersion : expectedVersion;
      }
      /* 第一轮只使用保存前版本；多块顺序保存时用本轮自己刚拿到的版本。 */
      const versionForPatch = inlineVersion;
      const d = await api('/items/' + encodeURIComponent(inst.item.id), {
        method: 'PATCH', body: JSON.stringify({ body: md, expected_version: versionForPatch })
      });
      if (cur !== inst) return true;
      inst.saving = false;
      if (inst.hTimer) { clearTimeout(inst.hTimer); inst.hTimer = 0; }
      inst.savedMd = md;
      const moreInline = !!(window.OfficeInline && OfficeInline.hasDirty(inst.item.id));
      if (stt) {
        if (stt.item && stt.item.id === inst.item.id) Object.assign(stt.item, d.item);
        if (!moreInline && stt.bodyDraft && stt.bodyDraft.itemId === inst.item.id) stt.bodyDraft = null;
      }
      if (window.OfficeInline && typeof OfficeInline.afterBodySaved === 'function') {
        try { OfficeInline.afterBodySaved(inst.item.id, d.item); } catch (e) { /* ignore */ }
      }
      /* 正文 PATCH 期间办公块里又有新输入：保留 dirty 和草稿，下一次保存会带上它们的新版本。 */
      inst.dirty = moreInline;
      setState(moreInline ? 'dirty' : 'saved');
      try { await refreshItems(); } catch (e) { /* 列表刷新失败不影响保存结果 */ }
      if (cur !== inst) return true;
      const vb = document.querySelector('#detailTabs .dtab[data-tab="ver"] .mono-n');
      const nv = (d.item && d.item.version) || (itAtStart && itAtStart.version) || '';
      if (vb) vb.textContent = String(nv);
      toast((moreInline ? '已保存一轮修改 · v' : '已保存正文 · v') + nv);
      return true;
    } catch (e) {
      if (cur !== inst) return false;
      inst.dirty = true; inst.saving = false; setState('dirty');
      /* v0.15.0（P0-2）：版本冲突不再只弹 toast —— 弹三选一对话框（继续编辑 / 复制我的修改 / 重新加载最新） */
      if (e && e.code === 'version_conflict') { conflictBox(inst, after, { savedCount: inlineSaved }); return false; }
      if (e && e.code === 'item_locked') toast('条目已锁定：请先解锁后再保存');
      else {
        const partly = inlineSaved ? '（已保存 ' + inlineSaved + ' 个办公块；其余修改尚未保存）' : '';
        toast(((e && e.message) || '保存失败') + partly);
      }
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
    cbClearTimers(cur.article);
    if (window.OfficeInline) { try { OfficeInline.detach({ keepCache: true }); } catch (e) { /* ignore */ } }
    cur.article.innerHTML = cur.hist[cur.hi];
    Array.from(cur.article.querySelectorAll('.md-figure.is-sel')).forEach(f => f.classList.remove('is-sel'));
    cbSyncAll();
    if (window.OfficeInline) { try { OfficeInline.hydrate(cur.article, cur.item); } catch (e) { /* ignore */ } }
    focusArticle(); restoreSel(p);
    hideBoxBar(); syncBoxBar();
    markDirty(); syncTbState();
  }
  function redo() {
    if (!canEdit()) return;
    commitHistoryNow();
    if (cur.hi >= cur.hist.length - 1) { toast('没有可重做的操作'); return; }
    const p = snapshotSel();
    cur.hi++;
    clearFigSel();
    cbClearTimers(cur.article);
    if (window.OfficeInline) { try { OfficeInline.detach({ keepCache: true }); } catch (e) { /* ignore */ } }
    cur.article.innerHTML = cur.hist[cur.hi];
    Array.from(cur.article.querySelectorAll('.md-figure.is-sel')).forEach(f => f.classList.remove('is-sel'));
    cbSyncAll();
    if (window.OfficeInline) { try { OfficeInline.hydrate(cur.article, cur.item); } catch (e) { /* ignore */ } }
    focusArticle(); restoreSel(p);
    hideBoxBar(); syncBoxBar();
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
    /* v0.15.0：把 after 交给 save —— 若保存撞上版本冲突，用户选「重新加载最新」后仍可继续原动作（打开 / 切换 / 切库） */
    if (bs) bs.onclick = () => once(bs, async () => { const ok = await save(after); if (ok) { closeModal(); if (after) after(); } });
    const bd = $('#ubDiscard');
    if (bd) bd.onclick = () => { discard(); closeModal(); if (after) after(); };
  }

  /* v0.15.0（P0-2）：保存冲突三选一 —— 继续编辑 / 复制我的修改 / 重新加载最新（放弃我的修改）
     进入时本地修改仍完整留在编辑区且处于 dirty 状态；任何选择都不会静默丢字 */
  function conflictBox(inst, after, info) {
    const savedCount = Math.max(0, Number(info && info.savedCount) || 0);
    const savedNote = savedCount
      ? `本次已先保存了 ${savedCount} 个内联办公块；这部分已写入服务端，其余修改（含正文）尚未保存。`
      : '';
    modal(`<h2>保存冲突：条目已在别处被修改</h2>
      <div class="warn-box">服务端已有比你打开时更新的修改（可能来自另一个窗口 / 标签页）。为避免覆盖别人的修改，本次保存已中止。${esc(savedNote)}未保存的修改仍保留在编辑区（显示「● 未保存」）；可先复制留存，再选择继续编辑或重新加载最新。</div>
      <div class="foot"><button class="btn" type="button" data-close>继续编辑</button><button class="btn" id="cfCopy" type="button">复制我的修改</button><button class="btn primary" id="cfReload" type="button">重新加载最新（放弃我的修改）</button></div>`);
    const bc = $('#cfCopy');
    if (bc) bc.onclick = () => {
      let md = '';
      try { md = editHtmlToMd(inst.article, inst.item.id); } catch (e) { /* ignore */ }
      let blocks = [];
      if (window.OfficeInline && typeof OfficeInline.recoverySnapshot === 'function') {
        try { blocks = OfficeInline.recoverySnapshot(inst.item.id) || []; } catch (e) { /* ignore */ }
      }
      if (blocks.length) {
        md += '\n\n---\n\n### 未保存的内联办公块（JSON 恢复数据）\n\n' +
          JSON.stringify({ format: 'guixu-inline-blocks-v1', itemId: inst.item.id, blocks: blocks });
      }
      closeModal();
      if (typeof copyText === 'function') copyText(md, blocks.length
        ? '已复制正文与 ' + blocks.length + ' 个未保存的内联办公块（Markdown + JSON 恢复数据）；可先粘贴保存，再重新加载最新版本'
        : '已复制你的修改（Markdown）；可先粘贴保存，再重新加载最新版本');
      else toast('已复制你的修改');
    };
    const br = $('#cfReload');
    if (br) br.onclick = async () => {
      if (br.disabled) return;
      br.disabled = true;
      closeModal();
      /* 放弃本地未保存修改（不写草稿），再拉服务端最新内容重绘 */
      inst.dirty = false;
      if (window.OfficeInline) { try { OfficeInline.clear(inst.item.id); } catch (e) { /* ignore */ } }
      if (inst.hTimer) { clearTimeout(inst.hTimer); inst.hTimer = 0; }
      setState(inst.readonly ? 'ro' : 'saved');
      const stt = appState();
      if (stt && stt.bodyDraft && stt.bodyDraft.itemId === inst.item.id) stt.bodyDraft = null;
      const id = inst.item.id;
      if (typeof reloadLatestItem === 'function') {
        const ok = await reloadLatestItem(id, after);
        if (!ok && cur === inst) { inst.dirty = true; setState('dirty'); }
      } else { location.reload(); }
    };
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
    ensureBoxBar();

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
      figCapInitHints(articleEl);   /* v0.23.2：已有图注挂上「点击文字即可编辑图注」提示 */
      setState('saved');
    }

    /* ---- 引用事件（destroy 时移除） ---- */
    inst.onDocDown = (e) => {
      if (!cur || cur !== inst) return;
      /* 正文本身是可编辑区域：点在 SVG 节点 / 工具按钮上时浏览器默认把焦点
         留在 article 上，simple-mind-map 和画板的画布快捷键就收不到键。
         普通内容区不抢焦点；输入框、下拉框和按钮仍按原生方式工作。 */
      const inlineHost = e.target && e.target.closest ? e.target.closest('.of-inline') : null;
      if (inlineHost) {
        /* 注意不能用 closest('[contenteditable="true"]')：它会一路匹配到外层
           article（正文），导致节点和画布仍把焦点交给正文。导图/画板自己
           创建的输入框不在 .of-inline 内，会走各自的原生事件。 */
      const typable = e.target.closest('input, textarea, select, button, a[href]');
      if (!typable) {
          if (inlineHost.classList.contains('k-board')) {
            /* 画板从自身容器接收快捷键（见 office-inline.js attach/onNodeKey）。 */
            try { inlineHost.focus({ preventScroll: true }); } catch (err) { /* ignore */ }
          } else {
            const ae = document.activeElement;
            if (ae && ae !== document.body && cur.article.contains(ae)) { try { ae.blur(); } catch (err) { /* ignore */ } }
          }
          e.preventDefault();
      }
        return;
      }
      /* 插入按钮交给 click 的 toggleAddPop 处理；若在这里先关掉，第二次点击会变成“关了又开”。 */
      if (e.target.closest && e.target.closest('.bb-dd, #beCodeBtn, #beCodePop, #beAddBtn, #beInsertPop, #beInsGrid, #beFigBar, .fig-pop, #beFigCrop')) return;
      /* v0.23.2：点图注文字不让浏览器先把光标/选区落到原子图块里（交给 click 打开图注编辑框后按点击位置落光标） */
      const capDown = e.target && e.target.closest ? e.target.closest('figcaption.fig-cap-live') : null;
      if (capDown && !cur.readonly && e.button === 0) { e.preventDefault(); }
      closePops();
      closeSlash();
      closeFigPops();
    };
    inst.onKeyDown = (e) => {
      if (!cur || cur !== inst) return;
      const mod = e.ctrlKey || e.metaKey;
      const k = String(e.key || '').toLowerCase();
      /* v0.17.0：图片描述原位编辑框（figure 内的 figcaption.fig-cap-edit）—— Enter 提交 / Esc 取消 / Ctrl+S 先提交再保存；其余按键交给输入框自己 */
      const capT = e.target && e.target.closest ? e.target.closest('.fig-cap-edit') : null;
      if (capT || (cur.figCap && cur.figCap.el === document.activeElement)) {
        if (k === 'enter' && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); e.stopPropagation(); figCapFinish(true, true); return; }
        if (k === 'escape') { e.preventDefault(); e.stopPropagation(); figCapFinish(false, true); return; }
        if (mod && k === 's') { e.preventDefault(); e.stopPropagation(); figCapFinish(true, false); if (!cur.readonly) save(); return; }
        return;
      }
      /* v0.17.0 裁剪模式：Enter 完成 / Esc 取消，其余按键不进入正文编辑 */
      if (figCrop) {
        if (k === 'escape') { e.preventDefault(); e.stopPropagation(); cancelFigCrop(); }
        else if (k === 'enter') { e.preventDefault(); e.stopPropagation(); applyFigCrop(); }
        return;
      }
      if (mod && k === 's') {
        if (!document.querySelector('#modalRoot .modal-mask')) {
          if (cur.readonly) return;
          e.preventDefault(); e.stopPropagation(); save();
        }
        return;
      }
      /* 办公块内嵌编辑器自己处理键盘；这里只保留上面的 Ctrl+S 保存。 */
      if (e.target && e.target.closest && e.target.closest('.of-inline')) return;
      /* v0.16.0：斜杠菜单打开时 ↑↓ 选择 / Enter 执行 / Esc 关闭 */
      if (slashOpen && handleSlashKey(e)) return;
      /* 选中图片时 Esc 取消选中（弹窗输入框里按 Esc 不算：交给弹窗自己关闭；焦点落在弹窗外也能取消） */
      if (k === 'escape' && cur.selFig) {
        const ae0 = document.activeElement;
        if (!ae0 || !/^(input|textarea|select)$/i.test(ae0.tagName)) {
          if ((figPop && !figPop.hidden) || (figSizePop && !figSizePop.hidden)) { closeFigPops(); return; }
          clearFigSel(); return;
        }
      }
      const active = document.activeElement;
      const inEditor = cur.article.contains(active) || cur.article === active;
      if (!inEditor) return;
      if (mod && k === 'z') { e.preventDefault(); e.stopPropagation(); if (e.shiftKey) redo(); else undo(); return; }
      if (mod && k === 'y') { e.preventDefault(); e.stopPropagation(); redo(); return; }
      if (k === 'escape') {
        if (cur.selFig) { clearFigSel(); return; }
        if (cur.fmtBrush) { cancelFormatBrush('已取消格式刷'); return; }
        if (slashOpen) { closeSlash(); return; }
        closePops(); return;
      }
      if (!canEdit()) return;
      /* v0.16.0：Ctrl+Shift+H 切换高亮（与工具栏「高亮」同一命令） */
      if (mod && e.shiftKey && k === 'h') { e.preventDefault(); e.stopPropagation(); toggleHighlight(); return; }
      /* 选中图片对象时：Delete / Backspace 直接删掉这张图（光标已折叠到图片后面，不拦的话只会删到相邻文字） */
      if (cur.selFig && (k === 'delete' || k === 'backspace')) { e.preventDefault(); e.stopPropagation(); deleteFig(); return; }
      /* v0.14.0 代码区键盘：Enter 换行不出块 / Tab 缩进 / Shift+Tab 减缩进 / 块首 Backspace 优先取消代码区 */
      const cr0 = getRange();
      const cblk0 = cr0 ? cbBlockOf(cr0.startContainer) : null;
      if (cblk0 && !e.altKey) {
        const ccode = cbCodeOf(cblk0);
        if (ccode) {
          const selInside = cr0.collapsed || (ccode.contains(cr0.startContainer) && ccode.contains(cr0.endContainer));
          if (k === 'enter') {
            e.preventDefault(); e.stopPropagation();
            if (!selInside) cbSetCaret(ccode, cbOffsetInCode(ccode, cr0, 'start'));
            cbInsertPlain(getRange(), '\n');
            cbSync(cblk0); markDirty(); commitSoon();
            return;
          }
          if (k === 'tab') {
            e.preventDefault(); e.stopPropagation();
            if (e.shiftKey) {
              if (cbOutdent(ccode, cr0)) { cbSync(cblk0); markDirty(); commitSoon(); }
            } else {
              if (!selInside) cbSetCaret(ccode, cbOffsetInCode(ccode, cr0, 'start'));
              cbInsertPlain(getRange(), '  ');
              cbSync(cblk0); markDirty(); commitSoon();
            }
            return;
          }
          if (k === 'backspace' && cr0.collapsed && cbOffsetInCode(ccode, cr0, 'start') === 0) {
            e.preventDefault(); e.stopPropagation();
            cbUnwrap(); /* 块首 Backspace：优先取消代码区（文字保留为普通段落） */
            return;
          }
        }
      }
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
    inst.onReposition = () => { if (cur === inst) { if (slashOpen) closeSlash(); positionFigBar(); positionBoxBar(); } };
    const paneScr = document.getElementById('detailPane');
    if (paneScr) paneScr.addEventListener('scroll', inst.onReposition, { passive: true });
    window.addEventListener('resize', inst.onReposition);

    /* ---- 编辑区事件 ---- */
    inst.onInput = (ev) => {
      if (!cur || cur !== inst) return;
      if (ev && ev.target && ev.target.closest && ev.target.closest('.of-inline')) return;
      const capIn = ev && ev.target && ev.target.closest ? ev.target.closest('.fig-cap-edit') : null;
      if (capIn) {
        /* v0.17.0：在图片描述原位框里输入：只切换占位提示，不退出图片选中、不写正文历史 */
        capIn.classList.toggle('is-empty', !String(capIn.textContent || '').trim());
        return;
      }
      if (cur.selFig) clearFigSel(); /* 一旦在文字里开始敲键盘，就退出「图片选中」状态 */
      /* 代码区正文输入：同步空态占位符 / 复制按钮可用态 / 标签（标题栏 chrome 不计入正文） */
      if (ev && ev.target) cbSyncFromNode(ev.target);
      markDirty(); commitSoon();
      /* v0.16.0：空段落里刚敲下 "/" → 唤出斜杠插入菜单 */
      maybeSlash();
    };
    articleEl.addEventListener('input', inst.onInput);
    /* v0.16.0：格式刷开启后，在正文里拖选完文字（mouseup）即套用捕获的格式 */
    inst.onArticleUp = () => {
      if (!cur || cur !== inst || cur.readonly || !cur.fmtBrush) return;
      const r = getRange();
      if (r && !r.collapsed) applyFormatBrush(r);
    };
    articleEl.addEventListener('mouseup', inst.onArticleUp);
    articleEl.addEventListener('paste', e => {
      if (!cur || cur !== inst) return;
      if (e.target && e.target.closest && e.target.closest('.of-inline')) return;
      e.preventDefault();
      if (cur.readonly) return;
      const cd = (e.clipboardData || window.clipboardData) || { getData: () => '' };
      const txt = String(cd.getData ? cd.getData('text/plain') : '').replace(/\r\n?/g, '\n');
      const html = String(cd.getData ? cd.getData('text/html') : '');
      const pr = getRange();
      const inCodeBlk = pr ? cbBlockOf(pr.startContainer) : null;
      if (inCodeBlk) {
        /* 代码区内粘贴：一律按纯文本插入（保留空格 / 缩进 / 换行，不带任何格式） */
        cbInsertPlain(pr, txt);
        cbSync(inCodeBlk); markDirty(); commitSoon();
        return;
      }
      /* v0.16.0：剪贴板里是图片（截图 / 复制的图）→ 走「＋ 插入 → 图片」相同的 insertImageFile（≤ 100 MB、类型校验、随正文保存） */
      const fl = [];
      try { if (cd.files && cd.files.length) Array.from(cd.files).forEach(f => fl.push(f)); } catch (err) { /* ignore */ }
      let img = null;
      for (let i = 0; i < fl.length; i++) { if (isImageFile(fl[i])) { img = fl[i]; break; } }
      if (img) {
        if (pr) { try { cur.lastRange = pr.cloneRange(); } catch (err) { /* ignore */ } }
        insertImageFile(img);
        if (fl.length > 1) toast('已插入剪贴板里的图片（一次只插入一张）');
        return;
      }
      /* v0.14.0：粘贴 <pre><code> / 外部带标题栏的代码区 → 识别为代码区（按 language 生成标签，只取代码正文） */
      const codeInfo = cbPasteCodeInfo(html, txt);
      if (codeInfo) { cbPasteAsCodeBlock(codeInfo); return; }
      try { document.execCommand('insertText', false, txt); } catch (err) { /* ignore */ }
      markDirty(); commitSoon();
    });
    /* v0.16.0：拖入图片到正文 → 按落点插入；非图片文件拦下并提示（避免浏览器直接打开文件） */
    articleEl.addEventListener('drop', e => {
      if (!cur || cur !== inst) return;
      if (e.target && e.target.closest && e.target.closest('.of-inline')) return;
      e.preventDefault();
      if (cur.readonly) return;
      const dt = e.dataTransfer || {};
      const files = [];
      try { if (dt.files && dt.files.length) Array.from(dt.files).forEach(f => files.push(f)); } catch (err) { /* ignore */ }
      let img = null;
      for (let i = 0; i < files.length; i++) { if (isImageFile(files[i])) { img = files[i]; break; } }
      if (!img) { if (files.length) toast('只支持拖入图片文件（png / jpg / gif / webp / bmp / avif，≤ 100 MB）'); return; }
      let placed = false;
      try {
        let rng = null;
        if (document.caretRangeFromPoint) rng = document.caretRangeFromPoint(e.clientX, e.clientY);
        else if (document.caretPositionFromPoint) {
          const p = document.caretPositionFromPoint(e.clientX, e.clientY);
          if (p) { rng = document.createRange(); rng.setStart(p.offsetNode, p.offset); rng.collapse(true); }
        }
        if (rng && cur.article.contains(rng.startContainer)) {
          const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(rng);
          cur.lastRange = rng.cloneRange(); placed = true;
        }
      } catch (err) { /* ignore */ }
      if (!placed) focusArticle();
      insertImageFile(img);
      if (files.length > 1) toast('已插入拖入的图片（一次只插入一张）');
    });
    articleEl.addEventListener('click', e => {
      if (!cur || cur !== inst || cur.readonly) return;
      if (e.target && e.target.closest && e.target.closest('.of-inline')) return;
      /* v0.17.0：图片描述原位框里的点击交给它自己定位光标（不重新选图、不抢焦点） */
      if (e.target && e.target.closest && e.target.closest('.fig-cap-edit')) return;
      /* v0.23.2：直接点击图片下方的图注文字 → 选中图片并就地打开图注编辑框（随时可改，不用再跑 OCR）；光标落在点击位置 */
      const capHit = e.target && e.target.closest ? e.target.closest('figcaption.fig-cap-live') : null;
      if (capHit) {
        const cf = capHit.closest('figure.md-figure');
        if (cf) {
          e.preventDefault();
          selectFig(cf);
          editFigCaptionAt(cf, e.clientX, e.clientY);
          return;
        }
      }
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
    /* 代码区下拉里的菜单项 / 语言按钮：mousedown 不抢焦点与选区（点完还留在正文原选区上） */
    const codePopEl = barEl.querySelector('#beCodePop');
    if (codePopEl) codePopEl.addEventListener('mousedown', e => e.preventDefault());
    if (tb) tb.addEventListener('click', e => {
      if (!cur || cur !== inst) return;
      /* v0.35.0：提取问答（不依赖正文是否可编辑）——打开插件窗口（v0.40.0 起不隐藏主界面），插件关闭后自动刷新 */
      const qaBtn = e.target.closest('#beQaExtract');
      if (qaBtn) { qaExtractStart(); return; }
      /* v0.16.0：「＋ 插入」下拉（表格 / 图片 / 分隔线 / 代码块）—— 与旧按钮调同一批命令函数 */
      const insBtn = e.target.closest('#beAddBtn');
      if (insBtn) { if (!cur.readonly) toggleAddPop(); return; }
      /* v0.14.0 代码区菜单：按钮开关 / 菜单项（包裹·插入·取消）/ 语言选择 */
      const codeBtn = e.target.closest('#beCodeBtn');
      if (codeBtn) { if (!cur.readonly) cbTogglePop(); return; }
      const codeItem = e.target.closest('[data-code]');
      if (codeItem) {
        if (cur.readonly || codeItem.disabled) return;
        const act = codeItem.dataset.code;
        cbClosePop();
        if (act === 'wrap') cbWrap();
        else if (act === 'insert') cbInsert();
        else if (act === 'unwrap') cbUnwrap();
        return;
      }
      const codeLang = e.target.closest('[data-clang]');
      if (codeLang) {
        if (cur.readonly) return;
        cbClosePop();
        cbSetLang(codeLang.dataset.clang);
        return;
      }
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
        if (c === 'hl') { toggleHighlight(); return; }
        if (c === 'clearformat') { clearFormat(); return; }
        if (c === 'formatbrush') { startFormatBrush(); return; }
      }
      const bm = e.target.closest('[data-bm]');
      if (bm) {
        const act = bm.dataset.bm;
        closePops();
        if (act === 'save') { if (!cur.readonly) save(); return; }
        if (act === 'undo') { undo(); return; }
        if (act === 'redo') { redo(); return; }
        if (act === 'keys') { showKeysPanel(); return; }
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
    /* 替换选中的图片（≤ 100 MB，转 data URL 存进正文；外链图的 data-md-raw 作废） */
    const figFileIn = barEl.querySelector('#beFigFile');
    if (figFileIn) figFileIn.addEventListener('change', () => {
      const f = figFileIn.files && figFileIn.files[0];
      figFileIn.value = '';
      if (!f || !cur || cur !== inst || cur.readonly) return;
      if (f.size > MAX_IMG_BYTES) { toast('图片不能超过 100 MB（图片会随正文一起保存）'); return; }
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

    /* v0.14.0：先同步正文里的代码区标题栏状态（标签 / 复制按钮 / 空态）再取历史基线 */
    cbSyncAll();
    inst.hist = [window.OfficeInline ? OfficeInline.historyHtml(articleEl) : articleEl.innerHTML];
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
    cancelFigCrop(true);
    hideFigBar();
    destroyBoxBar();
    closeSlash(); /* v0.16.0：斜杠插入菜单不属于任何实例，卸载时收起 */
    cbClearTimers(inst.article); /* v0.14.0：清掉代码区复制按钮的 1.5s 计时器与「已复制」对勾态（草稿快照 / 撤销栈里也不带它） */
    cur = null;
    /* v0.19.0：办公块先取本地模型快照再 destroy；普通重绘保留缓存供原位重挂，显式丢弃（如删除）才清掉。 */
    if (window.OfficeInline) {
      try { OfficeInline.detach({ keepCache: !opts || opts.stash !== false }); } catch (e) { /* ignore */ }
    }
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
          html: window.OfficeInline ? OfficeInline.historyHtml(inst.article) : inst.article.innerHTML   /* v0.13.0 修复：重渲染后按 html 原样恢复编辑区（保留光标外的全部排版；v0.19.0 办公块清为占位） */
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
    /* v0.14.0 代码区（Code Block）命令与查询（工具栏「代码区 ▾」菜单 / 测试用） */
    code: {
      langs: CODE_LANGS, label: cbLabel, norm: cbLang,
      insert: cbInsert, wrap: cbWrap, unwrap: cbUnwrap, setLang: cbSetLang,
      syncAll: cbSyncAll, sync: cbSync, state: cbMenuState,
      text: function (block) { const c = cbCodeOf(block); return c ? cbText(c) : ''; },
      pasteInfo: cbPasteCodeInfo
    },
    /* v0.16.0：高亮 / 清除格式 / 格式刷；斜杠命令；快捷键帮助（工具栏按钮与测试共用同一函数） */
    fmt: {
      hl: toggleHighlight, clear: clearFormat, brush: startFormatBrush, cancelBrush: cancelFormatBrush,
      brushActive: function () { return !!(cur && cur.fmtBrush); },
      capture: function () { return captureFormatAt(getRange()); }
    },
    slash: {
      check: maybeSlash, exec: execSlashAt, isOpen: function () { return !!slashOpen; },
      open: function () { openSlash(null, false); }, close: closeSlash,
      items: function () { return INSERT_ITEMS.map(function (x) { return x.key; }); },
      recent: function () { return readInsertRecent().slice(); },
      grid: function () { return { rows: insGridR, cols: insGridC, max: INS_GRID_MAX }; }
    },
    keys: showKeysPanel,
    /* v0.35.0：正文工具栏「提取问答」（打开 plugins/qa-extract；v0.40.0 起不隐藏主界面，插件关闭后自动刷新） */
    qa: { start: qaExtractStart, polling: function () { return !!qaPollTimer; } },
    /* v0.17.0 图片工具（语雀风格悬浮条）：选中 / 属性 / 旋转 / 删除（测试与工具栏共用） */
    fig: {
      select: selectFig, meta: figMetaLine, rotate: rotateFig, del: deleteFig,
      cropping: function () { return !!figCrop; },
      bar: function () { return figBar; },
      cap: { edit: editFigAlt, finish: figCapFinish, abort: figCapAbort, active: function () { return !!(cur && cur.figCap); } },
      caption: { edit: editFigCaption, live: figLiveCapOf, editAt: editFigCaptionAt },   /* v0.23.0 / v0.23.2：图注原位编辑、读取可见图注、按点击位置打开 */
      ocr: runFigOcr                                          /* v0.23.0：OCR 识别图中文字 → 预填图注编辑框 */
    },
    /* v0.18.0 彩色文本框：插入 / 换底色 / 再添加 / 删除（工具栏下拉、斜杠命令与浮动条共用） */
    box: {
      insert: insertBox, color: applyBoxColor, del: deleteBox,
      colors: function () { return BOX_COLORS.slice(); },
      bar: function () { return boxBar; },
      of: boxOf,
      sel: function () { return cur ? cur.selBox : null; }
    },
    /* 测试用：Markdown → 编辑态 HTML → Markdown 往返 */
    editHtmlToMd: editHtmlToMd,
    roundTrip: function (md, itemId, blocks) {
      const d = document.createElement('div');
      d.innerHTML = mdToHtml(md, itemId || 'kb_test', blocks || [], { edit: true });
      return editHtmlToMd(d, itemId || 'kb_test');
    }
  };
})();
