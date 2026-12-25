/* 归墟 v0.12.0 · 思维导图编辑器（.xmind）
   画布渲染与交互复用开源库 simple-mind-map 0.14.0-fix.3（MIT 许可证，可免费商用；见 vendor/simple-mind-map/NOTICE.md）。
   · 按需动态 import：只有打开思维导图块时才加载 1.6 MB 的画布内核，不拖慢其它页面。
   · 归墟内部模型：{ title, layout, theme, root: { id, title, children: [...] } }
     simple-mind-map 的节点格式：{ data: { text, uid, expand }, children: [...] }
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
    const d = document.createElement('div'); d.innerHTML = s; return d.textContent || '';
  }
  function cleanTitle(v, depth) {
    const t = htmlToText(v).replace(/\s+/g, ' ').trim().slice(0, 200);
    return t || (depth === 0 ? '中心主题' : '分支主题');
  }
  function safeTheme(t) { return THEMES[t] ? t : 'default'; }
  function safeLayout(l) { return LAYOUTS.some(x => x[0] === l) ? l : 'mindMap'; }

  /* 归墟模型 → simple-mind-map 节点树 */
  function canonToSmm(model) {
    const m = model && typeof model === 'object' ? model : {};
    const root = (m.root && typeof m.root === 'object') ? m.root : { title: m.title || '中心主题', children: [] };
    const conv = (n, depth) => {
      const out = { data: { text: cleanTitle(n && n.title, depth), expand: true }, children: [] };
      if (n && typeof n.id === 'string' && ID_RE.test(n.id)) out.data.uid = n.id;
      const kids = Array.isArray(n && n.children) ? n.children : [];
      if (depth < MAX_DEPTH) kids.forEach(c => { if (c && typeof c === 'object') out.children.push(conv(c, depth + 1)); });
      return out;
    };
    return { data: conv(root, 0), layout: safeLayout(m.layout) };
  }

  /* simple-mind-map 节点树 → 归墟模型（节点 id 沿用库内 uid，保存后往返不变） */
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
      return out;
    };
    const root = d ? conv(d, 0) : { id: 'n_root', title: cleanTitle(fallbackTitle, 0), children: [] };
    const lay = (mm && mm.getLayout && mm.getLayout()) || layout || 'mindMap';
    return { title: root.title, layout: safeLayout(lay), theme: safeTheme(theme), root };
  }

  OE.mind = {
    mount: function (root, ctx) {
      const ro = !!ctx.readonly, O = ctx.O;
      const initModel = clone(ctx.model || {});
      let canon = initModel;
      let curTheme = safeTheme(initModel.theme);
      let SMM = null, mm = null, suppress = 0, destroyed = false;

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
          <span class="mm-tip">双击节点改文字 · Tab 加子节点 · Enter 加同级 · Delete 删除节点 · 拖动画布平移 · 滚轮缩放</span>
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
        suppress++;
        try {
          mm = new SMM({
            el: canvas, data: smmData.data, layout: smmData.layout, theme: 'default',
            themeConfig: THEMES[curTheme].cfg, readonly: ro,
            enableShortcutOnlyWhenMouseInSvg: false, fit: true, mousewheelAction: 'zoom',
            defaultInsertSecondLevelNodeText: '分支主题', defaultInsertBelowSecondLevelNodeText: '分支主题',
            maxHistoryCount: 200
          });
        } catch (e) {
          suppress = Math.max(0, suppress - 1);
          console.error('[mind] init failed', e);
          stage.innerHTML = '<div class="oe-loading">思维导图画布初始化失败：' + esc(e && e.message || e) + '</div>';
          return;
        }
        mm.on('data_change', markDirty);
        mm.on('layout_change', () => { syncUi(); markDirty(); });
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
        if (!mm || ro) return;
        if (c === 'undo') act(() => mm.execCommand('BACK'));
        else if (c === 'redo') act(() => mm.execCommand('FORWARD'));
      });

      /* ---- 编辑器契约（OfficeUI 调用） ---- */
      function getModel() { return mm ? smmToCanon(mm, canon.layout, curTheme, canon.title) : clone(canon); }
      function setModel(m, opts) {
        const next = clone(m || {});
        canon = next;
        curTheme = safeTheme(next.theme);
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
      function beforeSave() { commitEdit(); }
      function onEscape() { return commitEdit(); }
      function destroy() {
        destroyed = true;
        try { if (mm) mm.destroy(); } catch (e) { /* ignore */ }
        mm = null;
      }
      return { getModel, setModel, focus, beforeSave, onEscape, onKey: function () { return false; }, destroy };
    }
  };
})();
