/* ═══════════════════════════════════════════════════════════════
   归墟 · 原型 v5.0 · 布局与交互（并入自布局调整草图 v4，2026-12-24；initV5 之后执行）
   ① 侧栏：宽侧栏 + 分类入口（仅「全部知识」视图、未搜索时显示）
   ② 列表顶部：保密级别筛选（公开/内部/私密/机密）+ 标签 chips
   ③ 筛选状态：state.secFilter（补默认值）
   ④ 浏览区顶部：页面标签 = 左侧列表多选勾选的条目（可切换、可关闭）；
      点标签 × = 取消该篇多选；标签数 ≥ 2 时右侧出现「智能分析」按钮，
      把勾选标签页资料送 AI 分析汇总（受保护白名单 / 敏感库不出站）
   ⑤ 列表多选框：20×20，与标题首行同轴，点击多选
   ═══════════════════════════════════════════════════════════════ */
(function () {
  var logoSrc = '';
  if (typeof state.secFilter === 'undefined') state.secFilter = '';

  window.renderSidebar = function () {
    var nav = document.querySelector('#sideNav'); if (!nav) return;
    var active = (typeof activeItems === 'function') ? activeItems() : [];
    var v = state.view || 'home';
    var inboxN = active.filter(function (i) { return i.category === '未分类'; }).length;
    var sens = (typeof isSensitive === 'function') ? isSensitive() : false;
    var searching = !!String(state.search || '').trim();
    var navOn = function (view) {
      return (v === view || (v === 'note' && view === 'home')) && !searching && !state.onlyWl;
    };
    var item = function (view, icon, label, extra) {
      var on = navOn(view) ? ' on' : '';
      var act = view === 'ai' ? 'ai-open' : 'nav';
      return '<button class="v5n-item' + on + '" data-view="' + view + '" data-action="' + act + '" title="' + label + '">' +
        '<svg class="ic"><use href="#' + icon + '"/></svg>' +
        '<span class="v5n-tx">' + label + '</span>' + (extra || '') + '</button>';
    };

    var h = '';
    h += '<button class="v5n-import" data-action="import" title="导入资料（文档 / 网页 / 粘贴文本）">' +
         '<svg class="ic"><use href="#i-plus"/></svg><span>导入资料</span></button>';
    h += item('home', 'i-grid', '工作台');
    h += item('all', 'i-book', '全部知识', '<span class="v5n-count">' + active.length + '</span>');
    h += item('inbox', 'i-inbox', '收件箱', inboxN ? '<span class="v5n-count">' + inboxN + '</span>' : '');
    h += item('graph', 'i-graph', '关键词图谱');
    h += item('ai', 'i-sparkle', '智能分析', sens ? '<span class="v5n-lock">已禁用</span>' : '');
    h += item('log', 'i-log', '操作日志');
    h += '<div class="v5n-sep"></div>';
    h += item('spec', 'i-db', '数据格式', '<span class="v5n-count is-v">v1.0</span>');
    h += '<button class="v5n-item" data-action="settings" title="设置">' +
         '<svg class="ic"><use href="#i-settings"/></svg><span class="v5n-tx">设置</span></button>';

    /* 分类入口：只在导航切到「全部知识」时显示（其它视图一律不显示） */
    var cats = (typeof CATS !== 'undefined') ? CATS.filter(function (c) {
      return active.some(function (i) { return i.category === c.name; });
    }) : [];
    if (cats.length && v === 'all' && !searching) {
      var allOn = v === 'all' && !searching && !state.category && !state.tag && !state.onlyWl;
      h += '<div class="v5n-sep"></div><div class="v5n-grp">分类</div>';
      h += '<button class="v5n-cat' + (allOn ? ' on' : '') + '" data-action="nav" data-view="all" title="全部资料">' +
           '<span class="v5n-cat-tx">全部</span><span class="v5n-count">' + active.length + '</span></button>';
      h += cats.map(function (c) {
        var n = active.filter(function (i) { return i.category === c.name; }).length;
        var on = v === 'all' && !searching && state.category === c.name && !state.onlyWl;
        return '<button class="v5n-cat' + (on ? ' on' : '') + '" data-action="cat" data-cat="' + esc(c.name) + '" title="分类：' + esc(c.name) + '">' +
          '<span class="v5n-cat-tx">' + esc(c.name) + '</span><span class="v5n-count">' + n + '</span></button>';
      }).join('');
    }
    nav.innerHTML = h;

    /* 顶部 logo 行：横排 logo + 名称/副标题 */
    var head = document.querySelector('.v5-nhead');
    if (head) {
      var img = head.querySelector('img');
      if (img && !logoSrc) logoSrc = img.getAttribute('src') || '';
      if (head.getAttribute('data-draft') !== '1' && logoSrc) {
        head.setAttribute('data-draft', '1');
        head.innerHTML = '<div class="v5-logo"><img src="' + logoSrc + '" alt="归墟 Logo" draggable="false"></div>' +
          '<div class="v5-ntext"><b>归墟</b><small>本地知识库</small></div>';
      }
    }

    /* 底部：本地存储卡 + 本地账户 */
    var foot = document.querySelector('.v5-nfoot');
    if (foot) {
      var sumN = active.filter(function (i) { return !!i.sum; }).length;
      var libN = (typeof LIBRARIES !== 'undefined' && LIBRARIES.length) ? LIBRARIES.length : 0;
      var pct = active.length ? Math.round(sumN / active.length * 100) : 0;
      foot.innerHTML =
        '<div class="v5n-store">' +
          '<div class="v5n-store-top"><span>本地存储</span><b>' + active.length + ' 篇 · ' + libN + ' 库</b></div>' +
          '<div class="v5n-store-bar"><i style="width:' + Math.max(6, pct) + '%"></i></div>' +
          '<small>摘要 ' + sumN + ' / ' + active.length + ' · 仅存本机</small>' +
        '</div>' +
        '<div class="v5n-account">' +
          '<div class="v5-avatar">归</div>' +
          '<div class="v5n-acc-tx"><b>本地账户</b><small>仅本机 · 离线可用</small></div>' +
        '</div>';
    }

    /* 保留旧侧栏容器清空逻辑（v4 遗留） */
    var c = document.querySelector('#sideCats'), tg = document.querySelector('#sideTags'), sc = document.querySelector('#storageCard');
    if (c) c.innerHTML = '';
    if (tg) tg.innerHTML = '';
    if (sc) sc.innerHTML = '';
  };

  /* ── 列表顶部筛选行：保密级别下拉 + 标签 chips（分类已移至侧栏） ── */
  window.v5ListChips = function () {
    var f = document.querySelector('#listFilters'); if (!f) return;
    Array.prototype.forEach.call(f.querySelectorAll('.v5-secf, .v5-chips'), function (el) { el.remove(); });
    var searching = !!String(state.search || '').trim();
    if (searching || state.view !== 'all') return;
    var active = activeItems();
    var lv = state.secFilter || '';
    var opts = [['', '保密级别'], ['public', '公开'], ['internal', '内部'], ['private', '私密'], ['confidential', '机密']];
    var h = '<label class="v5-secf' + (lv ? ' on' : '') + '" title="按保密级别筛选">' +
      '<svg class="ic"><use href="#i-shield"/></svg>' +
      '<select id="v5SecFilter" aria-label="按保密级别筛选">' +
      opts.map(function (o) {
        return '<option value="' + o[0] + '"' + (o[0] === lv ? ' selected' : '') + '>' + o[1] + '</option>';
      }).join('') + '</select></label>';

    var tc = {}; active.forEach(function (i) { (i.tags || []).forEach(function (t) { tc[t] = (tc[t] || 0) + 1; }); });
    var tags = Object.keys(tc).sort(function (a, b) { return tc[b] - tc[a] || a.localeCompare(b, 'zh'); }).slice(0, 8);
    if (tags.length) {
      h += '<div class="v5-chips">' +
        tags.map(function (t) {
          return '<button class="v5-chip ' + (state.tag === t ? 'on' : '') + '" data-action="tag" data-tag="' + esc(t) + '">#' + esc(t) + '<i>' + tc[t] + '</i></button>';
        }).join('') + '</div>';
    }
    f.innerHTML += h; f.hidden = false;
  };

  /* 保密级别筛选：作用于「全部资料」列表（与分类 / 标签 / 仅看白名单 取交集） */
  var __baseCurrentList = currentList;
  window.currentList = function () {
    var cur = __baseCurrentList();
    var lv = state.secFilter || '';
    if (lv && cur.kind === 'all') {
      var get = (typeof v5SecOf === 'function') ? v5SecOf : function (it) { return it.secLevel || 'public'; };
      cur.items = cur.items.filter(function (it) { return get(it) === lv; });
    }
    return cur;
  };

  /* renderList 后补回筛选控件（排序 / 勾选条目等直接调 renderList 时也不丢控件） */
  var __baseRenderList = renderList;
  window.renderList = function () {
    __baseRenderList();
    if (typeof v5ListChips === 'function') v5ListChips();
    var lv = state.secFilter || '';
    if (lv && state.view === 'all') {
      var box = document.querySelector('#listScroll');
      if (box && box.querySelector('.empty') && !box.querySelector('.list-item')) {
        var h3 = box.querySelector('.empty h3'), p = box.querySelector('.empty p');
        var lb = (typeof v5SecLabel === 'function') ? v5SecLabel(lv) : lv;
        if (h3) h3.textContent = '没有该密级的条目';
        if (p) p.textContent = '当前筛选：保密级别 = ' + lb + '；可在列表顶部切回其他级别。';
      }
    }
  };

  /* 保密级别下拉切换 */
  document.addEventListener('change', function (e) {
    var t = e.target;
    if (!t || t.id !== 'v5SecFilter') return;
    state.secFilter = t.value || '';
    renderAll();
  });

  /* ══════════════════════════════════════════════════════════════
     页面标签（浏览区顶部，类似浏览器多标签页）
     · 标签 = 左侧列表中「多选打勾」的条目（按勾选顺序），未勾选的打开不生成标签
     · 勾选 / 取消勾选即增删标签；点标签切换查看；点 × 关闭（= 取消该条勾选，
       关当前标签则激活相邻标签）
     · 标签数 ≥ 2 时，标签栏右侧出现「智能分析」按钮：
       把标签页资料（未受白名单保护的）送智能分析 / 汇总
     ══════════════════════════════════════════════════════════════ */

  function v5TabList() {
    var out = [];
    if (!state.sel || typeof state.sel.forEach !== 'function') return out;
    state.sel.forEach(function (id) {
      var it = ITEMS.find(function (i) { return i.id === id; });
      if (it && !it.deletedAt && (it.lib || 'lib_ds') === state.library) out.push(it);
    });
    return out;
  }
  function v5TabBar() {
    var pane = document.querySelector('#detailPane'); if (!pane) return null;
    var bar = document.getElementById('v5TabBar');
    if (!bar) {
      bar = document.createElement('div');
      bar.id = 'v5TabBar'; bar.className = 'v5-tabbar'; bar.setAttribute('role', 'tablist');
      pane.insertBefore(bar, pane.firstChild);
    }
    return bar;
  }
  function v5TabsRender() {
    var pane = document.querySelector('#detailPane'); if (!pane) return;
    var bar = v5TabBar(); if (!bar) return;
    var tabs = v5TabList();
    if (!tabs.length) {
      bar.hidden = true; bar.innerHTML = '';
      pane.classList.remove('has-v5tabbar');
      if (typeof v5RichSyncTabs === 'function') { try { v5RichSyncTabs(); } catch (e) {} }
      return;
    }
    bar.hidden = false; pane.classList.add('has-v5tabbar');
    var h = '<div class="v5-tablist">';
    tabs.forEach(function (it) {
      var T = (typeof TYPES !== 'undefined' && TYPES[it.type]) || { icon: 'i-hash' };
      var on = it.id === state.selectedId;
      h += '<div class="v5-ptab' + (on ? ' on' : '') + '" role="tab" aria-selected="' + (on ? 'true' : 'false') + '" data-v5tab="' + esc(it.id) + '" title="' + esc(it.title) + '">' +
        '<span class="v5-ptab-ic"><svg class="ic"><use href="#' + T.icon + '"/></svg></span>' +
        '<span class="v5-ptab-tx">' + esc(it.title) + '</span>' +
        '<span class="v5-ptab-x" data-v5tab-close="' + esc(it.id) + '" title="关闭标签页" aria-label="关闭标签页"><svg class="ic"><use href="#i-close"/></svg></span>' +
        '</div>';
    });
    h += '</div>';
    if (tabs.length >= 2) {
      h += '<button class="v5-tab-ai" id="v5TabAi" title="把当前勾选的 ' + tabs.length + ' 个标签页资料送智能分析 / 汇总"><svg class="ic"><use href="#i-sparkle"/></svg>智能分析</button>';
    }
    bar.innerHTML = h;
    if (typeof v5RichSyncTabs === 'function') { try { v5RichSyncTabs(); } catch (e) {} }
  }

  function v5TabActivate(id) {
    var it = ITEMS.find(function (i) { return i.id === id; }); if (!it) return;
    state._v5Empty = false;
    state.selectedId = id;
    state.detailTab = it.sum ? 'summary' : 'body';
    state.recent = [id].concat((state.recent || []).filter(function (x) { return x !== id; })).slice(0, 12);
    renderAll();
    var dp = document.getElementById('detailPane'); if (dp) dp.scrollTop = 0;
  }
  function v5TabClose(id) {
    if (!state.sel || typeof state.sel.has !== 'function' || !state.sel.has(id)) return;
    var arr = v5TabList();
    var i = arr.findIndex(function (it) { return it.id === id; });
    state.sel.delete(id);
    if (state.selectedId === id) {
      var rest = v5TabList();
      var nid = rest.length ? (rest[i] || rest[i - 1] || rest[rest.length - 1]).id : null;
      if (nid) { v5TabActivate(nid); return; }
    }
    renderAll();
  }
  window.v5TabClose = v5TabClose;

  /* 「智能分析」按钮：把勾选的标签页文件送进智能分析页的「分析项目」占位池 */
  function v5TabAi() {
    var tabs = v5TabList();
    if (tabs.length < 2) return;
    if (typeof isSensitive === 'function' && isSensitive()) {
      AI.stage = 'sensitive';
      if (typeof enterAiMode === 'function') enterAiMode();
      renderAll(); return;
    }
    var usable = tabs.filter(function (it) { return wlState(it) !== 'active'; });
    var blocked = tabs.length - usable.length;
    if (!usable.length) {
      toast('当前 ' + tabs.length + ' 个标签页均受软件保护（白名单），不能送 AI 分析；请先在详情页点「移出白名单」解除保护');
      return;
    }
    if (typeof window.v5AiPoolSetFromTabs === 'function') window.v5AiPoolSetFromTabs(usable.map(function (it) { return it.id; }), blocked);
    AI.stage = 'idle';
    AI.query = '';
    var gs = document.getElementById('gsearch'); if (gs) gs.value = '';
    if (typeof enterAiMode === 'function') enterAiMode();
    renderAll();
    toast('已把 ' + usable.length + ' 个标签页文件放入「分析项目」占位池' + (blocked ? '；另有 ' + blocked + ' 个受白名单保护，未放入' : '') + '；填写「分析方向」后点「开始分析」');
    setTimeout(function () { var ta = document.getElementById('v5AiDir'); if (ta) ta.focus(); }, 60);
  }

  /* 标签栏点击委托（捕获阶段，避免触发列表/详情其它委托） */
  document.addEventListener('click', function (e) {
    var t = e.target;
    if (!t || !t.closest) return;
    var x = t.closest('[data-v5tab-close]');
    if (x) {
      e.preventDefault(); e.stopPropagation();
      v5TabClose(x.getAttribute('data-v5tab-close'));
      return;
    }
    var tab = t.closest('[data-v5tab]');
    if (tab) {
      e.preventDefault(); e.stopPropagation();
      var id = tab.getAttribute('data-v5tab');
      if (id && id !== state.selectedId) v5TabActivate(id);
      return;
    }
    if (t.closest('#v5TabAi')) {
      e.preventDefault(); e.stopPropagation();
      v5TabAi();
    }
  }, true);

  /* 打开条目 → 只是查看，不生成页面标签（标签只来自左侧多选打勾） */
  var __baseOpenItem = window.openItem;
  window.openItem = function (id) {
    var it = ITEMS.find(function (i) { return i.id === id; });
    if (it && !it.deletedAt) state._v5Empty = false;
    return __baseOpenItem.apply(this, arguments);
  };

  /* 列表多选 / 取消选择（以及批量清空）后同步标签栏 */
  var __baseRenderListV3 = window.renderList;
  window.renderList = function () {
    var r = __baseRenderListV3.apply(this, arguments);
    try { v5TabsRender(); } catch (e) {}
    return r;
  };
  /* 切换知识库后取消空态锁定（新库沿用原型自动选中行为） */
  var __baseSwitchLibV3 = window.switchLib;
  window.switchLib = function () {
    state._v5Empty = false;
    return __baseSwitchLibV3.apply(this, arguments);
  };

  /* 总渲染后刷新标签栏（所有视图都会经过 renderAll） */
  var __baseRenderAll = window.renderAll;
  window.renderAll = function () {
    var r = __baseRenderAll.apply(this, arguments);
    try { v5TabsRender(); } catch (e) {}
    return r;
  };

  /* 吸顶页签下移：给标签栏留出高度 */
  var __baseRichSyncTabs = window.v5RichSyncTabs;
  window.v5RichSyncTabs = function () {
    __baseRichSyncTabs.apply(this, arguments);
    var pane = document.querySelector('#detailPane'); if (!pane) return;
    var tabs = pane.querySelector('.detail-tabs'); if (!tabs) return;
    var top = pane.querySelector('.detail-top');
    var bar = document.getElementById('v5TabBar');
    var barH = (bar && !bar.hidden && bar.offsetHeight) ? bar.offsetHeight : 0;
    var h = (top ? top.offsetHeight : 53) + barH;
    tabs.style.top = h + 'px';
    var pTop = pane.getBoundingClientRect().top;
    var tTop = tabs.getBoundingClientRect().top;
    tabs.classList.toggle('is-stuck', pane.scrollTop > 0 && (tTop - pTop) <= h + 2);
  };

  /* 从侧栏 / 顶栏发起的新分析不使用标签页范围 */
  var __baseSidebarOpen = window.aiSidebarOpen;
  window.aiSidebarOpen = function () { AI._tabGate = null; return __baseSidebarOpen.apply(this, arguments); };
  var __baseOnAiClick = window.onAiClick;
  window.onAiClick = function () { AI._tabGate = null; return __baseOnAiClick.apply(this, arguments); };

  /* 立即按新侧栏重绘一次（同时挂载页面标签栏） */
  if (typeof renderAll === 'function') {
    try { renderAll(); } catch (e) { /* 覆盖脚本异常不影响正式逻辑 */ }
  }
})();
