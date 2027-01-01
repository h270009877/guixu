/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 归墟 v0.12.0 · 思维导图编辑器（.xmind）
   v0.18.0：节点鼠标操作条 + 节点附加信息（备注 / 链接 / 标记图标 / 多节点概要 / 节点与分支样式）
             + Markdown 大纲复制 / 导出；原快捷键、结构、配色、撤销重做与 .xmind 输出保持不变。
   画布渲染与交互复用开源库 simple-mind-map 0.14.0-fix.3（MIT 许可证，可免费商用）。
   第三方版权声明：simple-mind-map — Copyright (c) 2021-2023 The MindMap Team
   （https://github.com/wanglin2/mind-map，许可证原文与依赖清单见 vendor/simple-mind-map/LICENSE 与 NOTICE.md）。
   · 按需动态 import：只有打开思维导图块时才加载 1.6 MB 的画布内核，不拖慢其它页面。
   · 归墟内部模型：{ title, layout, theme, root: { id, title, children: [...], link?, note?, markers?, style?, summaries? } }
     simple-mind-map 的节点格式：{ data: { text, uid, expand, hyperlink?, note?, icon?, generalization?, ...style }, children: [...] }
   · 标准 .xmind 原件由后端 Python 重建 / 解析（office_mind.py），这里只负责画布编辑与模型互转。 */
'use strict';
(function () {
  const OE = window.OfficeEditors = window.OfficeEditors || {};
  const SRC = '/vendor/simple-mind-map/simpleMindMap.esm.min.js';
  const LAYOUTS = [
    ['mindMap', '思维导图（左右发散）'],
    ['logicalStructure', '逻辑图（向右）'],
    ['logicalStructureLeft', '逻辑图（向左）'],
    ['organizationStructure', '组织结构图（向下）'],
    ['timeline', '时间轴'],
    ['fishbone', '鱼骨图']
  ];
  const THEMES = {
    default: { label: '松墨', cfg: {
      lineColor: '#7E9A92', backgroundColor: '#FBFCFA',
      root: { fillColor: '#2E4642', color: '#FFFFFF' },
      second: { fillColor: '#FFFFFF', borderColor: '#7E9A92', color: '#1F2933' },
      node: { color: '#4B5563' } } },
    amber: { label: '暖棕', cfg: {
      lineColor: '#C39A5E', backgroundColor: '#FDFBF7',
      root: { fillColor: '#8B5A26', color: '#FFFFFF' },
      second: { fillColor: '#FFFFFF', borderColor: '#C39A5E', color: '#2B2118' },
      node: { color: '#6B5B45' } } },
    indigo: { label: '靛蓝', cfg: {
      lineColor: '#7C97C4', backgroundColor: '#F8FAFD',
      root: { fillColor: '#33507A', color: '#FFFFFF' },
      second: { fillColor: '#FFFFFF', borderColor: '#7C97C4', color: '#1E2A3A' },
      node: { color: '#4C5B70' } } }
  };
  const MAX_DEPTH = 10;
  const ID_RE = /^[A-Za-z0-9_-]{1,48}$/;
  const LINK_RE = /^https?:\/\/[^\s<>"]+$/i;
  const HEX_RE = /^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/;
  /* 节点样式键（与 simple-mind-map 节点数据 key 一致；后端 office_mind.py 用同一份白名单净化） */
  const STYLE_KEYS = ['fillColor', 'color', 'borderColor', 'borderWidth', 'borderDasharray', 'shape',
    'lineColor', 'lineDasharray', 'lineWidth', 'fontWeight', 'fontStyle', 'textDecoration', 'fontSize'];
  const DASH_PRESETS = [['none', '实线'], ['5 4', '虚线'], ['2 3', '点线']];
  const SHAPE_PRESETS = [['rectangle', '矩形'], ['roundedRectangle', '圆角矩形'], ['ellipse', '椭圆'],
    ['circle', '圆形'], ['diamond', '菱形'], ['parallelogram', '平行四边形'], ['octagonalRectangle', '八边形']];
  const SWATCHES = ['#FFFFFF', '#FDF3D8', '#EAF6E3', '#E3F2FD', '#FDECEC', '#EEE8FA', '#2E4642', '#111827'];
  const SWATCHES_TEXT = ['#FFFFFF', '#1F2933', '#C0392B', '#B45309', '#16A36A', '#33507A', '#6D28D9', '#111827'];
  let loading = null;

  function loadSMM() {
    if (!loading) {
      loading = import(SRC).then(m => (m && m.default) || m).catch(e => { loading = null; throw e; });
    }
    return loading;
  }
  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function htmlToText(v) {
    const s = String(v == null ? '' : v);
    if (s.indexOf('<') < 0 && s.indexOf('&') < 0) return s;
    // 绝不能把原件里的标题交给 innerHTML 解析：textarea 是 RCDATA 容器，
    // 只解码文本实体，不创建元素、不加载资源、不执行事件处理器。
    const d = document.createElement('textarea');
    d.innerHTML = s.replace(/<[^>]{0,400}>/g, '');
    return d.value || '';
  }
  function cleanTitle(v, depth) {
    const t = htmlToText(v).replace(/\s+/g, ' ').trim().slice(0, 200);
    return t || (depth === 0 ? '中心主题' : '分支主题');
  }
  function safeTheme(t) { return THEMES[t] ? t : 'default'; }
  function safeLayout(l) { return LAYOUTS.some(x => x[0] === l) ? l : 'mindMap'; }
  function normHex(v) {
    const s = String(v || '').trim();
    if (!HEX_RE.test(s)) return '';
    if (s.length === 4) return ('#' + s[1] + s[1] + s[2] + s[2] + s[3] + s[3]).toUpperCase();
    return s.toUpperCase();
  }
  function escAttr(s) { return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'); }
  function esc(s) { return escAttr(s).replace(/'/g, '&#39;'); }

  /* 节点 data 里的样式键 → 归墟 style 对象（只取白名单里出现过的键） */
  function styleOfDta(dta) {
    const st = {};
    if (!dta) return st;
    STYLE_KEYS.forEach(k => {
      const v = dta[k];
      if (v === undefined || v === null || v === '') return;
      if (typeof v === 'number' && !isFinite(v)) return;
      st[k] = v;
    });
    return st;
  }
  function markersOfDta(dta) {
    const arr = dta && Array.isArray(dta.icon) ? dta.icon : [];
    const out = [];
    arr.forEach(x => { if (typeof x === 'string' && /^(priority|progress|expression|sign)_\d{1,2}$/.test(x) && out.indexOf(x) < 0) out.push(x); });
    return out.slice(0, 12);
  }
  function linkOf(v) {
    const s = String(v == null ? '' : v).trim();
    return (s && s.length <= 2048 && LINK_RE.test(s)) ? s : '';
  }
  function noteOf(v) {
    const s = String(v == null ? '' : v).replace(/\r\n?/g, '\n').trim();
    return s ? s.slice(0, 4000) : '';
  }

  /* 归墟模型 → simple-mind-map 节点树 */
  function canonToSmm(model) {
    const m = model && typeof model === 'object' ? model : {};
    const root = (m.root && typeof m.root === 'object') ? m.root : { title: m.title || '中心主题', children: [] };
    const conv = (n, depth) => {
      const d = { text: cleanTitle(n && n.title, depth), expand: true };
      if (n && typeof n.id === 'string' && ID_RE.test(n.id)) d.uid = n.id;
      const link = linkOf(n && n.link);
      if (link) { d.hyperlink = link; d.hyperlinkTitle = link; }
      const note = noteOf(n && n.note);
      if (note) d.note = note;
      const mks = n && Array.isArray(n.markers) ? n.markers.filter(x => typeof x === 'string' && /^(priority|progress|expression|sign)_\d{1,2}$/.test(x)) : [];
      if (mks.length) d.icon = mks.slice(0, 12);
      if (n && n.style && typeof n.style === 'object') {
        STYLE_KEYS.forEach(k => {
          const v = n.style[k];
          if (v !== undefined && v !== null && v !== '') d[k] = v;
        });
      }
      if (n && Array.isArray(n.summaries) && n.summaries.length) {
        d.generalization = n.summaries.filter(s => s && typeof s === 'object').map(s => {
          const g = { uid: (typeof s.id === 'string' && ID_RE.test(s.id)) ? s.id : ('g_' + Math.random().toString(36).slice(2, 10)), text: String(s.title || '概要') };
          if (Array.isArray(s.range) && s.range.length === 2) g.range = [Number(s.range[0]) || 0, Number(s.range[1]) || 0];
          return g;
        }).slice(0, 20);
      }
      const out = { data: d, children: [] };
      const kids = Array.isArray(n && n.children) ? n.children : [];
      if (depth < MAX_DEPTH) kids.forEach(c => { if (c && typeof c === 'object') out.children.push(conv(c, depth + 1)); });
      return out;
    };
    return { data: conv(root, 0), layout: safeLayout(m.layout) };
  }

  /* simple-mind-map 节点树 → 归墟模型（节点 id 沿用库内 uid，保存后往返不变；附加信息一并带回） */
  function smmToCanon(mm, layout, theme, fallbackTitle) {
    const d = mm && mm.getData ? mm.getData() : null;
    let seq = 0;
    const conv = (node, depth) => {
      const dta = (node && node.data) || {};
      let id = String(dta.uid || '');
      if (!ID_RE.test(id)) id = 'n_' + Date.now().toString(36) + (++seq).toString(36);
      const out = { id, title: cleanTitle(dta.text, depth), children: [] };
      const kids = Array.isArray(node && node.children) ? node.children : [];
      if (depth < MAX_DEPTH) kids.forEach(c => { if (c) out.children.push(conv(c, depth + 1)); });
      const link = linkOf(dta.hyperlink);
      if (link) out.link = link;
      const note = noteOf(dta.note);
      if (note) out.note = note;
      const mks = markersOfDta(dta);
      if (mks.length) out.markers = mks;
      const st = styleOfDta(dta);
      if (Object.keys(st).length) out.style = st;
      let gen = dta.generalization;
      if (gen && !Array.isArray(gen)) gen = [gen];
      if (Array.isArray(gen) && gen.length) {
        const sums = [];
        gen.forEach(g => {
          if (!g || typeof g !== 'object') return;
          const o = { id: (typeof g.uid === 'string' && ID_RE.test(g.uid)) ? g.uid : ('g_' + Date.now().toString(36) + (++seq).toString(36)), title: (htmlToText(g.text).replace(/\s+/g, ' ').trim().slice(0, 200) || '概要') };
          if (Array.isArray(g.range) && g.range.length === 2) o.range = [Number(g.range[0]) || 0, Number(g.range[1]) || 0];
          sums.push(o);
        });
        if (sums.length) out.summaries = sums;
      }
      return out;
    };
    const root = d ? conv(d, 0) : { id: 'n_root', title: cleanTitle(fallbackTitle, 0), children: [] };
    const lay = (mm && mm.getLayout && mm.getLayout()) || layout || 'mindMap';
    return { title: root.title, layout: safeLayout(lay), theme: safeTheme(theme), root };
  }

  /* ---------- Markdown 大纲（v0.18.0）：中心主题 = 一级标题，分支按层级输出缩进列表 ----------
     转义规则：换行 / 制表符折成空格（节点标题本身是单行）；Markdown 行内符号 \ ` * _ [ ] < > | ~ 前加反斜杠；
     行首的 # - + > 以及「数字 + . / ) + 空格」前也加反斜杠，避免被当成标题 / 列表 / 引用。 */
  function mdOutlineText(s) {
    const t = String(s == null ? '' : s).replace(/\r\n?/g, '\n').replace(/[\n\t]+/g, ' ').replace(/\s+/g, ' ').trim();
    if (!t) return '';
    let out = t.replace(/[\\`*_\[\]<>|~]/g, '\\$&');
    out = out.replace(/^([#>+-])(?=\s|$)/, '\\$1');
    out = out.replace(/^(\d+)([.)])(?=\s)/, '$1\\$2');
    return out;
  }
  function outlineMd(model) {
    const m = model && typeof model === 'object' ? model : {};
    const root = (m.root && typeof m.root === 'object') ? m.root : { title: m.title || '思维导图', children: [] };
    const lines = ['# ' + mdOutlineText(root.title || m.title || '导图')];
    const walk = (node, depth) => {
      const kids = Array.isArray(node && node.children) ? node.children : [];
      kids.forEach(ch => {
        if (!ch || typeof ch !== 'object') return;
        lines.push('  '.repeat(depth) + '- ' + mdOutlineText(ch.title || ''));
        walk(ch, depth + 1);
      });
    };
    walk(root, 0);
    return lines.join('\n') + '\n';
  }
  function safeFileName(s) {
    const t = String(s == null ? '' : s).replace(/[\\/:*?"<>|\r\n\t]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 60);
    return t || '思维导图';
  }

  OE.mind = {
    outline: { md: outlineMd, escape: mdOutlineText },
    mount: function (root, ctx) {
      const ro = !!ctx.readonly, O = ctx.O;
      const initModel = clone(ctx.model || {});
      let canon = initModel;
      let curTheme = safeTheme(initModel.theme);
      let SMM = null, mm = null, suppress = 0, destroyed = false;
      let lastActive = [];   /* 最近一次选中的节点（操作条 / 面板据此定位与执行命令） */
      let editing = false;   /* 正在编辑节点文字时暂时收起操作条 */
      let nbar = null, npop = null, popKind = '', popTarget = null, popStyle = {};
      let rafId = 0;

      root.innerHTML = `<div class="oe-mind${ro ? ' is-ro' : ''}">
        <div class="mm-tb" id="mmTb">
          <span class="mm-lb">结构</span>
          <select class="tb-sel" id="mmLayout" title="思维导图结构" aria-label="思维导图结构"${ro ? ' disabled' : ''}>${LAYOUTS.map(l => `<option value="${l[0]}">${esc(l[1])}</option>`).join('')}</select>
          <span class="mm-lb">配色</span>
          <select class="tb-sel" id="mmTheme" title="画布配色" aria-label="画布配色"${ro ? ' disabled' : ''}>${Object.keys(THEMES).map(k => `<option value="${k}">${esc(THEMES[k].label)}</option>`).join('')}</select>
          <span class="tb-sep"></span>
          <button class="tb-btn txt" type="button" data-mcmd="undo" title="撤销（Ctrl+Z）"${ro ? ' disabled' : ''}>↶ 撤销</button>
          <button class="tb-btn txt" type="button" data-mcmd="redo" title="重做（Ctrl+Y）"${ro ? ' disabled' : ''}>↷ 重做</button>
          <button class="tb-btn txt" type="button" data-mcmd="fit" title="让整张思维导图适应画布">适应画布</button>
          <span class="tb-sep"></span>
          <button class="tb-btn txt" type="button" data-mcmd="outline-copy" title="复制当前导图为 Markdown 大纲（一级标题 + 缩进列表，不改导图）">复制大纲</button>
          <button class="tb-btn txt" type="button" data-mcmd="outline-export" title="把当前导图导出为 Markdown 大纲文件（.md）">导出大纲</button>
          <span class="mm-tip">双击节点改文字 · 选中节点出现操作条 · Tab 加子节点 · Enter 加同级 · Shift+Tab 加父节点 · Delete 删除 · 拖动平移 · 滚轮缩放</span>
        </div>
        <div class="mm-stage" id="mmStage"><div class="oe-loading" id="mmLoading">正在加载思维导图画布…</div></div>
      </div>`;
      const layoutSel = root.querySelector('#mmLayout'), themeSel = root.querySelector('#mmTheme');
      layoutSel.value = safeLayout(initModel.layout);
      themeSel.value = curTheme;

      function syncUi() {
        if (layoutSel && mm) layoutSel.value = safeLayout(mm.getLayout());
        if (themeSel) themeSel.value = curTheme;
      }
      function markDirty() { if (suppress > 0 || destroyed) return; O.afterChange(); }
      /* 执行一次会改内容的画布操作：期间忽略库事件，结束后统一标脏 */
      function act(fn) {
        if (!mm || destroyed) return;
        suppress++;
        try { fn(); } catch (e) { console.error('[mind] action failed', e); }
        setTimeout(() => { suppress = Math.max(0, suppress - 1); }, 80);
        if (!ro) O.afterChange();
      }
      function commitEdit() {
        if (!mm) return false;
        try {
          const te = mm.renderer && mm.renderer.textEdit;
          if (te && te.isShowTextEdit && te.isShowTextEdit()) { te.hideEditTextBox(); return true; }
        } catch (e) { /* ignore */ }
        return false;
      }

      function instantiate() {
        if (mm || destroyed) return;
        const stage = root.querySelector('#mmStage'); if (!stage) return;
        const canvas = document.createElement('div');
        canvas.className = 'mm-canvas'; canvas.id = 'mmCanvas';
        stage.innerHTML = ''; stage.appendChild(canvas);
        const smmData = canonToSmm(canon);
        /* 内联模式里，正文同时可挂多张导图。vendor 每个实例都在 window
           上监听 keydown，而正文会把焦点移到 body；必须显式只放行当前这一块。
           独立工作台不传 shortcutGuard，保持原有行为。 */
        const shortcutGuard = typeof ctx.shortcutGuard === 'function' ? ctx.shortcutGuard : null;
        suppress++;
        try {
          mm = new SMM({
            el: canvas, data: smmData.data, layout: smmData.layout, theme: 'default',
            themeConfig: THEMES[curTheme].cfg, readonly: ro,
            enableShortcutOnlyWhenMouseInSvg: false, fit: true, mousewheelAction: 'zoom',
            defaultInsertSecondLevelNodeText: '分支主题', defaultInsertBelowSecondLevelNodeText: '分支主题',
            maxHistoryCount: 200,
            customCheckEnableShortcut: shortcutGuard ? function (e) {
              if (!shortcutGuard()) return false;
              const t = e && e.target;
              if (!t) return false;
              if (t === document.body) return true;
              /* 与 vendor 默认一致：只额外允许正在编辑的节点文本，不把工具栏按钮
                 当成画布焦点，否则点过按钮后的按键会误触节点命令。 */
              const list = (mm && mm.editNodeClassList) || [];
              for (let i = 0; i < list.length; i++) {
                if (t.classList && t.classList.contains(list[i])) return true;
              }
              return false;
            } : undefined
          });
        } catch (e) {
          suppress = Math.max(0, suppress - 1);
          console.error('[mind] init failed', e);
          stage.innerHTML = '<div class="oe-loading">思维导图画布初始化失败：' + esc(e && e.message || e) + '</div>';
          return;
        }
        mm.on('data_change', markDirty);
        mm.on('layout_change', () => { syncUi(); markDirty(); });
        bindMindEvents();
        syncUi();
        setTimeout(() => { suppress = Math.max(0, suppress - 1); }, 120);
        try { if (mm.view && mm.view.fit) mm.view.fit(); } catch (e) { /* ignore */ }
      }

      (async () => {
        try {
          SMM = await loadSMM();
          if (destroyed || !root.isConnected) return;
          instantiate();
        } catch (e) {
          console.error('[mind] vendor load failed', e);
          const st = root.querySelector('#mmStage');
          if (st) st.innerHTML = '<div class="oe-loading">思维导图画布加载失败：' + esc(e && e.message || e) + '（请刷新页面重试）</div>';
        }
      })();

      function currentModel() { return mm ? smmToCanon(mm, canon.layout, curTheme, canon.title) : clone(canon); }

      /* ---- Markdown 大纲：复制 / 导出（只读也能用；不改导图、不建文档） ---- */
      async function copyOutline() {
        const md = outlineMd(currentModel());
        let ok = false;
        try {
          if (navigator.clipboard && navigator.clipboard.writeText) { await navigator.clipboard.writeText(md); ok = true; }
        } catch (e) { ok = false; }
        if (!ok) {
          try {
            const ta = document.createElement('textarea');
            ta.value = md; ta.setAttribute('readonly', '');
            ta.style.cssText = 'position:fixed;left:-9999px;top:0;opacity:0';
            document.body.appendChild(ta); ta.select();
            ok = document.execCommand('copy');
            document.body.removeChild(ta);
          } catch (e) { ok = false; }
        }
        toast(ok ? ('已复制 Markdown 大纲（' + md.split('\n').length + ' 行，含标题与缩进列表）') : '复制失败：浏览器未允许剪贴板，请改用「导出大纲」下载 .md 文件');
        return ok;
      }
      function exportOutline() {
        const m = currentModel();
        const md = outlineMd(m);
        const name = safeFileName(m.title || (m.root && m.root.title) || '思维导图') + '-大纲.md';
        try {
          const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' });
          const url = URL.createObjectURL(blob);
          const a = document.createElement('a');
          a.href = url; a.download = name; a.style.display = 'none';
          document.body.appendChild(a); a.click(); document.body.removeChild(a);
          setTimeout(() => { try { URL.revokeObjectURL(url); } catch (e) { /* ignore */ } }, 2000);
          toast('已导出 Markdown 大纲：' + name);
          return name;
        } catch (e) {
          console.error('[mind] outline export failed', e);
          toast('导出 Markdown 大纲失败：' + (e && e.message || e));
          return '';
        }
      }

      /* ---- 工具栏 ---- */
      layoutSel.addEventListener('change', () => {
        if (!mm || ro) return;
        const v = safeLayout(layoutSel.value);
        act(() => { mm.setLayout(v); });
        setTimeout(() => { try { if (mm && mm.view && mm.view.fit) mm.view.fit(); } catch (e) { /* ignore */ } }, 60);
      });
      themeSel.addEventListener('change', () => {
        if (!mm || ro) return;
        curTheme = safeTheme(themeSel.value);
        act(() => { mm.setThemeConfig(THEMES[curTheme].cfg); });
      });
      const tb = root.querySelector('#mmTb');
      tb.addEventListener('click', e => {
        const b = e.target.closest('[data-mcmd]'); if (!b) return;
        const c = b.dataset.mcmd;
        if (c === 'fit') { try { if (mm && mm.view && mm.view.fit) mm.view.fit(); } catch (err) { /* ignore */ } return; }
        if (c === 'outline-copy') { copyOutline(); return; }
        if (c === 'outline-export') { exportOutline(); return; }
        if (!mm || ro) return;
        if (c === 'undo') { act(() => mm.execCommand('BACK')); resetActiveAfterHistory(); }
        else if (c === 'redo') { act(() => mm.execCommand('FORWARD')); resetActiveAfterHistory(); }
      });

      /* ======================================================================
         v0.18.0 节点鼠标操作条 + 节点属性面板（备注 / 链接 / 标记 / 概要 / 样式）
         —— 与原有快捷键并存：操作条按钮调用的就是库里的同一批命令（INSERT_CHILD_NODE 等）
         ====================================================================== */
      function activeNodes() {
        const a = (mm && mm.renderer && Array.isArray(mm.renderer.activeNodeList)) ? mm.renderer.activeNodeList : [];
        /* 概要节点（isGeneralization）不算普通节点：库在添加概要后会把它设为选中，这里统一过滤 */
        return a.filter(n => n && !n.isGeneralization);
      }
      function activeNode() {
        const a = activeNodes();
        if (a.length) return a[0];
        return lastActive.length ? lastActive[0] : null;
      }
      function firstTarget() {
        const a = activeNodes().filter(n => n && !n.isGeneralization);
        if (a.length) return a[0];
        const n = activeNode();
        return (n && !n.isGeneralization) ? n : null;
      }
      function ensureNodeBar() {
        if (nbar && nbar.isConnected) return nbar;
        nbar = document.createElement('div');
        nbar.id = 'mmNodeBar'; nbar.className = 'mm-nbar'; nbar.hidden = true;
        nbar.setAttribute('role', 'toolbar'); nbar.setAttribute('aria-label', '节点操作');
        nbar.innerHTML =
          '<div class="mm-nbar-row">' +
            '<button type="button" data-ncmd="child" title="新增子节点（快捷键 Tab）">＋ 子节点</button>' +
            '<button type="button" data-ncmd="sibling" title="新增同级节点（快捷键 Enter）">＋ 同级</button>' +
            '<button type="button" data-ncmd="parent" title="新增父节点（快捷键 Shift+Tab）">＋ 父节点</button>' +
            '<button type="button" data-ncmd="edit" title="编辑节点文字（双击节点 / F2）">编辑</button>' +
            '<button type="button" data-ncmd="del" class="danger" title="删除节点（快捷键 Delete / Backspace）">删除</button>' +
            '<span class="mm-nbar-n" id="mmNodeCount"></span>' +
          '</div>' +
          '<div class="mm-nbar-row mm-nbar-attr">' +
            '<button type="button" data-ncmd="note" title="节点备注：悬停节点上的备注图标可查看">备注</button>' +
            '<button type="button" data-ncmd="link" title="节点链接：点击节点上的链接图标可打开">链接</button>' +
            '<button type="button" data-ncmd="marker" title="标记 / 图标：优先级、进度、表情、符号">标记</button>' +
            '<button type="button" data-ncmd="summary" title="概要：选中一个节点，或按住 Ctrl 多选多个同级节点后添加概要">概要</button>' +
            '<button type="button" data-ncmd="style" title="节点 / 分支样式：填充、文字颜色、边框、形状、分支连线">样式</button>' +
          '</div>';
        nbar.addEventListener('mousedown', e => { e.preventDefault(); e.stopPropagation(); });
        nbar.addEventListener('click', e => {
          const b = e.target.closest('[data-ncmd]'); if (!b || b.disabled) return;
          e.preventDefault(); e.stopPropagation();
          onNodeCmd(b.dataset.ncmd);
        });
        document.body.appendChild(nbar);
        return nbar;
      }
      function ensureNpop() {
        if (npop && npop.isConnected) return npop;
        npop = document.createElement('div');
        npop.id = 'mmNodePop'; npop.className = 'mm-npop'; npop.hidden = true;
        npop.setAttribute('role', 'dialog'); npop.setAttribute('aria-label', '节点属性');
        /* 输入框要能正常聚焦输入；按钮 / 空白不抢走选区 */
        npop.addEventListener('mousedown', e => {
          e.stopPropagation();
          if (!(e.target.closest && e.target.closest('input, textarea, select'))) e.preventDefault();
        });
        npop.addEventListener('click', onPopClick);
        npop.addEventListener('change', onPopChange);
        npop.addEventListener('keydown', onPopKey);
        document.body.appendChild(npop);
        return npop;
      }
      function closeNodePop() {
        if (npop) npop.hidden = true;
        popKind = ''; popTarget = null;
      }
      function hideBarOnly() { if (nbar) nbar.hidden = true; }
      function hideNodeUI() { hideBarOnly(); closeNodePop(); }
      function syncNodeBar(nodes) {
        if (!nbar) return;
        const one = nodes.length === 1 ? nodes[0] : null;
        const isRoot = !!(one && one.isRoot);
        const setDis = (cmd, dis) => { const b = nbar.querySelector('[data-ncmd="' + cmd + '"]'); if (b) b.disabled = !!dis; };
        setDis('sibling', isRoot); setDis('parent', isRoot); setDis('del', isRoot);
        const cnt = nbar.querySelector('#mmNodeCount');
        if (cnt) cnt.textContent = nodes.length > 1 ? ('已选 ' + nodes.length + ' 个节点') : '';
        const dot = (cmd, on) => { const b = nbar.querySelector('[data-ncmd="' + cmd + '"]'); if (b) b.classList.toggle('has', !!on); };
        if (one) {
          dot('note', !!one.getData('note'));
          dot('link', !!one.getData('hyperlink'));
          const ic = one.getData('icon');
          dot('marker', Array.isArray(ic) && ic.length > 0);
          const g = one.getData('generalization');
          dot('summary', !!(g && (!Array.isArray(g) || g.length)));
        } else {
          dot('note', nodes.some(n => !!n.getData('note')));
          dot('link', nodes.some(n => !!n.getData('hyperlink')));
          dot('marker', nodes.some(n => Array.isArray(n.getData('icon')) && n.getData('icon').length > 0));
          dot('summary', nodes.some(n => !!n.getData('generalization')));
        }
      }
      function showNodeBar() {
        if (ro || !mm || destroyed) return;
        const nodes = activeNodes(); if (!nodes.length) { hideBarOnly(); return; }
        ensureNodeBar();
        syncNodeBar(nodes);
        nbar.style.visibility = '';
        nbar.hidden = false;
        positionNodeUI();
      }
      function positionNodeUI() {
        if (!nbar || nbar.hidden || destroyed) return;
        if (editing) { nbar.style.visibility = 'hidden'; return; }
        const node = activeNode();
        const gEl = node && node.group && node.group.node;
        if (!gEl || !gEl.getBoundingClientRect) { hideNodeUI(); return; }
        const r = gEl.getBoundingClientRect();
        if (!r || (!r.width && !r.height)) { hideBarOnly(); return; }
        const vw = window.innerWidth || 1200, vh = window.innerHeight || 800;
        if (r.bottom < 0 || r.top > vh || r.right < 0 || r.left > vw) { nbar.style.visibility = 'hidden'; return; }
        nbar.style.visibility = '';
        const bw = nbar.offsetWidth || 380, bh = nbar.offsetHeight || 72;
        let left = r.left + r.width / 2 - bw / 2;
        left = Math.max(8, Math.min(vw - bw - 8, left));
        let top = r.top - bh - 10;
        if (top < 12) top = r.bottom + 10;
        if (top + bh > vh - 8) top = Math.max(8, r.top - bh - 10);
        nbar.style.left = Math.round(left) + 'px';
        nbar.style.top = Math.round(top) + 'px';
        if (npop && !npop.hidden) positionNodePop();
      }
      function positionSoon() {
        if (rafId || destroyed) return;
        try { rafId = window.requestAnimationFrame(() => { rafId = 0; positionNodeUI(); }); } catch (e) { rafId = 0; positionNodeUI(); }
      }
      function positionNodePop() {
        if (!npop || npop.hidden || !nbar || nbar.hidden) return;
        const br = nbar.getBoundingClientRect();
        const vw = window.innerWidth || 1200, vh = window.innerHeight || 800;
        const pw = npop.offsetWidth || 320, ph = npop.offsetHeight || 220;
        let left = br.right - pw;
        left = Math.max(8, Math.min(vw - pw - 8, left));
        let top = br.bottom + 6;
        if (top + ph > vh - 8) top = Math.max(8, br.top - ph - 6);
        npop.style.left = Math.round(left) + 'px';
        npop.style.top = Math.round(top) + 'px';
      }
      function renderPop(kind, html) {
        ensureNpop();
        popKind = kind;
        npop.innerHTML = html;
        npop.hidden = false;
        positionNodePop();
      }
      function bindMindEvents() {
        mm.on('node_click', (node) => {
          /* 撤销 / 重做后可能出现「数据里 isActive=true、但选中列表里没有」的残留，
             库的 node.active() 见到 isActive 会直接跳过导致点不中节点；这里先把残留清掉 */
          try {
            if (node && !node.isGeneralization && node.getData('isActive') && activeNodes().indexOf(node) < 0) {
              mm.execCommand('SET_NODE_ACTIVE', node, false);
            }
          } catch (e) { /* ignore */ }
        });
        mm.on('node_active', (node, list) => {
          if (destroyed) return;
          const real = (Array.isArray(list) ? list : []).filter(n => n && !n.isGeneralization);
          lastActive = real.length ? real.slice() : [];
          if (!real.length) { hideNodeUI(); return; }
          if (npop && !npop.hidden) closeNodePop();
          showNodeBar();
        });
        mm.on('before_show_text_edit', () => { editing = true; if (nbar) nbar.style.visibility = 'hidden'; });
        mm.on('hide_text_edit', () => { editing = false; if (activeNodes().length) showNodeBar(); });
        mm.on('node_tree_render_end', positionSoon);
        mm.on('view_data_change', positionSoon);
        mm.on('draw_click', () => { if (!activeNodes().length) hideNodeUI(); else positionSoon(); });
        mm.on('beforeDestroy', () => hideNodeUI());
      }
      function onAnyScroll() { positionSoon(); }
      window.addEventListener('resize', positionSoon);
      document.addEventListener('scroll', onAnyScroll, true);

      /* 撤销 / 重做后清掉残留的选中标记并收起操作条，下一次点节点即可正常单选 */
      function resetActiveAfterHistory() {
        try {
          const walk = w => {
            if (!w) return;
            const dta = w.data || w;
            if (dta && dta.isActive) dta.isActive = false;
            (w.children || []).forEach(walk);
          };
          walk(mm.getData());
          if (mm.renderer && Array.isArray(mm.renderer.activeNodeList)) mm.renderer.activeNodeList = [];
          lastActive = [];
          hideNodeUI();
          if (mm.render) mm.render();
        } catch (e) { /* ignore */ }
      }

      function onNodeCmd(cmd) {
        if (!mm || ro || destroyed) return;
        if (cmd === 'note') { openNotePop(); return; }
        if (cmd === 'link') { openLinkPop(); return; }
        if (cmd === 'marker') { openMarkerPop(); return; }
        if (cmd === 'summary') { openSummaryPop(); return; }
        if (cmd === 'style') { openStylePop(); return; }
        if (!activeNodes().length) { const n = activeNode(); if (n) { try { n.active(); } catch (e) { /* ignore */ } } }
        if (!activeNodes().length) return;
        if (cmd === 'edit') {
          const n = activeNodes()[0]; closeNodePop();
          if (n) { try { mm.emit('node_dblclick', n, null); } catch (e) { console.error('[mind] edit text failed', e); } }
          return;
        }
        const map = { child: 'INSERT_CHILD_NODE', sibling: 'INSERT_NODE', parent: 'INSERT_PARENT_NODE', del: 'REMOVE_NODE' };
        const c = map[cmd]; if (!c) return;
        if (cmd === 'del' && activeNodes().every(n => n && n.isRoot)) { toast('根节点不能删除'); return; }
        closeNodePop();
        act(() => { mm.execCommand(c); });
        /* 结构变化后库里可能清空选中态：有选中就刷新操作条，没有就收起，避免操作条停在失效节点上 */
        if (activeNodes().length) { syncNodeBar(activeNodes()); showNodeBar(); } else { hideBarOnly(); }
      }

      /* ---- 节点备注 ---- */
      function openNotePop() {
        const n = firstTarget(); if (!n) { toast('请先选中一个节点'); return; }
        const cur = String(n.getData('note') || '');
        renderPop('note',
          '<div class="mm-pop-t">节点备注</div>' +
          '<textarea id="mmNoteIn" class="mm-pop-ta" rows="4" maxlength="4000" placeholder="写备注（保存后悬停节点上的备注图标即可查看）">' + escAttr(cur) + '</textarea>' +
          '<div class="mm-pop-tip">纯文本，最多 4000 字；随导图保存进 .xmind。</div>' +
          '<div class="mm-pop-acts"><button type="button" class="btn primary sm" data-pact="note-save">保存备注</button>' +
          (cur ? '<button type="button" class="btn sm" data-pact="note-clear">清除备注</button>' : '') +
          '<button type="button" class="btn sm" data-pact="pop-close">取消</button></div>');
        const ta = npop.querySelector('#mmNoteIn'); if (ta) { try { ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length); } catch (e) { /* ignore */ } }
      }
      function saveNote(v) {
        const nodes = activeNodes().filter(n => n && !n.isGeneralization);
        if (!nodes.length) return;
        const val = String(v == null ? '' : v).replace(/\r\n?/g, '\n').trim().slice(0, 4000);
        act(() => { nodes.forEach(n => { mm.execCommand('SET_NODE_NOTE', n, val); }); });
        syncNodeBar(activeNodes());
        closeNodePop();
        toast(val ? '已保存节点备注' : '已清除节点备注');
      }

      /* ---- 节点链接 ---- */
      function openLinkPop() {
        const n = firstTarget(); if (!n) { toast('请先选中一个节点'); return; }
        const cur = String(n.getData('hyperlink') || '');
        renderPop('link',
          '<div class="mm-pop-t">节点链接</div>' +
          '<input id="mmLinkIn" class="mm-pop-in" type="url" maxlength="2048" placeholder="https://example.com" value="' + escAttr(cur) + '">' +
          '<div class="mm-pop-tip">只接受 http:// 或 https:// 开头的网址；保存后节点上出现链接图标，点击可在新标签页打开。</div>' +
          '<div class="mm-pop-acts"><button type="button" class="btn primary sm" data-pact="link-save">保存链接</button>' +
          (cur ? '<button type="button" class="btn sm" data-pact="link-clear">清除链接</button>' : '') +
          '<button type="button" class="btn sm" data-pact="pop-close">取消</button></div>');
        const inp = npop.querySelector('#mmLinkIn'); if (inp) { try { inp.focus(); inp.select(); } catch (e) { /* ignore */ } }
      }
      function saveLink(v) {
        const n = firstTarget(); if (!n) return;
        const raw = String(v == null ? '' : v).trim();
        if (raw) {
          if (raw.length > 2048 || !LINK_RE.test(raw)) { toast('链接需以 http:// 或 https:// 开头，且不超过 2048 字'); return false; }
        }
        act(() => { mm.execCommand('SET_NODE_HYPERLINK', n, raw, raw); });
        syncNodeBar(activeNodes());
        closeNodePop();
        toast(raw ? '已保存节点链接' : '已清除节点链接');
        return true;
      }
      function onPopKey(e) {
        const t = e.target;
        if (!t || !t.id) return;
        if (t.id === 'mmLinkIn' && e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); saveLink(t.value); }
        else if (t.id === 'mmSumIn' && e.key === 'Enter' && popKind === 'summary') {
          e.preventDefault(); e.stopPropagation();
          if (popTarget && popTarget.gen) updateSummary(t.value); else addSummary(t.value);
        }
        else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeNodePop(); }
        else if (e.key === 'Enter' && popKind === 'note' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); e.stopPropagation(); saveNote(t.value); }
      }

      /* ---- 节点标记 / 图标（simple-mind-map 内置 iconList：优先级 / 进度 / 表情 / 符号） ---- */
      function markerGroups() {
        const list = (SMM && Array.isArray(SMM.iconList)) ? SMM.iconList : [];
        return list.map(g => ({
          type: String(g.type || ''),
          label: String(g.name || g.type || ''),
          items: (Array.isArray(g.list) ? g.list : []).map(it => ({ key: String(g.type) + '_' + String(it.name), name: String(it.name), icon: String(it.icon || '') }))
        })).filter(g => g.type && g.items.length);
      }
      function nodeMarkers(n) {
        const arr = n && Array.isArray(n.getData('icon')) ? n.getData('icon') : [];
        return arr.filter(x => typeof x === 'string');
      }
      function openMarkerPop() {
        const n = firstTarget(); if (!n) { toast('请先选中一个节点'); return; }
        const groups = markerGroups();
        const cur = nodeMarkers(n);
        let html = '<div class="mm-pop-t">节点标记 / 图标</div><div class="mm-pop-scroll">';
        if (!groups.length) html += '<div class="mm-pop-tip">图标库尚未加载完成，请关闭后重试。</div>';
        groups.forEach(g => {
          html += '<div class="mm-mk-g"><div class="mm-mk-gl">' + esc(g.label) + '</div><div class="mm-mk-list">' +
            g.items.map(it => '<button type="button" class="mm-mk' + (cur.indexOf(it.key) >= 0 ? ' on' : '') + '" data-mk="' + escAttr(it.key) + '" data-mkg="' + escAttr(g.type) + '" title="' + escAttr(g.label + ' ' + it.name) + '" aria-pressed="' + (cur.indexOf(it.key) >= 0 ? 'true' : 'false') + '">' + it.icon + '</button>').join('') +
            '</div></div>';
        });
        html += '</div><div class="mm-pop-tip">可多选；同一组（优先级 / 进度 / 表情 / 符号）只保留一个，再点已选中的可取消。</div>' +
          '<div class="mm-pop-acts"><button type="button" class="btn sm" data-pact="marker-clear">清除全部标记</button>' +
          '<button type="button" class="btn sm" data-pact="pop-close">完成</button></div>';
        renderPop('marker', html);
      }
      function syncMarkerButtons(n) {
        if (!npop || npop.hidden) return;
        const cur = nodeMarkers(n);
        Array.from(npop.querySelectorAll('[data-mk]')).forEach(b => {
          const on = cur.indexOf(b.getAttribute('data-mk')) >= 0;
          b.classList.toggle('on', on);
          b.setAttribute('aria-pressed', on ? 'true' : 'false');
        });
      }
      function toggleMarker(key, group) {
        const n = firstTarget(); if (!n || !key) return;
        let arr = nodeMarkers(n).slice();
        if (arr.indexOf(key) >= 0) arr = arr.filter(x => x !== key);
        else {
          if (group) arr = arr.filter(x => String(x).split('_')[0] !== group);
          if (arr.length >= 12) arr = arr.slice(1);
          arr.push(key);
        }
        act(() => { mm.execCommand('SET_NODE_ICON', n, arr); });
        syncMarkerButtons(n);
        syncNodeBar(activeNodes());
      }
      function clearMarkers() {
        const n = firstTarget(); if (!n) return;
        act(() => { mm.execCommand('SET_NODE_ICON', n, []); });
        syncMarkerButtons(n);
        syncNodeBar(activeNodes());
        toast('已清除选中节点的全部标记');
      }

      /* ---- 概要（单节点 / 按住 Ctrl 多选同级节点 → 多节点概要；文字可改、可删除） ---- */
      function gensOf(n) {
        if (!n || !n.getData) return [];
        let g = n.getData('generalization');
        if (!g) return [];
        if (!Array.isArray(g)) g = [g];
        return g.filter(x => x && typeof x === 'object');
      }
      function summaryTarget() {
        const nodes = activeNodes().filter(n => n && !n.isGeneralization);
        if (!nodes.length) return null;
        if (nodes.length === 1) {
          const n = nodes[0];
          if (n.isRoot) return { error: 'root' };
          const gens = gensOf(n);
          return { owner: n, node: n, gen: gens.length ? gens[0] : null, multi: false };
        }
        const parent = nodes[0].parent;
        const same = nodes.filter(n => n.parent === parent);
        if (!parent || same.length < 2) {
          const n = nodes[0];
          if (n.isRoot) return { error: 'root' };
          const gens = gensOf(n);
          return { owner: n, node: n, gen: gens.length ? gens[0] : null, multi: false };
        }
        const idxs = same.map(n => n.getIndexInBrothers()).sort((a, b) => a - b);
        const a = idxs[0], b = idxs[idxs.length - 1];
        const hit = gensOf(parent).find(g => Array.isArray(g.range) && g.range[0] <= a && g.range[1] >= b) || null;
        return { owner: parent, node: same[0], gen: hit, multi: true, range: [a, b] };
      }
      function openSummaryPop() {
        const t = summaryTarget();
        if (!t) { toast('请先选中一个节点'); return; }
        if (t.error === 'root') { toast('根节点不能加概要：请选中分支节点，或按住 Ctrl 多选多个同级节点'); return; }
        popTarget = t;
        const nodeTxt = cleanTitle(t.node.getData('text'), 1);
        const cover = t.gen
          ? (Array.isArray(t.gen.range) ? ('第 ' + (Number(t.gen.range[0]) + 1) + '–' + (Number(t.gen.range[1]) + 1) + ' 个同级节点') : ('「' + nodeTxt + '」这个节点'))
          : (t.multi ? ('第 ' + (t.range[0] + 1) + '–' + (t.range[1] + 1) + ' 个同级节点（多节点概要）') : ('「' + nodeTxt + '」这个节点'));
        if (t.gen) {
          renderPop('summary',
            '<div class="mm-pop-t">编辑概要</div>' +
            '<input id="mmSumIn" class="mm-pop-in" type="text" maxlength="200" value="' + escAttr(htmlToText(t.gen.text || '').replace(/\s+/g, ' ').trim() || '概要') + '">' +
            '<div class="mm-pop-tip">当前概要覆盖：' + esc(cover) + '。</div>' +
            '<div class="mm-pop-acts"><button type="button" class="btn primary sm" data-pact="sum-save">保存概要文字</button>' +
            '<button type="button" class="btn sm" data-pact="sum-del">删除概要</button>' +
            '<button type="button" class="btn sm" data-pact="pop-close">取消</button></div>');
        } else {
          renderPop('summary',
            '<div class="mm-pop-t">添加概要</div>' +
            '<input id="mmSumIn" class="mm-pop-in" type="text" maxlength="200" value="概要">' +
            '<div class="mm-pop-tip">将为 ' + esc(cover) + ' 添加概要；加好后双击概要节点也能改字。</div>' +
            '<div class="mm-pop-acts"><button type="button" class="btn primary sm" data-pact="sum-add">添加概要</button>' +
            '<button type="button" class="btn sm" data-pact="pop-close">取消</button></div>');
        }
        const inp = npop.querySelector('#mmSumIn'); if (inp) { try { inp.focus(); inp.select(); } catch (e) { /* ignore */ } }
      }
      function addSummary(text) {
        const nodes = activeNodes().filter(n => n && !n.isGeneralization);
        if (!nodes.length) return;
        if (nodes.every(n => n.isRoot)) { toast('根节点不能加概要：请选中分支节点，或按住 Ctrl 多选多个同级节点'); return; }
        const txt = String(text == null ? '' : text).trim().slice(0, 200) || '概要';
        const keep = nodes.slice();
        closeNodePop();
        act(() => { mm.execCommand('ADD_GENERALIZATION', { text: txt }); });
        /* 库添加概要后会清空多选 / 异步重建画布并把概要节点设为选中：等渲染结束后把选中态还给原节点 */
        const restore = () => {
          if (destroyed || !mm) return;
          try {
            if (activeNodes().length) return;
            keep.forEach(n => {
              try {
                if (!n || n.isGeneralization) return;
                if (n.getData('isActive')) mm.execCommand('SET_NODE_ACTIVE', n, false);
                n.active();
              } catch (e) { /* 节点已失效则跳过 */ }
            });
            if (activeNodes().length) { showNodeBar(); syncNodeBar(activeNodes()); } else { hideBarOnly(); }
          } catch (e) { /* ignore */ }
        };
        setTimeout(restore, 60);
        setTimeout(restore, 260);
        toast('已添加概要：选中节点后再点「概要」可改文字或删除');
      }
      function updateSummary(text) {
        const t = popTarget; if (!t || !t.gen) return;
        const owner = t.owner, gen = t.gen;
        const txt = String(text == null ? '' : text).trim().slice(0, 200) || '概要';
        const arr = gensOf(owner).map(g => ((g === gen || (g.uid && g.uid === gen.uid)) ? Object.assign({}, g, { text: txt }) : g));
        act(() => { mm.execCommand('SET_NODE_DATA', owner, { generalization: arr }); mm.render(); });
        syncNodeBar(activeNodes());
        closeNodePop();
        toast('已更新概要文字');
      }
      function deleteSummary() {
        const t = popTarget; if (!t || !t.gen) return;
        const owner = t.owner, gen = t.gen;
        const arr = gensOf(owner).filter(g => !(g === gen || (g.uid && g.uid === gen.uid)));
        act(() => { mm.execCommand('SET_NODE_DATA', owner, { generalization: arr.length ? arr : null }); mm.render(); });
        syncNodeBar(activeNodes());
        closeNodePop();
        toast('已删除概要');
      }

      /* ---- 节点 / 分支样式（填充色、文字色、边框、形状、分支连线色与线型、加粗斜体下划线） ---- */
      function styleNodes() {
        const a = activeNodes().filter(n => n && !n.isGeneralization);
        if (a.length) return a;
        const n = firstTarget();
        return n ? [n] : [];
      }
      function swatchRow(prop, colors, cur) {
        return colors.map(c => '<button type="button" class="mm-sw' + (String(cur || '').toUpperCase() === c ? ' on' : '') + '" data-sw="' + prop + '" data-c="' + c + '" style="background:' + c + '" title="' + c + '" aria-label="' + prop + ' ' + c + '"></button>').join('');
      }
      function selOpts(list, cur) {
        return list.map(x => '<option value="' + escAttr(x[0]) + '"' + (String(cur || '') === x[0] ? ' selected' : '') + '>' + esc(x[1]) + '</option>').join('');
      }
      function openStylePop() {
        const nodes = styleNodes(); if (!nodes.length) { toast('请先选中一个节点'); return; }
        const d = nodes[0].getData() || {};
        popStyle = styleOfDta(d);
        const c = popStyle;
        const hexOr = (v, fb) => (normHex(v) || fb);
        const bw = c.borderWidth != null ? String(c.borderWidth) : '';
        const bd = c.borderDasharray || 'none';
        const ld = c.lineDasharray || 'none';
        const html =
          '<div class="mm-pop-t">节点 / 分支样式 <span class="mm-pop-sub">' + (nodes.length > 1 ? ('已选 ' + nodes.length + ' 个节点') : '') + '</span></div>' +
          '<div class="mm-pop-scroll">' +
            '<div class="mm-st-sec"><div class="mm-st-lb">形状</div><select id="mmStShape" class="mm-pop-sel">' + selOpts(SHAPE_PRESETS, c.shape || '') + '</select></div>' +
            '<div class="mm-st-sec"><div class="mm-st-lb">节点填充</div><div class="mm-sw-row">' + swatchRow('fillColor', SWATCHES, c.fillColor) +
              '<label class="mm-st-clr" title="自定义填充色"><input type="color" id="mmStFill" value="' + hexOr(c.fillColor, '#FFFFFF') + '"></label>' +
              '<button type="button" class="mm-st-none" data-pact="st-fill-none">透明</button></div></div>' +
            '<div class="mm-st-sec"><div class="mm-st-lb">文字颜色</div><div class="mm-sw-row">' + swatchRow('color', SWATCHES_TEXT, c.color) +
              '<label class="mm-st-clr" title="自定义文字颜色"><input type="color" id="mmStColor" value="' + hexOr(c.color, '#1F2933') + '"></label></div></div>' +
            '<div class="mm-st-sec"><div class="mm-st-lb">边框</div><div class="mm-sw-row">' + swatchRow('borderColor', SWATCHES, c.borderColor) +
              '<label class="mm-st-clr" title="自定义边框颜色"><input type="color" id="mmStBorder" value="' + hexOr(c.borderColor, '#7E9A92') + '"></label></div>' +
              '<div class="mm-st-row2"><span>粗细</span><select id="mmStBw" class="mm-pop-sel">' +
                '<option value="0"' + (bw === '0' ? ' selected' : '') + '>无边框</option>' +
                '<option value="1"' + (bw === '1' ? ' selected' : '') + '>1 px</option>' +
                '<option value="2"' + (bw === '2' ? ' selected' : '') + '>2 px</option>' +
                '<option value="3"' + (bw === '3' ? ' selected' : '') + '>3 px</option></select>' +
              '<span>线型</span><select id="mmStBd" class="mm-pop-sel">' + selOpts(DASH_PRESETS, bd) + '</select></div></div>' +
            '<div class="mm-st-sec"><div class="mm-st-lb">分支连线</div><div class="mm-sw-row">' + swatchRow('lineColor', SWATCHES, c.lineColor) +
              '<label class="mm-st-clr" title="自定义分支连线颜色"><input type="color" id="mmStLine" value="' + hexOr(c.lineColor, '#7E9A92') + '"></label></div>' +
              '<div class="mm-st-row2"><span>线型</span><select id="mmStLd" class="mm-pop-sel">' + selOpts(DASH_PRESETS, ld) + '</select></div></div>' +
            '<div class="mm-st-sec"><div class="mm-st-lb">文字</div><div class="mm-st-togs">' +
              '<button type="button" class="mm-tog' + (c.fontWeight === 'bold' ? ' on' : '') + '" data-tog="fontWeight" data-v="bold" title="加粗"><b>B</b> 加粗</button>' +
              '<button type="button" class="mm-tog' + (c.fontStyle === 'italic' ? ' on' : '') + '" data-tog="fontStyle" data-v="italic" title="斜体"><i>I</i> 斜体</button>' +
              '<button type="button" class="mm-tog' + (c.textDecoration === 'underline' ? ' on' : '') + '" data-tog="textDecoration" data-v="underline" title="下划线"><u>U</u> 下划线</button>' +
            '</div></div>' +
          '</div>' +
          '<div class="mm-pop-tip">对当前选中的节点生效（按住 Ctrl 可多选节点一起改）；样式随导图保存，重新打开可还原。</div>' +
          '<div class="mm-pop-acts"><button type="button" class="btn sm" data-pact="style-reset">恢复默认样式</button>' +
          '<button type="button" class="btn sm" data-pact="pop-close">完成</button></div>';
        renderPop('style', html);
      }
      function syncStyleUI() {
        if (!npop || npop.hidden || popKind !== 'style') return;
        const c = popStyle || {};
        Array.from(npop.querySelectorAll('[data-sw]')).forEach(b => {
          const prop = b.getAttribute('data-sw');
          b.classList.toggle('on', String(c[prop] || '').toUpperCase() === String(b.getAttribute('data-c') || '').toUpperCase());
        });
        Array.from(npop.querySelectorAll('[data-tog]')).forEach(b => {
          b.classList.toggle('on', c[b.getAttribute('data-tog')] === b.getAttribute('data-v'));
        });
        const setVal = (id, v) => { const el = npop.querySelector('#' + id); if (el && v !== undefined && v !== null && v !== '') el.value = String(v); };
        setVal('mmStShape', c.shape);
        setVal('mmStBw', c.borderWidth);
        setVal('mmStBd', c.borderDasharray || 'none');
        setVal('mmStLd', c.lineDasharray || 'none');
      }
      function applyStyle(patch) {
        const nodes = styleNodes(); if (!nodes.length) return;
        const clean = {};
        Object.keys(patch || {}).forEach(k => { if (STYLE_KEYS.indexOf(k) >= 0 && patch[k] !== undefined && patch[k] !== null && patch[k] !== '') clean[k] = patch[k]; });
        if (!Object.keys(clean).length) return;
        act(() => { nodes.forEach(n => { mm.execCommand('SET_NODE_STYLES', n, clean); }); });
        popStyle = Object.assign({}, popStyle, clean);
        syncStyleUI();
        syncNodeBar(activeNodes());
      }
      function clearStyle() {
        const nodes = styleNodes(); if (!nodes.length) return;
        act(() => { nodes.forEach(n => { try { mm.execCommand('REMOVE_CUSTOM_STYLES', n); } catch (e) { /* ignore */ } }); });
        closeNodePop();
        toast('已恢复默认样式');
      }

      function onPopClick(e) {
        const sw = e.target.closest('[data-sw]');
        if (sw) { e.preventDefault(); applyStyle({ [sw.dataset.sw]: sw.dataset.c }); return; }
        const tog = e.target.closest('[data-tog]');
        if (tog) {
          e.preventDefault();
          const prop = tog.dataset.tog, v = tog.dataset.v;
          const off = prop === 'textDecoration' ? 'none' : 'normal';
          applyStyle({ [prop]: popStyle[prop] === v ? off : v });
          return;
        }
        const mk = e.target.closest('[data-mk]');
        if (mk) { e.preventDefault(); toggleMarker(mk.dataset.mk, mk.dataset.mkg); return; }
        const b = e.target.closest('[data-pact]'); if (!b) return;
        e.preventDefault();
        const cmd = b.dataset.pact;
        if (cmd === 'pop-close') { closeNodePop(); return; }
        if (cmd === 'note-save') { const ta = npop.querySelector('#mmNoteIn'); saveNote(ta ? ta.value : ''); return; }
        if (cmd === 'note-clear') { saveNote(''); return; }
        if (cmd === 'link-save') { const inp = npop.querySelector('#mmLinkIn'); saveLink(inp ? inp.value : ''); return; }
        if (cmd === 'link-clear') { saveLink(''); return; }
        if (cmd === 'marker-clear') { clearMarkers(); return; }
        if (cmd === 'sum-add') { const inp = npop.querySelector('#mmSumIn'); addSummary(inp ? inp.value : ''); return; }
        if (cmd === 'sum-save') { const inp = npop.querySelector('#mmSumIn'); updateSummary(inp ? inp.value : ''); return; }
        if (cmd === 'sum-del') { deleteSummary(); return; }
        if (cmd === 'st-fill-none') { applyStyle({ fillColor: 'transparent' }); return; }
        if (cmd === 'style-reset') { clearStyle(); return; }
      }
      function onPopChange(e) {
        const t = e.target; if (!t || !t.id) return;
        const v = t.value;
        if (t.id === 'mmStShape') { applyStyle({ shape: v }); return; }
        if (t.id === 'mmStFill') { const h = normHex(v); if (h) applyStyle({ fillColor: h }); return; }
        if (t.id === 'mmStColor') { const h = normHex(v); if (h) applyStyle({ color: h }); return; }
        if (t.id === 'mmStBorder') { const h = normHex(v); if (h) applyStyle({ borderColor: h }); return; }
        if (t.id === 'mmStLine') { const h = normHex(v); if (h) applyStyle({ lineColor: h }); return; }
        if (t.id === 'mmStBw') { applyStyle({ borderWidth: Number(v) || 0 }); return; }
        if (t.id === 'mmStBd') { applyStyle({ borderDasharray: v }); return; }
        if (t.id === 'mmStLd') { applyStyle({ lineDasharray: v }); return; }
      }

      /* ---- 编辑器契约（OfficeUI 调用） ---- */
      function getModel() { return mm ? smmToCanon(mm, canon.layout, curTheme, canon.title) : clone(canon); }
      function setModel(m, opts) {
        const next = clone(m || {});
        canon = next;
        curTheme = safeTheme(next.theme);
        lastActive = [];
        hideNodeUI();
        if (!mm) { syncUi(); return; }
        suppress++;
        try {
          const smmData = canonToSmm(canon);
          mm.setLayout(smmData.layout, true);
          mm.setThemeConfig(THEMES[curTheme].cfg, true);
          mm.setData(smmData.data);
        } catch (e) { console.error('[mind] setModel failed', e); }
        syncUi();
        setTimeout(() => { suppress = Math.max(0, suppress - 1); }, 120);
        if (!opts || !opts.afterSave) { /* 撤销/重做走库内历史，这里不额外处理 */ }
      }
      function focus() { /* 画布无需自动聚焦，避免误触快捷键 */ }
      function beforeSave() { closeNodePop(); commitEdit(); }
      function onEscape() {
        if (npop && !npop.hidden) { closeNodePop(); return true; }
        return commitEdit();
      }
      function destroy() {
        destroyed = true;
        try { if (mm) mm.destroy(); } catch (e) { /* ignore */ }
        mm = null;
        hideNodeUI();
        window.removeEventListener('resize', positionSoon);
        document.removeEventListener('scroll', onAnyScroll, true);
        if (rafId) { try { cancelAnimationFrame(rafId); } catch (e) { /* ignore */ } rafId = 0; }
        if (nbar && nbar.parentNode) nbar.parentNode.removeChild(nbar);
        if (npop && npop.parentNode) npop.parentNode.removeChild(npop);
        nbar = null; npop = null; lastActive = [];
      }
      return { getModel, setModel, focus, beforeSave, onEscape, onKey: function () { return false; }, destroy,
        outline: { copy: copyOutline, export: exportOutline, md: function () { return outlineMd(getModel()); } },
        node: { bar: function () { return nbar; }, pop: function () { return npop; }, active: activeNode, cmd: onNodeCmd } };
    }
  };
})();
